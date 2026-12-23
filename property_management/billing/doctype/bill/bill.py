import frappe
from frappe.model.document import Document
from property_management.property.validation import validate_date_range, validate_leaf_unit


class Bill(Document):
	def validate(self):
		validate_date_range(self.period_start, self.period_end)
		for row in self.details:
			validate_leaf_unit(row.property_unit)
		self.total_amount = sum(row.amount for row in self.details)
		self.balance_amount = self.total_amount - (self.paid_amount or 0)

	def on_submit(self):
		self.update_bill_status()

	def before_cancel(self):
		_assert_latest_bill(self)

	def on_cancel(self):
		_rollback_billing_progress(self)

	def on_trash(self):
		if self.docstatus != 2:
			_assert_latest_bill(self)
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
	# 去重，每个 (property_unit, fee_item) 只处理一次
	combos = {(row.property_unit, row.fee_item) for row in bill.details if row.property_unit and row.fee_item}

	for property_unit, fee_item in combos:
		# 只重算与本账单收费方、账期相交的收费关系，包含已结束的历史关系。
		relations = frappe.db.sql(
			"""
			SELECT name, start_date, end_date FROM `tabProperty Billing Relation`
			WHERE property_unit = %(unit)s
			  AND docstatus = 1
			  AND bill_to_party = %(party)s
			  AND start_date <= %(period_end)s
			  AND (end_date IS NULL OR end_date >= %(period_start)s)
			""",
			{"unit": property_unit, "party": bill.bill_to_party,
			 "period_start": bill.period_start, "period_end": bill.period_end},
			as_dict=True,
		)

		for rel in relations:
			# 从本关系区间内的剩余有效账单重算进度，避免混入其他租客或变更链。
			row = frappe.db.sql(
				"""
				SELECT MAX(CASE
				    WHEN %(relation_end)s IS NOT NULL AND b.period_end > %(relation_end)s
				    THEN %(relation_end)s ELSE b.period_end END) AS max_period_end
				FROM `tabBill` b
				JOIN `tabBill Detail` bd ON bd.parent = b.name
				WHERE bd.property_unit = %(unit)s
				  AND bd.fee_item = %(fee_item)s
				  AND b.name != %(self)s
				  AND b.docstatus != 2
				  AND b.bill_to_party = %(party)s
				  AND b.period_end >= %(relation_start)s
				  AND (%(relation_end)s IS NULL OR b.period_start <= %(relation_end)s)
				""",
				{"unit": property_unit, "fee_item": fee_item, "self": bill.name,
				 "party": bill.bill_to_party, "relation_start": rel.start_date, "relation_end": rel.end_date},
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
