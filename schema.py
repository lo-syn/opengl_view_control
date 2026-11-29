from dataclasses import dataclass, field
from typing import Optional
from PyQt6.QtWidgets import QLabel
from collections.abc import Callable

@dataclass
class DefaultMenuItem:
    state: bool | None = False
    on_state_msg: str | None = ""
    off_state_msg: str | None = ""
    searchable: bool = False

@dataclass
class StatusBarItem:
    view_label: QLabel | None = False,
    midi_label: QLabel | None = False,
    audio_label: QLabel | None = False,
    view_state: bool = False
    midi_state: bool = False
    audio_state: bool = False

@dataclass
class StatusBarContainer:
    fb0: StatusBarItem | None = None
    fb1: StatusBarItem | None = None
    fb2: StatusBarItem | None = None

@dataclass
class ShaderItem(DefaultMenuItem):
    frag_shader_path: str | None = None
    vert_shader_path: str | None = None

@dataclass
class ShaderPackItem(DefaultMenuItem):
    shaders: dict[str, ShaderItem] = field(default_factory=dict)
    searchable: bool = True

@dataclass
class SettingsMenuItem(DefaultMenuItem):
    status_labels: list[str] | None = field(default_factory=list)
    linked_function: Callable[[bool], None] = field(kw_only=True)


