from math import isfinite

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class PropertyPayment(Document):
	def validate(self):
		precision = self.precision("total_amount")
		if not isfinite(flt(self.total_amount)) or flt(self.total_amount, precision) <= 0:
			frappe.throw("收款总额必须为正金额。")
		if not self.bills:
			frappe.throw("请至少添加一张核销账单。")
		seen = set()
		for row in sorted(self.bills, key=lambda row: row.bill or ""):
			if not row.bill or row.bill in seen:
				frappe.throw("核销账单不能为空或重复。")
			seen.add(row.bill)
			if not isfinite(flt(row.write_off_amount)) or flt(row.write_off_amount, precision) <= 0:
				frappe.throw(f"账单 {row.bill} 的核销金额必须为正金额。")
			bill = self._get_bill(row.bill, for_update=self.docstatus == 1)
			balance = flt(flt(bill.total_amount) - flt(bill.paid_amount), precision)
			if flt(row.write_off_amount, precision) > balance:
				frappe.throw(f"账单 {row.bill} 的核销金额不能超过当前余额 {balance}。")
		write_off_total = flt(sum(flt(row.write_off_amount, precision) for row in self.bills), precision)
		if write_off_total != flt(self.total_amount, precision):
			frappe.throw(
				f"账单核销金额合计 {write_off_total} 与收款总额 {self.total_amount} 不一致，请检查。"
			)

	def on_submit(self):
		for row in sorted(self.bills, key=lambda row: row.bill):
			self._write_off_bill(row.bill, row.write_off_amount)
		# 回写核销后的最新待付金额
		for row in self.bills:
			new_balance = frappe.db.get_value("Bill", row.bill, "balance_amount")
			frappe.db.set_value("Payment Bill Item", row.name, "balance_amount", new_balance)

	def on_cancel(self):
		for row in sorted(self.bills, key=lambda row: row.bill):
			self._write_off_bill(row.bill, -row.write_off_amount)

	def _get_bill(self, bill_name, for_update=False):
		frappe.has_permission("Bill", "read", doc=bill_name, throw=True)
		bill = frappe.db.get_value(
			"Bill",
			bill_name,
			["paid_amount", "total_amount", "bill_to_party", "docstatus"],
			as_dict=True,
			for_update=for_update,
		)
		if not bill or bill.docstatus != 1:
			frappe.throw(f"账单 {bill_name} 不存在或未提交，不能核销。")
		if bill.bill_to_party != self.bill_to_party:
			frappe.throw(f"账单 {bill_name} 的收费方与收款单不一致。")
		return bill

	def _write_off_bill(self, bill_name, amount):
		bill = self._get_bill(bill_name, for_update=True)
		precision = self.precision("total_amount")
		new_paid = flt(flt(bill.paid_amount) + flt(amount, precision), precision)
		total = flt(bill.total_amount, precision)
		if not isfinite(new_paid) or new_paid < 0 or new_paid > total:
			frappe.throw(f"账单 {bill_name} 的核销结果超出有效金额范围，请刷新后重试。")
		frappe.db.set_value(
			"Bill",
			bill_name,
			{
			"paid_amount": new_paid,
			"balance_amount": flt(total - new_paid, precision),
			},
		)
		_update_bill_status(bill_name)


@frappe.whitelist()
def get_bills_balance(bill_names):
	import json
	if isinstance(bill_names, str):
		bill_names = json.loads(bill_names)
	frappe.has_permission("Bill", "read", throw=True)
	rows = frappe.get_list(
		"Bill",
		filters={"name": ["in", bill_names]},
		fields=["name", "balance_amount"],
		limit_page_length=0,
	)
	return {r.name: r.balance_amount for r in rows}


@frappe.whitelist()
def get_outstanding_bills(bill_to_party):
	frappe.get_doc("Bill To Party", bill_to_party).check_permission("read")
	return frappe.get_list(
		"Bill",
		filters={
			"bill_to_party": bill_to_party,
			"bill_status": ["in", ["Unpaid", "Partial", "Overdue"]],
			"docstatus": 1,
		},
		fields=["name", "bill_to_party", "period_start", "period_end", "total_amount", "balance_amount"],
		order_by="period_start asc",
		limit_page_length=0,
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
