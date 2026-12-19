import frappe
from frappe.model.document import Document


class Bill(Document):
	def validate(self):
		self.total_amount = sum(row.amount for row in self.details)
		self.balance_amount = self.total_amount - (self.paid_amount or 0)

	def on_submit(self):
		self.update_bill_status()

	def before_cancel(self):
		_assert_latest_bill(self)

	def on_cancel(self):
		_rollback_billing_progress(self)

	def before_delete(self):
		_assert_latest_bill(self)

	def on_trash(self):
		_rollback_billing_progress(self)

	def update_bill_status(self):
		if (self.balance_amount or 0) <= 0:
			status = "Paid"
		elif self.due_date and frappe.utils.getdate(self.due_date) < frappe.utils.getdate(frappe.utils.today()):
			status = "Overdue"
		elif (self.paid_amount or 0) > 0:
			status = "Partial"
		else:
			status = "Unpaid"
		self.db_set("bill_status", status)


def _assert_latest_bill(bill):
	"""阻止删除/取消非最新账期的账单，要求按倒序逐张操作。"""
	period_end = frappe.utils.getdate(bill.period_end)

	for row in bill.details:
		if not row.property_unit or not row.fee_item:
			continue

		# 查同一 (property_unit, fee_item) 下是否存在更晚账期的有效账单
		newer = frappe.db.sql(
			"""
			SELECT b.name, b.period_end
			FROM `tabBill` b
			JOIN `tabBill Detail` bd ON bd.parent = b.name
			WHERE bd.property_unit = %(unit)s
			  AND bd.fee_item = %(fee_item)s
			  AND b.name != %(self)s
			  AND b.docstatus != 2
			  AND b.period_end > %(period_end)s
			LIMIT 1
			""",
			{"unit": row.property_unit, "fee_item": row.fee_item,
			 "self": bill.name, "period_end": period_end},
			as_dict=True,
		)
		if newer:
			frappe.throw(
				f"无法操作：资产 <b>{row.property_unit}</b> / 收费项目 <b>{row.fee_item}</b> "
				f"存在更晚的账单 <b>{newer[0].name}</b>（账期至 {newer[0].period_end}），"
				f"请先取消或删除该账单。"
			)


def _rollback_billing_progress(bill):
	"""删除/取消后，将 PBR 进度回退到剩余账单的最新 period_end。"""
	period_end = frappe.utils.getdate(bill.period_end)

	# 去重，每个 (property_unit, fee_item) 只处理一次
	combos = {(row.property_unit, row.fee_item) for row in bill.details if row.property_unit and row.fee_item}

	for property_unit, fee_item in combos:
		# 找有效的 PBR（已提交且未过期）
		relations = frappe.db.sql(
			"""
			SELECT name FROM `tabProperty Billing Relation`
			WHERE property_unit = %(unit)s
			  AND docstatus = 1
			  AND (end_date IS NULL OR end_date >= %(period_end)s)
			""",
			{"unit": property_unit, "period_end": period_end},
			as_dict=True,
		)

		for rel in relations:
			# 从剩余有效账单重算该 (property_unit, fee_item) 的最大 period_end
			row = frappe.db.sql(
				"""
				SELECT MAX(b.period_end) AS max_period_end
				FROM `tabBill` b
				JOIN `tabBill Detail` bd ON bd.parent = b.name
				WHERE bd.property_unit = %(unit)s
				  AND bd.fee_item = %(fee_item)s
				  AND b.name != %(self)s
				  AND b.docstatus != 2
				""",
				{"unit": property_unit, "fee_item": fee_item, "self": bill.name},
				as_dict=True,
			)
			new_last_date = row[0].max_period_end if row else None

			# 更新 Billing Progress Item
			progress_name = frappe.db.get_value(
				"Billing Progress Item",
				{"parent": rel.name, "parenttype": "Property Billing Relation", "fee_item": fee_item},
				"name",
			)
			if progress_name:
				if new_last_date:
					frappe.db.set_value("Billing Progress Item", progress_name, "last_billed_date", new_last_date)
				else:
					frappe.delete_doc("Billing Progress Item", progress_name, ignore_permissions=True)
