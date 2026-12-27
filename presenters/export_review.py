"""Translate existing case checks into actionable export-page guidance."""

from dataclasses import dataclass

from models.labor import LaborCaseModel
from models.property import PropertyCaseModel


@dataclass(frozen=True)
class ReviewItem:
    target: str
    message: str
    action: str
    blocking: bool = False


def export_review_items(model, *, pending_count, preservation_enabled, arbitration, eligibility):
    """Summarize a single preview snapshot. Final export still validates fresh input."""
    items = []
    if preservation_enabled:
        if arbitration:
            items.append(ReviewItem(
                "disable", "仲裁前请取消财产保全选项。", "定位选项", True,
            ))
        elif eligibility is None:
            items.append(ReviewItem(
                "configure", "暂时无法核对保全信息。", "检查配置", True,
            ))
        elif not eligibility.eligible:
            if eligibility.needs_target_selection:
                items.append(ReviewItem("targets", "请重新选择被保全人。", "选择对象", True))
            else:
                items.append(ReviewItem("configure", eligibility.reason, "检查配置", True))

    if isinstance(model, PropertyCaseModel):
        review = model.review_claim()
        if review.issue:
            items.append(ReviewItem("property", review.issue, "检查计费", True))
        elif review.mismatch:
            items.append(ReviewItem(
                "property", "物业费自填金额与估算相差超过 1%，初稿采用自填金额。", "核对总额",
            ))
    if (isinstance(model, LaborCaseModel) and (model.unpaid_months or "").strip()
            and model.unpaid_estimate() is None):
        items.append(ReviewItem(
            "wages", "欠薪期间无法可靠计算，初稿中的欠薪金额需手工填写。", "核对期间",
        ))
    if pending_count:
        items.append(ReviewItem(
            "evidence", f"{pending_count} 条建议证据待确认，未确认的条目不会写入清单。", "查看证据",
        ))
    return sorted(items, key=lambda item: not item.blocking)
