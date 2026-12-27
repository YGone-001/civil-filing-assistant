"""Translate authoritative final gate outcomes into actionable review guidance."""
from dataclasses import dataclass

from models.labor import LaborCaseModel


@dataclass(frozen=True)
class ReviewItem:
    target: str
    message: str
    action: str
    blocking: bool = False
    focus_key: str = ""


def _notice_item(notice):
    actions = {
        "case": "重选案由", "party": "核对当事人", "party_plaintiff": "核对原告",
        "claim": "返回案情", "property": "检查计费" if notice.blocking else "核对总额",
        "disable": "定位选项", "targets": "选择对象", "configure": "检查配置",
        "evidence": "检查证据",
    }
    return ReviewItem(notice.target, notice.message, actions[notice.target], notice.blocking, notice.focus_key)


def export_review_items(model, *, pending_count, case_assessment, preservation_assessment):
    """List the first known case gate and independently assessed preservation gate.

    A non-blocking notice is never upgraded into a gate. Unexamined downstream
    failures are not enumerated; final generation still validates fresh input.
    """
    items = [_notice_item(notice) for notice in (case_assessment, preservation_assessment) if notice is not None]
    if (isinstance(model, LaborCaseModel) and (model.unpaid_months or "").strip()
            and model.unpaid_estimate() is None):
        items.append(ReviewItem(
            "wages", "欠薪期间无法可靠计算，初稿中的欠薪金额需手工填写。", "核对期间",
        ))
    if pending_count:
        items.append(ReviewItem(
            "evidence", f"{pending_count} 项证据待确认，未确认的条目不会写入清单。", "查看证据",
        ))
    return sorted(items, key=lambda item: not item.blocking)
