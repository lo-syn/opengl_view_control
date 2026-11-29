from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

from schema import StatusBarContainer, StatusBarItem

#TODO: Add remapping of keys events to signals in settings.json
# for example, "keypress1": Qt.Key.Key_1, "keypress2": Qt.Key.Key_2, "keypress3": Qt.Key.Key_3, "keypressQ": Qt.Key.Key_Q
# and an additional dict for labelling keys more clearly
# for example: rightButton: "keypress1"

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
            f"QWidget {{ background-color: {COLOUR_SCHEME[None]}; color: #fff; }}"
        )
        status_layout = QHBoxLayout(self.status_bar)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(0)
        self.fb0_label = QLabel()
        self.fb1_label = QLabel()
        for index, label in enumerate(
            (self.fb0_label, self.fb1_label)
        ):
            if index:
                add_layout_separator(status_layout)
            label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            label.setIndent(4)
            status_layout.addWidget(label, 1)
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
        for index in range(2):
            # Avoid setting seperator for the first block
            if index:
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

            status = StatusBarItem(view_state=None, midi_state=False, audio_state=False)
            for index, (text, attribute, state) in enumerate((
                ("View", "view_label", status.view_state),
                ("MIDI", "midi_label", status.midi_state),
                ("Audio", "audio_label", status.audio_state),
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

            setattr(self.status_bar_container, f"fb{index}", status)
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
            f"QLabel {{ background-color: {COLOUR_SCHEME[None]}; color: #fff; padding: 4px 6px; }}"
        )
        layout.addWidget(self.message_bar)

    def clear_message_bar(self):
        self.message_bar.clear()

    def update_message_bar(self, text: str) -> None:
        """Update message bar text and immediately refresh the GUI """
        self.message_bar.setText(text)
        QApplication.processEvents()