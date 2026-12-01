
"""Media player entities for the WyreStorm HDMI Matrix."""

import asyncio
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

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SOURCE_MAP = {
    "Input 1": "hdmiin1",
    "Input 2": "hdmiin2",
    "Input 3": "hdmiin3",
    "Input 4": "hdmiin4",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the four WyreStorm output entities."""

    host = entry.data[CONF_HOST]
    base_name = entry.data[CONF_NAME]

    async_add_entities(
        [
            WyreStormOutputZone(host, base_name, zone_id, entry)
            for zone_id in range(1, 5)
        ]
    )


class WyreStormOutputZone(MediaPlayerEntity):
    """Representation of one WyreStorm matrix output."""

    _attr_should_poll = False

    def __init__(
        self,
        host: str,
        base_name: str,
        zone_id: int,
        entry: ConfigEntry,
    ) -> None:
        """Initialize an output zone."""

        self._host = host
        self._base_name = base_name
        self._zone_id = zone_id
        self._entry = entry
        self._current_source = None

        self._attr_unique_id = (
            f"{entry.entry_id}_zone_{zone_id}"
        )
        self._attr_name = f"Zone {zone_id}"
        self._attr_supported_features = (
            MediaPlayerEntityFeature.SELECT_SOURCE
        )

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
    def state(self) -> MediaPlayerState:
        """The matrix is assumed to remain powered on."""

        return MediaPlayerState.ON

    @property
    def source(self) -> str | None:
        """Return the last successfully transmitted source."""

        return self._current_source

    @property
    def source_list(self) -> list[str]:
        """Return available HDMI inputs."""

        return list(SOURCE_MAP)

    async def async_select_source(self, source: str) -> None:
        """Route an HDMI input to this output."""

        if source not in SOURCE_MAP:
            _LOGGER.error("Invalid WyreStorm source: %s", source)
            return

        input_command = SOURCE_MAP[source]

        # Preserve the original command format from this integration.
        command = (
            f"SET SW {input_command} hdbtout{self._zone_id}"
        )

        success = await self._async_send_command(command)

        if success:
            # This is optimistic state until hardware polling is implemented.
            self._current_source = source
            self.async_write_ha_state()

    async def _async_send_command(self, command: str) -> bool:
        """Send a command to the matrix over TCP port 23."""

        writer = None

        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, 23),
                timeout=2.5,
            )

            writer.write(f"{command}\r\n".encode("ascii"))
            await asyncio.wait_for(writer.drain(), timeout=2.5)

            _LOGGER.debug(
                "Sent WyreStorm command to %s: %s",
                self._host,
                command,
            )

            return True

        except (OSError, asyncio.TimeoutError) as err:
            _LOGGER.error(
                "Unable to send WyreStorm command to %s: %s",
                self._host,
                err,
            )
            return False

        finally:
            if writer is not None:
                writer.close()

                try:
                    await writer.wait_closed()
                except OSError:
                    pass
