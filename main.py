import sys
import json
from pathlib import Path
import logging

from handlers.browser import BrowserHandler
from handlers.effects import EffectShaderHandler
from handlers.midi import MidiHandler
from handlers.osc import OscHandler
from handlers.shader import ShaderHandler
from handlers.transitions import MixShaderHandler
from handlers.framebuffer import FrameBufferHandler
from handlers.video import VideoHandler
from handlers.isf_parser import ISFParser, ISFHandler
from handlers.audio import AudioHandler
from handlers.view import ViewHandler

from menu_ui import MenuUI
from schema import DefaultMenuItem, SettingsMenuItem, StatusBarItem

from PyQt6.QtCore import Qt, QTimer, QSize
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QHBoxLayout,
    QWidget,
    QListWidgetItem,
    QSizePolicy,
)

logger = logging.getLogger(__name__)


class DefaultMenu(QWidget):
    def __init__(self):
        super().__init__()

        settings_path = Path(__file__).resolve().parent / "configs" / "settings.json"
        with settings_path.open("r", encoding="utf-8") as settings_file:
            self.app_settings = json.load(settings_file)

        self.default_shader_dir = Path(self.app_settings["shaders"]["directory_path"])
        self.default_video_dir = Path(self.app_settings["videos"]["directory_path"])
        self.default_effect_shader_dir = Path(self.app_settings["effect_shaders"]["directory_path"])
        self.default_mix_shader_dir = Path(self.app_settings["transition_shaders"]["directory_path"])
        self.shader_browser_filter: list[str] = self.app_settings["shaders"]["file_extensions"]
        self.video_browser_filter: list[str] = self.app_settings["videos"]["file_extensions"]
        self.effect_shader_browser_filter: list[str] = self.app_settings["effect_shaders"]["file_extensions"]
        self.mix_shader_browser_filter: list[str] = self.app_settings["transition_shaders"]["file_extensions"]

        self.settings = {
            "enable_midi": SettingsMenuItem(
                on_state_msg="enabled",
                off_state_msg="disabled",
                linked_function=self.set_midi_enabled,
            ),
            "audio_input_device": SettingsMenuItem(
                linked_function=self.cycle_audio_input_device,
            ),
            "audio_output_device": SettingsMenuItem(
                linked_function=self.cycle_audio_output_device,
            ),
            "enable_audio_engine": SettingsMenuItem(
                on_state_msg="ON",
                off_state_msg="OFF",
                linked_function=self.set_audio_engine_enabled,
            ),
        }

        """ Add handlers, primarily used for OSC communication and media handling. """
        self.osc_handler = OscHandler()
        self.shader_handler = ShaderHandler(self.osc_handler)
        self.fb_handler = FrameBufferHandler(self.osc_handler)
        self.view_handler = ViewHandler(self.osc_handler)
        self.video_handler = VideoHandler(self.osc_handler)
        self.audio_handler = AudioHandler()
        self.isf_parser = ISFParser()
        self.isf_handler = ISFHandler()
        self.fx_isf_handler = ISFHandler()
        self.mix_isf_handler = ISFHandler()
        self.fx_shader_handler = EffectShaderHandler(self.osc_handler)
        self.mix_shader_handler = MixShaderHandler(self.osc_handler)
        self.current_mix_shader: str | None = None

        self._current_fb = None
        self._fb_inputs = {0: None, 1: None}

        self.audio_input_index = 0
        self.audio_output_index = 0
        self.audio_engine_enabled = False
        self._audio_engine_closed = False
        self.audio_timer = QTimer(self)
        self.audio_timer.timeout.connect(self.read_audio)

        self.ui = MenuUI(self, self.app_settings["key_mapping"], self.osc_handler)
        self.ui.update_fb_status(self.fb_handler.status)

        # Connect actions to functions
        self.ui.list_widget.activateCurrentItem.connect(self.activate_item)
        self.ui.list_widget.currentRowChanged.connect(self.update_selected_row)
        self.ui.list_widget.navigateRight.connect(self.navigate_right)
        self.ui.list_widget.load_to_fb0.connect(lambda item: self.load_btn_pressed(item, 0))
        self.ui.list_widget.load_to_fb1.connect(lambda item: self.load_btn_pressed(item, 1))
        self.ui.list_widget.reset_load.connect(self.reset_load)
        self.ui.list_widget.ctrl_fb0.connect(lambda:self.ctrl_btn_pressed(0))
        self.ui.list_widget.ctrl_fb1.connect(lambda:self.ctrl_btn_pressed(1))
        self.ui.list_widget.input_fb0.connect(lambda:self.input_btn_pressed(0))
        self.ui.list_widget.input_fb1.connect(lambda:self.input_btn_pressed(1))
        self.ui.list_widget.view_fb0.connect(lambda:self.view_btn_pressed(0))
        self.ui.list_widget.view_fb1.connect(lambda:self.view_btn_pressed(1))
        self.ui.list_widget.navigateLeft.connect(self.navigate_left)
        self.ui.list_widget.closeRequested.connect(self.close)
        self.ui.list_widget.pageRequested.connect(self.show_page)

        self.status_labels: dict[str, QLabel] = {}
        self.shader_status_labels: dict[tuple[str, str], QLabel] = {}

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
        self.ui.clear_message_bar()
        for row_index in range(self.ui.list_widget.count()):
            row = self.ui.list_widget.itemWidget(self.ui.list_widget.item(row_index))
            if row is not None:
                background = "#183743" if row_index == selected_row else "transparent"
                row.setStyleSheet(f"background-color: {background};")

    def show_shaders(self):
        self.ui.clear_message_bar()
        """ Show shader menu """
        self.current_page = "shaders"
        self.ui.list_widget.set_load_hold_enabled(True)
        self.ui.set_page("shaders")
        self.ui.list_widget.clear()

        """ Browser handler and filter, specifically for shaders """
        self.browser_handler = BrowserHandler(self.default_shader_dir, self.shader_browser_filter)
        
        self.shader_status_labels.clear()
        self.browser_handler.populate(self.ui.list_widget)

        self.ui.list_widget.setCurrentRow(0)

    def show_videos(self):
        self.ui.clear_message_bar()
        self.current_page = "videos"
        self.ui.list_widget.set_load_hold_enabled(True)
        self.ui.set_page("videos")
        self.ui.list_widget.clear()

        self.browser_handler = BrowserHandler(self.default_video_dir, self.video_browser_filter)
        self.browser_handler.populate(self.ui.list_widget)

        self.ui.list_widget.setCurrentRow(0)

    def show_effects(self):
        self.ui.clear_message_bar()
        self.current_page = "effects"
        self.ui.list_widget.set_load_hold_enabled(False)
        self.ui.set_page("effects")
        self.ui.list_widget.clear()

        self.browser_handler = BrowserHandler(self.default_effect_shader_dir, self.effect_shader_browser_filter)
        self.browser_handler.populate(self.ui.list_widget)

        self.ui.list_widget.setCurrentRow(0)

    def show_transitions(self):
        self.ui.clear_message_bar()
        self.current_page = "transitions"
        self.ui.list_widget.set_load_hold_enabled(False)
        self.ui.set_page("transitions")
        self.ui.list_widget.clear()

        self.browser_handler = BrowserHandler(self.default_mix_shader_dir, self.mix_shader_browser_filter)
        self.browser_handler.populate(self.ui.list_widget)

        self.ui.list_widget.setCurrentRow(0)

    def show_settings(self):
        self.ui.clear_message_bar()
        # Show settings menu
        self.current_page = "settings"
        self.ui.list_widget.set_load_hold_enabled(False)
        self.ui.set_page("settings")
        self.ui.list_widget.clear()
        self._populate_menu(self.settings)
        self.ui.list_widget.setCurrentRow(0)

    def show_browser(self):
        #TODO: not working
        self.ui.clear_message_bar()
        # Show browser menu
        self.current_page = "browser"
        self.ui.list_widget.set_load_hold_enabled(False)
        self.ui.set_page("browser")
        try:
            self.browser_handler.populate(self.ui.list_widget)
        except OSError as error:
            self.ui.clear_message_bar()
            self.ui.update_message_bar(f"Could not read browser directory: {error}")
            return
        self.ui.list_widget.setCurrentRow(0)

    def _populate_menu(
        self,
        menu_items: dict[str, DefaultMenuItem],
    ):
        insertion_row = 0
        for name, menu_item in menu_items.items():
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, name)
            row = self._create_settings_row(name, menu_item)
            self.ui.list_widget.insertItem(insertion_row, item)
            insertion_row += 1
            item.setSizeHint(QSize(0, 36))
            self.ui.list_widget.setItemWidget(item, row)

    def show_page(self, page: str) -> None:
        pages = {
            "shaders": self.show_shaders, "videos": self.show_videos,
            "effects": self.show_effects, "transitions": self.show_transitions,
            "settings": self.show_settings,
        }
        try:
            pages[page]()
        except OSError as error:
            logger.exception("Could not open media page")
            self.ui.update_message_bar(f"Could not open {page}: {error}")

    def _set_ui_midi_mapping(self, target: str, handler: ISFHandler, fb: int, select: bool = False) -> None:
        if self.midi_handler is None:
            raise RuntimeError("Cannot display MIDI controls without a MIDI handler")
        names = list(self.midi_handler.midi_maps[target].values())
        labels_by_name = {
            param.name: param.label or label
            for label, param in handler.isf_inputs.get(fb, {}).items()
        }
        self.ui.set_midi_mapping(
            target, [labels_by_name[name] for name in names],
            select=select, parameter_names=names,
        )

    def navigate_right(self):
        if self.current_page == "shaders":
            self.show_videos()
        elif self.current_page == "videos":
            self.show_effects()
        elif self.current_page == "effects":
            self.show_transitions()
        elif self.current_page == "transitions":
            self.show_settings()
        elif self.current_page == "settings":
            self.show_browser()

    def navigate_left(self):
        if self.current_page == "browser":
            self.show_settings()
        elif self.current_page == "settings":
            self.show_transitions()
        elif self.current_page == "transitions":
            self.show_effects()
        elif self.current_page == "effects":
            self.show_videos()
        elif self.current_page == "videos":
            self.show_shaders()

    def ctrl_btn_pressed(self, key_letter: str):
        if self.current_page == "shaders" or self.current_page == "videos":
            """ Handle selection key press for the current framebuffer """
            fb = key_letter
            if fb is None:
                return

            """ Framebuffer Check"""
            if not self.fb_handler.status.get(fb):
                self.ui.update_message_bar(f"Fb{fb} is not initialized / has no inputs")
                return
            if self.midi_handler is None:
                self.ui.update_message_bar("MIDI handler is not initialized")
                return

            current_status_label = getattr(self.ui.status_bar_container, f"fb{fb}")

            ''' Check if previous MIDI mapping exists, if it does, reset'''
            fb_midi_target = f"/fb{fb}"
            if current_status_label.midi_state:
                self.ui.update_message_bar(f"Previous mapping exists for {fb_midi_target}")
                self.midi_handler.set_destination_mapping(fb_midi_target, reset=True)
                setattr(current_status_label, "midi_state", False)
                self.ui.remove_midi_mapping(fb_midi_target)
                self.ui.update_message_bar(f"Reset MIDI->Fb on Fb{fb}")
                self.ui.redraw_status_labels()
                return      

            """ Set MIDI mapping for the framebuffer """
            self.midi_handler.set_destination_mapping(f"/fb{fb}", reset=True)
            self.midi_handler.set_destination_mapping(f"/fb{fb}", self.isf_handler.isf_inputs.get(fb, {}))

            self._set_ui_midi_mapping(fb_midi_target, self.isf_handler, fb, select=True)
            self.ui.update_message_bar(f"Controlling Fb{fb}")
            setattr(current_status_label, "midi_state", True)
            self.ui.redraw_status_labels()
            return


        if self.current_page == "effects":
            """ Handle selection key press for the current framebuffer """
            fb = key_letter
            if fb is None:
                return

            """ FX Check """
            if not self.fb_handler.status.get(fb):
                self.ui.update_message_bar(f"Fb{fb} is not initialized / has no inputs")
                return
            if self.midi_handler is None:
                self.ui.update_message_bar("MIDI handler is not initialized")
                return

            current_status_label = getattr(self.ui.status_bar_container, f"fb{fb}")
            if self.ui.fb_fx_states[fb] is False:
                self.ui.update_message_bar(f"No FX loaded on Fb{fb}")
                return

            #TODO: If no fx loaded to fb, return
            
            ''' Check if previous mapping exists'''
            fx_midi_target = f"/fb{fb}/fx"
            if current_status_label.fx_state:
                self.midi_handler.set_destination_mapping(fx_midi_target, reset=True)
                setattr(current_status_label, "fx_state", False)
                self.ui.remove_midi_mapping(fx_midi_target)
                self.ui.update_message_bar(f"Reset FX on Fb{fb}")
                self.ui.redraw_status_labels()
                return

            """ Set MIDI mapping for the FX on the framebuffer """
            self.midi_handler.set_destination_mapping(fx_midi_target, self.fx_isf_handler.isf_inputs.get(fb, {}))

            self._set_ui_midi_mapping(fx_midi_target, self.fx_isf_handler, fb, select=True)
            self.ui.update_message_bar(f"Controlling Fb{fb}")
            setattr(current_status_label, "fx_state", True)
            self.ui.redraw_status_labels()
            return
        
        if self.current_page == "transitions":
            """ Handle selection key press for the current framebuffer """
            fb = key_letter
            if fb is None:
                return

            if self.current_mix_shader is None:
                self.ui.update_message_bar("No Mix shader loaded")
                return

            """ FX Check """
            if self.midi_handler is None:
                self.ui.update_message_bar("MIDI handler is not initialized")
                return

            ''' Check if previous mapping exists'''
            mix_midi_target = f"/mix"
            
            """ Check if mix has midi map, therefore is loaded """
            mix_midi_map = getattr(self.midi_handler, "midi_maps")
            if mix_midi_map.get(mix_midi_target):
                self.midi_handler.set_destination_mapping(mix_midi_target, reset=True)
                self.ui.remove_midi_mapping(mix_midi_target)
                self.ui.update_message_bar(f"Unmap Mix Shader")
                self.ui.redraw_status_labels()
                return

            self.midi_handler.set_destination_mapping(mix_midi_target, reset=True)
            self.midi_handler.set_destination_mapping(mix_midi_target, self.mix_isf_handler.isf_inputs[fb])
            self._set_ui_midi_mapping(mix_midi_target, self.mix_isf_handler, fb, select=True)
            self.ui.update_message_bar(f"Controlling Mix")
            return

            


    def reset_load(self, fb: int):
        if self.current_page not in ("shaders", "videos"):
            return

        media_type = self.fb_handler.media_type[fb]
        if media_type == "shader":
            self.shader_handler.send_shader(fb, "", reset=True)
        elif media_type == "video":
            self.video_handler.send_video(fb, "", reset=True)
        else:
            self.ui.update_message_bar(f"No shader or video loaded on fb{fb}")
            return

        self.fb_handler.clear_fb(fb)
        self.ui.update_fb_status(self.fb_handler.status)
        self.isf_handler.isf_inputs.pop(fb, None)
        status = getattr(self.ui.status_bar_container, f"fb{fb}")
        if status.midi_state:
            if self.midi_handler is not None:
                self.midi_handler.set_destination_mapping(f"/fb{fb}", reset=True)
            status.midi_state = False
            self.ui.redraw_status_labels()
            self.ui.remove_midi_mapping(f"/fb{fb}")
        self.ui.update_message_bar(f"Reset fb{fb}")

    def load_btn_pressed(self, item: QListWidgetItem, key_no: int):
        if self.current_page == "shaders":
            """ Sets the shader to the specified framebuffer """
            shader_path = item.data(Qt.ItemDataRole.UserRole)
            if Path(shader_path).is_dir():
                return
            shader = Path(shader_path).name

            current_status_label = getattr(self.ui.status_bar_container, f"fb{key_no}")

            """ Update the framebuffer label with the load status """
            self.fb_handler.load_to_fb(key_no, shader, "shader")
            self.ui.update_fb_status(self.fb_handler.status)

            """ Check if the shader is an ISF shader and parse its metadata """
            is_isf, _, isf_metadata = self.isf_parser.parse_file(shader_path)
            if is_isf:
                isf_inputs = self.isf_parser.parse_input(isf_metadata)
                self.isf_handler.isf_inputs[key_no] = isf_inputs
            else:
                self.isf_handler.isf_inputs.pop(key_no, None)

            """ If MIDI state is active, map midi inputs for the framebuffer """
            if getattr(current_status_label, "midi_state") is True:
                self.midi_handler.set_destination_mapping(f"/fb{key_no}", reset=True)
                self.midi_handler.set_destination_mapping(f"/fb{key_no}", self.isf_handler.isf_inputs.get(key_no, {}))
                self._set_ui_midi_mapping(f"/fb{key_no}", self.isf_handler, key_no)

            if is_isf:
                self.ui.update_message_bar(f"Loaded ISF shader: {isf_metadata.name or shader}")
            else:
                self.ui.update_message_bar(f"Loaded non-ISF shader: {shader}")

            """ Sends the enable framebuffer command via OSC """
            self._current_fb = self.fb_handler.enable_fb(key_no)

            """ Sends the shader filepath via OSC """
            self.shader_handler.send_shader(key_no,shader_path)
            """ If view state is active on selected fb, enable the view """
            if getattr(current_status_label, "view_state", None) is True:
                self.view_handler.set_view(key_no, enable=True)
            return

        if self.current_page == "videos":
            """ Sends the video filepath via OSC """
            """ Sets the shader to the specified framebuffer """
            video_path = item.data(Qt.ItemDataRole.UserRole)
            if Path(video_path).is_dir():
                return
            video = Path(video_path).name

            """ Update the framebuffer label with the load status """
            self.fb_handler.load_to_fb(key_no, video, "video")
            self.ui.update_fb_status(self.fb_handler.status)

            self.video_handler.send_video(key_no, video_path)
            """ If view state is active on selected fb, enable the view """
            current_status_label = getattr(self.ui.status_bar_container, f"fb{key_no}")
            if getattr(current_status_label, "view_state", None) is True:
                self.view_handler.set_view(key_no, enable=True)
            return

        if self.current_page == "effects":
            effect_path = item.data(Qt.ItemDataRole.UserRole)
            if Path(effect_path).is_dir():
                return
            effect = Path(effect_path).name

            current_status_label = getattr(self.ui.status_bar_container, f"fb{key_no}")

            """ If attempting to load the same effect, reset """
            if getattr(self.fx_shader_handler, "fx_state", {}).get(key_no) == effect:
                self.ui.update_message_bar(f"Reset FX on fb{key_no}")
                if current_status_label.fx_state:
                    if self.midi_handler is not None:
                        self.midi_handler.set_destination_mapping(f"/fb{key_no}/fx", reset=True)
                    current_status_label.fx_state = False
                    self.ui.remove_midi_mapping(f"/fb{key_no}/fx")
                self.ui.set_fb_fx_state(key_no, None)
                self.fx_shader_handler.load_to_fb(key_no, None)
                self.ui.redraw_status_labels()
                self.fx_shader_handler.send_effect_shader(key_no, effect_path, reset=True)
                return

            """ Update the framebuffer label with the load status """
            self.fx_shader_handler.load_to_fb(key_no, effect)

            is_isf, _, isf_metadata = self.isf_parser.parse_file(effect_path)
            if is_isf:
                isf_inputs = self.isf_parser.parse_input(isf_metadata)
                self.fx_isf_handler.isf_inputs[key_no] = isf_inputs
            else:
                self.fx_isf_handler.isf_inputs.pop(key_no, None)
            if getattr(current_status_label, "fx_state", None):
                self.midi_handler.set_destination_mapping(f"/fb{key_no}/fx", reset=True)
                self.midi_handler.set_destination_mapping(f"/fb{key_no}/fx", self.fx_isf_handler.isf_inputs.get(key_no, {}))
                self._set_ui_midi_mapping(f"/fb{key_no}/fx", self.fx_isf_handler, key_no)

            self.ui.set_fb_fx_state(key_no, True)
            self.ui.redraw_status_labels()
            self.fx_shader_handler.send_effect_shader(key_no, effect_path)
            self.ui.update_message_bar(f"Loaded FX shader to fb{key_no}: {effect}")
            return
        
        elif self.current_page == "transitions":
            mix_effect_path = item.data(Qt.ItemDataRole.UserRole)
            if Path(mix_effect_path).is_dir():
                return
            mix_effect = Path(mix_effect_path).name

            if self.current_mix_shader == mix_effect_path:
                self.mix_shader_handler.send_mix_shader(mix_effect_path, reset=True)
                self.current_mix_shader = None
                self.mix_isf_handler.isf_inputs.clear()
                if self.midi_handler is not None:
                    self.midi_handler.set_destination_mapping("/mix", reset=True)
                self.ui.remove_midi_mapping("/mix")
                self.ui.set_mix_state(None)

                """ If both view states active, swap to fb0 """
                if (self.ui.status_bar_container.fb0.view_state is True
                        and self.ui.status_bar_container.fb1.view_state is True):
                    #TODO: this actuallz still pints to fb1
                    self.view_handler.set_view(0, enable=True)
                    self.view_handler.set_view(1, enable=False)
                    self.ui.status_bar_container.fb1.view_state = None
                    self.ui.redraw_status_labels()
                self.ui.update_message_bar("Reset Mix shader")
                return

            is_isf, _, isf_metadata = self.isf_parser.parse_file(mix_effect_path)
            isf_inputs = self.isf_parser.parse_input(isf_metadata) if is_isf else {}
            self.mix_isf_handler.isf_inputs = {0: isf_inputs, 1: isf_inputs}
            if self.midi_handler is not None and "/mix" in self.ui.midi_mappings:
                self.midi_handler.set_destination_mapping("/mix", reset=True)
                self.midi_handler.set_destination_mapping("/mix", isf_inputs)
                self._set_ui_midi_mapping("/mix", self.mix_isf_handler, key_no)

            for idx, view_state in enumerate((self.ui.status_bar_container.fb0.view_state,
                               self.ui.status_bar_container.fb1.view_state)):
                if view_state is True:
                    self.view_handler.set_view(idx, enable=True)
                else:
                    self.view_handler.set_view(idx, enable=False)

            """ Update the framebuffer label with the load status """
            self.mix_shader_handler.send_mix_shader(mix_effect_path)
            self.current_mix_shader = mix_effect_path
            self.ui.set_mix_state(True)
            self.ui.update_message_bar(f"Loaded Mix shader: {mix_effect}")
            return


    def input_btn_pressed(self, key_no: int):
        if self.current_page == "shaders":
            print(f"Input button pressed: fb{key_no}")

    def view_btn_pressed(self, key_no: int):
        #if self.current_page == "shaders" or self.current_page == "videos":
        current_status_label = getattr(self.ui.status_bar_container, f"fb{key_no}")
        other_fb = 1 if key_no == 0 else 0
        other_status_label = getattr(
            self.ui.status_bar_container, f"fb{other_fb}"
        )
        """ If view state is activev on selected fb, disable it and return """
        if getattr(current_status_label, "view_state", None) is True:
            setattr(current_status_label, "view_state", None)
            self.view_handler.set_view(key_no, enable=False)
            self.ui.redraw_status_labels()
            return

        """ If mix state is not active, ensure the other framebuffer's view is disabled """
        if self.ui.mix_state is not True:
            setattr(other_status_label, "view_state", None)
            self.view_handler.set_view(other_fb, enable=False)

        setattr(current_status_label, "view_state", True)
        self.view_handler.set_view(key_no, enable=True)
        self.ui.redraw_status_labels()
        #TODO: add video start if video is loaded

    def set_midi_enabled(self, enabled: bool) -> bool:
        if enabled:
            if self.midi_handler is not None:
                self.status_labels["enable_midi"].setText("enabled")
            try:
                midi_handler = MidiHandler(self.osc_handler)
                midi_handler.open_midi_input()
            except Exception as error:
                self.status_labels["enable_midi"].setText("disabled")
                self.ui.update_message_bar(str(error))
                return False

            self.midi_handler = midi_handler
            self.ui.set_midi_enabled(True)
            self.midi_timer = QTimer(self)
            self.midi_timer.timeout.connect(
                lambda: self.midi_handler.read_midi(self.ui.selected_midi_target)
            )
            self.midi_timer.start(5)

            return True

        # Handles disabling QTimer
        if self.midi_timer is not None:
            self.midi_timer.stop()
            self.midi_timer = None
        # Handles disabling MIDI input
        if self.midi_handler is not None:
            self.midi_handler.close_midi_input()
            for target in self.midi_handler.midi_maps:
                self.midi_handler.set_destination_mapping(target, reset=True)
            self.midi_handler = None
        for status in (self.ui.status_bar_container.fb0, self.ui.status_bar_container.fb1):
            status.midi_state = False
            status.fx_state = False
        self.ui.redraw_status_labels()
        self.ui.clear_midi_mappings()
        self.ui.set_midi_enabled(False)
        return False

    @staticmethod
    def _selected_device_name(devices, index: int) -> str | None:
        if not devices:
            return None
        return devices[index % len(devices)]["name"]

    @staticmethod
    def _device_index(devices, name: str | None) -> int:
        if name is not None:
            for index, device in enumerate(devices):
                if device["name"] == name:
                    return index
        return 0

    def _audio_device_status(self, device_type: str) -> str:
        if device_type == "input":
            devices = self.audio_handler.input_devices
            index = self.audio_input_index
        else:
            devices = self.audio_handler.output_devices
            index = self.audio_output_index

        if not devices:
            return "No devices"
        index %= len(devices)
        return f"{devices[index]['name']} ({index + 1}/{len(devices)})"

    def _cycle_audio_device(self, device_type: str) -> bool:
        if self.audio_engine_enabled:
            self.ui.update_message_bar("Stop the audio engine before changing devices")
            return False

        if device_type == "input":
            devices = self.audio_handler.input_devices
            index = self.audio_input_index
        else:
            devices = self.audio_handler.output_devices
            index = self.audio_output_index

        if not devices:
            self.ui.update_message_bar(f"No audio {device_type} devices are available")
            return False

        index = (index + 1) % len(devices)
        if device_type == "input":
            self.audio_input_index = index
        else:
            self.audio_output_index = index
        return True

    def cycle_audio_input_device(self, _enabled: bool) -> bool:
        return self._cycle_audio_device("input")

    def cycle_audio_output_device(self, _enabled: bool) -> bool:
        return self._cycle_audio_device("output")

    def _set_audio_status(self, enabled: bool) -> None:
        for status in (self.ui.status_bar_container.fb0, self.ui.status_bar_container.fb1):
            status.audio_state = enabled
        self.ui.redraw_status_labels()

    def set_audio_engine_enabled(self, enabled: bool) -> bool:
        if not enabled:
            self.audio_timer.stop()
            self.audio_handler.stop_receiver()
            self.osc_handler.set_audio_full(0.0)
            if not self._audio_engine_closed:
                self.audio_handler.engine.close()
                self._audio_engine_closed = True
            self.audio_engine_enabled = False
            self._set_audio_status(False)
            return False

        input_name = self._selected_device_name(
            self.audio_handler.input_devices, self.audio_input_index
        )
        output_name = self._selected_device_name(
            self.audio_handler.output_devices, self.audio_output_index
        )
        if input_name is None or output_name is None:
            self.ui.update_message_bar("Select an available audio input and output device")
            return False

        try:
            if self._audio_engine_closed:
                self.audio_handler = AudioHandler()
                self.audio_input_index = self._device_index(
                    self.audio_handler.input_devices, input_name
                )
                self.audio_output_index = self._device_index(
                    self.audio_handler.output_devices, output_name
                )
                self._audio_engine_closed = False

            input_name = self._selected_device_name(
                self.audio_handler.input_devices, self.audio_input_index
            )
            output_name = self._selected_device_name(
                self.audio_handler.output_devices, self.audio_output_index
            )
            if input_name is None or output_name is None:
                raise RuntimeError("The selected audio device is no longer available")

            self.audio_handler.start_receiver()
            self.audio_handler.engine.setup_devices(input_name, output_name)
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            logger.exception("Could not start the audio engine")
            self.audio_timer.stop()
            self.audio_handler.stop_receiver()
            self.osc_handler.set_audio_full(0.0)
            if not self._audio_engine_closed:
                self.audio_handler.engine.close()
                self._audio_engine_closed = True
            self.ui.update_message_bar(f"Could not start audio: {error}")
            self.audio_engine_enabled = False
            self._set_audio_status(False)
            return False

        self.audio_engine_enabled = True
        self.audio_timer.start(5)
        self._set_audio_status(True)
        self.ui.update_message_bar(
            f"Audio active: {input_name} -> {output_name}"
        )
        return True

    def read_audio(self) -> None:
        try:
            levels = self.audio_handler.read_levels()
        except OSError as error:
            logger.exception("Could not receive audio levels")
            self.set_audio_engine_enabled(False)
            self.ui.update_message_bar(f"Could not receive audio: {error}")
            return
        if levels is not None:
            self.osc_handler.set_audio_full(levels[0])

    def _create_settings_row(
        self, name: str, menu_item: DefaultMenuItem
    ):
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        display_names = {
            "enable_midi": "Enable MIDI",
            "audio_input_device": "Audio Input",
            "audio_output_device": "Audio Output",
            "enable_audio_engine": "Audio Engine",
        }
        row_layout.addWidget(QLabel(display_names.get(name, name)))
        row_layout.addStretch()

        if name == "audio_input_device":
            status = QLabel(self._audio_device_status("input"))
        elif name == "audio_output_device":
            status = QLabel(self._audio_device_status("output"))
        elif menu_item.state:
            status = QLabel(menu_item.on_state_msg)
        else:
            status = QLabel(menu_item.off_state_msg)
        
        status.setObjectName("activeStatus")
        status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        status.setToolTip(status.text())
        self.status_labels[name] = status
        row_layout.addWidget(status, 1)
        return row

    def _run_settings_option(self, name: str):
        if name not in self.settings.keys():
            self.ui.update_message_bar("Attempting to run missing setting")
            return
        current_setting: SettingsMenuItem = self.settings[name]
        current_state = current_setting.state

        if name == "audio_input_device":
            current_setting.linked_function(True)
            self.status_labels[name].setText(self._audio_device_status("input"))
        elif name == "audio_output_device":
            current_setting.linked_function(True)
            self.status_labels[name].setText(self._audio_device_status("output"))
        else:
            state = current_setting.linked_function(not current_state)
            current_setting.state = state
            self.status_labels[name].setText(
                current_setting.on_state_msg if state else current_setting.off_state_msg
            )
        self.status_labels[name].setToolTip(self.status_labels[name].text())

    def activate_item(self, item):
        self.ui.clear_message_bar()
        name = item.data(Qt.ItemDataRole.UserRole)
        if Path(name).is_dir():
            self.browser_handler.toggle_directory(self.ui.list_widget, item)
            return

        if self.current_page == "settings":
            self._run_settings_option(name)
            return
        if self.current_page == "browser":
            try:
                self.browser_handler.toggle_directory(self.ui.list_widget, item)
            except OSError as error:
                self.ui.update_message_bar(f"Could not read directory: {error}")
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

        self.ui.feedback_timer.stop()
        self.set_midi_enabled(False)
        self.set_audio_engine_enabled(False)
        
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

    screen = app.primaryScreen()
    screen_geometry = screen.availableGeometry()
    if screen_geometry.height() < menu.height():
        screen_geometry = screen.geometry()
    x_position = max(0, (screen_geometry.width() - menu.width()) // 2)
    y_position = max(0, screen_geometry.height() - menu.height() - 18)
    menu.move(screen_geometry.x() + x_position, screen_geometry.y() + y_position)
    menu.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
