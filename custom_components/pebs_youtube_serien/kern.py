"""Kern: Serien und Stand speichern, Folgenlisten holen, am TV starten und die Wiedergabe mitschreiben."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from datetime import datetime, timedelta
import logging
from typing import Any
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import logik
from .const import (
    AKTUALISIEREN_STUNDEN,
    DIENST_ABSPIELEN,
    DIENST_AKTUALISIEREN,
    DIENST_ALLE_GESEHEN,
    DIENST_EINSTELLUNGEN,
    DIENST_FOLGE_AENDERN,
    DIENST_SERIE_AENDERN,
    DIENST_SERIE_ENTFERNEN,
    DIENST_SERIE_HINZUFUEGEN,
    GANZ_NEU_TAGE,
    GLEICHZEITIG,
    RUECKGAENGIG_MINUTEN,
    SIGNAL_NEU,
    SIGNAL_STELLE,
    SPEICHER_SCHLUESSEL,
    SPEICHER_VERSION,
    SPEICHER_ZUGANG,
    START_WARTEN_SEKUNDEN,
    TAKT_SEKUNDEN,
)
from .quellen import QuellenFehler, YouTube

_LOGGER = logging.getLogger(__name__)


class SerienKern:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(hass, SPEICHER_VERSION, SPEICHER_SCHLUESSEL)
        self._zugang: Store[dict[str, Any]] = Store(hass, SPEICHER_VERSION, SPEICHER_ZUGANG, private=True)
        self.daten: dict[str, Any] = {"serien": [], "tv": {}}
        self._schluessel = ""
        self._sitzung: logik.Sitzung | None = None
        self._sperren: dict[str, asyncio.Lock] = {}  # je Abo: nicht zweimal gleichzeitig holen
        self._gleichzeitig = asyncio.Semaphore(GLEICHZEITIG)
        self._start_sperre = asyncio.Lock()
        self._holt: dict[str, int] = {}  # Abos, die gerade geholt werden oder darauf warten
        self._voll: dict[str, dict[str, Any]] = {}  # fertige Ansichten; bei Tausenden Folgen teuer zu bauen
        self._stand_nr = int(dt_util.utcnow().timestamp())
        self._rueck: dict[str, Any] | None = None  # letztes „Alle als gesehen“, nur im Arbeitsspeicher
        self._ab: list[Any] = []
        self._ab_tv: Any = None

    # ------------------------------------------------------------ Laden, Takt

    async def async_laden(self) -> None:
        daten = await self._store.async_load()
        if isinstance(daten, dict):
            self.daten = {"serien": daten.get("serien") or [], "tv": daten.get("tv") or {}}
            for serie in self.daten["serien"]:
                serie["reihenfolge"] = logik.reihenfolge_fuer(serie.get("art") or "", serie.get("reihenfolge") or "datum")
                if serie["reihenfolge"].startswith("datum"):
                    serie["folgen"] = logik.sortieren(serie.get("folgen") or [], serie["reihenfolge"])
        self._schluessel = str((await self._zugang.async_load() or {}).get("schluessel") or "")

    async def async_start(self) -> None:
        self._tv_beobachten()
        self._ab.append(async_track_time_interval(self.hass, self._takt, timedelta(seconds=TAKT_SEKUNDEN)))
        self._ab.append(async_track_time_interval(self.hass, self._regelmaessig, timedelta(minutes=30)))
        self.entry.async_create_background_task(self.hass, self._regelmaessig(), "pebs_youtube_serien_start")

    async def async_stop(self) -> None:
        for ab in self._ab:
            ab()
        self._ab.clear()
        if self._ab_tv:
            self._ab_tv()
            self._ab_tv = None
        await self._store.async_save(self.daten)

    @callback
    def _speichern(self, *, bald: bool = False, nur_stelle: bool = False) -> None:
        self._store.async_delay_save(lambda: self.daten, 2 if bald else 30)
        async_dispatcher_send(self.hass, SIGNAL_STELLE if nur_stelle else SIGNAL_NEU)

    # ------------------------------------------------------------ Ansicht

    @property
    def laeuft(self) -> dict[str, Any] | None:
        s = self._sitzung
        if not s or not s.erkannt:
            return None
        stand = self._tv_stand()
        folge = self._folge(s.serie, s.folge)
        return {"serie": s.serie, "folge": s.folge, "titel": folge["titel"] if folge else "", "stelle": int(s.stelle), "dauer": int(s.dauer),
                "geschaetzt": s.geschaetzt, "spielt": bool(stand and stand.laeuft)}

    @property
    def ansicht(self) -> dict[str, Any]:
        tv = self._tv()
        rueck = self._rueck
        if rueck and dt_util.utcnow() - rueck["zeit"] > timedelta(minutes=RUECKGAENGIG_MINUTEN):
            rueck = self._rueck = None
        return {"schluessel": bool(self._schluessel), "holt": bool(self._holt), "laeuft": self.laeuft,
                "serien": [self._kurz(x) for x in self.daten["serien"]],
                "rueckgaengig": {"serie": rueck["serie"], "anzahl": len(rueck["alt"]),
                                 "bis": (rueck["zeit"] + timedelta(minutes=RUECKGAENGIG_MINUTEN)).isoformat()}
                if rueck else None,
                "tv": {**tv, "bereit": self._bereit(tv["start"]), "auswahl_start": self._auswahl("androidtv_remote"),
                       "auswahl_status": self._auswahl("cast")}}

    def _ansicht(self, serie: dict[str, Any]) -> dict[str, Any]:
        """Abo mit allen Folgen. ``nr`` ändert sich mit jedem Neubau – daran erkennt die Karte, ob sie neu holen muss."""
        if serie["id"] not in self._voll:
            self._stand_nr += 1
            self._voll[serie["id"]] = {**logik.serie_ansicht(serie), "nr": self._stand_nr}
        return self._voll[serie["id"]]

    def _kurz(self, serie: dict[str, Any]) -> dict[str, Any]:
        """Für die Übersicht: ohne die Folgenliste."""
        voll = self._ansicht(serie)
        return {**{k: v for k, v in voll.items() if k != "folgen"}, "geladen": bool(voll["folgen"]),
                "holt": serie["id"] in self._holt}

    def serie_voll(self, kennung: str) -> dict[str, Any]:
        serie = self._serie(kennung)
        return {**self._kurz(serie), "folgen": self._ansicht(serie)["folgen"]}

    def _bereit(self, entity_id: str) -> bool:
        s = self.hass.states.get(entity_id) if entity_id else None
        return bool(s and s.state != "unavailable")

    def _eintraege(self, plattform: str) -> list[er.RegistryEntry]:
        return [e for e in er.async_get(self.hass).entities.values()
                if e.domain == "media_player" and e.platform == plattform and not e.disabled_by]

    def _auswahl(self, plattform: str) -> list[dict[str, str]]:
        aus = []
        for e in self._eintraege(plattform):
            s = self.hass.states.get(e.entity_id)
            aus.append({"id": e.entity_id, "name": (s.name if s else "") or e.entity_id})
        return sorted(aus, key=lambda x: x["name"])

    def _tv(self) -> dict[str, str]:
        """Eingestellter TV; ohne Einstellung der einzige mit „Android TV Remote“ und sein Namensvetter bei Google Cast."""
        tv = self.daten["tv"]
        start = tv.get("start") or ""
        status = tv.get("status") or ""
        if not start:
            alle = self._auswahl("androidtv_remote")
            start = alle[0]["id"] if len(alle) == 1 else ""
        if not status and start:
            name = next((a["name"] for a in self._auswahl("androidtv_remote") if a["id"] == start), "")
            status = next((a["id"] for a in self._auswahl("cast") if name and a["name"] == name), "")
        return {"start": start, "status": status}

    # ------------------------------------------------------------ Wiedergabe mitschreiben

    @callback
    def _tv_beobachten(self) -> None:
        if self._ab_tv:
            self._ab_tv()
            self._ab_tv = None
        if status := self._tv()["status"]:
            self._ab_tv = async_track_state_change_event(self.hass, [status], self._tv_geaendert)

    @callback
    def _tv_geaendert(self, _ereignis: Any) -> None:
        self._mitschreiben()

    async def _takt(self, _jetzt: datetime | None = None) -> None:
        if self._ab_tv is None:  # TV-Integrationen waren beim Start noch nicht so weit
            self._tv_beobachten()
        self._mitschreiben()

    def _tv_stand(self) -> logik.TvStand | None:
        s = self.hass.states.get(self._tv()["status"]) if self._tv()["status"] else None
        if s is None:
            return None
        a = s.attributes
        stelle = a.get("media_position")
        if isinstance(stelle, (int, float)):
            seit = a.get("media_position_updated_at")
            if isinstance(seit, str):
                seit = dt_util.parse_datetime(seit)
            if s.state == "playing" and isinstance(seit, datetime):
                stelle += max(0.0, (dt_util.utcnow() - seit).total_seconds())
        else:
            stelle = None
        return logik.TvStand(zustand=s.state, titel=str(a.get("media_title") or ""),
                             dauer=float(a.get("media_duration") or 0), stelle=stelle, app=str(a.get("app_name") or ""))

    @callback
    def _mitschreiben(self) -> None:
        tv = self._tv_stand()
        jetzt = dt_util.utcnow().timestamp()
        s = self._sitzung
        if tv is None or not tv.medium:
            if s and (s.erkannt or jetzt - s.beginn > 180):
                # Ende: der letzte gespeicherte Stand gilt. Kurze Lücken (Laden) schaden nicht – die Folge wird neu erkannt.
                self._sitzung = None
                self._speichern(bald=True)
            return
        if not tv.titel and not tv.dauer:
            return  # lädt noch
        folge = self._folge(s.serie, s.folge) if s else None
        if s and (folge is None or not logik.passt(folge, tv, gestartet=s.selbst) or self._andere_folge(s, tv)):
            if not s.erkannt and jetzt - s.beginn < 60:
                return  # das vorige Video steht noch da
            self._sitzung = s = None
        if s is None:
            s = self._erkennen(tv, jetzt)
            if s is None:
                return
        erlaubt = s.melden(tv, jetzt)
        if s.springen_noetig():
            s.gesprungen = True
            self.entry.async_create_background_task(self.hass, self._springen(s.ziel), "pebs_youtube_serien_springen")
        if erlaubt:
            self._stand_setzen(s.serie, s.folge, stelle=0 if s.fertig else int(s.stelle), geschaetzt=s.geschaetzt,
                               **({"gesehen": True} if s.fertig else {}))
            # Die ganze Ansicht nur beim ersten Mal und am Ende, dazwischen genügt die Stelle
            self._speichern(bald=s.fertig, nur_stelle=s.gemeldet and not s.fertig)
            s.gemeldet = True
        else:
            async_dispatcher_send(self.hass, SIGNAL_STELLE)

    def _andere_folge(self, s: logik.Sitzung, tv: logik.TvStand) -> bool:
        """Gleich lang, aber ein anderes Video: Titel gewechselt oder Titel einer anderen Folge der Serie."""
        titel = logik.norm(tv.titel)
        if not titel:
            return False
        if s.titel:
            return titel != s.titel
        serie = next((x for x in self.daten["serien"] if x["id"] == s.serie), None)
        gleiche = [f["id"] for f in (serie or {}).get("folgen") or []
                   if titel in (logik.norm(f["titel"]), logik.norm(f["original"]))]
        return bool(gleiche) and s.folge not in gleiche

    def _erkennen(self, tv: logik.TvStand, jetzt: float) -> logik.Sitzung | None:
        """Auch mit der Fernbedienung gestartete Folgen (oder die nächste per Autoplay) werden mitgeschrieben."""
        for serie in self.daten["serien"]:
            for f in serie.get("folgen") or []:
                if logik.passt(f, tv):
                    stand = (serie.get("stand") or {}).get(f["id"]) or {}
                    # Schon gesehen und steht noch am Ende (Abspann): nicht wieder als offen führen
                    if stand.get("gesehen") and (tv.stelle is None or tv.stelle >= logik.fertig_ab(f["dauer"])):
                        return None
                    self._sitzung = logik.Sitzung(serie["id"], f["id"], f["dauer"], beginn=jetzt,
                                                  ziel=float(stand.get("stelle") or 0))
                    return self._sitzung
        return None

    async def _springen(self, ziel: float) -> None:
        try:
            await self.hass.services.async_call("media_player", "media_seek", {
                "entity_id": self._tv()["status"], "seek_position": ziel}, blocking=True)
        except HomeAssistantError as err:
            _LOGGER.warning("Der TV lässt sich nicht an die gespeicherte Stelle spulen: %s", err)

    # ------------------------------------------------------------ Serien und Stand

    def _serie(self, kennung: Any) -> dict[str, Any]:
        serien = self.daten["serien"]
        if not kennung and serien:
            return max(serien, key=lambda s: s.get("zuletzt") or "")
        for s in serien:
            if kennung in (s["id"], s.get("name")):
                return s
        raise ServiceValidationError("Diese Serie gibt es nicht." if kennung else "Es ist noch keine Serie angelegt.")

    def _folge(self, serie_id: str, folge_id: str) -> dict[str, Any] | None:
        serie = next((s for s in self.daten["serien"] if s["id"] == serie_id), None)
        return next((f for f in (serie or {}).get("folgen") or [] if f["id"] == folge_id), None)

    def _stand_setzen(self, serie_id: str, folge_id: str, **werte: Any) -> None:
        serie = self._serie(serie_id)
        jetzt = dt_util.utcnow().isoformat(timespec="seconds")
        stand = serie.setdefault("stand", {}).setdefault(folge_id, {})
        stand.update(werte)
        self._voll.pop(serie["id"], None)
        if "stelle" in werte or "gesehen" in werte:
            stand["zeit"] = jetzt
            serie["zuletzt"] = jetzt

    # ------------------------------------------------------------ Folgenlisten holen

    async def _regelmaessig(self, _jetzt: datetime | None = None) -> None:
        grenze = (dt_util.utcnow() - timedelta(hours=AKTUALISIEREN_STUNDEN)).isoformat(timespec="seconds")
        faellig = [s for s in self.daten["serien"] if s.get("wartet") or (s.get("aktualisiert") or "") < grenze]
        if faellig and self._schluessel:
            await self._holen(faellig)

    async def _holen(self, serien: list[dict[str, Any]]) -> list[str]:
        """Mehrere Abos gleichzeitig holen. Ein einzelnes wartet nicht auf die anderen."""
        youtube = YouTube(self.hass, self._schluessel)
        beginn = dt_util.utcnow().isoformat(timespec="seconds")
        for serie in serien:
            self._holt[serie["id"]] = self._holt.get(serie["id"], 0) + 1
        async_dispatcher_send(self.hass, SIGNAL_NEU)
        ergebnisse = await asyncio.gather(*(self._eine_holen(youtube, s, beginn, einzeln=len(serien) == 1)
                                            for s in serien), return_exceptions=True)
        self._speichern(bald=True)
        fehler = []
        for serie, e in zip(serien, ergebnisse, strict=True):
            if isinstance(e, BaseException):
                _LOGGER.error("„%s“ konnte nicht geholt werden", serie.get("name") or serie["link"], exc_info=e)
                e = f"{serie.get('name') or serie['link']}: unerwarteter Fehler ({type(e).__name__})"
            if e:
                fehler.append(e)
        return fehler

    async def _eine_holen(self, youtube: YouTube, serie: dict[str, Any], beginn: str, *, einzeln: bool) -> str:
        """Ein Abo holen. Gibt einen Fehlertext zurück."""
        try:
            async with (nullcontext() if einzeln else self._gleichzeitig), \
                    self._sperren.setdefault(serie["id"], asyncio.Lock()):
                if (serie.get("aktualisiert") or "") > beginn and not serie.get("wartet"):
                    return ""  # inzwischen über den Knopf des Abos geholt
                return await self._folgen_holen(youtube, serie)
        finally:
            self._holt[serie["id"]] -= 1
            if not self._holt[serie["id"]]:
                del self._holt[serie["id"]]
            self._voll.pop(serie["id"], None)
            async_dispatcher_send(self.hass, SIGNAL_NEU)

    async def _folgen_holen(self, youtube: YouTube, serie: dict[str, Any]) -> str:
        jetzt = dt_util.utcnow()
        # Ab und zu die ganze Liste, damit gelöschte Videos und geänderte Titel stimmen; je Abo versetzt
        grenze = (jetzt - timedelta(days=GANZ_NEU_TAGE + sum(serie["id"].encode()) % 7)).isoformat(timespec="seconds")
        # Bis 1.1 wurde immer alles geholt
        ganz_am = serie.get("ganz_am") or serie.get("aktualisiert") or ""
        try:
            art, wert = logik.link_lesen(serie["link"]) or ("", "")
            quelle = serie.get("quelle") or await youtube.quelle(art, wert)
            serie["reihenfolge"] = logik.reihenfolge_fuer(quelle["art"], serie.get("reihenfolge") or "datum")
            alte = serie.get("folgen") or []
            if quelle["art"] == "kanal" and alte and ganz_am > grenze:
                folgen = await youtube.neue_folgen(quelle, alte, serie["reihenfolge"])
            else:
                folgen = await youtube.folgen(quelle, serie["reihenfolge"])
                ganz_am = jetzt.isoformat(timespec="seconds")
            # Während des Ladens umsortiert? Dann gilt die neue Reihenfolge
            folgen = logik.sortieren(folgen, serie["reihenfolge"])
        except QuellenFehler as err:
            serie["fehler"] = str(err)
            return f"{serie.get('name') or serie['link']}: {err}"
        # Verschwundene Videos fallen heraus; ihr Stand bleibt gespeichert, falls sie wiederkommen
        serie.update(quelle=quelle, art=quelle["art"], folgen=folgen, bild=quelle["bild"], fehler="", wartet=False,
                     ganz_am=ganz_am, aktualisiert=dt_util.utcnow().isoformat(timespec="seconds"))
        serie["name"] = serie.get("name") or quelle["name"]
        return ""

    async def async_schluessel_setzen(self, schluessel: str) -> str:
        """Schlüssel prüfen und speichern (leer: entfernen). Gibt einen Fehlertext zurück."""
        schluessel = schluessel.strip()
        if schluessel:
            if not schluessel.isascii() or any(z.isspace() for z in schluessel):
                return "Das sieht nicht wie ein YouTube-Schlüssel aus."
            try:
                await YouTube(self.hass, schluessel).pruefen()
            except QuellenFehler as err:
                return str(err)
        self._schluessel = schluessel
        await self._zugang.async_save({"schluessel": schluessel})
        async_dispatcher_send(self.hass, SIGNAL_NEU)
        if schluessel:
            self.entry.async_create_background_task(self.hass, self._regelmaessig(), "pebs_youtube_serien_holen")
        return ""

    # ------------------------------------------------------------ Dienste

    async def async_dienst(self, name: str, d: dict[str, Any]) -> dict[str, Any]:
        return await {
            DIENST_ABSPIELEN: self._d_abspielen, DIENST_AKTUALISIEREN: self._d_aktualisieren,
            DIENST_ALLE_GESEHEN: self._d_alle_gesehen, DIENST_EINSTELLUNGEN: self._d_einstellungen,
            DIENST_FOLGE_AENDERN: self._d_folge,
            DIENST_SERIE_AENDERN: self._d_serie, DIENST_SERIE_ENTFERNEN: self._d_entfernen,
            DIENST_SERIE_HINZUFUEGEN: self._d_hinzufuegen,
        }[name](d)

    async def _d_abspielen(self, d: dict[str, Any]) -> dict[str, Any]:
        if self._start_sperre.locked():
            raise ServiceValidationError("Es wird gerade schon eine Folge gestartet.")
        async with self._start_sperre:
            return await self._abspielen(d)

    async def _abspielen(self, d: dict[str, Any]) -> dict[str, Any]:
        serie = self._serie(d.get("serie"))
        folge_id = d.get("folge") or self._ansicht(serie)["naechste"]
        if not folge_id:
            raise ServiceValidationError("Es ist keine offene Folge mehr da." if serie.get("folgen")
                                         else "Die Folgenliste ist noch nicht geladen.")
        folge = self._folge(serie["id"], folge_id)
        if folge is None:
            raise ServiceValidationError("Diese Folge gibt es in der Serie nicht.")
        tv = self._tv()
        if not tv["start"]:
            raise ServiceValidationError("Bitte in den Einstellungen der Karte den Fernseher auswählen.")
        if not self._bereit(tv["start"]):
            raise HomeAssistantError("Der Fernseher ist für Home Assistant gerade nicht erreichbar.")
        stand = (serie.get("stand") or {}).get(folge_id) or {}
        stelle = 0 if d.get("von_vorn") or stand.get("gesehen") else int(stand.get("stelle") or 0)
        if self.hass.states.get(tv["start"]).state in ("off", "standby"):
            await self.hass.services.async_call("media_player", "turn_on", {"entity_id": tv["start"]}, blocking=True)
            for _ in range(START_WARTEN_SEKUNDEN):
                await asyncio.sleep(1)
                if (z := self.hass.states.get(tv["start"])) and z.state not in ("off", "standby", "unavailable"):
                    break
            else:
                raise HomeAssistantError("Der Fernseher ist nicht angegangen. Bitte einschalten und noch einmal tippen.")
            await asyncio.sleep(4)  # der Startbildschirm nimmt Links erst nach einem Moment an
        self._sitzung = logik.Sitzung(serie["id"], folge_id, folge["dauer"], ziel=float(stelle), selbst=True,
                                      beginn=dt_util.utcnow().timestamp())
        adresse = f"https://www.youtube.com/watch?v={folge_id}" + (f"&t={stelle}s" if stelle else "")
        try:
            await self.hass.services.async_call("media_player", "play_media", {
                "entity_id": tv["start"], "media_content_type": "url", "media_content_id": adresse}, blocking=True)
        except HomeAssistantError:
            self._sitzung = None
            raise
        self._stand_setzen(serie["id"], folge_id, gesehen=False, stelle=stelle, uebersprungen=False)
        self._speichern(bald=True)
        return {"serie": serie["id"], "folge": folge_id, "titel": folge["titel"], "stelle": stelle}

    async def _d_aktualisieren(self, d: dict[str, Any]) -> dict[str, Any]:
        if not self._schluessel:
            raise ServiceValidationError("Es fehlt noch der YouTube-Schlüssel (Einstellungen der Karte).")
        fehler = await self._holen([self._serie(d["serie"])] if d.get("serie") else list(self.daten["serien"]))
        return {"fehler": fehler}

    async def _d_einstellungen(self, d: dict[str, Any]) -> dict[str, Any]:
        for feld, plattform in (("tv_start", "androidtv_remote"), ("tv_status", "cast")):
            if feld not in d:
                continue
            wert = str(d[feld] or "")
            if wert and wert not in {a["id"] for a in self._auswahl(plattform)}:
                raise ServiceValidationError(f"„{wert}“ ist kein passender Fernseher.")
            self.daten["tv"][feld.removeprefix("tv_")] = wert
        self._sitzung = None
        self._tv_beobachten()
        self._speichern(bald=True)
        return {"tv": self._tv()}

    async def _d_hinzufuegen(self, d: dict[str, Any]) -> dict[str, Any]:
        link = str(d.get("link") or "").strip()
        gelesen = logik.link_lesen(link)
        if gelesen is None:
            raise ServiceValidationError("Das ist kein Link zu einem YouTube-Kanal, einer Playlist oder einem Video.")
        if any(logik.link_lesen(s["link"]) == gelesen for s in self.daten["serien"]):
            raise ServiceValidationError("Diese Serie gibt es schon.")
        serie: dict[str, Any] = {"id": uuid.uuid4().hex[:8], "link": link, "name": str(d.get("name") or "").strip(),
                                 "reihenfolge": "datum", "start_ab": "", "shorts": False, "ohne_worte": [],
                                 "folgen": [], "stand": {}, "wartet": True, "zuletzt": "",
                                 "hinzugefuegt": dt_util.utcnow().isoformat(timespec="seconds")}
        self._serie_uebernehmen(serie, d)
        if self._schluessel:
            youtube = YouTube(self.hass, self._schluessel)
            try:
                serie["quelle"] = await youtube.quelle(*gelesen)
            except QuellenFehler as err:
                raise HomeAssistantError(str(err)) from err
            if any((s.get("quelle") or {}).get("playlist") == serie["quelle"]["playlist"] for s in self.daten["serien"]):
                raise ServiceValidationError("Diese Serie gibt es schon.")
            serie["name"] = serie["name"] or serie["quelle"]["name"]
        if gelesen[0] == "video" and not serie["start_ab"]:
            serie["start_ab"] = gelesen[1]  # Link auf ein Video: die Serie beginnt dort
        self.daten["serien"].append(serie)
        self._speichern(bald=True)
        fehler = await self._holen([serie]) if self._schluessel else []
        return {"serie": serie["id"], "name": serie["name"], "folgen": len(serie["folgen"]), "fehler": fehler}

    def _serie_uebernehmen(self, serie: dict[str, Any], d: dict[str, Any]) -> bool:
        """Geänderte Angaben prüfen und übernehmen. True: Reihenfolge geändert."""
        if "reihenfolge" in d and d["reihenfolge"] not in logik.REIHENFOLGEN:
            raise ServiceValidationError(f"Reihenfolge: {', '.join(logik.REIHENFOLGEN)}.")
        if d.get("start_ab") and not logik.VIDEO_ID.fullmatch(str(d["start_ab"])):
            raise ServiceValidationError("Serienstart: Es fehlt die Kennung einer Folge.")
        neu = "reihenfolge" in d and d["reihenfolge"] != serie.get("reihenfolge")
        for feld in ("reihenfolge", "start_ab"):
            if feld in d:
                serie[feld] = str(d[feld] or "")
        if str(d.get("name") or "").strip():
            serie["name"] = str(d["name"]).strip()
        if "shorts" in d:
            serie["shorts"] = bool(d["shorts"])
        if "ohne_worte" in d:
            worte = d["ohne_worte"]
            worte = worte.split(",") if isinstance(worte, str) else worte or []
            serie["ohne_worte"] = [w for x in worte if (w := str(x).strip())][:30]
        return neu

    async def _d_serie(self, d: dict[str, Any]) -> dict[str, Any]:
        serie = self._serie(d.get("serie"))
        if self._serie_uebernehmen(serie, d):
            serie["reihenfolge"] = logik.reihenfolge_fuer(serie.get("art") or "", serie["reihenfolge"])
            folgen = serie.get("folgen") or []
            if serie["reihenfolge"].startswith("datum") or all("platz" in f for f in folgen):
                serie["folgen"] = logik.sortieren(folgen, serie["reihenfolge"])
            elif self._schluessel:
                await self._holen([serie])
        self._voll.pop(serie["id"], None)
        self._speichern(bald=True)
        return {"serie": serie["id"]}

    async def _d_entfernen(self, d: dict[str, Any]) -> dict[str, Any]:
        if not d.get("serie"):
            raise ServiceValidationError("Bitte angeben, welche Serie entfernt werden soll.")
        serie = self._serie(d["serie"])
        self.daten["serien"].remove(serie)
        self._sperren.pop(serie["id"], None)
        self._voll.pop(serie["id"], None)
        if self._sitzung and self._sitzung.serie == serie["id"]:
            self._sitzung = None
        self._speichern(bald=True)
        return {"entfernt": serie["id"]}

    async def _d_folge(self, d: dict[str, Any]) -> dict[str, Any]:
        serie = self._serie(d.get("serie"))
        folge = self._folge(serie["id"], str(d.get("folge") or ""))
        if folge is None:
            raise ServiceValidationError("Diese Folge gibt es in der Serie nicht.")
        werte: dict[str, Any] = {}
        if "stelle" in d:
            stelle = logik.zeit_lesen(d["stelle"])
            if stelle is None or stelle >= folge["dauer"]:
                raise ServiceValidationError("Die Stelle bitte als Minuten:Sekunden innerhalb der Folge angeben.")
            werte.update(stelle=stelle, gesehen=False, geschaetzt=False)
        if "gesehen" in d:
            werte.update(gesehen=bool(d["gesehen"]), stelle=0)
        if "uebersprungen" in d:
            werte["uebersprungen"] = bool(d["uebersprungen"])
        if d.get("bis_hier_gesehen"):
            ansicht = self._ansicht(serie)
            # „Bis hier“ meint immer diese und die früheren Folgen
            for f in ansicht["folgen"][::-1 if ansicht["reihenfolge"] == "datum_neu" else 1]:
                if not f["weg"] and not f["gesehen"]:
                    self._stand_setzen(serie["id"], f["id"], gesehen=True, stelle=0)
                if f["id"] == folge["id"]:
                    break
        elif not werte:
            raise ServiceValidationError("Es wurde nichts zum Ändern angegeben.")
        if werte:
            self._stand_setzen(serie["id"], folge["id"], **werte)
        s = self._sitzung
        if s and s.folge == folge["id"] and ("gesehen" in d or "stelle" in d or d.get("bis_hier_gesehen")):
            s.fertig = True  # von Hand gesetzt gilt – die laufende Wiedergabe überschreibt es nicht mehr
        self._speichern(bald=True)
        return {"folge": folge["id"]}

    async def _d_alle_gesehen(self, d: dict[str, Any]) -> dict[str, Any]:
        """Alle offenen Folgen eines Abos oder aller Abos abhaken; ``rueckgaengig`` nimmt das letzte Mal zurück."""
        if d.get("rueckgaengig"):
            return self._alle_gesehen_zurueck()
        if not d.get("serie") and not d.get("alle"):
            raise ServiceValidationError("Bitte ein Abo angeben oder „alle“ einschalten.")
        serien = [self._serie(d["serie"])] if d.get("serie") else list(self.daten["serien"])
        jetzt = dt_util.utcnow()
        zeit = jetzt.isoformat()
        alt: list[tuple[str, str, dict[str, Any] | None]] = []
        for serie in serien:
            stand = serie.setdefault("stand", {})
            for f in self._ansicht(serie)["folgen"]:
                if f["weg"] or f["gesehen"]:
                    continue
                vorher = stand.get(f["id"])
                alt.append((serie["id"], f["id"], vorher))
                # „zuletzt“ bleibt: Abhaken ist kein Schauen, „Weiterschauen“ soll dieselbe Serie meinen
                stand[f["id"]] = {**(vorher or {}), "gesehen": True, "stelle": 0, "zeit": zeit}
        if alt:
            self._rueck = {"serie": serien[0]["id"] if d.get("serie") else "", "zeit": jetzt, "marke": zeit, "alt": alt}
            s = self._sitzung
            if s and any(s.serie == x and s.folge == y for x, y, _ in alt):
                s.fertig = True
            self._voll.clear()
            self._speichern(bald=True)
        return {"anzahl": len(alt)}

    def _alle_gesehen_zurueck(self) -> dict[str, Any]:
        rueck, self._rueck = self._rueck, None
        if not rueck or dt_util.utcnow() - rueck["zeit"] > timedelta(minutes=RUECKGAENGIG_MINUTEN):
            raise ServiceValidationError("Es gibt nichts mehr zum Zurücknehmen.")
        serien = {s["id"]: s for s in self.daten["serien"]}
        anzahl = 0
        for serie_id, folge_id, vorher in rueck["alt"]:
            stand = (serien.get(serie_id) or {}).get("stand") or {}
            if (stand.get(folge_id) or {}).get("zeit") != rueck["marke"]:
                continue  # Serie entfernt oder die Folge seitdem von Hand geändert
            if vorher is None:
                del stand[folge_id]
            else:
                stand[folge_id] = vorher
            anzahl += 1
        self._voll.clear()
        self._speichern(bald=True)
        return {"anzahl": anzahl}
