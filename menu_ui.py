from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget
from PyQt6.QtGui import QKeyEvent

from schema import StatusBarContainer, StatusBarItem

#TODO: Add remapping of keys events to signals in settings.json
# for example, "keypress1": Qt.Key.Key_1, "keypress2": Qt.Key.Key_2, "keypress3": Qt.Key.Key_3, "keypressQ": Qt.Key.Key_Q
# and an additional dict for labelling keys more clearly
# for example: rightButton: "keypress1"

COLOUR_SCHEME = {
    None: "#222",
    True: "green",
    False: "red",
}

class DefaultListWidget(QListWidget):
    """ Create navigateable list widget """
    activateCurrentItem = pyqtSignal(QListWidgetItem)
    navigateRight = pyqtSignal()
    navigateLeft = pyqtSignal()
    closeRequested = pyqtSignal()
    keypress1 = pyqtSignal(QListWidgetItem)
    keypress2 = pyqtSignal(QListWidgetItem)
    #keypress3 = pyqtSignal(QListWidgetItem)
    keypressQ = pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent):
         # Handle key events for activating items and navigating
        if event.key() == Qt.Key.Key_Escape:
            self.closeRequested.emit()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            item = self.currentItem()
            if item is not None:
                self.activateCurrentItem.emit(item)
            event.accept()
            return
        if event.key() == Qt.Key.Key_1:
            item = self.currentItem()
            if item is not None:
                self.keypress1.emit(item)
            event.accept()
            return
        if event.key() == Qt.Key.Key_2:
            item = self.currentItem()
            if item is not None:
                self.keypress2.emit(item)
            event.accept()
            return
        
        #if event.key() == Qt.Key.Key_3:
        #    item = self.currentItem()
        #    if item is not None:
        #        self.keypress3.emit(item)
        #    event.accept()
        #    return
        if event.key() == Qt.Key.Key_Q:
            self.keypressQ.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Right:
            self.navigateRight.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Left:
            self.navigateLeft.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class MenuUI:
    def __init__(self, window: QWidget):
        window.setWindowTitle("Default menu")
        window.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        window.setFixedSize(680, 420)
        window.setStyleSheet(
            "QWidget { background-color: #000; color: #fff; }"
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
            "QWidget { background-color: #222; color: #fff; }"
        )
        status_layout = QHBoxLayout(self.status_bar)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(0)
        self.fb0_label = QLabel()
        self.fb1_label = QLabel()
        for index, label in enumerate(
            (self.fb0_label, self.fb1_label)
        ):
            label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            separator = " border-right: 1px solid #555;" if index < 1 else ""
            label.setStyleSheet(f"QLabel {{ padding: 4px 6px;{separator} }}")
            status_layout.addWidget(label, 1)
        layout.addWidget(self.status_bar)

        """ Add Input Status bar, displays the status of view, MIDI, and audio inputs """
        self.input_status_bar = QWidget()
        self.input_status_bar.setMinimumHeight(28)
        self.input_status_bar.setStyleSheet(
            "QWidget { background-color: #222; color: #fff; }"
        )
        input_status_layout = QHBoxLayout(self.input_status_bar)
        input_status_layout.setContentsMargins(0, 0, 0, 0)
        input_status_layout.setSpacing(0)
        self.input_status_labels = []
        self.input_view_labels = []
        self.input_midi_labels = []
        self.input_audio_labels = []
        self.status_bar_container = StatusBarContainer()
        for index in range(2):
            block = QWidget()
            block.setObjectName("inputStatusBlock")
            separator = "border-right: 1px solid #555;" if index < 1 else ""
            block.setStyleSheet(f"QWidget#inputStatusBlock {{ {separator} }}")
            block_layout = QHBoxLayout(block)
            block_layout.setContentsMargins(0, 0, 0, 0)
            block_layout.setSpacing(0)

            label = QLabel("Status")
            label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            label.setStyleSheet("QLabel { padding: 4px 6px; }")
            #block_layout.addWidget(label, 1)
            self.input_status_labels.append(label)

            status = StatusBarItem(view_state=False, midi_state=False, audio_state=False)
            setattr(self.status_bar_container, f"fb{index}", status)
            for text, labels, attribute in (
                ("View", self.input_view_labels, "view_label"),
                ("MIDI", self.input_midi_labels, "midi_label"),
                ("Audio", self.input_audio_labels, "audio_label"),
            ):
                indicator = QLabel(text)
                indicator.setAlignment(
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
                )
                if attribute == "view_label":
                    indicator.setStyleSheet(f"background-color: {COLOUR_SCHEME[None]};")
                elif attribute == "midi_label":
                    indicator.setStyleSheet(f"background-color: {COLOUR_SCHEME[False]};")
                elif attribute == "audio_label":
                    indicator.setStyleSheet(f"background-color: {COLOUR_SCHEME[False]};")
                
                setattr(status, attribute, indicator)
                block_layout.addWidget(indicator)
                labels.append(indicator)

            input_status_layout.addWidget(block, 1)
        layout.addWidget(self.input_status_bar)

        self.secondary_status_bar = QWidget()
        self.secondary_status_bar.setMinimumHeight(28)
        self.secondary_status_bar.setStyleSheet(
            "QWidget { background-color: #222; color: #fff; }"
        )
        self.secondary_status_layout = QHBoxLayout(self.secondary_status_bar)
        self.secondary_status_layout.setContentsMargins(0, 0, 0, 0)
        self.secondary_status_layout.setSpacing(0)
        layout.addWidget(self.secondary_status_bar)

        self.list_widget = DefaultListWidget()
        self.list_widget.setSpacing(3)
        layout.addWidget(self.list_widget)

        self.message_bar = QLabel()
        self.message_bar.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.message_bar.setWordWrap(True)
        self.message_bar.setMinimumHeight(28)
        self.message_bar.setStyleSheet(
            "QLabel { background-color: #222; color: #fff; padding: 4px 6px; }"
        )
        layout.addWidget(self.message_bar)