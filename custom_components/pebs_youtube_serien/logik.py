"""Reine Logik ohne Home Assistant: Links lesen, Folgen aufbereiten, nächste Folge, Wiedergabe am TV verfolgen."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from typing import Any
import unicodedata
from urllib.parse import parse_qs, unquote, urlparse

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
KANAL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
REIHENFOLGEN = ("datum", "datum_neu", "playlist", "playlist_rueckwaerts")
SHORT_SEKUNDEN = 60


def link_lesen(text: Any) -> tuple[str, str] | None:
    """Kanal, Playlist oder Video aus einem YouTube-Link (oder @Name): (Art, Wert) oder None."""
    text = str(text or "").strip()
    if re.fullmatch(r"@[\w.\-·]{2,60}", text):
        return "handle", text
    if KANAL_ID.fullmatch(text):
        return "kanal", text
    if not re.match(r"https?://", text, re.I):
        text = f"https://{text}"
    try:
        url = urlparse(text)
        host = (url.hostname or "").lower()
    except ValueError:
        return None
    teile = [unquote(t) for t in url.path.split("/") if t]
    fragen = parse_qs(url.query)
    if host == "youtu.be":
        return ("video", teile[0]) if teile and VIDEO_ID.fullmatch(teile[0]) else None
    if host != "youtube.com" and not host.endswith(".youtube.com"):
        return None
    liste = (fragen.get("list") or [""])[0]
    if re.fullmatch(r"[A-Za-z0-9_-]{10,64}", liste) and not liste.startswith("RD"):
        return "playlist", liste
    video = (fragen.get("v") or [""])[0]
    if VIDEO_ID.fullmatch(video):
        return "video", video
    if not teile:
        return None
    if teile[0].startswith("@"):
        return "handle", teile[0]
    if len(teile) > 1:
        if teile[0] == "channel" and KANAL_ID.fullmatch(teile[1]):
            return "kanal", teile[1]
        if teile[0] == "user":
            return "benutzer", teile[1]
        if teile[0] in ("shorts", "live", "embed") and VIDEO_ID.fullmatch(teile[1]):
            return "video", teile[1]
    return None


def video_aus(text: Any) -> str:
    """Video-Kennung aus einem Link, auch wenn dieser zusätzlich eine Playlist nennt. Leer: kein Video."""
    if (gelesen := link_lesen(text)) is None:
        return ""
    if gelesen[0] == "video":
        return gelesen[1]
    m = re.search(r"[?&]v=([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", str(text))
    return m.group(1) if m else ""


def dauer_sekunden(iso: Any) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", str(iso or ""))
    if not m:
        return 0
    tage, std, minuten, sek = (int(x or 0) for x in m.groups())
    return tage * 86400 + std * 3600 + minuten * 60 + sek


def zeit_lesen(wert: Any) -> int | None:
    """Sekunden oder „12:34“ bzw. „1:02:03“ → Sekunden."""
    if isinstance(wert, (int, float)) and not isinstance(wert, bool):
        return max(0, int(wert))
    text = str(wert or "").strip()
    if not re.fullmatch(r"\d{1,5}(:[0-5]?\d){0,2}", text):
        return None
    sekunden = 0
    for teil in text.split(":"):
        sekunden = sekunden * 60 + int(teil)
    return sekunden


def norm(text: Any) -> str:
    zerlegt = unicodedata.normalize("NFKD", str(text or "")).casefold()
    return "".join(z for z in zerlegt if z.isalnum())


def folge_aus(video: dict[str, Any], shorts: set[str]) -> dict[str, Any] | None:
    """Antwort von videos.list → Folge. None: (noch) nicht abspielbar (Premiere, laufender Livestream)."""
    kopf = video.get("snippet") or {}
    dauer = dauer_sekunden((video.get("contentDetails") or {}).get("duration"))
    vid = str(video.get("id") or "")
    if not VIDEO_ID.fullmatch(vid) or not dauer or kopf.get("liveBroadcastContent") in ("live", "upcoming"):
        return None
    original = str(kopf.get("title") or "")
    titel = str((kopf.get("localized") or {}).get("title") or original)
    return {"id": vid, "titel": titel, "original": original, "datum": str(kopf.get("publishedAt") or ""),
            "dauer": dauer, "short": vid in shorts or dauer <= SHORT_SEKUNDEN}


def sortieren(folgen: Iterable[dict[str, Any]], reihenfolge: str) -> list[dict[str, Any]]:
    if reihenfolge in ("playlist", "playlist_rueckwaerts"):
        return sorted(folgen, key=lambda f: f.get("platz", 10**6), reverse=reihenfolge != "playlist")
    return sorted(folgen, key=lambda f: (f["datum"], f["id"]), reverse=reihenfolge == "datum_neu")


def reihenfolge_fuer(art: str, reihenfolge: str) -> str:
    """Kanäle haben nur die Reihenfolge nach Datum (ihre Upload-Liste beginnt mit dem neuesten Video)."""
    if art == "kanal":
        return {"playlist": "datum_neu", "playlist_rueckwaerts": "datum"}.get(reihenfolge, reihenfolge)
    return reihenfolge


AEHNLICH = 0.88  # so ähnlich müssen zwei Namen mindestens sein
GEMEINSAM = 0.8  # so viel der kleineren Playlist muss auch in der größeren stehen


def playlists_doppelt(playlists: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gruppen von Playlists, die wohl doppelt sind: gleicher oder ähnlicher Name oder großteils dieselben Videos."""
    namen = [norm(p["name"]) for p in playlists]
    ziffern = [re.sub(r"\D+", " ", p["name"]).split() for p in playlists]
    videos = [{v["id"] for v in p.get("videos") or [] if v["id"]} for p in playlists]
    gruppe = list(range(len(playlists)))

    def kopf(i: int) -> int:
        while gruppe[i] != i:
            i = gruppe[i]
        return i

    paare = []
    for i, name in enumerate(namen):
        vergleich = SequenceMatcher(None, "", name, autojunk=False)
        for j in range(i):
            grund = ""
            if name and name == namen[j]:
                grund = "name"
            # „Teil 1“ und „Teil 2“ sind nicht doppelt
            elif min(len(name), len(namen[j])) >= 5 and ziffern[i] == ziffern[j]:
                vergleich.set_seq1(namen[j])
                if vergleich.real_quick_ratio() >= AEHNLICH and vergleich.quick_ratio() >= AEHNLICH \
                        and vergleich.ratio() >= AEHNLICH:
                    grund = "aehnlich"
            kleiner = min(len(videos[i]), len(videos[j]))
            inhalt = kleiner >= 3 and len(videos[i] & videos[j]) >= GEMEINSAM * kleiner
            if grund or inhalt:
                paare.append((i, {g for g in (grund, "inhalt" if inhalt else "") if g}))
                gruppe[kopf(i)] = kopf(j)
    gruende: dict[int, set[str]] = {}
    for i, g in paare:
        gruende.setdefault(kopf(i), set()).update(g)
    aus = []
    for k, g in gruende.items():
        drin = sorted((i for i in range(len(playlists)) if kopf(i) == k), key=lambda i: (-playlists[i]["anzahl"], namen[i]))
        aus.append({"ids": [playlists[i]["id"] for i in drin], "gruende": [x for x in ("name", "aehnlich", "inhalt") if x in g]})
    return sorted(aus, key=lambda x: next(namen[i] for i, p in enumerate(playlists) if p["id"] == x["ids"][0]))


def fertig_ab(dauer: float) -> float:
    """Ab hier gilt eine Folge als gesehen: Rest höchstens 5 % (mindestens 20 s, höchstens 90 s)."""
    return max(0.0, dauer - min(90.0, max(20.0, dauer * 0.05)))


def serie_ansicht(serie: dict[str, Any]) -> dict[str, Any]:
    """Folgen mit Stand und die nächste Folge. „Nächste“: zuletzt angefangene, sonst die erste offene nach der
    zuletzt gesehenen, sonst die erste offene. Bei „Neueste zuerst“: die neueste offene.

    Nummern und Serienstart zählen immer ab der ältesten Folge, auch bei „Neueste zuerst“."""
    neu_zuerst = serie.get("reihenfolge") == "datum_neu"
    stand = serie.get("stand") or {}
    worte = [w for w in (norm(x) for x in serie.get("ohne_worte") or []) if w]
    start = serie.get("start_ab") or ""
    alle = serie.get("folgen") or []
    if neu_zuerst:
        alle = alle[::-1]
    start_nr = next((i for i, f in enumerate(alle) if f["id"] == start), 0)
    folgen = []
    nummer = 0
    for i, f in enumerate(alle):
        s = stand.get(f["id"]) or {}
        weg = ""
        if s.get("uebersprungen"):
            weg = "von Hand"
        elif s.get("uebersprungen") is None:
            if i < start_nr:
                weg = "vor dem Serienstart"
            elif f.get("short") and not serie.get("shorts"):
                weg = "Short"
            elif any(w in norm(f["titel"]) or w in norm(f["original"]) for w in worte):
                weg = "Titelwort"
        if not weg:
            nummer += 1
        folgen.append({"id": f["id"], "titel": f["titel"], "datum": f["datum"], "dauer": f["dauer"],
                       "nr": 0 if weg else nummer, "weg": weg, "gesehen": bool(s.get("gesehen")),
                       "stelle": int(s.get("stelle") or 0), "geschaetzt": bool(s.get("geschaetzt")),
                       "zeit": s.get("zeit") or ""})
    if neu_zuerst:
        folgen.reverse()
    drin = [f for f in folgen if not f["weg"]]
    offen = [f for f in drin if not f["gesehen"]]
    angefangen = [f for f in offen if f["stelle"] > 0 and f["zeit"]]
    gesehen = [(f["zeit"], i) for i, f in enumerate(drin) if f["gesehen"] and f["zeit"]]
    naechste = None
    letzte = max(gesehen) if gesehen else ("", -1)
    if angefangen:
        kandidat = max(angefangen, key=lambda f: f["zeit"])
        if kandidat["zeit"] >= letzte[0]:
            naechste = kandidat
    if naechste is None and neu_zuerst:
        naechste = offen[0] if offen else None
    elif naechste is None:
        naechste = next((f for f in drin[letzte[1] + 1:] if not f["gesehen"]), None) or (offen[0] if offen else None)
    neueste = max(drin or folgen, key=lambda f: f["datum"], default=None)
    return {"id": serie["id"], "name": serie.get("name") or "", "link": serie.get("link") or "",
            "bild": serie.get("bild") or "", "art": serie.get("art") or "",
            "kanal_id": (serie.get("quelle") or {}).get("kanal_id") or "", "wartet": bool(serie.get("wartet")),
            "fehler": serie.get("fehler") or "", "aktualisiert": serie.get("aktualisiert") or "",
            "reihenfolge": serie.get("reihenfolge") or "datum", "start_ab": start, "shorts": bool(serie.get("shorts")),
            "ohne_worte": serie.get("ohne_worte") or [], "in_allen": serie.get("in_allen", True),
            "zuletzt": serie.get("zuletzt") or "", "folgen": folgen,
            "hinzugefuegt": serie.get("hinzugefuegt") or "", "neueste": neueste, "naechste_folge": naechste,
            "naechste": naechste["id"] if naechste else "", "anzahl": len(drin), "gesehen": len(drin) - len(offen),
            "rest_sekunden": sum(max(0, f["dauer"] - f["stelle"]) for f in offen)}


# ---------------------------------------------------------------- Wiedergabe am TV

DAUER_TOLERANZ = 2.5


@dataclass
class TvStand:
    """Was der TV gerade meldet (Attribute des media_player)."""

    zustand: str
    titel: str = ""
    dauer: float = 0.0
    stelle: float | None = None  # auf „jetzt“ hochgerechnet
    app: str = ""

    @property
    def laeuft(self) -> bool:
        return self.zustand in ("playing", "buffering")

    @property
    def medium(self) -> bool:
        return self.zustand in ("playing", "paused", "buffering") and "youtube" in self.app.lower()


def passt(folge: dict[str, Any], tv: TvStand, *, gestartet: bool = False) -> bool:
    """Ist das, was der TV meldet, diese Folge? Die Video-Kennung meldet er nicht – nur Titel und Länge.

    Der Titel kann übersetzt sein. Haben wir die Folge selbst gestartet, reicht deshalb die passende Länge.
    """
    laenge = tv.dauer > 0 and abs(tv.dauer - folge["dauer"]) <= DAUER_TOLERANZ
    if tv.dauer > 0 and not laenge:
        return False  # zuerst die Länge: bei Tausenden Folgen viel schneller als der Titelvergleich
    titel = norm(tv.titel)
    gleich = bool(titel) and titel in (norm(folge["titel"]), norm(folge["original"]))
    if gestartet:
        return laenge or (gleich and not tv.dauer)
    return gleich and (laenge or not tv.dauer)


@dataclass
class Sitzung:
    """Eine laufende Wiedergabe. ``ziel``: hier sollte es weitergehen – bis dahin wird die gespeicherte Stelle nicht mit
    einer kleineren überschrieben (der TV meldet beim Start oft kurz 0)."""

    serie: str
    folge: str
    dauer: float
    ziel: float = 0.0
    selbst: bool = False  # aus Home Assistant gestartet
    beginn: float = 0.0
    vorher: str = ""  # Titel, der beim Start noch am TV stand – ein anderes Video, auch wenn es gleich lang ist
    titel: str = ""  # so nennt der TV diese Folge (kann übersetzt sein)
    stelle: float = 0.0
    gesehen_sek: float = 0.0
    letzter: float = 0.0
    lief: bool = False
    erkannt: bool = False
    gesprungen: bool = False
    fertig: bool = False
    geschaetzt: bool = False
    gemeldet: bool = False  # Karte kennt diese Wiedergabe schon

    SCHUTZ = 180.0

    def melden(self, tv: TvStand, jetzt: float) -> bool:
        """Neuen Stand übernehmen. True: Stelle darf gespeichert werden."""
        vergangen = max(0.0, jetzt - self.letzter) if self.letzter else 0.0
        if self.lief:
            self.gesehen_sek += min(vergangen, 60.0)
        if tv.stelle is not None:
            neu, self.geschaetzt = tv.stelle, False
        else:
            basis = self.stelle if self.erkannt else self.ziel
            neu, self.geschaetzt = basis + (min(vergangen, 60.0) if self.lief else 0.0), True
        self.erkannt = True
        self.titel = self.titel or norm(tv.titel)
        self.letzter, self.lief = jetzt, tv.laeuft
        neu = min(max(0.0, neu), self.dauer)
        if self.fertig:
            self.stelle = neu  # weiter verfolgen: „Nacheinander“ braucht das genaue Ende
            return False
        if self.ziel and neu < self.ziel - 15 and self.gesehen_sek < self.SCHUTZ:
            self.stelle = neu
            return False
        self.ziel = 0.0
        self.stelle = neu
        if neu >= fertig_ab(self.dauer):
            self.fertig = True
        return True

    def springen_noetig(self) -> bool:
        """Nach dem Start aus Home Assistant läuft die Folge deutlich vor der gespeicherten Stelle."""
        return (self.selbst and self.erkannt and not self.gesprungen and not self.geschaetzt and self.ziel > 30
                and self.gesehen_sek >= 4 and self.stelle < self.ziel - 15)
