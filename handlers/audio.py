import json
import logging
import math
from pathlib import Path
from typing import Optional, Callable

import numpy as np
from PyQt6.QtCore import QUrl
from PyQt6.QtMultimedia import (
    QAudioBuffer,
    QAudioBufferOutput,
    QAudioFormat,
    QAudioOutput,
    QAudio,
    QAudioDevice,
    QAudioSink,
    QMediaPlayer,
)

from .osc import OscHandler
# Bluetooth support is currently disabled.
# from .bluetooth import BluetoothAudioManager, BluetoothDevice

# Import audio settings from JSON file
with open(Path(__file__).resolve().parent.parent / "configs" / "settings.json", "r") as f:
    settings = json.load(f)

AUDIO_FILE_PATH = (Path(__file__).resolve().parent.parent / settings["audio"]["file_path"]).resolve()
AUDIO_OSC_ADDRESSES = settings["audio"]["osc_addresses"]

# Bluetooth configuration is currently disabled.
# BLUETOOTH_CONFIG = settings.get("audio", {}).get("bluetooth", {})
# BLUETOOTH_INPUT_DEVICE_NAME = BLUETOOTH_CONFIG.get("input", {}).get("device_name", "unknown")
# BLUETOOTH_PULSEAUDIO_INPUT_DEVICE = BLUETOOTH_CONFIG.get("input", {}).get("pulseaudio_input_device", "default")
# BLUETOOTH_OUTPUT_DEVICE_NAME = BLUETOOTH_CONFIG.get("output", {}).get("device_name", "unknown")
# BLUETOOTH_PULSEAUDIO_OUTPUT_DEVICE = BLUETOOTH_CONFIG.get("output", {}).get("pulseaudio_output_device", "default")
# BLUETOOTH_CAPTURE_SINK = "opengl_viewer_bluetooth_capture"
# BLUETOOTH_CAPTURE_SOURCE = f"{BLUETOOTH_CAPTURE_SINK}.monitor"

ATTACK_SECONDS = 0.01
RELEASE_SECONDS = 0.15
OUTPUT_SAMPLE_RATE = 44100
OUTPUT_FRAME_BYTES = 4  # Stereo signed 16-bit PCM
OUTPUT_MAX_BUFFER_BYTES = OUTPUT_SAMPLE_RATE * OUTPUT_FRAME_BYTES // 50

# Backward-compatible export for existing UI imports. Bluetooth capture is disabled.
BLUETOOTH_CAPTURE_SINK = ""

logger = logging.getLogger(__name__)


class AudioOutputRouter:
    """Route captured PCM to one explicitly selected output device."""

    def __init__(self, on_error: Callable[[str], None]):
        self.on_error = on_error
        self.device: Optional[QAudioDevice] = None
        self.sink: Optional[QAudioSink] = None
        self.stream = None
        logger.info("AudioOutputRouter initialized")

    def connect(self, device: QAudioDevice) -> bool:
        self.disconnect()
        audio_format = QAudioFormat()
        audio_format.setSampleRate(OUTPUT_SAMPLE_RATE)
        audio_format.setChannelCount(2)
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(audio_format):
            logger.warning("Output device %s does not support capture format", device.description())
            return False
        sink = QAudioSink(device, audio_format)
        stream = sink.start()
        if stream is None or sink.error() != QAudio.Error.NoError:
            logger.error("Unable to start output device %s: %s", device.description(), sink.error())
            sink.stop()
            return False
        self.device = device
        self.sink = sink
        self.stream = stream
        sink.stateChanged.connect(self._state_changed)
        return True

    def _state_changed(self, state: QAudio.State) -> None:
        # Handles state changes for the audio sink, logging errors and notifying on failure.
        if (self.sink is not None and self.device is not None
                and state == QAudio.State.StoppedState
                and self.sink.error() not in (QAudio.Error.NoError, QAudio.Error.UnderrunError)):
            name = self.device.description()
            logger.error("Output device %s stopped: %s", name, self.sink.error())
            self.on_error(name)

    def write(self, data: bytes) -> None:
        # Writes PCM data to the audio sink, handling partial writes and notifying on failure.
        if self.sink is None or self.stream is None:
            return
        size = min(len(data), max(0, self.sink.bytesFree()))
        size -= size % OUTPUT_FRAME_BYTES
        if size and self.stream.write(data[:size]) < 0:
            if self.device is not None:
                logger.error("Unable to write to output device %s", self.device.description())
                self.on_error(self.device.description())

    def disconnect(self) -> None:
        # Disconnects the audio sink, stopping it and clearing references to the device and stream.
        sink = self.sink
        self.sink = None
        self.stream = None
        self.device = None
        if sink is not None:
            sink.stop()


# BluetoothInputRouter is disabled. Its PulseAudio/Bluetooth routing code remains removed.


class AudioHandler:
    def __init__(
        self,
        osc_handler: OscHandler,
        file_path: Path | str = AUDIO_FILE_PATH,
        osc_address: str | None = None,
    ):
        self.osc_handler = osc_handler
        self.file_path = Path(file_path)
        self.osc_addresses = (
            (osc_address,) if osc_address is not None else AUDIO_OSC_ADDRESSES
        )

        # Initialize audio level and envelope tracking variables
        self.level = 0.0
        self._envelope = 0.0
        self._last_sent_level: float | None = None
        self._level_change_threshold = 0.001  # Send OSC only if change > 0.1%

        # Placeholder for storing active audio file names
        self.active_audio_file = None

        # Lazy initialization - create audio objects only when needed
        self.audio_output: Optional[QAudioOutput] = None
        self.player: Optional[QMediaPlayer] = None
        self.buffer_output: Optional[QAudioBufferOutput] = None
        self.output_router: Optional[AudioOutputRouter] = None
        # Bluetooth input capture and Bluetooth manager initialization are disabled.

    def __del__(self):
        """Cleanup on destruction."""
        try:
            self.stop()
            logger.debug("AudioHandler cleaned up successfully")
        except Exception as e:
            logger.warning(f"Error during AudioHandler cleanup: {e}")

    def _init_audio_output(self) -> bool:
        """Initialize audio output objects (called on first use)."""
        if self.player is not None:
            logger.debug("Audio output already initialized, skipping re-initialization")
            return True  # Already initialized

        try:
            logger.info("Initializing audio output...")
            # Configure audio output, media player and activate audio buffer output
            self.audio_output = QAudioOutput()
            if self.output_router is not None:
                self._apply_output_device()
            self.player = QMediaPlayer()
            self.player.setAudioOutput(self.audio_output)

            self.buffer_output = QAudioBufferOutput()
            self.player.setAudioBufferOutput(self.buffer_output)
            self.buffer_output.audioBufferReceived.connect(self._process_audio_buffer)
            self.player.mediaStatusChanged.connect(self._handle_media_status)
            self.player.errorOccurred.connect(self._handle_player_error)
            
            logger.info("Audio output initialized successfully with buffer output connected")
            return True
        except Exception as e:
            logger.error(f"Failed to initialize audio output: {e}")
            return False

    def set_output_router(self, router: AudioOutputRouter) -> None:
        self.output_router = router
        self._apply_output_device()

    def _apply_output_device(self) -> None:
        if self.audio_output is None or self.output_router is None:
            return
        device = self.output_router.device
        if device is not None:
            self.audio_output.setDevice(device)
        self.audio_output.setMuted(device is None)

    # Bluetooth-specific audio output configuration is disabled.
    def _configure_audio_output_device(self) -> bool:
        """Confirm that the default audio output objects are initialized."""
        if not self.audio_output or not self.player:
            logger.warning("Cannot configure audio output device - audio not initialized")
            return False
        logger.info("Configuring QAudioOutput for default device")
        return True

    def play(self, file_path: Path | str | None = None) -> None:
        """Start playing an audio file through the default speaker/headphones."""
        logger.info("play() called")
        
        self._envelope = 0.0
        self._last_sent_level = None
        self._set_level(0.0)
        
        # Otherwise, play audio file normally
        # Initialize audio output if needed (required for audio buffer processing)
        if not self._init_audio_output():
            logger.error("Failed to initialize audio output")
            return
        
        # Play audio file through QMediaPlayer
        audio_path = Path(file_path) if file_path is not None else self.file_path
        if not audio_path.is_file():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")
        
        logger.info(f"Starting audio file playback: {audio_path}")
        self.active_audio_file = audio_path.stem
        self.player.setSource(QUrl.fromLocalFile(str(audio_path.resolve())))
        self.player.play()

    def stop(self) -> None:
        """Stop all audio playback.
        """
        logger.info("stop() called")
        
        # Stop QMediaPlayer if running (file audio)
        if self.player is not None:
            logger.info("Stopping QMediaPlayer")
            self.player.stop()
        
        self._envelope = 0.0
        self._set_level(0.0)
        logger.info("Audio playback stopped")
        
    # Bluetooth input capture methods are disabled.

    def _process_audio_buffer(self, buffer: QAudioBuffer) -> None:
        if not buffer.isValid() or buffer.sampleCount() == 0:
            logger.warning("Invalid or empty audio buffer received - OSC NOT updated")
            return


        raw_samples = buffer.data().asstring(buffer.byteCount())
        peak = self._peak_amplitude(raw_samples, buffer.format().sampleFormat())
        duration = buffer.duration() / 1_000_000
        if duration <= 0:
            sample_rate = buffer.format().sampleRate()
            if sample_rate <= 0:
                logger.warning(f"Cannot calculate duration: duration={duration}, sample_rate={sample_rate}")
                return
            duration = buffer.frameCount() / sample_rate

        time_constant = (
            ATTACK_SECONDS if peak > self._envelope else RELEASE_SECONDS
        )
        coefficient = math.exp(-duration / time_constant)
        self._envelope = peak + (self._envelope - peak) * coefficient
        

        self._set_level(self._envelope)

    @staticmethod
    def _peak_amplitude(raw_samples: bytes, sample_format: QAudioFormat.SampleFormat) -> float:
        try:
            if sample_format == QAudioFormat.SampleFormat.UInt8:
                samples = np.frombuffer(raw_samples, dtype=np.uint8)
                return float(np.max(np.abs((samples.astype(np.float32) - 128) / 128)))

            if sample_format == QAudioFormat.SampleFormat.Int16:
                samples = np.frombuffer(raw_samples, dtype=np.int16)
                return float(np.min([1.0, np.max(np.abs(samples.astype(np.float32) / 32768.0))]))
            
            if sample_format == QAudioFormat.SampleFormat.Int32:
                samples = np.frombuffer(raw_samples, dtype=np.int32)
                return float(np.min([1.0, np.max(np.abs(samples.astype(np.float64) / 2147483648.0))]))
            
            if sample_format == QAudioFormat.SampleFormat.Float:
                samples = np.frombuffer(raw_samples, dtype=np.float32)
                return float(np.min([1.0, np.max(np.abs(samples))]))
            
            raise ValueError(f"Unsupported audio sample format: {sample_format}")
        except Exception:
            return 0.0

    def _set_level(self, level: float) -> None:
        # Clamp the level to the range [0.0, 1.0]
        self.level = max(0.0, min(1.0, level))
        
        # Only send OSC if change exceeds threshold
        if self._last_sent_level is not None:
            if abs(self.level - self._last_sent_level) < self._level_change_threshold:
                return
        
        # Send the updated level to all OSC addresses if it has changed
        for address in self.osc_addresses:
            self.osc_handler.set_level(address, "audio", self.level)
        self._last_sent_level = self.level

    def _handle_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        # Handle different media statuses, such as end of media
        logger.debug(f"Media status changed: {status}")
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            logger.info("End of media reached, resetting audio level to 0")
            self._envelope = 0.0
            self._set_level(0.0)

    @staticmethod
    def _handle_player_error(
        error: QMediaPlayer.Error, error_string: str
    ) -> None:
        # Log the audio playback error with the error code and message
        logger.error("Audio playback error (%s): %s", error, error_string)

    # Bluetooth device management methods are disabled.