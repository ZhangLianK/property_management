import frappe
from frappe.model.document import Document
from frappe.utils import getdate, add_days
from property_management.property.validation import validate_date_range, validate_leaf_unit


class PropertyBillingRelation(Document):
	def validate(self):
		validate_leaf_unit(self.property_unit)
		validate_date_range(self.start_date, self.end_date)

	def before_update_after_submit(self):
		self.validate()

	def before_submit(self):
		"""
		提交前自动截止同一资产下与本记录日期有交集的所有有效 PBR。
		交集条件：existing.start_date <= self.end_date（或 self 无终止）
		          AND (existing.end_date >= self.start_date 或 existing 无终止)
		新记录的 start_date 必须晚于所有冲突记录的 start_date。
		"""
		self_start = getdate(self.start_date)
		self_end = getdate(self.end_date) if self.end_date else None

		# 查同资产所有已提交的其他 PBR
		existing_list = frappe.db.get_all(
			"Property Billing Relation",
			filters={
				"property_unit": self.property_unit,
				"docstatus": 1,
				"name": ["!=", self.name],
			},
			fields=["name", "start_date", "end_date"],
		)

		for existing in existing_list:
			ex_start = getdate(existing.start_date)
			ex_end = getdate(existing.end_date) if existing.end_date else None

			# 判断是否有日期交集
			new_overlaps_ex = (self_end is None or self_end >= ex_start) and \
			                  (ex_end is None or ex_end >= self_start)
			if not new_overlaps_ex:
				continue

			# 有交集：新记录的 start_date 必须严格晚于冲突记录的 start_date
			if self_start <= ex_start:
				frappe.throw(f"新关系的开始日期必须晚于已有记录 {existing.name} 的开始日期（{existing.start_date}）")

			# 将冲突记录截止到新记录 start_date 前一天
			frappe.db.set_value(
				"Property Billing Relation",
				existing.name,
				"end_date",
				add_days(self_start, -1),
			)
