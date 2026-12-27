"""Ephemeral comparison of the current export input with a completed export.

Keep only a process-keyed digest, the document types and selected destination
options. The case model itself, evidence text, and rendered contents are not
retained, stored, logged, or uploaded.
"""

import copy
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import Enum

from models.document_ir import (
    build_address_document, build_arbitration_document, build_complaint_document,
    build_evidence_document, build_preservation_document,
)


_KEY = secrets.token_bytes(32)


@dataclass(frozen=True)
class ExportContext:
    digest: str | None
    documents: tuple[str, ...]
    destination: str
    anonymous: bool

    def with_options(self, destination, anonymous):
        return replace(self, destination=normalize_destination(destination), anonymous=bool(anonymous))


def normalize_destination(path):
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def document_plan(model):
    if model is None:
        return ()
    if getattr(model, "is_arbitration_application", None) and model.is_arbitration_application():
        return ("劳动仲裁申请书", "证据清单")
    names = ("民事起诉状", "证据清单", "送达地址确认书")
    if bool(getattr(getattr(model, "preservation", None), "enabled", False)):
        names += ("财产保全申请书",)
    return names


def _json_default(value):
    if isinstance(value, (Decimal, date, Enum)):
        return {"type": type(value).__name__, "value": str(value)}
    # All current case models, party/evidence objects and document IRs are
    # ordinary Python objects. Reject unknown values rather than hashing a
    # possibly unstable address-bearing repr.
    if type(value).__module__.startswith("models.") and hasattr(value, "__dict__"):
        return {"type": type(value).__name__, "fields": vars(value)}
    raise TypeError("Unsupported export comparison value.")


def export_context(model, choices, destination, anonymous):
    plan = document_plan(model)
    digest = None
    if model is not None:
        try:
            # Rendering property claims may resolve calculated fields on the
            # model. Normalize on a disposable copy, never mutate UI snapshot.
            snapshot = copy.deepcopy(model)
            if plan[0] == "劳动仲裁申请书":
                documents = (build_arbitration_document(snapshot), build_evidence_document(snapshot))
            else:
                documents = (build_complaint_document(snapshot), build_evidence_document(snapshot),
                             build_address_document(snapshot))
                if len(plan) == 4:
                    documents += (build_preservation_document(snapshot),)
            data = json.dumps((snapshot, choices, documents), default=_json_default,
                              ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
            digest = hmac.new(_KEY, data.encode("ascii"), hashlib.sha256).hexdigest()
        except Exception:
            # If comparison is unavailable it is not safe to imply that old
            # files represent current input. Final validation/export still
            # executes its established checks, independently of this UI aid.
            pass
    return ExportContext(digest, plan, normalize_destination(destination), bool(anonymous))
