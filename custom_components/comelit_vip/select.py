"""Selects: the Assist satellite's pipeline and pause, and the log level."""

from __future__ import annotations

from homeassistant.components.assist_pipeline.select import AssistPipelineSelect, VadSensitivitySelect
from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ComelitVipEntry
from .const import CONF_ENTRANCE, CONF_LOG_LEVEL, DOMAIN
from .debug import DEFAULT_LEVEL, LEVELS
from .entity import ComelitVipEntity
from .hub import ComelitVipHub


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ComelitVipEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the pipeline select and the pause select."""
    hub = entry.runtime_data
    pipeline = AssistPipelineSelect(hass, DOMAIN, hub.unique_id)
    pause = VadSensitivitySelect(hass, hub.unique_id)
    for entity in (pipeline, pause):
        entity._attr_has_entity_name = True
        entity._attr_device_info = DeviceInfo(**hub.device_info)
    entities = [pipeline, pause, ComelitVipLogLevel(hub, entry)]
    if hub.config is not None and len(hub.config.entrances) > 1:
        # With one entrance there is nothing to choose, and nothing changes.
        entities.append(ComelitVipEntrance(hub, entry))
    async_add_entities(entities)


class ComelitVipLogLevel(ComelitVipEntity, SelectEntity):
    """How much the integration logs. Kept in the options, so it survives a restart.

    It applies to the parts chosen in the options, or to all of them. The
    other parts stay at info, where every change of state carries its cause.
    """

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(LEVELS)  # noqa: RUF012
    _attr_translation_key = "log_level"
    # A debug tool: there, but not on the device page of a new installation until it is enabled.
    _attr_entity_registry_enabled_default = False

    def __init__(self, hub: ComelitVipHub, entry: ComelitVipEntry) -> None:
        """Initialize the entity."""
        super().__init__(hub, "log_level")
        self._entry = entry

    @property
    def available(self) -> bool:
        """Return True: the log is wanted most when the link is down."""
        return True

    @property
    def current_option(self) -> str:
        """Return the level in use."""
        return self._entry.options.get(CONF_LOG_LEVEL, DEFAULT_LEVEL)

    async def async_select_option(self, option: str) -> None:
        """Set the level. The options listener applies it."""
        self.hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_LOG_LEVEL: option})
        self.async_write_ha_state()


class ComelitVipEntrance(ComelitVipEntity, SelectEntity):
    """Which entrance the live view and a call of our own go to, on an installation with several.

    Kept in the options. Doors and actuators have buttons of their own and
    do not follow this.
    """

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "entrance"

    def __init__(self, hub: ComelitVipHub, entry: ComelitVipEntry) -> None:
        """Initialize the entity."""
        super().__init__(hub, "entrance")
        self._entry = entry

    def _labels(self) -> dict[str, str]:
        """Return the entrances by what they are called here: the installer's name, or the address with it."""
        entrances = self.hub.config.entrances if self.hub.config else []
        names = [name for name, _address in entrances]
        return {
            (name if name and names.count(name) == 1 else f"{name} {address}".strip()): address for name, address in entrances
        }

    @property
    def options(self) -> list[str]:
        """Return the entrances."""
        return list(self._labels())

    @property
    def current_option(self) -> str | None:
        """Return the entrance in use."""
        return next((label for label, address in self._labels().items() if address == self.hub.entrance), None)

    async def async_select_option(self, option: str) -> None:
        """Choose the entrance. Applied at once, and kept in the options."""
        address = self._labels()[option]
        self.hub.entrance_option = address
        self.hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_ENTRANCE: address})
        self.async_write_ha_state()
