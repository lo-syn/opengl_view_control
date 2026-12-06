import struct
import socket
import logging
import math
from typing import Literal

OSC_HOST = "127.0.0.1"
OSC_PORT = 8001

logger = logging.getLogger(__name__)

def osc_string(value):
    encoded = value.encode("utf-8") + b"\0"
    return encoded + b"\0" * (-len(encoded) % 4)

def osc_message(address, msg="", empty=False):
    if empty:
        return osc_string(address) + osc_string(",")
    if isinstance(msg, int):
        return osc_string(address) + osc_string(",i") + struct.pack(">i", msg)
    return osc_string(address) + osc_string(",s") + osc_string(msg)


def osc_float(address, value):
    return osc_string(address) + osc_string(",f") + struct.pack(">f", value)


def read_string(packet: bytes, offset: int) -> tuple[str, int]:
    end = packet.find(b"\0", offset)
    if end == -1:
        raise ValueError("Unterminated OSC string")
    next_offset = (end + 4) & ~3
    if next_offset > len(packet) or any(packet[end:next_offset]):
        raise ValueError("Invalid OSC string padding")
    return packet[offset:end].decode("utf-8"), next_offset


def decode_message(packet: bytes) -> tuple[str, list[str | int | float]]:
    address, offset = read_string(packet, 0)
    if not address.startswith("/"):
        raise ValueError("Expected an OSC message address starting with '/'")
    tags, offset = read_string(packet, offset)
    if not tags.startswith(","):
        raise ValueError("Missing OSC type tag prefix")

    arguments: list[str | int | float] = []
    for tag in tags[1:]:
        if tag == "s":
            value, offset = read_string(packet, offset)
            arguments.append(value)
        elif tag in ("i", "f", "d"):
            size = 8 if tag == "d" else 4
            if offset + size > len(packet):
                raise ValueError("Truncated OSC numeric argument")
            arguments.append(struct.unpack_from(">" + tag, packet, offset)[0])
            offset += size
        else:
            raise ValueError(f"Unsupported OSC type tag: {tag!r}")
    if offset != len(packet):
        raise ValueError("Unexpected trailing OSC data")
    return address, arguments


class OscHandler:
    def __init__(self):
        self.osc_host = OSC_HOST
        self.osc_port = OSC_PORT
        self._levels: dict[tuple[str, str], dict[str, float]] = {}
        self._audio_gains: dict[tuple[str, str], float] = {}
        self._audio_full = 0.0
        self._last_sent_levels: dict[tuple[str, str], float] = {}
        self._level_change_threshold = 0.001
        
        # Setup UDP socket to send OSC messages to openFrameworks application
        self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        logger.info(f"OscHandler initialized: {OSC_HOST}:{OSC_PORT}")

    def send_message(self, address: str, msg: str|int|float):
        try:
            self.udp_socket.sendto(
                osc_message(address, msg), (self.osc_host, self.osc_port)
            )
        except Exception as e:
            logger.error(f"Failed to send OSC message to {self.osc_host}:{self.osc_port}: {e}")

    def set_level(
        self, target: str,source: Literal["audio", "midi"], param: str, value: float
    ) -> None:
        if not math.isfinite(value):
            raise ValueError("Parameter level must be finite")
        value = max(0.0, min(1.0, value))
        key = (target, param)
        levels = self._levels.setdefault(key, {})
        levels[source] = value
        self._send_level(target, param, self._level_change_threshold if source == "midi" else 0.0)

    def set_audio_gain(self, target: str, param: str, value: float) -> None:
        """Send base + FULL * gain on the parameter channel; unbound gains are zero."""
        if not math.isfinite(value):
            raise ValueError("Audio gain must be finite")
        key = (target, param)
        self._audio_gains[key] = max(0.0, min(1.0, value))
        self._levels.setdefault(key, {})["audio"] = self._audio_full
        self._send_level(target, param)

    def set_audio_full(self, value: float) -> None:
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("FULL audio level must be finite and non-negative")
        self._audio_full = value
        for target, param in self._audio_gains:
            self._levels[(target, param)]["audio"] = value
            self._send_level(target, param)

    def clear_target_levels(self, target: str) -> None:
        for state in (self._levels, self._audio_gains, self._last_sent_levels):
            for key in list(state):
                if key[0] == target:
                    del state[key]

    @property
    def audio_full(self) -> float:
        return self._audio_full

    def get_parameter_levels(
        self, target: str, param: str,
    ) -> tuple[float | None, float, float | None]:
        """Read live mixer state without changing or sending a parameter."""
        key = (target, param)
        levels = self._levels.get(key)
        gain = self._audio_gains.get(key, 0.0)
        if levels is None:
            return None, gain, None
        return levels.get("midi"), gain, self._combined_level(key)

    def _combined_level(self, key: tuple[str, str]) -> float:
        levels = self._levels[key]
        audio = levels.get("audio", 0.0) * self._audio_gains.get(key, 0.0)
        return min(1.0, levels.get("midi", 0.0) + audio)

    def _send_level(self, address: str, param: str, threshold: float = 0.0) -> None:
        key = (address, param)
        combined = self._combined_level(key)
        last_value = self._last_sent_levels.get(key)
        if last_value is not None and (
            combined == last_value or abs(combined - last_value) < threshold
        ):
            return
        if param:
            address = f"{address}/{param}"

        try:
            self.udp_socket.sendto(
                osc_float(address, combined), (self.osc_host, self.osc_port)
            )
            self._last_sent_levels[key] = combined
        except OSError as e:
            logger.error(f"Failed to send OSC message to {self.osc_host}:{self.osc_port}: {e}")
