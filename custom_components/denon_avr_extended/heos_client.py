"""Async HEOS TCP client (port 1255)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import urlencode

from .const import DEFAULT_PORT_HEOS, HEOS_COMMAND_TIMEOUT, HEOS_CONNECT_TIMEOUT

_LOGGER = logging.getLogger(__name__)


def _friendly_heos_error(message: str) -> str:
    if "ID Not Valid" in message or "pid=0" in message:
        return (
            "HEOS Player-ID ungültig. "
            "Bitte Integration neu laden; bei Bedarf in der Einrichtung die Player-ID (pid) angeben "
            "(oft 1 beim Denon AVR)."
        )
    return message


def decode_heos_token(token: str) -> str:
    from urllib.parse import unquote_plus

    try:
        return unquote_plus(token)
    except Exception:
        return token


def strip_heos_quotes(value: str) -> str:
    if len(value) >= 2 and value.startswith("'") and value.endswith("'"):
        return value[1:-1]
    return value


def parse_heos_message(message: str | None) -> dict[str, Any]:
    if not message or not message.strip():
        return {}
    result: dict[str, Any] = {}
    for part in message.split("&"):
        eq = part.find("=")
        if eq <= 0:
            continue
        key = strip_heos_quotes(decode_heos_token(part[:eq])).strip()
        val = strip_heos_quotes(decode_heos_token(part[eq + 1 :])).strip()
        if key:
            result[key] = val
    return result


def parse_heos_line(line: str) -> dict[str, Any]:
    try:
        raw = json.loads(line)
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, dict):
        return {}
    heos_block = raw.get("heos")
    if not isinstance(heos_block, dict):
        return raw
    command = str(heos_block.get("command", "")).strip()
    result = heos_block.get("result")
    message = heos_block.get("message")
    from_message = parse_heos_message(message if isinstance(message, str) else None)
    root_payload = raw.get("payload")
    if isinstance(root_payload, list):
        return {
            "command": command,
            "result": result,
            "message": message,
            "payload": root_payload,
        }
    if isinstance(root_payload, dict):
        return {
            "command": command,
            "result": result,
            "message": message,
            "payload": {**from_message, **root_payload},
        }
    return {
        "command": command,
        "result": result,
        "message": message,
        "payload": from_message,
    }


def heos_payload_record(response: dict[str, Any]) -> dict[str, Any]:
    payload = response.get("payload")
    if isinstance(payload, dict):
        return payload
    return {}


def heos_commands_match(received: str, expected: str) -> bool:
    norm = lambda v: v.strip().replace(" ", "")
    return norm(received) == norm(expected)


class HeosClient:
    """Single connection to a HEOS host."""

    def __init__(self, host: str) -> None:
        self._host = host
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._buffer = ""
        self._lock = asyncio.Lock()
        self._pending: dict[str, list[dict[str, Any]]] = {}
        self._command_chain: asyncio.Task[Any] | None = None

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def connect(self) -> None:
        if self.connected:
            return
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, DEFAULT_PORT_HEOS),
                timeout=HEOS_CONNECT_TIMEOUT,
            )
        except (TimeoutError, OSError) as err:
            raise ConnectionError(f"HEOS connect failed: {self._host}") from err

    async def disconnect(self) -> None:
        if self._writer:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except OSError:
                pass
        self._reader = None
        self._writer = None
        self._buffer = ""

    async def send(self, command: str, query_params: dict[str, Any] | None = None) -> dict[str, Any]:
        async with self._lock:
            if not self.connected:
                await self.connect()
            assert self._writer is not None
            params = query_params or {}
            query = urlencode({k: str(v) for k, v in params.items()})
            message = f"heos://{command}{f'?{query}' if query else ''}\r\n"
            self._writer.write(message.encode("utf-8"))
            await self._writer.drain()
            response = await self._wait_for_response(command)
            if response.get("result") == "fail":
                raw = response.get("message") or f"HEOS command failed: {command}"
                raise RuntimeError(_friendly_heos_error(str(raw)))
            return response

    async def get_players(self) -> list[dict[str, Any]]:
        response = await self.send("player/get_players")
        payload = response.get("payload")
        if isinstance(payload, list):
            return [p for p in payload if isinstance(p, dict)]
        record = heos_payload_record(response)
        nested = record.get("players") or record.get("Players")
        if isinstance(nested, list):
            return [p for p in nested if isinstance(p, dict)]
        if record.get("pid") is not None:
            return [record]
        return []

    async def ping_player(self, pid: int) -> bool:
        """True if player/get_volume succeeds for this pid."""
        try:
            await self.get_volume(pid)
            return True
        except (RuntimeError, TimeoutError, OSError):
            return False

    async def get_volume(self, pid: int) -> int | None:
        response = await self.send("player/get_volume", {"pid": pid})
        record = heos_payload_record(response)
        raw = record.get("level") or record.get("volume") or record.get("Volume")
        if raw in (None, ""):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    async def set_volume(self, pid: int, level: int) -> None:
        await self.send("player/set_volume", {"pid": pid, "level": level})

    async def get_mute(self, pid: int) -> bool | None:
        response = await self.send("player/get_mute", {"pid": pid})
        record = heos_payload_record(response)
        raw = record.get("state") or record.get("mute") or record.get("Mute")
        if raw in (None, ""):
            return None
        return str(raw).lower() == "on"

    async def set_mute(self, pid: int, mute: bool) -> None:
        await self.send(
            "player/set_mute", {"pid": pid, "state": "on" if mute else "off"}
        )

    async def get_play_state(self, pid: int) -> str | None:
        response = await self.send("player/get_play_state", {"pid": pid})
        record = heos_payload_record(response)
        raw = record.get("state") or record.get("play_state") or record.get("playState")
        if not raw or not str(raw).strip():
            return None
        return str(raw).strip()

    async def set_play_state(self, pid: int, state: str) -> None:
        await self.send("player/set_play_state", {"pid": pid, "state": state})

    async def play_next(self, pid: int) -> None:
        await self.send("player/play_next", {"pid": pid})

    async def play_previous(self, pid: int) -> None:
        await self.send("player/play_previous", {"pid": pid})

    async def play_stream(self, pid: int, url: str) -> None:
        await self.send(
            "browse/play_stream",
            {"pid": pid, "sid": 0, "mid": 0, "spid": 0, "input": url},
        )

    def _drain_push_events(self) -> None:
        while True:
            idx = self._buffer.find("\r\n")
            if idx == -1:
                break
            line = self._buffer[:idx]
            if not line.strip():
                self._buffer = self._buffer[idx + 2 :]
                continue
            parsed = parse_heos_line(line)
            command = str(parsed.get("command", ""))
            if not command.startswith("event/"):
                break
            self._buffer = self._buffer[idx + 2 :]

    async def _read_more(self) -> None:
        if not self._reader:
            return
        try:
            chunk = await asyncio.wait_for(
                self._reader.read(4096), timeout=HEOS_COMMAND_TIMEOUT
            )
        except TimeoutError:
            return
        if chunk:
            self._buffer += chunk.decode("utf-8", errors="replace")

    async def _wait_for_response(self, expected_command: str) -> dict[str, Any]:
        pending = self._pending.get(expected_command.strip())
        if pending:
            return pending.pop(0)

        deadline = asyncio.get_event_loop().time() + HEOS_COMMAND_TIMEOUT
        while asyncio.get_event_loop().time() < deadline:
            self._drain_push_events()
            idx = self._buffer.find("\r\n")
            if idx != -1:
                line = self._buffer[:idx]
                self._buffer = self._buffer[idx + 2 :]
                parsed = parse_heos_line(line)
                command = str(parsed.get("command", ""))
                if command.startswith("event/"):
                    continue
                if parsed.get("message") == "command under process":
                    continue
                if (
                    expected_command
                    and command
                    and not heos_commands_match(command, expected_command)
                ):
                    key = command.strip()
                    self._pending.setdefault(key, []).append(parsed)
                    continue
                return parsed
            await self._read_more()
            await asyncio.sleep(0.05)
        raise TimeoutError(f"HEOS response timeout for {expected_command}")