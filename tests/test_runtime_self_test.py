# File: tests/test_runtime_self_test.py
# Purpose: Packaged self-test coverage for draft storage and labour states.
# Encoding: UTF-8

import json


def test_packaged_self_test_covers_draft_and_labour_states(qapp, tmp_path):
    from utils.runtime_self_test import run_packaged_self_test

    result_path = tmp_path / "result.json"
    assert run_packaged_self_test(str(result_path)) == 0

    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert result["ok"] is True
    assert result["draft"] == {
        "ok": True,
        "remaining_principal": "35000",
        "repayment_rows": 2,
    }
    assert result["labour"]["ok"] is True
    assert result["labour"]["state_count"] == 9
    assert len(result["labour"]["states"]) == 9
    from drafts import SCHEMA_VERSION
    assert result["child_support"] == {
        "ok": True,
        "schema_version": SCHEMA_VERSION,
        "payment_rows": 2,
        "statutory_rep_confirmed": True,
        "route_to_evidence_ok": True,
    }
