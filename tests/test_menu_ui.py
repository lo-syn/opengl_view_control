import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QWidget

from handlers.isf_parser import ISFInput
from handlers.midi import MidiHandler
from handlers.osc import OscHandler, decode_message
from main import DefaultMenu
from menu_ui import DefaultListWidget, MenuUI


class MenuUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.osc = OscHandler()
        self.osc.udp_socket.close()
        self.osc.udp_socket = Mock()
        self.window = QWidget()
        self.ui = MenuUI(self.window, {}, self.osc)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)
        self.addCleanup(self.ui.feedback_timer.stop)

    def map_parameters(self, target="/fb0", count=4):
        self.ui.set_midi_mapping(
            target, [f"Parameter {i}" for i in range(count)],
            parameter_names=[f"param{i}" for i in range(count)],
        )
        self.app.processEvents()

    def test_all_controls_fit_at_800_by_480_with_eight_parameters(self):
        self.map_parameters(count=8)
        self.ui.update_fb_status({0: "A very long shader filename.frag", 1: None})
        self.assertEqual(self.window.size(), QSize(800, 480))
        for page in (0, 1):
            if page:
                self.ui.next_parameters.click()
            self.app.processEvents()
            for widget in self.window.findChildren(QWidget):
                if widget.isVisibleTo(self.window):
                    origin = widget.mapTo(self.window, widget.rect().topLeft())
                    with self.subTest(page=page, widget=widget.objectName()):
                        self.assertGreaterEqual(origin.x(), 0)
                        self.assertGreaterEqual(origin.y(), 0)
                        self.assertLessEqual(origin.x() + widget.width(), 800)
                        self.assertLessEqual(origin.y() + widget.height(), 480)
        self.assertEqual(self.ui.parameter_cards[0].parameter, "param4")
        self.ui.parameter_cards[0].base_slider.setValue(250)
        address, values = decode_message(self.osc.udp_socket.sendto.call_args.args[0])
        self.assertEqual(address, "/fb0/param4")
        self.assertAlmostEqual(values[0], 0.25)

    def test_click_actions_preserve_the_requested_deck_and_page(self):
        self.ui.list_widget.addItem("Example shader")
        self.ui.list_widget.setCurrentRow(0)
        load_a = QSignalSpy(self.ui.list_widget.load_to_fb0)
        load_b = QSignalSpy(self.ui.list_widget.load_to_fb1)
        view_b = QSignalSpy(self.ui.list_widget.view_fb1)
        pages = QSignalSpy(self.ui.list_widget.pageRequested)
        self.ui.load_buttons[1].click()
        self.ui.fb_view_labels[1].click()
        self.ui.page_buttons["settings"].click()
        self.assertEqual(len(load_a), 0)
        self.assertEqual(len(load_b), 1)
        self.assertEqual(len(view_b), 1)
        self.assertEqual(pages[0][0], "settings")

    def test_search_and_navigation_skip_hidden_rows(self):
        self.ui.list_widget.addItems(["First", "Matching one", "Other", "Matching two"])
        self.ui.search.setText("matching")
        self.assertEqual(self.ui.list_widget.currentRow(), 1)
        self.ui.list_widget._move_current_row(1)
        self.assertEqual(self.ui.list_widget.currentRow(), 3)
        self.ui.list_widget._move_current_row(-1)
        self.assertEqual(self.ui.list_widget.currentRow(), 1)
        self.ui.search.setText("no matches")
        self.assertIsNone(self.ui.list_widget.currentItem())
        self.ui.set_page("settings")
        self.assertFalse(self.ui.search.isEnabled())
        self.assertFalse(self.ui.load_buttons[0].isEnabled())
        self.assertTrue(all(not self.ui.list_widget.item(i).isHidden() for i in range(4)))

    def test_live_feedback_and_target_switches_do_not_send_parameters(self):
        self.map_parameters("/fb0")
        self.map_parameters("/fb1")
        self.osc.set_level("/fb0", "midi", "param0", 0.2)
        self.osc.set_audio_full(0.1)
        self.osc.set_audio_gain("/fb0", "param0", 0.5)
        self.osc.set_level("/fb1", "midi", "param0", 0.8)
        self.osc.udp_socket.reset_mock()
        self.ui.refresh_parameter_values()
        self.assertEqual(self.ui.parameter_cards[0].value.text(), "0.25")
        self.assertEqual(self.ui.parameter_cards[0].gain_slider.value(), 500)
        self.ui.midi_target_buttons["/fb1"].click()
        self.assertEqual(self.ui.parameter_cards[0].value.text(), "0.80")
        self.ui.midi_target_buttons["/fb0"].click()
        self.assertEqual(self.ui.parameter_cards[0].value.text(), "0.25")
        self.assertEqual(self.osc.udp_socket.sendto.call_count, 0)

    def test_slider_edits_send_only_the_selected_parameter_channel(self):
        self.map_parameters()
        self.osc.set_audio_full(0.1)
        card = self.ui.parameter_cards[0]
        card.base_slider.setValue(400)
        card.gain_slider.setValue(500)
        packets = [
            decode_message(call.args[0])
            for call in self.osc.udp_socket.sendto.call_args_list
        ]
        self.assertEqual([address for address, _ in packets], ["/fb0/param0", "/fb0/param0"])
        self.assertAlmostEqual(packets[-1][1][0], 0.45)
        self.assertEqual(card.value.text(), "0.45")
        self.osc.set_level("/fb0", "midi", "param0", 0.8)
        self.osc.set_audio_full(0.6)
        self.ui.refresh_parameter_values()
        self.assertEqual(card.value.text(), "1.00")
        self.assertEqual(card.detail.text(), "0.80 + 0.30 audio")
        self.ui.remove_midi_mapping("/fb0")
        self.assertTrue(self.ui.empty_parameters.isVisible())
        self.assertTrue(all(card.parameter is None for card in self.ui.parameter_cards))

    def test_keyboard_short_load_and_hold_reset_are_preserved(self):
        widget = DefaultListWidget({"LOAD_TO_FB0": "Key_Minus"})
        self.addCleanup(widget.close)
        widget.addItem("Shader")
        widget.setCurrentRow(0)
        widget.set_load_hold_enabled(True)
        widget.show()
        self.app.processEvents()
        loads = QSignalSpy(widget.load_to_fb0)
        resets = QSignalSpy(widget.reset_load)
        QTest.keyClick(widget, Qt.Key.Key_Minus)
        self.assertEqual(len(loads), 1)
        QTest.keyPress(widget, Qt.Key.Key_Minus)
        QTest.qWait(650)
        QTest.keyRelease(widget, Qt.Key.Key_Minus)
        self.assertEqual(len(loads), 1)
        self.assertEqual(resets[0][0], 0)

    def test_real_menu_tabs_settings_and_metadata_mapping(self):
        def populate(browser, list_widget):
            list_widget.clear()
            list_widget.addItem("Example shader")

        browser_patch = patch("main.BrowserHandler.populate", populate)
        browser_patch.start()
        self.addCleanup(browser_patch.stop)
        with patch("main.AudioHandler") as audio_handler:
            audio_handler.return_value.input_devices = []
            audio_handler.return_value.output_devices = []
            menu = DefaultMenu()
        self.addCleanup(menu.close)
        menu.osc_handler.udp_socket.close()
        menu.osc_handler.udp_socket = Mock()
        menu.show()
        self.app.processEvents()
        menu.ui.page_buttons["settings"].click()
        self.assertEqual(menu.current_page, "settings")
        self.assertEqual(menu.ui.list_widget.count(), 4)
        menu.ui.page_buttons["shaders"].click()
        self.assertEqual(menu.current_page, "shaders")
        menu.midi_handler = MidiHandler(menu.osc_handler)
        inputs = {
            f"Label {i}": ISFInput(name=f"uniform{i}", label=f"Label {i}")
            for i in range(10)
        }
        menu.isf_handler.isf_inputs[0] = inputs
        menu.midi_handler.set_destination_mapping("/fb0", inputs)
        menu._set_ui_midi_mapping("/fb0", menu.isf_handler, 0)
        self.assertEqual(menu.ui.parameter_cards[0].name.text(), "Label 0")
        self.assertEqual(menu.ui.parameter_cards[0].parameter, "uniform0")
        self.assertEqual(len(menu.ui.parameter_names["/fb0"]), 8)
        menu.ui.next_parameters.click()
        self.assertEqual(menu.ui.parameter_cards[0].parameter, "uniform4")


if __name__ == "__main__":
    unittest.main()
