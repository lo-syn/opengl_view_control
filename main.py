import sys
import json
import logging
from pathlib import Path

from handlers.browser import BrowserHandler
from handlers.midi import MidiHandler
from handlers.osc import OscHandler
from handlers.shader import ShaderHandler
from handlers.framebuffer import FrameBufferHandler, KEY_PRESS_TO_FB_MAP
from handlers.isf_parser import ISFHandler

from handlers.audio import (
    AudioHandler,
    AudioOutputRouter,
    BLUETOOTH_CAPTURE_SINK,
)
from schema import DefaultMenuItem, SettingsMenuItem, StatusBarContainer, StatusBarItem

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtMultimedia import QMediaDevices
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
    QListWidget,
    QListWidgetItem,
)

logger = logging.getLogger(__name__)


class DefaultListWidget(QListWidget):
    # Create navigateable list widget
    activateCurrentItem = pyqtSignal(QListWidgetItem)
    navigateRight = pyqtSignal()
    navigateLeft = pyqtSignal()
    closeRequested = pyqtSignal()
    keypress1 = pyqtSignal(QListWidgetItem)
    keypress2 = pyqtSignal(QListWidgetItem)
    keypress3 = pyqtSignal(QListWidgetItem)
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
        if event.key() == Qt.Key.Key_3:
            item = self.currentItem()
            if item is not None:
                self.keypress3.emit(item)
            event.accept()
            return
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


class DefaultMenu(QWidget):
    def __init__(self):
        super().__init__()

        settings_path = Path(__file__).resolve().parent / "configs" / "settings.json"
        with settings_path.open("r", encoding="utf-8") as settings_file:
            self.app_settings = json.load(settings_file)

        self.default_shader_dir = Path(self.app_settings["shaders"]["directory_path"])
        self.shader_browser_filter: list[str] = self.app_settings["shaders"]["file_extensions"]

        self.settings = {
            "enable_midi": SettingsMenuItem(
                on_state_msg="enabled",
                off_state_msg="disabled",
                linked_function=self.set_midi_enabled,
            ),
            "enable_audio_input": SettingsMenuItem(
                status_labels=["disabled", "audio_file"],
                linked_function=self.set_audio_input_enabled,
            ),
            "enable_audio_output": SettingsMenuItem(
                on_state_msg="enabled",
                off_state_msg="disabled",
                linked_function=self.set_audio_output_enabled,
            ),
        }

        # Add handlers
        self.osc_handler = OscHandler()
        self.shader_handler = ShaderHandler(self.osc_handler)
        self.framebuffer_handler = FrameBufferHandler(self.osc_handler)
        self._current_fb = None
        self.isf_handler = ISFHandler()
        self.audio_handler = None

        # Audio mode state: 0=disabled, 1=audio_file
        self.audio_mode = 0
        self.file_audio_handler = None
        self.output_router = AudioOutputRouter(self._audio_output_failed)
        self.output_device_index = -1
        self.media_devices = QMediaDevices(self)
        self.media_devices.audioOutputsChanged.connect(self._audio_outputs_changed)

        self.setWindowTitle("Default menu")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        # Change window size to match desired dimensions (e.g. 680x420)
        self.setFixedSize(680, 420)
        self.setStyleSheet(
            "QWidget { background-color: #000; color: #fff; }"
            "QListWidget { border: 0; }"
            "QListWidget::item { padding: 0 6px; }"
            "QListWidget::item:selected { background-color: #555; color: #fff; }"
            "QListWidget QWidget { background-color: transparent; }"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)

        # Setup label for the title of the current menu
        self.title = QLabel()
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setStyleSheet("color: #fff; font-size: 9pt;")
        layout.addWidget(self.title)

        self.status_bar = QWidget()
        self.status_bar.setMinimumHeight(28)
        self.status_bar.setStyleSheet(
            "QWidget { background-color: #222; color: #fff; }"
        )
        status_layout = QHBoxLayout(self.status_bar)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(0)
        self.fb_inputs = {0: None, 1: None, 2: None}
        self.fb0_label = QLabel()
        self.fb1_label = QLabel()
        self.fb2_label = QLabel()
        """ Add labels for framebuffer status """
        for index, label in enumerate(
            (self.fb0_label, self.fb1_label, self.fb2_label)
        ):
            label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            separator = " border-right: 1px solid #555;" if index < 2 else ""
            label.setStyleSheet(f"QLabel {{ padding: 4px 6px;{separator} }}")
            status_layout.addWidget(label, 1)
        layout.addWidget(self.status_bar)
        self.update_framebuffer_status(self.framebuffer_handler)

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
        for index in range(3):
            block = QWidget()
            block.setObjectName("inputStatusBlock")
            separator = "border-right: 1px solid #555;" if index < 2 else ""
            block.setStyleSheet(f"QWidget#inputStatusBlock {{ {separator} }}")
            block_layout = QHBoxLayout(block)
            block_layout.setContentsMargins(0, 0, 0, 0)
            block_layout.setSpacing(0)

            label = QLabel("Status")
            label.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            label.setStyleSheet("QLabel { padding: 4px 6px; }")
            block_layout.addWidget(label, 1)
            self.input_status_labels.append(label)
            #self.set_labels_enabled([label], [0,1,2], False)

            setattr(self.status_bar_container, f"fb{index}", StatusBarItem(view_state=False, midi_state=False, audio_state=False))
            for text, labels in (
                ("View", self.input_view_labels),
                ("MIDI", self.input_midi_labels),
                ("Audio", self.input_audio_labels),
            ):
                indicator = QLabel(text)
                if text == "View":
                    setattr(getattr(self.status_bar_container,f"fb{index}"), "view_label", indicator)
                elif text == "MIDI":
                    setattr(getattr(self.status_bar_container,f"fb{index}"), "midi_label", indicator)
                elif text == "Audio":
                    setattr(getattr(self.status_bar_container,f"fb{index}"), "audio_label", indicator)  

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

        # Connect actions to functions
        self.status_labels: dict[str, QLabel] = {}
        self.shader_status_labels: dict[tuple[str, str], QLabel] = {}
        self.list_widget.activateCurrentItem.connect(self.activate_item)
        self.list_widget.currentRowChanged.connect(self.update_selected_row)

        self.list_widget.navigateRight.connect(self.navigate_right)
        self.list_widget.keypress1.connect(lambda item: self.number_key_pressed(item, 1))
        self.list_widget.keypress2.connect(lambda item: self.number_key_pressed(item, 2))
        self.list_widget.keypress3.connect(lambda item: self.number_key_pressed(item, 3))
        self.list_widget.keypressQ.connect(lambda:self.selection_key_pressed("Q"))
        self.list_widget.navigateLeft.connect(self.navigate_left)
        self.list_widget.closeRequested.connect(self.close)

        layout.addWidget(self.list_widget)

        # Create message bar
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

        self.current_page = "shaders"
        self.midi_handler = None
        self.midi_timer = None

        # Show shader menu by default
        self.show_shaders()

    @staticmethod
    def set_labels_enabled(labels: StatusBarItem, idx: list[int]|int,enabled: bool) -> None:
        background = "green" if enabled else "red"
        idx = [idx] if isinstance(idx, int) else idx
        for i in idx:
            labels[i].setStyleSheet(
                f"QLabel {{ background-color: {background}; color: black; padding: 4px 6px; }}"
            )

    def update_selected_row(self, selected_row: int):
        self.clear_message()
        for row_index in range(self.list_widget.count()):
            row = self.list_widget.itemWidget(self.list_widget.item(row_index))
            if row is not None:
                background = "#555" if row_index == selected_row else "transparent"
                row.setStyleSheet(f"background-color: {background};")

    def show_shaders(self):
        self.clear_message()
        # Show shader menu
        self.current_page = "shaders"
        self.title.setText("SHADER")
        self.list_widget.clear()

        # Browser handler and filter, specifically for shaders
        self.browser_handler = BrowserHandler(self.default_shader_dir, self.shader_browser_filter)
        
        self.shader_status_labels.clear()
        self.browser_handler.populate(self.list_widget)

        self.list_widget.setCurrentRow(0)

    def show_settings(self):
        self.clear_message()
        # Show settings menu
        self.current_page = "settings"
        self.title.setText("SETTINGS")
        self.list_widget.clear()
        self._populate_menu(self.settings)
        self.list_widget.setCurrentRow(0)

    def show_browser(self):
        #TODO: not working
        self.clear_message()
        # Show browser menu
        self.current_page = "browser"
        self.title.setText("BROWSER")
        try:
            self.browser_handler.populate(self.list_widget)
        except OSError as error:
            self._update_message(f"Could not read browser directory: {error}")
            return
        self.list_widget.setCurrentRow(0)

    def _populate_menu(
        self,
        menu_items: dict[str, DefaultMenuItem],
    ):
        insertion_row = 0
        for name, menu_item in menu_items.items():
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, name)
            row = self._create_settings_row(name, menu_item)
            self.list_widget.insertItem(insertion_row, item)
            insertion_row += 1
            item.setSizeHint(row.sizeHint())
            self.list_widget.setItemWidget(item, row)

    def navigate_right(self):
        if self.current_page == "shaders":
            self.show_settings()
        elif self.current_page == "settings":
            self.show_browser()

    def navigate_left(self):
        if self.current_page == "browser":
            self.show_settings()
        elif self.current_page == "settings":
            self.show_shaders()

    def selection_key_pressed(self, key_letter: str):
        if self.current_page == "shaders":
            """ Handle selection key press for the current framebuffer """
            fb = KEY_PRESS_TO_FB_MAP.get(key_letter)
            if fb is None:
                return
            if not self.fb_inputs.get(fb):
                self._update_message(f"Fb{fb} is not initialized / has no inputs")
                return
            if self.midi_handler is None:
                self._update_message("MIDI handler is not initialized")
                return
            """ Set the destination mapping for MIDI and OSC handlers """
            self.midi_handler.set_destination_mapping(self.fb_inputs[fb])
            self.osc_handler.set_current_address(f"/fb{fb}")


    def number_key_pressed(self, item: QListWidgetItem, key_no: int):
        if self.current_page == "shaders":
            """ Sets the shader to the specified framebuffer """
            shader_path = item.data(Qt.ItemDataRole.UserRole)
            if Path(shader_path).is_dir():
                return
            current_fb_status = self.framebuffer_handler.framebuffer_status[KEY_PRESS_TO_FB_MAP[key_no]]
            shader = Path(shader_path).name

            """ Check if the shader is an ISF shader and parse its metadata """
            is_isf, _, isf_metadata = self.isf_handler.parse_file(shader_path)
            self.isf_inputs = self.isf_handler.parse_input(isf_metadata)
            self.fb_inputs[KEY_PRESS_TO_FB_MAP[key_no]] = self.isf_inputs

            """ Clear the secondary status layout before adding new parameter labels """
            while self.secondary_status_layout.count():
                item = self.secondary_status_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

            parameter_labels = []
            if is_isf:
                """ Generate parameter labels for ISF inputs """
                for input_name, isf_input in self.isf_inputs.items():
                    parameter_labels.append(isf_input.label or input_name)

                for index, label in enumerate(
                    parameter_labels
                ):
                    label_widget = QLabel(label)
                    label_widget.setAlignment(
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                    )
                    separator = " border-right: 1px solid #555;" if index < 2 else ""
                    label_widget.setStyleSheet(f"QLabel {{ padding: 4px 6px;{separator} }}")
                    self.secondary_status_layout.addWidget(label_widget, 1)

                self._update_message(f"Loaded ISF shader: {isf_metadata.name or shader}")
            else:

                self._update_message(f"Loaded non-ISF shader: {shader}")

            label = getattr(self, f"fb{KEY_PRESS_TO_FB_MAP[key_no]}_label")
            """ Update the framebuffer label with the load status """
            is_loaded = self.framebuffer_handler.load_to_fb(KEY_PRESS_TO_FB_MAP[key_no], shader)
            label.setText(f"fb{KEY_PRESS_TO_FB_MAP[key_no]}: {is_loaded}")

            """ Sends the enable framebuffer command via OSC """
            self._current_fb = self.framebuffer_handler.enable_fb(KEY_PRESS_TO_FB_MAP[key_no])
            """ Sends the shader filepath via OSC """
            if not is_loaded:
                self._update_message(f"Reset fb{KEY_PRESS_TO_FB_MAP[key_no]}")
                self.shader_handler.send_shader(shader_path, reset=True)
            else:
                self.shader_handler.send_shader(shader_path)


    def clear_message(self):
        self.message_bar.clear()

    def update_framebuffer_status(self, framebuffer_handler: FrameBufferHandler):
        self.fb0_label.setText(f"fb0: {framebuffer_handler.framebuffer_status[0]}")
        self.fb1_label.setText(f"fb1: {framebuffer_handler.framebuffer_status[1]}")
        self.fb2_label.setText(f"fb2: {framebuffer_handler.framebuffer_status[2]}")

    def set_midi_enabled(self, enabled: bool) -> bool:
        if enabled:
            if self.midi_handler is not None:
                self.status_labels["enable_midi"].setText("enabled")
            try:
                midi_handler = MidiHandler(self.osc_handler)
                midi_handler.open_midi_input()
            except Exception as error:
                self.status_labels["enable_midi"].setText("disabled")
                self._update_message(str(error))
                return False

            self.midi_handler = midi_handler
            self.midi_timer = QTimer(self)
            self.midi_timer.timeout.connect(self.midi_handler.read_midi)
            self.midi_timer.start(5)

            return True

        # Handles disabling QTimer
        if self.midi_timer is not None:
            self.midi_timer.stop()
            self.midi_timer = None
        # Handles disabling MIDI input
        if self.midi_handler is not None:
            self.midi_handler.close_midi_input()
            self.midi_handler = None
        return False

    def set_audio_input_enabled(self, enabled: bool) -> bool:
        """
        Cycle through audio modes:
        - Disabled (0) → Audio File (1) → Disabled (0)
        
        When enabled=True, advance to next mode.
        When enabled=False, go to disabled mode.
        """
        try:
            if not enabled:
                self._stop_all_audio()
                self.audio_mode = 0
                return False
            
            self.audio_mode = (self.audio_mode + 1) % 2
            if self.audio_mode == 1:
                self._stop_all_audio()
                if self.file_audio_handler is None:
                    self.file_audio_handler = AudioHandler(self.osc_handler)
                    self.file_audio_handler.set_output_router(self.output_router)
                self.file_audio_handler.play()
                self._update_message(f"Playing audio file: {self.file_audio_handler.active_audio_file}")
                return True
            
            # audio_mode == 0
            else:
                self._stop_all_audio()
                return False
        except (ImportError, FileNotFoundError) as error:
            # Only catch setup errors, not connection errors
            self._stop_all_audio()
            self.audio_mode = 0
            self._update_message(f"Could not enable audio: {error}")
            return False

    def _apply_audio_output(self) -> None:
        if self.file_audio_handler is not None:
            self.file_audio_handler.set_output_router(self.output_router)

    def _audio_output_failed(self, name: str) -> None:
        # Handles closing output router and logging failure
        self.output_router.disconnect()
        self._apply_audio_output()
        self.settings["enable_audio_output"].state = False
        if self.current_page == "settings" and "enable_audio_output" in self.status_labels:
            self.status_labels["enable_audio_output"].setText("disabled")
        self._update_message(f"Unable to connect to {name}")

    def _audio_outputs_changed(self) -> None:
        device = self.output_router.device
        if device is not None and not any(
            candidate.id() == device.id() for candidate in self._available_audio_outputs()
        ):
            self._audio_output_failed(device.description())

    @staticmethod
    def _available_audio_outputs():
        """Return a list of available audio output devices, excluding the Bluetooth capture sink."""
        return [
            device
            for device in QMediaDevices.audioOutputs()
            if device.description() != BLUETOOTH_CAPTURE_SINK
        ]

    def set_audio_output_enabled(self, enabled: bool) -> bool:
        if not enabled:
            self.output_router.disconnect()
            self._apply_audio_output()
            self.output_device_index = -1
            return False

        devices = self._available_audio_outputs()
        if not devices:
            self._audio_output_failed("output device")
            self.output_device_index = -1
            return False
        self.output_device_index += 1
        if self.output_device_index >= len(devices):
            return self.set_audio_output_enabled(False)
        device = devices[self.output_device_index]
        try:
            connected = self.output_router.connect(device)
        except (OSError, RuntimeError):
            logger.exception("Could not open output device %s", device.description())
            connected = False
        if not connected:
            self._audio_output_failed(device.description())
            return False
        self._apply_audio_output()
        return True
    
    def _stop_all_audio(self):
        """Stop all audio handlers."""
        if self.file_audio_handler is not None:
            try:
                self.file_audio_handler.stop()
            except Exception:
                pass

    def _update_message(self, text: str) -> None:
        """Update message bar text and immediately refresh the GUI """
        self.message_bar.setText(text)
        QApplication.processEvents()

    def _create_settings_row(
        self, name: str, menu_item: DefaultMenuItem
    ):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addWidget(QLabel(name))
        row_layout.addStretch()

        
        # Special handling for audio mode display
        if name == "enable_audio_input":
            status = QLabel(self.settings[name].status_labels[self.audio_mode])
        elif name == "enable_audio_output" and self.output_router.device is not None:
            status = QLabel(self.output_router.device.description())

        elif menu_item.state:
            status = QLabel(menu_item.on_state_msg)
        else:
            status = QLabel(menu_item.off_state_msg)
        
        status.setObjectName("activeStatus")
        self.status_labels[name] = status
        row_layout.addWidget(status)
        return row

    def _run_settings_option(self, name: str):
        if name not in self.settings.keys():
            self._update_message("Attempting to run missing setting")
            return
        current_setting: SettingsMenuItem = self.settings[name]
        current_state = current_setting.state
        
        # Special handling for audio mode cycling - always advance mode
        if name == "enable_audio_input":
            # For audio, we always pass True to cycle through modes
            # We never toggle off/on, we cycle between disabled and file audio
            state = current_setting.linked_function(True)
            
            # Always keep button state as True (we're in audio mode selection)
            # This ensures next press advances to next mode, not toggles back
            current_setting.state = True
            
            # Update label with current mode name
            mode_name = self.settings[name].status_labels[self.audio_mode]
            self.status_labels[name].setText(mode_name)
        elif name == "enable_audio_output":
            state = current_setting.linked_function(True)
            current_setting.state = state
            device = self.output_router.device
            self.status_labels[name].setText(
                device.description() if device is not None else current_setting.off_state_msg
            )
        else:
            # Normal toggle for other settings
            state = current_setting.linked_function(not current_state)
            current_setting.state = state
            
            if state:
                self.status_labels[name].setText(current_setting.on_state_msg)
            else:
                self.status_labels[name].setText(current_setting.off_state_msg)

    def activate_item(self, item):
        self.clear_message()
        name = item.data(Qt.ItemDataRole.UserRole)
        if Path(name).is_dir():
            self.browser_handler.toggle_directory(self.list_widget, item)
            return

        if self.current_page == "settings":
            self._run_settings_option(name)
            return
        if self.current_page == "shaders":
            self.shader_handler.send_shader(name)
            return
        if self.current_page == "browser":
            try:
                self.browser_handler.toggle_directory(self.list_widget, item)
            except OSError as error:
                self._update_message(f"Could not read directory: {error}")
            return

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        """Clean up all resources on application exit.
        
        Stop audio before exiting.
        """
        logger.info("Application closing - cleaning up resources...")

        # Stop all audio playback
        self.set_midi_enabled(False)
        self._stop_all_audio()
        self.output_router.disconnect()
        
        # Close OSC socket
        self.osc_handler.udp_socket.close()
        
        super().closeEvent(event)


def main():
    # Configure logging to show all debug messages
    # Set level to INFO for production, DEBUG for troubleshooting
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    app = QApplication(sys.argv)
    menu = DefaultMenu()

    screen_geometry = app.primaryScreen().availableGeometry()
    x_position = (screen_geometry.width() - menu.width()) // 2
    y_position = screen_geometry.height() - menu.height() - 18
    menu.move(screen_geometry.x() + x_position, screen_geometry.y() + y_position)
    menu.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
