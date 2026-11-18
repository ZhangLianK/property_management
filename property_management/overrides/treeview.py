import frappe


@frappe.whitelist()
def get_children(doctype: str, parent: str = "", **filters):
	meta = frappe.get_meta(doctype)
	parent_field = meta.get("nsm_parent_field") or "parent_" + frappe.scrub(doctype)
	filter_list = [[f"ifnull(`{parent_field}`,'')", "=", parent], ["docstatus", "<", 2]]

	title_field = meta.get("title_field") or "name"
	order_by = title_field if title_field != "name" else "name"

	return frappe.get_list(
		doctype,
		fields=[
			"name as value",
			f"{title_field} as title",
			"is_group as expandable",
		],
		filters=filter_list,
		order_by=order_by,
		ignore_permissions=False,
	)
