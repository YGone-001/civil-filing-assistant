"""Build a Windows x64 Inno Setup installer with bundled notices and LGPL sources."""

import argparse
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

try:
    from tools.build_windows import APP_NAME, ROOT
    from tools.package_windows_release import stage_distribution, write_sha256_file
except ImportError:
    from build_windows import APP_NAME, ROOT
    from package_windows_release import stage_distribution, write_sha256_file


ISS_SCRIPT = ROOT / "installer" / "civil_filing_assistant.iss"
VERSION_PATTERN = re.compile(r"^[0-9]+(?:\.[0-9]+){1,3}(?:-[0-9A-Za-z.-]+)?$")


def validate_installer_version(version):
    """Validate an installer version string cleanly (rejecting shell/path hazards)."""
    text = str(version or "").strip()
    if not VERSION_PATTERN.fullmatch(text):
        raise ValueError(
            f"版本号格式无效：{version!r}（示例：0.4.0 或 0.4.0-preview.1）。"
        )
    return text


def find_iscc(explicit_path=None):
    """Locate the Inno Setup CLI compiler (`ISCC.exe`) or raise FileNotFoundError."""
    if explicit_path is not None:
        candidate = Path(explicit_path)
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(f"指定的 ISCC 路径不存在：{candidate}")

    for name in ("ISCC", "iscc"):
        found = shutil.which(name)
        if found:
            return Path(found)

    candidates = []
    for env_key, suffix in (
        ("ProgramFiles(x86)", Path("Inno Setup 6") / "ISCC.exe"),
        ("ProgramFiles", Path("Inno Setup 6") / "ISCC.exe"),
        ("LOCALAPPDATA", Path("Programs") / "Inno Setup 6" / "ISCC.exe"),
    ):
        base = os.environ.get(env_key, "").strip()
        if base:
            candidates.append(Path(base) / suffix)
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    raise FileNotFoundError(
        "未找到 Inno Setup 编译器 ISCC.exe。"
        "请先安装 Inno Setup 6（例如运行：winget install --id JRSoftware.InnoSetup --exact），"
        "或通过 --iscc 参数指定编译器路径。"
    )


def find_chinese_language_file(iscc_path):
    """Return Simplified Chinese `.isl` path beside *iscc_path* if available."""
    lang_dir = Path(iscc_path).resolve().parent / "Languages"
    for candidate in (
        lang_dir / "ChineseSimplified.isl",
        lang_dir / "Unofficial" / "ChineseSimplified.isl",
    ):
        if candidate.is_file():
            return candidate
    return None


def build_installer(
    app_dir,
    sources,
    version,
    output_dir,
    *,
    iscc_path=None,
    overwrite=False,
    write_sha256=True,
):
    """Stage the verified distribution and compile a Windows x64 Inno Setup installer."""
    clean_version = validate_installer_version(version)
    compiler = find_iscc(iscc_path)

    app_dir = Path(app_dir)
    sources = Path(sources)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    base_name = f"Civil-Filing-Assistant-{clean_version}-Windows-x64-Setup"
    installer_path = output_dir / f"{base_name}.exe"
    sha_path = Path(f"{installer_path}.sha256")

    if not overwrite:
        if installer_path.exists():
            raise FileExistsError(installer_path)
        if write_sha256 and sha_path.exists():
            raise FileExistsError(sha_path)
    else:
        installer_path.unlink(missing_ok=True)
        if write_sha256:
            sha_path.unlink(missing_ok=True)

    icon_file = ROOT / "assets" / "app_icon.ico"
    license_file = ROOT / "LICENSE"
    chinese_isl = find_chinese_language_file(compiler)

    with tempfile.TemporaryDirectory(prefix="cfa-installer-stage-") as stage_root:
        stage_distribution(app_dir, sources, Path(stage_root))
        command = [
            str(compiler),
            f"/DAppVersion={clean_version}",
            f"/DStagingDir={Path(stage_root).resolve()}",
            f"/DOutputDir={output_dir.resolve()}",
            f"/DOutputBaseFilename={base_name}",
            f"/DIconFile={icon_file.resolve()}",
            f"/DLicenseFile={license_file.resolve()}",
        ]
        if chinese_isl is not None:
            command.append(f"/DChineseLanguageFile={chinese_isl.resolve()}")
        command.append(str(ISS_SCRIPT.resolve()))
        subprocess.run(command, check=True)

    if not installer_path.is_file() or installer_path.stat().st_size == 0:
        raise RuntimeError(f"安装程序未成功生成或为空：{installer_path}")

    if write_sha256:
        written_sha, digest = write_sha256_file(installer_path)
        return installer_path, written_sha, digest
    return installer_path, None, ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-dir", type=Path, default=ROOT / "dist" / APP_NAME)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist" / "installer")
    parser.add_argument("--iscc", type=Path, default=None)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--no-sha256", action="store_true")
    options = parser.parse_args()

    installer_path, sha_path, digest = build_installer(
        options.app_dir,
        options.sources,
        options.version,
        options.output_dir,
        iscc_path=options.iscc,
        overwrite=options.overwrite,
        write_sha256=not options.no_sha256,
    )
    print(installer_path.resolve())
    if sha_path is not None:
        print(f"{sha_path.resolve()} ({digest})")


if __name__ == "__main__":
    main()
