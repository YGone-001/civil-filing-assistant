# File: utils/security_check.py
# Purpose: Best-effort in-process cleanup of sensitive case fields
# Encoding: UTF-8

class SecurityGuard:
    @staticmethod
    def wipe_memory(model):
        """Best-effort overwrite of sensitive model strings in this process.

        Python strings are immutable and may be interned or copied, so this
        does NOT guarantee that the original values are irreversibly erased
        from memory. It only shortens the time the current model object keeps
        the original strings, and it does not touch files already written to
        disk.
        """
        if not model:
            return

        def mask(record, fields):
            for key in fields:
                value = getattr(record, key, None)
                if isinstance(value, str):
                    setattr(record, key, "X" * len(value))

        if hasattr(model, 'party_manager'):
            from models.case_model import OPTIONAL_PARTY_FIELDS

            for group in ("plaintiffs", "defendants", "third_parties"):
                for party in getattr(model.party_manager, group, ()):
                    mask(party, (
                        "name", "id_number", "address", "phone", "legal_representative",
                        "credit_code", "gender", "birth_date", "ethnicity", "occupation",
                        *OPTIONAL_PARTY_FIELDS,
                    ))
        mask(getattr(model, "agent", None), ("name", "type", "org", "phone", "authority"))
        for rep in getattr(model, "statutory_representatives", ()) or ():
            mask(
                rep,
                (
                    "name", "gender", "birth_date", "ethnicity", "relation",
                    "qualification_basis", "id_type", "id_number", "phone", "address",
                ),
            )
        for row in getattr(model, "support_payments", ()) or ():
            if isinstance(row, dict):
                for key, val in list(row.items()):
                    if isinstance(val, str):
                        row[key] = "X" * len(val) if val else ""

        preservation = getattr(model, "preservation", None)
        if preservation is not None:
            mask(
                preservation,
                (
                    "amount",
                    "exceed_explanation",
                    "guarantee_provider",
                    "guarantee_detail",
                    "network_inquiry_reason",
                    "urgency_facts",
                ),
            )
            clues = getattr(preservation, "clues", None)
            if isinstance(clues, list):
                for row in clues:
                    if isinstance(row, dict):
                        for key, val in list(row.items()):
                            if isinstance(val, str):
                                row[key] = "X" * len(val) if val else ""
                clues.clear()
            indices = getattr(preservation, "target_defendant_indices", None)
            if isinstance(indices, list):
                indices.clear()
            if hasattr(preservation, "guarantee_mode"):
                preservation.guarantee_mode = None
            if hasattr(preservation, "clues_mode"):
                preservation.clues_mode = None
            if hasattr(preservation, "enabled"):
                preservation.enabled = False
            if hasattr(preservation, "error_liability_acknowledged"):
                preservation.error_liability_acknowledged = False
            if hasattr(preservation, "manual_claim_confirmed"):
                preservation.manual_claim_confirmed = False

        # Wipe case fields driven by the single field/flag registry.
        from models.field_registry import WIPE_MODEL_ATTRS, ZERO_WIPE_ATTRS

        for attr in WIPE_MODEL_ATTRS:
            if not hasattr(model, attr):
                continue
            if attr in ZERO_WIPE_ATTRS:
                setattr(model, attr, "0")
                continue
            v = getattr(model, attr)
            if isinstance(v, str):
                setattr(model, attr, "X" * len(v) if v else "")
            elif isinstance(v, list):
                for item in v:
                    if isinstance(item, dict):
                        for key, val in list(item.items()):
                            if isinstance(val, str):
                                item[key] = "X" * len(val) if val else ""
                v.clear()
            elif isinstance(v, tuple):
                setattr(model, attr, ())
            else:
                try:
                    setattr(model, attr, None)
                except Exception:
                    pass

        if hasattr(model, "evidences") and isinstance(model.evidences, list):
            for ev in model.evidences:
                if hasattr(ev, "name") and isinstance(ev.name, str):
                    ev.name = "X" * len(ev.name) if ev.name else ""
                if hasattr(ev, "target") and isinstance(ev.target, str):
                    ev.target = "X" * len(ev.target) if ev.target else ""
            model.evidences.clear()
