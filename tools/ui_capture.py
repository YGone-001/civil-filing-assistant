# File: tools/ui_capture.py
# Purpose: Capture wizard UI states as PNG evidence and pixel-diff review rounds.
# Encoding: UTF-8
"""Render wizard states and store them as review evidence.

The tool drives the real ``LawsuitWizard`` + ``MainPresenter`` pair with the
fictional sample data from ``tests/helpers.py``, grabs widgets with
``QWidget.grab()`` and writes one PNG per state under
``artifacts/round-<n>/``. A ``manifest.json`` beside the images records, for
every file, the state id, window size, device pixel ratio, capture method and
the result of a layout audit, so reviewers know exactly what each image shows.

Two rendering backends are supported:

``offscreen``
    Qt's offscreen platform with the YaHei fonts registered manually. Screen
    geometry is a fixed 800x800, so window sizes are set explicitly and DPI is
    simulated with ``QT_SCALE_FACTOR``. Hover, press, focus and popup states
    are all driven by synthetic ``QTest`` events.
``windows`` (hidden)
    The real Windows platform plugin. Every top-level widget gets
    ``WA_DontShowOnScreen`` so nothing is ever mapped on the desktop, while
    fonts, metrics and the screen size are the user's real ones. Native
    windows do not deliver enter/leave events to hidden widgets, so hover is
    set through ``WA_UnderMouse`` and dialogs are centred explicitly.

Nothing here touches real user data: preferences and anything a real flow
writes (exported documents) go to ``<out>/.scratch``, a self-ignoring folder
that is emptied at the start of every run; the home directory is redirected to
a fictional profile path; no draft or profile is ever written.

Usage (from the repository root)::

    .venv\\Scripts\\python.exe tools\\ui_capture.py list
    .venv\\Scripts\\python.exe tools\\ui_capture.py capture --round 1
    .venv\\Scripts\\python.exe tools\\ui_capture.py capture --round 1 --variant min
    .venv\\Scripts\\python.exe tools\\ui_capture.py diff artifacts/round-1 artifacts/round-2
    .venv\\Scripts\\python.exe tools\\ui_capture.py report --round 1
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOL_DIR = Path(__file__).resolve().parent

#: Fictional profile shown wherever the app displays the user's home directory.
FICTIONAL_HOME = r"C:\Users\示例用户"
#: The real profile, recorded before redirection and scrubbed from every captured text.
REAL_HOME = os.environ.get("USERPROFILE", "")
FONT_FILES = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyhl.ttc",
)
REQUIRED_FONT_FAMILY = "Microsoft YaHei UI"
STATE_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$")

# Logical window sizes (px) the wizard itself would choose on each display:
#   default 1920x1080@100%  -> min(1180, 1920*.92) x min(800, 1040*.90)
#   laptop  1366x768@100%   -> 1180 x min(800, 728*.90)
#   min                      -> the wizard's own setMinimumSize()
#   max                      -> 1920x1080 minus a 40px taskbar
#   dpi150 1920x1080@150%    -> 1280x680 logical -> 1177 x max(620, 612)
VIEWPORTS = {
    "default": (1180, 800),
    "min": (960, 620),
    "laptop": (1180, 655),
    "max": (1920, 1040),
    "dpi150": (1177, 620),
}

# variant -> (platform, target DPR or None for the machine's real one, viewport, sub-folder)
VARIANTS = {
    "default": ("offscreen", 1.0, "default", ""),
    "min": ("offscreen", 1.0, "min", "min-960x620"),
    "laptop": ("offscreen", 1.0, "laptop", "laptop-1180x655"),
    "max": ("offscreen", 1.0, "max", "max-1920x1040"),
    "dpi150": ("offscreen", 1.5, "dpi150", "dpi-150"),
    "native": ("windows", None, "default", "native"),
    "native-min": ("windows", None, "min", "native-min-960x620"),
}

CANVAS_BEHIND_WINDOWS = "#B8BFC8"
FILMSTRIP_BACKGROUND = "#FFFFFF"
FILMSTRIP_TEXT = "#111827"


# --------------------------------------------------------------------------- #
# Environment
# --------------------------------------------------------------------------- #

def _probe_base_dpr() -> float:
    """Ask a throw-away native QApplication for this display's real scale factor."""
    env = {key: value for key, value in os.environ.items() if key != "QT_SCALE_FACTOR"}
    env["QT_QPA_PLATFORM"] = "windows"
    code = (
        "import sys\n"
        "from PySide6.QtWidgets import QApplication\n"
        "print(QApplication(sys.argv).primaryScreen().devicePixelRatio())\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120
    )
    return float(result.stdout.strip().splitlines()[-1])


def prepare_scratch(out_root) -> Path:
    """Return an empty, writable, self-ignoring scratch folder under *out_root*.

    The system temp directory is deliberately not used: when it is not
    writable Python's ``tempfile`` silently falls back to the current working
    directory, which for this tool is the repository itself.
    """
    scratch = Path(out_root) / ".scratch"
    if scratch.exists():
        for item in scratch.iterdir():
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
    scratch.mkdir(parents=True, exist_ok=True)
    # LF endings on purpose: git keeps a trailing CR inside a pattern, which
    # would make "*" match nothing on a core.autocrlf=false checkout.
    (scratch / ".gitignore").write_bytes(b"# capture scratch: never versioned\n*\n")
    probe = scratch / ".write-probe"
    try:
        probe.write_text("ok", encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"scratch folder {scratch} is not writable: {exc}")
    finally:
        probe.unlink(missing_ok=True)
    return scratch


def bootstrap_environment(qpa: str, scale: float, scratch: Path) -> None:
    """Pin the Qt platform and isolate every user-level path before Qt loads."""
    os.environ["QT_QPA_PLATFORM"] = qpa
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
    os.environ["QT_SCALE_FACTOR"] = f"{scale:g}"
    os.environ["CFA_PREFS_PATH"] = str(scratch / "preferences.json")
    for key in ("HOMEDRIVE", "HOMEPATH"):
        os.environ.pop(key, None)
    os.environ["USERPROFILE"] = FICTIONAL_HOME
    os.environ["HOME"] = FICTIONAL_HOME


def create_application():
    """Build the QApplication exactly the way ``main.py`` does."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontDatabase, QIcon
    from PySide6.QtWidgets import QApplication
    from views.theme import apply_theme

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication([])
    for font_file in FONT_FILES:
        if os.path.isfile(font_file):
            QFontDatabase.addApplicationFont(font_file)
    icon_path = REPO_ROOT / "assets" / "app_icon.ico"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    app.setStyle("Fusion")
    apply_theme(app)

    if os.path.expanduser("~") != FICTIONAL_HOME:
        raise SystemExit(f"home redirection failed: {os.path.expanduser('~')}")
    if REQUIRED_FONT_FAMILY not in set(QFontDatabase.families()):
        raise SystemExit(f"{REQUIRED_FONT_FAMILY} is not available; screenshots would show boxes")
    return app


# --------------------------------------------------------------------------- #
# Privacy scrub
# --------------------------------------------------------------------------- #

def scrub(text) -> str:
    """Replace the real profile path in *text* with the fictional one (display only)."""
    if REAL_HOME and isinstance(text, str) and REAL_HOME in text:
        return text.replace(REAL_HOME, FICTIONAL_HOME)
    return text


def privacy_scan(root) -> list:
    """List visible widgets whose text still exposes the real profile path."""
    from PySide6.QtWidgets import QLabel, QAbstractButton, QLineEdit, QComboBox

    hits = []
    if REAL_HOME and root is not None:
        for widget in root.findChildren(QLabel) + root.findChildren(QAbstractButton) + root.findChildren(QLineEdit) + root.findChildren(QComboBox):
            if not widget.isVisible():
                continue
            text = getattr(widget, "text", lambda: "")() or ""
            if REAL_HOME in text or (widget.toolTip() and REAL_HOME in widget.toolTip()):
                hits.append(_describe(widget))
    return hits


# --------------------------------------------------------------------------- #
# Layout audit
# --------------------------------------------------------------------------- #

def _describe(widget) -> str:
    name = type(widget).__name__
    object_name = widget.objectName()
    text = ""
    if isinstance(widget, _Qt.QLabel) or isinstance(widget, _Qt.QAbstractButton):
        text = widget.text()
    elif isinstance(widget, _Qt.QComboBox):
        text = widget.currentText()
    parts = [name]
    if object_name:
        parts.append("#" + object_name)
    if text:
        parts.append("'" + text[:16] + "'")
    x, y, width, height = widget.geometry().getRect()
    return f"{''.join(parts)} @({x},{y} {width}x{height})"


class _Qt:
    """Lazy holder for the Qt classes the engine needs; call ``load()`` once after bootstrap."""

    @classmethod
    def load(cls):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import (
            QAbstractButton,
            QAbstractScrollArea,
            QAbstractSpinBox,
            QComboBox,
            QDialogButtonBox,
            QHeaderView,
            QLabel,
            QLineEdit,
            QMenu,
            QMessageBox,
            QScrollArea,
            QScrollBar,
            QSizeGrip,
            QWidget,
            QWizard,
        )

        cls.Qt = Qt
        cls.QWidget = QWidget
        cls.QMessageBox = QMessageBox
        cls.QAbstractButton = QAbstractButton
        cls.QAbstractScrollArea = QAbstractScrollArea
        cls.QAbstractSpinBox = QAbstractSpinBox
        cls.QComboBox = QComboBox
        cls.QLabel = QLabel
        cls.QLineEdit = QLineEdit
        cls.QScrollArea = QScrollArea
        cls.QWizard = QWizard
        cls.internal = (
            QComboBox,
            QLineEdit,
            QAbstractSpinBox,
            QAbstractScrollArea,
            QScrollBar,
            QHeaderView,
            QDialogButtonBox,
            QSizeGrip,
            QMenu,
        )


def _check_text(widget, findings: dict) -> None:
    """Flag controls whose content is wider than the space the layout gave them."""
    if isinstance(widget, _Qt.QLabel):
        if not widget.text() or widget.wordWrap():
            return
        bucket = "clipped_text"
    elif isinstance(widget, _Qt.QAbstractButton):
        if not widget.text():
            return
        bucket = "clipped_text"
    elif isinstance(widget, _Qt.QComboBox):
        bucket = "combo_narrower_than_hint"
    else:
        return
    hint = widget.sizeHint()
    if not hint.isValid():
        return
    if hint.width() > widget.width() + 2 or hint.height() > widget.height() + 2:
        findings[bucket].append(_describe(widget))


def _walk(root, findings: dict, *, scroll_content: bool) -> None:
    for child in root.children():
        if not isinstance(child, _Qt.QWidget) or not child.isVisible():
            continue
        if isinstance(root, _Qt.QScrollArea):
            if child is root.widget():
                viewport_width = root.viewport().width()
                if child.width() > viewport_width + 1:
                    findings["overflow"].append(
                        f"{_describe(child)} is wider than its scroll viewport ({viewport_width})"
                    )
                _walk(child, findings, scroll_content=True)
            continue
        geometry = child.geometry()
        if geometry.width() <= 0 or geometry.height() <= 0:
            findings["zero_size"].append(_describe(child))
        if scroll_content:
            fits = geometry.left() >= -1 and geometry.right() <= root.rect().right() + 1
        else:
            fits = root.rect().contains(geometry)
        if not fits:
            findings["overflow"].append(f"{_describe(child)} exceeds parent {type(root).__name__}")
        _check_text(child, findings)
        if not isinstance(child, _Qt.internal):
            _walk(child, findings, scroll_content=False)


def audit_layout(window) -> dict:
    """Return objective layout findings for the widgets currently visible in *window*.

    These are leads for the reviewers, not verdicts: a clipped label is almost
    always a real defect, while an overflow entry may be a deliberate overlay.
    """
    _Qt.load()
    findings = {
        "clipped_text": [],
        "combo_narrower_than_hint": [],
        "overflow": [],
        "zero_size": [],
        "h_scroll": [],
        "v_scroll_max": {},
    }
    if window is None:
        return findings
    _walk(window, findings, scroll_content=False)
    for area in window.findChildren(_Qt.QScrollArea):
        if not area.isVisible():
            continue
        label = type(area.parentWidget() or area).__name__
        if area.horizontalScrollBar().maximum() > 0:
            findings["h_scroll"].append(label)
        maximum = area.verticalScrollBar().maximum()
        if maximum > 0:
            findings["v_scroll_max"][label] = maximum
    page = window.currentPage() if isinstance(window, _Qt.QWizard) else None
    findings["page"] = type(page).__name__ if page is not None else None
    if page is not None:
        hint = page.minimumSizeHint()
        findings["page_minimum_size_hint"] = [hint.width(), hint.height()]
    return findings


# --------------------------------------------------------------------------- #
# Capture session
# --------------------------------------------------------------------------- #

class Session:
    """One capture run: owns the wizard, the output folder and the manifest."""

    def __init__(self, app, out_dir, *, qpa: str, variant: str, viewport: str, scratch: Path):
        self.app = app
        self.out_dir = Path(out_dir)
        self.qpa = qpa
        self.native = qpa == "windows"
        self.variant = variant
        self.viewport = viewport
        if self.native and viewport == "default":
            self.size = None  # keep the size the wizard picks for the real screen
        else:
            self.size = VIEWPORTS[viewport]
        self._wizard = None
        #: The MainPresenter bound to the current wizard (recipes drive real flows through it).
        self.presenter = None
        self.entries = []
        self.failures = []
        #: Dialogs whose exec() was intercepted since the last take_captured().
        self.captured = []
        #: Answers the guarded file dialogs return; "" means the user cancelled.
        self.file_answers = {"save": ("", ""), "open": ("", ""), "dir": ""}
        #: Folder for anything a real flow writes (documents); never versioned.
        self.scratch = Path(scratch) / "runs"
        self.scratch.mkdir(parents=True, exist_ok=True)
        screen = app.primaryScreen()
        self.screen_info = {
            "name": app.platformName(),
            "geometry": list(screen.geometry().getRect()),
            "available": list(screen.availableGeometry().getRect()),
            "dpr": round(screen.devicePixelRatio(), 4),
            "logical_dpi": screen.logicalDotsPerInch(),
        }

    # -- event loop ----------------------------------------------------------
    def settle(self, rounds: int = 4) -> None:
        """Flush layout, polish and posted events until the widget tree is stable."""
        from PySide6.QtCore import QCoreApplication, QEvent

        for _ in range(rounds):
            QCoreApplication.sendPostedEvents(None, QEvent.Type.PolishRequest)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
            self.app.processEvents()

    def flush_deletes(self) -> None:
        """Run the deferred deletes posted so far.

        Outside a running event loop ``processEvents()`` never releases
        ``deleteLater()`` objects, so closed wizards would pile up in memory.
        """
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def install_guards(self) -> None:
        """Make every modal dialog non-blocking and record it instead of showing it.

        Production code keeps building its own real dialogs (texts, buttons,
        default button); ``exec()`` hands the instance to :attr:`captured` and
        returns ``Rejected``. File dialogs answer from :attr:`file_answers`.
        """
        from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

        def _capture(dialog, *args, **kwargs):
            self.captured.append(dialog)
            return QDialog.DialogCode.Rejected

        QDialog.exec = _capture
        QMessageBox.exec = _capture
        if self.native:
            # QMessageBoxPrivate::setVisible() overwrites WA_DontShowOnScreen
            # on every show (it mirrors its own "native dialog" flag), which
            # would map a real window. showEvent() runs after that overwrite and
            # before the window is mapped, so the attribute is re-armed there.
            original_show_event = QMessageBox.showEvent

            def show_event(box, event):
                original_show_event(box, event)
                box.setAttribute(_Qt.Qt.WidgetAttribute.WA_DontShowOnScreen, True)

            QMessageBox.showEvent = show_event
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: self.file_answers["dir"])
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: self.file_answers["save"])
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: self.file_answers["open"])

    def take_captured(self):
        """Pop the dialogs captured since the last take (last one first)."""
        captured, self.captured = self.captured, []
        return list(reversed(captured))

    # -- wizard lifecycle ----------------------------------------------------
    def fresh(self, demo: bool = False):
        """Close the current wizard and show a new one (never on the real desktop)."""
        from presenters.main_presenter import MainPresenter
        from views.main_window import LawsuitWizard

        self.close()
        wizard = LawsuitWizard(demo_mode=demo)
        self.presenter = MainPresenter(wizard)
        if self.native:
            self._keep_off_desktop(wizard)
        if self.size is not None:
            wizard.resize(*self.size)
        wizard.show()
        self.settle()
        if self.native:
            # A hidden native window is placed by the OS; pin it so that global
            # coordinates of dialogs stay consistent with the wizard.
            wizard.move(0, 0)
            self.settle()
            self._assert_hidden(wizard)
        self._wizard = wizard
        self.captured = []
        return wizard

    def wizard(self):
        if self._wizard is None:
            return self.fresh()
        return self._wizard

    def close(self) -> None:
        if self._wizard is not None:
            self.captured = []
            self._wizard.close_without_prompt()
            self._wizard.deleteLater()
            self._wizard = None
            self.presenter = None
            self.settle()
            self.flush_deletes()

    @staticmethod
    def _keep_off_desktop(widget) -> None:
        """Make sure a top-level widget rendered natively can never show up on screen.

        ``WA_DontShowOnScreen`` is the real mechanism. The other two settings
        are a second line of defence for widget classes that override that
        attribute: a mapped window would paint nothing and take no focus.
        """
        attributes = _Qt.Qt.WidgetAttribute
        widget.setAttribute(attributes.WA_DontShowOnScreen, True)
        widget.setAttribute(attributes.WA_ShowWithoutActivating, True)
        widget.setWindowOpacity(0.0)

    @staticmethod
    def _assert_hidden(widget) -> None:
        handle = widget.windowHandle()
        if handle is not None and handle.isVisible():
            widget.hide()  # get it off the desktop before anything else
            raise SystemExit(
                "a native window became visible; refusing to continue: "
                f"{type(widget).__name__}#{widget.objectName()} title={widget.windowTitle()!r} "
                f"dontShowOnScreen={widget.testAttribute(_Qt.Qt.WidgetAttribute.WA_DontShowOnScreen)}"
            )

    @staticmethod
    def _attribute(name: str):
        from PySide6.QtCore import Qt

        return getattr(Qt.WidgetAttribute, name)

    # -- geometry helpers ----------------------------------------------------
    def _origin(self):
        from PySide6.QtCore import QPoint

        return self.wizard().mapToGlobal(QPoint(0, 0))

    def window_rect(self, target):
        """Return *target* (widget, QRect or callable) as a rect in wizard coordinates."""
        from PySide6.QtCore import QPoint, QRect

        origin = self._origin()
        if callable(target) and not isinstance(target, QRect):
            target = target()
        if isinstance(target, QRect):
            return QRect(target)
        return QRect(target.mapToGlobal(QPoint(0, 0)) - origin, target.size())

    @staticmethod
    def _cut(pixmap, rect, zoom: float = 1.0):
        """Copy *rect* (logical px) out of *pixmap*, optionally upscaled for inspection."""
        from PySide6.QtCore import QRect, Qt
        from PySide6.QtGui import QPixmap

        dpr = pixmap.devicePixelRatio()
        image = pixmap.toImage()
        physical = QRect(
            round(rect.x() * dpr), round(rect.y() * dpr),
            round(rect.width() * dpr), round(rect.height() * dpr),
        ) & image.rect()
        part = image.copy(physical)
        if zoom != 1.0:
            part = part.scaled(
                round(part.width() * zoom), round(part.height() * zoom),
                Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation,
            )
        return QPixmap.fromImage(part)

    def _write(self, pixmap, stem: str) -> Path:
        path = self.out_dir / f"{stem}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not pixmap.save(str(path), "PNG"):
            raise RuntimeError(f"could not write {path}")
        return path

    def _entry(self, state_id, path, *, kind, method, note, size, dpr, image_size, **extra):
        page = self._wizard.currentPage() if self._wizard is not None else None
        entry = {
            "id": state_id,
            "file": Path(path).relative_to(self.out_dir).as_posix(),
            "kind": kind,
            "method": method,
            "variant": self.variant,
            "qpa": self.qpa,
            "viewport": self.viewport,
            "window_size": list(size) if size is not None else None,
            "dpr": round(dpr, 4),
            "image_px": list(image_size),
            "page": type(page).__name__ if page is not None else None,
            "note": note,
        }
        entry.update(extra)
        return entry

    @staticmethod
    def _check_id(state_id: str) -> None:
        if not STATE_ID_PATTERN.match(state_id):
            raise ValueError(f"invalid state id {state_id!r}")

    # -- captures ------------------------------------------------------------
    def shot(self, state_id: str, *, note: str = "", audit: bool = True):
        """Grab the whole wizard window (client area) as one PNG."""
        from PySide6.QtCore import QRect

        self._check_id(state_id)
        self.settle()
        wizard = self.wizard()
        pixmap = wizard.grab()
        image = pixmap.toImage()
        path = self._write(pixmap, state_id)
        entry = self._entry(
            state_id, path, kind="window", method="QWidget.grab() of the wizard window",
            note=note, size=(wizard.width(), wizard.height()),
            dpr=pixmap.devicePixelRatio(), image_size=(image.width(), image.height()),
        )
        if audit:
            entry["audit"] = audit_layout(wizard)
        entry["privacy_hits"] = privacy_scan(wizard)
        entry["next_enabled"] = wizard.button(_Qt.QWizard.WizardButton.NextButton).isEnabled()
        self.entries.append(entry)
        return pixmap

    def crops(self, state_id: str, targets, *, note: str = "", zoom: float = 1.0, pad: int = 8):
        """Save zoomed detail crops of *targets* (widgets or rects) from the current window."""
        self._check_id(state_id)
        self.settle()
        wizard = self.wizard()
        pixmap = wizard.grab()
        written = []
        for index, target in enumerate(targets):
            rect = self.window_rect(target).adjusted(-pad, -pad, pad, pad) & wizard.rect()
            part = self._cut(pixmap, rect, zoom)
            name = f"{state_id}--detail{index + 1}"
            path = self._write(part, name)
            image = part.toImage()
            self.entries.append(self._entry(
                name, path, kind="crop",
                method=f"QWidget.grab() cropped to {rect.getRect()} and scaled x{zoom:g}",
                note=note, size=(wizard.width(), wizard.height()),
                dpr=pixmap.devicePixelRatio(), image_size=(image.width(), image.height()),
                source=state_id, rect=list(rect.getRect()),
            ))
            written.append(path)
        return written

    def overlay(self, state_id: str, overlays, *, kind: str = "overlay", note: str = "", **extra):
        """Composite top-level *overlays* (dialogs, popups) over the wizard at their real position."""
        from PySide6.QtCore import QPoint, QRect, QSize, Qt
        from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

        self._check_id(state_id)
        wizard = self.wizard()
        origin = wizard.mapToGlobal(QPoint(0, 0))
        layers = [(QPoint(0, 0), wizard.grab())]
        bounds = QRect(0, 0, wizard.width(), wizard.height())
        for widget in overlays:
            self.settle()
            pixmap = widget.grab()
            position = widget.mapToGlobal(QPoint(0, 0)) - origin
            layers.append((position, pixmap))
            bounds = bounds.united(QRect(position, pixmap.deviceIndependentSize().toSize()))
        dpr = layers[0][1].devicePixelRatio()
        canvas = QPixmap(QSize(round(bounds.width() * dpr), round(bounds.height() * dpr)))
        canvas.setDevicePixelRatio(dpr)
        canvas.fill(QColor(CANVAS_BEHIND_WINDOWS))
        painter = QPainter(canvas)
        for index, (position, pixmap) in enumerate(layers):
            painter.drawPixmap(position - bounds.topLeft(), pixmap)
            if index > 0:
                # The native window frame is not part of grab(); mark the
                # overlay's client-area bounds instead.
                painter.setPen(QPen(QColor("#4B5563"), 1))
                logical_size = pixmap.deviceIndependentSize().toSize()
                painter.drawRect(QRect(position - bounds.topLeft(), logical_size).adjusted(0, 0, -1, -1))
        painter.end()
        image = canvas.toImage()
        path = self._write(canvas, state_id)
        entry = self._entry(
            state_id, path, kind=kind,
            method="QWidget.grab() of wizard + overlay(s), composited at native-window position; 1px outline marks the overlay bounds",
            note=note, size=(wizard.width(), wizard.height()), dpr=dpr,
            image_size=(image.width(), image.height()),
        )
        entry.update(extra)
        entry["privacy_hits"] = [hit for widget in [wizard, *overlays] for hit in privacy_scan(widget)]
        self.entries.append(entry)
        return canvas

    def dialog(self, state_id: str, factory, *, note: str = "", prepare=None, audit: bool = False):
        """Build a dialog with *factory()* and composite it over the wizard without blocking."""
        return self.show_dialog(state_id, factory(), note=note, prepare=prepare, audit=audit)

    def _scrub_dialog(self, dialog) -> None:
        """Replace the real profile path in every text the dialog displays."""
        from PySide6.QtWidgets import QLabel, QLineEdit

        for label in dialog.findChildren(QLabel) + dialog.findChildren(QLineEdit):
            scrubbed = scrub(label.text())
            if scrubbed != label.text():
                label.setText(scrubbed)
        if isinstance(dialog, _Qt.QMessageBox):
            dialog.setText(scrub(dialog.text()))
            dialog.setInformativeText(scrub(dialog.informativeText()))

    def _show_hidden(self, dialog, over) -> None:
        """Show *dialog* without mapping it, centred over the widget *over*."""
        from PySide6.QtCore import QPoint, Qt

        if self.native:
            # There is no modal event loop during capture. A hidden modal
            # QMessageBox on Windows can crash the next wizard.show() after
            # teardown. Only change the captured instance, never the app.
            dialog.setWindowModality(Qt.WindowModality.NonModal)
            self._keep_off_desktop(dialog)
        dialog.show()
        self.settle()
        if self.native:
            dialog.move(
                over.pos()
                + QPoint((over.width() - dialog.width()) // 2, (over.height() - dialog.height()) // 2)
            )
            self.settle()
            self._assert_hidden(dialog)

    def show_dialogs(self, state_id: str, dialogs, *, note: str = "", audit: bool = False):
        """Show a stack of existing dialogs (base first) and composite them over the wizard.

        Each dialog is shown, never exec'd: production code already built it
        with its real texts, buttons and default button. Native windows of
        hidden dialogs get no OS placement, so they are centred explicitly.
        """
        for dialog in dialogs:
            self._scrub_dialog(dialog)
        base = self.wizard()
        for dialog in dialogs:
            self._show_hidden(dialog, base)
            base = dialog
        top = dialogs[-1]
        self.overlay(
            state_id, list(dialogs), kind="dialog", note=note,
            dialog_title=top.windowTitle(),
            dialog_size=[top.width(), top.height()],
        )
        if audit:
            self.entries[-1]["dialog_audit"] = audit_layout(top)
        for dialog in reversed(dialogs):
            dialog.close()
            dialog.deleteLater()
        self.settle()
        self.flush_deletes()

    def show_dialog(self, state_id: str, dialog, *, note: str = "", prepare=None, audit: bool = False, behind=()):
        """Show an existing dialog (never exec'd) and composite it over the wizard.

        *prepare* runs before the first show, e.g. to switch tab or to trigger
        the dialog's own validation state; *behind* lists dialogs that should
        be visible underneath (a message box over its parent dialog).
        """
        if prepare is not None:
            prepare(dialog)
        self.show_dialogs(state_id, [*behind, dialog], note=note, audit=audit)

    def toast(self, state_id: str, title: str, text: str = "", *, note: str = ""):
        """Show a transient toast over the wizard and grab the window."""
        from views import toast as toast_view

        toast = toast_view.show_toast(self.wizard(), title, scrub(text))
        pixmap = self.shot(state_id, note=note or f"toast: {title}", audit=False)
        if toast is not None:
            toast._dismiss()
        self.settle()
        self.entries[-1]["kind"] = "toast"
        return pixmap

    def popup(self, state_id: str, open_action, close_action, widget, *, note: str = ""):
        """Composite a popup (calendar, combo list) over the wizard. Offscreen only."""
        if self.native:
            raise RuntimeError("popups are only captured offscreen")
        open_action()
        self.settle()
        if callable(widget) and not isinstance(widget, _Qt.QWidget):
            widget = widget()
        pixmap = self.overlay(state_id, [widget], kind="popup", note=note)
        close_action()
        self.settle()
        return pixmap

    # -- interaction ---------------------------------------------------------
    def hover(self, widget, on: bool) -> None:
        from PySide6.QtTest import QTest

        if not self.native:
            target = widget if on else self.wizard()
            QTest.mouseMove(target, target.rect().center())
        else:
            widget.setAttribute(_Qt.Qt.WidgetAttribute.WA_UnderMouse, on)
            widget.update()
        self.settle(2)

    def interaction_states(self, seq_id: str, widget, *, states=("normal", "hover", "pressed", "focus", "disabled"), note: str = "", pad: int = 10, zoom: float = 2.0):
        """Filmstrip of one control in its interaction states (mouse + keyboard driven)."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        self._check_id(seq_id)
        frames = []
        rect = self.window_rect(widget).adjusted(-pad, -pad, pad, pad)
        centre = widget.rect().center()

        def grab(caption):
            self.settle(2)
            pixmap = self.wizard().grab()
            frames.append((caption, self._cut(pixmap, rect, zoom)))

        if "normal" in states:
            self.hover(widget, False)
            grab("normal")
        if "hover" in states:
            self.hover(widget, True)
            grab("hover")
        if "pressed" in states:
            self.hover(widget, True)
            QTest.mousePress(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, centre)
            grab("pressed")
            # Release outside the control so no click is dispatched.
            QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(-10, -10))
            self.hover(widget, False)
        if "focus" in states:
            widget.setFocus(Qt.FocusReason.TabFocusReason)
            grab("keyboard focus")
        if "disabled" in states:
            was_enabled = widget.isEnabled()
            widget.setEnabled(False)
            grab("disabled")
            widget.setEnabled(was_enabled)
        self.settle(2)
        return self._filmstrip(seq_id, frames, note=note, width=rect.width() * zoom)

    def focus_walk(self, seq_id: str, steps: int, *, start=None, note: str = "", width: int = 760):
        """Tab through *steps* focus stops; returns the transcript for the manifest."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        wizard = self.wizard()
        if start is not None:
            start.setFocus(Qt.FocusReason.OtherFocusReason)
        self.settle()
        transcript = []
        frames = []
        for step in range(1, steps + 1):
            widget = self.app.focusWidget()
            if widget is None or not wizard.isAncestorOf(widget):
                transcript.append({"step": step, "focus": None})
                break
            rect = self.window_rect(widget)
            caption = f"Tab {step}: {self._focus_label(widget)}"
            transcript.append({"step": step, **self._focus_info(widget), "rect": list(rect.getRect())})
            padded = rect.adjusted(-90, -46, 90, 46) & wizard.rect()
            frames.append((caption, self._cut(wizard.grab(), padded, 1.0)))
            QTest.keyClick(widget, Qt.Key.Key_Tab)
            self.settle(1)
        if frames:
            self._filmstrip(seq_id, frames, note=note or "focus ring after each Tab press", width=width)
        self.entries.append({
            "id": seq_id, "kind": "focus_transcript", "method": "QTest.keyClick(Tab) sequence",
            "variant": self.variant, "qpa": self.qpa, "viewport": self.viewport,
            "note": note, "transcript": transcript,
        })
        return transcript

    @staticmethod
    def _focus_label(widget) -> str:
        parts = [type(widget).__name__]
        text = widget.accessibleName() or ""
        if not text and hasattr(widget, "text"):
            text = widget.text()
        if text:
            parts.append(text[:18])
        return " ".join(parts)

    @staticmethod
    def _focus_info(widget) -> dict:
        text = widget.text() if hasattr(widget, "text") else ""
        return {
            "class": type(widget).__name__,
            "objectName": widget.objectName() or "",
            "accessibleName": widget.accessibleName() or "",
            "text": (text or "")[:40],
        }

    def sequence(self, seq_id: str, frames, *, note: str = "", region=None, width: int = 580, columns: int = 2):
        """Run *frames* = [(caption, action), ...] and tile one grab per frame."""
        self._check_id(seq_id)
        tiles = []
        for caption, action in frames:
            action()
            self.settle()
            pixmap = self.wizard().grab()
            if region is not None:
                rect = self.window_rect(region) if not callable(region) else region()
                pixmap = self._cut(pixmap, rect & self.wizard().rect(), 1.0)
            tiles.append((caption, pixmap))
        return self._filmstrip(seq_id, tiles, note=note, width=width, columns=columns)

    def _filmstrip(self, seq_id: str, tiles, *, note: str, width: float, columns: int = 1):
        from PySide6.QtCore import QRect, QSize, Qt
        from PySide6.QtGui import QColor, QFont, QPainter, QPixmap

        if not tiles:
            return None
        dpr = tiles[0][1].devicePixelRatio()
        margin, gap, band = 14, 10, 22
        scaled = []
        for caption, pixmap in tiles:
            factor = width / pixmap.width()
            scaled.append((caption, pixmap.scaled(
                round(pixmap.width() * factor), round(pixmap.height() * factor),
                Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation,
            )))
        tile_width = max(pixmap.width() for _, pixmap in scaled)
        rows = -(-len(scaled) // columns)
        row_heights = []
        for row in range(rows):
            row_heights.append(max(pixmap.height() for _, pixmap in scaled[row * columns:(row + 1) * columns]))
        canvas_width = margin * 2 + columns * tile_width + (columns - 1) * gap
        canvas_height = margin * 2 + sum(band + height for height in row_heights) + (rows - 1) * gap
        canvas = QPixmap(QSize(canvas_width, canvas_height))
        canvas.fill(QColor(FILMSTRIP_BACKGROUND))
        painter = QPainter(canvas)
        font = QFont(self.app.font())
        font.setPixelSize(max(12, round(12 * dpr)))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(FILMSTRIP_TEXT))
        for index, (caption, pixmap) in enumerate(scaled):
            row, column = divmod(index, columns)
            x = margin + column * (tile_width + gap)
            y = margin + sum(band + height for height in row_heights[:row]) + row * gap
            painter.drawText(QRect(x, y, tile_width, band), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, caption)
            painter.drawPixmap(x, y + band, pixmap)
        painter.end()
        path = self._write(canvas, seq_id)
        image = canvas.toImage()
        self.entries.append(self._entry(
            seq_id, path, kind="sequence",
            method="QWidget.grab() per frame, tiled with captions",
            note=note, size=None, dpr=1.0, image_size=(image.width(), image.height()),
            frames=[caption for caption, _ in tiles],
        ))
        return canvas

    # -- bookkeeping ---------------------------------------------------------
    def failed(self, state_id: str, exc: BaseException) -> None:
        self.failures.append({"id": state_id, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()})

    def write_manifest(self, started: float, meta: dict) -> Path:
        manifest = {
            "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "duration_s": round(time.time() - started, 1),
            "variant": self.variant,
            "qpa": self.qpa,
            "viewport": self.viewport,
            "screen": self.screen_info,
            "data_note": "fictional sample data from tests/helpers.py; home redirected to " + FICTIONAL_HOME,
            **meta,
            "entries": self.entries,
            "failures": self.failures,
        }
        path = self.out_dir / "manifest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        return path


# --------------------------------------------------------------------------- #
# Pixel diff
# --------------------------------------------------------------------------- #

def _diff_ratio(image_a, image_b) -> float:
    from PySide6.QtGui import QImage

    a = image_a.convertToFormat(QImage.Format.Format_ARGB32)
    b = image_b.convertToFormat(QImage.Format.Format_ARGB32)
    pixels = a.width() * a.height()
    bytes_a = bytes(a.constBits())[: pixels * 4]
    bytes_b = bytes(b.constBits())[: pixels * 4]
    if bytes_a == bytes_b:
        return 0.0
    differing = sum(
        1 for x, y in zip(struct.iter_unpack("<I", bytes_a), struct.iter_unpack("<I", bytes_b)) if x != y
    )
    return differing / pixels


def _highlight(image_a, image_b):
    """Dim image A and paint every differing pixel magenta."""
    from PySide6.QtGui import QImage

    a = image_a.convertToFormat(QImage.Format.Format_ARGB32)
    b = image_b.convertToFormat(QImage.Format.Format_ARGB32)
    pixels = a.width() * a.height()
    buffer = bytearray(bytes(a.constBits())[: pixels * 4])
    raw_b = bytes(b.constBits())[: pixels * 4]
    for index in range(pixels):
        offset = index * 4
        if buffer[offset:offset + 4] != raw_b[offset:offset + 4]:
            buffer[offset:offset + 4] = b"\xff\x00\xff"  # little-endian 0xFFFF00FF magenta
        else:
            buffer[offset] = (buffer[offset] * 3 + 255) // 4
            buffer[offset + 1] = (buffer[offset + 1] * 3 + 255) // 4
            buffer[offset + 2] = (buffer[offset + 2] * 3 + 255) // 4
    return QImage(bytes(buffer), a.width(), a.height(), QImage.Format.Format_ARGB32).copy()


def cmd_diff(args) -> int:
    from PySide6.QtGui import QImage

    dir_a, dir_b = Path(args.dir_a), Path(args.dir_b)
    report = {"dir_a": str(dir_a), "dir_b": str(dir_b), "threshold": args.threshold,
              "compared": 0, "identical": 0, "changed": [], "size_mismatch": [], "missing": []}
    diff_dir = dir_b / "diff"
    for file_a in sorted(dir_a.rglob("*.png")):
        if "diff" in file_a.relative_to(dir_a).parts:
            continue
        file_b = dir_b / file_a.relative_to(dir_a)
        if not file_b.is_file():
            report["missing"].append(file_a.relative_to(dir_a).as_posix())
            continue
        a, b = QImage(str(file_a)), QImage(str(file_b))
        if a.isNull() or b.isNull():
            report["missing"].append(file_a.relative_to(dir_a).as_posix())
            continue
        report["compared"] += 1
        if a.size() != b.size():
            report["size_mismatch"].append(file_a.relative_to(dir_a).as_posix())
            continue
        ratio = _diff_ratio(a, b)
        if ratio == 0.0:
            report["identical"] += 1
        elif ratio > args.threshold:
            report["changed"].append({"file": file_a.relative_to(dir_a).as_posix(), "ratio": round(ratio, 6)})
            target = diff_dir / file_a.relative_to(dir_a)
            target.parent.mkdir(parents=True, exist_ok=True)
            _highlight(a, b).save(str(target), "PNG")
    report["changed"].sort(key=lambda item: -item["ratio"])
    (dir_b / "diff-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"compared {report['compared']}: identical {report['identical']}, "
          f"changed>{args.threshold} {len(report['changed'])}, "
          f"size mismatch {len(report['size_mismatch'])}, missing {len(report['missing'])}")
    for item in report["changed"][:40]:
        print(f"  {item['ratio']:.4%}  {item['file']}")
    return 1 if report["changed"] else 0


def cmd_report(args) -> int:
    """Print which state ids were captured in which variants (for the state inventory)."""
    root = Path(args.out) / f"round-{args.round}"
    coverage = {}
    for manifest_path in sorted(root.rglob("manifest.json")):
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in data.get("entries", []):
            kind = entry.get("kind", "")
            if kind in ("crop",):
                continue
            coverage.setdefault(entry["id"], {})[entry.get("variant", "?")] = kind
    for state_id in sorted(coverage):
        variants = ", ".join(f"{variant}({kind})" for variant, kind in sorted(coverage[state_id].items()))
        print(f"{state_id}\t{variants}")
    print(f"-- {len(coverage)} state ids --")
    return 0


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def _git_meta() -> dict:
    def git(*arguments):
        try:
            return subprocess.run(["git", *arguments], cwd=REPO_ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    return {
        "git_head": git("rev-parse", "--short", "HEAD"),
        "git_branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty_files": len([line for line in git("status", "--short").splitlines() if line.strip()]),
    }


def cmd_capture(args) -> int:
    qpa, target_dpr, viewport, sub_folder = VARIANTS[args.variant]
    scale = 1.0
    if target_dpr is not None:
        scale = target_dpr if qpa == "offscreen" else target_dpr / _probe_base_dpr()
    scratch = prepare_scratch(args.out)
    bootstrap_environment(qpa, scale, scratch)
    app = create_application()
    _Qt.load()

    sys.path.insert(0, str(TOOL_DIR))
    import ui_states  # noqa: E402  (after bootstrap: it imports Qt-dependent modules)

    out_dir = Path(args.out) / f"round-{args.round}" / sub_folder
    session = Session(app, out_dir, qpa=qpa, variant=args.variant, viewport=viewport, scratch=scratch)
    session.install_guards()
    wanted = ui_states.select(args.variant, filters=args.filter)
    if not wanted:
        print(f"No states match variant {args.variant!r} and filters {args.filter!r}.", file=sys.stderr)
        return 2
    print(f"[{args.variant}] qpa={qpa} scale={scale:g} viewport={viewport} -> {out_dir} ({len(wanted)} states)")
    started = time.time()
    for index, state_id in enumerate(wanted, start=1):
        before = time.time()
        try:
            ui_states.REGISTRY[state_id].recipe(session)
        except Exception as exc:  # a broken recipe must not sink the whole round
            session.failed(state_id, exc)
            print(f"  FAIL {state_id}: {type(exc).__name__}: {exc}")
        print(f"  [{index}/{len(wanted)}] {state_id} ({time.time() - before:.1f}s)")
    session.close()
    manifest_path = session.write_manifest(started, _git_meta())
    print(f"wrote {len(session.entries)} entries, {len(session.failures)} failures -> {manifest_path}")
    return 1 if session.failures else 0


def cmd_list(args) -> int:
    sys.path.insert(0, str(TOOL_DIR))
    import ui_states

    ids = ui_states.select(args.variant, filters=args.filter) if args.variant else list(ui_states.REGISTRY)
    for state_id in ids:
        state = ui_states.REGISTRY[state_id]
        print(f"{state_id:48s} {','.join(state.variants)}")
    print(f"-- {len(ids)} states --")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="ui_capture", description="Capture wizard UI states as review evidence.")
    commands = parser.add_subparsers(dest="command", required=True)

    capture = commands.add_parser("capture", help="render states into artifacts/round-N")
    capture.add_argument("--round", default="1")
    capture.add_argument("--out", default="artifacts")
    capture.add_argument("--variant", choices=sorted(VARIANTS), default="default")
    capture.add_argument("--filter", action="append", default=[], help="substring filter on state ids (repeatable)")
    capture.set_defaults(handler=cmd_capture)

    listing = commands.add_parser("list", help="print the state catalogue")
    listing.add_argument("--variant", choices=sorted(VARIANTS), default=None)
    listing.add_argument("--filter", action="append", default=[])
    listing.set_defaults(handler=cmd_list)

    diff = commands.add_parser("diff", help="pixel-compare two capture folders")
    diff.add_argument("dir_a")
    diff.add_argument("dir_b")
    diff.add_argument("--threshold", type=float, default=0.01, help="allowed ratio of differing pixels")
    diff.set_defaults(handler=cmd_diff)

    report = commands.add_parser("report", help="list captured state ids per variant")
    report.add_argument("--round", default="1")
    report.add_argument("--out", default="artifacts")
    report.set_defaults(handler=cmd_report)

    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    os.chdir(REPO_ROOT)
    sys.path.insert(0, str(REPO_ROOT))
    sys.path.insert(0, str(REPO_ROOT / "tests"))
    raise SystemExit(main())
