# File: tests/test_evidence_export_utils.py
# Purpose: Tests for filename safety, docx verification, and evidence lists.
# Encoding: UTF-8

import zipfile

import pytest

from utils.batch_manager import BatchExportManager
from utils.evidence_library import EvidenceLibrary


@pytest.mark.parametrize(
    "raw,expected",
    [
        ('a/b\\c:d*e?f"g<h>i|j', "a_b_c_d_e_f_g_h_i_j"),
        ("带\n换行\t制表", "带_换行_制表"),
        ("trailing...", "trailing"),
        ("  spaces  ", "spaces"),
        ("", "Unknown"),
        ("   ", "Unknown"),
        ("...", "Unknown"),
        ("虚构单位\x01甲", "虚构单位_甲"),
        ("CON.测试", "_CON.测试"),
        ("示" * 79 + ".乙", "示" * 79),
    ],
)
def test_sanitize_component(raw, expected):
    assert BatchExportManager._sanitize_component(raw) == expected


def test_sanitize_component_truncates_to_80():
    assert len(BatchExportManager._sanitize_component("x" * 200)) == 80


def test_unique_path_avoids_overwrite(tmp_path):
    original = tmp_path / "complaint.docx"
    original.write_text("existing", encoding="utf-8")

    candidate = BatchExportManager._unique_path(str(tmp_path), "complaint.docx")
    assert candidate != str(original)
    assert candidate.endswith("complaint_1.docx")


def test_verify_docx_rejects_missing_file(tmp_path):
    with pytest.raises(IOError):
        BatchExportManager._verify_docx(str(tmp_path / "missing.docx"))


def test_verify_docx_rejects_non_zip(tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_text("not a zip", encoding="utf-8")
    with pytest.raises(IOError):
        BatchExportManager._verify_docx(str(bad))


def test_verify_docx_rejects_zip_without_document_xml(tmp_path):
    bad = tmp_path / "empty.docx"
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("hello.txt", "nothing useful")
    with pytest.raises(IOError):
        BatchExportManager._verify_docx(str(bad))


@pytest.mark.parametrize(
    "case_type", ["loan", "contract", "property", "labor", "divorce", "rental"]
)
def test_evidence_library_returns_pairs(case_type):
    items = EvidenceLibrary.get_default_evidence(case_type)
    assert len(items) >= 1
    assert all(isinstance(pair, tuple) and len(pair) == 2 for pair in items)
    assert all(pair[0].strip() for pair in items)


def test_evidence_library_unknown_case_type_is_empty_or_safe():
    items = EvidenceLibrary.get_default_evidence("does-not-exist")
    assert isinstance(items, list)


def test_evidence_library_contract_includes_acceptance_and_quality_suggestion():
    items = EvidenceLibrary.get_default_evidence("contract")
    names = [name for name, _ in items]
    assert "验收单/质量异议沟通记录（如有）" in names


def test_evidence_library_divorce_child_support_receipts_is_opt_in():
    base_names = [name for name, _ in EvidenceLibrary.get_default_evidence("divorce")]
    assert "子女抚养实际支出票据（教育、医疗、生活等，如有）" not in base_names

    with_support = [
        name
        for name, _ in EvidenceLibrary.get_default_evidence(
            "divorce", include_child_support=True
        )
    ]
    assert "子女抚养实际支出票据（教育、医疗、生活等，如有）" in with_support


@pytest.mark.parametrize("case_type", ["loan", "contract", "property", "rental"])
def test_linked_evidence_candidates_trigger_for_quick_lawyer_fee_claim(case_type):
    claim = "判令被告支付原告律师费人民币5000.00元（依据：双方合同约定）；"
    candidates = EvidenceLibrary.get_linked_evidence_candidates(case_type, claim)
    assert len(candidates) == 1
    assert candidates[0][0] == "委托代理合同、律师费发票及付款凭证"


@pytest.mark.parametrize(
    "case_type,claims",
    [
        ("loan", "需要请律师"),
        ("contract", "律师费"),
        ("property", "律师费"),
        ("rental", "律师费"),
        ("loan", "暂不主张律师费"),
        ("contract", "不要求被告承担律师费"),
        ("property", "暂不主张律师费"),
        ("rental", "暂不主张律师费"),
        ("labor", "判令被告支付原告律师费人民币5000.00元（依据：法律规定）；"),
        ("divorce", "判令被告支付原告律师费人民币5000.00元（依据：协议约定）；"),
    ],
)
def test_linked_evidence_candidates_ignore_keywords_negatives_and_other_cases(
    case_type, claims
):
    assert EvidenceLibrary.get_linked_evidence_candidates(case_type, claims) == []
