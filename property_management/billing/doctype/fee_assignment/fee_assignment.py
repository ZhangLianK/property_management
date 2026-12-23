import frappe
from datetime import date
from frappe.model.document import Document
from property_management.property.validation import validate_date_range, validate_leaf_unit


class FeeAssignment(Document):
	def validate(self):
		validate_leaf_unit(self.property_unit)
		validate_date_range(self.start_date, self.end_date)
		existing = frappe.get_all(
			"Fee Assignment",
			filters={
				"property_unit": self.property_unit,
				"fee_item": self.fee_item,
				"docstatus": 1,
				"name": ["!=", self.name],
			},
			fields=["name", "start_date", "end_date"],
		)
		for row in existing:
			row_end = frappe.utils.getdate(row.end_date) if row.end_date else date(9999, 12, 31)
			self_end = (
				frappe.utils.getdate(self.end_date)
				if self.end_date
				else date(9999, 12, 31)
			)
			self_start = frappe.utils.getdate(self.start_date)
			if self_start <= row_end and self_end >= frappe.utils.getdate(row.start_date):
				frappe.throw(f"与已有收费关系 {row.name} 日期重叠，请检查后重新提交。")

	def before_update_after_submit(self):
		self.validate()
