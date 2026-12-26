"""peBs YouTube-Serien – YouTube-Kanäle und Playlists der Reihe nach als Serie schauen.

Link angeben → Liste ab der ältesten Folge; Antippen startet die Folge am Fernseher (Android TV Remote). Die Stelle
schreibt die Integration über Google Cast mit: „Weiterschauen“ macht dort weiter, zu Ende gesehene Folgen werden
abgehakt. Karte ``custom:pebs-youtube-serien-karte`` (wird automatisch auf allen Dashboards geladen).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import (
    DIENST_EINSTELLUNGEN,
    DIENST_SERIE_ENTFERNEN,
    DIENSTE,
    DOMAIN,
    KARTE_URL,
    NAME,
    SIGNAL_NEU,
    SIGNAL_STELLE,
    SPEICHER_PLAYLISTS,
    SPEICHER_SCHLUESSEL,
    SPEICHER_VERSION,
    SPEICHER_ZUGANG,
    STATIC_URL,
    TEXTE_DATEI,
    WS_ABO,
    WS_DATEN,
    WS_KONTO,
    WS_LISTE,
    WS_PLAYLIST,
    WS_PLAYLISTS,
    WS_SCHLUESSEL,
    WS_SERIE,
    WS_SUCHE,
)
from .kern import SerienKern
from .texte import Beschreibungen

PLATFORMS = [Platform.BUTTON, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
NUR_ADMIN = {DIENST_EINSTELLUNGEN, DIENST_SERIE_ENTFERNEN}
_DIENST_SCHEMA = vol.Schema({}, extra=vol.ALLOW_EXTRA)  # geprüft wird im Kern

type SerienConfigEntry = ConfigEntry[SerienKern]


def _geladen(hass: HomeAssistant) -> SerienKern | None:
    for eintrag in hass.config_entries.async_entries(DOMAIN):
        if eintrag.state is ConfigEntryState.LOADED:
            return eintrag.runtime_data
    return None


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienste und Websocket-Befehle einmalig anmelden (sie greifen auf den geladenen Eintrag zu)."""

    async def _ausfuehren(call: ServiceCall) -> ServiceResponse:
        kern = _geladen(hass)
        if kern is None:
            raise ServiceValidationError(f"{NAME} ist nicht eingerichtet oder noch nicht geladen.")
        if call.service in NUR_ADMIN and call.context.user_id:
            benutzer = await hass.auth.async_get_user(call.context.user_id)
            if not (benutzer and benutzer.is_admin):
                raise Unauthorized(context=call.context)
        return await kern.async_dienst(call.service, dict(call.data))

    for name in DIENSTE:
        hass.services.async_register(DOMAIN, name, _ausfuehren, schema=_DIENST_SCHEMA,
                                     supports_response=SupportsResponse.OPTIONAL)
    for befehl in (ws_daten, ws_serie, ws_liste, ws_suche, ws_abonnieren, ws_schluessel, ws_playlists, ws_playlist,
                   ws_konto):
        websocket_api.async_register_command(hass, befehl)
    return True


def _kern_oder_fehler(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
                      ) -> SerienKern | None:
    kern = _geladen(hass)
    if kern is None:
        connection.send_error(msg["id"], "nicht_geladen", f"{NAME} ist nicht eingerichtet oder noch nicht geladen.")
    return kern


@websocket_api.websocket_command({vol.Required("type"): WS_DATEN})
@callback
def ws_daten(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if kern := _kern_oder_fehler(hass, connection, msg):
        connection.send_result(msg["id"], kern.ansicht)


@websocket_api.websocket_command({vol.Required("type"): WS_SERIE, vol.Required("serie"): str})
@callback
def ws_serie(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if not (kern := _kern_oder_fehler(hass, connection, msg)):
        return
    try:
        connection.send_result(msg["id"], kern.serie_voll(msg["serie"]))
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "unbekannt", str(err))


@websocket_api.websocket_command({vol.Required("type"): WS_LISTE, vol.Required("liste"): str})
@callback
def ws_liste(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if not (kern := _kern_oder_fehler(hass, connection, msg)):
        return
    try:
        connection.send_result(msg["id"], kern.liste_voll(msg["liste"]))
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "unbekannt", str(err))


@websocket_api.websocket_command({vol.Required("type"): WS_SUCHE, vol.Required("serie"): str,
                                  vol.Required("text"): str})
@websocket_api.async_response
async def ws_suche(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if not (kern := _kern_oder_fehler(hass, connection, msg)):
        return
    try:
        connection.send_result(msg["id"], await kern.async_suchen(msg["serie"], msg["text"][:200]))
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "unbekannt", str(err))


@websocket_api.websocket_command({vol.Required("type"): WS_ABO})
@callback
def ws_abonnieren(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Meldet der Karte jede Änderung (die Karte holt dann die Daten neu)."""

    @callback
    def neu() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {"neu": True}))

    @callback
    def stelle() -> None:
        if kern := _geladen(hass):
            connection.send_message(websocket_api.event_message(msg["id"], {"laeuft": kern.laeuft}))

    abmelden = [async_dispatcher_connect(hass, SIGNAL_NEU, neu), async_dispatcher_connect(hass, SIGNAL_STELLE, stelle)]

    @callback
    def alle_abmelden() -> None:
        for ab in abmelden:
            ab()

    connection.subscriptions[msg["id"]] = alle_abmelden
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): WS_SCHLUESSEL, vol.Required("schluessel"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_schluessel(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """YouTube-Schlüssel prüfen und speichern. Er wird nie wieder ausgegeben."""
    kern = _kern_oder_fehler(hass, connection, msg)
    if kern is None:
        return
    if fehler := await kern.async_schluessel_setzen(msg["schluessel"]):
        connection.send_error(msg["id"], "ungueltig", fehler)
        return
    connection.send_result(msg["id"], {"schluessel": kern.ansicht["schluessel"]})


@websocket_api.websocket_command({vol.Required("type"): WS_PLAYLISTS})
@websocket_api.require_admin
@callback
def ws_playlists(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if kern := _kern_oder_fehler(hass, connection, msg):
        connection.send_result(msg["id"], kern.playlists)


@websocket_api.websocket_command({vol.Required("type"): WS_PLAYLIST, vol.Required("playlist"): str})
@websocket_api.require_admin
@callback
def ws_playlist(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if not (kern := _kern_oder_fehler(hass, connection, msg)):
        return
    try:
        connection.send_result(msg["id"], kern.playlist_voll(msg["playlist"]))
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "unbekannt", str(err))


@websocket_api.websocket_command({vol.Required("type"): WS_KONTO, vol.Required("aktion"): str,
                                  vol.Optional("client_id", default=""): str,
                                  vol.Optional("client_secret", default=""): str,
                                  vol.Optional("adresse", default=""): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_konto(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Google-Konto. Bewusst kein Dienst: Der Clientschlüssel soll nicht im Ereignisverlauf stehen."""
    if (kern := _kern_oder_fehler(hass, connection, msg)) is None:
        return
    if fehler := await kern.async_konto(msg["aktion"], msg["client_id"], msg["client_secret"], msg["adresse"]):
        connection.send_error(msg["id"], "konto", fehler)
        return
    connection.send_result(msg["id"], kern.playlists)


async def async_setup_entry(hass: HomeAssistant, entry: SerienConfigEntry) -> bool:
    kern = SerienKern(hass, entry)
    await kern.async_laden()
    entry.runtime_data = kern
    entry.async_on_unload(kern.async_stop)
    await _karte_anmelden(hass)
    entry.async_on_unload(lambda: _karte_abmelden(hass))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await kern.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SerienConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: SerienConfigEntry) -> None:
    await Store(hass, SPEICHER_VERSION, SPEICHER_SCHLUESSEL).async_remove()
    await Store(hass, SPEICHER_VERSION, SPEICHER_ZUGANG).async_remove()
    await Store(hass, SPEICHER_VERSION, SPEICHER_PLAYLISTS).async_remove()
    await hass.async_add_executor_job(Beschreibungen(hass.config.path(TEXTE_DATEI)).loeschen)


async def _karte_anmelden(hass: HomeAssistant) -> None:
    """Karte ausliefern und auf allen Dashboards laden (keine Dashboard-Ressource nötig)."""
    merker = hass.data.setdefault(DOMAIN, {})
    if not merker.get("statisch"):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), True)]
        )
        merker["statisch"] = True
    frontend.add_extra_js_url(hass, KARTE_URL)
    merker["karte"] = True


def _karte_abmelden(hass: HomeAssistant) -> None:
    merker = hass.data.setdefault(DOMAIN, {})
    if merker.pop("karte", False):
        frontend.remove_extra_js_url(hass, KARTE_URL)
