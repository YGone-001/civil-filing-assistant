"""Build the Windows application with the Qt components it uses."""

import argparse
import json
import platform
import re
import tempfile
from hashlib import file_digest
from importlib.metadata import version
from pathlib import Path, PureWindowsPath

from PyInstaller.__main__ import generate_parser, run, run_makespec

try:
    from tools.release_provenance import source_provenance
except ImportError:
    from release_provenance import source_provenance


ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "民事立案文书助手"
BUILD_RECORD = "windows-build.json"
BUILD_SCHEMA_VERSION = 2
BUNDLED_PACKAGES = (
    "PySide6_Essentials", "shiboken6", "python-docx", "lxml",
    "typing_extensions", "pyinstaller",
)
QT_RUNTIME_DLLS = {"qt6core.dll", "qt6gui.dll", "qt6network.dll", "qt6widgets.dll"}
QT_FILES = QT_RUNTIME_DLLS | {
    "qtcore.pyd",
    "qtgui.pyd",
    "qtnetwork.pyd",
    "qtwidgets.pyd",
    "pyside6.abi3.dll",
    "plugins/imageformats/qico.dll",
    "plugins/platforms/qoffscreen.dll",
    "plugins/platforms/qwindows.dll",
}
SHIBOKEN_FILES = {"shiboken.pyd", "shiboken6.abi3.dll"}
QT_PYTHON_FILES = {
    "PySide6/__init__.py", "PySide6/support/__init__.py", "PySide6/support/deprecated.py",
    "shiboken6/__init__.py",
}
MICROSOFT_RUNTIME = re.compile(
    r"(?:api-ms-win-.*|ucrtbase|msvcp140(?:_.*)?|vcruntime140(?:_.*)?|concrt140)\.dll"
)
OPENSSL_FILES = {"libcrypto-3.dll", "libssl-3.dll"}


def keep_distribution_file(destination):
    """Keep Qt Base bindings and the plugins for Windows, offscreen tests and ICO."""
    path = PureWindowsPath(destination)
    root = path.parts[0].casefold()
    name = path.name.casefold()
    if MICROSOFT_RUNTIME.fullmatch(name) or name in OPENSSL_FILES:
        return False
    # PyInstaller also flattens Qt dependency DLLs into _internal itself.
    # Enforce the reviewed QtBase runtime closure regardless of that placement,
    # rather than relying only on a PySide6-relative filename.
    if name.startswith("qt6") and name.endswith(".dll"):
        return name in QT_RUNTIME_DLLS and (len(path.parts) == 1 or (root == "pyside6" and len(path.parts) == 2))
    if path.as_posix() in QT_PYTHON_FILES:
        return True
    if root == "pyside6":
        relative = PureWindowsPath(*path.parts[1:]).as_posix().casefold()
        if name.endswith(".pyd") and relative not in QT_FILES:
            raise ValueError(f"Review the Qt source and license for {destination} before packing it.")
        return relative in QT_FILES
    if root == "shiboken6":
        return name in SHIBOKEN_FILES
    return True


def sha256(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def build_record(application, source):
    """Describe exact source, deployed executable and internal payload."""
    from PySide6.QtCore import qVersion

    application = Path(application)
    executable = application / f"{APP_NAME}.exe"
    internal = application / "_internal"
    if not executable.is_file() or not executable.stat().st_size or not internal.is_dir():
        raise ValueError("Incomplete application distribution.")
    paths = sorted(internal.rglob("*"))
    for path in (application, executable, internal, *paths):
        if path.is_symlink() or path.is_junction() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"Unexpected linked or non-regular application component: {path}")
    return {
        "schema_version": BUILD_SCHEMA_VERSION,
        "source": source,
        "executable": {"name": executable.name, "sha256": sha256(executable)},
        "python": platform.python_version(),
        "qt": qVersion(),
        "packages": {name: version(name) for name in BUNDLED_PACKAGES},
        "files": {
            path.relative_to(internal).as_posix(): sha256(path)
            for path in paths if path.is_file()
        },
    }


def release_options(argv=None):
    """Allow release output/log options, not arbitrary source injection hooks."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--expected-sha", help="Exact clean source commit (40 hex digits)")
    mode.add_argument("--development", action="store_true", help="Build for local testing without a release record")
    parser.add_argument("--distpath", default=str(ROOT / "dist"))
    parser.add_argument("--workpath", default=str(ROOT / "build"))
    parser.add_argument("--log-level", choices=("TRACE", "DEBUG", "INFO", "WARN", "DEPRECATION", "ERROR", "FATAL"))
    return parser.parse_args(argv)


def write_build_record(application, record):
    target = application / BUILD_RECORD
    with tempfile.NamedTemporaryFile(dir=application, suffix=".tmp", delete=False) as file:
        temporary = Path(file.name)
    try:
        temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    release = release_options()
    source = None if release.development else source_provenance(ROOT, release.expected_sha)
    icon = ROOT / "assets" / "app_icon.ico"
    parser = generate_parser()
    options = parser.parse_args([
        "--onedir", "--windowed", "--name", APP_NAME,
        "--icon", str(icon), "--add-data", f"{icon};assets",
        "--specpath", str(ROOT / "build" / "windows-spec"),
        "--exclude-module", "lxml.html", "--exclude-module", "_ssl",
        "--exclude-module", "_hashlib", "--noupx",
        "--distpath", release.distpath, "--workpath", release.workpath,
        *(["--log-level", release.log_level] if release.log_level else []),
        str(ROOT / "main.py"),
    ])
    if options.onefile or options.contents_directory not in (None, "_internal"):
        parser.error("The Windows distribution uses --onedir with separate Qt libraries in _internal.")
    if options.filenames != [str(ROOT / "main.py")]:
        parser.error("The Windows build entry point is main.py.")

    arguments = vars(options).copy()
    scripts = arguments.pop("filenames")
    spec = Path(run_makespec(scripts, **arguments))
    text = spec.read_text(encoding="utf-8")
    analysis = "    noarchive=False,"
    anchor = "pyz = PYZ(a.pure)"
    if text.count(analysis) != 1 or text.count(anchor) != 1:
        raise RuntimeError(f"Unexpected spec layout generated by PyInstaller: {spec}")
    text = text.replace(
        analysis, f"{analysis}\n    module_collection_mode={{'PySide6': 'py', 'shiboken6': 'py'}},",
    )
    spec.write_text(text.replace(
        anchor,
        "from build_windows import keep_distribution_file\n"
        "a.binaries = [entry for entry in a.binaries if keep_distribution_file(entry[0])]\n"
        "a.datas = [entry for entry in a.datas if keep_distribution_file(entry[0])]\n"
        f"\n{anchor}",
    ), encoding="utf-8")

    arguments = [
        str(spec), "--distpath", options.distpath, "--workpath", options.workpath,
        "--noconfirm", "--clean",
    ]
    if options.loglevel:
        arguments.extend(("--log-level", options.loglevel))
    if options.upx_dir:
        arguments.extend(("--upx-dir", options.upx_dir))
    run(arguments)
    application = Path(options.distpath) / options.name
    if release.development:
        # Never let a dirty or unchecked build inherit a prior release record.
        (application / BUILD_RECORD).unlink(missing_ok=True)
        print("Development build only: no release build record was issued.")
    else:
        if source_provenance(ROOT, release.expected_sha) != source:
            raise ValueError("Release source changed during the Windows build.")
        write_build_record(application, build_record(application, source))


if __name__ == "__main__":
    main()
