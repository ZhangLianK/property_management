import frappe
from datetime import date
from frappe.model.document import Document


class FeeAssignment(Document):
	def validate(self):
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
			row_end = row.end_date or date(9999, 12, 31)
			self_end = (
				frappe.utils.getdate(self.end_date)
				if self.end_date
				else date(9999, 12, 31)
			)
			self_start = frappe.utils.getdate(self.start_date)
			if self_start <= row_end and self_end >= frappe.utils.getdate(row.start_date):
				frappe.throw(f"与已有收费关系 {row.name} 日期重叠，请检查后重新提交。")
