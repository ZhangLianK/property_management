from copy import deepcopy
from unittest import TestCase
from uuid import uuid4

import frappe
from frappe.utils.nestedset import NestedSetChildExistsError, NestedSetRecursionError, get_descendants_of

from property_management.patches.rebuild_property_unit_tree import execute as rebuild_existing_tree


class TestPropertyUnitTree(TestCase):
	"""Exercise real document lifecycle hooks on an initialized Frappe site."""

	def setUp(self):
		if not getattr(frappe.local, "site", None) or not getattr(frappe.local, "db", None):
			self.skipTest("Requires an initialized Frappe site and database")
		previous = frappe.flags.in_test
		frappe.flags.in_test = True
		self.addCleanup(setattr, frappe.flags, "in_test", previous)
		self.addCleanup(frappe.db.rollback)
		self.prefix = "索引测试-" + uuid4().hex[:8]
		parent = "UNIT-0000" if frappe.db.exists("Property Unit", "UNIT-0000") else None
		self.project = self.make_unit("项目", "项目", parent)
		self.building_a = self.make_unit("A楼", "楼栋", self.project.name)
		self.building_b = self.make_unit("B楼", "楼栋", self.project.name)

	def make_unit(self, label, node_type, parent=None):
		return frappe.get_doc({
			"doctype": "Property Unit", "unit_name": self.prefix + label,
			"node_type": node_type, "parent_property_unit": parent,
			"status": "Active", "area": 90 if node_type == "住宅" else 0,
		}).insert(ignore_permissions=True)

	def assert_tree_valid(self):
		rows = frappe.get_all("Property Unit", fields=["name", "parent_property_unit", "old_parent", "lft", "rgt"])
		by_name = {row.name: row for row in rows}
		endpoints = []
		for row in rows:
			self.assertGreater(row.lft, 0, row.name)
			self.assertGreater(row.rgt, row.lft, row.name)
			self.assertEqual(row.old_parent or "", row.parent_property_unit or "", row.name)
			endpoints.extend((row.lft, row.rgt))
			if row.parent_property_unit:
				parent = by_name[row.parent_property_unit]
				self.assertLess(parent.lft, row.lft, row.name)
				self.assertLess(row.rgt, parent.rgt, row.name)
		self.assertEqual(sorted(endpoints), list(range(1, 2 * len(rows) + 1)))

	def test_insert_maintains_indexes_and_descendant_queries(self):
		room = self.make_unit("101", "住宅", self.building_a.name)
		self.assert_tree_valid()
		self.assertEqual(get_descendants_of("Property Unit", self.building_a.name, ignore_permissions=True), [room.name])

	def test_move_leaf_updates_indexes_and_full_address(self):
		room = self.make_unit("101", "住宅", self.building_a.name)
		room.parent_property_unit = self.building_b.name
		room.save(ignore_permissions=True)
		self.assert_tree_valid()
		self.assertEqual(get_descendants_of("Property Unit", self.building_a.name, ignore_permissions=True), [])
		self.assertEqual(get_descendants_of("Property Unit", self.building_b.name, ignore_permissions=True), [room.name])
		self.assertEqual(room.full_path, " > ".join((self.project.unit_name, self.building_b.unit_name, room.unit_name)))

	def test_move_subtree_updates_descendants_and_their_addresses(self):
		group = self.make_unit("1单元", "单元", self.building_a.name)
		room = self.make_unit("101", "住宅", group.name)
		# Keep the parent's original object to exercise indexes made stale by the child insert.
		group.parent_property_unit = self.building_b.name
		group.save(ignore_permissions=True)
		self.assert_tree_valid()
		self.assertEqual(set(get_descendants_of("Property Unit", self.building_b.name, ignore_permissions=True)), {group.name, room.name})
		self.assertEqual(get_descendants_of("Property Unit", self.building_a.name, ignore_permissions=True), [])
		room.reload()
		self.assertEqual(room.full_path, " > ".join((self.project.unit_name, self.building_b.unit_name, group.unit_name, room.unit_name)))

	def test_delete_leaf_and_empty_group_maintains_indexes(self):
		room = self.make_unit("101", "住宅", self.building_a.name)
		frappe.delete_doc("Property Unit", room.name)
		self.assertFalse(frappe.db.exists("Property Unit", room.name))
		self.assert_tree_valid()
		frappe.delete_doc("Property Unit", self.building_a.name)
		self.assertFalse(frappe.db.exists("Property Unit", self.building_a.name))
		self.assert_tree_valid()

	def test_nonempty_group_cannot_be_deleted(self):
		room = self.make_unit("101", "住宅", self.building_a.name)
		with self.assertRaises(NestedSetChildExistsError):
			frappe.delete_doc("Property Unit", self.building_a.name)
		self.assertTrue(frappe.db.exists("Property Unit", room.name))
		self.assertTrue(frappe.db.exists("Property Unit", self.building_a.name))
		self.assert_tree_valid()

	def test_move_and_address_changes_can_be_rolled_back_together(self):
		group = self.make_unit("1单元", "单元", self.building_a.name)
		self.make_unit("101", "住宅", group.name)
		before = deepcopy(frappe.get_all("Property Unit", fields=["*"], order_by="name"))
		frappe.db.savepoint("property_unit_move_test")
		group.parent_property_unit = self.building_b.name
		group.save(ignore_permissions=True)
		frappe.db.rollback(save_point="property_unit_move_test")
		self.assertEqual(frappe.get_all("Property Unit", fields=["*"], order_by="name"), before)
		self.assert_tree_valid()

	def test_move_under_own_descendant_is_rejected(self):
		room = self.make_unit("101", "住宅", self.building_a.name)
		frappe.db.savepoint("property_unit_invalid_move")
		self.building_a.parent_property_unit = room.name
		with self.assertRaises(NestedSetRecursionError):
			self.building_a.save(ignore_permissions=True)
		frappe.db.rollback(save_point="property_unit_invalid_move")
		self.assert_tree_valid()

	def test_installation_mode_also_creates_indexes(self):
		previous = frappe.flags.in_install
		frappe.flags.in_install = "property_management"
		try:
			root = self.make_unit("安装根", "项目")
			self.make_unit("安装房间", "住宅", root.name)
		finally:
			frappe.flags.in_install = previous
		self.assert_tree_valid()

	def test_upgrade_patch_repairs_indexes_without_changing_business_fields(self):
		before = frappe.get_all("Property Unit", fields=["*"], order_by="name")
		unit = frappe.qb.DocType("Property Unit")
		frappe.qb.update(unit).set(unit.lft, 0).set(unit.rgt, 0).set(unit.old_parent, "").run()
		rebuild_existing_tree()
		self.assert_tree_valid()
		after = frappe.get_all("Property Unit", fields=["*"], order_by="name")
		for records in (before, after):
			for row in records:
				for field in ("lft", "rgt", "old_parent"):
					row.pop(field, None)
		self.assertEqual(after, before)
