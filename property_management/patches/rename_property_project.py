import frappe


def execute():
	"""Rename only this application's legacy project DocType before model sync."""
	if frappe.db.get_value("DocType", "Project", "module") != "Property":
		return
	if frappe.db.exists("DocType", "Property Project"):
		raise frappe.ValidationError(
			"Project 和 Property Project 同时存在，无法自动迁移；请先检查重复的 DocType。"
		)

	# Use the standard data/table rename while keeping repository files untouched.
	developer_mode = frappe.conf.get("developer_mode")
	in_patch = frappe.flags.in_patch
	try:
		frappe.conf.developer_mode = 0
		frappe.flags.in_patch = True
		frappe.rename_doc(
			"DocType",
			"Project",
			"Property Project",
			force=True,
			show_alert=False,
			rebuild_search=False,
		)
	finally:
		frappe.conf.developer_mode = developer_mode
		frappe.flags.in_patch = in_patch
