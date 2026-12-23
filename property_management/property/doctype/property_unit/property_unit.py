from uuid import uuid4

import frappe
from frappe.utils.nestedset import NestedSet


GROUP_NODE_TYPES = {"项目", "小区", "楼栋", "单元"}


class PropertyUnit(NestedSet):
	def validate(self):
		self.is_group = 1 if self.node_type in GROUP_NODE_TYPES else 0

	def before_save(self):
		previous = self.get_doc_before_save()
		if previous:
			# Child inserts can change these fields without changing the parent's modified time.
			for field in ("lft", "rgt", "old_parent"):
				self.set(field, previous.get(field))
		self.full_path = _compute_full_path(self.name, self.unit_name, self.parent_property_unit)

	def on_update(self):
		old_parent = self.get_doc_before_save()
		parent_changed = old_parent and old_parent.get("parent_property_unit") != self.parent_property_unit
		# NestedSet reloads the document, so capture the previous parent first.
		super().on_update()
		if parent_changed:
			_cascade_update_full_path(self.name)

	def after_rename(self, old_name, new_name, merge=False):
		super().after_rename(old_name, new_name, merge=merge)
		_cascade_update_full_path(new_name)


def _compute_full_path(name, unit_name, parent):
	"""Traverse ancestors and return full path like '项目A > 小区B > 1号楼'."""
	all_nodes = frappe.db.get_all(
		"Property Unit",
		fields=["name", "unit_name", "parent_property_unit"],
	)
	name_map = {r.name: r.unit_name for r in all_nodes}
	parent_map = {r.name: r.parent_property_unit for r in all_nodes}

	# use current (unsaved) values for self
	name_map[name] = unit_name
	parent_map[name] = parent

	parts = []
	cur = name
	visited = set()
	while cur and cur != "UNIT-0000" and cur not in visited:
		visited.add(cur)
		parts.append(name_map.get(cur, cur))
		cur = parent_map.get(cur)
	parts.reverse()
	return " > ".join(parts)


def _cascade_update_full_path(root_name):
	"""Recompute full_path for root_name and all its descendants."""
	from frappe.utils.nestedset import get_descendants_of
	descendants = get_descendants_of("Property Unit", root_name, ignore_permissions=True) or []
	targets = [root_name] + list(descendants)

	all_nodes = frappe.db.get_all(
		"Property Unit",
		fields=["name", "unit_name", "parent_property_unit"],
	)
	name_map = {r.name: r.unit_name for r in all_nodes}
	parent_map = {r.name: r.parent_property_unit for r in all_nodes}

	def build_path(name):
		parts = []
		cur = name
		visited = set()
		while cur and cur != "UNIT-0000" and cur not in visited:
			visited.add(cur)
			parts.append(name_map.get(cur, cur))
			cur = parent_map.get(cur)
		parts.reverse()
		return " > ".join(parts)

	for node_name in targets:
		path = build_path(node_name)
		frappe.db.set_value("Property Unit", node_name, "full_path", path, update_modified=False)


@frappe.whitelist()
def backfill_full_path():
	"""One-time backfill: compute and save full_path for all Property Units."""
	_cascade_update_full_path("UNIT-0000")
	return "done"


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_group_units(doctype, txt, searchfield, start, page_len, filters):
	"""Link search for group Property Units, with full ancestor path."""
	return _search_units(txt, start, page_len, is_group=1)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_leaf_units(doctype, txt, searchfield, start, page_len, filters):
	"""Link search for leaf Property Units, with full ancestor path."""
	return _search_units(txt, start, page_len, is_group=0)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_units_by_node_type(doctype, txt, searchfield, start, page_len, filters):
	"""Link search filtered by node_type, with full ancestor path.
	Pass node_type via filters, e.g. filters={'node_type': '楼栋'}.
	"""
	node_type = None
	if filters:
		if isinstance(filters, str):
			import json
			filters = json.loads(filters)
		node_type = filters.get("node_type") if isinstance(filters, dict) else None
	return _search_units(txt, start, page_len, node_type=node_type)


def _search_units(txt, start, page_len, is_group=None, node_type=None):
	all_nodes = frappe.db.get_all(
		"Property Unit",
		fields=["name", "unit_name", "parent_property_unit", "is_group", "node_type"],
	)
	parent_map = {r.name: r.parent_property_unit for r in all_nodes}
	name_map = {r.name: r.unit_name for r in all_nodes}

	def get_full_path(name):
		parts = []
		cur = name
		while cur and cur != "UNIT-0000":
			parts.append(name_map.get(cur, cur))
			cur = parent_map.get(cur)
		parts.reverse()
		return " > ".join(parts)

	txt_lower = (txt or "").lower()
	results = []
	for r in all_nodes:
		if r.name == "UNIT-0000":
			continue
		if is_group is not None and r.is_group != is_group:
			continue
		if node_type is not None and r.node_type != node_type:
			continue
		full_path = get_full_path(r.name)
		# Frappe validates a selected Link by querying its document name again.
		if txt_lower and txt_lower not in r.name.lower() and txt_lower not in full_path.lower():
			continue
		results.append((r.name, full_path))

	results.sort(key=lambda x: x[1])
	results = results[int(start): int(start) + int(page_len)]
	return [(name, path, "") for name, path in results]


@frappe.whitelist()
def get_units_with_owners(group_unit=None):
	"""
	返回指定分组节点（或全部）下的叶子资产及其业主信息。
	返回格式：[{property_unit, unit_name, owner, owner_name, bill_to_party, has_owner}, ...]
	"""
	filters = {"is_group": 0}

	if group_unit and group_unit != "UNIT-0000":
		from frappe.utils.nestedset import get_descendants_of
		descendants = get_descendants_of("Property Unit", group_unit, ignore_permissions=True)
		if not descendants:
			return []
		filters["name"] = ["in", descendants]

	units = frappe.db.get_all(
		"Property Unit",
		filters=filters,
		fields=["name", "unit_name", "property_owner"],
		order_by="unit_name",
	)

	result = []
	for u in units:
		bill_to_party = None
		owner_name = None
		if u.property_owner:
			owner_doc = frappe.db.get_value(
				"Owner", u.property_owner, ["owner_name", "bill_to_party"], as_dict=True
			)
			if owner_doc:
				owner_name = owner_doc.owner_name
				bill_to_party = owner_doc.bill_to_party

		result.append({
			"property_unit": u.name,
			"unit_name": u.unit_name,
			"owner": u.property_owner,
			"owner_name": owner_name,
			"bill_to_party": bill_to_party,
			"has_owner": bool(bill_to_party),
		})

	return result


@frappe.whitelist()
def bulk_create_owner_pbr(units, start_date, end_date=None):
	"""
	批量为业主创建 Property Billing Relation（Owner 类型）。
	units: JSON 列表，每项 {property_unit, bill_to_party}
	返回 {created, skipped, errors}
	"""
	import json
	frappe.has_permission("Property Billing Relation", "create", throw=True)
	frappe.has_permission("Property Billing Relation", "submit", throw=True)
	if isinstance(units, str):
		units = json.loads(units)

	created = 0
	skipped = 0
	errors = []

	for item in units:
		property_unit = item.get("property_unit")
		bill_to_party = item.get("bill_to_party")

		if not property_unit or not bill_to_party:
			skipped += 1
			continue

		save_point = "owner_relation_" + uuid4().hex
		frappe.db.savepoint(save_point)
		try:
			pbr = frappe.get_doc({
				"doctype": "Property Billing Relation",
				"property_unit": property_unit,
				"bill_to_party": bill_to_party,
				"relation_type": "Owner",
				"start_date": start_date,
				"end_date": end_date or None,
			})
			pbr.insert()
			pbr.submit()
			created += 1
		except Exception as e:
			frappe.db.rollback(save_point=save_point)
			errors.append({
				"property_unit": property_unit,
				"error": str(e),
			})
		finally:
			frappe.db.release_savepoint(save_point)

	return {"created": created, "skipped": skipped, "errors": errors}
