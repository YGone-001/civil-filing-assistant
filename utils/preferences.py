# File: utils/preferences.py
# Purpose: Local, non-sensitive UI preferences (last chosen export directory).
# Encoding: UTF-8
"""Local UI preference storage (Qt-free, stdlib-only).

Only non-sensitive local UI conveniences (currently the last user-chosen
output directory) are stored here. Failures reading or writing preferences
degrade gracefully to the default Desktop directory.
"""

import json
import os
import tempfile
from pathlib import Path

_PREFS_ENV_VAR = "CFA_PREFS_PATH"
_PREFS_DIR_NAME = ".civil_filing_assistant"
_PREFS_FILE_NAME = "preferences.json"
_OUTPUT_DIR_KEY = "output_dir"


def default_output_directory():
    """Return the default export directory (current user's Desktop)."""
    return os.path.join(os.path.expanduser("~"), "Desktop")


def preferences_path():
    """Return the path to the local JSON preferences file."""
    override = os.environ.get(_PREFS_ENV_VAR, "").strip()
    if override:
        return Path(override)
    return Path(os.path.expanduser("~")) / _PREFS_DIR_NAME / _PREFS_FILE_NAME


def _read_preferences_dict(path):
    """Best-effort read of the JSON object stored at *path*."""
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _atomic_write_dict(path, data):
    """Atomically write *data* as UTF-8 JSON to *path*, swallowing OSError."""
    tmp_path = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=".prefs_",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    except OSError:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def load_preferred_output_dir():
    """Return the persisted output directory if it exists on disk, else None."""
    data = _read_preferences_dict(preferences_path())
    saved = data.get(_OUTPUT_DIR_KEY)
    if isinstance(saved, str) and saved.strip() and os.path.isdir(saved):
        return saved
    return None


def resolve_initial_output_dir():
    """Return the persisted output directory when valid, else Desktop."""
    return load_preferred_output_dir() or default_output_directory()


def save_preferred_output_dir(output_dir):
    """Persist *output_dir* locally when it is a non-empty existing directory."""
    if not isinstance(output_dir, str) or not output_dir.strip():
        return
    if not os.path.isdir(output_dir):
        return
    path = preferences_path()
    data = _read_preferences_dict(path)
    data[_OUTPUT_DIR_KEY] = output_dir
    _atomic_write_dict(path, data)


def clear_preferred_output_dir():
    """Remove any persisted output directory preference."""
    path = preferences_path()
    if not path.exists():
        return
    data = _read_preferences_dict(path)
    data.pop(_OUTPUT_DIR_KEY, None)
    if not data:
        try:
            path.unlink()
        except OSError:
            pass
        return
    _atomic_write_dict(path, data)
