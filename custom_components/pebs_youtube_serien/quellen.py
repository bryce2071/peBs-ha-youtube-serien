"""Folgenlisten über die offizielle YouTube Data API (kostenloser eigener Schlüssel)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import logik
from .const import API_URL

MAX_SEITEN = 400  # 20.000 Videos – mehr gibt YouTube je Liste nicht heraus


class QuellenFehler(Exception):
    """YouTube hat nicht oder mit einem Fehler geantwortet. ``grund``: Kennung von YouTube."""

    def __init__(self, text: str, grund: str = "") -> None:
        super().__init__(text)
        self.grund = grund


TEXTE = {
    "API_KEY_INVALID": "Der YouTube-Schlüssel ist ungültig.",
    "accessNotConfigured": "Im Google-Projekt ist die „YouTube Data API v3“ noch nicht aktiviert.",
    "SERVICE_DISABLED": "Im Google-Projekt ist die „YouTube Data API v3“ noch nicht aktiviert.",
    "API_KEY_SERVICE_BLOCKED": "Der Schlüssel ist nicht für die „YouTube Data API v3“ freigegeben.",
    "quotaExceeded": "Das Tageskontingent des YouTube-Schlüssels ist aufgebraucht – morgen geht es weiter.",
    "ipRefererBlocked": "Der Schlüssel ist auf andere Adressen beschränkt.",
    "playlistNotFound": "Playlist nicht gefunden oder privat.",
}


def _fehler(status: int, daten: Any) -> QuellenFehler:
    fehler = daten.get("error") if isinstance(daten, dict) else None
    fehler = fehler if isinstance(fehler, dict) else {}
    gruende = [str(e.get("reason") or "") for k in ("details", "errors") for e in fehler.get(k) or []
               if isinstance(e, dict)]
    grund = next((g for g in gruende if g in TEXTE), next((g for g in gruende if g), ""))
    return QuellenFehler(TEXTE.get(grund, f"YouTube antwortet mit Fehler {status}{f' ({grund})' if grund else ''}."),
                         grund or str(status))


class YouTube:
    def __init__(self, hass: HomeAssistant, schluessel: str = "",
                 zugriff: Callable[[], Awaitable[str]] | None = None) -> None:
        """Mit ``schluessel`` für Öffentliches, mit ``zugriff`` (Token des Kontos) auch für eigene, private Playlists."""
        self._hass = hass
        self._zugriff = zugriff
        self._schluessel = schluessel
        self.beschreibungen: dict[str, str] = {}  # beim Holen der Folgen mitgelesen; der Kern leert sie

    async def _holen(self, teil: str, **parameter: Any) -> dict[str, Any]:
        sitzung = async_get_clientsession(self._hass)
        kopf = {"Authorization": f"Bearer {await self._zugriff()}"} if self._zugriff else {"X-Goog-Api-Key": self._schluessel}
        try:
            # Schlüssel im Kopf statt in der Adresse, damit er in keinem Protokoll landet
            async with sitzung.get(f"{API_URL}/{teil}", params={k: str(v) for k, v in parameter.items()},
                                   headers=kopf,
                                   timeout=aiohttp.ClientTimeout(total=25)) as antwort:
                try:
                    daten = await antwort.json(content_type=None)
                except ValueError:
                    daten = {}
                if antwort.status != 200:
                    raise _fehler(antwort.status, daten)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise QuellenFehler(f"YouTube ist nicht erreichbar ({type(err).__name__}).") from err
        return daten if isinstance(daten, dict) else {}

    async def pruefen(self) -> None:
        await self._holen("videoCategories", part="id", regionCode="DE")

    async def quelle(self, art: str, wert: str) -> dict[str, Any]:
        """Link auflösen → {art, kanal_id, playlist, name, bild}."""
        if art == "video":
            eintraege = (await self._holen("videos", part="snippet", id=wert)).get("items") or []
            if not eintraege:
                raise QuellenFehler("Dieses Video gibt es nicht (mehr) oder es ist privat.")
            art, wert = "kanal", eintraege[0]["snippet"]["channelId"]
        if art == "playlist":
            eintraege = (await self._holen("playlists", part="snippet", id=wert, hl="de")).get("items") or []
            if not eintraege:
                raise QuellenFehler("Playlist nicht gefunden oder privat.", "playlistNotFound")
            kopf = eintraege[0]["snippet"]
            name = (kopf.get("localized") or {}).get("title") or kopf.get("title") or ""
            return {"art": "playlist", "kanal_id": kopf.get("channelId") or "", "playlist": wert,
                    "name": f"{kopf.get('channelTitle') or ''} – {name}".strip(" –"), "bild": _bild(kopf)}
        filter_ = {"handle": "forHandle", "benutzer": "forUsername", "kanal": "id"}[art]
        eintraege = (await self._holen("channels", part="snippet,contentDetails", **{filter_: wert})).get("items") or []
        if not eintraege:
            raise QuellenFehler("Diesen Kanal gibt es nicht.")
        kanal = eintraege[0]
        return {"art": "kanal", "kanal_id": kanal["id"], "name": kanal["snippet"].get("title") or "",
                "playlist": kanal["contentDetails"]["relatedPlaylists"]["uploads"], "bild": _bild(kanal["snippet"])}

    async def video(self, kennung: str) -> tuple[dict[str, Any], str]:
        """Ein einzelnes Video als Folge und der Name seines Kanals."""
        eintraege = (await self._holen("videos", part="snippet,contentDetails", id=kennung, hl="de")).get("items") or []
        if not eintraege:
            raise QuellenFehler("Dieses Video gibt es nicht (mehr) oder es ist privat.")
        if (folge := logik.folge_aus(eintraege[0], set())) is None:
            raise QuellenFehler("Dieses Video lässt sich noch nicht abspielen (Livestream oder Premiere).")
        return folge, str((eintraege[0].get("snippet") or {}).get("channelTitle") or "")

    async def meine_playlists(self) -> list[dict[str, Any]]:
        """Alle Playlists des verbundenen Kontos, ohne Videos. „Später ansehen“ gibt YouTube nicht heraus."""
        aus: dict[str, dict[str, Any]] = {}
        seite = ""
        for _ in range(MAX_SEITEN):
            mehr = {"pageToken": seite} if seite else {}
            daten = await self._holen("playlists", part="snippet,contentDetails,status", mine="true", maxResults=50, **mehr)
            for e in daten.get("items") or []:
                kopf = e.get("snippet") or {}
                aus[str(e["id"])] = {
                    "id": str(e["id"]), "name": str(kopf.get("title") or ""), "angelegt": str(kopf.get("publishedAt") or ""),
                    "anzahl": int((e.get("contentDetails") or {}).get("itemCount") or 0), "bild": _bild(kopf),
                    "sicht": str((e.get("status") or {}).get("privacyStatus") or "")}
            seite = str(daten.get("nextPageToken") or "")
            if not seite:
                break
        return list(aus.values())

    async def playlist_videos(self, playlist: str) -> list[dict[str, str]]:
        """Videos einer Playlist in ihrer Reihenfolge, auch doppelte. ``da``: noch abspielbar."""
        aus: list[dict[str, Any]] = []
        seite = ""
        for _ in range(MAX_SEITEN):
            mehr = {"pageToken": seite} if seite else {}
            daten = await self._holen("playlistItems", part="snippet", playlistId=playlist, maxResults=50, **mehr)
            for e in daten.get("items") or []:
                kopf = e.get("snippet") or {}
                aus.append({"id": str((kopf.get("resourceId") or {}).get("videoId") or ""), "titel": str(kopf.get("title") or ""),
                            "kanal": str(kopf.get("videoOwnerChannelTitle") or ""),
                            "da": bool(kopf.get("videoOwnerChannelTitle"))})
            seite = str(daten.get("nextPageToken") or "")
            if not seite:
                break
        return aus

    async def _liste(self, playlist: str, bekannt: set[str] | None = None) -> list[str]:
        """Video-Kennungen der Liste. Mit ``bekannt`` nur bis zur ersten Seite, auf der ein bekanntes Video steht."""
        ids: list[str] = []
        seite = ""
        for _ in range(MAX_SEITEN):
            mehr = {"pageToken": seite} if seite else {}
            daten = await self._holen("playlistItems", part="contentDetails", playlistId=playlist, maxResults=50, **mehr)
            ids += [str((e.get("contentDetails") or {}).get("videoId") or "") for e in daten.get("items") or []]
            seite = str(daten.get("nextPageToken") or "")
            if not seite or (bekannt and not bekannt.isdisjoint(ids)):
                break
        return list(dict.fromkeys(i for i in ids if i))

    async def neue_folgen(self, quelle: dict[str, Any], alte: list[dict[str, Any]], reihenfolge: str
                          ) -> list[dict[str, Any]]:
        """Nur neue Videos eines Kanals dazuholen (seine Liste beginnt mit dem neuesten) – meist ein einziger Abruf."""
        bekannt = {f["id"] for f in alte}
        neu = [i for i in await self._liste(quelle["playlist"], bekannt) if i not in bekannt]
        if not neu:
            return alte
        return logik.sortieren([*alte, *await self._einzelheiten(quelle, neu, bekannt)], reihenfolge)

    async def folgen(self, quelle: dict[str, Any], reihenfolge: str) -> list[dict[str, Any]]:
        return logik.sortieren(await self._einzelheiten(quelle, await self._liste(quelle["playlist"])), reihenfolge)

    async def _einzelheiten(self, quelle: dict[str, Any], ids: list[str], bekannt: set[str] | None = None
                            ) -> list[dict[str, Any]]:
        shorts: set[str] = set()
        if quelle["art"] == "kanal":
            try:  # Shorts-Liste des Kanals; gibt es sie nicht, zählt nur die Länge
                shorts = set(await self._liste("UUSH" + quelle["kanal_id"][2:], bekannt))
            except QuellenFehler as err:
                if err.grund == "quotaExceeded":
                    raise
        folgen = []
        for i in range(0, len(ids), 50):
            daten = await self._holen("videos", part="snippet,contentDetails", id=",".join(ids[i:i + 50]), hl="de",
                                      maxResults=50)
            folgen += [f for v in daten.get("items") or [] if (f := logik.folge_aus(v, shorts))]
            self._beschreibungen_lesen(daten)
        plaetze = {v: n for n, v in enumerate(ids)}
        for f in folgen:
            f["platz"] = plaetze.get(f["id"], len(ids))
        return folgen

    def _beschreibungen_lesen(self, daten: dict[str, Any]) -> None:
        for v in daten.get("items") or []:
            kopf = v.get("snippet") or {}
            # Übersetzte Beschreibung und Original, beides ist durchsuchbar
            texte = dict.fromkeys(str(t or "").strip() for t in ((kopf.get("localized") or {}).get("description"),
                                                                kopf.get("description")))
            self.beschreibungen[str(v.get("id") or "")] = "\n\n".join(t for t in texte if t)

    async def beschreibungen_holen(self, ids: list[str]) -> None:
        """Höchstens 50 Videos (ein Abruf). Gibt es eines nicht mehr, bleibt sein Text leer."""
        self.beschreibungen |= dict.fromkeys(ids, "")
        self._beschreibungen_lesen(await self._holen("videos", part="snippet", id=",".join(ids), hl="de",
                                                     maxResults=50))


def _bild(kopf: dict[str, Any]) -> str:
    bilder = kopf.get("thumbnails") or {}
    return str((bilder.get("medium") or bilder.get("default") or {}).get("url") or "")
