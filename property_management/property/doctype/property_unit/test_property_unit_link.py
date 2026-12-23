from unittest import TestCase
from uuid import uuid4

import frappe
from frappe.client import validate_link_and_fetch
from frappe.desk.search import search_link


QUERY_PREFIX = "property_management.property.doctype.property_unit.property_unit."


class TestPropertyUnitLinks(TestCase):
	"""Use the same search and validation endpoints as the v16 Link control."""

	def setUp(self):
		if not getattr(frappe.local, "site", None) or not getattr(frappe.local, "db", None):
			self.skipTest("Requires an initialized Frappe site and database")
		self.addCleanup(frappe.set_user, frappe.session.user)
		self.addCleanup(setattr, frappe.flags, "in_test", frappe.flags.in_test)
		self.addCleanup(frappe.db.rollback)
		frappe.set_user("Administrator")
		frappe.flags.in_test = True
		self.prefix = "选择测试-" + uuid4().hex[:8]
		self.project = self.make_unit("项目", "项目")
		self.building = self.make_unit("A楼", "楼栋", self.project.name)
		self.room = self.make_unit("101室", "住宅", self.building.name)

	def make_unit(self, label, node_type, parent=None):
		return frappe.get_doc({
			"doctype": "Property Unit", "unit_name": self.prefix + label,
			"node_type": node_type, "parent_property_unit": parent, "status": "Active",
		}).insert(ignore_permissions=True)

	def search(self, suffix, txt=None, filters=None):
		return search_link("Property Unit", self.prefix if txt is None else txt,
			query=QUERY_PREFIX + suffix, filters=filters,
			reference_doctype="Property Billing Relation", link_fieldname="property_unit")

	def validate(self, suffix, name, filters=None):
		return validate_link_and_fetch("Property Unit", name,
			query=QUERY_PREFIX + suffix, filters=filters, fields_to_fetch=["full_path"],
			reference_doctype="Property Billing Relation", link_fieldname="property_unit")

	def test_selected_leaf_validates_by_its_document_name(self):
		rows = self.search("search_leaf_units")
		self.assertEqual([row["value"] for row in rows], [self.room.name])
		self.assertEqual(rows[0]["label"], self.room.full_path)
		validated = self.validate("search_leaf_units", rows[0]["value"])
		self.assertEqual(validated["name"], self.room.name)
		self.assertEqual(validated["full_path"], self.room.full_path)

	def test_number_and_ancestor_address_are_both_searchable(self):
		for text in (self.room.name, self.room.name.lower(), self.building.unit_name, self.room.full_path):
			self.assertEqual([row["value"] for row in self.search("search_leaf_units", text)], [self.room.name])

	def test_group_and_node_type_queries_validate_selected_names(self):
		groups = self.search("search_group_units")
		self.assertEqual({row["value"] for row in groups}, {self.project.name, self.building.name})
		for row in groups:
			self.assertEqual(self.validate("search_group_units", row["value"])["name"], row["value"])
		filters = {"node_type": "楼栋"}
		buildings = self.search("search_units_by_node_type", filters=filters)
		self.assertEqual([row["value"] for row in buildings], [self.building.name])
		self.assertEqual(self.validate("search_units_by_node_type", self.building.name, filters)["name"], self.building.name)

	def test_invalid_names_and_wrong_node_kinds_remain_rejected(self):
		self.assertEqual(self.validate("search_leaf_units", self.building.name), {})
		self.assertEqual(self.validate("search_group_units", self.room.name), {})
		self.assertEqual(self.validate("search_units_by_node_type", self.room.name, {"node_type": "楼栋"}), {})
		self.assertEqual(self.validate("search_leaf_units", "UNIT-NONEXISTENT"), {})
		self.assertEqual(self.validate("search_group_units", "UNIT-0000"), {})
