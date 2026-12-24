"""Sensor: nächste Folge der zuletzt geschauten Serie – für Kacheln und Automationen."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, NAME, SIGNAL_NEU, VERSION


def geraet(entry_id: str) -> DeviceInfo:
    return DeviceInfo(identifiers={(DOMAIN, entry_id)}, name=NAME, manufacturer="peBs", model="YouTube-Serien",
                      entry_type=DeviceEntryType.SERVICE, sw_version=VERSION)


async def async_setup_entry(hass: HomeAssistant, entry: Any, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([NaechsteFolge(entry.runtime_data, entry.entry_id)])


class NaechsteFolge(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "naechste_folge"
    _attr_icon = "mdi:television-play"

    def __init__(self, kern: Any, entry_id: str) -> None:
        self._kern = kern
        self._attr_unique_id = f"{entry_id}_naechste_folge"
        self._attr_device_info = geraet(entry_id)
        self.entity_id = f"sensor.{DOMAIN}_naechste_folge"
        self._lesen()

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_NEU, self._neu))

    @callback
    def _neu(self) -> None:
        alt = (self._attr_native_value, self._attr_extra_state_attributes)
        self._lesen()
        if alt != (self._attr_native_value, self._attr_extra_state_attributes):
            self.async_write_ha_state()

    def _lesen(self) -> None:
        serien = self._kern.ansicht["serien"]
        serie = max(serien, key=lambda s: s["zuletzt"], default=None)
        folge = next((f for f in serie["folgen"] if f["id"] == serie["naechste"]), None) if serie else None
        self._attr_native_value = folge["titel"][:255] if folge else None
        self._attr_extra_state_attributes = {
            "serie": serie["name"], "nummer": folge["nr"], "minuten": round(folge["dauer"] / 60),
            "angefangen": folge["stelle"] > 0, "offen": serie["anzahl"] - serie["gesehen"],
        } if serie and folge else {}
