from typing import Any

import mido
import json
from pathlib import Path

from handlers.isf_parser import ISFInput

from .osc import OscHandler

MIDI_MAPS: dict[str, Any] = {
    "/fb0": {},
    "/fb1": {},
    "/fb0/fx": {},
    "/fb1/fx": {},
    "/mix": {}
}

# Import MIDI related settings from JSON file
with open(Path(__file__).resolve().parent.parent / "configs" / "settings.json", "r") as f:
    settings = json.load(f)

MIDI_INPUT_NAME: str = settings["midi"].get("midi_input_name")  # Default MIDI input name
MIDI_CC_TO_OSC: list[int] = settings["midi"].get("midi_cc_to_osc", [])
MIDI_AUDIO_GAIN_CC_TO_OSC: list[int] = settings["midi"].get("midi_audio_gain_cc_to_osc", [])

class MidiHandler:
    def __init__(self, osc_handler: OscHandler):
        self.midi_input_name = MIDI_INPUT_NAME
        self.midi_input = None
        self.osc_handler = osc_handler
        self.midi_maps: dict[str, dict[int, str]] = {target: {} for target in MIDI_MAPS}
        self.audio_gain_maps: dict[str, dict[int, str]] = {target: {} for target in MIDI_MAPS}

    def open_midi_input(self):
        if self.midi_input is not None:
            self.midi_input.close()
        midi_ports = mido.get_input_names()
        if self.midi_input_name in midi_ports:
            self.midi_input = mido.open_input(self.midi_input_name)
        else:
            raise ValueError(f"Invalid MIDI input name: '{self.midi_input_name}', Available device names: {midi_ports}")

    def close_midi_input(self):
        if self.midi_input is not None:
            self.midi_input.close()
            self.midi_input = None

    def set_destination_mapping(self, midi_target: str, destination_mapping: dict[str, Any] | None = None, reset: bool = False) -> None:
        if reset:
            self.midi_maps[midi_target] = {}
            self.audio_gain_maps[midi_target] = {}
            self.osc_handler.clear_target_levels(midi_target)
            return

        if destination_mapping is None:
            raise ValueError("A destination mapping is required")
        for idx, param in enumerate(destination_mapping.values()):
            if isinstance(param, ISFInput) and param.name is not None:
                if idx >= min(len(MIDI_CC_TO_OSC), len(MIDI_AUDIO_GAIN_CC_TO_OSC)):
                    break
                self.midi_maps[midi_target][MIDI_CC_TO_OSC[idx]] = param.name
                self.audio_gain_maps[midi_target][MIDI_AUDIO_GAIN_CC_TO_OSC[idx]] = param.name

    def read_midi(self, selected_target: str | None = None):
        """Keep parameter CC routing; gain CCs bind FULL to the highlighted target."""
        if self.midi_input is None:
            return
        for message in self.midi_input.iter_pending():
            if message.type != "control_change":
                continue
            value = message.value / 127.0
            for midi_target, mapping in self.midi_maps.items():
                if message.control in mapping:
                    self.osc_handler.set_level(midi_target, 'midi', mapping[message.control], value)

            if selected_target is not None:
                param = self.audio_gain_maps.get(selected_target, {}).get(message.control)
                if param is not None:
                    self.osc_handler.set_audio_gain(selected_target, param, value)

    def read_midi_messages(self):
        if self.midi_input is not None:
            return list(self.midi_input.iter_pending())
        return []