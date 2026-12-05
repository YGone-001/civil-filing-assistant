# File: drafts/profiles.py
# Purpose: Local DPAPI-encrypted reusable profiles (parties, agents, courts).
# Encoding: UTF-8
"""Local encrypted reusable profiles for frequent parties, agents, and courts.

Storage layout mirrors :mod:`drafts.storage` while keeping a distinct file
magic (``b"CFAPROFL"``) so a profile store and a case draft can never be
confused:

    offset 0   magic          8 bytes   b"CFAPROFL"
    offset 8   envelope ver.  1 byte    0x01
    offset 9   payload length 4 bytes   uint32, ciphertext byte count
    offset 13  ciphertext     N bytes   DPAPI blob of the UTF-8 JSON payload

Nothing in this package imports PySide6, reads a widget, accesses any network
service, or logs sensitive user content. Exception messages never embed party
names, ID numbers, addresses, phone numbers, or court names.
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import struct
import tempfile
import uuid

from drafts.errors import (
    DraftFileTooLargeError,
    DraftFormatError,
    DraftStorageError,
    DraftValidationError,
)
from drafts.schema import (
    _AGENT_KEYS,
    PARTY_KEYS,
    _reject_constant,
    _reject_duplicate_keys,
    _require_exact_keys,
    _require_mapping,
    _require_text,
    _validate_agent,
    _validate_party_record,
)
from drafts.windows_protection import get_default_protector

#: File extension and environment override for the local encrypted profile store.
PROFILE_EXTENSION = ".cfprofiles"
PROFILES_ENV_VAR = "CFA_PROFILES_PATH"
_DEFAULT_PROFILE_DIR = ".civil_filing_assistant"
_DEFAULT_PROFILE_FILENAME = f"profiles{PROFILE_EXTENSION}"

#: Outer encrypted envelope contract (distinct from ``CFADRAFT``).
PROFILE_MAGIC = b"CFAPROFL"
PROFILE_ENVELOPE_VERSION = 1
_PROFILE_HEADER = struct.Struct(">8sBI")
PROFILE_HEADER_SIZE = _PROFILE_HEADER.size  # 13

#: Hard size caps matching :mod:`drafts.storage`.
MAX_PROFILE_FILE_BYTES = 1 << 20  # 1 MiB
MAX_PROFILE_PLAINTEXT_BYTES = 512 << 10  # 512 KiB

#: Same-directory temporary file naming for atomic writes.
_TEMP_PREFIX = ".cfaprof-"
_TEMP_SUFFIX = ".tmp"

#: Inner JSON schema version and collection/field bounds.
PROFILE_SCHEMA_VERSION = 1
MAX_PARTY_PROFILES = 50
MAX_AGENT_PROFILES = 30
MAX_COURT_PROFILES = 50
PROFILE_ID_LIMIT = 64
PROFILE_LABEL_LIMIT = 80
COURT_NAME_LIMIT = 200

_TOP_LEVEL_KEYS = ("schema_version", "parties", "agents", "courts")
_NAMED_PROFILE_KEYS = ("id", "label", "record")
_COURT_PROFILE_KEYS = ("id", "name")

__all__ = [
    "COURT_NAME_LIMIT",
    "MAX_AGENT_PROFILES",
    "MAX_COURT_PROFILES",
    "MAX_PARTY_PROFILES",
    "MAX_PROFILE_FILE_BYTES",
    "MAX_PROFILE_PLAINTEXT_BYTES",
    "PROFILES_ENV_VAR",
    "PROFILE_ENVELOPE_VERSION",
    "PROFILE_EXTENSION",
    "PROFILE_HEADER_SIZE",
    "PROFILE_ID_LIMIT",
    "PROFILE_LABEL_LIMIT",
    "PROFILE_MAGIC",
    "PROFILE_SCHEMA_VERSION",
    "ProfileStore",
    "add_agent_profile",
    "add_court_profile",
    "add_party_profile",
    "build_profile_envelope",
    "default_profiles_path",
    "delete_all_profiles",
    "load_profiles",
    "make_profile_id",
    "parse_profile_envelope",
    "profiles_from_json_bytes",
    "profiles_to_json_bytes",
    "remove_profile",
    "save_profiles",
    "validate_profiles",
]


def default_profiles_path() -> Path:
    """Return the local profile store path, respecting ``CFA_PROFILES_PATH``."""
    override = os.environ.get(PROFILES_ENV_VAR, "").strip()
    if override:
        return Path(override)
    return Path.home() / _DEFAULT_PROFILE_DIR / _DEFAULT_PROFILE_FILENAME


def make_profile_id() -> str:
    """Return an opaque, collision-free profile identifier."""
    return uuid.uuid4().hex


@dataclass(frozen=True)
class ProfileStore:
    """Validated collection of reusable local profiles."""

    parties: tuple = ()
    agents: tuple = ()
    courts: tuple = ()
    schema_version: int = PROFILE_SCHEMA_VERSION

    @classmethod
    def empty(cls) -> "ProfileStore":
        """Return an empty validated store."""
        return cls(parties=(), agents=(), courts=(), schema_version=PROFILE_SCHEMA_VERSION)

    def is_empty(self) -> bool:
        """Return whether all three profile categories are empty."""
        return not (self.parties or self.agents or self.courts)

    def total_count(self) -> int:
        """Return the total number of saved entries across categories."""
        return len(self.parties) + len(self.agents) + len(self.courts)

    def to_payload(self) -> dict:
        """Return a fresh, schema-ordered dict representation."""
        return {
            "schema_version": self.schema_version,
            "parties": [
                {
                    "id": item["id"],
                    "label": item["label"],
                    "record": dict(item["record"]),
                }
                for item in self.parties
            ],
            "agents": [
                {
                    "id": item["id"],
                    "label": item["label"],
                    "record": dict(item["record"]),
                }
                for item in self.agents
            ],
            "courts": [
                {
                    "id": item["id"],
                    "name": item["name"],
                }
                for item in self.courts
            ],
        }


def _require_nonempty_id(value, label, seen_ids):
    text = _require_text(value, label, PROFILE_ID_LIMIT).strip()
    if not text:
        raise DraftValidationError(f"{label} 不能为空。")
    if text in seen_ids:
        raise DraftValidationError("常用档案中存在重复的条目编号。")
    seen_ids.add(text)
    return text


def _require_trimmed_text(value, label, limit):
    text = _require_text(value, label, limit).strip()
    if not text:
        raise DraftValidationError(f"{label} 不能为空。")
    return text


def _validate_named_entries(rows, category_label, max_count, validate_record):
    if not isinstance(rows, list):
        raise DraftValidationError(f"{category_label} 必须是数组。")
    if len(rows) > max_count:
        raise DraftValidationError(f"{category_label} 数量超出上限（最多 {max_count} 条）。")

    seen_ids = set()
    validated = []
    for index, row in enumerate(rows):
        label = f"{category_label}[{index}]"
        mapping = _require_mapping(row, label)
        _require_exact_keys(mapping, _NAMED_PROFILE_KEYS, label)
        entry_id = _require_nonempty_id(mapping["id"], f"{label}.id", seen_ids)
        entry_label = _require_trimmed_text(
            mapping["label"], f"{label}.label", PROFILE_LABEL_LIMIT
        )
        record = validate_record(mapping["record"], f"{label}.record")
        validated.append({"id": entry_id, "label": entry_label, "record": record})
    return tuple(validated)


def _validate_party_profile_record(record, label):
    validated = _validate_party_record(record, label)
    if not validated["name"].strip():
        raise DraftValidationError(f"{label}.name 不能为空。")
    return validated


def _validate_agent_profile_record(record, label):
    if record is None:
        raise DraftValidationError(f"{label} 不能为空。")
    validated = _validate_agent(record)
    if not validated["name"].strip():
        raise DraftValidationError(f"{label}.name 不能为空。")
    return validated


def _validate_court_entries(rows):
    if not isinstance(rows, list):
        raise DraftValidationError("courts 必须是数组。")
    if len(rows) > MAX_COURT_PROFILES:
        raise DraftValidationError(
            f"常用法院数量超出上限（最多 {MAX_COURT_PROFILES} 条）。"
        )

    seen_ids = set()
    validated = []
    for index, row in enumerate(rows):
        label = f"courts[{index}]"
        mapping = _require_mapping(row, label)
        _require_exact_keys(mapping, _COURT_PROFILE_KEYS, label)
        entry_id = _require_nonempty_id(mapping["id"], f"{label}.id", seen_ids)
        name = _require_trimmed_text(mapping["name"], f"{label}.name", COURT_NAME_LIMIT)
        validated.append({"id": entry_id, "name": name})
    return tuple(validated)


def validate_profiles(payload) -> ProfileStore:
    """Validate an untrusted profile-store mapping and return a :class:`ProfileStore`."""
    mapping = _require_mapping(payload, "常用档案")
    _require_exact_keys(mapping, _TOP_LEVEL_KEYS, "常用档案")

    version = mapping["schema_version"]
    if isinstance(version, bool) or not isinstance(version, int):
        raise DraftValidationError("常用档案 schema_version 必须是整数。")
    if version != PROFILE_SCHEMA_VERSION:
        raise DraftValidationError(
            f"常用档案版本不受支持（文件版本 {version}，当前支持 {PROFILE_SCHEMA_VERSION}）。"
        )

    parties = _validate_named_entries(
        mapping["parties"],
        "parties",
        MAX_PARTY_PROFILES,
        _validate_party_profile_record,
    )
    agents = _validate_named_entries(
        mapping["agents"],
        "agents",
        MAX_AGENT_PROFILES,
        _validate_agent_profile_record,
    )
    courts = _validate_court_entries(mapping["courts"])
    return ProfileStore(
        parties=parties,
        agents=agents,
        courts=courts,
        schema_version=version,
    )


def _normalize_party_input(record) -> dict:
    mapping = _require_mapping(record, "当事人档案")
    normalized = {}
    for key in PARTY_KEYS:
        if key not in mapping:
            raise DraftValidationError("当事人档案缺少必要字段。")
        value = mapping[key]
        if key == "is_company":
            normalized[key] = bool(value)
        else:
            normalized[key] = "" if value is None else str(value)
    return _validate_party_profile_record(normalized, "当事人档案")


def _normalize_agent_input(record) -> dict:
    mapping = _require_mapping(record, "委托代理人档案")
    normalized = {}
    for key in _AGENT_KEYS:
        if key not in mapping:
            raise DraftValidationError("委托代理人档案缺少必要字段。")
        value = mapping[key]
        normalized[key] = "" if value is None else str(value)
    return _validate_agent_profile_record(normalized, "委托代理人档案")


def add_party_profile(store: ProfileStore, record: dict, label: str = "") -> ProfileStore:
    """Return a new :class:`ProfileStore` with a validated party profile appended."""
    if len(store.parties) >= MAX_PARTY_PROFILES:
        raise DraftValidationError(f"常用当事人数量已达到上限（最多 {MAX_PARTY_PROFILES} 条）。")
    validated_record = _normalize_party_input(record)
    chosen_label = (label or "").strip() or validated_record["name"].strip()[:PROFILE_LABEL_LIMIT]
    chosen_label = _require_trimmed_text(chosen_label, "档案名称", PROFILE_LABEL_LIMIT)
    new_entry = {
        "id": make_profile_id(),
        "label": chosen_label,
        "record": validated_record,
    }
    payload = store.to_payload()
    payload["parties"].append(new_entry)
    return validate_profiles(payload)


def add_agent_profile(store: ProfileStore, record: dict, label: str = "") -> ProfileStore:
    """Return a new :class:`ProfileStore` with a validated agent profile appended."""
    if len(store.agents) >= MAX_AGENT_PROFILES:
        raise DraftValidationError(
            f"常用委托代理人数量已达到上限（最多 {MAX_AGENT_PROFILES} 条）。"
        )
    validated_record = _normalize_agent_input(record)
    chosen_label = (label or "").strip() or validated_record["name"].strip()[:PROFILE_LABEL_LIMIT]
    chosen_label = _require_trimmed_text(chosen_label, "档案名称", PROFILE_LABEL_LIMIT)
    new_entry = {
        "id": make_profile_id(),
        "label": chosen_label,
        "record": validated_record,
    }
    payload = store.to_payload()
    payload["agents"].append(new_entry)
    return validate_profiles(payload)


def add_court_profile(store: ProfileStore, name: str) -> ProfileStore:
    """Return a new :class:`ProfileStore` with a validated court entry appended."""
    if len(store.courts) >= MAX_COURT_PROFILES:
        raise DraftValidationError(f"常用法院数量已达到上限（最多 {MAX_COURT_PROFILES} 条）。")
    cleaned = _require_trimmed_text(name, "常用法院名称", COURT_NAME_LIMIT)
    if any(existing["name"] == cleaned for existing in store.courts):
        raise DraftValidationError("该法院名称已在常用法院列表中。")
    payload = store.to_payload()
    payload["courts"].append({"id": make_profile_id(), "name": cleaned})
    return validate_profiles(payload)


def remove_profile(store: ProfileStore, category: str, profile_id: str) -> ProfileStore:
    """Return a new :class:`ProfileStore` with *profile_id* removed from *category*."""
    if category not in ("parties", "agents", "courts"):
        raise DraftValidationError("未知的常用档案分类。")
    payload = store.to_payload()
    payload[category] = [item for item in payload[category] if item["id"] != profile_id]
    return validate_profiles(payload)


# --------------------------------------------------------------------------- #
# JSON codec
# --------------------------------------------------------------------------- #


def profiles_to_json_bytes(store: ProfileStore) -> bytes:
    """Validate and serialize *store* deterministically to UTF-8 JSON bytes."""
    validated = validate_profiles(store.to_payload())
    text = json.dumps(
        validated.to_payload(),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_PROFILE_PLAINTEXT_BYTES:
        raise DraftFileTooLargeError("常用档案内容超出允许的体积上限。")
    return encoded


def _parse_json_strict(raw: bytes):
    raw_bytes = bytes(raw)
    if len(raw_bytes) > MAX_PROFILE_PLAINTEXT_BYTES:
        raise DraftFileTooLargeError("常用档案内容超出允许的体积上限。")
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise DraftValidationError("常用档案编码不是有效的 UTF-8。")
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except DraftValidationError:
        raise
    except (ValueError, RecursionError):
        raise DraftValidationError("常用档案内容不是有效的 JSON 文档。")


def profiles_from_json_bytes(raw: bytes) -> ProfileStore:
    """Parse, validate and return a :class:`ProfileStore` from UTF-8 JSON bytes."""
    return validate_profiles(_parse_json_strict(raw))


# --------------------------------------------------------------------------- #
# Encrypted envelope & atomic file I/O
# --------------------------------------------------------------------------- #


def build_profile_envelope(ciphertext: bytes) -> bytes:
    """Wrap *ciphertext* in the versioned profile envelope."""
    body = bytes(ciphertext)
    if not body:
        raise DraftFormatError("常用档案密文为空，未写入文件。")
    if len(body) > MAX_PROFILE_FILE_BYTES - PROFILE_HEADER_SIZE:
        raise DraftFileTooLargeError("加密后的常用档案内容超出文件大小上限。")
    return _PROFILE_HEADER.pack(PROFILE_MAGIC, PROFILE_ENVELOPE_VERSION, len(body)) + body


def parse_profile_envelope(raw: bytes) -> bytes:
    """Return the ciphertext of *raw*, rejecting anything malformed."""
    data = bytes(raw)
    if len(data) < PROFILE_HEADER_SIZE:
        raise DraftFormatError("常用档案文件不完整（文件头被截断）。")
    magic, version, length = _PROFILE_HEADER.unpack(data[:PROFILE_HEADER_SIZE])
    if magic != PROFILE_MAGIC:
        raise DraftFormatError("该文件不是本工具保存的常用档案文件。")
    if version != PROFILE_ENVELOPE_VERSION:
        raise DraftFormatError(
            f"常用档案文件版本不受支持（文件版本 {version}，当前支持 {PROFILE_ENVELOPE_VERSION}）。"
        )
    if length == 0:
        raise DraftFormatError("常用档案文件不完整（缺少加密内容）。")
    if len(data) != PROFILE_HEADER_SIZE + length:
        raise DraftFormatError("常用档案文件长度与文件头记录不一致，可能已被截断或修改。")
    return data[PROFILE_HEADER_SIZE:]


def _atomic_write_profiles(path: Path, data: bytes) -> None:
    target = Path(path)
    directory = target.parent
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise DraftStorageError("无法创建常用档案保存目录，请检查目录权限。")

    try:
        handle_fd, temp_path = tempfile.mkstemp(
            prefix=_TEMP_PREFIX, suffix=_TEMP_SUFFIX, dir=str(directory)
        )
    except OSError:
        raise DraftStorageError("无法在目标目录创建常用档案临时文件，请检查目录权限。")

    try:
        with os.fdopen(handle_fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, target)
        temp_path = None
    except OSError:
        raise DraftStorageError("写入常用档案失败，原有档案未被修改。")
    finally:
        if temp_path is not None:
            try:
                os.remove(temp_path)
            except OSError:
                pass


def save_profiles(store: ProfileStore, path=None, protector=None) -> Path:
    """Validate, DPAPI-encrypt, and atomically write *store* to *path*."""
    target = Path(path) if path is not None else default_profiles_path()
    plaintext = profiles_to_json_bytes(store)
    active = protector or get_default_protector()
    ciphertext = active.protect(plaintext)
    _atomic_write_profiles(target, build_profile_envelope(ciphertext))
    return target


def load_profiles(path=None, protector=None) -> ProfileStore:
    """Read, decrypt and validate the profile store at *path* (empty if missing)."""
    target = Path(path) if path is not None else default_profiles_path()
    if not target.exists():
        return ProfileStore.empty()

    try:
        with open(target, "rb") as handle:
            raw = handle.read(MAX_PROFILE_FILE_BYTES + 1)
    except FileNotFoundError:
        return ProfileStore.empty()
    except OSError:
        raise DraftStorageError("无法读取常用档案文件，请检查文件权限。")

    if not raw:
        raise DraftFormatError("常用档案文件为空。")
    if len(raw) > MAX_PROFILE_FILE_BYTES:
        raise DraftFileTooLargeError("常用档案文件超出支持的大小上限。")

    ciphertext = parse_profile_envelope(raw)
    active = protector or get_default_protector()
    plaintext = active.unprotect(ciphertext)
    if len(plaintext) > MAX_PROFILE_PLAINTEXT_BYTES:
        raise DraftFileTooLargeError("常用档案内容超出支持的大小上限。")
    return profiles_from_json_bytes(plaintext)


def delete_all_profiles(path=None) -> bool:
    """Delete the local profile store file at *path*.

    Returns ``True`` if a file existed and was deleted, ``False`` if no file
    was present. Raises :class:`DraftStorageError` if removal fails.
    """
    target = Path(path) if path is not None else default_profiles_path()
    if not target.exists():
        return False
    try:
        target.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        raise DraftStorageError("删除常用档案文件失败，请检查文件权限或是否被其他程序占用。")
