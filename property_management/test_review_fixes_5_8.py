"""Real-site regressions for findings 5–8 in the 2026-12-23 review."""

import csv
from tempfile import NamedTemporaryFile

import frappe
from frappe.utils import getdate

from property_management.billing.utils import bill_generator
from property_management.property.doctype.property_unit.property_unit import bulk_create_owner_pbr
from property_management.test_review_fixes import BusinessTestCase


class PeriodTestCase(BusinessTestCase):
    def relation(self, start="2025-01-01", end="2025-01-31", party=None, unit=None):
        return frappe.get_doc({
            "doctype": "Property Billing Relation", "property_unit": unit or self.unit.name,
            "bill_to_party": party or self.party.name, "relation_type": "Tenant",
            "start_date": start, "end_date": end,
        }).insert().submit()

    def generate(self, end="2025-01-31", target_type="Property Unit", target=None):
        return bill_generator.generate_bills(target_type, target or self.unit.name, end)

    def bills(self, party=None):
        return [frappe.get_doc("Bill", name) for name in frappe.get_all(
            "Bill", filters={"bill_to_party": party or self.party.name, "docstatus": ["!=", 2]},
            pluck="name", order_by="period_start asc, period_end asc",
        )]


class TestTierBilling(PeriodTestCase):
    def tier_rule(self, tiers=None):
        return frappe.get_doc({
            "doctype": "Fee Rule", "fee_item": self.item.name, "calculation_method": "阶梯",
            "billing_cycle": "按月", "status": "Active",
            "tiers": tiers if tiers is not None else [
                {"min_value": 100, "max_value": None, "unit_price": 4},
                {"min_value": 0, "max_value": 50, "unit_price": 2},
                {"min_value": 50, "max_value": 100, "unit_price": 3},
            ],
        }).insert()

    def test_query_uses_actual_tier_fields_and_sorts_by_lower_bound(self):
        rule = bill_generator._get_fee_rule(self.tier_rule().name)
        self.assertEqual([row.min_value for row in rule.tiers], [0, 50, 100])
        self.assertEqual([row.unit_price for row in rule.tiers], [2, 3, 4])

    def test_inclusive_shared_boundaries_and_open_upper_bound(self):
        rule = bill_generator._get_fee_rule(self.tier_rule().name)
        for area, expected_price in ((1, 2), (50, 2), (50.01, 3), (100, 3), (100.01, 4), (500, 4)):
            with self.subTest(area=area):
                frappe.db.set_value("Property Unit", self.unit.name, "area", area)
                amount, quantity, price = bill_generator._calc_amount(rule, self.unit.name)
                self.assertAlmostEqual(amount, area * expected_price)
                self.assertEqual((quantity, price), (area, expected_price))

    def test_unmatched_range_produces_error_without_bill_or_progress(self):
        rule = self.tier_rule([{"min_value": 50, "max_value": 100, "unit_price": 3}])
        frappe.db.set_value("Property Unit", self.unit.name, "area", 40)
        relation = self.relation()
        self.make_assignment(start="2025-01-01", end="2025-01-31", rule=rule.name)
        result = self.generate()
        self.assertEqual(result["generated"], 0)
        self.assertTrue(any("未匹配" in row["error_message"] for row in result["errors"]))
        self.assertIsNone(self.progress(relation))
        self.assertEqual(self.bills(), [])

    def test_missing_area_and_empty_tiers_fail_calculation(self):
        rule = bill_generator._get_fee_rule(self.tier_rule([]).name)
        with self.assertRaisesRegex(ValueError, "面积"):
            bill_generator._calc_amount(rule, self.unit.name)
        frappe.db.set_value("Property Unit", self.unit.name, "area", 20)
        with self.assertRaisesRegex(ValueError, "未匹配"):
            bill_generator._calc_amount(rule, self.unit.name)

    def test_zero_price_is_a_matched_tier(self):
        rule = bill_generator._get_fee_rule(self.tier_rule([
            {"min_value": 0, "max_value": None, "unit_price": 0},
        ]).name)
        frappe.db.set_value("Property Unit", self.unit.name, "area", 20)
        self.assertEqual(bill_generator._calc_amount(rule, self.unit.name), (0, 20, 0))

    def test_tier_billing_prorates_partial_historical_period(self):
        rule = self.tier_rule()
        frappe.db.set_value("Property Unit", self.unit.name, "area", 60)
        relation = self.relation(start="2025-01-15")
        self.make_assignment(start="2025-01-15", end="2025-01-31", rule=rule.name)
        self.assertEqual(self.generate()["generated"], 1)
        bill = self.bills()[0]
        self.assertEqual((getdate(bill.period_start), getdate(bill.period_end)),
            (getdate("2025-01-15"), getdate("2025-01-31")))
        self.assertEqual(bill.total_amount, round(180 * 17 / 31, 2))
        self.assertEqual(bill.details[0].fee_rule, rule.name)
        self.assertEqual(self.progress(relation), getdate("2025-01-31"))


class TestHistoricalBilling(PeriodTestCase):
    def test_ended_relation_and_assignment_can_be_billed_and_retry_is_idempotent(self):
        relation = self.relation()
        self.make_assignment(start="2025-01-01", end="2025-01-31")
        result = self.generate()
        self.assertEqual((result["generated"], result["errors"]), (1, []))
        self.assertEqual(self.bills()[0].total_amount, 100)
        self.assertEqual(self.progress(relation), getdate("2025-01-31"))
        self.assertEqual(self.generate()["generated"], 0)
        self.assertEqual(self.generate("2025-02-28")["generated"], 0)
        self.assertEqual(len(self.bills()), 1)

    def test_target_date_truncates_period_and_later_call_completes_it(self):
        relation = self.relation()
        self.make_assignment(start="2025-01-01", end="2025-01-31")
        self.assertEqual(self.generate("2025-01-15")["generated"], 1)
        self.assertEqual(self.progress(relation), getdate("2025-01-15"))
        self.assertEqual(self.generate()["generated"], 1)
        self.assertEqual([bill.total_amount for bill in self.bills()], [48.39, 51.61])
        self.assertEqual(self.progress(relation), getdate("2025-01-31"))

    def test_historical_tenant_change_splits_bills_by_relation_window(self):
        old = self.relation(end="2025-01-15")
        new = self.relation(start="2025-01-16", party=self.other_party.name)
        self.make_assignment(start="2025-01-01")
        self.assertEqual(self.generate()["generated"], 2)
        self.assertEqual(self.bills()[0].total_amount, 48.39)
        self.assertEqual(self.bills(self.other_party.name)[0].total_amount, 51.61)
        self.assertEqual(self.progress(old), getdate("2025-01-15"))
        self.assertEqual(self.progress(new), getdate("2025-01-31"))

    def test_party_scope_bills_only_selected_historical_party(self):
        old = self.relation(end="2025-01-15")
        new = self.relation(start="2025-01-16", party=self.other_party.name)
        self.make_assignment(start="2025-01-01")
        self.assertEqual(self.generate(target_type="Bill To Party", target=self.party.name)["generated"], 1)
        self.assertEqual(len(self.bills()), 1)
        self.assertEqual(self.bills(self.other_party.name), [])
        self.assertEqual(self.progress(old), getdate("2025-01-15"))
        self.assertIsNone(self.progress(new))

    def test_historical_assignment_change_uses_each_rule_and_proration(self):
        relation = self.relation()
        self.make_assignment(start="2025-01-01", end="2025-01-15")
        new_rule = self.make_rule(200)
        self.make_assignment(start="2025-01-16", end="2025-01-31", rule=new_rule.name)
        self.assertEqual(self.generate()["generated"], 2)
        bills = self.bills()
        self.assertEqual([bill.details[0].fee_rule for bill in bills], [self.rule.name, new_rule.name])
        self.assertEqual([bill.total_amount for bill in bills], [48.39, 103.23])
        self.assertEqual(self.progress(relation), getdate("2025-01-31"))

    def test_nonoverlapping_assignment_does_not_generate_bill(self):
        relation = self.relation()
        self.make_assignment(start="2024-12-01", end="2024-12-31")
        self.assertEqual(self.generate()["generated"], 0)
        self.assertIsNone(self.progress(relation))
        self.assertEqual(self.bills(), [])

    def test_cancelled_relation_is_excluded(self):
        relation = self.relation().cancel()
        self.make_assignment(start="2025-01-01", end="2025-01-31")
        self.assertEqual(self.generate()["generated"], 0)
        self.assertIsNone(self.progress(relation))

    def test_cancelled_assignment_is_excluded(self):
        relation = self.relation()
        self.make_assignment(start="2025-01-01", end="2025-01-31").cancel()
        self.assertEqual(self.generate()["generated"], 0)
        self.assertIsNone(self.progress(relation))

    def test_future_relation_is_excluded_before_its_start(self):
        relation = self.relation(start="2025-02-01", end=None)
        self.make_assignment(start="2025-02-01")
        self.assertEqual(self.generate()["generated"], 0)
        self.assertIsNone(self.progress(relation))


class TestBillDeletion(PeriodTestCase):
    def prepare_two_drafts(self):
        relation = self.relation(end="2025-02-28")
        self.make_assignment(start="2025-01-01", end="2025-02-28")
        self.assertEqual(self.generate("2025-02-28")["generated"], 2)
        return relation, self.bills()

    def test_standard_delete_rejects_older_draft_and_preserves_progress(self):
        relation, bills = self.prepare_two_drafts()
        with self.assertRaisesRegex(frappe.ValidationError, "更晚"):
            frappe.delete_doc("Bill", bills[0].name)
        self.assertTrue(frappe.db.exists("Bill", bills[0].name))
        self.assertTrue(frappe.db.exists("Bill", bills[1].name))
        self.assertEqual(self.progress(relation), getdate("2025-02-28"))

    def test_delete_latest_then_oldest_rewinds_history_and_allows_regeneration(self):
        relation, bills = self.prepare_two_drafts()
        frappe.delete_doc("Bill", bills[1].name)
        self.assertEqual(self.progress(relation), getdate("2025-01-31"))
        frappe.delete_doc("Bill", bills[0].name)
        self.assertIsNone(self.progress(relation))
        self.assertEqual(self.generate("2025-02-28")["generated"], 2)

    def test_cancelled_newer_bill_does_not_block_older_draft_deletion(self):
        relation, bills = self.prepare_two_drafts()
        bills[1].submit().cancel()
        frappe.delete_doc("Bill", bills[0].name)
        self.assertIsNone(self.progress(relation))

    def test_deleting_cancelled_bill_does_not_rewind_regenerated_progress(self):
        relation, bills = self.prepare_two_drafts()
        bills[1].submit().cancel()
        self.assertEqual(self.generate("2025-02-28")["generated"], 1)
        frappe.delete_doc("Bill", bills[1].name)
        self.assertEqual(self.progress(relation), getdate("2025-02-28"))
        self.assertEqual(len(self.bills()), 2)

    def test_merged_bill_deletion_rewinds_all_affected_units(self):
        first_relation = self.relation(end="2025-02-28")
        self.make_assignment(start="2025-01-01", end="2025-02-28")
        other = self.make_unit("102", "住宅", self.group.name)
        second_relation = self.relation(end="2025-02-28", unit=other.name)
        self.make_assignment(unit=other.name, start="2025-01-01", end="2025-02-28")
        self.assertEqual(self.generate("2025-02-28", target=self.group.name)["generated"], 2)
        bills = self.bills()
        self.assertEqual([len(bill.details) for bill in bills], [2, 2])
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc("Bill", bills[0].name)
        frappe.delete_doc("Bill", bills[1].name)
        for relation in (first_relation, second_relation):
            self.assertEqual(self.progress(relation), getdate("2025-01-31"))
        frappe.delete_doc("Bill", bills[0].name)
        for relation in (first_relation, second_relation):
            self.assertIsNone(self.progress(relation))

    def test_unrelated_later_bill_does_not_block_deletion(self):
        relation = self.relation()
        self.make_assignment(start="2025-01-01", end="2025-01-31")
        self.generate()
        other = self.make_unit("102", "住宅", self.group.name)
        self.make_bill(unit=other.name, end="2025-02-28", submit=False)
        frappe.delete_doc("Bill", self.bills()[0].name)
        self.assertIsNone(self.progress(relation))
        self.assertEqual(len(self.bills()), 1)

    def assert_relation_progress_isolation(self, new_party):
        old = self.relation()
        new = self.relation(start="2025-02-01", end="2025-02-28", party=new_party)
        self.make_assignment(start="2025-01-01", end="2025-02-28")
        self.assertEqual(self.generate("2025-02-28")["generated"], 2)
        latest = [bill for bill in self.bills(new_party) if getdate(bill.period_start) == getdate("2025-02-01")][0]
        latest.submit().cancel()
        self.assertIsNone(self.progress(new))
        self.assertEqual(self.progress(old), getdate("2025-01-31"))
        self.assertEqual(self.generate("2025-02-28")["generated"], 1)
        latest = [bill for bill in self.bills(new_party) if getdate(bill.period_start) == getdate("2025-02-01")][0]
        frappe.delete_doc("Bill", latest.name)
        self.assertIsNone(self.progress(new))
        self.assertEqual(self.progress(old), getdate("2025-01-31"))

    def test_cancel_and_delete_keep_different_tenant_progress_separate(self):
        self.assert_relation_progress_isolation(self.other_party.name)

    def test_cancel_and_delete_keep_same_party_relation_windows_separate(self):
        self.assert_relation_progress_isolation(self.party.name)


class TestPropertyServerValidation(BusinessTestCase):
    def new_doc(self, doctype, unit=None, start="2025-01-01", end="2025-01-31"):
        unit = unit or self.unit.name
        data = {"doctype": doctype, "start_date": start, "end_date": end}
        if doctype == "Property Billing Relation":
            data.update(property_unit=unit, bill_to_party=self.party.name, relation_type="Owner")
        elif doctype == "Fee Assignment":
            data.update(property_unit=unit, fee_item=self.item.name, fee_rule=self.rule.name)
        elif doctype == "Lease":
            data.update(tenant_name=self.party.name, billing_cycle="按月",
                properties=[{"property_unit": unit, "rent_amount": 0}])
        else:
            data = {"doctype": "Bill", "bill_to_party": self.party.name,
                "period_start": start, "period_end": end,
                "details": [{"property_unit": unit, "fee_item": self.item.name, "amount": 100}]}
        return frappe.get_doc(data)

    def test_group_assets_rejected_by_all_property_transaction_documents(self):
        for doctype in ("Property Billing Relation", "Fee Assignment", "Lease", "Bill"):
            with self.subTest(doctype=doctype), self.assertRaisesRegex(frappe.ValidationError, "分组"):
                self.new_doc(doctype, unit=self.group.name).insert(ignore_permissions=True)

    def test_end_before_start_rejected_on_insert(self):
        for doctype in ("Property Billing Relation", "Fee Assignment", "Lease", "Bill"):
            with self.subTest(doctype=doctype), self.assertRaisesRegex(frappe.ValidationError, "结束日期"):
                self.new_doc(doctype, end="2024-12-31").insert()

    def test_missing_leaf_and_start_date_rejected_by_shared_validation(self):
        for doctype in ("Property Billing Relation", "Fee Assignment", "Lease", "Bill"):
            with self.subTest(doctype=doctype), self.assertRaises(frappe.ValidationError):
                self.new_doc(doctype, unit="UNIT-MISSING").validate()
            with self.subTest(doctype=doctype), self.assertRaises(frappe.ValidationError):
                self.new_doc(doctype, start=None).validate()

    def test_draft_submit_revalidates_group_asset_and_dates(self):
        for doctype in ("Property Billing Relation", "Fee Assignment"):
            draft = self.new_doc(doctype).insert()
            draft.property_unit = self.group.name
            with self.assertRaises(frappe.ValidationError):
                draft.submit()
            self.assertEqual(draft.reload().docstatus, 0)
            draft.end_date = "2024-12-31"
            with self.assertRaises(frappe.ValidationError):
                draft.submit()
            self.assertEqual(draft.reload().docstatus, 0)

    def test_submitted_updates_revalidate_date_range(self):
        for doctype in ("Property Billing Relation", "Fee Assignment", "Lease"):
            unit = self.make_unit(doctype, "住宅", self.group.name)
            doc = self.new_doc(doctype, unit=unit.name).insert().submit()
            doc.end_date = "2024-12-31"
            with self.assertRaisesRegex(frappe.ValidationError, "结束日期"):
                doc.save()
            self.assertEqual(getdate(doc.reload().end_date), getdate("2025-01-31"))

    def test_single_day_and_open_ended_dates_remain_valid(self):
        for start, end in (("2025-01-01", "2025-01-01"), ("2025-02-01", None)):
            for doctype in ("Property Billing Relation", "Fee Assignment"):
                doc = self.new_doc(doctype, start=start, end=end).insert().submit()
                self.assertEqual(doc.docstatus, 1)

    def test_owner_bulk_api_reports_invalid_rows_and_keeps_successes(self):
        result = bulk_create_owner_pbr([
            {"property_unit": self.group.name, "bill_to_party": self.party.name},
            {"property_unit": self.unit.name, "bill_to_party": self.party.name},
        ], "2025-01-01", "2025-01-31")
        self.assertEqual((result["created"], len(result["errors"])), (1, 1))
        self.assertFalse(frappe.db.exists("Property Billing Relation", {"property_unit": self.group.name}))
        result = bulk_create_owner_pbr([
            {"property_unit": self.unit.name, "bill_to_party": self.party.name},
        ], "2025-02-01", "2025-01-31")
        self.assertEqual((result["created"], len(result["errors"])), (0, 1))
        self.assertEqual(getdate(frappe.db.get_value("Property Billing Relation",
            {"property_unit": self.unit.name}, "end_date")), getdate("2025-01-31"))

    def csv_import(self, doctype, unit=None, end="2025-01-31"):
        from frappe.core.doctype.data_import.importer import Importer
        data = self.new_doc(doctype, unit=unit, end=end).as_dict()
        fields = ["property_unit", "start_date", "end_date"]
        fields += ["bill_to_party", "relation_type"] if doctype == "Property Billing Relation" else ["fee_item", "fee_rule"]
        import_doc = frappe.get_doc({
            "doctype": "Data Import", "reference_doctype": doctype,
            "import_type": "Insert New Records", "submit_after_import": 1, "mute_emails": 1,
        }).insert()
        with NamedTemporaryFile(mode="w", suffix=".csv", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerow(data)
            file.flush()
            importer = Importer(doctype, data_import=import_doc, file_path=file.name, console=True)
            self.addCleanup(setattr, frappe.flags, "in_import", frappe.flags.in_import)
            self.addCleanup(setattr, frappe.flags, "mute_emails", frappe.flags.mute_emails)
            importer.before_import()
            payloads = importer.import_file.get_payloads_for_import()
            self.assertEqual(len(payloads), 1)
            return importer.process_doc(payloads[0].doc)[0]

    def test_standard_csv_import_rejects_group_assets_and_reversed_dates(self):
        for doctype in ("Property Billing Relation", "Fee Assignment"):
            with self.subTest(doctype=doctype), self.assertRaisesRegex(frappe.ValidationError, "分组"):
                self.csv_import(doctype, unit=self.group.name)
            with self.subTest(doctype=doctype), self.assertRaisesRegex(frappe.ValidationError, "结束日期"):
                self.csv_import(doctype, end="2024-12-31")

    def test_standard_csv_import_still_creates_and_submits_valid_leaf_documents(self):
        for doctype in ("Property Billing Relation", "Fee Assignment"):
            doc = self.csv_import(doctype)
            self.assertEqual((doc.property_unit, doc.docstatus), (self.unit.name, 1))
