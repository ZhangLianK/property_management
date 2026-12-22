import frappe
from frappe.desk.treeview import get_children as get_standard_children


@frappe.whitelist()
def get_children(doctype: str, parent: str = "", **filters):
	if doctype != "Property Unit":
		return get_standard_children(doctype, parent, **filters)

	meta = frappe.get_meta(doctype)
	parent_field = meta.get("nsm_parent_field") or "parent_" + frappe.scrub(doctype)
	title_field = meta.get("title_field") or "name"

	return frappe.get_list(
		doctype,
		fields=[
			"name as value",
			f"{title_field} as title",
			"is_group as expandable",
		],
		filters={
			parent_field: parent or ["is", "not set"],
			"docstatus": ["<", 2],
		},
		order_by=title_field,
		limit_page_length=0,
		ignore_permissions=False,
	)
