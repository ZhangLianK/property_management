import frappe
from frappe.query_builder.functions import Coalesce
from frappe.utils.nestedset import rebuild_tree


def execute():
	"""Rebuild existing indexes and initialize NestedSet's previous-parent field."""
	rebuild_tree("Property Unit")
	unit = frappe.qb.DocType("Property Unit")
	frappe.qb.update(unit).set(unit.old_parent, Coalesce(unit.parent_property_unit, "")).run()
	frappe.clear_document_cache("Property Unit")
