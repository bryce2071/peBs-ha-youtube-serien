"""Anmeldung am eigenen Google-Konto über den Geräte-Code (wie beim Fernseher) – nur mit Leserecht für YouTube.

Kennung, Clientschlüssel und Token liegen im selben privaten Speicher wie der YouTube-Schlüssel und werden nie ausgegeben.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
import logging
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import GOOGLE_RECHT, GOOGLE_URL
from .quellen import QuellenFehler

_LOGGER = logging.getLogger(__name__)

TEXTE = {
    "invalid_client": "Client-ID oder Clientschlüssel stimmen nicht, oder der Client hat nicht den Typ „Fernseher und "
                      "Geräte mit begrenzter Eingabe“.",
    "unauthorized_client": "Der Client hat nicht den Typ „Fernseher und Geräte mit begrenzter Eingabe“.",
    "access_denied": "Der Zugriff wurde bei Google abgelehnt. Im „Personal mode“ geht nur das Google-Konto, mit dem der "
                     "Zugang angelegt wurde.",
    "client_user_mismatch": "Bitte mit dem Google-Konto anmelden, mit dem der Zugang angelegt wurde.",
    "invalid_grant": "Die Anmeldung bei Google ist abgelaufen. Bitte neu verbinden.",
    "expired_token": "Der Code ist abgelaufen. Bitte noch einmal verbinden.",
}


class Konto:
    def __init__(self, hass: HomeAssistant, sichern: Callable[[], Awaitable[None]], melden: Callable[[], None]) -> None:
        self._hass = hass
        self._sichern = sichern
        self._melden = melden
        self.daten: dict[str, str] = {}  # client_id, client_secret, token
        self._zugriff = ("", dt_util.utcnow())  # Zugriffstoken und wie lange es gilt
        self._sperre = asyncio.Lock()
        self._code: dict[str, Any] | None = None
        self._fehler = ""

    @property
    def verbunden(self) -> bool:
        return bool(self.daten.get("token"))

    @property
    def ansicht(self) -> dict[str, Any]:
        c = self._code
        return {"verbunden": self.verbunden, "eingetragen": bool(self.daten.get("client_id")), "fehler": self._fehler,
                "code": {"code": c["user_code"], "adresse": c["adresse"], "bis": c["bis"].isoformat()} if c else None}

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

    async def beginnen(self, client_id: str, client_secret: str) -> dict[str, Any]:
        """Code holen, den man bei Google eingibt. Ohne Angaben gelten die gespeicherten. Danach ``warten`` starten."""
        kennung = client_id.strip() or self.daten.get("client_id", "")
        geheim = client_secret.strip() or ("" if client_id.strip() else self.daten.get("client_secret", ""))
        if not kennung or not geheim:
            raise QuellenFehler("Bitte Client-ID und Clientschlüssel eintragen.")
        d = await self._senden("device/code", client_id=kennung, scope=GOOGLE_RECHT)
        if d.get("error") or not d.get("device_code"):
            raise QuellenFehler(self._text(str(d.get("error") or "leere Antwort")))
        self._fehler = ""
        self._code = {"device_code": d["device_code"], "user_code": str(d.get("user_code") or ""), "client_id": kennung,
                      "client_secret": geheim, "adresse": _adresse(d.get("verification_url")),
                      "takt": max(5, int(d.get("interval") or 5)),
                      "bis": dt_util.utcnow() + timedelta(seconds=int(d.get("expires_in") or 1800))}
        self._melden()
        return self._code

    async def warten(self, code: dict[str, Any]) -> bool:
        """Nachfragen, bis der Code bei Google eingegeben ist. True: verbunden."""
        while self._code is code:
            await asyncio.sleep(code["takt"])
            if self._code is not code:
                return False  # abgebrochen oder neu begonnen
            if dt_util.utcnow() >= code["bis"]:
                return self._beenden(code, "expired_token")
            try:
                d = await self._senden("token", client_id=code["client_id"], client_secret=code["client_secret"],
                                       device_code=code["device_code"],
                                       grant_type="urn:ietf:params:oauth:grant-type:device_code")
            except QuellenFehler:
                continue  # Netz kurz weg
            if self._code is not code:
                return False
            fehler = str(d.get("error") or "")
            if fehler == "slow_down":
                code["takt"] += 5
            elif fehler and fehler != "authorization_pending":
                return self._beenden(code, fehler)
            elif d.get("refresh_token"):
                self.daten = {"client_id": code["client_id"], "client_secret": code["client_secret"],
                              "token": str(d["refresh_token"])}
                self._merken(d)
                await self._sichern()
                self._beenden(code)
                return True
        return False

    def _beenden(self, code: dict[str, Any], fehler: str = "") -> bool:
        if self._code is code:
            self._code = None
            self._fehler = self._text(fehler) if fehler else ""
            self._melden()
        return False

    def abbrechen(self) -> None:
        self._code = None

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
        self.daten, self._code, self._fehler, self._zugriff = {}, None, "", ("", dt_util.utcnow())
        await self._sichern()
        self._melden()
        if token:
            try:
                await self._senden("revoke", token=token)
            except QuellenFehler as err:
                _LOGGER.warning("Der Zugriff ließ sich bei Google nicht widerrufen: %s", err)


def _adresse(adresse: Any) -> str:
    """Nur eine Adresse von Google selbst als Link anbieten."""
    adresse = str(adresse or "")
    return adresse if adresse.startswith("https://www.google.com/") else "https://www.google.com/device"
