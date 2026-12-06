import ctypes
from pathlib import Path
import logging
import math
import socket

import miniaudio

from handlers.osc import decode_message

logger = logging.getLogger(__name__)


AUDIO_OSC_ADDRESS = "127.0.0.1"
AUDIO_OSC_PORT = "8002"

class AudioHandler:
    def __init__(self):
        self._receiver: socket.socket | None = None
        self.devices = miniaudio.Devices()
        self.input_devices = self.devices.get_captures()
        self.output_devices = self.devices.get_playbacks()
        self.input_device_map = {device['name']: device for device in self.input_devices}
        self.output_device_map = {device['name']: device for device in self.output_devices}
        self.engine = AudioEngine()
        self.engine.create_osc_handler(AUDIO_OSC_ADDRESS, AUDIO_OSC_PORT)
        self.osc_address = (AUDIO_OSC_ADDRESS, AUDIO_OSC_PORT)
        logger.info(f"AudioHandler initialized: {AUDIO_OSC_ADDRESS}:{AUDIO_OSC_PORT}")

    def start_receiver(self) -> None:
        if self._receiver is not None:
            return
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            receiver.bind((AUDIO_OSC_ADDRESS, int(AUDIO_OSC_PORT)))
            receiver.setblocking(False)
        except OSError:
            receiver.close()
            raise
        self._receiver = receiver

    def stop_receiver(self) -> None:
        if self._receiver is not None:
            self._receiver.close()
            self._receiver = None

    def read_levels(self) -> tuple[float, float, float, float] | None:
        """Return the latest FULL, BASS, MID, HIGH OSC levels without blocking."""
        if self._receiver is None:
            return None
        latest = None
        # Bound each poll so a continuous audio stream cannot starve the UI.
        for _ in range(256):
            try:
                packet, _ = self._receiver.recvfrom(65535)
            except BlockingIOError:
                break
            try:
                address, arguments = decode_message(packet)
                if address.rstrip("/") != "/audio/levels":
                    continue
                if len(arguments) != 4 or not all(
                    isinstance(value, float) and math.isfinite(value) and value >= 0.0
                    for value in arguments
                ):
                    raise ValueError("Expected four finite non-negative audio floats")
                full, bass, mid, high = (float(value) for value in arguments)
                latest = (full, bass, mid, high)
            except ValueError as error:
                logger.warning("Invalid audio OSC packet: %s", error)
        return latest


class AudioEngine:
    def __init__(self):
        """ C side initialization of the audio engine"""
        self._osc_address = None
        self._library = ctypes.CDLL(str(Path(__file__).resolve().parent / "audio_engine.dll"))
        self._library.audio_engine_create.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
        self._library.audio_engine_create.restype = ctypes.c_void_p
        self._library.audio_engine_create_osc_handler.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t
        ]
        self._library.audio_engine_create_osc_handler.restype = ctypes.c_int
        self._library.audio_engine_setup_devices.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t
        ]
        self._library.audio_engine_setup_devices.restype = ctypes.c_int
        self._library.audio_engine_destroy.argtypes = [ctypes.c_void_p]
        self._library.audio_engine_destroy.restype = None

        error = ctypes.create_string_buffer(256)
        self._handle = self._library.audio_engine_create(error, len(error))
        if not self._handle:
            raise RuntimeError(error.value.decode("utf-8", errors="replace"))

    def _check_initalized(self):
        if not hasattr(self, "_handle"):
            raise RuntimeError("Audio engine is not initialized")
        if not self._handle:
            raise RuntimeError("Audio engine is closed")

    def create_osc_handler(self, ip, port):
        self._check_initalized()
        if "\0" in str(ip) or "\0" in str(port):
            raise ValueError("OSC destination and address must not contain a null character")
        error = ctypes.create_string_buffer(256)
        if self._library.audio_engine_create_osc_handler(
            self._handle, str(ip).encode("utf-8"),
            str(port).encode("utf-8"), error, len(error)
        ) != 0:
            raise RuntimeError(error.value.decode("utf-8", errors="replace"))
        self._osc_address = (ip, port)

    def setup_devices(self, input_name, output_name):
        self._check_initalized()
        if "\0" in input_name or "\0" in output_name:
            raise ValueError("Device name must not contain a null character")
        error = ctypes.create_string_buffer(256)

        if self._library.audio_engine_setup_devices(
            self._handle, input_name.encode("utf-8"), output_name.encode("utf-8"), error, len(error)
        ) != 0:
            raise RuntimeError(error.value.decode("utf-8", errors="replace"))

    def close(self):
        if self._handle:
            self._library.audio_engine_destroy(self._handle)
            self._handle = None

