from collections.abc import Callable, Mapping
from pydoc import text

from PyQt6.QtCore import QModelIndex, QPersistentModelIndex, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication
from dataclasses import asdict

from schema import StatusBarContainer, StatusBarItem

""" This module defines the MenuUI class and related components for handling
    key mappings, list widget interactions, and the status bar
    Serves as the central interface for managing the menu UI components
"""

COLOUR_SCHEME = {
    None: "#484848",
    True: "#5ba872",
    False: "#c95b5b",
}


def add_layout_separator(layout: QHBoxLayout) -> None:
    separator = QWidget()
    separator.setFixedWidth(4)
    separator.setStyleSheet("background-color: #000;")
    layout.addWidget(separator)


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
        if self.count():
            row = self.currentRow()
            self.setCurrentRow(max(0, min(self.count() - 1, row + offset)))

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


class MenuUI:
    def __init__(self, window: QWidget, key_mapping: Mapping[str, str]):
        window.setWindowTitle("Default menu")
        window.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        window.setFixedSize(420, 280)
        window.setStyleSheet(
            "QWidget { background-color: #000; color: #fff; font-size: 7pt; }"
            "QListWidget { border: 0; }"
            "QListWidget::item { padding: 0 6px; }"
            "QListWidget::item:selected { background-color: #555; color: #fff; }"
            "QListWidget QWidget { background-color: transparent; }"
        )

        layout = QVBoxLayout(window)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)

        self.title = QLabel()
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setStyleSheet("color: #fff; font-size: 9pt;")
        layout.addWidget(self.title)

        """ Add Framebuffer Status bar, displays what is currently bound to each framebuffer """
        self.status_bar = QWidget()
        self.status_bar.setMinimumHeight(28)
        self.status_bar.setStyleSheet(
            f"QWidget {{ background-color: {COLOUR_SCHEME[None]}; color: #fff; }}"
        )
        status_layout = QHBoxLayout(self.status_bar)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(0)
        self.fb_labels = {0: QLabel(), 1: QLabel()}
        self.fb_fx_labels = {}
        self.fb_fx_states: dict[int, bool | None] = {0: None, 1: None}
        for index, label in enumerate(
            (self.fb_labels[0], self.fb_labels[1])
        ):
            if index:
                add_layout_separator(status_layout)
                self.mix_label = QLabel("MIX")
                self.mix_label.setAlignment(
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
                )
                self.set_mix_state(None)
                status_layout.addWidget(self.mix_label)
                add_layout_separator(status_layout)
            block = QWidget()
            block_layout = QHBoxLayout(block)
            block_layout.setContentsMargins(0, 0, 0, 0)
            block_layout.setSpacing(0)
            label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            label.setIndent(4)
            block_layout.addWidget(label, 1)
            add_layout_separator(block_layout)
            fx_label = QLabel("FX")
            fx_label.setAlignment(
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
            )
            fx_label.setStyleSheet(
                f"background-color: {COLOUR_SCHEME[None]}; padding: 0 6px;"
            )
            self.fb_fx_labels[index] = fx_label
            block_layout.addWidget(fx_label)
            status_layout.addWidget(block, 1)
        layout.addWidget(self.status_bar)

        """ Add Input Status bar, displays the status of view, MIDI, and audio inputs """
        self.input_status_bar = QWidget()
        self.input_status_bar.setMinimumHeight(28)
        self.input_status_bar.setStyleSheet(
            f"QWidget {{ background-color: {COLOUR_SCHEME[None]}; color: #fff; }}"
        )
        self.input_status_layout = QHBoxLayout(self.input_status_bar)
        self.input_status_layout.setContentsMargins(0, 0, 0, 0)
        self.input_status_layout.setSpacing(0)
        self.status_bar_container = StatusBarContainer()
        for i in range(2):
            # Avoid setting seperator for the first block
            if i:
                add_layout_separator(self.input_status_layout)

            block = QWidget()
            block.setObjectName("inputStatusBlock")
            block_layout = QHBoxLayout(block)
            block_layout.setContentsMargins(0, 0, 0, 0)
            block_layout.setSpacing(0)

            label = QLabel("Status")
            label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            label.setStyleSheet("QLabel { padding: 4px 6px; }")

            status = StatusBarItem(view_state=None, midi_state=False, audio_state=False, fx_state=False)
            for index, (text, attribute, state) in enumerate((
                ("View", "view_label", status.view_state),
                ("MIDI->Fb", "midi_label", status.midi_state),
                ("Audio", "audio_label", status.audio_state),
                ("MIDI->Fx", "fx_label", status.fx_state)
            )):
                if index:
                    add_layout_separator(block_layout)
                indicator = QLabel(text)
                indicator.setAlignment(
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
                )
                indicator.setStyleSheet(f"background-color: {COLOUR_SCHEME[state]};")

                setattr(status, attribute, indicator)
                block_layout.addWidget(indicator)

            setattr(self.status_bar_container, f"fb{i}", status)
            self.input_status_layout.addWidget(block, 1)

        layout.addWidget(self.input_status_bar)

        """ Add secondary status bar; can be updated with misc parameters """
        self.secondary_status_bar = QWidget()
        self.secondary_status_bar.setMinimumHeight(28)
        self.secondary_status_bar.setStyleSheet(
           f"QWidget {{ background-color: {COLOUR_SCHEME[None]}; color: #fff; }}"
        )
        self.secondary_status_layout = QHBoxLayout(self.secondary_status_bar)
        self.secondary_status_layout.setContentsMargins(0, 0, 0, 0)
        self.secondary_status_layout.setSpacing(0)
        self.midi_target_label = QLabel("MIDI target:")
        self.midi_target_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.midi_target_label.setStyleSheet("QLabel { padding: 4px 6px; }")
        self.secondary_status_layout.addWidget(self.midi_target_label)
        layout.addWidget(self.secondary_status_bar)

        self.list_widget = DefaultListWidget(key_mapping)
        self.list_widget.setSpacing(3)
        layout.addWidget(self.list_widget)

        self.message_bar = QLabel()
        self.message_bar.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.message_bar.setWordWrap(True)
        self.message_bar.setMinimumHeight(28)
        self.message_bar.setStyleSheet(
            f"QLabel {{ background-color: {COLOUR_SCHEME[None]}; color: #fff; padding: 4px 6px; }}"
        )
        layout.addWidget(self.message_bar)

    def clear_message_bar(self):
        self.message_bar.clear()

    def update_message_bar(self, text: str) -> None:
        """Update message bar text and immediately refresh the GUI """
        self.message_bar.setText(text)
        QApplication.processEvents()

    def update_fb_status(self, fb_labels: dict[int, str | bool | None]) -> None:
        for fb_index, status in fb_labels.items():
            self.fb_labels[fb_index].setText(str(status))

    def set_fb_fx_state(self, fb_index: int, state: bool | None) -> None:
        """Set the top-row FX indicator independently for a framebuffer."""
        label = self.fb_fx_labels[fb_index]
        colour = COLOUR_SCHEME[state]
        self.fb_fx_states[fb_index] = state
        label.setStyleSheet(f"background-color: {colour}; padding: 0 6px;")

    def set_mix_state(self, state: bool | None) -> None:
        self.mix_label.setStyleSheet(
            f"background-color: {COLOUR_SCHEME[state]}; padding: 0 6px;"
        )

    def update_midi_target(self, text: str) -> None:
        self.midi_target_label.setText(f"MIDI target: {text}" if text else "MIDI target:")

    def clear_secondary_status_layout(self):
        while self.secondary_status_layout.count() > 1:
            item = self.secondary_status_layout.takeAt(1)
            if item.widget():
                item.widget().deleteLater()

    def populate_secondary_status_layout(self, labels: list[str]):
        self.clear_secondary_status_layout()
        for index, label in enumerate(labels):
            label_widget = QLabel(label)
            label_widget.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            separator = " border-right: 1px solid #555;" if index < len(labels) - 1 else ""
            label_widget.setStyleSheet(f"QLabel {{ padding: 4px 6px;{separator} }}")
            self.secondary_status_layout.addWidget(label_widget, 1)

    def redraw_status_labels(self):
        """ Redraw the status labels """
        status_labels = [self.status_bar_container.fb0, self.status_bar_container.fb1]
        for label in status_labels:
            view_state = label.view_state
            midi_state = label.midi_state
            audio_state = label.audio_state
            fx_state = label.fx_state
            label.view_label.setStyleSheet(f"background-color: {COLOUR_SCHEME[view_state]};")
            label.midi_label.setStyleSheet(f"background-color: {COLOUR_SCHEME[midi_state]};")
            label.audio_label.setStyleSheet(f"background-color: {COLOUR_SCHEME[audio_state]};")
            label.fx_label.setStyleSheet(f"background-color: {COLOUR_SCHEME[fx_state]};")