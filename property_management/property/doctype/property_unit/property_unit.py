import frappe
from frappe.model.document import Document


GROUP_NODE_TYPES = {"Project Group", "Community Group", "Property Group", "Unit"}


class PropertyUnit(Document):
	def validate(self):
		self.is_group = 1 if self.node_type in GROUP_NODE_TYPES else 0
