"""Media player entities for the WyreStorm HDMI matrix."""

from __future__ import annotations

import logging

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
)
from homeassistant.components.media_player.const import MediaPlayerState
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import WyreStormCoordinator

_LOGGER = logging.getLogger(__name__)

SOURCE_MAP = {
    "Input 1": 1,
    "Input 2": 2,
    "Input 3": 3,
    "Input 4": 4,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the four WyreStorm output entities."""
    coordinator: WyreStormCoordinator = hass.data[DOMAIN][entry.entry_id]
    base_name = entry.data.get(CONF_NAME, entry.title)
    host = entry.data[CONF_HOST]

    async_add_entities(
        [
            WyreStormOutputZone(coordinator, host, base_name, output, entry)
            for output in range(1, 5)
        ]
    )


class WyreStormOutputZone(CoordinatorEntity[WyreStormCoordinator], MediaPlayerEntity):
    """Representation of one WyreStorm matrix output."""

    _attr_should_poll = False
    _attr_supported_features = MediaPlayerEntityFeature.SELECT_SOURCE

    def __init__(
        self,
        coordinator: WyreStormCoordinator,
        host: str,
        base_name: str,
        output: int,
        entry: ConfigEntry,
    ) -> None:
        """Initialize an output zone."""
        super().__init__(coordinator)
        self._host = host
        self._base_name = base_name
        self._output = output
        self._entry = entry

        self._attr_unique_id = f"{entry.entry_id}_output_{output}"
        self._attr_name = f"Output {output}"

    @property
    def device_info(self) -> DeviceInfo:
        """Return information about the physical matrix."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._base_name,
            manufacturer="WyreStorm",
            model="MX-0404-HDBT-H2A-KIT",
            configuration_url=f"http://{self._host}",
        )

    @property
    def available(self) -> bool:
        """Report whether the matrix routing state is available."""
        return self.coordinator.last_update_success

    @property
    def state(self) -> MediaPlayerState:
        """The matrix is a powered device; routing is its controllable state."""
        return MediaPlayerState.ON

    @property
    def source(self) -> str | None:
        """Return the input currently routed to this output."""
        input_num = (self.coordinator.data or {}).get(self._output)
        if input_num is None:
            return None
        return f"Input {input_num}"

    @property
    def source_list(self) -> list[str]:
        """Return available HDMI inputs."""
        return list(SOURCE_MAP)

    async def async_select_source(self, source: str) -> None:
        """Route the selected HDMI input to this output."""
        input_num = SOURCE_MAP.get(source)
        if input_num is None:
            _LOGGER.error("Invalid WyreStorm source selected: %s", source)
            return

        try:
            await self.coordinator.async_set_route(input_num, self._output)
        except Exception:
            _LOGGER.exception(
                "Unable to route input %s to output %s",
                input_num,
                self._output,
            )
            await self.coordinator.async_request_refresh()
