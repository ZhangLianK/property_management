import frappe
from frappe.model.document import Document


class PropertyBillingRelation(Document):
	def before_submit(self):
		current = frappe.db.get_value(
			"Property Billing Relation",
			{
				"property_unit": self.property_unit,
				"end_date": ["is", "not set"],
				"docstatus": 1,
				"name": ["!=", self.name],
			},
			["name", "start_date"],
			as_dict=True,
		)
		if current:
			if self.start_date <= current.start_date:
				frappe.throw("新关系的开始日期必须晚于当前有效记录的开始日期")
			frappe.db.set_value(
				"Property Billing Relation",
				current.name,
				"end_date",
				frappe.utils.add_days(self.start_date, -1),
			)
