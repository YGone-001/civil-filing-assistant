# File: models/divorce.py
# Purpose: Divorce, custody, and property-division dispute case model.
# Encoding: UTF-8
"""Divorce dispute model (:class:`DivorceCaseModel`)."""

from models.base import CaseTemplate


class DivorceCaseModel(CaseTemplate):
    def __init__(self):
        super().__init__()
        self.case_type_name = "离婚析产/抚养费纠纷"

        self.marriage_date = ""
        self.child_name = ""
        self.child_birthday = ""
        self.custody_preference = ""
        self.support_monthly = ""
        self.divorce_reason = ""
        self.separation_start_date = ""
        self.asset_description = ""

    def _custody_phrase(self):
        """Return the custodian wording without a leading "由" or trailing "抚养"."""
        phrase = (self.custody_preference or "").strip().rstrip("。；;，,")
        if phrase.startswith("由"):
            phrase = phrase[1:]
        for suffix in ("直接抚养", "抚养"):
            if phrase.endswith(suffix):
                phrase = phrase[: -len(suffix)]
                break
        return phrase.strip()

    def _custodian(self):
        """Return "原告" / "被告" when the custodian is unambiguous, else ``""``."""
        phrase = self._custody_phrase()
        for role in ("原告", "被告"):
            if phrase == role:
                return role
        return ""

    def requests_support_from_defendant(self):
        """The plaintiff's offer to pay is not a claim against the defendant."""
        return bool(self.child_name.strip() and self.support_monthly.strip() and self._custodian() != "被告")

    def render_claims(self):
        claims = []

        # The core divorce request must always be present in an actual
        # divorce complaint.
        claims.append("判令原告与被告离婚；")

        child = self.child_name.strip()
        support = self.support_monthly.strip()
        has_custody = bool(child and self._custody_phrase())

        # When the defendant raises the child, the support amount is what the
        # plaintiff offers to pay; it must never be claimed against the
        # defendant who would be raising the child.
        if has_custody and self._custodian() == "被告" and support:
            claims.append(
                f"判令婚生子女{child}由被告抚养，原告按月支付抚养费人民币{support}元，"
                f"至子女年满18周岁止；"
            )
        else:
            if has_custody:
                claims.append(f"判令婚生子女{child}由{self._custody_phrase()}抚养；")

            # A child-support claim requires an identified child: an amount
            # entered without a child identity is not a supportable claim and
            # must not be turned into one.
            if self.requests_support_from_defendant():
                claims.append(f"判令被告按月支付抚养费人民币{support}元，至子女年满18周岁止；")

        if self.asset_description.strip():
            claims.append(f"判令依法分割夫妻共同财产：{self.asset_description}；")

        claims.append("本案诉讼费由被告承担。")
        return claims

    def render_facts(self):
        fact_str = f"原告与被告于{self.marriage_date}登记结婚。"

        if self.child_name.strip():
            birthday = f"于{self.child_birthday}" if self.child_birthday.strip() else ""
            fact_str += f"婚后{birthday}生育子女，取名{self.child_name}。"

        if self.separation_start_date.strip():
            fact_str += f"双方自{self.separation_start_date}起分居至今。"

        if self.divorce_reason.strip():
            fact_str += f"原告主张的离婚原因：{self.divorce_reason.strip().rstrip('。')}。"

        # When no divorce reason is supplied, no marital-dissension fact (such
        # as "生活琐事产生矛盾") is invented; the reason is simply omitted and
        # the appellant's legal conclusion is stated separately below.

        fact_str += "原告认为，双方感情确已破裂，已无和好可能。"

        child = self.child_name.strip()
        support = self.support_monthly.strip()
        if child and self._custody_phrase():
            custody = self._custody_phrase()
            fact_str += f"关于子女抚养：原告认为由{custody}抚养更有利于子女健康成长。"
            if support:
                if self._custodian() == "被告":
                    fact_str += f"原告愿按月支付抚养费{support}元。"
                else:
                    fact_str += f"被告应按月支付抚养费{support}元。"
        elif child and support:
            fact_str += f"关于子女抚养：被告应按月支付抚养费{support}元。"
        # A support amount without an identified child produces no child-support
        # assertion (the wizard blocks that incomplete combination).

        # Property-division facts depend on the property input, not on support.
        if self.asset_description.strip():
            fact_str += f"关于夫妻共同财产：双方共有财产包括{self.asset_description}，请求依法分割。"

        if self.child_name.strip():
            fact_str += "综上，为维护原告及子女合法权益，特提起诉讼。"
        else:
            fact_str += "综上，为维护原告合法权益，特提起诉讼。"
        return fact_str
