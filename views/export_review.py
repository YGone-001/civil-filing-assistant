"""Keyboard-accessible corrections on the wizard's final page."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from views.theme import ERROR_LABEL, SECONDARY_BUTTON, SPACING_SM, WARNING_LABEL


class _ReviewButton(QPushButton):
    def keyPressEvent(self, event):
        # Otherwise QWizard forwards Return to the default Finish button.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            if not event.isAutoRepeat():
                self.click()
            return
        super().keyPressEvent(event)


class ExportReviewPanel(QGroupBox):
    requested = Signal(object)

    def __init__(self):
        super().__init__("生成前核对")
        self._items = []
        self._rows = QVBoxLayout(self)
        self._rows.setSpacing(SPACING_SM)
        self.hide()

    def set_items(self, items):
        if items == self._items:
            return
        self._items = items
        while self._rows.count():
            row = self._rows.takeAt(0).layout()
            while row.count():
                widget = row.takeAt(0).widget()
                widget.hide()
                widget.deleteLater()
        for item in items:
            row = QHBoxLayout()
            severity = "阻止生成" if item.blocking else "请人工核对"
            text = f"{severity} · {item.message}"
            label = QLabel(text)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setObjectName(ERROR_LABEL if item.blocking else WARNING_LABEL)
            label.setWordWrap(True)
            row.addWidget(label, 1)
            button = _ReviewButton(item.action)
            button.setObjectName(SECONDARY_BUTTON)
            button.setAutoDefault(False)
            button.setAccessibleDescription(text)
            button.clicked.connect(lambda checked=False, selected=item: self.requested.emit(selected))
            row.addWidget(button)
            self._rows.addLayout(row)
        self.setVisible(bool(items))
