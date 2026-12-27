# File: tests/conftest.py
# Purpose: pytest fixtures for GUI, isolation and dialog suppression.
# Encoding: UTF-8

import os

# Must be set before any Qt module is imported.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox  # noqa: E402

from views import dialogs  # noqa: E402
from views import toast as toast_view  # noqa: E402

_REAL_SHOW_TOAST = toast_view.show_toast


@pytest.fixture(autouse=True)
def isolated_preferences(monkeypatch, tmp_path):
    """Isolate local UI preferences per test so host settings stay untouched."""
    monkeypatch.setenv("CFA_PREFS_PATH", str(tmp_path / "preferences.json"))


@pytest.fixture(scope="session")
def qapp():
    """A single offscreen QApplication shared by all GUI tests."""
    from views.theme import install_proxy_style

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    install_proxy_style(app)
    return app


@pytest.fixture(autouse=True)
def dispose_test_dialogs(qapp):
    """Release per-test wizards/dialogs even when no Qt event loop is running."""
    existing = set(qapp.topLevelWidgets())
    yield
    for window in qapp.topLevelWidgets():
        if isinstance(window, QDialog) and window not in existing:
            window.deleteLater()
    # Drain only deferred deletions, never unrelated timers or user events.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def dialog_recorder(monkeypatch, qapp):
    """Suppress and record modal dialogs so GUI tests never block.

    Tests can request this fixture by name to inspect the recorded calls.
    """
    recorded = []

    def _make(kind):
        def _fake(*args, **kwargs):
            recorded.append({"kind": kind, "args": args, "kwargs": kwargs})
            # Return the affirmative button appropriate to each dialog type so
            # that confirmation flows (e.g. evidence-row deletion) proceed.
            if kind == "question":
                return QMessageBox.Yes
            return QMessageBox.Ok

        return _fake

    for kind in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, kind, _make(kind))

    # The Chinese dialog helper (views/dialogs.py) is the seam the production
    # code now uses; record it with the same shape the old static question
    # calls produced so existing assertions keep working. Confirmations
    # proceed affirmatively unless a test installs its own answer.
    def _fake_confirm(parent, title, text, **kwargs):
        recorded.append(
            {
                "kind": "question",
                "args": (
                    parent,
                    title,
                    text,
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                ),
                "kwargs": kwargs,
            }
        )
        return True

    def _fake_notice(kind):
        def _fake(parent, title, text, *args, **kwargs):
            recorded.append({"kind": kind, "args": (parent, title, text), "kwargs": kwargs})
            return QMessageBox.Ok

        return _fake

    monkeypatch.setattr(dialogs, "confirm", _fake_confirm)
    def _fake_unsaved(parent, title, text):
        recorded.append({
            "kind": "question",
            "args": (parent, title, text, QMessageBox.StandardButton.Save |
                     QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                     QMessageBox.StandardButton.Cancel),
            "kwargs": {"choices": ("save", "discard", "cancel")},
        })
        return "discard"

    monkeypatch.setattr(dialogs, "unsaved_choice", _fake_unsaved)
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(dialogs, kind, _fake_notice(kind))

    # Toasts never block, so nothing has to be suppressed — but tests still need
    # to see them. Production calls ``views.toast.show_toast`` through the module
    # attribute, which makes this the single seam to record.
    def _fake_toast(parent, title, text="", **kwargs):
        recorded.append({"kind": "toast", "args": (parent, title, text), "kwargs": kwargs})
        return None

    monkeypatch.setattr(toast_view, "show_toast", _fake_toast)

    # Prevent custom QDialog subclasses (e.g. _PreviewDialog) from blocking.
    def _fake_exec(self, *args, **kwargs):
        recorded.append({"kind": "dialog_exec", "args": args, "kwargs": kwargs})
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec", _fake_exec)

    # Prevent QFileDialog.getExistingDirectory from blocking; return "" so
    # "change directory" is a no-op in tests unless explicitly overridden.
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(
        lambda *a, **kw: ""
    ))

    # Same for the draft file dialogs: an empty answer means "the user
    # cancelled". Draft tests override these with a concrete path.
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(
        lambda *a, **kw: ("", "")
    ))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(
        lambda *a, **kw: ("", "")
    ))

    return recorded


@pytest.fixture
def real_toasts(dialog_recorder, monkeypatch):
    """Keep modal dialog seams but exercise the real transient notice."""
    monkeypatch.setattr(toast_view, "show_toast", _REAL_SHOW_TOAST)
    return toast_view


@pytest.fixture
def isolated_home(monkeypatch, tmp_path):
    """Redirect the user home directory so exports never touch the real desktop."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HOMEDRIVE", "")
    monkeypatch.setenv("HOMEPATH", "")
    return home
