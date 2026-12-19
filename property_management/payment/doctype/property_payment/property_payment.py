import frappe
from frappe.model.document import Document


class PropertyPayment(Document):
	def validate(self):
		write_off_total = sum(row.write_off_amount for row in self.bills)
		if write_off_total != self.total_amount:
			frappe.throw(
				f"账单核销金额合计 {write_off_total} 与收款总额 {self.total_amount} 不一致，请检查。"
			)

	def on_submit(self):
		for row in self.bills:
			self._write_off_bill(row.bill, row.write_off_amount)
		# 回写核销后的最新待付金额
		for row in self.bills:
			new_balance = frappe.db.get_value("Bill", row.bill, "balance_amount")
			frappe.db.set_value("Payment Bill Item", row.name, "balance_amount", new_balance)

	def on_cancel(self):
		for row in self.bills:
			self._write_off_bill(row.bill, -row.write_off_amount)

	def _write_off_bill(self, bill_name, amount):
		bill = frappe.db.get_value(
			"Bill",
			bill_name,
			["paid_amount", "total_amount"],
			as_dict=True,
			for_update=True,
		)
		new_paid = (bill.paid_amount or 0) + amount
		frappe.db.set_value(
			"Bill",
			bill_name,
			{
				"paid_amount": new_paid,
				"balance_amount": bill.total_amount - new_paid,
			},
		)
		_update_bill_status(bill_name)


@frappe.whitelist()
def get_bills_balance(bill_names):
	import json
	if isinstance(bill_names, str):
		bill_names = json.loads(bill_names)
	rows = frappe.db.get_all(
		"Bill",
		filters={"name": ["in", bill_names]},
		fields=["name", "balance_amount"],
	)
	return {r.name: r.balance_amount for r in rows}


@frappe.whitelist()
def get_outstanding_bills(bill_to_party):
	return frappe.db.get_all(
		"Bill",
		filters={
			"bill_to_party": bill_to_party,
			"bill_status": ["in", ["Unpaid", "Partial", "Overdue"]],
			"docstatus": 1,
		},
		fields=["name", "bill_to_party", "period_start", "period_end", "total_amount", "balance_amount"],
		order_by="period_start asc",
	)


def _update_bill_status(bill_name):
	bill = frappe.db.get_value(
		"Bill",
		bill_name,
		["balance_amount", "paid_amount", "due_date"],
		as_dict=True,
	)
	if (bill.balance_amount or 0) <= 0:
		status = "Paid"
	elif bill.due_date and frappe.utils.getdate(bill.due_date) < frappe.utils.getdate(frappe.utils.today()):
		status = "Overdue"
	elif (bill.paid_amount or 0) > 0:
		status = "Partial"
	else:
		status = "Unpaid"
	frappe.db.set_value("Bill", bill_name, "bill_status", status)
