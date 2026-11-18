import frappe


def after_install():
	create_fee_items()
	create_fee_rules()
	create_sample_data()


# ── 收费项目 ────────────────────────────────────────────────────────────────

FEE_ITEMS = [
	{"fee_name": "物业费",  "fee_type": "物业费",  "unit_of_measure": "元/㎡/月"},
	{"fee_name": "停车费",  "fee_type": "停车费",  "unit_of_measure": "元/车位/月"},
	{"fee_name": "水费",    "fee_type": "水费",    "unit_of_measure": "元/吨"},
	{"fee_name": "电费",    "fee_type": "电费",    "unit_of_measure": "元/度"},
	{"fee_name": "燃气费",  "fee_type": "燃气费",  "unit_of_measure": "元/方"},
	{"fee_name": "垃圾处理费", "fee_type": "其他", "unit_of_measure": "元/月"},
]

def create_fee_items():
	for item in FEE_ITEMS:
		if not frappe.db.exists("Fee Item", item["fee_name"]):
			doc = frappe.get_doc({"doctype": "Fee Item", "status": "Active", **item})
			doc.insert(ignore_permissions=True)
	frappe.db.commit()


# ── 收费规则 ────────────────────────────────────────────────────────────────

FEE_RULES = [
	{
		"rule_name": "住宅物业费-标准",
		"fee_item": "物业费",
		"calculation_method": "Per Area",
		"unit_price": 2.5,
		"billing_cycle": "Monthly",
	},
	{
		"rule_name": "商业物业费-标准",
		"fee_item": "物业费",
		"calculation_method": "Per Area",
		"unit_price": 5.0,
		"billing_cycle": "Monthly",
	},
	{
		"rule_name": "地下停车费-月租",
		"fee_item": "停车费",
		"calculation_method": "Fixed",
		"unit_price": 300.0,
		"billing_cycle": "Monthly",
	},
	{
		"rule_name": "地上停车费-月租",
		"fee_item": "停车费",
		"calculation_method": "Fixed",
		"unit_price": 150.0,
		"billing_cycle": "Monthly",
	},
	{
		"rule_name": "水费-阶梯",
		"fee_item": "水费",
		"calculation_method": "Tiered",
		"unit_price": 0,
		"billing_cycle": "Monthly",
		"tiers": [
			{"min_value": 0,   "max_value": 5,   "unit_price": 3.0},
			{"min_value": 5,   "max_value": 10,  "unit_price": 4.5},
			{"min_value": 10,  "max_value": None, "unit_price": 6.0},
		],
	},
	{
		"rule_name": "电费-阶梯",
		"fee_item": "电费",
		"calculation_method": "Tiered",
		"unit_price": 0,
		"billing_cycle": "Monthly",
		"tiers": [
			{"min_value": 0,   "max_value": 50,  "unit_price": 0.52},
			{"min_value": 50,  "max_value": 200, "unit_price": 0.57},
			{"min_value": 200, "max_value": None, "unit_price": 0.82},
		],
	},
	{
		"rule_name": "燃气费-按用量",
		"fee_item": "燃气费",
		"calculation_method": "Fixed",
		"unit_price": 3.5,
		"billing_cycle": "Monthly",
	},
	{
		"rule_name": "垃圾处理费-固定",
		"fee_item": "垃圾处理费",
		"calculation_method": "Fixed",
		"unit_price": 20.0,
		"billing_cycle": "Monthly",
	},
]

def create_fee_rules():
	for rule in FEE_RULES:
		if frappe.db.exists("Fee Rule", rule["rule_name"]):
			continue
		tiers = rule.pop("tiers", [])
		doc = frappe.get_doc({"doctype": "Fee Rule", "status": "Active", **rule})
		for tier in tiers:
			doc.append("tiers", tier)
		doc.insert(ignore_permissions=True)
	frappe.db.commit()


# ── 示例项目数据 ────────────────────────────────────────────────────────────

def create_sample_data():
	_create_project()
	_create_community()
	_create_property_unit_tree()
	frappe.db.commit()


def _create_project():
	if frappe.db.exists("Project", "DEMO"):
		return
	frappe.get_doc({
		"doctype": "Project",
		"project_code": "DEMO",
		"project_name": "示例项目",
		"address": "某市某区某街道1号",
		"status": "Active",
	}).insert(ignore_permissions=True)


def _create_community():
	if frappe.db.exists("Community", "DEMO-C01"):
		return
	frappe.get_doc({
		"doctype": "Community",
		"community_code": "DEMO-C01",
		"community_name": "示例小区",
		"project": "DEMO",
		"address": "某市某区某街道1号",
		"status": "Active",
	}).insert(ignore_permissions=True)


def _create_property_unit_tree():
	# 虚拟根节点（固定 name = UNIT-0000）
	if not frappe.db.exists("Property Unit", "UNIT-0000"):
		doc = frappe.get_doc({
			"doctype": "Property Unit",
			"unit_name": "全部项目",
			"node_type": "Project Group",
			"is_group": 1,
			"parent_property_unit": None,
			"status": "Active",
		})
		doc.insert(ignore_permissions=True, set_name="UNIT-0000")

	# 项目根节点，挂在虚拟根下
	root = _get_or_create_unit(
		unit_name="示例项目",
		node_type="Project Group",
		community=None,
		parent="UNIT-0000",
	)
	# 小区节点
	community_node = _get_or_create_unit(
		unit_name="示例小区",
		node_type="Community Group",
		community="DEMO-C01",
		parent=root,
	)
	# 1号楼：房间直接挂楼栋（无单元）
	building = _get_or_create_unit(
		unit_name="1号楼",
		node_type="Property Group",
		community="DEMO-C01",
		parent=community_node,
		building_code="B01",
	)
	for floor, room in [(1, "101"), (1, "102"), (2, "201")]:
		_get_or_create_unit(
			unit_name=f"1号楼{room}室",
			node_type="House",
			community="DEMO-C01",
			parent=building,
			floor=floor,
			area=90.0,
			building_code="B01",
		)
	# 2号楼：含单元节点，房间挂在单元下
	building2 = _get_or_create_unit(
		unit_name="2号楼",
		node_type="Property Group",
		community="DEMO-C01",
		parent=community_node,
		building_code="B02",
	)
	for unit_no, rooms in [("1单元", [(1, "101"), (1, "102"), (2, "201"), (2, "202")]),
	                        ("2单元", [(1, "101"), (1, "102")])]:
		unit_node = _get_or_create_unit(
			unit_name=f"2号楼{unit_no}",
			node_type="Unit",
			community="DEMO-C01",
			parent=building2,
			building_code="B02",
			unit_no=unit_no,
		)
		for floor, room in rooms:
			_get_or_create_unit(
				unit_name=f"2号楼{unit_no}{room}室",
				node_type="House",
				community="DEMO-C01",
				parent=unit_node,
				floor=floor,
				area=85.0,
				building_code="B02",
				unit_no=unit_no,
			)
	# 车库节点
	garage = _get_or_create_unit(
		unit_name="地下车库",
		node_type="Property Group",
		community="DEMO-C01",
		parent=community_node,
		building_code="G01",
	)
	# 停车位（示例2个）
	for slot in ["A01", "A02"]:
		_get_or_create_unit(
			unit_name=f"停车位{slot}",
			node_type="Parking",
			community="DEMO-C01",
			parent=garage,
		)


def _get_or_create_unit(unit_name, node_type, community, parent, **kwargs):
	existing = frappe.db.get_value(
		"Property Unit", {"unit_name": unit_name, "node_type": node_type}, "name"
	)
	if existing:
		return existing
	doc = frappe.get_doc({
		"doctype": "Property Unit",
		"naming_series": "UNIT-.####",
		"unit_name": unit_name,
		"node_type": node_type,
		"community": community,
		"parent_property_unit": parent,
		"status": "Active",
		**kwargs,
	})
	doc.insert(ignore_permissions=True)
	return doc.name
