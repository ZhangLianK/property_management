import json
import sqlite3
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import frappe

from property_management import install


class TestFeeRuleInitialization(TestCase):
	def setUp(self):
		self.rules = {}
		self.next_name = 0
		self.defaults = deepcopy(install.FEE_RULES)
		self.addCleanup(setattr, install, "FEE_RULES", deepcopy(self.defaults))
		for method, replacement in (("get_all", self._get_all), ("get_doc", self._get_doc)):
			patcher = patch.object(install.frappe, method, side_effect=replacement)
			patcher.start()
			self.addCleanup(patcher.stop)

	def _store_rule(self, rule, name=None, status="Active"):
		self.next_name += 1
		name = name or f"TEST-RULE-{self.next_name}"
		doc = deepcopy(rule)
		doc.update(name=name, doctype="Fee Rule", status=status)
		doc["unit_price"] = Decimal(str(doc.get("unit_price") or 0))
		for tier in doc.setdefault("tiers", []):
			for field in ("min_value", "max_value", "unit_price"):
				tier[field] = Decimal(str(tier.get(field) or 0))
		self.rules[name] = doc
		return name

	def _get_all(self, doctype, filters, pluck):
		self.assertEqual(doctype, "Fee Rule")
		self.assertEqual(pluck, "name")
		return [
			name for name, rule in self.rules.items()
			if all(rule.get(key) == value for key, value in filters.items())
		]

	def _get_doc(self, doctype_or_data, name=None):
		if name is not None:
			self.assertEqual(doctype_or_data, "Fee Rule")
			return frappe._dict(deepcopy(self.rules[name]))
		data = doctype_or_data
		self.assertEqual(data["doctype"], "Fee Rule")
		return _NewFeeRule(data, self._store_rule)

	def test_repeated_initialization_preserves_all_defaults_and_tiers(self):
		install.create_fee_rules()
		first_run = deepcopy(self.rules)
		install.create_fee_rules()
		self.assertEqual(len(self.rules), 8)
		self.assertEqual(sum(len(rule["tiers"]) for rule in self.rules.values()), 6)
		self.assertEqual(self.rules, first_run)
		self.assertEqual(install.FEE_RULES, self.defaults)

	def test_only_missing_rule_is_added_and_custom_rule_is_preserved(self):
		for rule in self.defaults[:-1]:
			self._store_rule(rule)
		custom = {**self.defaults[0], "unit_price": 3.8, "remark": "自定义规则"}
		self._store_rule(custom, name="CUSTOM-RULE")
		before = deepcopy(self.rules)
		install.create_fee_rules()
		self.assertEqual(len(self.rules), 9)
		for name, rule in before.items():
			self.assertEqual(self.rules[name], rule)
		prices = sorted(float(rule["unit_price"]) for rule in self.rules.values() if rule["fee_item"] == "物业费")
		self.assertEqual(prices, [2.5, 3.8, 5.0])

	def test_inactive_existing_rule_and_its_identity_are_preserved(self):
		for index, rule in enumerate(self.defaults):
			self._store_rule(rule, name=f"EXISTING-{index}", status="Inactive")
		before = deepcopy(self.rules)
		referenced_name = "EXISTING-0"
		install.create_fee_rules()
		self.assertEqual(self.rules, before)
		self.assertEqual(self.rules[referenced_name]["status"], "Inactive")

	def test_different_tier_price_does_not_replace_existing_rule(self):
		custom = deepcopy(self.defaults[4])
		custom["tiers"][0]["unit_price"] = 3.1
		self._store_rule(custom, name="LINKED-WATER-RULE")
		before = deepcopy(self.rules["LINKED-WATER-RULE"])
		install.create_fee_rules()
		self.assertEqual(len(self.rules), 9)
		self.assertEqual(self.rules["LINKED-WATER-RULE"], before)
		self.assertEqual(sum(rule["fee_item"] == "水费" for rule in self.rules.values()), 2)

	def test_tier_bounds_and_order_are_part_of_rule_identity(self):
		for change in ("bounds", "order"):
			with self.subTest(change=change):
				self.rules.clear()
				custom = deepcopy(self.defaults[4])
				if change == "bounds":
					custom["tiers"][0]["max_value"] = 4
				else:
					custom["tiers"].reverse()
				self._store_rule(custom)
				install.create_fee_rules()
				self.assertEqual(len(self.rules), 9)

	def test_incomplete_tiers_are_preserved_and_complete_default_is_added(self):
		custom = deepcopy(self.defaults[4])
		custom["tiers"] = custom["tiers"][:2]
		self._store_rule(custom, name="INCOMPLETE-WATER")
		before = deepcopy(self.rules["INCOMPLETE-WATER"])
		install.create_fee_rules()
		self.assertEqual(len(self.rules), 9)
		self.assertEqual(self.rules["INCOMPLETE-WATER"], before)
		water_rows = sorted(len(rule["tiers"]) for rule in self.rules.values() if rule["fee_item"] == "水费")
		self.assertEqual(water_rows, [2, 3])


class TestPropertyUnitInitialization(TestCase):
	def setUp(self):
		self.units = {}
		self.next_name = 0
		database = SimpleNamespace(get_value=self._get_value, exists=self._exists)
		for method, replacement in (("db", database), ("get_doc", self._get_doc)):
			patcher = patch.object(install.frappe, method, replacement)
			patcher.start()
			self.addCleanup(patcher.stop)

	def _store_unit(self, data, set_name=None):
		self.next_name += 1
		name = set_name or f"TEST-UNIT-{self.next_name}"
		doc = deepcopy(data)
		doc.update(name=name, doctype="Property Unit")
		doc.setdefault("status", "Active")
		self.units[name] = doc
		return name

	def _get_value(self, doctype, filters, fieldname):
		self.assertEqual(doctype, "Property Unit")
		for unit in self.units.values():
			if all(self._matches(unit.get(field), value) for field, value in filters.items()):
				return unit[fieldname]
		return None

	def _matches(self, actual, expected):
		if isinstance(expected, list):
			self.assertEqual(expected, ["is", "not set"])
			return actual in (None, "")
		return actual == expected

	def _exists(self, doctype, name):
		self.assertEqual(doctype, "Property Unit")
		return name in self.units

	def _get_doc(self, data):
		self.assertEqual(data["doctype"], "Property Unit")
		return _NewPropertyUnit(data, self._store_unit)

	def test_existing_asset_identity_status_and_custom_fields_are_preserved(self):
		existing = self._store_unit({
			"unit_name": "101室", "node_type": "住宅", "community": "COMMUNITY-A",
			"parent_property_unit": "BUILDING-A", "area": 105,
			"property_owner": "OWNER-A", "status": "Inactive",
		})
		before = deepcopy(self.units)
		name = install._get_or_create_unit("101室", "住宅", "COMMUNITY-A", "BUILDING-A", area=90)
		self.assertEqual(name, existing)
		self.assertEqual(self.units, before)

	def test_same_name_in_another_building_is_not_reused(self):
		existing = self._store_unit({
			"unit_name": "101室", "node_type": "住宅", "community": "COMMUNITY-A",
			"parent_property_unit": "BUILDING-OTHER",
		})
		name = install._get_or_create_unit("101室", "住宅", "COMMUNITY-A", "BUILDING-A")
		self.assertNotEqual(name, existing)
		self.assertEqual(len(self.units), 2)
		self.assertEqual(self.units[name]["parent_property_unit"], "BUILDING-A")

	def test_same_name_in_another_community_is_not_reused(self):
		existing = self._store_unit({
			"unit_name": "同名小区", "node_type": "小区", "community": "COMMUNITY-OTHER",
			"parent_property_unit": "PROJECT-A",
		})
		name = install._get_or_create_unit("同名小区", "小区", "COMMUNITY-A", "PROJECT-A")
		self.assertNotEqual(name, existing)
		self.assertEqual(len(self.units), 2)
		self.assertEqual(self.units[name]["community"], "COMMUNITY-A")

	def test_asset_name_and_node_type_remain_part_of_identity(self):
		for name, node_type in (("102室", "住宅"), ("101室", "商铺")):
			with self.subTest(name=name, node_type=node_type):
				self.units.clear()
				existing = self._store_unit({
					"unit_name": "101室", "node_type": "住宅", "community": "COMMUNITY-A",
					"parent_property_unit": "BUILDING-A",
				})
				created = install._get_or_create_unit(name, node_type, "COMMUNITY-A", "BUILDING-A")
				self.assertNotEqual(created, existing)
				self.assertEqual(len(self.units), 2)

	def test_blank_links_match_null_or_empty_values_without_matching_other_scopes(self):
		for stored_blank, requested_blank in ((None, ""), ("", None)):
			with self.subTest(stored_blank=stored_blank, requested_blank=requested_blank):
				self.units.clear()
				self._store_unit({
					"unit_name": "同名项目", "node_type": "项目", "community": "COMMUNITY-A",
					"parent_property_unit": "OTHER-ROOT",
				})
				existing = self._store_unit({
					"unit_name": "同名项目", "node_type": "项目", "community": stored_blank,
					"parent_property_unit": stored_blank,
				})
				created = install._get_or_create_unit("同名项目", "项目", requested_blank, requested_blank)
				self.assertEqual(created, existing)
				self.assertEqual(len(self.units), 2)

	def test_example_tree_is_isolated_from_foreign_assets_and_repeatable(self):
		foreign = self._store_unit({
			"unit_name": "1号楼", "node_type": "楼栋", "community": "COMMUNITY-OTHER",
			"parent_property_unit": "OTHER-COMMUNITY-NODE", "status": "Inactive",
		})
		before_foreign = deepcopy(self.units[foreign])
		install._create_property_unit_tree()
		self.assertEqual(len(self.units), 20)
		self.assertEqual(self.units[foreign], before_foreign)
		for name, unit in self.units.items():
			if name != foreign:
				self.assertNotEqual(unit.get("parent_property_unit"), foreign)
		first_run = deepcopy(self.units)
		install._create_property_unit_tree()
		self.assertEqual(self.units, first_run)

	def test_example_tree_only_fills_a_missing_asset(self):
		install._create_property_unit_tree()
		missing = next(name for name, unit in self.units.items() if unit["unit_name"] == "1号楼101室")
		del self.units[missing]
		before = deepcopy(self.units)
		install._create_property_unit_tree()
		self.assertEqual(len(self.units), 19)
		for name, unit in before.items():
			self.assertEqual(self.units[name], unit)


class TestInitializationTransactions(TestCase):
	def setUp(self):
		self.database = _InitializationDatabase()
		self.addCleanup(self.database.connection.close)
		self.defaults = deepcopy(install.FEE_RULES)
		self.addCleanup(setattr, install, "FEE_RULES", deepcopy(self.defaults))
		self.database.insert({
			"doctype": "Installed Applications", "name": "property_management",
			"version": "existing-version",
		})
		self.database.insert({
			"doctype": "Fee Item", "fee_name": "物业费",
			"status": "Inactive", "unit_of_measure": "用户设置的单位",
		})
		self.database.insert({"doctype": "Fee Rule", "status": "Inactive", **self.defaults[0]})
		self.database.insert({
			"doctype": "Property Unit", "unit_name": "已有真实资产",
			"node_type": "住宅", "community": "REAL-COMMUNITY",
			"parent_property_unit": "REAL-BUILDING", "property_owner": "REAL-OWNER",
		})
		self.database.connection.commit()
		self.before = self.database.snapshot()
		for method, replacement in (
			("db", self.database), ("get_doc", self._get_doc), ("get_all", self.database.get_all),
		):
			patcher = patch.object(install.frappe, method, replacement)
			patcher.start()
			self.addCleanup(patcher.stop)

	def _get_doc(self, doctype_or_data, name=None):
		if name is not None:
			return frappe._dict(self.database.get_record(doctype_or_data, name))
		return _NewInitializationDocument(doctype_or_data, self.database)

	def _assert_complete_initialization(self):
		for doctype, expected in (
			("Fee Item", 7), ("Fee Rule", 8), ("Fee Rule Tier", 6),
			("Property Project", 1), ("Community", 1), ("Property Unit", 20),
		):
			self.assertEqual(len(self.database.get_all(doctype, {}, "name")), expected, doctype)
		for key, value in self.before.items():
			self.assertEqual(self.database.snapshot()[key], value)

	def test_success_leaves_commit_to_caller_and_preserves_existing_records(self):
		install.after_install()
		self._assert_complete_initialization()
		self.assertEqual(self.database.commits, 0)
		self.assertEqual(self.database.rollbacks, 0)
		self.assertTrue(self.database.connection.in_transaction)
		self.database.commit()
		self.assertEqual(self.database.commits, 1)
		self._assert_complete_initialization()

	def test_failure_in_each_stage_rolls_back_all_new_data_and_propagates_error(self):
		for doctype in ("Fee Item", "Fee Rule", "Fee Rule Tier", "Property Project", "Community", "Property Unit"):
			with self.subTest(doctype=doctype):
				self.database.fail_doctype = doctype
				with self.assertRaises(RuntimeError) as caught:
					install.after_install()
				self.assertIs(caught.exception, self.database.failure)
				self.assertEqual(self.database.snapshot(), self.before)
				self.assertEqual(self.database.commits, 0)
				self.assertEqual(install.FEE_RULES, self.defaults)
		self.assertEqual(self.database.rollbacks, 6)

	def test_retry_after_failure_creates_complete_data_without_duplicates(self):
		self.database.fail_doctype = "Property Unit"
		with self.assertRaises(RuntimeError):
			install.after_install()
		self.assertEqual(self.database.snapshot(), self.before)
		self.database.fail_doctype = None
		install.after_install()
		self._assert_complete_initialization()
		first_success = self.database.snapshot()
		install.after_install()
		self.assertEqual(self.database.snapshot(), first_success)
		self.database.commit()

	def test_caller_can_roll_back_successful_initialization_before_committing(self):
		install.after_install()
		self._assert_complete_initialization()
		self.database.rollback()
		self.assertEqual(self.database.snapshot(), self.before)

	def test_helpers_do_not_commit_partial_initialization(self):
		install.create_fee_items()
		install.create_fee_rules()
		install.create_sample_data()
		self._assert_complete_initialization()
		self.assertEqual(self.database.commits, 0)
		self.database.rollback()
		self.assertEqual(self.database.snapshot(), self.before)

	def test_caller_commit_after_caught_failure_cannot_persist_partial_seed_data(self):
		self.database.fail_doctype = "Property Unit"
		with self.assertRaises(RuntimeError):
			install.after_install()
		self.database.insert({"doctype": "Caller Work", "name": "other-work"})
		self.database.commit()
		actual = self.database.snapshot()
		del actual[("Caller Work", "other-work")]
		self.assertEqual(actual, self.before)


class _InitializationDatabase:
	"""Use real in-memory SQL transactions with a minimal document adapter."""

	def __init__(self):
		self.connection = sqlite3.connect(":memory:")
		self.connection.execute(
			"CREATE TABLE records (doctype TEXT, name TEXT, payload TEXT, PRIMARY KEY (doctype, name))"
		)
		self.connection.commit()
		self.commits = 0
		self.rollbacks = 0
		self.fail_doctype = None
		self.failure = RuntimeError("simulated initialization failure")

	def insert(self, data, set_name=None):
		doc = deepcopy(data)
		doctype = doc["doctype"]
		name = set_name or doc.get("name")
		if not name:
			name_field = {"Fee Item": "fee_name", "Property Project": "project_code", "Community": "community_code"}.get(doctype)
			name = doc.get(name_field) if name_field else None
		if not name:
			name = f"TEST-TXN-{len(self.snapshot()) + 1}"
		doc["name"] = name
		if doctype == "Fee Rule":
			doc.setdefault("tiers", [])
		self.connection.execute(
			"INSERT INTO records (doctype, name, payload) VALUES (?, ?, ?)",
			(doctype, name, json.dumps(doc, ensure_ascii=False)),
		)
		if doctype == self.fail_doctype:
			if doctype != "Property Unit" or doc.get("unit_name") == "1号楼201室":
				raise self.failure
		if doctype == "Fee Rule":
			for tier in doc["tiers"]:
				self.insert({"doctype": "Fee Rule Tier", "parent": name, **tier})
		return name

	def get_record(self, doctype, name):
		row = self.connection.execute(
			"SELECT payload FROM records WHERE doctype = ? AND name = ?", (doctype, name)
		).fetchone()
		return json.loads(row[0])

	def get_all(self, doctype, filters, pluck):
		rows = self.connection.execute("SELECT payload FROM records WHERE doctype = ?", (doctype,))
		result = []
		for row in rows:
			doc = json.loads(row[0])
			if all(self._matches(doc.get(key), value) for key, value in filters.items()):
				result.append(doc[pluck])
		return result

	@staticmethod
	def _matches(actual, expected):
		if expected == ["is", "not set"]:
			return actual in (None, "")
		return actual == expected

	def get_value(self, doctype, filters, fieldname):
		values = self.get_all(doctype, filters, fieldname)
		return values[0] if values else None

	def exists(self, doctype, name):
		return self.connection.execute(
			"SELECT 1 FROM records WHERE doctype = ? AND name = ?", (doctype, name)
		).fetchone() is not None

	def snapshot(self):
		return {
			(doctype, name): json.loads(payload)
			for doctype, name, payload in self.connection.execute("SELECT doctype, name, payload FROM records")
		}

	def commit(self):
		self.commits += 1
		self.connection.commit()

	def rollback(self):
		self.rollbacks += 1
		self.connection.rollback()


class _NewInitializationDocument:
	def __init__(self, data, database):
		self.data = data
		self.database = database

	def append(self, field, row):
		self.data.setdefault(field, []).append(row)

	def insert(self, ignore_permissions, set_name=None):
		self.name = self.database.insert(self.data, set_name=set_name)
		return self


class _NewPropertyUnit:
	def __init__(self, data, store):
		self.data = data
		self.store = store

	def insert(self, ignore_permissions, set_name=None):
		self.name = self.store(self.data, set_name=set_name)
		return self


class _NewFeeRule:
	def __init__(self, data, store):
		self.data = data
		self.store = store

	def append(self, field, row):
		self.data.setdefault(field, []).append(row)

	def insert(self, ignore_permissions):
		self.store(self.data)
		# Simulate document creation assigning metadata to the provided child rows.
		for index, tier in enumerate(self.data.get("tiers", []), 1):
			tier["idx"] = index
