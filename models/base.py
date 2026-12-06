# File: models/base.py
# Purpose: Shared party, representative, evidence, and base case-template models.
# Encoding: UTF-8
"""Shared party/agent/evidence structures and :class:`CaseTemplate` base class."""


class PartyInfo:
    def __init__(self, name="", id_number="", address="", phone="", is_company=False,
                 legal_representative="", credit_code="", gender="", birth_date="",
                 ethnicity="", occupation="", service_address_source="unconfirmed",
                 *, id_type="", workplace="", position="", habitual_residence="",
                 registered_address="", organization_type=""):
        self.name = name
        self.id_number = id_number
        self.address = address
        self.phone = phone
        self.is_company = is_company
        self.legal_representative = legal_representative
        self.credit_code = credit_code
        # Natural-person detail fields. ``ethnicity`` holds the resolved value
        # (the "其他" free-text choice is resolved upstream by the presenter);
        # the raw combo selection lives only in the UI and the draft payload.
        self.gender = gender
        self.birth_date = birth_date
        self.ethnicity = ethnicity
        self.occupation = occupation
        self.service_address_source = service_address_source
        self.id_type = id_type
        self.workplace = workplace
        self.position = position
        self.habitual_residence = habitual_residence
        self.registered_address = registered_address
        self.organization_type = organization_type


class AgentInfo:
    """Case-level optional litigation agent standing on the plaintiff's side."""

    def __init__(self, name="", type="", org="", phone="", authority=""):
        self.name = name
        self.type = type
        self.org = org
        self.phone = phone
        self.authority = authority


class StatutoryRepresentativeInfo:
    """Statutory representative bound to one or more minor plaintiffs (Civil Procedure Law Art. 60)."""

    def __init__(
        self,
        plaintiff_index=None,
        name="",
        gender="",
        birth_date="",
        ethnicity="",
        relation="",
        qualification_basis="",
        id_type="",
        id_number="",
        phone="",
        address="",
        service_address_source="unconfirmed",
        confirmed=False,
        *,
        plaintiff_indices=None,
    ):
        if plaintiff_indices is not None:
            normalized = tuple(dict.fromkeys(int(i) for i in plaintiff_indices))
        elif plaintiff_index is not None:
            normalized = (int(plaintiff_index),)
        else:
            normalized = (0,)
        self.plaintiff_indices = normalized or (0,)
        self.name = name
        self.gender = gender
        self.birth_date = birth_date
        self.ethnicity = ethnicity
        self.relation = relation
        self.qualification_basis = qualification_basis
        self.id_type = id_type
        self.id_number = id_number
        self.phone = phone
        self.address = address
        self.service_address_source = service_address_source
        self.confirmed = confirmed

    @property
    def plaintiff_index(self):
        return self.plaintiff_indices[0] if self.plaintiff_indices else 0


class PartyManager:
    def __init__(self):
        self.plaintiffs = []  # List of PartyInfo
        self.defendants = []  # List of PartyInfo
        self.third_parties = []  # List of PartyInfo

    def add_party(self, party_type, data):
        """
        party_type: 0 for plaintiff, 1 for defendant, 2 for third party
        data: PartyInfo instance
        """
        if party_type == 0:
            self.plaintiffs.append(data)
        elif party_type == 2:
            self.third_parties.append(data)
        else:
            self.defendants.append(data)


class EvidenceItem:
    def __init__(self, name="", target="", note=""):
        self.name = name
        self.target = target
        self.note = note


class CaseTemplate:
    """Base class for all case types."""
    #: The final claim shared by every current case model. User-supplied
    #: claims are inserted before it so it stays last, as court templates
    #: conventionally place the litigation-cost request at the end.
    LITIGATION_COST_CLAIM = "本案诉讼费由被告承担。"
    LITIGATION_COST_CLAIMS = (LITIGATION_COST_CLAIM, "本案诉讼费由被告方承担。")

    def __init__(self):
        self.case_type_name = "未命名案由"
        self.party_manager = PartyManager()
        self.agent = None  # Optional[AgentInfo]
        self.statutory_representatives = []  # List[StatutoryRepresentativeInfo]
        self.court_name = ""
        self.evidences = []  # List of EvidenceItem
        # User-supplied additions. They never replace the generated content;
        # the document writers append them with an explicit label.
        self.extra_claims = []
        self.extra_facts = ""
        self.preservation = None

    def render_claims(self):
        """Return a list of string claims."""
        return []

    def render_facts(self):
        """Return a formatted string of facts and reasons."""
        return ""

    def _normalized_extra_claims(self):
        raw_claims = self.extra_claims
        if isinstance(raw_claims, str):
            raw_claims = raw_claims.splitlines()
        normalized = []
        for raw in raw_claims or []:
            text = str(raw or "").strip().rstrip("；;。")
            if text:
                normalized.append(f"{text}；")
        return normalized

    def all_claims(self):
        """Return generated claims with user-supplied additions.

        Additions are inserted before the final litigation-cost claim; an
        empty addition list leaves the generated claims untouched.
        """
        claims = list(self.render_claims())
        extras = self._normalized_extra_claims()
        if not extras:
            return claims
        if claims and claims[-1] in self.LITIGATION_COST_CLAIMS:
            return claims[:-1] + extras + [claims[-1]]
        return claims + extras

    def all_facts(self):
        """Return generated facts plus the optional user-supplied note."""
        facts = (self.render_facts() or "").strip()
        extra = (self.extra_facts or "").strip()
        if not extra:
            return facts
        if not facts:
            return f"补充说明：{extra}"
        return f"{facts}\n\n补充说明：{extra}"
