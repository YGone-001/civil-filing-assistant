# File: utils/batch_manager.py
# Purpose: Output directory, filename cleaning and robust batch export
# Encoding: UTF-8

import datetime
import errno
import os
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import PureWindowsPath


# Keep both staging and published files usable with short-path Windows
# configurations. A long-path-enabled host may still accept the shortest form.
_PREFERRED_PATH_UNITS = 259


def _path_units(path):
    return len(os.path.abspath(path).encode("utf-16-le")) // 2


def export_path_too_long(error):
    """Classify an actual I/O failure without exposing the underlying path."""
    if getattr(error, "winerror", None) == 206 or error.errno == errno.ENAMETOOLONG:
        return True
    # Some Windows file APIs report an overlong name as a missing file.
    return isinstance(error, FileNotFoundError) and any(
        path and _path_units(os.fsdecode(path)) > _PREFERRED_PATH_UNITS
        for path in (error.filename, error.filename2)
    )


def _rename_dir(src, dst):
    """Publish a fully built export directory with a single same-filesystem rename."""
    os.rename(src, dst)


class ExportCleanupIncompleteError(OSError):
    """A failed transaction left files in its own private staging directory."""

    def __init__(self, staging_dir):
        super().__init__("Export failed and staging cleanup could not be completed.")
        self.staging_dir = os.path.abspath(staging_dir)


def _cleanup_staging(staging_dir):
    """Discard only this run's directory; tolerate a brief Windows file lock."""
    for attempt in range(3):
        try:
            shutil.rmtree(staging_dir)
            return
        except OSError:
            try:
                os.lstat(staging_dir)
            except FileNotFoundError:
                return
            except OSError:
                # Inaccessible is not evidence of successful deletion.
                pass
            if attempt < 2:
                time.sleep(0.05)
    raise ExportCleanupIncompleteError(staging_dir)


class BatchExportManager:
    def __init__(self, generator):
        self.generator = generator

    @staticmethod
    def _sanitize_component(s):
        """Return a filesystem-safe name component for a party name."""
        text = (s or "").strip()
        if not text:
            return "Unknown"
        text = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", text)
        # Windows rejects trailing dots/spaces and very long names.
        text = text.strip(" .")
        if not text:
            return "Unknown"
        if PureWindowsPath(text).is_reserved():
            text = "_" + text
        return text[:80].rstrip(" .")

    @staticmethod
    def _unique_path(directory, filename, *, folder=False):
        """Return a path that does not overwrite an existing file."""
        base, ext = (filename, "") if folder else os.path.splitext(filename)
        candidate = os.path.join(directory, filename)
        counter = 1
        while os.path.lexists(candidate):
            candidate = os.path.join(directory, f"{base}_{counter}{ext}")
            counter += 1
        return candidate

    @classmethod
    def _output_names(cls, base, staging, parties, relation, case_label, date_str, specs):
        """Shorten only filesystem labels, never the parties in the documents."""
        caption = relation.join(parties)
        short_caption = relation.join(name[:12] for name in parties)
        # Drop duplicated party names from the filenames before abbreviating
        # the parent directory. Always retain the date and document type.
        for folder, prefix in (
            (caption, caption + case_label),
            (caption, case_label),
            (short_caption, case_label),
            ("文书", "初稿"),
        ):
            target = cls._unique_path(base, f"{folder}_{date_str}", folder=True)
            filenames = [f"{prefix}_{title}.docx" for _, title in specs]
            if all(
                _path_units(os.path.join(directory, name)) <= _PREFERRED_PATH_UNITS
                for name in filenames for directory in (staging, target)
            ):
                break
        return target, filenames

    @staticmethod
    def _verify_docx(path):
        """Raise if *path* is missing or is not a usable .docx package."""
        if not os.path.exists(path):
            raise IOError(f"未生成文件：{path}")
        if not zipfile.is_zipfile(path):
            raise IOError(f"生成的文件不是有效的 docx 包：{path}")
        with zipfile.ZipFile(path) as archive:
            if "word/document.xml" not in archive.namelist():
                raise IOError(f"docx 包缺少 word/document.xml：{path}")
            broken = archive.testzip()
            if broken is not None:
                raise IOError(f"docx 包损坏（条目 {broken}）：{path}")

    def run_batch_export(self, model, base_path, *, omit_party_names=False):
        """Generate the document set and return ``(target_dir, files)``.

        Labour cases split by procedural stage: before any arbitration the set
        is the arbitration application plus the evidence list; after
        arbitration it remains the complaint, evidence list and address form.

        The whole set is built inside a private temporary directory located on
        the *target* filesystem, and only published with a single same-filesystem
        directory rename once every file has been generated and verified. A
        failure never publishes a partial final directory; if cleanup is blocked
        by an external lock the caller receives its residual staging location.
        Existing completed exports are never overwritten: the final
        case directory receives a numeric suffix when a collision would occur.
        """
        p_name = "Plaintiff"
        d_name = "Defendant"
        if getattr(model, "party_manager", None):
            if model.party_manager.plaintiffs:
                p_name = model.party_manager.plaintiffs[0].name or p_name
            if model.party_manager.defendants:
                d_name = model.party_manager.defendants[0].name or d_name

        p_safe = self._sanitize_component(p_name)
        d_safe = self._sanitize_component(d_name)
        # Chinese-style case caption, e.g. "张三诉李四民间借贷纠纷"; the case
        # type name is sanitized too ("离婚析产/抚养费纠纷" contains a slash).
        case_label = self._sanitize_component(
            getattr(model, "case_type_name", "") or "民事案件"
        )

        now = datetime.datetime.now()
        date_str = now.strftime("%Y%m%d")

        arbitration_mode = bool(
            getattr(model, "is_arbitration_application", None)
            and model.is_arbitration_application()
        )
        # An arbitration application is filed by the applicant against the
        # respondent; "诉" would misstate the proceeding.
        relation = "与" if arbitration_mode else "诉"
        os.makedirs(base_path, exist_ok=True)

        if arbitration_mode:
            specs = [
                (self.generator.export_arbitration_application, "劳动仲裁申请书"),
                (self.generator.export_evidence_list, "证据清单"),
            ]
        else:
            specs = [
                (self.generator.export_complaint, "民事起诉状"),
                (self.generator.export_evidence_list, "证据清单"),
                (self.generator.export_address_form, "送达地址确认书"),
            ]
            preservation = getattr(model, "preservation", None)
            if preservation is not None and bool(getattr(preservation, "enabled", False)):
                specs.append((self.generator.export_preservation_application, "财产保全申请书"))

        # Stage in a private directory on the destination filesystem so the
        # final publish is a single atomic rename, not three separate ones.
        # The staging folder must be shorter than the shortest final folder.
        # Windows may reject a staging path even when the final path fits.
        staging_dir = os.path.abspath(tempfile.mkdtemp(prefix=".c", dir=base_path))
        try:
            if omit_party_names:
                target_dir = self._unique_path(base_path, f"文书_{date_str}", folder=True)
                filenames = [f"初稿_{title}.docx" for _, title in specs]
            else:
                target_dir, filenames = self._output_names(
                    base_path, staging_dir, (p_safe, d_safe), relation, case_label, date_str, specs
                )
            # Generate under short non-identifying filenames. The final names
            # are assigned only after all documents have passed verification.
            staged_files = []
            for index, (export_fn, _) in enumerate(specs):
                path = os.path.join(staging_dir, f"{index}.docx")
                export_fn(model, path)
                self._verify_docx(path)
                staged_files.append(path)
            for path, filename in zip(staged_files, filenames, strict=True):
                os.rename(path, os.path.join(staging_dir, filename))
            _rename_dir(staging_dir, target_dir)
        except Exception:
            # Windows sharing violations can leave incomplete plaintext files.
            # Never suppress that condition or delete any other directory.
            _cleanup_staging(staging_dir)
            raise

        files = [os.path.join(target_dir, name) for name in filenames]
        return target_dir, files
