from unittest import TestCase
from uuid import uuid4

import frappe
from frappe.desk.treeview import get_all_nodes

from property_management.overrides.treeview import get_children


TREE_METHOD = "property_management.overrides.treeview.get_children"


class TestPropertyUnitTreeView(TestCase):
	"""Exercise tree loading against a real site; roll back every fixture."""

	def setUp(self):
		if not getattr(frappe.local, "site", None) or not getattr(frappe.local, "db", None):
			self.skipTest("Requires an initialized Frappe site and database")
		previous_user = frappe.session.user
		previous_in_test = frappe.flags.in_test
		self.addCleanup(frappe.set_user, previous_user)
		self.addCleanup(setattr, frappe.flags, "in_test", previous_in_test)
		self.addCleanup(frappe.db.rollback)
		frappe.set_user("Administrator")
		frappe.flags.in_test = True
		self.prefix = "树加载测试-" + uuid4().hex[:8]
		self.project = self.make_unit("项目", "项目")

	def make_unit(self, label, node_type, parent=None):
		return frappe.get_doc({
			"doctype": "Property Unit", "unit_name": self.prefix + label,
			"node_type": node_type, "parent_property_unit": parent, "status": "Active",
		}).insert(ignore_permissions=True)

	def values(self, parent):
		return [row.value for row in get_children("Property Unit", parent)]

	def test_roots_include_null_and_empty_parents(self):
		blank_root = self.make_unit("空父节点", "项目")
		frappe.db.set_value("Property Unit", self.project.name, "parent_property_unit", None)
		frappe.db.set_value("Property Unit", blank_root.name, "parent_property_unit", "")
		child = self.make_unit("楼栋", "楼栋", self.project.name)
		roots = self.values("")
		self.assertIn(self.project.name, roots)
		self.assertIn(blank_root.name, roots)
		self.assertNotIn(child.name, roots)
		self.assertEqual(self.values(None), roots)

	def test_direct_children_titles_order_and_cancelled_nodes(self):
		building = self.make_unit("A楼", "楼栋", self.project.name)
		room = self.make_unit("B房间", "住宅", self.project.name)
		grandchild = self.make_unit("101", "住宅", building.name)
		cancelled = self.make_unit("已取消", "住宅", self.project.name)
		frappe.db.set_value("Property Unit", cancelled.name, "docstatus", 2)
		rows = get_children("Property Unit", self.project.name)
		self.assertEqual([row.value for row in rows], [building.name, room.name])
		self.assertEqual([row.title for row in rows], [building.full_path, room.full_path])
		self.assertEqual([row.expandable for row in rows], [1, 0])
		self.assertEqual(self.values(building.name), [grandchild.name])
		self.assertEqual(self.values(room.name), [])
		self.assertEqual(self.values("unknown-parent-'"), [])

	def test_more_than_twenty_children_and_expand_all_are_complete(self):
		rooms = [self.make_unit(str(i).zfill(2), "住宅", self.project.name) for i in range(23)]
		building = self.make_unit("楼栋", "楼栋", self.project.name)
		grandchild = self.make_unit("101", "住宅", building.name)
		self.assertEqual(set(self.values(self.project.name)), {r.name for r in rooms} | {building.name})
		groups = get_all_nodes("Property Unit", self.project.name, self.project.name, TREE_METHOD)
		loaded = {row["value"] for group in groups for row in group["data"]}
		self.assertEqual(loaded, {r.name for r in rooms} | {building.name, grandchild.name})

	def test_tree_loading_reflects_moves_and_deletions(self):
		building_a = self.make_unit("A楼", "楼栋", self.project.name)
		building_b = self.make_unit("B楼", "楼栋", self.project.name)
		room = self.make_unit("101", "住宅", building_a.name)
		self.assertEqual(self.values(building_a.name), [room.name])
		room.parent_property_unit = building_b.name
		room.save(ignore_permissions=True)
		self.assertEqual(self.values(building_a.name), [])
		self.assertEqual(self.values(building_b.name), [room.name])
		self.assertEqual(get_children("Property Unit", building_b.name)[0].title, room.full_path)
		frappe.delete_doc("Property Unit", room.name)
		self.assertEqual(self.values(building_b.name), [])

	def test_tree_loading_enforces_read_permissions(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			get_children("Property Unit", self.project.name)

	def test_standard_tree_endpoint_is_not_globally_overridden(self):
		method = "frappe.desk.treeview.get_children"
		self.assertEqual(frappe.override_whitelisted_method(method), method)
