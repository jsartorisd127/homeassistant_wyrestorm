
"""TCP client for the WyreStorm MX-0404-HDBT-H2A-KIT."""

from __future__ import annotations

import asyncio
import logging

_LOGGER = logging.getLogger(__name__)

PORT = 23
INPUTS = range(1, 5)
OUTPUTS = range(1, 5)


class WyreStormClient:
    """Persistent TCP connection to a WyreStorm matrix."""

    def __init__(self, host: str) -> None:
        self.host = host
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self._reader_task: asyncio.Task | None = None
        self._messages: asyncio.Queue[str] = asyncio.Queue()
        self._command_lock = asyncio.Lock()
        self._closed = False

    async def async_connect(self) -> None:
        """Open the persistent TCP connection."""
        if self.writer and not self.writer.is_closing():
            return

        self._closed = False

        self.reader, self.writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, PORT),
            timeout=5,
        )

        _LOGGER.info("Connected to WyreStorm at %s:%s", self.host, PORT)

        self._reader_task = asyncio.create_task(
            self._async_read_loop()
        )

    async def _async_read_loop(self) -> None:
        """Continuously read CR-terminated device responses."""
        try:
            while not self._closed and self.reader:
                data = await self.reader.readuntil(b"\r")

                line = data.decode(
                    "ascii", errors="replace"
                ).strip()

                if not line:
                    continue

                _LOGGER.debug("WyreStorm RX: %s", line)

                await self._messages.put(line)

        except asyncio.CancelledError:
            raise

        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            if not self._closed:
                _LOGGER.warning("WyreStorm connection lost")

        except Exception:
            _LOGGER.exception("WyreStorm receive error")

    async def _async_send(self, command: str) -> None:
        """Send one CR-terminated command."""
        if not self.writer or self.writer.is_closing():
            await self.async_connect()

        _LOGGER.debug("WyreStorm TX: %s", command)

        self.writer.write(command.encode("ascii") + b"\r")
        await self.writer.drain()

    @staticmethod
    def _parse_mp(line: str) -> tuple[int, int] | None:
        """Parse MP inX outY into (output, input)."""
        parts = line.split()

        if len(parts) != 3 or parts[0] != "MP":
            return None

        try:
            input_num = int(parts[1][2:]) if parts[1].startswith("in") else 0
            output_num = int(parts[2][3:]) if parts[2].startswith("out") else 0
        except ValueError:
            return None

        if input_num not in INPUTS or output_num not in OUTPUTS:
            return None

        return output_num, input_num

    async def async_get_routing(self) -> dict[int, int]:
        """Query and return all four output mappings."""
        async with self._command_lock:
            await self.async_connect()

            # Discard stale routing responses before requesting fresh state.
            while not self._messages.empty():
                self._messages.get_nowait()

            await self._async_send("GET MP all")

            routing: dict[int, int] = {}

            try:
                while len(routing) < 4:
                    line = await asyncio.wait_for(
                        self._messages.get(),
                        timeout=5,
                    )

                    parsed = self._parse_mp(line)

                    if parsed:
                        output_num, input_num = parsed
                        routing[output_num] = input_num

            except asyncio.TimeoutError:
                _LOGGER.warning(
                    "Incomplete WyreStorm routing response: %s",
                    routing,
                )

            if len(routing) != 4:
                raise ConnectionError(
                    f"Incomplete matrix status: {routing}"
                )

            return routing

    async def async_set_route(
        self, input_num: int, output_num: int
    ) -> dict[int, int]:
        """Switch an output and verify the resulting routing."""
        if input_num not in INPUTS:
            raise ValueError(f"Invalid input: {input_num}")

        if output_num not in OUTPUTS:
            raise ValueError(f"Invalid output: {output_num}")

        async with self._command_lock:
            await self.async_connect()

            command = f"SET SW in{input_num} out{output_num}"
            await self._async_send(command)

        # Confirm the actual routing rather than assuming success.
        return await self.async_get_routing()

    async def async_close(self) -> None:
        """Close the persistent connection."""
        self._closed = True

        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None

        if self.writer:
            self.writer.close()
            try:
                await self.writer.wait_closed()
            except (ConnectionError, OSError):
                pass

        self.reader = None
        self.writer = None
