import sys
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class KeyInspector(QMainWindow):

  def __init__(self):
    super().__init__()
    self.setWindowTitle("PyQt Key Name Inspector")
    self.resize(450, 220)
    self.current_enum = ""

    # Central widget and layout
    container = QWidget()
    layout = QVBoxLayout(container)
    self.setCentralWidget(container)

    # 1. Make the QLabel text selectable by mouse (and Ctrl+C)
    self.label = QLabel("Press any key to see its PyQt name...")
    self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    layout.addWidget(self.label)

    # 2. Optional: One-click button to copy the enum straight to clipboard
    self.copy_btn = QPushButton("Copy Enum Name")
    self.copy_btn.setFocusPolicy(
        Qt.FocusPolicy.NoFocus
    )  # Prevents Spacebar from clicking the button
    self.copy_btn.clicked.connect(self.copy_to_clipboard)
    layout.addWidget(self.copy_btn)

  def keyPressEvent(self, event):
    key_code = event.key()

    try:
      enum_name = Qt.Key(key_code).name
      self.current_enum = f"Qt.Key.{enum_name}"
    except ValueError:
      self.current_enum = "Unknown"

    readable_name = QKeySequence(key_code).toString()

    self.label.setText(
        f"PyQt6 Enum: {self.current_enum}\n"
        f"Readable Name: {readable_name}\n"
    )

  def copy_to_clipboard(self):
    if self.current_enum:
      QApplication.clipboard().setText(self.current_enum)
      self.copy_btn.setText(f"Copied: {self.current_enum}")


if __name__ == "__main__":
  app = QApplication(sys.argv)
  window = KeyInspector()
  window.show()
  sys.exit(app.exec())