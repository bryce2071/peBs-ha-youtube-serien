"""Knopf „Weiterschauen“: startet die nächste Folge der zuletzt geschauten Serie am Fernseher."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DIENST_ABSPIELEN, DOMAIN
from .sensor import geraet


async def async_setup_entry(hass: HomeAssistant, entry: Any, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([Weiterschauen(entry.runtime_data, entry.entry_id)])


class Weiterschauen(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "weiterschauen"
    _attr_icon = "mdi:play-circle"

    def __init__(self, kern: Any, entry_id: str) -> None:
        self._kern = kern
        self._attr_unique_id = f"{entry_id}_weiterschauen"
        self._attr_device_info = geraet(entry_id)
        self.entity_id = f"button.{DOMAIN}_weiterschauen"

    async def async_press(self) -> None:
        await self._kern.async_dienst(DIENST_ABSPIELEN, {})
