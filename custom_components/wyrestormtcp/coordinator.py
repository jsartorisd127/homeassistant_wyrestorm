"""Shared routing coordinator for the WyreStorm matrix."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .client import WyreStormClient

_LOGGER = logging.getLogger(__name__)


class WyreStormCoordinator(DataUpdateCoordinator[dict[int, int]]):
    """Poll and distribute the routing state for all matrix outputs."""

    def __init__(self, hass: HomeAssistant, client: WyreStormClient) -> None:
        """Initialize the coordinator."""
        self.client = client
        super().__init__(
            hass,
            _LOGGER,
            name="WyreStorm matrix",
            update_interval=timedelta(seconds=10),
        )

    async def _async_update_data(self) -> dict[int, int]:
        """Fetch all four output routes in one matrix query."""
        try:
            return await self.client.async_get_routing()
        except Exception as err:
            raise UpdateFailed(f"Unable to read WyreStorm routing: {err}") from err

    async def async_set_route(self, input_num: int, output_num: int) -> None:
        """Set a route and publish the device-confirmed routing state."""
        try:
            routing = await self.client.async_set_route(input_num, output_num)
        except Exception as err:
            raise UpdateFailed(
                f"Unable to route input {input_num} to output {output_num}: {err}"
            ) from err

        self.async_set_updated_data(routing)
