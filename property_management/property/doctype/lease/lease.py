import frappe
from frappe.model.document import Document


class Lease(Document):
	def validate(self):
		seen = set()
		for row in self.properties:
			if row.property_unit in seen:
				frappe.throw(f"资产单位 {row.property_unit} 重复出现，请检查租赁资产列表。")
			seen.add(row.property_unit)
			# 只允许叶子节点
			if frappe.db.get_value("Property Unit", row.property_unit, "is_group"):
				frappe.throw(f"{row.property_unit} 是分组节点，不能作为租赁资产，请选择具体的资产单位。")

	def on_submit(self):
		btp = self._get_or_create_bill_to_party()
		self.db_set("bill_to_party", btp)
		for row in self.properties:
			self._create_pbr(row.property_unit, btp)

	def on_cancel(self):
		# 取消时关闭由本租约创建的所有 PBR
		pbrs = frappe.get_all(
			"Property Billing Relation",
			filters={"source_lease": self.name, "docstatus": 1},
			fields=["name"],
		)
		for pbr in pbrs:
			doc = frappe.get_doc("Property Billing Relation", pbr.name)
			doc.cancel()

	def _get_or_create_bill_to_party(self):
		btp = frappe.db.get_value(
			"Bill To Party",
			{"party_type": "Tenant", "phone": self.phone},
			"name",
		)
		if not btp:
			btp_doc = frappe.get_doc({
				"doctype": "Bill To Party",
				"party_name": self.tenant_name,
				"party_type": "Tenant",
				"phone": self.phone,
				"email": self.email,
			})
			btp_doc.insert()
			btp = btp_doc.name
		return btp

	def _create_pbr(self, property_unit, btp):
		pbr = frappe.get_doc({
			"doctype": "Property Billing Relation",
			"property_unit": property_unit,
			"bill_to_party": btp,
			"relation_type": "Tenant",
			"start_date": self.start_date,
			"end_date": self.end_date,
			"source_lease": self.name,
		})
		pbr.insert()
		pbr.submit()
