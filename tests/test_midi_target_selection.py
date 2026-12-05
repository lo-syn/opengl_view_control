import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QListWidgetItem, QWidget

from handlers.isf_parser import ISFHandler, ISFInput
from main import DefaultMenu
from menu_ui import MenuUI


class MidiTargetSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QWidget()
        self.ui = MenuUI(self.window, {})

    def tearDown(self):
        self.window.close()

    def test_select_cycle_and_remove_do_not_change_other_mappings(self):
        self.ui.set_midi_mapping("/fb0", ["Speed"], select=True)
        self.ui.set_midi_mapping("/fb1/fx", ["Amount"], select=True)
        self.ui.set_midi_mapping("/mix", ["Blend"], select=True)

        self.ui.midi_target_buttons["/fb0"].click()
        self.assertEqual(self.ui.selected_midi_target, "/fb0")
        self.assertEqual(self.ui.midi_target_label.text(), "View: FB0 SH [F6]")
        self.assertEqual(self.ui.secondary_status_layout.itemAt(1).widget().text(), "Speed")
        self.assertFalse(self.ui.midi_target_buttons["/fb0/fx"].isEnabled())

        QTest.keyClick(self.ui.list_widget, Qt.Key.Key_F6)
        self.assertEqual(self.ui.selected_midi_target, "/fb1/fx")
        self.ui.set_midi_mapping("/fb0", ["New speed"])
        self.assertEqual(self.ui.selected_midi_target, "/fb1/fx")
        self.assertEqual(self.ui.secondary_status_layout.itemAt(1).widget().text(), "Amount")

        self.ui.remove_midi_mapping("/fb1/fx")
        self.assertEqual(self.ui.selected_midi_target, "/fb0")
        self.assertEqual(self.ui.secondary_status_layout.itemAt(1).widget().text(), "New speed")
        self.ui.remove_midi_mapping("/fb0")
        self.ui.remove_midi_mapping("/mix")
        self.assertIsNone(self.ui.selected_midi_target)
        self.assertEqual(self.ui.midi_target_label.text(), "No active mappings")
        self.assertEqual(self.ui.secondary_status_layout.count(), 1)

    def test_view_state_labels_are_next_to_each_framebuffer_fx_label(self):
        for fb_index in range(2):
            status = getattr(self.ui.status_bar_container, f"fb{fb_index}")
            view_label = status.view_label
            framebuffer_block = self.ui.fb_labels[fb_index].parentWidget()
            block_layout = framebuffer_block.layout()

            self.assertIs(view_label.parentWidget(), framebuffer_block)
            self.assertEqual(view_label.text(), "View")
            self.assertGreaterEqual(
                view_label.minimumWidth(),
                view_label.fontMetrics().horizontalAdvance("View") + 16,
            )
            self.assertEqual(
                block_layout.indexOf(self.ui.fb_fx_labels[fb_index])
                - block_layout.indexOf(view_label),
                2,
            )

            input_block = self.ui.input_status_layout.itemAt(fb_index * 2).widget()
            input_labels = [
                input_block.layout().itemAt(index).widget().text()
                for index in range(input_block.layout().count())
            ]
            self.assertEqual(input_labels, ["Audio"])
            self.assertIsNone(status.midi_label)
            self.assertIsNone(status.fx_label)

        self.ui.status_bar_container.fb1.view_state = True
        self.ui.status_bar_container.fb1.midi_state = True
        self.ui.status_bar_container.fb1.fx_state = True
        self.ui.redraw_status_labels()
        self.assertIn("#5ba872", self.ui.fb_view_labels[1].styleSheet())

    def test_configured_cycle_key_and_f6_conflict(self):
        configured_window = QWidget()
        configured = MenuUI(configured_window, {"CYCLE_MIDI_TARGET": "Key_F7"})
        configured.set_midi_mapping("/fb0", [], select=True)
        configured.set_midi_mapping("/mix", [])
        QTest.keyClick(configured.list_widget, Qt.Key.Key_F7)
        self.assertEqual(configured.selected_midi_target, "/mix")

        conflicting_window = QWidget()
        conflicting = MenuUI(conflicting_window, {"UP": "Key_F6"})
        self.assertIsNone(conflicting.list_widget.midi_cycle_key)


class MidiTargetIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.menu = DefaultMenu.__new__(DefaultMenu)
        QWidget.__init__(self.menu)
        self.menu.ui = MenuUI(self.menu, {})
        self.menu.midi_handler = Mock()
        self.menu.midi_timer = None
        self.menu.fb_handler = SimpleNamespace(status={0: "shader", 1: "shader"})
        self.menu.isf_handler = ISFHandler()
        self.menu.fx_isf_handler = ISFHandler()
        self.menu.mix_isf_handler = ISFHandler()
        self.menu.isf_handler.isf_inputs[0] = {"speed": ISFInput(name="speed", label="Speed")}
        self.menu.fx_isf_handler.isf_inputs[1] = {"amount": ISFInput(name="amount", label="Amount")}
        self.menu.ui.fb_fx_states[1] = True

    def tearDown(self):
        self.menu.deleteLater()

    def test_toggle_cycle_and_disable_preserve_mapping_state(self):
        self.menu.current_page = "shaders"
        self.menu.ctrl_btn_pressed(0)
        self.menu.current_page = "effects"
        self.menu.ctrl_btn_pressed(1)
        self.assertEqual(set(self.menu.ui.midi_mappings), {"/fb0", "/fb1/fx"})

        self.menu.midi_handler.set_destination_mapping.reset_mock()
        QTest.keyClick(self.menu.ui.list_widget, Qt.Key.Key_F6)
        self.assertEqual(self.menu.ui.selected_midi_target, "/fb0")
        self.menu.midi_handler.set_destination_mapping.assert_not_called()

        self.menu.current_page = "effects"
        self.menu.ctrl_btn_pressed(1)
        self.assertEqual(self.menu.ui.selected_midi_target, "/fb0")
        self.assertNotIn("/fb1/fx", self.menu.ui.midi_mappings)
        self.menu.set_midi_enabled(False)
        self.assertFalse(self.menu.ui.status_bar_container.fb0.midi_state)
        self.assertFalse(self.menu.ui.midi_mappings)

    def test_mix_reload_refreshes_active_mapping_without_stealing_selection(self):
        self.menu.ui.set_midi_mapping("/fb0", ["Speed"], select=True)
        self.menu.ui.set_midi_mapping("/mix", ["Old mix"])
        self.menu.current_page = "transitions"
        self.menu.current_mix_shader = None
        self.menu.isf_parser = Mock()
        self.menu.isf_parser.parse_file.return_value = (True, None, object())
        self.menu.isf_parser.parse_input.return_value = {"blend": ISFInput(name="blend", label="Blend")}
        self.menu.mix_shader_handler = Mock()
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, "new_mix.frag")

        self.menu.load_btn_pressed(item, 0)
        self.assertEqual(self.menu.ui.selected_midi_target, "/fb0")
        self.assertEqual(self.menu.ui.midi_mappings["/mix"], ["Blend"])
        self.menu.current_page = "transitions"
        self.menu.ctrl_btn_pressed(1)
        self.assertEqual(self.menu.ui.selected_midi_target, "/mix")
        self.assertEqual(self.menu.ui.secondary_status_layout.itemAt(1).widget().text(), "Blend")

        self.menu.load_btn_pressed(item, 1)
        self.assertNotIn("/mix", self.menu.ui.midi_mappings)
        self.assertEqual(self.menu.ui.selected_midi_target, "/fb0")

    def test_reset_mix_keeps_fb0_when_both_views_are_active(self):
        self.menu.current_page = "transitions"
        self.menu.mix_shader_handler = Mock()
        self.menu.view_handler = Mock()
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, "mix.frag")

        for fb0, fb1 in ((True, True), (True, None), (None, True), (None, None)):
            with self.subTest(fb0=fb0, fb1=fb1):
                self.menu.current_mix_shader = "mix.frag"
                self.menu.ui.set_mix_state(True)
                self.menu.ui.status_bar_container.fb0.view_state = fb0
                self.menu.ui.status_bar_container.fb1.view_state = fb1
                self.menu.view_handler.reset_mock()

                self.menu.load_btn_pressed(item, 0)

                self.assertIsNone(self.menu.ui.mix_state)
                self.assertIs(self.menu.ui.status_bar_container.fb0.view_state, fb0)
                if fb0 and fb1:
                    self.assertIsNone(self.menu.ui.status_bar_container.fb1.view_state)
                    self.menu.view_handler.set_view.assert_called_once_with(1, enable=False)
                else:
                    self.assertIs(self.menu.ui.status_bar_container.fb1.view_state, fb1)
                    self.menu.view_handler.set_view.assert_not_called()

    def test_removing_effect_clears_its_mapping(self):
        self.menu.current_page = "effects"
        self.menu.ctrl_btn_pressed(1)
        self.menu.fx_shader_handler = Mock()
        self.menu.fx_shader_handler.fx_state = {1: "effect.frag"}
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, "effect.frag")

        self.menu.load_btn_pressed(item, 1)
        self.menu.midi_handler.set_destination_mapping.assert_called_with("/fb1/fx", reset=True)
        self.assertFalse(self.menu.ui.status_bar_container.fb1.fx_state)
        self.assertNotIn("/fb1/fx", self.menu.ui.midi_mappings)


if __name__ == "__main__":
    unittest.main()
