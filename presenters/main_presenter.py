# File: presenters/main_presenter.py
# Purpose: Bridge between View (QWizard) and Model/Utils
# Encoding: UTF-8

from models.case_model import loan_repayment_issue, rental_obligation_issue
from presenters.model_builder import (
    UnsupportedCaseTypeError,
    build_case_model,
    is_supported_case_type,
)
from utils.doc_generator import DocumentGenerator
from utils.security_check import SecurityGuard
from utils.batch_manager import BatchExportManager
from views import dialogs


class MainPresenter:
    # Explicit Finish-lifecycle outcomes. The wizard only advances to its Qt
    # accepted (closed) state when the pre-accept export reports SUCCESS; any
    # other outcome keeps the wizard open for correction and retry.
    FINISH_SUCCESS = "SUCCESS"
    FINISH_VALIDATION_FAILED = "VALIDATION_FAILED"
    FINISH_EXPORT_FAILED = "EXPORT_FAILED"

    def __init__(self, view):
        self.view = view
        self._export_in_progress = False
        # The wizard owns its own accept() lifecycle (the real "Finish" button
        # routes through it); it asks the presenter whether the pre-accept
        # export step succeeded before committing to accept.
        self.view.set_finish_handler(self._on_finish_requested)

    def rebind_view(self, view):
        """Adopt a replacement wizard and re-register the Finish handler.

        Opening a draft builds and validates a new wizard instead of mutating
        the live one, so the presenter must follow the swap; otherwise the
        replacement's Finish button would export nothing (or the old, closed
        wizard would keep the handler).
        """
        self.view = view
        self.view.set_finish_handler(self._on_finish_requested)

    def _on_finish_requested(self):
        """Return True only when the wizard may advance to its accepted state."""
        return self.attempt_finish() == self.FINISH_SUCCESS

    def attempt_finish(self):
        """Run validation and export; return one of the ``FINISH_*`` codes.

        A reentrant call while an export is already in progress is ignored, so a
        single Finish action can never trigger duplicate exports.
        """
        if self._export_in_progress:
            return self.FINISH_EXPORT_FAILED
        self._export_in_progress = True
        try:
            return self._perform_export()
        finally:
            self._export_in_progress = False

    def on_wizard_accepted(self):
        """Backwards-compatible entry point kept for existing callers and tests.

        The wizard's real Finish flow calls :meth:`attempt_finish` through the
        registered finish handler instead of relying on this method.
        """
        self.attempt_finish()

    def _perform_export(self):
        """Validate the input, build the model and export the three documents.

        A failed export must never terminate the application: the wizard stays
        open so the user can correct the input and retry.
        """
        case_type = self.view.field("case_type")

        # Fail closed on unsupported case identifiers (including unhashable
        # values a frozenset membership test would choke on): no fallback
        # model, no document for a different category, no uncaught exception.
        if not is_supported_case_type(case_type):
            dialogs.warning(
                self.view,
                "案由无效",
                "当前案由选择无效，无法生成文书。\n"
                "请返回“选择案件类型”页面重新选择后再试；本次未导出任何文件。",
            )
            return self.FINISH_VALIDATION_FAILED

        # Never silently drop incomplete parties and then produce a document
        # that misrepresents the case; block export instead.
        if not self.view.party_page.parties_complete():
            dialogs.warning(
                self.view,
                "当事人信息不完整",
                "请至少添加一名原告和一名被告，并填写每张当事人卡片的姓名/名称。\n"
                "为避免生成与案情不符的文书，本次未导出任何文件。",
            )
            return self.FINISH_VALIDATION_FAILED

        try:
            model = build_case_model(self.view)
        except UnsupportedCaseTypeError:
            dialogs.warning(
                self.view,
                "案由无效",
                "当前案由选择无效，无法生成文书。\n"
                "请返回“选择案件类型”页面重新选择后再试；本次未导出任何文件。",
            )
            return self.FINISH_VALIDATION_FAILED

        # Explicitly confirmed facts that contradict each other must block export
        # so that no self-contradictory document is published; the wizard stays
        # open so the user can correct the input and retry.
        conflict = getattr(model, "delivery_receipt_conflict", None)
        if callable(conflict) and conflict():
            dialogs.warning(
                self.view,
                "信息相互矛盾",
                "“未交货”与“已签收”不能同时成立。\n"
                "请返回修改交货状态或签收状态后再生成文书；本次未导出任何文件。",
            )
            return self.FINISH_VALIDATION_FAILED

        if case_type == "contract":
            from utils.contract_security import evaluate_contract_eligibility

            c_page = self.view.contract_claim_page
            c_eligibility = evaluate_contract_eligibility(
                contract_role=c_page.get_contract_role(),
                contract_date=model.contract_date,
                contract_name=model.contract_name,
                product_name=model.product_name,
                total_amount=model.total_amount,
                delivery_date=model.delivery_date,
                is_delivered=model.is_delivered,
                is_signed=model.is_signed,
                unpaid_amount=model.unpaid_amount,
                buyer_subject_type=model.buyer_subject_type,
                buyer_delivery_status=model.buyer_delivery_status,
                buyer_breach_type=model.buyer_breach_type,
                buyer_quality_notified=model.buyer_quality_notified,
                buyer_termination_basis=model.buyer_termination_basis,
                buyer_claims=model.buyer_claims,
                buyer_paid_amount=model.buyer_paid_amount,
                buyer_pay_date=model.buyer_pay_date,
                buyer_breach_detail=model.buyer_breach_detail,
                buyer_objection_date=model.buyer_objection_date,
                buyer_termination_date=model.buyer_termination_date,
                buyer_refund_amount=model.buyer_refund_amount,
                buyer_price_reduction_amount=model.buyer_price_reduction_amount,
                buyer_penalty_amount=model.buyer_penalty_amount,
                court_name=model.court_name,
                require_required_fields=True,
                require_court=True,
            )
            if not c_eligibility.eligible:
                dialogs.warning(
                    self.view,
                    "尚不能生成起诉状",
                    f"{c_eligibility.reason}\n本次未导出任何文件。",
                )
                return self.FINISH_VALIDATION_FAILED

        if case_type == "loan":
            from utils.loan_security import evaluate_loan_eligibility

            l_page = self.view.loan_claim_page
            l_eligibility = evaluate_loan_eligibility(
                disbursement_mode=l_page.get_disbursement_mode(),
                loan_date=model.loan_date,
                loan_reason=model.loan_reason,
                principal_amount=model.principal_amount,
                payment_method=model.payment_method,
                disbursement_records=model.disbursement_records,
                guarantor_mode=l_page.get_guarantor_mode(),
                guarantor_rows=model.guarantor_rows,
                defendant_names=[p.name for p in model.party_manager.defendants],
                interest_rate=model.interest_rate,
                interest_start_date=model.interest_start_date,
                has_repayment=model.has_repayment,
                repayment_records=model.repayment_records,
                remaining_principal=model.remaining_principal,
                demand_date=model.demand_date,
                demand_method=model.demand_method,
                court_name=model.court_name,
                require_required_fields=True,
                require_court=True,
            )
            if not l_eligibility.eligible:
                dialogs.warning(
                    self.view,
                    "尚不能生成起诉状",
                    f"{l_eligibility.reason}\n本次未导出任何文件。",
                )
                return self.FINISH_VALIDATION_FAILED

        if case_type == "rental":
            from utils.rental_security import evaluate_rental_eligibility

            r_page = self.view.rental_claim_page
            r_eligibility = evaluate_rental_eligibility(
                rental_role=r_page.get_rental_role(),
                property_address=model.property_address,
                contract_date=model.contract_date,
                lease_start=model.lease_start,
                lease_end=model.lease_end,
                monthly_rent=model.monthly_rent,
                payment_cycle=model.payment_cycle,
                arrears_start=model.arrears_start,
                arrears_end=model.arrears_end,
                arrears_amount=model.arrears_amount,
                payment_status=model.payment_status,
                lease_status=model.lease_status,
                termination_date=model.termination_date,
                property_returned=model.property_returned,
                lessee_claims=model.lessee_claims,
                deposit_paid=model.deposit_paid,
                deposit_amount=model.deposit_amount,
                deposit_pay_date=model.deposit_pay_date,
                deposit_refund_status=model.deposit_refund_status,
                deposit_deduction_note=model.deposit_deduction_note,
                deposit_refund_amount=model.deposit_refund_amount,
                prepaid_period=model.prepaid_period,
                prepaid_refund_amount=model.prepaid_refund_amount,
                premises_delivered=model.premises_delivered,
                delivery_date=model.delivery_date,
                undelivered_reason=model.undelivered_reason,
                premises_returned=model.property_returned,
                lessee_termination_basis=model.lessee_termination_basis,
                lessee_termination_reason=model.lessee_termination_reason,
                defendant_obligation_rows=model.defendant_obligation_rows,
                defendant_obligations=model.defendant_obligations,
                court_name=model.court_name,
                require_required_fields=True,
                require_court=True,
            )
            if not r_eligibility.eligible:
                dialogs.warning(
                    self.view,
                    "尚不能生成起诉状",
                    f"{r_eligibility.reason}\n本次未导出任何文件。",
                )
                return self.FINISH_VALIDATION_FAILED

        if case_type == "labor_service":
            from utils.labor_service_security import evaluate_labor_service_eligibility

            plaintiff_is_company = any(
                card["is_company"].isChecked()
                for card in self.view.party_page.plaintiff_widgets
            )
            ls_eligibility = evaluate_labor_service_eligibility(
                plaintiff_is_company=plaintiff_is_company,
                is_not_labor_relation=model.is_not_labor_relation,
                no_personal_injury=model.no_personal_injury,
                no_construction_project=model.no_construction_project,
                has_settlement_doc=model.has_settlement_doc,
                has_partial_payment=model.has_partial_payment,
                ls_interest_mode=model.ls_interest_mode,
                work_content=model.work_content,
                work_period=model.work_period,
                pay_standard=model.pay_standard,
                agreed_total=model.agreed_total,
                unpaid_amount=model.unpaid_amount,
                payment_records=model.payment_records,
                interest_start_date=model.interest_start_date,
                interest_rate=model.interest_rate,
                court_name=model.court_name,
                require_required_fields=True,
                require_court=True,
            )
            if not ls_eligibility.eligible:
                dialogs.warning(
                    self.view,
                    "尚不能生成起诉状",
                    f"{ls_eligibility.reason}\n本次未导出任何文件。",
                )
                return self.FINISH_VALIDATION_FAILED

        if case_type == "labor":
            # Fail-closed procedural gate: the same evaluator the wizard page
            # uses decides whether this classification may produce a document
            # (arbitration application before filing, complaint afterwards).
            # The plaintiff's company/natural-person form comes from the party
            # cards; the role itself is never inferred. Blocked states keep
            # every input and export nothing.
            from utils.labor_security import (
                PROCEDURE_NOT_APPLIED,
                evaluate_labor_eligibility,
            )

            plaintiff_is_company = any(
                card["is_company"].isChecked()
                for card in self.view.party_page.plaintiff_widgets
            )
            eligibility = evaluate_labor_eligibility(
                model.labor_procedure,
                refusal_ground=model.labor_refusal_ground,
                role=model.labor_role,
                delay_exception=model.labor_delay_exception,
                plaintiff_is_company=plaintiff_is_company,
                commission=model.arb_commission,
                application_date=model.arb_application_date,
                acceptance_date=model.arb_acceptance_date,
                receipt_date=model.arb_receipt_date,
                termination_claim=model.labor_termination_claim,
                termination_basis=model.labor_termination_basis,
                termination_reason=model.termination_reason,
                emp_join_date=model.emp_join_date,
                emp_term_date=model.emp_term_date,
                avg_monthly_salary=model.avg_monthly_salary,
                service_years=model.service_years,
                severance_amount=model.severance_amount,
                is_no_contract=model.is_no_contract,
                double_wage_period=model.double_wage_period,
                double_wage_amount=model.double_wage_amount,
                has_unpaid_annual_leave=model.has_unpaid_annual_leave,
                annual_leave_days=model.annual_leave_days,
                annual_leave_amount=model.annual_leave_amount,
                unpaid_months=model.unpaid_months,
                overtime_pay=model.overtime_pay,
            )
            if not eligibility.eligible:
                dialogs.warning(
                    self.view,
                    "尚不能生成文书",
                    f"{eligibility.reason}\n本次未导出任何文件。",
                )
                return self.FINISH_VALIDATION_FAILED

            # The arbitration application is addressed to the commission; the
            # complaint still requires the court selected on the claim page.
            if (
                model.labor_procedure != PROCEDURE_NOT_APPLIED
                and not (model.court_name or "").strip()
            ):
                dialogs.warning(
                    self.view,
                    "尚不能生成起诉状",
                    "请填写建议管辖法院（民事起诉状需要载明受诉法院）。\n"
                    "本次未导出任何文件。",
                )
                return self.FINISH_VALIDATION_FAILED

        if case_type == "child_support":
            from utils.child_support_security import (
                CAPACITY_MINOR,
                evaluate_child_support_eligibility,
            )

            cs_page = self.view.child_support_claim_page
            plaintiff_widgets = self.view.party_page.plaintiff_widgets
            plaintiff_count = len(plaintiff_widgets)
            plaintiff_is_company = any(
                card["is_company"].isChecked() for card in plaintiff_widgets
            )
            plaintiff_birth_date = (
                plaintiff_widgets[0]["birth"].text().strip()
                if plaintiff_widgets
                else ""
            )
            plaintiff_birth_dates = [
                card["birth"].text().strip() for card in plaintiff_widgets
            ]
            capacity = cs_page.get_plaintiff_capacity()
            rep_rows = (
                cs_page.get_statutory_rep_data(for_draft=True)
                if capacity == CAPACITY_MINOR
                else []
            )
            rep = rep_rows[0] if rep_rows else {}
            eligibility = evaluate_child_support_eligibility(
                claim_mode=cs_page.get_claim_mode(),
                plaintiff_capacity=capacity,
                divorce_registered=model.divorce_registered,
                divorce_reg_date=model.divorce_reg_date,
                enforcement_basis=model.enforcement_basis,
                prior_instrument=model.prior_instrument,
                plaintiff_count=plaintiff_count,
                plaintiff_is_company=plaintiff_is_company,
                plaintiff_birth_date=plaintiff_birth_date,
                plaintiff_birth_dates=plaintiff_birth_dates,
                adult_hs_enrolled=model.adult_hs_enrolled,
                adult_independent=model.adult_independent,
                rep_name=rep.get("name", ""),
                rep_relation=rep.get("relation", ""),
                rep_qualification=rep.get("qualification_basis", ""),
                rep_confirmed=bool(rep.get("confirmed", False)),
                agreed_payment_rule=model.agreed_payment_rule,
                arrears_period=model.arrears_period,
                payment_rows=model.support_payments,
                confirmed_balance=model.confirmed_balance,
                prior_monthly_amount=model.prior_monthly_amount,
                proposed_monthly_amount=model.proposed_monthly_amount,
                increase_grounds=model.increase_grounds,
                increase_reason_detail=model.increase_reason_detail,
                court_name=model.court_name,
                require_court=True,
            )
            if not eligibility.eligible:
                dialogs.warning(
                    self.view,
                    "尚不能生成起诉状",
                    f"{eligibility.reason}\n本次未导出任何文件。",
                )
                return self.FINISH_VALIDATION_FAILED

        if case_type == "property":
            self._warn_property_mismatch(model)

        preservation = getattr(model, "preservation", None)
        if preservation is not None and bool(getattr(preservation, "enabled", False)):
            from utils.preservation_security import evaluate_preservation_eligibility

            p_eligibility = evaluate_preservation_eligibility(model, preservation)
            if not p_eligibility.eligible:
                dialogs.warning(
                    self.view,
                    "尚不能生成财产保全申请书",
                    f"{p_eligibility.reason}\n本次未导出任何文件。",
                )
                return self.FINISH_VALIDATION_FAILED
            if p_eligibility.warnings:
                dialogs.warning(
                    self.view,
                    "财产保全风险提示",
                    "\n".join(p_eligibility.warnings)
                    + "\n请人工核对后再行提交（仍将继续生成文书）。",
                )

        try:
            output_dir = self.view.export_page.get_output_directory()
            manager = BatchExportManager(DocumentGenerator())
            target_dir, files = manager.run_batch_export(model, output_dir)
        except Exception as exc:
            # A failed export must not be reported as success, must not leave
            # the process, and must leave the application usable for retry.
            dialogs.critical(
                self.view,
                "生成失败",
                "生成文档时发生错误：\n"
                f"{exc}\n\n"
                "未生成完整的文书文件。您可以修改信息后重新点击“生成 Word 初稿”重试。",
            )
            return self.FINISH_EXPORT_FAILED

        # Read the document route before cleanup masks the labour status.
        if getattr(model, "is_arbitration_application", None) and model.is_arbitration_application():
            document_summary = "劳动仲裁申请书 / 证据清单"
        elif getattr(model, "preservation", None) is not None and model.preservation.enabled:
            document_summary = "起诉状 / 证据清单 / 送达地址确认书 / 财产保全申请书"
        else:
            document_summary = "起诉状 / 证据清单 / 送达地址确认书"

        # Best-effort in-process cleanup of sensitive model strings. Python
        # cannot guarantee that the underlying memory is irreversibly erased,
        # and this does not delete any file already written to disk.
        SecurityGuard.wipe_memory(model)

        self.view.export_page.show_export_result(target_dir, files)
        dialogs.information(
            self.view,
            "生成成功",
            f"文书已生成完成（{document_summary}）。\n\n"
            f"文件夹位置：\n{target_dir}\n\n"
            f"本次共生成 {len(files)} 份文件。窗口保持打开，可修改后再次生成。\n\n"
            "说明：程序仅对内存中的字段做了尽力清理，不会自动删除已生成的文件，"
            "请自行妥善保存或销毁。",
        )
        return self.FINISH_SUCCESS

    def _warn_property_mismatch(self, model):
        """Warn (without overwriting) when a hand-entered total differs a lot."""
        from decimal import Decimal, InvalidOperation

        try:
            model.months = model._calc_months()
            computed = model._calc_total()
            user_total_text = (model.total_principal or "").strip()
            if not user_total_text or computed is None:
                return
            user_total = Decimal(user_total_text)
            if user_total == 0:
                return
            diff = abs(user_total - computed) / user_total
            if diff > Decimal("0.01"):
                dialogs.warning(
                    self.view,
                    "提示",
                    "物业费自填总金额与系统按整月计算的结果差异超过 1%，"
                    "系统未覆盖您填写的金额，请人工核对（仍将继续生成文书）。",
                )
        except (InvalidOperation, ValueError, ArithmeticError):
            return
