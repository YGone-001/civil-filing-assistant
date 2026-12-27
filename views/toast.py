# File: views/toast.py
# Purpose: Non-blocking transient confirmation toast.
# Encoding: UTF-8
"""A short-lived, non-modal confirmation shown over the wizard.

A successful outcome the user just triggered (a draft was written, a draft was
restored) does not need a modal acknowledgement: the file is already on disk
and nothing is pending. A toast states the outcome and disappears on its own.

Blocking problems and destructive confirmations must keep using
:mod:`views.dialogs`; a toast is never a substitute for a decision the user has
to make.
"""

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from views.theme import TOAST, TOAST_BODY, TOAST_TITLE

#: Long enough to read a headline plus a path, short enough not to linger.
#: The same outcome also stays readable in the page header after this expires.
DEFAULT_DURATION_MS = 9000

#: Draft confirmations are explicitly retired when the draft observation changes.
DRAFT_CONFIRMATION_SCOPE = "draft-confirmation"

#: Never wider than this, so a long file path wraps instead of spanning the
#: whole window.
MAX_WIDTH = 560

#: Horizontal gap kept between the toast and the window edges.
EDGE_MARGIN = 24

#: Distance kept between the toast and the bottom navigation bar, so the toast
#: never covers 上一步 / 下一步 or the page header.
BOTTOM_MARGIN = 76


def announce_accessible(widget, message):
    """Ask the accessibility stack to announce *message*; never raise.

    Isolated as a module-level hook so tests can substitute it (and older
    Qt/accessibility back-ends degrade to a no-op instead of a crash).
    """
    try:
        event = QAccessibleAnnouncementEvent(widget, message)
        event.setPoliteness(QAccessible.AnnouncementPoliteness.Polite)
        QAccessible.updateAccessibility(event)
        return True
    except Exception:
        return False


class Toast(QWidget):
    """A frameless notice anchored to its parent window; click to dismiss."""

    def __init__(self, parent, title, text="", duration_ms=DEFAULT_DURATION_MS):
        super().__init__(parent)
        self.setObjectName(TOAST)
        # A plain QWidget subclass only paints a stylesheet background when it
        # opts into styled backgrounds; without this the toast renders as
        # borderless light text over the page.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # Never steal focus: the user may be typing into a field right now.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text or title)
        self.setToolTip("点击或按 Esc 关闭")
        # Reachable with Tab so a keyboard user can dismiss it early.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)

        title_label = QLabel(title)
        title_label.setObjectName(TOAST_TITLE)
        layout.addWidget(title_label)

        if text:
            body_label = QLabel(text)
            body_label.setObjectName(TOAST_BODY)
            body_label.setWordWrap(True)
            layout.addWidget(body_label)

        self._watching_parent = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._dismiss)
        self._duration_ms = max(0, int(duration_ms))
        self._remaining_ms = self._duration_ms

    def _reposition(self):
        parent = self.parentWidget()
        if parent is None:
            return
        available = max(240, parent.width() - 2 * EDGE_MARGIN)
        self.setFixedWidth(min(MAX_WIDTH, available))
        self.adjustSize()
        x = max(EDGE_MARGIN, (parent.width() - self.width()) // 2)
        y = max(EDGE_MARGIN, parent.height() - self.height() - BOTTOM_MARGIN)
        self.move(x, y)

    def _dismiss(self):
        self._timer.stop()
        parent = self.parentWidget()
        if self._watching_parent and parent is not None:
            parent.removeEventFilter(self)
            self._watching_parent = False
        self.hide()
        self.deleteLater()

    def _pause_timer(self):
        if self._timer.isActive():
            self._remaining_ms = self._timer.remainingTime()
            self._timer.stop()

    def _resume_timer(self):
        if not self.isVisible() or self._remaining_ms <= 0:
            return
        if self.underMouse() or self.hasFocus():
            return
        if not self._timer.isActive():
            self._timer.start(self._remaining_ms)

    def enterEvent(self, event):
        self._pause_timer()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._resume_timer()
        super().leaveEvent(event)

    def focusInEvent(self, event):
        self._pause_timer()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self._resume_timer()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (
            Qt.Key.Key_Escape,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ):
            self._dismiss()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched, event):
        if (
            watched is self.parentWidget()
            and event.type() == QEvent.Type.Resize
            and self.isVisible()
        ):
            self._reposition()
        return super().eventFilter(watched, event)

    def show_at_bottom_center(self):
        """Show the toast centred just above the parent's navigation bar."""
        parent = self.parentWidget()
        if parent is None:
            return
        for existing in parent.findChildren(
            Toast, options=Qt.FindChildOption.FindDirectChildrenOnly
        ):
            if existing is not self:
                existing._dismiss()
        if not self._watching_parent:
            parent.installEventFilter(self)
            self._watching_parent = True
        self._timer.stop()
        self._remaining_ms = self._duration_ms
        self._reposition()
        self.show()
        self.raise_()
        if self._duration_ms:
            self._timer.start(self._duration_ms)
        message = self.accessibleName()
        if self.accessibleDescription():
            message = f"{message}。{self.accessibleDescription()}"
        announce_accessible(self, message)

    def mousePressEvent(self, event):
        """Any click dismisses the toast early."""
        self._dismiss()
        super().mousePressEvent(event)


def dismiss_scope(parent, scope):
    """Retire visible confirmations belonging to one feature, not other notices."""
    if parent is None:
        return
    for toast in parent.findChildren(Toast, options=Qt.FindChildOption.FindDirectChildrenOnly):
        if toast.isVisible() and toast.property("confirmationScope") == scope:
            toast._dismiss()


def show_toast(parent, title, text="", duration_ms=DEFAULT_DURATION_MS, *, scope=None):
    """Show a transient confirmation over *parent*; return the toast (or ``None``).

    The toast is a plain child widget of *parent*, so it disappears with the
    window and never blocks an event loop.
    """
    if parent is None:
        return None
    toast = Toast(parent, title, text, duration_ms)
    if scope is not None:
        toast.setProperty("confirmationScope", scope)
    toast.show_at_bottom_center()
    return toast
