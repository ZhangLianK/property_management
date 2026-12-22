import frappe


def has_app_permission():
	return any(
		frappe.has_permission(doctype, ptype="read")
		for doctype in ("Property Unit", "Bill", "Property Payment")
	)
