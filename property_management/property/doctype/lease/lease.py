import frappe
from frappe.model.document import Document


class Lease(Document):
	def on_submit(self):
		btp = frappe.db.get_value(
			"Bill To Party",
			{"party_type": "Tenant", "phone": self.phone},
			"name",
		)
		if not btp:
			btp_doc = frappe.get_doc(
				{
					"doctype": "Bill To Party",
					"party_name": self.tenant_name,
					"party_type": "Tenant",
					"phone": self.phone,
					"email": self.email,
				}
			)
			btp_doc.insert()
			btp = btp_doc.name
		self.db_set("bill_to_party", btp)
		pbr = frappe.get_doc(
			{
				"doctype": "Property Billing Relation",
				"property_unit": self.property_unit,
				"bill_to_party": btp,
				"relation_type": "Tenant",
				"start_date": self.start_date,
				"end_date": self.end_date,
				"source_lease": self.name,
			}
		)
		pbr.insert()
		pbr.submit()
