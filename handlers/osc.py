import struct
import socket
import logging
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

class OscHandler:
    def __init__(self):
        self.osc_host = OSC_HOST
        self.osc_port = OSC_PORT
        self._levels: dict[str, dict[str, float]] = {}
        self._audio_gains: dict[str, float] = {}
        self._last_sent_levels: dict[tuple[str, str, str], float] = {}
        self._level_change_threshold = 0.001
        self._current_address = ""
        
        # Setup UDP socket to send OSC messages to openFrameworks application
        self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        logger.info(f"OscHandler initialized: {OSC_HOST}:{OSC_PORT}")

    def set_current_address(self, address: str) -> None:
        self._current_address = address

    def send_message(self, address: str, msg: str|int|float):
        try:
            self.udp_socket.sendto(
                osc_message(address, msg), (self.osc_host, self.osc_port)
            )
        except Exception as e:
            logger.error(f"Failed to send OSC message to {self.osc_host}:{self.osc_port}: {e}")

    def set_level(
        self, source: Literal["audio", "midi"], param: str, value: float
    ) -> None:
        if not self._current_address:
            logger.warning("Cannot send OSC level without a current address")
            return

        value = max(0.0, min(1.0, value))
        key = (self._current_address, source, param)
        last_value = self._last_sent_levels.get(key)
        if last_value is not None and abs(value - last_value) < self._level_change_threshold:
            return

        levels = self._levels.setdefault(self._current_address, {})
        levels[source] = value
        self._send_level(self._current_address, param)
        self._last_sent_levels[key] = value

    def set_audio_gain(self, value: float) -> None:
        self._audio_gains[self._current_address] = max(0.0, min(1.0, value))
        if self._current_address in self._levels:
            self._send_level(self._current_address, "audio")

    def _send_level(self, address: str, param: str = "",) -> None:
        levels = self._levels[address]
        audio = levels.get("audio", 0.0) * self._audio_gains.get(address, 1.0)
        combined = min(1.0, levels.get("midi", 0.0) + audio)
        if param:
            address = f"{address}/{param}"

        try:
            self.udp_socket.sendto(
                osc_float(address, combined), (self.osc_host, self.osc_port)
            )
        except Exception as e:
            logger.error(f"Failed to send OSC message to {self.osc_host}:{self.osc_port}: {e}")
