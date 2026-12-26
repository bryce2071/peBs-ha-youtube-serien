"""Anmeldung am eigenen Google-Konto (Client-Typ „Desktopanwendung“) – nur mit Leserecht für YouTube.

Nach dem Erlauben landet der Browser auf einer leeren Seite; deren Adresse mit dem einmaligen Code kommt in die Karte.

Kennung, Clientschlüssel und Token liegen im selben privaten Speicher wie der YouTube-Schlüssel und werden nie ausgegeben.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Awaitable, Callable
from datetime import timedelta
import hashlib
import logging
import secrets
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import GOOGLE_ANMELDEN, GOOGLE_RECHT, GOOGLE_URL, GOOGLE_ZURUECK
from .quellen import QuellenFehler

_LOGGER = logging.getLogger(__name__)

TEXTE = {
    "invalid_client": "Client-ID oder Clientschlüssel stimmen nicht.",
    "access_denied": "Der Zugriff wurde bei Google abgelehnt.",
    "client_user_mismatch": "Bitte mit dem Google-Konto anmelden, mit dem der Zugang angelegt wurde.",
    "invalid_grant": "Die Anmeldung bei Google ist abgelaufen. Bitte neu verbinden.",
}


class Konto:
    def __init__(self, hass: HomeAssistant, sichern: Callable[[], Awaitable[None]], melden: Callable[[], None]) -> None:
        self._hass = hass
        self._sichern = sichern
        self._melden = melden
        self.daten: dict[str, str] = {}  # client_id, client_secret, token
        self._zugriff = ("", dt_util.utcnow())  # Zugriffstoken und wie lange es gilt
        self._sperre = asyncio.Lock()
        self._anmeldung: dict[str, str] | None = None  # begonnen, aber noch nicht abgeschlossen
        self._fehler = ""

    @property
    def verbunden(self) -> bool:
        return bool(self.daten.get("token"))

    @property
    def ansicht(self) -> dict[str, Any]:
        return {"verbunden": self.verbunden, "eingetragen": bool(self.daten.get("client_id")), "fehler": self._fehler,
                "anmelden": self._anmeldung["adresse"] if self._anmeldung else ""}

    async def _senden(self, teil: str, **felder: str) -> dict[str, Any]:
        """Antwort von Google; ``error`` steht bei Fehlern darin."""
        try:
            async with async_get_clientsession(self._hass).post(f"{GOOGLE_URL}/{teil}", data=felder,
                                                                timeout=aiohttp.ClientTimeout(total=25)) as antwort:
                try:
                    daten = await antwort.json(content_type=None)
                except ValueError:
                    daten = None
                daten = daten if isinstance(daten, dict) else {}
                if antwort.status != 200:
                    daten["error"] = str(daten.get("error") or daten.get("error_code") or antwort.status)
                return daten
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise QuellenFehler(f"Google ist nicht erreichbar ({type(err).__name__}).") from err

    @staticmethod
    def _text(fehler: str) -> str:
        return TEXTE.get(fehler, f"Google meldet einen Fehler ({fehler}).")

    def beginnen(self, client_id: str, client_secret: str) -> None:
        """Link zur Anmeldung vorbereiten. Ohne Angaben gelten die gespeicherten."""
        kennung = client_id.strip() or self.daten.get("client_id", "")
        geheim = client_secret.strip() or ("" if client_id.strip() else self.daten.get("client_secret", ""))
        if not kennung or not geheim:
            raise QuellenFehler("Bitte Client-ID und Clientschlüssel eintragen.")
        if not kennung.endswith(".apps.googleusercontent.com"):
            raise QuellenFehler("Die Client-ID endet auf „.apps.googleusercontent.com“. Sind die Felder vertauscht?")
        merkmal, pruefer = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
        probe = base64.urlsafe_b64encode(hashlib.sha256(pruefer.encode()).digest()).rstrip(b"=").decode()
        adresse = f"{GOOGLE_ANMELDEN}?" + urlencode({
            "client_id": kennung, "redirect_uri": GOOGLE_ZURUECK, "response_type": "code", "scope": GOOGLE_RECHT,
            "access_type": "offline", "prompt": "consent", "state": merkmal, "code_challenge": probe,
            "code_challenge_method": "S256"})
        self._fehler = ""
        self._anmeldung = {"client_id": kennung, "client_secret": geheim, "merkmal": merkmal, "pruefer": pruefer,
                           "adresse": adresse}
        self._melden()

    async def abschliessen(self, adresse: str) -> None:
        """Die Adresse, auf der Google am Ende landet, enthält den einmaligen Code."""
        if not (a := self._anmeldung):
            raise QuellenFehler("Bitte zuerst auf „Verbinden“ tippen.")
        try:
            fragen = parse_qs(urlparse(adresse.strip()).query)
        except ValueError:
            fragen = {}
        if fehler := (fragen.get("error") or [""])[0]:
            raise QuellenFehler(self._text(fehler))
        code = (fragen.get("code") or [""])[0]
        if not code:
            raise QuellenFehler("In dieser Adresse steht kein Code. Bitte die ganze Adresse kopieren, sie beginnt mit "
                                "„127.0.0.1“ oder „http://127.0.0.1“.")
        if (fragen.get("state") or [""])[0] != a["merkmal"]:
            raise QuellenFehler("Diese Adresse gehört zu einer früheren Anmeldung. Bitte den Link noch einmal öffnen.")
        d = await self._senden("token", client_id=a["client_id"], client_secret=a["client_secret"], code=code,
                               code_verifier=a["pruefer"], redirect_uri=GOOGLE_ZURUECK, grant_type="authorization_code")
        if fehler := str(d.get("error") or ""):
            raise QuellenFehler("Der Code ist abgelaufen oder schon benutzt. Bitte den Link noch einmal öffnen."
                                if fehler == "invalid_grant" else self._text(fehler))
        if GOOGLE_RECHT not in str(d.get("scope") or GOOGLE_RECHT).split():
            raise QuellenFehler("Der Lesezugriff auf YouTube wurde nicht erlaubt. Bitte den Link noch einmal öffnen und "
                                "den Haken bei YouTube setzen.")
        if not d.get("refresh_token"):
            raise QuellenFehler("Google hat keinen dauerhaften Zugriff geschickt. Bitte den Link noch einmal öffnen.")
        self.daten = {"client_id": a["client_id"], "client_secret": a["client_secret"], "token": str(d["refresh_token"])}
        self._anmeldung = None
        self._merken(d)
        await self._sichern()
        self._melden()

    def abbrechen(self) -> None:
        self._anmeldung = None

    def _merken(self, d: dict[str, Any]) -> None:
        self._zugriff = (str(d.get("access_token") or ""),
                         dt_util.utcnow() + timedelta(seconds=int(d.get("expires_in") or 0) - 120))

    async def zugriff(self) -> str:
        """Gültiges Zugriffstoken, bei Bedarf erneuert."""
        async with self._sperre:
            if self._zugriff[0] and dt_util.utcnow() < self._zugriff[1]:
                return self._zugriff[0]
            if not self.verbunden:
                raise QuellenFehler("Das Google-Konto ist nicht verbunden.")
            d = await self._senden("token", client_id=self.daten["client_id"], client_secret=self.daten["client_secret"],
                                   refresh_token=self.daten["token"], grant_type="refresh_token")
            if fehler := str(d.get("error") or ""):
                if fehler == "invalid_grant":  # abgelaufen oder bei Google entzogen
                    self.daten.pop("token", None)
                    self._fehler = self._text(fehler)
                    await self._sichern()
                    self._melden()
                raise QuellenFehler(self._text(fehler))
            self._merken(d)
            return self._zugriff[0]

    async def trennen(self) -> None:
        """Zugriff bei Google widerrufen und alles vergessen."""
        token = self.daten.get("token")
        self.daten, self._anmeldung, self._fehler, self._zugriff = {}, None, "", ("", dt_util.utcnow())
        await self._sichern()
        self._melden()
        if token:
            try:
                await self._senden("revoke", token=token)
            except QuellenFehler as err:
                _LOGGER.warning("Der Zugriff ließ sich bei Google nicht widerrufen: %s", err)
