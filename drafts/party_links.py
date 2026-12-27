"""Stable party references on disk, ordered rows for the existing model and UI."""

import re
from uuid import uuid4

from drafts.errors import DraftValidationError


def new_party_id():
    return uuid4().hex


def check_party_id(value, seen):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value) or value in seen:
        raise DraftValidationError("当事人标识缺失、格式无效或重复。")
    seen.add(value)


def _by_id(record, positions, ids, parties):
    row = dict(record)
    indices = row.pop(positions)
    if any(type(i) is not int or not 0 <= i < len(parties) for i in indices):
        raise DraftValidationError("当事人关联超出当前卡片范围，请重新核对。")
    row[ids] = [parties[i]["party_id"] for i in indices]
    return row


def encode_party_links(payload):
    """Encode the positional snapshot without changing the source or its nested rows."""
    result = dict(payload)
    plaintiffs = payload["parties"]["plaintiffs"]
    defendants = payload["parties"]["defendants"]
    for key in ("loan_guarantors", "rental_obligations"):
        rows = payload[key]
        if rows and len(rows) != len(defendants):
            raise DraftValidationError("保证人或租赁义务与被告卡片数量不符。")
        result[key] = [
            dict(row, defendant_id=defendants[i]["party_id"]) for i, row in enumerate(rows)
        ]
    result["preservation"] = _by_id(
        payload["preservation"], "target_defendant_indices", "target_defendant_ids", defendants,
    )
    result["statutory_representatives"] = [
        _by_id(rep, "plaintiff_indices", "plaintiff_ids", plaintiffs)
        for rep in payload["statutory_representatives"]
    ]
    return result


def _by_position(record, ids, positions, party_positions):
    if not isinstance(record, dict) or positions in record or not isinstance(record.get(ids), list):
        raise DraftValidationError("草稿中的当事人关联格式无效。")
    row = dict(record)
    refs = row.pop(ids)
    if len(refs) > len(party_positions) or any(
        not isinstance(ref, str) or ref not in party_positions for ref in refs
    ):
        raise DraftValidationError("草稿中的当事人关联不存在或身份不匹配。")
    # The schema validators also reject duplicates and check group cardinality.
    row[positions] = [party_positions[ref] for ref in refs]
    return row


def resolve_party_links(payload, parties):
    """Resolve v20 references against their own side only, never by name or proximity."""
    result = dict(payload)
    plaintiffs = {p["party_id"]: i for i, p in enumerate(parties["plaintiffs"])}
    defendants = {p["party_id"]: i for i, p in enumerate(parties["defendants"])}
    for key in ("loan_guarantors", "rental_obligations"):
        rows = payload[key]
        if not isinstance(rows, list) or (rows and len(rows) != len(defendants)):
            raise DraftValidationError("保证人或租赁义务必须与被告卡片逐一对应。")
        indexed = {}
        for record in rows:
            if not isinstance(record, dict):
                raise DraftValidationError("被告关联记录格式无效。")
            row = dict(record)
            ref = row.pop("defendant_id", None)
            if not isinstance(ref, str) or ref not in defendants or ref in indexed:
                raise DraftValidationError("被告关联缺失、重复或指向无效的当事人。")
            indexed[ref] = row
        result[key] = [indexed[ref] for ref in defendants] if rows else []
    result["preservation"] = _by_position(
        payload["preservation"], "target_defendant_ids", "target_defendant_indices", defendants,
    )
    reps = payload["statutory_representatives"]
    if not isinstance(reps, list) or len(reps) > 1:
        raise DraftValidationError("法定代理人列表格式或数量无效。")
    result["statutory_representatives"] = [
        _by_position(row, "plaintiff_ids", "plaintiff_indices", plaintiffs) for row in reps
    ]
    return result
