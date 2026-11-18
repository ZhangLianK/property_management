import frappe
from frappe.model.document import Document


class Bill(Document):
	def validate(self):
		self.total_amount = sum(row.amount for row in self.details)
		self.balance_amount = self.total_amount - (self.paid_amount or 0)

	def on_submit(self):
		self.update_bill_status()

	def update_bill_status(self):
		if (self.balance_amount or 0) <= 0:
			status = "Paid"
		elif frappe.utils.getdate(self.due_date) < frappe.utils.today():
			status = "Overdue"
		elif (self.paid_amount or 0) > 0:
			status = "Partial"
		else:
			status = "Unpaid"
		self.db_set("bill_status", status)
