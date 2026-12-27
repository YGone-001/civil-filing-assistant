"""Assemble a Windows ZIP or staged directory with notices and LGPL sources."""

import argparse
import json
import shutil
import sys
import tarfile
import tempfile
from hashlib import file_digest
from importlib.metadata import distribution
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from PyInstaller.archive.readers import CArchiveReader

try:
    from tools.build_windows import APP_NAME, BUILD_RECORD, BUILD_SCHEMA_VERSION, QT_PYTHON_FILES, ROOT
    from tools.release_provenance import source_provenance
    from tools.build_windows import build_record, keep_distribution_file, sha256
except ImportError:
    from build_windows import APP_NAME, BUILD_RECORD, BUILD_SCHEMA_VERSION, QT_PYTHON_FILES, ROOT
    from release_provenance import source_provenance
    from build_windows import build_record, keep_distribution_file, sha256


QT_VERSION = "6.12.0"
# SHA-256 values from the .sha256 files in the upstream Qt release directories.
SOURCES = {
    "qtbase-everywhere-src-6.12.0.tar.xz":
        "a951bd163c7b80fc6b8c88d7668fb56abf91c152373e13c10666763238131307",
    "pyside-setup-everywhere-src-6.12.0.tar.xz":
        "099c1a597cf33c1b000e11cf68a0b82d216fb802bf81726efc720394f10c7751",
}
PACKAGE_MODULES = {"docx", "lxml", "typing_extensions"}
OWN_MODULES = {"drafts", "models", "presenters", "utils", "views", "_pyi_rth_utils"}
PYTHON_VERSION = "3.12.10"
PYTHON_NOTICES = (
    "expat.txt", "mpdecimal.txt", "unicode-15.0.0-readme.txt", "unicode-license.txt", "xz.txt", "zlib.txt",
)
THIRD_PARTY_DISTRIBUTIONS = ("lxml", "python-docx", "typing_extensions", "pyinstaller")


def _unique_object(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError(f"Duplicate key in Windows build record: {key}")
        record[key] = value
    return record


def read_build_record(data):
    """Reject ambiguous or legacy build declarations before inspecting payloads."""
    record = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_object)
    if not isinstance(record, dict) or type(record.get("schema_version")) is not int or (
        record["schema_version"] != BUILD_SCHEMA_VERSION
    ):
        raise ValueError("Legacy or invalid Windows build record; rebuild from the expected source commit.")
    return record


def inspect_bundle(application, expected_sha):
    application = Path(application)
    source = source_provenance(ROOT, expected_sha)
    executable = application / f"{APP_NAME}.exe"
    record = read_build_record((application / BUILD_RECORD).read_bytes())
    if record != build_record(application, source):
        raise ValueError("Build files, executable, source or dependencies differ from the build record.")
    if record["python"] != PYTHON_VERSION:
        raise ValueError("CPython changed. Review the bundled component notices for the new release.")
    qt_versions = (record["qt"], record["packages"]["PySide6_Essentials"], record["packages"]["shiboken6"])
    if any(version != QT_VERSION for version in qt_versions):
        raise ValueError("Qt for Python changed. Review the source archives for the new release.")
    for file in record["files"]:
        if not keep_distribution_file(file):
            raise ValueError(f"Excluded component found in the build: {file}")
    archive = CArchiveReader(str(executable))
    modules = {name.split(".", 1)[0] for name in archive.open_embedded_archive("PYZ.pyz").toc}
    if {"PySide6", "shiboken6"} & modules or not QT_PYTHON_FILES <= record["files"].keys():
        raise ValueError("Keep the Qt for Python modules outside the frozen Python archive.")
    unexpected = modules - sys.stdlib_module_names - PACKAGE_MODULES - OWN_MODULES
    if unexpected:
        raise ValueError(f"Additional dependency license review required: {', '.join(sorted(unexpected))}")
    return executable, record


def _iter_qt_license_files(archive):
    """Yield ``(relative_posix, content_bytes)`` and verify LGPLv3/GPLv3 presence."""
    found = set()
    extracted = []
    with tarfile.open(archive, mode="r|xz") as upstream:
        for member in upstream:
            path = PurePosixPath(member.name)
            if not member.isfile() or len(path.parts) < 2 or path.is_absolute() or ".." in path.parts:
                continue
            filename = path.name.casefold()
            if not (
                path.parts[1] == "LICENSES" or path.name == "qt_attribution.json"
                or "license" in filename or "licence" in filename
                or filename.startswith(("copying", "notice", "copyright"))
                or (filename.endswith(".txt") and filename.startswith(("lgpl-", "gpl-", "psf-")))
            ):
                continue
            found.add(path.name)
            with upstream.extractfile(member) as content:
                extracted.append((PurePosixPath(*path.parts[1:]), content.read()))
    required = {"LGPL-3.0-only.txt", "GPL-3.0-only.txt"}
    if not required <= found:
        raise ValueError(f"Missing LGPLv3 or GPLv3 text in {archive.name}")
    return extracted


def add_qt_licenses(bundle, archive, name):
    """Copy upstream license and attribution files into a release ZIP archive."""
    for rel_path, data in _iter_qt_license_files(archive):
        bundle.writestr(f"{APP_NAME}/licenses/{name}/{rel_path.as_posix()}", data)


def extract_qt_licenses_to_dir(archive, dest_root):
    """Extract upstream Qt license and attribution files into *dest_root*."""
    for rel_path, data in _iter_qt_license_files(archive):
        target = dest_root.joinpath(*rel_path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _verify_sources(sources):
    for name, expected in SOURCES.items():
        path = sources / name
        if sha256(path) != expected:
            raise ValueError(f"Source SHA-256 mismatch: {path}")


def _copy_file(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def stage_distribution(application, sources, target_dir, *, expected_sha):
    """Populate *target_dir* with the verified app, notices, licenses, and LGPL sources."""
    application, sources, target_dir = map(Path, (application, sources, target_dir))
    executable, record = inspect_bundle(application, expected_sha)
    _verify_sources(sources)

    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    _copy_file(executable, target_dir / executable.name)
    for name in record["files"]:
        _copy_file(application / "_internal" / name, target_dir / "_internal" / name)
    _copy_file(application / BUILD_RECORD, target_dir / BUILD_RECORD)
    _copy_file(ROOT / "LICENSE", target_dir / "LICENSE")
    _copy_file(ROOT / "docs" / "windows-distribution.md", target_dir / "THIRD_PARTY_NOTICES.md")

    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    _copy_file(python_license, target_dir / "licenses" / "Python" / "LICENSE.txt")
    python_notices = ROOT / "docs" / "third-party" / f"python-{PYTHON_VERSION}"
    for name in PYTHON_NOTICES:
        _copy_file(python_notices / name, target_dir / "licenses" / "Python" / name)

    for name in THIRD_PARTY_DISTRIBUTIONS:
        installed = distribution(name)
        texts = [path for path in installed.files or () if "licenses" in path.parts]
        if not texts:
            raise ValueError(f"Missing upstream license files for {name}")
        for path in texts:
            _copy_file(installed.locate_file(path), target_dir / "licenses" / name / path.name)

    for name in SOURCES:
        component = "QtBase" if name.startswith("qtbase-") else "Qt-for-Python"
        extract_qt_licenses_to_dir(sources / name, target_dir / "licenses" / component)
        _copy_file(sources / name, target_dir / "sources" / name)

    if read_build_record((target_dir / BUILD_RECORD).read_bytes()) != record or (
        build_record(target_dir, record["source"]) != record
    ):
        raise ValueError("Staged application differs from the inspected release payload.")
    _verify_sources(target_dir / "sources")
    if source_provenance(ROOT, expected_sha) != record["source"]:
        raise ValueError("Release source changed during staging.")
    return executable, record


def write_sha256_file(artifact_path):
    """Write `<lowercase_sha256>  <basename>\\n` (UTF-8 without BOM) beside *artifact_path*."""
    artifact_path = Path(artifact_path)
    digest = sha256(artifact_path).lower()
    sha_path = Path(f"{artifact_path}.sha256")
    sha_path.write_bytes(f"{digest}  {artifact_path.name}\n".encode("utf-8"))
    return sha_path, digest


def package(application, sources, output, *, expected_sha):
    application, sources, output = map(Path, (application, sources, output))
    executable, record = inspect_bundle(application, expected_sha)
    _verify_sources(sources)

    output.parent.mkdir(parents=True, exist_ok=True)
    sha_path = Path(f"{output}.sha256")
    if output.exists():
        raise FileExistsError(output)
    if sha_path.exists():
        raise FileExistsError(sha_path)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".tmp", delete=False) as file:
        temporary = Path(file.name)
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as bundle:
            bundle.write(executable, f"{APP_NAME}/{executable.name}")
            for name in record["files"]:
                bundle.write(application / "_internal" / name, f"{APP_NAME}/_internal/{name}")
            bundle.write(application / BUILD_RECORD, f"{APP_NAME}/{BUILD_RECORD}")
            bundle.write(ROOT / "LICENSE", f"{APP_NAME}/LICENSE")
            bundle.write(ROOT / "docs" / "windows-distribution.md", f"{APP_NAME}/THIRD_PARTY_NOTICES.md")
            python_license = Path(sys.base_prefix) / "LICENSE.txt"
            bundle.write(python_license, f"{APP_NAME}/licenses/Python/LICENSE.txt")
            python_notices = ROOT / "docs" / "third-party" / f"python-{PYTHON_VERSION}"
            for name in PYTHON_NOTICES:
                bundle.write(python_notices / name, f"{APP_NAME}/licenses/Python/{name}")
            for name in THIRD_PARTY_DISTRIBUTIONS:
                installed = distribution(name)
                texts = [path for path in installed.files or () if "licenses" in path.parts]
                if not texts:
                    raise ValueError(f"Missing upstream license files for {name}")
                for path in texts:
                    bundle.write(installed.locate_file(path), f"{APP_NAME}/licenses/{name}/{path.name}")
            for name in SOURCES:
                component = "QtBase" if name.startswith("qtbase-") else "Qt-for-Python"
                add_qt_licenses(bundle, sources / name, component)
                bundle.write(sources / name, f"{APP_NAME}/sources/{name}", compress_type=ZIP_STORED)
        with ZipFile(temporary) as bundle:
            expected = {f"{APP_NAME}/{executable.name}": record["executable"]["sha256"]}
            expected.update({f"{APP_NAME}/_internal/{name}": digest for name, digest in record["files"].items()})
            expected.update({f"{APP_NAME}/sources/{name}": digest for name, digest in SOURCES.items()})
            for name, digest in expected.items():
                with bundle.open(name) as file:
                    if file_digest(file, "sha256").hexdigest() != digest:
                        raise ValueError(f"ZIP member differs from inspected release payload: {name}")
            if read_build_record(bundle.read(f"{APP_NAME}/{BUILD_RECORD}")) != record:
                raise ValueError("ZIP build record differs from inspected release payload.")
        if source_provenance(ROOT, expected_sha) != record["source"]:
            raise ValueError("Release source changed during packaging.")
        digest = sha256(temporary)
        with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".tmp", delete=False) as file:
            sha_temp = Path(file.name)
        try:
            sha_temp.write_bytes(f"{digest}  {output.name}\n".encode("utf-8"))
            temporary.rename(output)
            try:
                sha_temp.rename(sha_path)
            except BaseException:
                # Do not leave a purported release artifact without its final checksum.
                if output.is_file() and sha256(output) == digest:
                    output.unlink()
                raise
        finally:
            sha_temp.unlink(missing_ok=True)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-dir", type=Path, default=ROOT / "dist" / APP_NAME)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--expected-sha", required=True, help="Exact clean source commit (40 hex digits)")
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    package(options.app_dir, options.sources, options.output, expected_sha=options.expected_sha)
    print(options.output.resolve())


if __name__ == "__main__":
    main()
