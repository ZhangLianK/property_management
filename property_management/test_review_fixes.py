"""Real-site regressions for the first four findings in the 2026-12-23 review."""

from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import frappe
from frappe.utils import getdate

from property_management.billing.utils import bill_generator
from property_management.billing.doctype.bill_generation_tool.bill_generation_tool import run_bill_generation
from property_management.billing.doctype.fee_assignment_tool.fee_assignment_tool import (
    delete_fee_assignments, run_fee_assignment_tool,
)
from property_management.payment.doctype.property_payment.property_payment import (
    get_bills_balance, get_outstanding_bills,
)
from property_management.property.doctype.lease.lease import extend_lease, renew_lease
from property_management.property.doctype.property_unit.property_unit import bulk_create_owner_pbr
from property_management.property.doctype.property_unit.property_unit_upload import upload_property_units


class BusinessTestCase(TestCase):
    def setUp(self):
        if not getattr(frappe.local, "site", None) or not getattr(frappe.local, "db", None):
            self.skipTest("Requires an initialized Frappe site and database")
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.addCleanup(setattr, frappe.flags, "in_test", frappe.flags.in_test)
        self.addCleanup(frappe.db.rollback)
        frappe.set_user("Administrator")
        frappe.flags.in_test = True
        commit_guard = patch.object(frappe.db, "commit", side_effect=AssertionError("Unexpected internal commit"))
        commit_guard.start()
        self.addCleanup(commit_guard.stop)
        self.prefix = "业务修复测试-" + uuid4().hex[:8]
        self.group = self.make_unit("项目", "项目")
        self.unit = self.make_unit("101", "住宅", self.group.name)
        self.party = self.make_party("甲")
        self.other_party = self.make_party("乙")
        self.item = frappe.get_doc({
            "doctype": "Fee Item", "fee_name": self.prefix + "费用",
            "fee_type": "其他", "status": "Active",
        }).insert()
        self.rule = self.make_rule(100)

    def make_unit(self, label, node_type, parent=None):
        return frappe.get_doc({
            "doctype": "Property Unit", "unit_name": self.prefix + label,
            "node_type": node_type, "parent_property_unit": parent, "status": "Active",
        }).insert()

    def make_party(self, label):
        return frappe.get_doc({
            "doctype": "Bill To Party", "party_name": self.prefix + label, "party_type": "Tenant",
        }).insert()

    def make_rule(self, price):
        return frappe.get_doc({
            "doctype": "Fee Rule", "fee_item": self.item.name, "calculation_method": "固定金额",
            "billing_cycle": "按月", "unit_price": price, "status": "Active",
        }).insert()

    def make_assignment(self, unit=None, start="2030-01-01", end=None, rule=None):
        doc = frappe.get_doc({
            "doctype": "Fee Assignment", "property_unit": unit or self.unit.name,
            "fee_item": self.item.name, "fee_rule": rule or self.rule.name,
            "start_date": start, "end_date": end,
        }).insert()
        return doc.submit()

    def make_relation(self, unit=None, party=None):
        doc = frappe.get_doc({
            "doctype": "Property Billing Relation", "property_unit": unit or self.unit.name,
            "bill_to_party": party or self.party.name, "relation_type": "Tenant",
            "start_date": "2030-01-01",
        }).insert()
        return doc.submit()

    def make_bill(self, amount=100, unit=None, end="2030-01-31", submit=True):
        doc = frappe.get_doc({
            "doctype": "Bill", "bill_to_party": self.party.name,
            "period_start": end[:8] + "01", "period_end": end,
            "details": [{"property_unit": unit or self.unit.name, "fee_item": self.item.name,
                         "fee_rule": self.rule.name, "amount": amount}],
        }).insert()
        return doc.submit() if submit else doc

    def make_lease(self):
        return frappe.get_doc({
            "doctype": "Lease", "tenant_name": self.party.name,
            "start_date": "2030-01-01", "end_date": "2030-12-31", "billing_cycle": "按月",
            "properties": [{"property_unit": self.unit.name, "rent_amount": 100}],
        }).insert().submit()

    def make_user(self):
        return frappe.get_doc({
            "doctype": "User", "email": uuid4().hex + "@example.com", "first_name": self.prefix,
            "enabled": 1, "user_type": "System User", "send_welcome_email": 0, "roles": [],
        }).insert().name

    def progress(self, relation, item=None):
        return bill_generator._get_billing_progress(relation.name).get(item or self.item.name)


class TestLeasePermissions(BusinessTestCase):
    def test_unprivileged_user_cannot_extend_or_renew(self):
        lease = self.make_lease()
        user = self.make_user()
        frappe.set_user(user)
        self.assertFalse(frappe.has_permission("Lease", "read", doc=lease.name))
        for operation in (lambda: extend_lease(lease.name, "2031-12-31"),
                          lambda: renew_lease(lease.name, "2030-02-01", "rent")):
            with self.assertRaises(frappe.PermissionError):
                operation()
        frappe.set_user("Administrator")
        self.assertEqual(getdate(lease.reload().end_date), getdate("2030-12-31"))

    def test_read_only_user_cannot_modify_lease(self):
        lease = self.make_lease()
        user = self.make_user()
        frappe.share.add("Lease", lease.name, user=user, read=1, write=0, notify=0)
        frappe.set_user(user)
        self.assertTrue(frappe.has_permission("Lease", "read", doc=lease.name))
        self.assertFalse(frappe.has_permission("Lease", "write", doc=lease.name))
        with self.assertRaises(frappe.PermissionError):
            extend_lease(lease.name, "2031-12-31")
        with self.assertRaises(frappe.PermissionError):
            renew_lease(lease.name, "2030-02-01", "rent")

    def test_source_write_permission_does_not_grant_new_lease_creation(self):
        lease = self.make_lease()
        user = self.make_user()
        frappe.share.add("Lease", lease.name, user=user, read=1, write=1, notify=0)
        frappe.set_user(user)
        self.assertTrue(frappe.has_permission("Lease", "write", doc=lease.name))
        self.assertFalse(frappe.has_permission("Lease", "create"))
        with self.assertRaises(frappe.PermissionError):
            renew_lease(lease.name, "2030-02-01", "rent")
        frappe.set_user("Administrator")
        self.assertFalse(frappe.db.exists("Lease", {"previous_lease": lease.name}))

    def test_extension_and_early_end_update_related_documents(self):
        lease = self.make_lease()
        for new_end in ("2031-12-31", "2030-06-30"):
            self.assertEqual(extend_lease(lease.name, new_end), getdate(new_end))
            for doctype in ("Lease", "Property Billing Relation", "Fee Assignment"):
                filters = {"name": lease.name} if doctype == "Lease" else {"source_lease": lease.name}
                dates = frappe.get_all(doctype, filters=filters, pluck="end_date")
                self.assertTrue(dates)
                self.assertEqual(set(map(getdate, dates)), {getdate(new_end)})

    def assert_renewal(self, change_type):
        old = self.make_lease()
        new = frappe.get_doc("Lease", renew_lease(old.name, "2030-02-01", change_type,
            new_tenant=self.other_party.name if change_type != "rent" else None,
            properties=[{"property_unit": self.unit.name, "rent_amount": 120}]))
        self.assertEqual(new.docstatus, 1)
        self.assertEqual(new.previous_lease, old.name)
        self.assertEqual(getdate(old.reload().end_date), getdate("2030-01-31"))
        self.assertEqual(new.tenant_name, self.party.name if change_type == "rent" else self.other_party.name)
        extend_lease(new.name, "2031-12-31")
        pbr_source = old.name if change_type == "rent" else new.name
        self.assertEqual(getdate(frappe.db.get_value("Property Billing Relation",
            {"source_lease": pbr_source}, "end_date")), getdate("2031-12-31"))
        self.assertEqual(getdate(frappe.db.get_value("Fee Assignment",
            {"source_lease": old.name}, "end_date")), getdate("2030-01-31"))

    def test_rent_renewal_preserves_pbr_chain(self):
        self.assert_renewal("rent")

    def test_tenant_renewal_reuses_rule(self):
        self.assert_renewal("tenant")

    def test_combined_renewal(self):
        self.assert_renewal("both")

    def test_failed_renewal_remains_in_request_transaction(self):
        lease = self.make_lease()
        from property_management.property.doctype.lease.lease import Lease
        frappe.db.savepoint("lease_request")
        with patch.object(Lease, "_create_fee_assignment", side_effect=RuntimeError("simulated failure")):
            with self.assertRaisesRegex(RuntimeError, "simulated failure"):
                renew_lease(lease.name, "2030-02-01", "rent")
        # Same rollback the request handler performs after an uncaught exception.
        frappe.db.rollback(save_point="lease_request")
        self.assertEqual(getdate(lease.reload().end_date), getdate("2030-12-31"))
        self.assertEqual(getdate(frappe.db.get_value("Fee Assignment",
            {"source_lease": lease.name}, "end_date")), getdate("2030-12-31"))
        self.assertFalse(frappe.db.exists("Lease", {"previous_lease": lease.name}))

    def test_invalid_dates_and_change_type_are_rejected(self):
        lease = self.make_lease()
        for end in (None, "2029-12-31"):
            with self.assertRaises(frappe.ValidationError):
                extend_lease(lease.name, end)
        for change_date, change_type in (("2030-01-01", "rent"), ("2031-01-01", "rent"),
                                        ("2030-02-01", "invalid")):
            with self.assertRaises(frappe.ValidationError):
                renew_lease(lease.name, change_date, change_type)

    def test_other_mutating_endpoints_reject_unprivileged_user(self):
        user = self.make_user()
        frappe.set_user(user)
        operations = (lambda: run_bill_generation("Property Unit", self.unit.name, "2030-01-31"),
            lambda: run_fee_assignment_tool(self.group.name, "2030-02-01", None,
                [{"fee_item": self.item.name, "fee_rule": self.rule.name}]),
            lambda: delete_fee_assignments(self.group.name, [{"fee_item": self.item.name}]),
            lambda: bulk_create_owner_pbr([], "2030-01-01"),
            lambda: upload_property_units("/private/files/nonexistent.csv"),
            lambda: get_bills_balance([]), lambda: get_outstanding_bills(self.party.name))
        for operation in operations:
            with self.assertRaises(frappe.PermissionError):
                operation()


class TestBillingProgress(BusinessTestCase):
    def setUp(self):
        super().setUp()
        self.relation = self.make_relation()
        self.make_assignment()

    def generate(self, end="2030-01-31"):
        return bill_generator.generate_bills("Property Unit", self.unit.name, end)

    def test_submitted_bill_conflict_does_not_advance_and_retry_succeeds(self):
        another = self.make_unit("102", "住宅", self.group.name)
        bill = self.make_bill(unit=another.name)
        result = self.generate()
        self.assertEqual(result["generated"], 0)
        self.assertTrue(result["errors"])
        self.assertIsNone(self.progress(self.relation))
        self.assertFalse(frappe.db.exists("Bill Detail", {"property_unit": self.unit.name}))
        self.assertEqual(self.generate()["generated"], 0)
        self.assertIsNone(self.progress(self.relation))
        bill.cancel()
        self.assertEqual(self.generate()["generated"], 1)
        self.assertEqual(self.progress(self.relation), getdate("2030-01-31"))
        self.assertEqual(self.generate()["generated"], 0)
        self.assertEqual(frappe.db.count("Bill Detail", {"property_unit": self.unit.name}), 1)

    def test_earlier_failure_blocks_later_periods_for_same_fee(self):
        other = self.make_unit("102", "住宅", self.group.name)
        self.make_bill(unit=other.name)
        result = self.generate("2030-03-31")
        self.assertEqual(result["generated"], 0)
        self.assertIsNone(self.progress(self.relation))
        self.assertFalse(frappe.db.exists("Bill Detail", {"property_unit": self.unit.name}))

    def test_later_failure_preserves_only_earlier_success(self):
        other = self.make_unit("102", "住宅", self.group.name)
        self.make_bill(unit=other.name, end="2030-02-28")
        result = self.generate("2030-03-31")
        self.assertEqual(result["generated"], 1)
        self.assertEqual(self.progress(self.relation), getdate("2030-01-31"))
        self.assertEqual(frappe.db.count("Bill Detail", {"property_unit": self.unit.name}), 1)

    def test_progress_write_failure_rolls_back_bill_and_can_retry(self):
        with patch.object(bill_generator, "_update_billing_progress", side_effect=RuntimeError("progress failed")):
            self.assertEqual(self.generate()["generated"], 0)
        self.assertFalse(frappe.db.exists("Bill", {"bill_to_party": self.party.name}))
        self.assertIsNone(self.progress(self.relation))
        self.assertEqual(self.generate()["generated"], 1)

    def test_tool_log_counts_only_persisted_bills(self):
        result = run_bill_generation("Property Unit", self.unit.name, "2030-01-31")
        self.assertEqual((result["generated"], result["error_count"]), (1, 0))
        log = frappe.get_doc("Bill Generation", result["bill_generation"])
        self.assertEqual((log.status, log.generated_count, log.error_count), ("Generated", 1, 0))
        self.assertTrue(frappe.db.exists("Bill", {"bill_generation": log.name}))

    def make_split_assignments(self):
        old = frappe.db.get_value("Fee Assignment", {"property_unit": self.unit.name}, "name")
        frappe.db.set_value("Fee Assignment", old, "end_date", "2030-01-31")
        new_rule = self.make_rule(200)
        self.make_assignment(start="2030-02-01", rule=new_rule.name)
        return new_rule

    def test_unbilled_invalid_rule_blocks_later_assignment(self):
        self.make_split_assignments()
        self.rule.status = "Inactive"
        self.rule.save()
        self.assertEqual(self.generate("2030-02-28")["generated"], 0)
        self.assertIsNone(self.progress(self.relation))
        self.assertFalse(frappe.db.exists("Bill", {"bill_to_party": self.party.name}))

    def test_completed_inactive_assignment_does_not_block_new_rule(self):
        self.make_split_assignments()
        self.assertEqual(self.generate()["generated"], 1)
        self.rule.status = "Inactive"
        self.rule.save()
        self.assertEqual(self.generate("2030-02-28")["generated"], 1)
        self.assertEqual(self.progress(self.relation), getdate("2030-02-28"))

    def test_amount_calculation_failure_blocks_later_assignment(self):
        self.make_split_assignments()
        calculate = bill_generator._calc_amount
        def fail_first(rule, unit_name):
            if rule.name == self.rule.name:
                raise ValueError("calculation failed")
            return calculate(rule, unit_name)
        with patch.object(bill_generator, "_calc_amount", side_effect=fail_first):
            self.assertEqual(self.generate("2030-02-28")["generated"], 0)
        self.assertIsNone(self.progress(self.relation))
        self.assertEqual(self.generate("2030-02-28")["generated"], 2)

    def test_failed_draft_append_rolls_back_all_new_details(self):
        other = self.make_unit("102", "住宅", self.group.name)
        draft = self.make_bill(unit=other.name, submit=False)
        with patch.object(bill_generator, "_update_billing_progress", side_effect=RuntimeError("progress failed")):
            self.assertEqual(self.generate()["generated"], 0)
        self.assertEqual(len(draft.reload().details), 1)
        self.assertEqual(draft.total_amount, 100)
        self.assertEqual(self.generate()["generated"], 1)
        self.assertEqual(len(draft.reload().details), 2)
        self.assertEqual(draft.total_amount, 200)

    def test_independent_party_can_succeed_when_other_party_fails(self):
        other = self.make_unit("102", "住宅", self.group.name)
        relation = self.make_relation(unit=other.name, party=self.other_party.name)
        self.make_assignment(unit=other.name)
        self.make_bill()
        result = bill_generator.generate_bills("Property Unit", self.group.name, "2030-01-31")
        self.assertEqual(result["generated"], 1)
        self.assertIsNone(self.progress(self.relation))
        self.assertEqual(self.progress(relation), getdate("2030-01-31"))

    def test_cancel_and_delete_recompute_progress_and_allow_regeneration(self):
        self.assertEqual(self.generate("2030-02-28")["generated"], 2)
        bills = frappe.get_all("Bill", filters={"bill_to_party": self.party.name},
            pluck="name", order_by="period_end asc")
        first = frappe.get_doc("Bill", bills[0]).submit()
        second = frappe.get_doc("Bill", bills[1]).submit()
        with self.assertRaises(frappe.ValidationError):
            first.cancel()
        second.cancel()
        self.assertEqual(self.progress(self.relation), getdate("2030-01-31"))
        first.reload().cancel()
        self.assertIsNone(self.progress(self.relation))
        self.assertEqual(self.generate()["generated"], 1)
        draft = frappe.db.get_value("Bill", {"bill_to_party": self.party.name, "docstatus": 0})
        frappe.delete_doc("Bill", draft)
        self.assertIsNone(self.progress(self.relation))
        self.assertEqual(self.generate()["generated"], 1)


class TestPaymentValidation(BusinessTestCase):
    def setUp(self):
        super().setUp()
        self.bill = self.make_bill()

    def payment(self, amount=100, party=None, rows=None, total=None):
        return frappe.get_doc({
            "doctype": "Property Payment", "bill_to_party": party or self.party.name,
            "payment_date": "2030-01-31", "payment_method": "现金",
            "total_amount": amount if total is None else total,
            "bills": rows if rows is not None else [{"bill": self.bill.name, "write_off_amount": amount}],
        })

    def assert_bill_balance(self, paid, balance):
        bill = self.bill.reload()
        self.assertEqual(bill.paid_amount or 0, paid)
        self.assertEqual(bill.balance_amount, balance)

    def test_wrong_party_rejected_even_when_amount_fits(self):
        with self.assertRaisesRegex(frappe.ValidationError, "收费方"):
            self.payment(party=self.other_party.name).insert().submit()
        self.assert_bill_balance(0, 100)

    def test_overpayment_rejected(self):
        with self.assertRaisesRegex(frappe.ValidationError, "余额"):
            self.payment(150).insert().submit()
        self.assert_bill_balance(0, 100)

    def test_zero_negative_and_nonfinite_amounts_rejected(self):
        for amount in (0, -10, float("nan"), float("inf")):
            with self.subTest(amount=amount), self.assertRaises(frappe.ValidationError):
                self.payment(amount).validate()
        with self.assertRaises(frappe.ValidationError):
            self.payment(total=100, rows=[{"bill": self.bill.name, "write_off_amount": -10}]).validate()
        self.assert_bill_balance(0, 100)

    def test_duplicate_and_empty_bill_rows_rejected(self):
        for rows in ([], [{"bill": self.bill.name, "write_off_amount": 60}] * 2):
            with self.assertRaises(frappe.ValidationError):
                self.payment(120, rows=rows).insert().submit()
        self.assert_bill_balance(0, 100)

    def test_draft_and_cancelled_bills_cannot_be_paid(self):
        for bill in (self.make_bill(submit=False), self.make_bill(end="2030-02-28").cancel()):
            with self.assertRaises(frappe.ValidationError):
                self.payment(rows=[{"bill": bill.name, "write_off_amount": 100}]).insert().submit()
        self.assert_bill_balance(0, 100)

    def test_total_must_equal_allocation(self):
        with self.assertRaisesRegex(frappe.ValidationError, "不一致"):
            self.payment(50, total=100).insert().submit()
        self.assert_bill_balance(0, 100)

    def test_stale_draft_rechecks_current_balance_before_submit(self):
        stale = self.payment(80).insert()
        self.payment(40).insert().submit()
        with self.assertRaisesRegex(frappe.ValidationError, "余额"):
            stale.submit()
        self.assert_bill_balance(40, 60)
        self.assertEqual(stale.reload().docstatus, 0)

    def test_partial_full_payment_and_cancel_restore_amounts(self):
        first = self.payment(40).insert().submit()
        self.assert_bill_balance(40, 60)
        self.assertEqual(self.bill.bill_status, "Partial")
        self.assertEqual(first.reload().bills[0].balance_amount, 60)
        second = self.payment(60).insert().submit()
        self.assert_bill_balance(100, 0)
        self.assertEqual(self.bill.bill_status, "Paid")
        first.cancel()
        self.assert_bill_balance(60, 40)
        second.cancel()
        self.assert_bill_balance(0, 100)
        self.assertEqual(self.bill.bill_status, "Unpaid")

    def test_multiple_bills_and_decimal_rounding(self):
        small = self.make_bill(amount=0.2, end="2030-02-28")
        first = self.payment(0.1).insert().submit()
        payment = self.payment(0.1 + 0.2, rows=[
            {"bill": self.bill.name, "write_off_amount": 0.1},
            {"bill": small.name, "write_off_amount": 0.2},
        ]).insert().submit()
        self.assert_bill_balance(0.2, 99.8)
        self.assertEqual(small.reload().balance_amount, 0)
        payment.cancel()
        first.cancel()
        self.assert_bill_balance(0, 100)


class TestFeeAssignmentTransactions(BusinessTestCase):
    def setUp(self):
        super().setUp()
        self.old = self.make_assignment()
        self.new_rule = self.make_rule(200)

    def run_tool(self, rule=None, start="2030-02-01", end=None):
        return run_fee_assignment_tool(self.group.name, start, end,
            [{"fee_item": self.item.name, "fee_rule": rule or self.new_rule.name}])

    def test_missing_rule_leaves_old_configuration_unchanged(self):
        with self.assertRaises(frappe.DoesNotExistError):
            self.run_tool("MISSING-" + uuid4().hex)
        self.assertFalse(self.old.reload().end_date)
        self.assertEqual(frappe.db.count("Fee Assignment", {"property_unit": self.unit.name}), 1)

    def test_inactive_and_mismatched_rule_rejected_before_mutation(self):
        self.new_rule.status = "Inactive"
        self.new_rule.save()
        with self.assertRaises(frappe.ValidationError):
            self.run_tool()
        self.new_rule.status = "Active"
        self.new_rule.fee_item = frappe.get_doc({
            "doctype": "Fee Item", "fee_name": self.prefix + "另一费用",
            "fee_type": "其他", "status": "Active",
        }).insert().name
        self.new_rule.save()
        with self.assertRaises(frappe.ValidationError):
            self.run_tool()
        self.assertFalse(self.old.reload().end_date)

    def test_failed_submit_rolls_back_old_end_and_new_draft(self):
        from property_management.billing.doctype.fee_assignment.fee_assignment import FeeAssignment
        with patch.object(FeeAssignment, "on_submit", create=True, side_effect=RuntimeError("submit failed")):
            result = self.run_tool()
        self.assertEqual(result["created"], 0)
        self.assertEqual(result["updated"], 0)
        self.assertEqual(len(result["errors"]), 1)
        self.assertFalse(self.old.reload().end_date)
        self.assertEqual(frappe.db.count("Fee Assignment", {"property_unit": self.unit.name}), 1)
        result = self.run_tool()
        self.assertEqual((result["created"], result["updated"], result["errors"]), (1, 1, []))

    def test_mixed_results_count_only_successful_units(self):
        other = self.make_unit("102", "住宅", self.group.name)
        self.make_assignment(unit=other.name)
        from property_management.billing.doctype.fee_assignment.fee_assignment import FeeAssignment
        def on_submit(doc):
            if doc.property_unit == self.unit.name:
                raise RuntimeError("one unit failed")
        with patch.object(FeeAssignment, "on_submit", new=on_submit, create=True):
            result = self.run_tool()
        self.assertEqual((result["created"], result["updated"]), (1, 1))
        self.assertEqual(len(result["errors"]), 1)
        self.assertFalse(self.old.reload().end_date)
        self.assertEqual(frappe.db.count("Fee Assignment", {"property_unit": self.unit.name}), 1)
        self.assertEqual(frappe.db.count("Fee Assignment", {"property_unit": other.name}), 2)

    def test_success_closes_old_and_submits_new(self):
        result = self.run_tool()
        self.assertEqual(result, {"created": 1, "updated": 1, "errors": []})
        self.assertEqual(getdate(self.old.reload().end_date), getdate("2030-01-31"))
        self.assertTrue(frappe.db.exists("Fee Assignment", {"property_unit": self.unit.name,
            "fee_rule": self.new_rule.name, "docstatus": 1, "start_date": "2030-02-01"}))

    def test_invalid_input_and_backdated_replacement_keep_old_intact(self):
        with self.assertRaises(frappe.ValidationError):
            self.run_tool(end="2030-01-31")
        result = self.run_tool(start="2030-01-01")
        self.assertEqual((result["created"], result["updated"]), (0, 0))
        self.assertTrue(result["errors"])
        self.assertFalse(self.old.reload().end_date)
