import frappe
from frappe.model.document import Document


class Owner(Document):
	def after_insert(self):
		if frappe.db.exists("Bill To Party", self.owner_name):
			self.db_set("bill_to_party", self.owner_name)
			return
		btp = frappe.get_doc({
			"doctype": "Bill To Party",
			"party_name": self.owner_name,
			"party_type": "Owner",
			"phone": self.phone,
			"email": self.email,
			"id_type": self.id_type,
			"id_number": self.id_number,
			"address": self.address,
			"remark": self.remark,
		})
		btp.insert(ignore_permissions=True)
		self.db_set("bill_to_party", btp.name)

	def on_update(self):
		if not self.bill_to_party:
			return
		btp = frappe.get_doc("Bill To Party", self.bill_to_party)
		btp.party_name = self.owner_name
		btp.phone = self.phone
		btp.email = self.email
		btp.id_type = self.id_type
		btp.id_number = self.id_number
		btp.address = self.address
		btp.remark = self.remark
		btp.save(ignore_permissions=True)
