"""Validate and stage metadata for release signing without accessing certificates."""
import argparse
import json
import re
from pathlib import Path


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate signing metadata key: {key}")
        result[key] = value
    return result


def _digest(value, length):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{length}}}", value)


def stage_metadata(path, kind, expected_sha, name, old_hash, new_hash=None, output=None):
    record = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    expected_keys = {"schema_version", "source", "executable"} | (
        {"installer"} if kind == "setup" else {"python", "qt", "packages", "files"}
    )
    source = record["source"]
    if (set(record) != expected_keys or type(record["schema_version"]) is not int
            or record["schema_version"] != 2 or set(source) != {"commit", "tree", "tracked_digest"}
            or not _digest(source["commit"], 40) or source["commit"] != expected_sha.lower()
            or not _digest(source["tree"], 40) or not _digest(source["tracked_digest"], 64)):
        raise ValueError("Release metadata does not match the expected source SHA.")
    main = record["executable"]
    if set(main) != {"name", "sha256"} or not _digest(main["sha256"], 64):
        raise ValueError("Invalid main EXE receipt.")
    artifact = record["installer"] if kind == "setup" else main
    if (set(artifact) != {"name", "sha256"} or artifact["name"] != name
            or artifact["sha256"] != old_hash.lower()):
        raise ValueError("Release metadata does not match executable bytes.")
    if output is not None:
        if not _digest(new_hash, 64):
            raise ValueError("Invalid signed hash.")
        artifact["sha256"] = new_hash
        Path(output).write_bytes((json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("kind", choices=("app", "setup"))
    parser.add_argument("expected_sha")
    parser.add_argument("name")
    parser.add_argument("old_hash")
    parser.add_argument("--new-hash")
    parser.add_argument("--output")
    args = parser.parse_args()
    stage_metadata(args.path, args.kind, args.expected_sha, args.name, args.old_hash, args.new_hash, args.output)


if __name__ == "__main__":
    main()
