"""Kern: Serien und Stand speichern, Folgenlisten holen, am TV starten und die Wiedergabe mitschreiben."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from datetime import datetime, timedelta
import heapq
import logging
import math
from typing import Any
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import logik
from .const import (
    ABRUFE_AM_TAG,
    AKTUALISIEREN_MINUTEN,
    DIENST_ABSPIELEN,
    DIENST_AKTUALISIEREN,
    DIENST_ALLE_GESEHEN,
    DIENST_EINSTELLUNGEN,
    DIENST_FOLGE_AENDERN,
    DIENST_LISTE_AENDERN,
    DIENST_LISTE_ANLEGEN,
    DIENST_LISTE_ENTFERNEN,
    DIENST_LISTE_VIDEOS,
    DIENST_NACHEINANDER,
    DIENST_SCHLANGE,
    DIENST_SERIE_AENDERN,
    DIENST_SERIE_ENTFERNEN,
    DIENST_SERIE_HINZUFUEGEN,
    DIENST_WECHSELN,
    EINZELN,
    FILTER,
    GANZ_NEU_TAGE,
    GERAET_HOECHSTENS,
    GLEICHZEITIG,
    PLAYLISTS_STUNDEN,
    REIHE_ENDE_SEKUNDEN,
    REIHE_GEDULD_SEKUNDEN,
    RUECKGAENGIG_MINUTEN,
    SCHLANGE,
    SCHLANGE_HOECHSTENS,
    SIGNAL_NEU,
    SIGNAL_STELLE,
    SPEICHER_PLAYLISTS,
    SPEICHER_SCHLUESSEL,
    SPEICHER_VERSION,
    SPEICHER_ZUGANG,
    START_WARTEN_SEKUNDEN,
    TAKT_SEKUNDEN,
    TEXTE_DATEI,
    TEXTE_START_SEKUNDEN,
    WIEDERHOLEN_MINUTEN,
)
from .konto import Konto
from .quellen import QuellenFehler, YouTube
from .texte import Beschreibungen

_LOGGER = logging.getLogger(__name__)


def _einzeln() -> dict[str, Any]:
    """Wie ein Abo aufgebaut, steht aber nicht in der Übersicht: So laufen auch Videos ohne Abo durch dieselbe Technik."""
    return {"id": EINZELN, "name": "Einzelne Videos", "link": "", "reihenfolge": "datum", "shorts": True, "in_allen": False,
            "folgen": [], "stand": {}}


LAUTSTAERKE = 4 | 1024  # MediaPlayerEntityFeature: VOLUME_SET, VOLUME_STEP


class SerienKern:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(hass, SPEICHER_VERSION, SPEICHER_SCHLUESSEL)
        self._zugang: Store[dict[str, Any]] = Store(hass, SPEICHER_VERSION, SPEICHER_ZUGANG, private=True)
        self.daten: dict[str, Any] = {"serien": [], "tv": {}, "listen": [], "minuten": AKTUALISIEREN_MINUTEN, "filter": FILTER[0],
                                      "alle_am": "", "schlange": [], "schlange_weg": [], "einzeln": _einzeln()}
        self._schluessel = ""
        self._konto = Konto(hass, self._zugang_sichern, lambda: async_dispatcher_send(hass, SIGNAL_NEU))
        self._playlist_ablage: Store[dict[str, Any]] = Store(hass, SPEICHER_VERSION, SPEICHER_PLAYLISTS, private=True)
        self._playlists: dict[str, Any] = {"am": "", "liste": [], "doppelt": [], "fehler": ""}
        self._playlists_holt = False
        self._texte = Beschreibungen(hass.config.path(TEXTE_DATEI))
        self._texte_holt = False
        self._sitzung: logik.Sitzung | None = None
        self._sperren: dict[str, asyncio.Lock] = {}  # je Abo: nicht zweimal gleichzeitig holen
        self._gleichzeitig = asyncio.Semaphore(GLEICHZEITIG)
        self._start_sperre = asyncio.Lock()
        self._holt: dict[str, int] = {}  # Abos, die gerade geholt werden oder darauf warten
        self._voll: dict[str, dict[str, Any]] = {}  # fertige Ansichten; bei Tausenden Folgen teuer zu bauen
        self._stand_nr = int(dt_util.utcnow().timestamp())
        self._rueck: dict[str, Any] | None = None  # letztes „Alle als gesehen“, nur im Arbeitsspeicher
        self._reihe: dict[str, Any] | None = None  # „Nacheinander abspielen“, nur im Arbeitsspeicher
        self._ab_reihe: Any = None  # Wecker zum Ende der Folge
        self._versuch: dict[str, datetime] = {}  # je Abo: letzter Abruf, auch ein misslungener
        self._ab: list[Any] = []
        self._ab_tv: Any = None

    # ------------------------------------------------------------ Laden, Takt

    async def async_laden(self) -> None:
        daten = await self._store.async_load()
        if isinstance(daten, dict):
            self.daten = {"serien": daten.get("serien") or [], "tv": daten.get("tv") or {},
                          "listen": daten.get("listen") or [], "minuten": daten.get("minuten", AKTUALISIEREN_MINUTEN),
                          "filter": daten.get("filter") or FILTER[0], "alle_am": daten.get("alle_am") or "",
                          "schlange": daten.get("schlange") or [], "schlange_weg": daten.get("schlange_weg") or [],
                          "einzeln": daten.get("einzeln") or _einzeln()}
            for serie in self.daten["serien"]:
                serie["reihenfolge"] = logik.reihenfolge_fuer(serie.get("art") or "", serie.get("reihenfolge") or "datum")
                if serie["reihenfolge"].startswith("datum"):
                    serie["folgen"] = logik.sortieren(serie.get("folgen") or [], serie["reihenfolge"])
        zugang = await self._zugang.async_load() or {}
        self._schluessel = str(zugang.get("schluessel") or "")
        self._konto.daten = dict(zugang.get("google") or {})
        if self._konto.daten:  # auch mit abgelaufener Anmeldung den letzten Stand zeigen
            self._playlists.update(await self._playlist_ablage.async_load() or {})

    async def _zugang_sichern(self) -> None:
        await self._zugang.async_save({"schluessel": self._schluessel, "google": self._konto.daten})

    async def async_start(self) -> None:
        self._tv_beobachten()
        self._ab.append(async_track_time_interval(self.hass, self._takt, timedelta(seconds=TAKT_SEKUNDEN)))
        self._ab.append(async_track_time_interval(self.hass, self._regelmaessig, timedelta(minutes=1)))
        self.entry.async_create_background_task(self.hass, self._regelmaessig(), "pebs_youtube_serien_start")
        self._ab.append(async_track_time_interval(self.hass, self._playlists_faellig, timedelta(hours=1)))
        self._ab.append(async_track_time_interval(self.hass, self._texte_nachholen, timedelta(minutes=30)))
        self.entry.async_create_background_task(self.hass, self._texte_nachholen(warten=TEXTE_START_SEKUNDEN),
                                                "pebs_youtube_serien_texte")

    async def async_stop(self) -> None:
        self._reihe = None
        self._konto.abbrechen()
        self._wecker_aus()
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
        return {"schluessel": bool(self._schluessel), "holt": bool(self._holt),
                "laeuft": {**l, "nachbarn": self._nachbar_titel(l["serie"], l["folge"])} if (l := self.laeuft) else None,
                "serien": [self._kurz(x) for x in self.daten["serien"]],
                "rueckgaengig": {"serie": rueck["serie"], "anzahl": len(rueck["alt"]),
                                 "gesehen": rueck["gesehen"],
                                 "bis": (rueck["zeit"] + timedelta(minutes=RUECKGAENGIG_MINUTEN)).isoformat()}
                if rueck else None,
                "schlange": {"videos": self._videos({"videos": self.daten["schlange"]}),
                             "weg": self._videos({"videos": self.daten["schlange_weg"]})},
                "listen": [self._liste_kurz(x) for x in self.daten["listen"]], "filter": self.daten["filter"],
                "auto": {"minuten": self.daten["minuten"], "mindestens": self._mindestens(), "am": self._alle_am()},
                "reihe": self._reihe_ansicht(), "offen_alle": self._offen_geraet(),
                "tv": {**tv, "bereit": self._bereit(tv["start"]), "auswahl_start": self._auswahl("androidtv_remote"),
                       "auswahl_status": self._auswahl("cast"), "auswahl_ton": self._auswahl_ton()}}

    def _ansicht(self, serie: dict[str, Any]) -> dict[str, Any]:
        """Abo mit allen Folgen. ``nr`` ändert sich mit jedem Neubau – daran erkennt die Karte, ob sie neu holen muss."""
        if serie["id"] not in self._voll:
            self._stand_nr += 1
            self._voll[serie["id"]] = {**logik.serie_ansicht(serie), "nr": self._stand_nr}
        return self._voll[serie["id"]]

    def _kurz(self, serie: dict[str, Any]) -> dict[str, Any]:
        """Für die Übersicht: ohne die Folgenliste."""
        voll = self._ansicht(serie)
        return {**{k: v for k, v in voll.items() if k not in ("folgen", "index")}, "geladen": bool(voll["folgen"]),
                "holt": serie["id"] in self._holt, "fehler": serie.get("fehler") or "",
                "wartet": bool(serie.get("wartet")), "aktualisiert": serie.get("aktualisiert") or ""}

    def serie_voll(self, kennung: str) -> dict[str, Any]:
        serie = self._serie(kennung)
        return {**self._kurz(serie), "folgen": self._ansicht(serie)["folgen"]}

    def _offene(self, serien: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        return [(s, f) for s in serien for f in self._ansicht(s)["folgen"] if not f["weg"] and not f["gesehen"]]

    def _index(self, serie: dict[str, Any]) -> dict[str, dict[str, Any]]:
        voll = self._ansicht(serie)
        if "index" not in voll:
            voll["index"] = {f["id"]: f for f in voll["folgen"]}
        return voll["index"]

    # ------------------------------------------------------------ Eigene Listen

    def _videos(self, liste: dict[str, Any]) -> list[dict[str, Any]]:
        """Videos mit aktuellem Stand aus ihrem Abo. ``da``: Das Abo gibt es noch und es enthält das Video."""
        serien = {s["id"]: s for s in self._alle()}
        aus = []
        for v in liste["videos"]:
            serie = serien.get(v["serie"])
            folge = self._index(serie).get(v["id"]) if serie else None
            aus.append({"nr": 0, "weg": "", "gesehen": False, "stelle": 0, "geschaetzt": False, **v, **(folge or {}),
                        "da": folge is not None,
                        "abo": (v["serie"] != EINZELN and (serie or {}).get("name")) or v.get("abo") or ""})
        return aus

    def _liste_kurz(self, liste: dict[str, Any]) -> dict[str, Any]:
        videos = self._videos(liste)
        neueste = max(videos, key=lambda v: v["dazu"], default=None)
        return {"id": liste["id"], "name": liste["name"], "anzahl": len(videos), "ids": [v["id"] for v in videos],
                "offen": sum(not v["gesehen"] for v in videos),
                "neueste": {"id": neueste["id"], "titel": neueste["titel"], "abo": neueste["abo"]} if neueste else None}

    def liste_voll(self, kennung: str) -> dict[str, Any]:
        liste = self._liste(kennung)
        return {**self._liste_kurz(liste), "videos": self._videos(liste)}

    def _liste(self, kennung: Any) -> dict[str, Any]:
        for liste in self.daten["listen"]:
            if kennung and kennung in (liste["id"], liste["name"]):
                return liste
        raise ServiceValidationError("Diese Liste gibt es nicht." if kennung else "Bitte eine Liste angeben.")

    def _listenname(self, name: Any, ausser: str = "") -> str:
        name = " ".join(str(name or "").split())[:60]
        if not name:
            raise ServiceValidationError("Bitte einen Namen für die Liste eingeben.")
        if any(x["name"].casefold() == name.casefold() and x["id"] != ausser for x in self.daten["listen"]):
            raise ServiceValidationError(f"Die Liste „{name}“ gibt es schon.")
        return name

    def _videos_finden(self, d: dict[str, Any]) -> list[dict[str, Any]]:
        """Angegebene Folgen als Listeneinträge. Titel und Länge bleiben so erhalten, auch wenn das Abo später wegfällt."""
        ids = d.get("folgen") or []
        ids = ids.split(",") if isinstance(ids, str) else ids
        ids = list(dict.fromkeys(i for x in ids if (i := str(x).strip())))
        if not ids:
            raise ServiceValidationError("Bitte mindestens ein Video angeben.")
        serien = [self._quelle(d["serie"])] if d.get("serie") else self._alle()
        gemerkt = {v["id"]: v for x in (*(x["videos"] for x in self.daten["listen"]), self.daten["schlange_weg"],
                                        self.daten["schlange"]) for v in x}
        dazu = dt_util.utcnow().isoformat(timespec="seconds")
        aus = []
        for i in ids:
            for serie in serien:
                if f := self._index(serie).get(i):
                    abo = (gemerkt.get(i) or {}).get("abo") if serie["id"] == EINZELN else serie.get("name")
                    aus.append({"id": i, "serie": serie["id"], "abo": abo or "", "titel": f["titel"],
                                "datum": f["datum"], "dauer": f["dauer"], "dazu": dazu})
                    break
            else:
                if i not in gemerkt:
                    raise ServiceValidationError("Dieses Video gibt es in keinem Abo.")
                aus.append({**{k: gemerkt[i][k] for k in ("id", "serie", "abo", "titel", "datum", "dauer")}, "dazu": dazu})
        return aus

    @staticmethod
    def _dazulegen(liste: dict[str, Any], videos: list[dict[str, Any]]) -> int:
        schon = {v["id"] for v in liste["videos"]}
        neu = [v for v in videos if v["id"] not in schon]
        liste["videos"] += neu
        return len(neu)

    async def _d_liste_anlegen(self, d: dict[str, Any]) -> dict[str, Any]:
        liste: dict[str, Any] = {"id": uuid.uuid4().hex[:8], "name": self._listenname(d.get("name")), "videos": []}
        anzahl = self._dazulegen(liste, self._videos_finden(d)) if d.get("folgen") else 0
        self.daten["listen"].append(liste)
        self._speichern(bald=True)
        return {"liste": liste["id"], "anzahl": anzahl}

    async def _d_liste_aendern(self, d: dict[str, Any]) -> dict[str, Any]:
        liste = self._liste(d.get("liste"))
        liste["name"] = self._listenname(d.get("name"), liste["id"])
        self._speichern(bald=True)
        return {"liste": liste["id"]}

    async def _d_liste_entfernen(self, d: dict[str, Any]) -> dict[str, Any]:
        liste = self._liste(d.get("liste"))
        self.daten["listen"].remove(liste)
        self._speichern(bald=True)
        return {"entfernt": liste["id"]}

    async def _d_liste_videos(self, d: dict[str, Any]) -> dict[str, Any]:
        liste = self._liste(d.get("liste"))
        videos = self._videos_finden(d)
        if d.get("entfernen"):
            weg = {v["id"] for v in videos}
            vorher = len(liste["videos"])
            liste["videos"] = [v for v in liste["videos"] if v["id"] not in weg]
            anzahl = vorher - len(liste["videos"])
        else:
            anzahl = self._dazulegen(liste, videos)
        self._speichern(bald=True)
        return {"liste": liste["id"], "anzahl": anzahl}

    # ------------------------------------------------------------ Warteschlange

    def _schlange_aktuell(self) -> str:
        """Video der Warteschlange, das gerade am Fernseher dran ist."""
        return self._reihe["aktuell"][1] if self._reihe and self._reihe["serie"] == SCHLANGE else ""

    def _schlange_weg(self, ids: set[str], grund: str) -> int:
        """Aus der Warteschlange nehmen. Jeder Eintrag lässt sich mit ``zurueck`` wieder an seinen Platz holen."""
        am = dt_util.utcnow().isoformat()
        weg = [{**v, "platz": n, "grund": grund, "weg_am": am} for n, v in enumerate(self.daten["schlange"]) if v["id"] in ids]
        if weg:
            self.daten["schlange"] = [v for v in self.daten["schlange"] if v["id"] not in ids]
            alt = [v for v in self.daten["schlange_weg"] if v["id"] not in ids]
            self.daten["schlange_weg"] = [*weg, *alt][:SCHLANGE_HOECHSTENS]
            self._einzeln_putzen()
        return len(weg)

    def _einzeln_putzen(self) -> None:
        """Videos ohne Abo nur behalten, solange sie noch irgendwo stehen."""
        einzeln = self.daten["einzeln"]
        noch = {v["id"] for x in (self.daten["schlange"], self.daten["schlange_weg"], *(x["videos"] for x in self.daten["listen"]))
                for v in x} | {self._schlange_aktuell(), self._sitzung.folge if self._sitzung else ""}
        folgen = [f for f in einzeln["folgen"] if f["id"] in noch]
        if len(folgen) != len(einzeln["folgen"]):
            einzeln["folgen"] = folgen
            einzeln["stand"] = {k: v for k, v in einzeln["stand"].items() if k in noch}
            self._voll.pop(EINZELN, None)

    async def _schlange_links(self, links: Any) -> list[dict[str, Any]]:
        """Videos aus YouTube-Links. Steht eines in keinem Abo, kommen Titel und Länge von YouTube."""
        ids = []
        for link in str(links).split():
            if not (i := logik.video_aus(link)):
                raise ServiceValidationError("Das ist kein Link zu einem YouTube-Video.")
            ids.append(i)
        neu: dict[str, str] = {}
        for i in dict.fromkeys(ids):
            if any(i in self._index(s) for s in self._alle()):
                continue
            if not self._schluessel:
                raise ServiceValidationError("Es fehlt noch der YouTube-Schlüssel (Einstellungen der Karte).")
            try:
                folge, neu[i] = await YouTube(self.hass, self._schluessel).video(i)
            except QuellenFehler as err:
                raise HomeAssistantError(str(err)) from err
            if not any(f["id"] == i for f in self.daten["einzeln"]["folgen"]):  # inzwischen schon dazugekommen?
                self.daten["einzeln"]["folgen"].append(folge)
                self._voll.pop(EINZELN, None)
        return [{**v, "abo": neu.get(v["id"]) or v["abo"]} for v in self._videos_finden({"folgen": ids})]

    async def _d_schlange(self, d: dict[str, Any]) -> dict[str, Any]:
        """Eigene Warteschlange: bleibt gespeichert, bis ein Video gesehen oder von Hand herausgenommen ist."""
        aktion = d.get("aktion") or "ende"
        if aktion not in ("naechste", "ende", "verschieben", "entfernen", "zurueck", "leeren"):
            raise ServiceValidationError("Aktion: naechste, ende, verschieben, entfernen, zurueck oder leeren.")
        if aktion == "leeren":
            anzahl = self._schlange_weg({v["id"] for v in self.daten["schlange"]}, "entfernt")
        elif aktion in ("naechste", "ende"):
            anzahl = self._schlange_dazu(await self._schlange_links(d["link"]) if d.get("link") else self._videos_finden(d),
                                         vorn=aktion == "naechste")
        else:
            ids = d.get("folgen") or []
            ids = [i for x in (ids.split(",") if isinstance(ids, str) else ids) if (i := str(x).strip())]
            if not ids:
                raise ServiceValidationError("Bitte mindestens ein Video angeben.")
            if aktion == "entfernen":
                anzahl = self._schlange_weg(set(ids), "entfernt")
            elif aktion == "zurueck":
                anzahl = self._schlange_zurueck(set(ids))
            else:
                anzahl = self._schlange_verschieben(ids[0], d.get("platz"))
        self._speichern(bald=True)
        return {"anzahl": anzahl, "gesamt": len(self.daten["schlange"])}

    def _schlange_dazu(self, videos: list[dict[str, Any]], *, vorn: bool) -> int:
        ids = {v["id"] for v in videos}
        aktuell = self._schlange_aktuell()
        rest = [v for v in self.daten["schlange"] if v["id"] not in ids]
        if len(rest) + len(videos) > SCHLANGE_HOECHSTENS:
            self._einzeln_putzen()
            raise ServiceValidationError(f"In die Warteschlange passen höchstens {SCHLANGE_HOECHSTENS} Videos.")
        # „Als Nächstes“ heißt: nach dem Video, das gerade läuft
        ab = (1 if rest and rest[0]["id"] == aktuell else 0) if vorn else len(rest)
        self.daten["schlange"] = [*rest[:ab], *videos, *rest[ab:]]
        self.daten["schlange_weg"] = [v for v in self.daten["schlange_weg"] if v["id"] not in ids]
        self._schlange_wieder_dran(ids)
        return len(videos)

    def _schlange_wieder_dran(self, ids: set[str]) -> None:
        """Eben übersprungene Videos kommen in der laufenden Reihe noch einmal, wenn man sie neu einreiht."""
        if self._reihe and self._reihe["serie"] == SCHLANGE:
            self._reihe["gespielt"] -= ids - {self._schlange_aktuell()}

    def _schlange_zurueck(self, ids: set[str]) -> int:
        zurueck = sorted((v for v in self.daten["schlange_weg"] if v["id"] in ids), key=lambda v: v["platz"])
        if len(self.daten["schlange"]) + len(zurueck) > SCHLANGE_HOECHSTENS:
            raise ServiceValidationError(f"In die Warteschlange passen höchstens {SCHLANGE_HOECHSTENS} Videos.")
        for v in zurueck:
            self.daten["schlange"].insert(v["platz"], {k: w for k, w in v.items() if k not in ("platz", "grund", "weg_am")})
        self.daten["schlange_weg"] = [v for v in self.daten["schlange_weg"] if v["id"] not in ids]
        if self._reihe and self._reihe["serie"] == SCHLANGE:
            self._reihe["gespielt"] -= ids
        return len(zurueck)

    def _schlange_verschieben(self, kennung: str, platz: Any) -> int:
        schlange = self.daten["schlange"]
        video = next((v for v in schlange if v["id"] == kennung), None)
        if video is None:
            raise ServiceValidationError("Dieses Video steht nicht mehr in der Warteschlange.")
        try:
            platz = int(platz)
        except (TypeError, ValueError):
            raise ServiceValidationError("Bitte den neuen Platz als Zahl angeben, 1 ist ganz oben.") from None
        schlange.remove(video)
        schlange.insert(max(0, platz - 1), video)
        self._schlange_wieder_dran({kennung})
        return 1

    def _schlange_umziehen(self, serie: dict[str, Any]) -> None:
        """Das Abo wird entfernt: seine Videos bleiben mit ihrem Stand in der Warteschlange und am Fernseher startbar."""
        einzeln = self.daten["einzeln"]
        for v in (*self.daten["schlange"], *self.daten["schlange_weg"]):
            if v["serie"] != serie["id"]:
                continue
            if (folge := next((f for f in serie.get("folgen") or [] if f["id"] == v["id"]), None)) is None:
                continue
            v.update(serie=EINZELN, abo=serie.get("name") or v["abo"])
            if not any(f["id"] == v["id"] for f in einzeln["folgen"]):
                einzeln["folgen"].append(folge)
                if stand := (serie.get("stand") or {}).get(v["id"]):
                    einzeln["stand"][v["id"]] = dict(stand)
        self._voll.pop(EINZELN, None)

    # ------------------------------------------------------------ Fernseher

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

    def _auswahl_ton(self) -> list[dict[str, str]]:
        """Alles, was eine Lautstärke hat – der Ton kann auch aus einem Lautsprecher am Fernseher kommen."""
        aus = []
        for e in er.async_get(self.hass).entities.values():
            s = self.hass.states.get(e.entity_id) if e.domain == "media_player" and not e.disabled_by else None
            if s and int(s.attributes.get("supported_features") or 0) & LAUTSTAERKE:
                aus.append({"id": e.entity_id, "name": s.name or e.entity_id})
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
        return {"start": start, "status": status, "ton": tv.get("ton") or start}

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
        self._verfolgen()
        if self._reihe and not self._reihe["startet"]:
            self._reihe_pruefen(self._reihe)

    def _verfolgen(self) -> None:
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
        if titel == s.vorher:
            return True
        serie = next((x for x in self._alle() if x["id"] == s.serie), None)
        gleiche = [f["id"] for f in (serie or {}).get("folgen") or []
                   if titel in (logik.norm(f["titel"]), logik.norm(f["original"]))]
        return bool(gleiche) and s.folge not in gleiche

    def _erkennen(self, tv: logik.TvStand, jetzt: float) -> logik.Sitzung | None:
        """Auch mit der Fernbedienung gestartete Folgen (oder die nächste per Autoplay) werden mitgeschrieben."""
        if self._reihe:  # nach einer kurzen Lücke: auch mit übersetztem Titel wiedererkennen
            sid, fid = self._reihe["aktuell"]
            f = self._folge(sid, fid)
            neu = logik.Sitzung(sid, fid, f["dauer"], beginn=jetzt, vorher=self._reihe["vorher"]) if f else None
            if f and neu and logik.passt(f, tv, gestartet=True) and not self._andere_folge(neu, tv):
                stand = (self._quelle(sid).get("stand") or {}).get(fid) or {}
                neu.ziel, neu.fertig = float(stand.get("stelle") or 0), bool(stand.get("gesehen"))
                self._sitzung = neu
                return neu
        for serie in self._alle():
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

    # ------------------------------------------------------------ Nacheinander abspielen

    def _reihe_serien(self, kennung: str) -> list[dict[str, Any]]:
        return [s for s in self.daten["serien"] if (s["id"] == kennung if kennung else s.get("in_allen", True))]

    def _reihe_offen(self, r: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        """Was noch kommt, das älteste zuerst. Neue Videos, die unterwegs dazukommen, sind dabei.

        In der Warteschlange gilt deren Reihenfolge, auch für schon einmal Gesehenes."""
        if r["serie"] == SCHLANGE:
            serien = {s["id"]: s for s in self._alle()}
            return [({**serien[v["serie"]], "name": v["abo"]}, v) for v in self._videos({"videos": self.daten["schlange"]})
                    if v["da"] and v["id"] not in r["gespielt"]]
        offen = [x for x in self._offene(self._reihe_serien(r["serie"])) if x[1]["id"] not in r["gespielt"]]
        return sorted(offen, key=lambda x: (x[1]["datum"], x[1]["id"]))

    def _offen_geraet(self) -> list[dict[str, Any]]:
        """Die ältesten offenen Folgen aller mitspielenden Abos – daraus macht die Karte den Link für „Auf diesem Gerät“."""
        offen = heapq.nsmallest(GERAET_HOECHSTENS, (f for _, f in self._offene(self._reihe_serien(""))),
                                key=lambda f: (f["datum"], f["id"]))
        return [{"id": f["id"], "stelle": f["stelle"]} for f in offen]

    def _reihe_ansicht(self) -> dict[str, Any] | None:
        r = self._reihe
        if not r:
            return None
        offen = self._reihe_offen(r)
        name = "Warteschlange" if r["serie"] == SCHLANGE else next(
            (s.get("name") or "" for s in self.daten["serien"] if s["id"] == r["serie"]), "")
        return {"serie": r["serie"], "name": name, "aktuell": r["aktuell"][1], "startet": r["startet"], "offen": len(offen),
                "rest": sum(max(0, f["dauer"] - f["stelle"]) for _, f in offen),
                "naechste": {"titel": offen[0][1]["titel"], "abo": offen[0][0].get("name") or ""} if offen else None,
                "vorherige": len(r["verlauf"]) > 1}

    @callback
    def _wecker_aus(self) -> None:
        if self._ab_reihe:
            self._ab_reihe()
            self._ab_reihe = None

    @callback
    def _reihe_beenden(self) -> None:
        self._wecker_aus()
        if self._reihe:
            self._reihe = None
            async_dispatcher_send(self.hass, SIGNAL_NEU)

    def _tv_an(self) -> bool:
        s = self.hass.states.get(self._tv()["start"])
        return bool(s and s.state not in ("off", "standby", "unavailable"))

    def _reihe_wecker(self, r: dict[str, Any], sekunden: float) -> None:
        """Gleich ist die Folge zu Ende: dann die nächste starten."""
        self._wecker_aus()

        @callback
        def ende(_jetzt: Any) -> None:
            self._ab_reihe = None
            if self._reihe is not r or r["startet"]:
                return
            if not self._tv_an():  # ausgeschaltet – nicht wieder einschalten
                self._reihe_beenden()
                return
            r["startet"] = True
            self.entry.async_create_background_task(self.hass, self._reihe_von_selbst(r), "pebs_youtube_serien_reihe")

        self._ab_reihe = async_call_later(self.hass, sekunden, ende)

    @callback
    def _reihe_pruefen(self, r: dict[str, Any]) -> None:
        """Läuft die Folge der Reihe noch? Zum Ende den Wecker stellen; schaut jemand etwas anderes, aufhören."""
        jetzt = dt_util.utcnow().timestamp()
        s = self._sitzung
        if s and (s.serie, s.folge) == r["aktuell"]:
            if not s.erkannt:
                return  # der TV lädt noch; nach 3 Minuten gibt _verfolgen auf
            rest = s.dauer - s.stelle
            r.update(lebt=jetzt, rest=rest, lief=s.lief)
            if s.lief and rest <= 2 * TAKT_SEKUNDEN + 10:
                self._reihe_wecker(r, max(0.0, rest) + (5 if s.geschaetzt else 0.5))
            elif rest <= 2 and s.fertig:
                self._reihe_wecker(r, 0.5)  # am Ende stehen geblieben
            else:
                self._wecker_aus()
            return
        if r["rest"] is not None and r["rest"] - (jetzt - r["lebt"] if r["lief"] else 0) <= REIHE_ENDE_SEKUNDEN:
            if not self._ab_reihe or not r["zu_ende"]:
                r["zu_ende"] = True
                self._reihe_wecker(r, 3)  # zu Ende; kurz warten, ob der TV gerade ausgeht
            return
        self._wecker_aus()
        if not self._tv_an() or jetzt - r["lebt"] > REIHE_GEDULD_SEKUNDEN:
            self._reihe_beenden()

    async def _reihe_von_selbst(self, r: dict[str, Any]) -> None:
        sid, fid = r["aktuell"]
        if self._folge(sid, fid):
            self._stand_setzen(sid, fid, gesehen=True, stelle=0)
        try:
            if not await self._reihe_weiter(r, einschalten=False):
                self._reihe_beenden()
        except HomeAssistantError as err:
            _LOGGER.warning("Die nächste Folge lässt sich nicht starten: %s", err)

    async def _reihe_weiter(self, r: dict[str, Any], *, einschalten: bool = True, zurueck: bool = False,
                            wahl: tuple[str, str] | None = None, von_vorn: bool = False) -> dict[str, Any] | None:
        """Älteste offene Folge starten, mit ``zurueck`` die davor gespielte, mit ``wahl`` (Abo, Folge) genau diese.
        None: nichts mehr offen (oder inzwischen beendet)."""
        self._wecker_aus()
        r["startet"] = True
        try:
            async with self._start_sperre:
                if zurueck:
                    r["gespielt"].discard(r["verlauf"].pop()[1])  # die laufende kommt danach wieder
                    sid, fid = r["verlauf"].pop()
                    if (folge := self._folge(sid, fid)) is None:
                        raise ServiceValidationError("Die vorherige Folge gibt es nicht mehr.")
                    serie = self._quelle(sid)
                elif wahl:
                    r["gespielt"].discard(r["aktuell"][1])  # die unterbrochene kommt danach wieder
                    serie, folge = self._quelle(wahl[0]), self._folge(*wahl)
                    if folge is None:
                        raise ServiceValidationError("Dieses Video gibt es nicht mehr.")
                else:
                    offen = self._reihe_offen(r) if self._reihe is r else []
                    if not offen:
                        return None
                    serie, folge = offen[0]
                r["gespielt"].add(folge["id"])
                r["verlauf"].append((serie["id"], folge["id"]))
                r.update(aktuell=(serie["id"], folge["id"]), rest=None, lief=False, zu_ende=False)
                s = self._sitzung
                if s and s.erkannt and s.lief and not s.fertig and not von_vorn and (s.serie, s.folge) == r["aktuell"]:
                    return {"serie": serie["id"], "folge": folge["id"], "titel": folge["titel"]}  # läuft schon
                ergebnis = await self._abspielen({"serie": serie["id"], "folge": folge["id"], "von_vorn": von_vorn},
                                                 einschalten=einschalten)
                r["vorher"] = self._sitzung.vorher if self._sitzung else ""
                return ergebnis
        except HomeAssistantError:
            if self._reihe is r:
                self._reihe_beenden()
            raise
        finally:
            r.update(startet=False, lebt=dt_util.utcnow().timestamp())
            async_dispatcher_send(self.hass, SIGNAL_NEU)

    async def _d_nacheinander(self, d: dict[str, Any]) -> dict[str, Any]:
        """Alle offenen Folgen eines Abos (ohne Angabe: aller Abos) nacheinander, die älteste zuerst.

        Mit ``schlange`` die Warteschlange in ihrer Reihenfolge, auf Wunsch zuerst ``folge``."""
        wahl = None
        aktion = d.get("aktion") or "start"
        if aktion == "stopp":
            self._reihe_beenden()
            return {"beendet": True}
        if self._start_sperre.locked():
            raise ServiceValidationError("Es wird gerade schon eine Folge gestartet.")
        if aktion == "start":
            if d.get("schlange"):
                kennung = SCHLANGE
                if d.get("folge"):
                    video = next((v for v in self.daten["schlange"] if v["id"] == d["folge"]), None)
                    if video is None:
                        raise ServiceValidationError("Dieses Video steht nicht mehr in der Warteschlange.")
                    wahl = (video["serie"], video["id"])
            else:
                kennung = self._serie(d["serie"])["id"] if d.get("serie") else ""
            if not self._tv()["status"]:
                raise ServiceValidationError("Dafür muss in den Einstellungen der Karte der Fernseher auch bei Google Cast "
                                             "ausgewählt sein – nur so ist das Ende einer Folge zu erkennen.")
            self._reihe = {"serie": kennung, "gespielt": set(), "verlauf": [], "aktuell": ("", ""), "startet": False, "lebt": 0.0,
                           "rest": None, "lief": False, "zu_ende": False, "vorher": ""}
        elif aktion != "weiter":
            raise ServiceValidationError("Aktion: start, weiter oder stopp.")
        elif not self._reihe:
            raise ServiceValidationError("Es läuft gerade nichts nacheinander.")
        schlange = self._reihe["serie"] == SCHLANGE
        if (ergebnis := await self._reihe_weiter(self._reihe, wahl=wahl, von_vorn=bool(d.get("von_vorn")))) is None:
            self._reihe_beenden()
            raise ServiceValidationError("In der Warteschlange ist kein Video mehr, das noch nicht dran war." if schlange
                                         else "Es ist keine offene Folge mehr da.")
        return ergebnis

    # ------------------------------------------------------------ Vorherige und nächste Folge

    def _nachbar(self, serie_id: str, folge_id: str, richtung: int) -> dict[str, Any] | None:
        """Folge darunter (1) oder darüber (-1) in der Liste des Abos, ohne Ausgelassenes."""
        if serie_id == EINZELN:
            return None
        folgen = self._ansicht(self._serie(serie_id))["folgen"]
        i = next((i for i, f in enumerate(folgen) if f["id"] == folge_id), None)
        if i is None:
            return None
        return next((f for f in (folgen[i + 1:] if richtung > 0 else reversed(folgen[:i])) if not f["weg"]), None)

    def _nachbar_titel(self, serie_id: str, folge_id: str) -> dict[str, str]:
        return {name: (self._nachbar(serie_id, folge_id, n) or {}).get("titel") or ""
                for name, n in (("vorherige", -1), ("naechste", 1))}

    async def _d_wechseln(self, d: dict[str, Any]) -> dict[str, Any]:
        """Am Fernseher zur nächsten oder vorherigen Folge – bei „Nacheinander“ in dessen Reihenfolge."""
        richtung = d.get("richtung") or "naechste"
        if richtung not in ("naechste", "vorherige"):
            raise ServiceValidationError("Richtung: naechste oder vorherige.")
        if self._start_sperre.locked():
            raise ServiceValidationError("Es wird gerade schon eine Folge gestartet.")
        if r := self._reihe:
            if richtung == "naechste":
                return await self._d_nacheinander({"aktion": "weiter"})
            if len(r["verlauf"]) < 2:
                raise ServiceValidationError("Das ist die erste Folge.")
            return await self._reihe_weiter(r, zurueck=True) or {}
        s = self._sitzung
        if not s:
            raise ServiceValidationError("Am Fernseher läuft gerade keine Folge aus deinen Abos.")
        if not (f := self._nachbar(s.serie, s.folge, 1 if richtung == "naechste" else -1)):
            raise ServiceValidationError("Das ist die letzte Folge der Liste." if richtung == "naechste"
                                         else "Das ist die erste Folge der Liste.")
        return await self._d_abspielen({"serie": s.serie, "folge": f["id"]})

    # ------------------------------------------------------------ Serien und Stand

    def _alle(self) -> list[dict[str, Any]]:
        """Alle Abos und dahinter die Videos der Warteschlange, die in keinem Abo stehen."""
        return [*self.daten["serien"], self.daten["einzeln"]]

    def _quelle(self, kennung: Any) -> dict[str, Any]:
        return self.daten["einzeln"] if kennung == EINZELN else self._serie(kennung)

    def _serie(self, kennung: Any) -> dict[str, Any]:
        serien = self.daten["serien"]
        if not kennung and serien:
            return max(serien, key=lambda s: s.get("zuletzt") or "")
        for s in serien:
            if kennung in (s["id"], s.get("name")):
                return s
        raise ServiceValidationError("Diese Serie gibt es nicht." if kennung else "Es ist noch keine Serie angelegt.")

    def _folge(self, serie_id: str, folge_id: str) -> dict[str, Any] | None:
        serie = next((s for s in self._alle() if s["id"] == serie_id), None)
        return next((f for f in (serie or {}).get("folgen") or [] if f["id"] == folge_id), None)

    def _stand_setzen(self, serie_id: str, folge_id: str, **werte: Any) -> None:
        serie = self._quelle(serie_id)
        jetzt = dt_util.utcnow().isoformat(timespec="seconds")
        stand = serie.setdefault("stand", {}).setdefault(folge_id, {})
        if werte.get("gesehen") and not stand.get("gesehen"):  # nur beim Wechsel: zurückgeholte bleiben auch im Abspann drin
            self._schlange_weg({folge_id}, "gesehen")
        stand.update(werte)
        self._voll.pop(serie["id"], None)
        if "stelle" in werte or "gesehen" in werte:
            stand["zeit"] = jetzt
            serie["zuletzt"] = jetzt

    # ------------------------------------------------------------ Folgenlisten holen

    async def _regelmaessig(self, _jetzt: datetime | None = None) -> None:
        """Jede Minute: Sind alle Abos wieder fällig? Dazwischen nur neue und solche mit Fehler."""
        if not self._schluessel or self._holt:
            return
        jetzt = dt_util.utcnow()
        minuten = self.daten["minuten"] and max(self.daten["minuten"], self._mindestens())
        alle = bool(minuten) and self._alle_am() <= (jetzt - timedelta(minutes=minuten)).isoformat(timespec="seconds")
        pause = timedelta(minutes=min(minuten or WIEDERHOLEN_MINUTEN, WIEDERHOLEN_MINUTEN))
        faellig = [s for s in self.daten["serien"] if (alle or s.get("wartet") or (minuten and s.get("fehler")))
                   and (s["id"] not in self._versuch or jetzt - self._versuch[s["id"]] >= pause)]
        if faellig:
            await self._holen(faellig, alle=alle)

    def _mindestens(self) -> int:
        """Kürzester Abstand in Minuten, mit dem das Tageskontingent des Schlüssels reicht."""
        abrufe = sum(1 if s.get("art") != "playlist" else 2 * math.ceil(len(s.get("folgen") or [0]) / 50)
                     for s in self.daten["serien"])
        return max(5, math.ceil(1440 * abrufe / ABRUFE_AM_TAG))

    def _alle_am(self) -> str:
        """Wann zuletzt alle Abos geholt wurden (bis 1.5 nicht gespeichert: das am längsten nicht geholte zählt)."""
        return self.daten["alle_am"] or min((s["aktualisiert"] for s in self.daten["serien"] if s.get("aktualisiert")),
                                            default="")

    async def _holen(self, serien: list[dict[str, Any]], *, alle: bool = False) -> list[str]:
        """Mehrere Abos gleichzeitig holen. Ein einzelnes wartet nicht auf die anderen."""
        youtube = YouTube(self.hass, self._schluessel)
        beginn = dt_util.utcnow().isoformat(timespec="seconds")
        vorher = [(s.get("folgen"), s.get("fehler"), s.get("wartet")) for s in serien]
        for serie in serien:
            self._versuch[serie["id"]] = dt_util.utcnow()
            self._holt[serie["id"]] = self._holt.get(serie["id"], 0) + 1
        async_dispatcher_send(self.hass, SIGNAL_NEU)
        ergebnisse = await asyncio.gather(*(self._eine_holen(youtube, s, beginn, einzeln=len(serien) == 1)
                                            for s in serien), return_exceptions=True)
        fehler = []
        for serie, e in zip(serien, ergebnisse, strict=True):
            if isinstance(e, BaseException):
                _LOGGER.error("„%s“ konnte nicht geholt werden", serie.get("name") or serie["link"], exc_info=e)
                e = f"{serie.get('name') or serie['link']}: unerwarteter Fehler ({type(e).__name__})"
            if e:
                fehler.append(e)
        if alle and len(fehler) < len(serien):
            self.daten["alle_am"] = dt_util.utcnow().isoformat(timespec="seconds")
        if any(s.get("folgen") is not f or (s.get("fehler"), s.get("wartet")) != (e, w)
               for s, (f, e, w) in zip(serien, vorher, strict=True)):
            self._speichern(bald=True)
        else:  # nichts Neues: die große Datei nicht jedes Mal neu schreiben
            async_dispatcher_send(self.hass, SIGNAL_NEU)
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
                if folgen is alte:  # nichts Neues
                    await self._texte_sichern(youtube)
                    serie.update(fehler="", wartet=False, aktualisiert=dt_util.utcnow().isoformat(timespec="seconds"))
                    return ""
            else:
                folgen = await youtube.folgen(quelle, serie["reihenfolge"])
                ganz_am = jetzt.isoformat(timespec="seconds")
            # Während des Ladens umsortiert? Dann gilt die neue Reihenfolge
            folgen = logik.sortieren(folgen, serie["reihenfolge"])
        except QuellenFehler as err:
            serie["fehler"] = str(err)
            return f"{serie.get('name') or serie['link']}: {err}"
        await self._texte_sichern(youtube)
        # Verschwundene Videos fallen heraus; ihr Stand bleibt gespeichert, falls sie wiederkommen
        serie.update(quelle=quelle, art=quelle["art"], folgen=folgen, bild=quelle["bild"], fehler="", wartet=False,
                     ganz_am=ganz_am, aktualisiert=dt_util.utcnow().isoformat(timespec="seconds"))
        serie["name"] = serie.get("name") or quelle["name"]
        self._voll.pop(serie["id"], None)
        return ""

    # ------------------------------------------------------------ Beschreibungen für die Suche

    async def _texte_sichern(self, youtube: YouTube) -> None:
        texte, youtube.beschreibungen = youtube.beschreibungen, {}
        if texte:
            await self.hass.async_add_executor_job(self._texte.merken, texte)

    async def _texte_nachholen(self, _jetzt: datetime | None = None, *, warten: float = 0) -> None:
        """Beschreibungen, die noch fehlen (Videos aus der Zeit vor 1.4), nach und nach holen: 50 je Abruf."""
        if self._texte_holt:
            return
        self._texte_holt = True
        try:
            await asyncio.sleep(warten)
            if not self._schluessel:
                return
            ids = list(dict.fromkeys(f["id"] for s in self.daten["serien"] for f in s.get("folgen") or []))
            fehlt = await self.hass.async_add_executor_job(self._texte.fehlende, ids)
            youtube = YouTube(self.hass, self._schluessel)
            for i in range(0, len(fehlt), 50):
                await youtube.beschreibungen_holen(fehlt[i:i + 50])
                await self._texte_sichern(youtube)
                await asyncio.sleep(0.3)
        except QuellenFehler as err:
            _LOGGER.info("Beschreibungen später weiter holen: %s", err)
        finally:
            self._texte_holt = False

    async def async_suchen(self, kennung: str, text: str) -> dict[str, Any]:
        """Treffer in den Beschreibungen eines Abos; ``fehlen``: so viele Beschreibungen sind noch nicht da."""
        titel = {f["id"]: f["titel"] for f in self._ansicht(self._serie(kennung))["folgen"]}
        treffer = await self.hass.async_add_executor_job(self._texte.suchen, titel, text)
        fehlt = await self.hass.async_add_executor_job(self._texte.fehlende, titel)
        return {"treffer": treffer, "fehlen": len(fehlt)}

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
        await self._zugang_sichern()
        async_dispatcher_send(self.hass, SIGNAL_NEU)
        self._versuch.clear()
        if schluessel:
            self.entry.async_create_background_task(self.hass, self._regelmaessig(), "pebs_youtube_serien_holen")
        return ""

    # ------------------------------------------------------------ Eigene Playlists bei YouTube

    @property
    def playlists(self) -> dict[str, Any]:
        p = self._playlists
        return {"konto": self._konto.ansicht, "holt": self._playlists_holt, "am": p["am"], "fehler": p["fehler"],
                "doppelt": p["doppelt"], "liste": [{k: v for k, v in x.items() if k != "videos"} for x in p["liste"]]}

    def playlist_voll(self, kennung: str) -> dict[str, Any]:
        for p in self._playlists["liste"]:
            if p["id"] == kennung:
                return p
        raise ServiceValidationError("Diese Playlist gibt es nicht mehr.")

    async def async_konto(self, aktion: str, client_id: str = "", client_secret: str = "", adresse: str = ""
                          ) -> str:
        """Verbinden, Playlists holen, Verbinden abbrechen oder trennen. Gibt einen Fehlertext zurück."""
        if aktion == "verbinden":
            try:
                self._konto.beginnen(client_id, client_secret)
            except QuellenFehler as err:
                return str(err)
        elif aktion == "abschliessen":
            try:
                await self._konto.abschliessen(adresse)
            except QuellenFehler as err:
                return str(err)
            self.entry.async_create_background_task(self.hass, self._playlists_holen(), "pebs_youtube_serien_playlists")
        elif aktion == "abbrechen":
            self._konto.abbrechen()
            async_dispatcher_send(self.hass, SIGNAL_NEU)
        elif aktion == "trennen":
            self._playlists = {"am": "", "liste": [], "doppelt": [], "fehler": ""}
            await self._playlist_ablage.async_remove()
            await self._konto.trennen()
        elif aktion == "holen":
            return await self._playlists_holen()
        else:
            return "Aktion: verbinden, abschliessen, abbrechen, trennen oder holen."
        return ""

    async def _playlists_faellig(self, _jetzt: datetime | None = None) -> None:
        grenze = (dt_util.utcnow() - timedelta(hours=PLAYLISTS_STUNDEN)).isoformat(timespec="seconds")
        if self._konto.verbunden and self._playlists["am"] <= grenze:
            await self._playlists_holen()

    async def _playlists_holen(self) -> str:
        """Alle Playlists mit ihren Videos. Bei einem Fehler bleibt der alte Stand."""
        if self._playlists_holt:
            return ""
        self._playlists_holt = True
        async_dispatcher_send(self.hass, SIGNAL_NEU)
        fehler = ""
        try:
            youtube = YouTube(self.hass, zugriff=self._konto.zugriff)
            liste = await youtube.meine_playlists()
            gleichzeitig = asyncio.Semaphore(GLEICHZEITIG)

            async def videos(p: dict[str, Any]) -> None:
                async with gleichzeitig:
                    try:
                        p["videos"] = await youtube.playlist_videos(p["id"]) if p["anzahl"] else []
                    except QuellenFehler as err:
                        if err.grund != "playlistNotFound":
                            raise
                        p["videos"] = []  # eben erst gelöscht

            await asyncio.gather(*(videos(p) for p in liste))
            doppelt = await self.hass.async_add_executor_job(logik.playlists_doppelt, liste)
            if self._konto.verbunden:  # inzwischen getrennt? Dann nichts behalten
                self._playlists = {"am": dt_util.utcnow().isoformat(timespec="seconds"), "liste": liste, "doppelt": doppelt,
                                   "fehler": ""}
                await self._playlist_ablage.async_save(self._playlists)
        except QuellenFehler as err:
            fehler = self._playlists["fehler"] = str(err)
        finally:
            self._playlists_holt = False
            async_dispatcher_send(self.hass, SIGNAL_NEU)
        return fehler

    # ------------------------------------------------------------ Dienste

    async def async_dienst(self, name: str, d: dict[str, Any]) -> dict[str, Any]:
        return await {
            DIENST_ABSPIELEN: self._d_abspielen, DIENST_AKTUALISIEREN: self._d_aktualisieren,
            DIENST_ALLE_GESEHEN: self._d_alle_gesehen, DIENST_EINSTELLUNGEN: self._d_einstellungen,
            DIENST_FOLGE_AENDERN: self._d_folge, DIENST_LISTE_AENDERN: self._d_liste_aendern,
            DIENST_LISTE_ANLEGEN: self._d_liste_anlegen, DIENST_LISTE_ENTFERNEN: self._d_liste_entfernen,
            DIENST_LISTE_VIDEOS: self._d_liste_videos, DIENST_NACHEINANDER: self._d_nacheinander,
            DIENST_SCHLANGE: self._d_schlange,
            DIENST_SERIE_AENDERN: self._d_serie, DIENST_SERIE_ENTFERNEN: self._d_entfernen,
            DIENST_SERIE_HINZUFUEGEN: self._d_hinzufuegen, DIENST_WECHSELN: self._d_wechseln,
        }[name](d)

    async def _d_abspielen(self, d: dict[str, Any]) -> dict[str, Any]:
        if self._start_sperre.locked():
            raise ServiceValidationError("Es wird gerade schon eine Folge gestartet.")
        r = self._reihe
        if r and r["serie"] == SCHLANGE:  # nur dazwischengeschoben: danach geht es mit der Warteschlange weiter
            serie = self._quelle(d.get("serie"))
            folge = str(d.get("folge") or self._ansicht(serie)["naechste"])
            if self._folge(serie["id"], folge):
                return await self._reihe_weiter(r, wahl=(serie["id"], folge), von_vorn=bool(d.get("von_vorn"))) or {}
        self._reihe_beenden()  # wer selbst eine Folge wählt, will nur diese
        async with self._start_sperre:
            return await self._abspielen(d)

    async def _abspielen(self, d: dict[str, Any], *, einschalten: bool = True) -> dict[str, Any]:
        serie = self._quelle(d.get("serie"))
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
            if not einschalten:
                raise HomeAssistantError("Der Fernseher ist inzwischen aus.")
            await self.hass.services.async_call("media_player", "turn_on", {"entity_id": tv["start"]}, blocking=True)
            for _ in range(START_WARTEN_SEKUNDEN):
                await asyncio.sleep(1)
                if (z := self.hass.states.get(tv["start"])) and z.state not in ("off", "standby", "unavailable"):
                    break
            else:
                raise HomeAssistantError("Der Fernseher ist nicht angegangen. Bitte einschalten und noch einmal tippen.")
            await asyncio.sleep(4)  # der Startbildschirm nimmt Links erst nach einem Moment an
        alt, stand_tv = self._sitzung, self._tv_stand()
        vorher = logik.norm(stand_tv.titel) if stand_tv else ""
        if alt and alt.folge == folge_id or vorher in (logik.norm(folge["titel"]), logik.norm(folge["original"])):
            vorher = ""  # dieselbe Folge noch einmal
        self._sitzung = logik.Sitzung(serie["id"], folge_id, folge["dauer"], ziel=float(stelle), selbst=True,
                                      beginn=dt_util.utcnow().timestamp(), vorher=vorher)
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
        fehler = await self._holen([self._serie(d["serie"])] if d.get("serie") else list(self.daten["serien"]),
                                   alle=not d.get("serie"))
        return {"fehler": fehler}

    async def _d_einstellungen(self, d: dict[str, Any]) -> dict[str, Any]:
        if "minuten" in d:
            text = str(d["minuten"]).strip().removesuffix(".0")
            minuten = int(text) if text.isascii() and text.isdigit() else -1
            mindestens = self._mindestens()
            if minuten and not mindestens <= minuten <= 10080:
                raise ServiceValidationError(f"Bitte eine Zahl von {mindestens} bis 10080 Minuten eintragen (0: nie von selbst). "
                                             f"Öfter reicht bei deinen Abos das Tageskontingent von YouTube nicht.")
        if "filter" in d and d["filter"] not in FILTER:
            raise ServiceValidationError(f"Standardansicht: {', '.join(FILTER)}.")
        if "minuten" in d:
            self.daten["minuten"] = minuten
        if "filter" in d:
            self.daten["filter"] = d["filter"]
        if {"tv_start", "tv_status", "tv_ton"} & d.keys():
            self._tv_einstellen(d)
        self._speichern(bald=True)
        return {"tv": self._tv(), "minuten": self.daten["minuten"], "filter": self.daten["filter"]}

    def _tv_einstellen(self, d: dict[str, Any]) -> None:
        for feld, auswahl in (("tv_start", lambda: self._auswahl("androidtv_remote")),
                              ("tv_status", lambda: self._auswahl("cast")), ("tv_ton", self._auswahl_ton)):
            if feld not in d:
                continue
            wert = str(d[feld] or "")
            if wert and wert != self.daten["tv"].get(feld.removeprefix("tv_")) and wert not in {a["id"] for a in auswahl()}:
                raise ServiceValidationError(f"„{wert}“ ist kein passender Fernseher.")
            self.daten["tv"][feld.removeprefix("tv_")] = wert
        if "tv_start" in d or "tv_status" in d:
            self._sitzung = None
            self._reihe_beenden()
            self._tv_beobachten()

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
        if "in_allen" in d:
            serie["in_allen"] = bool(d["in_allen"])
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
        self._schlange_umziehen(serie)
        self.daten["serien"].remove(serie)
        andere = {f["id"] for s in self.daten["serien"] for f in s.get("folgen") or []}
        await self.hass.async_add_executor_job(
            self._texte.weg, [f["id"] for f in serie.get("folgen") or [] if f["id"] not in andere])
        self._sperren.pop(serie["id"], None)
        self._voll.pop(serie["id"], None)
        if self._sitzung and self._sitzung.serie == serie["id"]:
            self._sitzung = None
        self._speichern(bald=True)
        return {"entfernt": serie["id"]}

    async def _d_folge(self, d: dict[str, Any]) -> dict[str, Any]:
        serie = self._quelle(d.get("serie"))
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
        """Alle offenen Folgen eines Abos oder aller Abos (ohne die mit ausgeschaltetem ``in_allen``) abhaken, mit ``ungesehen`` alle gesehenen eines Abos wieder
        öffnen; ``rueckgaengig`` nimmt das letzte Mal zurück."""
        gesehen = not d.get("ungesehen")
        if d.get("rueckgaengig"):
            return self._alle_gesehen_zurueck()
        if not d.get("serie") and not d.get("alle"):
            raise ServiceValidationError("Bitte ein Abo angeben oder „alle“ einschalten.")
        if not gesehen and not d.get("serie"):
            raise ServiceValidationError("„Ungesehen“ geht nur für ein einzelnes Abo.")
        serien = [self._serie(d["serie"])] if d.get("serie") else self._reihe_serien("")
        jetzt = dt_util.utcnow()
        zeit = jetzt.isoformat()
        alt: list[tuple[str, str, dict[str, Any] | None]] = []
        for serie in serien:
            stand = serie.setdefault("stand", {})
            for f in self._ansicht(serie)["folgen"]:
                if f["weg"] or f["gesehen"] == gesehen:
                    continue
                vorher = stand.get(f["id"])
                alt.append((serie["id"], f["id"], vorher))
                # „zuletzt“ bleibt: Abhaken ist kein Schauen, „Weiterschauen“ soll dieselbe Serie meinen
                stand[f["id"]] = {**(vorher or {}), "gesehen": gesehen, "stelle": 0, "zeit": zeit}
        if alt:
            self._rueck = {"serie": serien[0]["id"] if d.get("serie") else "", "zeit": jetzt, "marke": zeit, "alt": alt,
                           "gesehen": gesehen}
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
