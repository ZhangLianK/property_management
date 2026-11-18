import frappe
from frappe.model.document import Document


class BillGeneration(Document):
	def validate(self):
		if self.get_db_value("status") == "Generated":
			frappe.throw("账单生成单已完成，不允许修改。如需重新生成，请新建一张。")
