from collections.abc import Callable, Mapping
from PyQt6.QtCore import QModelIndex, QPersistentModelIndex, QSignalBlocker, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QProgressBar, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)
from PyQt6.QtGui import QKeyEvent

from handlers.osc import OscHandler
from schema import StatusBarContainer, StatusBarItem

"""800x480 dual-deck console with searchable media and live FULL-band controls.

Configured keyboard actions remain on the library list. Four parameter cards
are shown per page; changing targets or refreshing feedback never sends OSC.
"""

COLOUR_SCHEME = {
    None: "#89939e",
    True: "#68dfad",
    False: "#89939e",
}

MIDI_TARGET_NAMES = {
    "/fb0": "A SHADER",
    "/fb0/fx": "A FX",
    "/mix": "MIX",
    "/fb1": "B SHADER",
    "/fb1/fx": "B FX",
}

CONSOLE_STYLE = """
QWidget { background: #1b1f24; color: #edf3f8; font: 12px "Segoe UI"; }
QWidget#deck, QWidget#browser, QWidget#controls {
    background: #11161b; border: 1px solid #303840; border-radius: 3px;
}
QWidget#parameterCard { background: #151a1f; border: 1px solid #303840; }
QLabel { background: transparent; border: none; }
QLabel#brand { font-size: 14px; font-weight: 600; }
QLabel#muted, QLabel#parameterDetail { color: #89939e; font-size: 9px; }
QLabel#deckName { font-size: 15px; font-weight: 600; }
QLabel#parameterValue { font: 22px "Consolas"; }
QLabel#gain { color: #ffb454; font-size: 9px; }
QPushButton {
    background: #232a31; color: #a6b2bd; border: 1px solid #373f48;
    border-radius: 3px; padding: 4px 7px; font-size: 10px;
}
QPushButton:hover { background: #2b3540; }
QPushButton:disabled { color: #64717e; background: #1d2329; }
QPushButton[loaded="true"] { color: #ffb454; border-color: #655039; }
QPushButton[selected="true"] {
    color: #53d7f5; background: #1b2c33; border: 1px solid #4a8796;
    border-bottom: 2px solid #53d7f5;
}
QPushButton#pageButton { font-size: 9px; padding: 4px; }
QPushButton#loadA { color: #53d7f5; background: #1a2e36; }
QPushButton#loadB { color: #ffb454; background: #2c241b; }
QLineEdit {
    background: #151b21; border: 1px solid #2b3540; border-radius: 3px;
    padding: 4px 7px; font-size: 11px;
}
QListWidget { background: #0e1216; border: none; outline: none; }
QListWidget::item { min-height: 26px; padding: 4px 8px; border: 1px solid transparent; }
QListWidget::item:selected {
    background: #183743; color: #f3fbff; border: 1px solid #2b5262;
}
QListWidget::item:hover { background: #1b242d; }
QListWidget QWidget { background: transparent; }
QSlider { background: transparent; }
QSlider::groove:horizontal { height: 3px; background: #38424b; border-radius: 1px; }
QSlider::sub-page:horizontal { background: #53d7f5; }
QSlider::handle:horizontal {
    background: #53d7f5; width: 10px; margin: -4px 0; border-radius: 5px;
}
QSlider#gainSlider::sub-page:horizontal, QSlider#gainSlider::handle:horizontal {
    background: #ffb454;
}
QProgressBar { background: #34302b; border: none; }
QProgressBar::chunk { background: #ffb454; }
QScrollBar:vertical { width: 6px; background: #151a1f; }
QScrollBar::handle:vertical { background: #45515c; min-height: 18px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


class DefaultListWidget(QListWidget):
    activateCurrentItem = pyqtSignal(QListWidgetItem)
    navigateRight = pyqtSignal()
    navigateLeft = pyqtSignal()
    closeRequested = pyqtSignal()
    ctrl_fb0 = pyqtSignal()
    ctrl_fb1 = pyqtSignal()
    load_to_fb0 = pyqtSignal(QListWidgetItem)
    load_to_fb1 = pyqtSignal(QListWidgetItem)
    reset_load = pyqtSignal(int)
    input_fb0 = pyqtSignal()
    input_fb1 = pyqtSignal()
    view_fb0 = pyqtSignal()
    view_fb1 = pyqtSignal()
    cycle_midi_target = pyqtSignal()
    pageRequested = pyqtSignal(str)

    def __init__(self, key_mapping: Mapping[str, str]):
        super().__init__()
        handlers: dict[str, Callable[[], None]] = {
            "LOAD_TO_FB0": lambda: self._emit_current_item(self.load_to_fb0.emit),
            "LOAD_TO_FB1": lambda: self._emit_current_item(self.load_to_fb1.emit),
            "CTRL_FB0": self.ctrl_fb0.emit,
            "CTRL_FB1": self.ctrl_fb1.emit,
            "INPUT_FB0": self.input_fb0.emit,
            "INPUT_FB1": self.input_fb1.emit,
            "VIEW_FB0": self.view_fb0.emit,
            "VIEW_FB1": self.view_fb1.emit,
            "CYCLE_MIDI_TARGET": self.cycle_midi_target.emit,
            "RIGHT": self.navigateRight.emit,
            "LEFT": self.navigateLeft.emit,
            "UP": lambda: self._move_current_row(-1),
            "DOWN": lambda: self._move_current_row(1),
            "ENTER": lambda: self._emit_current_item(self.activateCurrentItem.emit),
        }
        self._enter_remapped = "ENTER" in key_mapping
        reserved_keys = {Qt.Key.Key_Escape.value}
        if not self._enter_remapped:
            reserved_keys.update(
                (Qt.Key.Key_Return.value, Qt.Key.Key_Enter.value)
            )
        self._key_actions: dict[int, Callable[[], None]] = {}
        self._load_keys: dict[int, int] = {}
        self._load_hold_enabled = False
        self._pending_loads: dict[int, tuple[QTimer, QPersistentModelIndex]] = {}

        for action, key_name in key_mapping.items():
            try:
                key_value = Qt.Key[key_name].value
                handler = handlers[action]
            except KeyError as error:
                raise ValueError(
                    f"Invalid key mapping: {action!r} -> {key_name!r}"
                ) from error

            if key_value in reserved_keys:
                raise ValueError(
                    f"{key_name!r} is reserved for Escape/Enter handling"
                )
            if key_value in self._key_actions:
                raise ValueError(f"{key_name!r} is mapped to more than one action")

            self._key_actions[key_value] = handler
            if action in ("LOAD_TO_FB0", "LOAD_TO_FB1"):
                self._load_keys[key_value] = int(action[-1])

        self.midi_cycle_key = key_mapping.get("CYCLE_MIDI_TARGET")
        if "CYCLE_MIDI_TARGET" not in key_mapping and Qt.Key.Key_F6.value not in self._key_actions:
            self._key_actions[Qt.Key.Key_F6.value] = self.cycle_midi_target.emit
            self.midi_cycle_key = "Key_F6"

    def set_load_hold_enabled(self, enabled: bool) -> None:
        self._cancel_pending_loads()
        self._load_hold_enabled = enabled

    def _cancel_pending_loads(self) -> None:
        for timer, _ in self._pending_loads.values():
            timer.stop()
            timer.deleteLater()
        self._pending_loads.clear()

    def _emit_current_item(
        self, emit: Callable[[QListWidgetItem], None]
    ) -> None:
        """ Emit the given signal with the current item if it exists, otherwise do nothing """
        item = self.currentItem()
        if item is not None:
            emit(item)

    def _move_current_row(self, offset: int) -> None:
        """ Move the current row by the given offset """
        row = self.currentRow() + offset
        while 0 <= row < self.count():
            if not self.item(row).isHidden():
                self.setCurrentRow(row)
                return
            row += offset

    def keyPressEvent(self, event: QKeyEvent):
        """ Handle key press events and trigger the corresponding actions """
        fb = self._load_keys.get(event.key())
        if self._load_hold_enabled and fb is not None:
            if not event.isAutoRepeat() and event.key() not in self._pending_loads:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.setTimerType(Qt.TimerType.PreciseTimer)
                timer.timeout.connect(lambda: self.reset_load.emit(fb))
                self._pending_loads[event.key()] = (
                    timer, QPersistentModelIndex(self.currentIndex())
                )
                timer.start(600)
            event.accept()
            return

        if event.key() == Qt.Key.Key_Escape:
            self.closeRequested.emit()
            event.accept()
            return
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and not self._enter_remapped
        ):
            self._emit_current_item(self.activateCurrentItem.emit)
            event.accept()
            return

        handler = self._key_actions.get(event.key())
        if handler is not None:
            handler()
            event.accept()
            return

        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent):
        if event.key() in self._pending_loads:
            if not event.isAutoRepeat():
                timer, index = self._pending_loads.pop(event.key())
                short_press = timer.isActive()
                timer.stop()
                timer.deleteLater()
                if short_press and index.isValid():
                    item = self.itemFromIndex(QModelIndex(index))
                    if item is not None:
                        fb = self._load_keys[event.key()]
                        (self.load_to_fb0 if fb == 0 else self.load_to_fb1).emit(item)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self._cancel_pending_loads()
        super().focusOutEvent(event)


class ParameterCard(QWidget):
    baseChanged = pyqtSignal(float)
    gainChanged = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self.setObjectName("parameterCard")
        self.parameter: str | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(1)
        self.name = QLabel()
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.value = QLabel("--")
        self.value.setObjectName("parameterValue")
        self.value.setToolTip("Combined parameter output")
        self.base_slider = self._slider()
        self.base_slider.valueChanged.connect(lambda value: self.baseChanged.emit(value / 1000))
        gain_row = QHBoxLayout()
        gain_label = QLabel("AUDIO GAIN")
        gain_label.setObjectName("gain")
        self.gain_value = QLabel("0.00")
        self.gain_value.setObjectName("gain")
        gain_row.addWidget(gain_label)
        gain_row.addStretch()
        gain_row.addWidget(self.gain_value)
        self.gain_slider = self._slider()
        self.gain_slider.setObjectName("gainSlider")
        self.gain_slider.valueChanged.connect(lambda value: self.gainChanged.emit(value / 1000))
        self.detail = QLabel()
        self.detail.setObjectName("parameterDetail")
        for widget in (self.name, self.value, self.base_slider):
            layout.addWidget(widget)
        layout.addLayout(gain_row)
        layout.addWidget(self.gain_slider)
        layout.addWidget(self.detail)

    @staticmethod
    def _slider() -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 1000)
        slider.setFixedHeight(14)
        slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return slider

    def update_levels(
        self, base: float | None, gain: float, combined: float | None, full: float,
    ) -> None:
        self.value.setText("--" if combined is None else f"{combined:.2f}")
        self.gain_value.setText(f"{gain:.2f}")
        base_text = "--" if base is None else f"{base:.2f}"
        audio = full * gain
        self.detail.setText(f"{base_text} + {audio:.2f} audio")
        for slider, value in ((self.base_slider, base or 0.0), (self.gain_slider, gain)):
            if not slider.isSliderDown():
                with QSignalBlocker(slider):
                    slider.setValue(round(value * 1000))


class MenuUI:
    """Compact 800x480 performance console; handlers remain the source of truth."""

    def __init__(
        self, window: QWidget, key_mapping: Mapping[str, str],
        osc_handler: OscHandler | None = None,
    ):
        self.osc_handler = osc_handler
        self._midi_enabled = False
        window.setWindowTitle("Visual Control")
        window.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        window.setFixedSize(800, 480)
        window.setStyleSheet(CONSOLE_STYLE)
        self.list_widget = DefaultListWidget(key_mapping)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list_widget.cycle_midi_target.connect(self.cycle_midi_target)
        self.list_widget.currentRowChanged.connect(self._update_selection)

        self.midi_mappings: dict[str, list[str]] = {}
        self.parameter_names: dict[str, list[str]] = {}
        self.selected_midi_target: str | None = None
        self.parameter_page = 0
        self.fb_labels: dict[int, QLabel] = {}
        self.fb_view_labels: dict[int, QPushButton] = {}
        self.fb_fx_labels: dict[int, QLabel] = {}
        self.fb_fx_states: dict[int, bool | None] = {0: None, 1: None}
        self.mix_state: bool | None = None
        self.status_bar_container = StatusBarContainer()

        layout = QVBoxLayout(window)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        header = QHBoxLayout()
        brand = QLabel("VISUAL / CONTROL")
        brand.setObjectName("brand")
        self.midi_label = QLabel("MIDI")
        self.audio_label = QLabel("AUDIO")
        header.addWidget(brand)
        header.addStretch()
        header.addWidget(self.midi_label)
        header.addSpacing(12)
        header.addWidget(self.audio_label)
        layout.addLayout(header)

        self.status_bar = QWidget()
        self.status_bar.setFixedHeight(64)
        decks = QHBoxLayout(self.status_bar)
        decks.setContentsMargins(0, 0, 0, 0)
        decks.setSpacing(8)
        for fb in (0, 1):
            deck = QWidget()
            deck.setObjectName("deck")
            deck_layout = QGridLayout(deck)
            deck_layout.setContentsMargins(10, 6, 10, 6)
            deck_layout.setSpacing(3)
            heading = QLabel(f"{'A' if fb == 0 else 'B'}  /  FRAMEBUFFER {fb}")
            heading.setStyleSheet(f"color: {'#53d7f5' if fb == 0 else '#ffb454'}; font-size: 9px;")
            name = QLabel("No media loaded")
            name.setObjectName("deckName")
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            output = self._button("OUTPUT", lambda fb=fb: self._view_requested(fb))
            fx = QLabel("FX")
            fx.setToolTip("Loaded effect status. Load the same effect again to reset it.")
            fx.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fx.setFixedWidth(28)
            deck_layout.addWidget(heading, 0, 0)
            deck_layout.addWidget(name, 1, 0)
            deck_layout.addWidget(output, 0, 1, 2, 1)
            deck_layout.addWidget(fx, 0, 2, 2, 1)
            deck_layout.setColumnStretch(0, 1)
            self.fb_labels[fb] = name
            self.fb_view_labels[fb] = output
            self.fb_fx_labels[fb] = fx
            setattr(self.status_bar_container, f"fb{fb}", StatusBarItem(
                view_label=output, audio_label=self.audio_label,
                view_state=None, midi_state=False, audio_state=False, fx_state=False,
            ))
            decks.addWidget(deck, 1)
        layout.addWidget(self.status_bar)

        self.midi_target_buttons: dict[str, QPushButton] = {}
        targets = QHBoxLayout()
        targets.setSpacing(5)
        for target, name in MIDI_TARGET_NAMES.items():
            button = self._button(name, lambda target=target: self.select_midi_target(target))
            button.setFixedHeight(32)
            button.setToolTip(f"Control {name}. Enable its MIDI mapping with the configured CTRL key.")
            self.midi_target_buttons[target] = button
            targets.addWidget(button, 1)
        layout.addLayout(targets)

        workspace = QHBoxLayout()
        workspace.setSpacing(8)
        self.browser_panel = QWidget()
        self.browser_panel.setObjectName("browser")
        browser = QVBoxLayout(self.browser_panel)
        browser.setContentsMargins(6, 5, 6, 5)
        browser.setSpacing(4)
        browser_header = QHBoxLayout()
        self.title = QLabel("Library")
        self.title.setObjectName("muted")
        browser_header.addWidget(self.title)
        browser_header.addStretch()
        self.page_buttons: dict[str, QPushButton] = {}
        for page, text in (
            ("shaders", "SH"), ("videos", "VIDEO"), ("effects", "FX"),
            ("transitions", "MIX"), ("settings", "SET"),
        ):
            button = self._button(text, lambda page=page: self.list_widget.pageRequested.emit(page))
            button.setObjectName("pageButton")
            button.setToolTip(page.title())
            self.page_buttons[page] = button
            browser_header.addWidget(button)
        browser.addLayout(browser_header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search collection...")
        self.search.setAccessibleName("Search library")
        self.search.textChanged.connect(self.filter_library)
        browser.addWidget(self.search)
        browser.addWidget(self.list_widget, 1)
        browser_footer = QHBoxLayout()
        self.selection_label = QLabel("No selection")
        self.selection_label.setObjectName("muted")
        self.selection_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        browser_footer.addWidget(self.selection_label, 1)
        self.load_buttons: dict[int, QPushButton] = {}
        for fb in (0, 1):
            button = self._button(f"LOAD {'A' if fb == 0 else 'B'}", lambda fb=fb: self._load_requested(fb))
            button.setObjectName("loadA" if fb == 0 else "loadB")
            self.load_buttons[fb] = button
            browser_footer.addWidget(button)
        browser.addLayout(browser_footer)
        workspace.addWidget(self.browser_panel, 6)

        self.control_panel = QWidget()
        self.control_panel.setObjectName("controls")
        controls = QVBoxLayout(self.control_panel)
        controls.setContentsMargins(6, 5, 6, 5)
        controls.setSpacing(4)
        control_header = QHBoxLayout()
        self.midi_target_label = QLabel("CONTROL / NONE")
        self.midi_target_label.setStyleSheet("color: #53d7f5; font-size: 9px;")
        control_header.addWidget(self.midi_target_label)
        control_header.addStretch()
        full_label = QLabel("FULL")
        full_label.setObjectName("gain")
        self.audio_meter = QProgressBar()
        self.audio_meter.setRange(0, 1000)
        self.audio_meter.setTextVisible(False)
        self.audio_meter.setFixedSize(28, 4)
        self.audio_value = QLabel("0.00")
        self.audio_value.setObjectName("gain")
        for widget in (full_label, self.audio_meter, self.audio_value):
            control_header.addWidget(widget)
        controls.addLayout(control_header)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(3)
        self.parameter_cards = [ParameterCard() for _ in range(4)]
        for index, card in enumerate(self.parameter_cards):
            card.baseChanged.connect(lambda value, card=card: self._parameter_changed(card, value, False))
            card.gainChanged.connect(lambda value, card=card: self._parameter_changed(card, value, True))
            grid.addWidget(card, index // 2, index % 2)
        controls.addLayout(grid, 1)
        self.empty_parameters = QLabel("No active mappings.\nEnable MIDI in SET, load a shader,\nthen use its CTRL key to map controls.")
        self.empty_parameters.setObjectName("muted")
        self.empty_parameters.setAlignment(Qt.AlignmentFlag.AlignCenter)
        controls.addWidget(self.empty_parameters, 1)
        pager = QHBoxLayout()
        self.previous_parameters = self._button("<", lambda: self._change_parameter_page(-1))
        self.next_parameters = self._button(">", lambda: self._change_parameter_page(1))
        self.parameter_page_label = QLabel()
        self.parameter_page_label.setObjectName("muted")
        pager.addWidget(self.previous_parameters)
        pager.addWidget(self.parameter_page_label, 1, Qt.AlignmentFlag.AlignCenter)
        pager.addWidget(self.next_parameters)
        controls.addLayout(pager)
        workspace.addWidget(self.control_panel, 5)
        layout.addLayout(workspace, 1)

        footer = QHBoxLayout()
        self.message_bar = QLabel("READY")
        self.message_bar.setStyleSheet("color: #68dfad; font-size: 10px;")
        self.message_bar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        footer.addWidget(self.message_bar, 1)
        shortcut = self.list_widget.midi_cycle_key
        cycle_hint = f"{shortcut.removeprefix('Key_')} TARGET  /  " if shortcut else ""
        hints = QLabel(cycle_hint + "ESC CLOSE")
        hints.setObjectName("muted")
        footer.addWidget(hints)
        layout.addLayout(footer)
        self.list_widget.model().rowsInserted.connect(lambda: self.filter_library())
        self.list_widget.model().rowsRemoved.connect(lambda: self.filter_library())
        self.feedback_timer = QTimer(window)
        self.feedback_timer.timeout.connect(self.refresh_parameter_values)
        self.feedback_timer.start(33)
        self.set_page("shaders")
        self._refresh_midi_target_view()
        self.redraw_status_labels()
        self.list_widget.setFocus()

    @staticmethod
    def _button(text: str, callback: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(lambda: callback())
        return button

    @staticmethod
    def _selected(button: QPushButton, selected: bool) -> None:
        button.setProperty("selected", selected)
        button.style().unpolish(button)
        button.style().polish(button)

    def _view_requested(self, fb: int) -> None:
        (self.list_widget.view_fb0 if fb == 0 else self.list_widget.view_fb1).emit()

    def _load_requested(self, fb: int) -> None:
        signal = self.list_widget.load_to_fb0 if fb == 0 else self.list_widget.load_to_fb1
        self.list_widget._emit_current_item(signal.emit)

    def set_page(self, page: str) -> None:
        self.title.setText(page.title())
        for name, button in self.page_buttons.items():
            self._selected(button, name == page)
        self.search.clear()
        self.search.setEnabled(page != "settings")
        for button in self.load_buttons.values():
            button.setEnabled(page in ("shaders", "videos", "effects", "transitions"))
        self.list_widget.setFocus()

    def filter_library(self) -> None:
        query = self.search.text().casefold()
        visible_rows = []
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            # Keep folders visible so filtered files can still be reached.
            visible = not query or query in item.text().casefold() or bool(item.data(Qt.ItemDataRole.UserRole + 1))
            item.setHidden(not visible)
            if visible:
                visible_rows.append(row)
        current = self.list_widget.currentRow()
        if current not in visible_rows:
            self.list_widget.setCurrentRow(visible_rows[0] if visible_rows else -1)
        self._update_selection()

    def _update_selection(self) -> None:
        item = self.list_widget.currentItem()
        text = item.text().strip() if item is not None else "No selection"
        self.selection_label.setText(text)
        self.selection_label.setToolTip(text)

    def clear_message_bar(self):
        self.message_bar.setText("READY")
        self.message_bar.setToolTip("")
        self.message_bar.setStyleSheet("color: #68dfad; font-size: 10px;")

    def update_message_bar(self, text: str) -> None:
        self.message_bar.setText(text)
        self.message_bar.setToolTip(text)
        self.message_bar.setStyleSheet("color: #ffb454; font-size: 10px;")

    def update_fb_status(self, fb_labels: dict[int, str | bool | None]) -> None:
        for fb, status in fb_labels.items():
            text = status if isinstance(status, str) else "No media loaded"
            self.fb_labels[fb].setText(text)
            self.fb_labels[fb].setToolTip(text)

    def set_fb_fx_state(self, fb_index: int, state: bool | None) -> None:
        self.fb_fx_states[fb_index] = state
        self.fb_fx_labels[fb_index].setStyleSheet(
            f"color: {'#ffb454' if state else '#89939e'}; font-size: 9px;"
        )

    def set_mix_state(self, state: bool | None) -> None:
        self.mix_state = state
        button = self.midi_target_buttons["/mix"]
        button.setProperty("loaded", state is True)
        button.setToolTip(
            "Mix shader loaded" if state else "No mix shader loaded"
        )
        self._selected(button, self.selected_midi_target == "/mix")

    def set_midi_mapping(
        self, target: str, labels: list[str], select: bool = False,
        parameter_names: list[str] | None = None,
    ) -> None:
        if parameter_names is not None and len(labels) != len(parameter_names):
            raise ValueError("Parameter labels and names must have matching lengths")
        self.midi_mappings[target] = labels
        self.parameter_names[target] = parameter_names if parameter_names is not None else labels
        if select or self.selected_midi_target is None:
            self.selected_midi_target = target
        self.parameter_page = 0
        self._refresh_midi_target_view()

    def remove_midi_mapping(self, target: str) -> None:
        self.midi_mappings.pop(target, None)
        self.parameter_names.pop(target, None)
        if self.selected_midi_target == target:
            self.selected_midi_target = next(
                (name for name in MIDI_TARGET_NAMES if name in self.midi_mappings), None
            )
        self.parameter_page = 0
        self._refresh_midi_target_view()

    def clear_midi_mappings(self) -> None:
        self.midi_mappings.clear()
        self.parameter_names.clear()
        self.selected_midi_target = None
        self.parameter_page = 0
        self._refresh_midi_target_view()

    def select_midi_target(self, target: str) -> None:
        if target in self.midi_mappings:
            self.selected_midi_target = target
            self.parameter_page = 0
            self._refresh_midi_target_view()

    def cycle_midi_target(self) -> None:
        active = [target for target in MIDI_TARGET_NAMES if target in self.midi_mappings]
        if active:
            index = active.index(self.selected_midi_target) if self.selected_midi_target in active else -1
            self.select_midi_target(active[(index + 1) % len(active)])

    def _change_parameter_page(self, offset: int) -> None:
        self.parameter_page += offset
        self._refresh_midi_target_view()

    def _refresh_midi_target_view(self) -> None:
        for target, button in self.midi_target_buttons.items():
            button.setEnabled(target in self.midi_mappings)
            self._selected(button, target == self.selected_midi_target)
        target = self.selected_midi_target
        self.midi_target_label.setText(f"CONTROL / {MIDI_TARGET_NAMES[target]}" if target else "CONTROL / NONE")
        labels = self.midi_mappings.get(target, []) if target is not None else []
        names = self.parameter_names.get(target, []) if target is not None else []
        pages = max(1, (len(labels) + 3) // 4)
        self.parameter_page = max(0, min(self.parameter_page, pages - 1))
        start = self.parameter_page * 4
        for index, card in enumerate(self.parameter_cards):
            position = start + index
            visible = position < len(labels)
            card.setVisible(visible)
            card.parameter = names[position] if visible else None
            if visible:
                card.name.setText(labels[position])
                card.name.setToolTip(labels[position])
                card.base_slider.setAccessibleName(f"{labels[position]} base value")
                card.gain_slider.setAccessibleName(f"{labels[position]} audio gain")
                card.setEnabled(self.osc_handler is not None)
        self.empty_parameters.setVisible(not labels)
        self.previous_parameters.setEnabled(self.parameter_page > 0)
        self.next_parameters.setEnabled(self.parameter_page + 1 < pages)
        self.parameter_page_label.setText(f"{self.parameter_page + 1} / {pages}" if labels else "No parameters")
        self.refresh_parameter_values()

    def _parameter_changed(self, card: ParameterCard, value: float, gain: bool) -> None:
        if self.osc_handler is None or self.selected_midi_target is None or card.parameter is None:
            raise RuntimeError("Parameter controls require an active mapping")
        if gain:
            self.osc_handler.set_audio_gain(self.selected_midi_target, card.parameter, value)
        else:
            self.osc_handler.set_level(self.selected_midi_target, "midi", card.parameter, value)
        self.refresh_parameter_values()

    def refresh_parameter_values(self) -> None:
        if self.osc_handler is None:
            return
        full = self.osc_handler.audio_full
        self.audio_value.setText(f"{full:.2f}")
        self.audio_value.setToolTip(f"FULL audio level: {full:.8f}")
        self.audio_meter.setValue(round(min(1.0, full) * 1000))
        if self.selected_midi_target is not None:
            for card in self.parameter_cards:
                if card.parameter is not None:
                    card.update_levels(*self.osc_handler.get_parameter_levels(
                        self.selected_midi_target, card.parameter
                    ), full=full)

    def redraw_status_labels(self):
        statuses = (self.status_bar_container.fb0, self.status_bar_container.fb1)
        for fb, status in enumerate(statuses):
            if status is not None:
                colour = COLOUR_SCHEME[status.view_state]
                self.fb_view_labels[fb].setStyleSheet(
                    f"color: {colour}; font-size: 9px; border: 1px solid #36564a;"
                )
        self.midi_label.setStyleSheet(f"color: {COLOUR_SCHEME[self._midi_enabled]}; font-size: 10px;")
        audio_enabled = any(status is not None and status.audio_state for status in statuses)
        self.audio_label.setStyleSheet(f"color: {COLOUR_SCHEME[audio_enabled]}; font-size: 10px;")

    def set_midi_enabled(self, enabled: bool) -> None:
        self._midi_enabled = enabled
        self.redraw_status_labels()