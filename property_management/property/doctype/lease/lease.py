import frappe
from frappe.model.document import Document
from frappe.utils import getdate, add_days
from property_management.property.validation import validate_date_range, validate_leaf_unit

# 付款周期 → 月数
CYCLE_MONTHS = {"按月": 1, "按季": 3, "按年": 12}


@frappe.whitelist()
def get_leaf_units(group_unit):
	from frappe.utils.nestedset import get_descendants_of
	frappe.get_doc("Property Unit", group_unit).check_permission("read")
	descendants = get_descendants_of("Property Unit", group_unit, ignore_permissions=True)
	if not descendants:
		return []
	return frappe.get_list(
		"Property Unit",
		filters={"name": ["in", descendants], "is_group": 0},
		fields=["name", "unit_name", "node_type"],
		order_by="unit_name",
		limit_page_length=0,
	)


def _get_editable_lease(source_lease):
	lease = frappe.get_doc("Lease", source_lease)
	lease.check_permission("read")
	lease.check_permission("write")
	if lease.docstatus != 1:
		frappe.throw("只有已提交的租约可以变更、续期或提前结束。")
	return lease


@frappe.whitelist()
def renew_lease(source_lease, change_date, change_type, new_tenant=None, properties=None):
	"""
	租约变更：
	- change_type = 'rent'：只改租金，沿用旧 PBR，旧 FA 截止，新建 FA
	- change_type = 'tenant'：只换租客，旧 PBR + FA 截止，新建 PBR + FA（复用 Fee Rule）
	- change_type = 'both'：租客+租金都变，新建 PBR + Fee Rule + FA

	properties 参数：[{"property_unit": ..., "rent_amount": ...}, ...]
	"""
	import json
	old_lease = _get_editable_lease(source_lease)
	if change_type not in ("rent", "tenant", "both"):
		frappe.throw("无效的租约变更类型。")
	if not change_date:
		frappe.throw("请填写变更生效日期。")
	if isinstance(properties, str):
		properties = json.loads(properties) if properties else []

	change_date = getdate(change_date)
	old_end = add_days(change_date, -1)
	if change_date <= getdate(old_lease.start_date) or (
		old_lease.end_date and change_date > getdate(old_lease.end_date)
	):
		frappe.throw("变更生效日期必须晚于租约开始日期，且不能晚于结束日期。")
	if change_type in ("tenant", "both") and not new_tenant:
		frappe.throw("请填写新租客。")

	effective_new_tenant = old_lease.tenant_name if change_type == "rent" else new_tenant

	# 创建新租约
	prop_rows = []
	if properties:
		prop_rows = [
			{"property_unit": p.get("property_unit"), "rent_amount": p.get("rent_amount")}
			for p in properties
		]
	else:
		prop_rows = [
			{"property_unit": row.property_unit, "rent_amount": row.rent_amount}
			for row in old_lease.properties
		]

	new_lease = frappe.get_doc({
		"doctype": "Lease",
		"tenant_name": effective_new_tenant,
		"start_date": change_date,
		"end_date": old_lease.end_date,
		"billing_cycle": old_lease.billing_cycle,
		"previous_lease": source_lease,
		"properties": prop_rows,
	})
	new_lease.check_permission("create")
	new_lease.check_permission("submit")
	new_lease.insert()

	if change_type == "rent":
		# 先截止旧 FA（PBR 不动），再提交新租约创建新 FA
		for fa in frappe.get_all(
			"Fee Assignment",
			filters={"source_lease": source_lease, "docstatus": 1},
			pluck="name",
		):
			frappe.db.set_value("Fee Assignment", fa, "end_date", old_end)
		new_lease._skip_pbr_creation = True
		new_lease.submit()

	elif change_type == "tenant":
		# 先截止旧 FA，PBR 由 before_submit 自动截止
		for fa in frappe.get_all(
			"Fee Assignment",
			filters={"source_lease": source_lease, "docstatus": 1},
			pluck="name",
		):
			frappe.db.set_value("Fee Assignment", fa, "end_date", old_end)
		new_lease._reuse_fee_rule = True
		new_lease.submit()

	else:  # both
		# 先截止旧 FA，PBR 由 before_submit 自动截止
		for fa in frappe.get_all(
			"Fee Assignment",
			filters={"source_lease": source_lease, "docstatus": 1},
			pluck="name",
		):
			frappe.db.set_value("Fee Assignment", fa, "end_date", old_end)
		new_lease.submit()

	# 回写旧租约 end_date
	frappe.db.set_value("Lease", source_lease, "end_date", old_end)
	return new_lease.name


@frappe.whitelist()
def extend_lease(source_lease, new_end_date):
	"""
	续期/提前结束：更新 end_date，级联更新关联的 PBR 和 FA。
	若当前租约自己有 PBR（换租客场景），直接更新；
	若没有（只改租金场景），沿 previous_lease 链向上找到有 PBR 的祖先租约。
	"""
	old_lease = _get_editable_lease(source_lease)
	if not new_end_date:
		frappe.throw("请填写新的结束日期。")
	new_end_date = getdate(new_end_date)
	if new_end_date < getdate(old_lease.start_date):
		frappe.throw("结束日期不能早于租约开始日期。")
	old_end = getdate(old_lease.end_date) if old_lease.end_date else None

	# 更新租约 end_date
	frappe.db.set_value("Lease", source_lease, "end_date", new_end_date)

	# 找到持有 PBR 的租约（当前租约优先，否则沿链向上）
	pbr_lease = source_lease
	has_pbr = frappe.db.exists("Property Billing Relation", {"source_lease": source_lease, "docstatus": 1})
	if not has_pbr:
		cursor = old_lease.previous_lease
		while cursor:
			if frappe.db.exists("Property Billing Relation", {"source_lease": cursor, "docstatus": 1}):
				pbr_lease = cursor
				break
			cursor = frappe.db.get_value("Lease", cursor, "previous_lease")

	# 更新 PBR
	pbr_filters = {"source_lease": pbr_lease, "docstatus": 1}
	if old_end:
		pbr_filters["end_date"] = old_end
	for pbr in frappe.get_all("Property Billing Relation", filters=pbr_filters, pluck="name"):
		frappe.db.set_value("Property Billing Relation", pbr, "end_date", new_end_date)

	# FA 仍沿整条链更新（FA 随租约新建，每条租约都有自己的 FA）
	fa_lease_chain = [source_lease]
	cursor = old_lease.previous_lease
	while cursor:
		fa_lease_chain.append(cursor)
		cursor = frappe.db.get_value("Lease", cursor, "previous_lease")

	fa_filters = {"source_lease": ["in", fa_lease_chain], "docstatus": 1}
	if old_end:
		fa_filters["end_date"] = old_end
	for fa in frappe.get_all("Fee Assignment", filters=fa_filters, pluck="name"):
		frappe.db.set_value("Fee Assignment", fa, "end_date", new_end_date)

	return new_end_date


class Lease(Document):
	def validate(self):
		validate_date_range(self.start_date, self.end_date)
		seen = set()
		for row in self.properties:
			if row.property_unit in seen:
				frappe.throw(f"资产单位 {row.property_unit} 重复出现，请检查租赁资产列表。")
			seen.add(row.property_unit)
			validate_leaf_unit(row.property_unit)

	def before_update_after_submit(self):
		self.validate()

	def on_submit(self):
		btp = self.tenant_name
		skip_pbr = getattr(self, "_skip_pbr_creation", False)
		reuse_fee_rule = getattr(self, "_reuse_fee_rule", False)

		if skip_pbr:
			# 只改租金：在旧 PBR 下新建 Fee Assignment
			for row in self.properties:
				if row.rent_amount:
					pbr = self._find_active_pbr(row.property_unit, btp)
					if pbr:
						self._create_fee_assignment(row, btp, existing_pbr=pbr)
					else:
						# 找不到旧 PBR 则回退到完整创建
						self._create_pbr(row.property_unit, btp)
						if row.rent_amount:
							self._create_fee_assignment(row, btp)
		elif reuse_fee_rule:
			# 只换租客：新建 PBR，Fee Assignment 复用旧 Fee Rule
			for row in self.properties:
				self._create_pbr(row.property_unit, btp)
				if row.rent_amount:
					old_fee_rule = self._find_fee_rule_from_previous(row.property_unit)
					self._create_fee_assignment(row, btp, override_fee_rule=old_fee_rule)
		else:
			for row in self.properties:
				self._create_pbr(row.property_unit, btp)
				if row.rent_amount:
					self._create_fee_assignment(row, btp)

	def on_cancel(self):
		for pbr in frappe.get_all(
			"Property Billing Relation",
			filters={"source_lease": self.name, "docstatus": 1},
			fields=["name"],
		):
			frappe.get_doc("Property Billing Relation", pbr.name).cancel()

		for fa in frappe.get_all(
			"Fee Assignment",
			filters={"source_lease": self.name, "docstatus": 1},
			fields=["name"],
		):
			frappe.get_doc("Fee Assignment", fa.name).cancel()

	def _find_active_pbr(self, property_unit, btp):
		"""查找某资产+收费对象当前有效的 PBR name"""
		return frappe.db.get_value(
			"Property Billing Relation",
			{
				"property_unit": property_unit,
				"bill_to_party": btp,
				"docstatus": 1,
			},
			"name",
		)

	def _find_fee_rule_from_previous(self, property_unit):
		"""从 previous_lease 的 Fee Assignment 中查找该资产的 fee_rule"""
		if not self.previous_lease:
			return None
		return frappe.db.get_value(
			"Fee Assignment",
			{"source_lease": self.previous_lease, "property_unit": property_unit, "docstatus": 1},
			"fee_rule",
		)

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

	def _create_fee_assignment(self, row, btp, existing_pbr=None, override_fee_rule=None):
		if override_fee_rule:
			fee_rule_name = override_fee_rule
			fee_item_name = frappe.db.get_value("Fee Rule", fee_rule_name, "fee_item")
		else:
			node_type = frappe.db.get_value("Property Unit", row.property_unit, "node_type") or ""
			fee_item_name = self._get_or_create_fee_item(node_type)
			fee_rule_name = self._get_or_create_fee_rule(fee_item_name, row.rent_amount)

		fa = frappe.get_doc({
			"doctype": "Fee Assignment",
			"property_unit": row.property_unit,
			"fee_item": fee_item_name,
			"fee_rule": fee_rule_name,
			"start_date": self.start_date,
			"end_date": self.end_date,
			"source_lease": self.name,
		})
		fa.insert(ignore_links=True)
		fa.submit()

	def _get_or_create_fee_item(self, node_type):
		fee_item_name = f"{node_type}租赁费" if node_type else "租赁费"
		if not frappe.db.exists("Fee Item", fee_item_name):
			frappe.get_doc({
				"doctype": "Fee Item",
				"fee_name": fee_item_name,
				"fee_type": "其他",
				"unit_of_measure": "元/月",
				"status": "Active",
			}).insert(ignore_permissions=True)
		return fee_item_name

	def _get_or_create_fee_rule(self, fee_item_name, monthly_rent):
		months = CYCLE_MONTHS.get(self.billing_cycle, 1)
		unit_price = monthly_rent * months

		filters = {
			"fee_item": fee_item_name,
			"calculation_method": "固定金额",
			"billing_cycle": self.billing_cycle,
			"unit_price": unit_price,
			"status": "Active",
		}

		existing = frappe.db.get_value("Fee Rule", filters, "name")
		if existing:
			return existing

		rule = frappe.get_doc({"doctype": "Fee Rule", **filters})
		rule.insert(ignore_permissions=True, ignore_links=True)
		return rule.name
