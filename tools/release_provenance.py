"""Read-only Git provenance for exact-source Windows release builds."""

import hashlib
import os
import re
import subprocess
from pathlib import Path, PurePosixPath


SHA_PATTERN = re.compile(r"[0-9a-fA-F]{40}")


def _git(root, *args, input_bytes=None):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE"):
        env.pop(key, None)
    result = subprocess.run(
        ["git", "-C", str(root), *args], input=input_bytes,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, env=env,
    )
    return result.stdout


def source_provenance(root, expected_sha):
    """Verify the requested commit, tree and canonical tracked worktree bytes."""
    if not isinstance(expected_sha, str) or not SHA_PATTERN.fullmatch(expected_sha):
        raise ValueError("Expected source SHA must be a full 40-digit Git commit hash.")
    root = Path(root).resolve(strict=True)
    top = Path(os.fsdecode(_git(root, "rev-parse", "--show-toplevel").rstrip(b"\r\n"))).resolve()
    if root != top:
        raise ValueError("Release source root is not the Git worktree root.")
    commit = _git(root, "rev-parse", "HEAD").strip().decode("ascii")
    if commit != expected_sha.lower():
        raise ValueError("Current source commit does not match the expected release SHA.")
    if _git(root, "status", "--porcelain=v1", "--untracked-files=all"):
        raise ValueError("Release source worktree must be clean, including untracked files.")
    tree = _git(root, "rev-parse", "HEAD^{tree}").strip().decode("ascii")
    raw = _git(root, "ls-tree", "-r", "-z", "--full-tree", commit)
    records = raw.split(b"\0")[:-1]
    paths, oids = [], []
    for entry in records:
        meta, filename = entry.split(b"\t", 1)
        mode, kind, oid = meta.split(b" ")
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError("Release tracked tree contains a non-regular file.")
        if any(char in filename for char in (b"\n", b"\r", b'"', b"\\")):
            raise ValueError("Release tracked tree contains an unsupported path.")
        relative = PurePosixPath(filename.decode("utf-8"))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Release tracked path escapes the source worktree.")
        actual = root.joinpath(*relative.parts)
        if not actual.is_file() or not actual.resolve().is_relative_to(root):
            raise ValueError(f"Missing or unsafe tracked source file: {relative}")
        for parent in (actual, *actual.parents):
            if parent == root:
                break
            if parent.is_symlink() or parent.is_junction():
                raise ValueError(f"Linked tracked source file is not allowed: {relative}")
        paths.append(filename)
        oids.append(oid)
    # hash-object applies the worktree's Git clean filters (including CRLF conversion).
    # Batch the exact tracked paths, not index stat data, so assume-unchanged and
    # skip-worktree flags cannot hide modified source bytes from this comparison.
    hashed = _git(root, "hash-object", "--stdin-paths", input_bytes=b"\n".join(paths) + b"\n").splitlines()
    if hashed != oids:
        raise ValueError("Actual tracked source file contents differ from the expected Git tree.")
    if _git(root, "rev-parse", "HEAD").strip().decode("ascii") != commit or _git(
        root, "status", "--porcelain=v1", "--untracked-files=all",
    ):
        raise ValueError("Release source changed during provenance verification.")
    return {"commit": commit, "tree": tree, "tracked_digest": hashlib.sha256(raw).hexdigest()}
