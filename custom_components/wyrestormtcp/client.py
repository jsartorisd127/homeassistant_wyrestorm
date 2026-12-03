"""TCP client for the WyreStorm MX-0404-HDBT-H2A-KIT."""

from __future__ import annotations

import asyncio
import logging

_LOGGER = logging.getLogger(__name__)

PORT = 23
INPUTS = range(1, 5)
OUTPUTS = range(1, 5)
RESPONSE_TIMEOUT = 5


class WyreStormClient:
    """Persistent, serialized TCP connection to a WyreStorm matrix."""

    def __init__(self, host: str) -> None:
        """Initialize the client."""
        self.host = host
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self._reader_task: asyncio.Task | None = None
        self._messages: asyncio.Queue[str] = asyncio.Queue()
        self._first_data_received = asyncio.Event()
        self._command_lock = asyncio.Lock()
        self._closed = False

    async def async_connect(self) -> None:
        """Open or restore the persistent TCP connection."""
        if (
            self.writer is not None
            and not self.writer.is_closing()
            and self._reader_task is not None
            and not self._reader_task.done()
        ):
            return

        await self._disconnect()
        self._closed = False

        self._first_data_received.clear()
        self.reader, self.writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, PORT),
            timeout=5,
        )
        _LOGGER.info("Connected to WyreStorm at %s:%s", self.host, PORT)
        self._reader_task = asyncio.create_task(self._async_read_loop())

        # The matrix sends a welcome banner immediately after accepting a
        # connection. Wait for that first data before issuing commands; sending
        # during startup can cause the first command to be ignored.
        try:
            await asyncio.wait_for(self._first_data_received.wait(), timeout=2)
            _LOGGER.debug("WyreStorm connection greeting received")
        except asyncio.TimeoutError:
            _LOGGER.warning(
                "No WyreStorm welcome data received within 2 seconds; "
                "continuing with command"
            )

    async def _async_read_loop(self) -> None:
        """Read response data in chunks and split on CR, LF, or CRLF.

        Some WyreStorm firmware/TCP terminal combinations frame responses
        differently. Reading only until CR can leave the receive buffer stuck
        forever when the device uses LF.
        """
        reader = self.reader
        buffer = bytearray()
        try:
            while not self._closed and reader is not None:
                chunk = await reader.read(1024)
                if not chunk:
                    raise ConnectionError("WyreStorm closed the TCP connection")

                self._first_data_received.set()
                _LOGGER.debug("WyreStorm RX raw: %r (hex=%s)", chunk, chunk.hex(" "))
                buffer.extend(chunk)

                # Treat CR and LF as delimiters and tolerate CRLF as one
                # terminator. Keep any incomplete trailing line for next read.
                while True:
                    positions = [
                        pos for pos in (buffer.find(b"\r"), buffer.find(b"\n"))
                        if pos >= 0
                    ]
                    if not positions:
                        break
                    split_at = min(positions)
                    raw_line = bytes(buffer[:split_at])
                    delimiter = buffer[split_at]
                    del buffer[: split_at + 1]
                    if delimiter == 13 and buffer[:1] == b"\n":
                        del buffer[:1]

                    line = raw_line.decode("ascii", errors="replace").strip()
                    if line:
                        _LOGGER.debug("WyreStorm RX: %s", line)
                        await self._messages.put(line)

                # Prevent an indefinitely growing buffer if a device emits
                # an unexpected unterminated response.
                if len(buffer) > 8192:
                    _LOGGER.warning(
                        "Discarding oversized unterminated WyreStorm response: %r",
                        bytes(buffer[:128]),
                    )
                    buffer.clear()
        except asyncio.CancelledError:
            raise
        except (asyncio.IncompleteReadError, ConnectionError, OSError) as err:
            if not self._closed:
                _LOGGER.warning("WyreStorm connection lost: %s", err)
        except Exception:
            if not self._closed:
                _LOGGER.exception("WyreStorm receive error")
        finally:
            if not self._closed and self.reader is reader:
                writer = self.writer
                self.reader = None
                self.writer = None
                if writer is not None:
                    writer.close()

    async def _disconnect(self) -> None:
        """Cancel the reader and close any existing socket."""
        task = self._reader_task
        self._reader_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        writer = self.writer
        self.reader = None
        self.writer = None
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass

    async def _async_send(self, command: str) -> None:
        """Send one ASCII command terminated by CRLF (0x0D 0x0A)."""
        await self.async_connect()
        assert self.writer is not None

        _LOGGER.debug("WyreStorm TX: %s", command)
        self.writer.write(command.encode("ascii") + b"\r\n")
        await self.writer.drain()

    @staticmethod
    def _parse_mp(line: str) -> tuple[int, int] | None:
        """Parse 'MP inX outY' into (output, input)."""
        parts = line.split()
        if len(parts) != 3 or parts[0] != "MP":
            return None

        try:
            if not parts[1].startswith("in") or not parts[2].startswith("out"):
                return None
            input_num = int(parts[1][2:])
            output_num = int(parts[2][3:])
        except ValueError:
            return None

        if input_num not in INPUTS or output_num not in OUTPUTS:
            return None
        return output_num, input_num

    def _discard_queued_messages(self) -> None:
        """Discard unsolicited or stale messages before a new query."""
        while not self._messages.empty():
            try:
                self._messages.get_nowait()
            except asyncio.QueueEmpty:
                break

    async def _async_get_routing_locked(self) -> dict[int, int]:
        """Query all outputs; caller must hold the command lock."""
        await self.async_connect()
        self._discard_queued_messages()
        await self._async_send("GET MP all")

        routing: dict[int, int] = {}
        deadline = asyncio.get_running_loop().time() + RESPONSE_TIMEOUT

        while len(routing) < 4:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                break
            try:
                line = await asyncio.wait_for(
                    self._messages.get(),
                    timeout=remaining,
                )
            except asyncio.TimeoutError:
                break

            parsed = self._parse_mp(line)
            if parsed is not None:
                output_num, input_num = parsed
                routing[output_num] = input_num

        if set(routing) != set(OUTPUTS):
            raise ConnectionError(
                f"Incomplete WyreStorm routing response: {routing}"
            )

        return routing

    async def async_get_routing(self) -> dict[int, int]:
        """Return the device-confirmed mapping for all four outputs."""
        async with self._command_lock:
            return await self._async_get_routing_locked()

    async def async_set_route(
        self, input_num: int, output_num: int
    ) -> dict[int, int]:
        """Switch one output and query the resulting device state."""
        if input_num not in INPUTS:
            raise ValueError(f"Invalid input: {input_num}")
        if output_num not in OUTPUTS:
            raise ValueError(f"Invalid output: {output_num}")

        async with self._command_lock:
            self._discard_queued_messages()
            await self._async_send(
                f"SET SW in{input_num} out{output_num}"
            )
            return await self._async_get_routing_locked()

    async def async_close(self) -> None:
        """Close the persistent TCP connection."""
        self._closed = True
        await self._disconnect()
        self._discard_queued_messages()
