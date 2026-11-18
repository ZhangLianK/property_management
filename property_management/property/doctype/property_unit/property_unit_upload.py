import csv
import io

import frappe
from frappe import _


# ── 模板定义 ─────────────────────────────────────────────────────────────────

TEMPLATE_HEADERS = [
	"节点类型",      # 必填
	"项目名称",      # Project Group 必填；其他行用于定位上级
	"小区名称",      # Community Group 及以下必填
	"楼栋",          # Property Group 及以下填写
	"单元",          # Unit / House 填写
	"门牌号",        # House / Parking / Shop 填写
	"楼层",          # House / Storage / Shop 填写
	"面积",          # House / Storage / Shop 填写
	"所属小区代号",  # 关联 Community doctype 的 name（可选）
	"状态",          # 默认 Active
]

VALID_NODE_TYPES = {
	"Project Group", "Community Group", "Property Group",
	"Unit", "House", "Parking", "Storage", "Shop",
}


# ── 下载模板 ──────────────────────────────────────────────────────────────────

@frappe.whitelist()
def download_template():
	sample_rows = [
		TEMPLATE_HEADERS,
		["Project Group",   "华南项目", "",        "",        "",      "",    "",  "",   "",         "Active"],
		["Community Group", "华南项目", "南山小区", "",        "",      "",    "",  "",   "DEMO-C01", "Active"],
		["Property Group",  "华南项目", "南山小区", "1号楼",   "",      "",    "",  "",   "DEMO-C01", "Active"],
		["Property Group",  "华南项目", "南山小区", "2号楼",   "",      "",    "",  "",   "DEMO-C01", "Active"],
		["Unit",            "华南项目", "南山小区", "1号楼",   "1单元", "",    "",  "",   "DEMO-C01", "Active"],
		["Unit",            "华南项目", "南山小区", "1号楼",   "2单元", "",    "",  "",   "DEMO-C01", "Active"],
		["Unit",            "华南项目", "南山小区", "2号楼",   "1单元", "",    "",  "",   "DEMO-C01", "Active"],
		["Unit",            "华南项目", "南山小区", "2号楼",   "2单元", "",    "",  "",   "DEMO-C01", "Active"],
		["House",           "华南项目", "南山小区", "1号楼",   "1单元", "101", "1", "90", "DEMO-C01", "Active"],
		["House",           "华南项目", "南山小区", "1号楼",   "1单元", "102", "1", "90", "DEMO-C01", "Active"],
		["House",           "华南项目", "南山小区", "1号楼",   "2单元", "101", "1", "88", "DEMO-C01", "Active"],
		["House",           "华南项目", "南山小区", "2号楼",   "1单元", "101", "1", "90", "DEMO-C01", "Active"],
		["House",           "华南项目", "南山小区", "2号楼",   "2单元", "101", "1", "90", "DEMO-C01", "Active"],
		["Property Group",  "华南项目", "南山小区", "地下车库","",      "",    "",  "",   "DEMO-C01", "Active"],
		["Parking",         "华南项目", "南山小区", "地下车库","",      "A01", "",  "",   "DEMO-C01", "Active"],
		["Parking",         "华南项目", "南山小区", "地下车库","",      "A02", "",  "",   "DEMO-C01", "Active"],
	]

	output = io.StringIO()
	csv.writer(output).writerows(sample_rows)
	csv_content = "﻿" + output.getvalue()  # BOM for Excel UTF-8

	frappe.response["filename"] = "property_unit_template.csv"
	frappe.response["filecontent"] = csv_content.encode("utf-8")
	frappe.response["type"] = "download"
	frappe.response["content_type"] = "text/csv; charset=utf-8"


# ── 上传入口 ──────────────────────────────────────────────────────────────────

@frappe.whitelist()
def upload_property_units(file_url, skip_existing=1):
	skip_existing = frappe.utils.cint(skip_existing)

	file_doc = frappe.get_doc("File", {"file_url": file_url})
	with open(file_doc.get_full_path(), "rb") as f:
		content = f.read().decode("utf-8-sig")

	reader = csv.DictReader(io.StringIO(content))
	if not reader.fieldnames:
		frappe.throw(_("CSV 文件为空或格式错误"))
	missing = [h for h in ["节点类型", "项目名称"] if h not in reader.fieldnames]
	if missing:
		frappe.throw(_("缺少必要列：{0}").format(", ".join(missing)))

	rows = list(reader)
	created = 0
	skipped = 0
	errors = []

	# key(tuple) → frappe name，同时覆盖存量和本次新建
	cache = _build_existing_cache()

	for idx, row in enumerate(rows, start=2):
		try:
			r = _parse_row(row)
			if not r:
				continue

			if r["node_type"] not in VALID_NODE_TYPES:
				errors.append({"row": idx, "msg": f"节点类型 '{r['node_type']}' 无效"})
				continue

			key = _node_key(r)
			if key in cache:
				skipped += 1
				continue

			parent_key = _parent_key(r)
			if parent_key is None:
				# Project Group 挂在 UNIT-0000
				parent_name = "UNIT-0000"
			else:
				parent_name = cache.get(parent_key)
				if not parent_name:
					errors.append({
						"row": idx,
						"msg": f"找不到上级节点，请确认父级行已在此行之前（{_key_desc(parent_key)}）",
					})
					continue

			unit_name = _build_unit_name(r)
			doc = frappe.get_doc({
				"doctype": "Property Unit",
				"naming_series": "UNIT-.####",
				"unit_name": unit_name,
				"node_type": r["node_type"],
				"parent_property_unit": parent_name,
				"community": r["community"] or None,
				"building_code": r["building"] or None,
				"unit_no": r["unit_no"] or None,
				"floor": frappe.utils.cint(r["floor"]) if r["floor"] else None,
				"door_no": r["door_no"] or None,
				"area": frappe.utils.flt(r["area"]) if r["area"] else None,
				"status": r["status"] or "Active",
			})
			doc.insert(ignore_permissions=True)
			cache[key] = doc.name
			created += 1

		except Exception as e:
			errors.append({"row": idx, "msg": str(e)})

	frappe.db.commit()
	return {"created": created, "skipped": skipped, "errors": errors}


# ── 行解析 ────────────────────────────────────────────────────────────────────

def _parse_row(row):
	node_type = (row.get("节点类型") or "").strip()
	if not node_type:
		return None
	return {
		"node_type":       node_type,
		"project":         (row.get("项目名称") or "").strip(),
		"community_name":  (row.get("小区名称") or "").strip(),
		"community":       (row.get("所属小区代号") or "").strip(),
		"building":        (row.get("楼栋") or "").strip(),
		"unit_no":         (row.get("单元") or "").strip(),
		"door_no":         (row.get("门牌号") or "").strip(),
		"floor":           (row.get("楼层") or "").strip(),
		"area":            (row.get("面积") or "").strip(),
		"status":          (row.get("状态") or "Active").strip(),
	}


# ── Key 规则（新旧数据统一）──────────────────────────────────────────────────
#
# key 是一个 tuple，结构完整描述节点在树中的唯一位置，
# 不依赖 unit_name（unit_name 是派生值，可能被修改）。

def _node_key(r):
	nt = r["node_type"]
	p, c, b, u, d = r["project"], r["community_name"], r["building"], r["unit_no"], r["door_no"]
	if nt == "Project Group":
		return ("PG", p)
	if nt == "Community Group":
		return ("CG", p, c)
	if nt == "Property Group":
		return ("BG", p, c, b)
	if nt == "Unit":
		return ("UN", p, c, b, u)
	# 叶子节点含门牌号和类型，同楼同单元不同门牌各自独立
	return ("LF", p, c, b, u, d, nt)


def _parent_key(r):
	nt = r["node_type"]
	p, c, b, u = r["project"], r["community_name"], r["building"], r["unit_no"]
	if nt == "Project Group":
		return None  # 父节点为固定根 UNIT-0000
	if nt == "Community Group":
		return ("PG", p)
	if nt == "Property Group":
		return ("CG", p, c)
	if nt == "Unit":
		return ("BG", p, c, b)
	# House / Parking / Storage / Shop
	if u:
		return ("UN", p, c, b, u)   # 有单元 → 挂 Unit
	return ("BG", p, c, b)          # 无单元 → 挂 Property Group


def _key_desc(key):
	labels = {"PG": "项目", "CG": "小区", "BG": "楼栋/分组", "UN": "单元"}
	return f"{labels.get(key[0], key[0])}({' / '.join(str(x) for x in key[1:])})"


# ── 自动拼接名称 ───────────────────────────────────────────────────────────────

def _build_unit_name(r):
	nt = r["node_type"]
	b, u, d = r["building"], r["unit_no"], r["door_no"]
	if nt == "Project Group":
		return r["project"]
	if nt == "Community Group":
		return r["community_name"]
	if nt == "Property Group":
		return b
	if nt == "Unit":
		return f"{b}{u}"
	if nt == "House":
		return f"{b}{u}{d}室" if u else f"{b}{d}室"
	if nt == "Parking":
		return f"车位{d}" if d else f"{b}车位"
	if nt in ("Storage", "Shop"):
		return f"{b}{u}{d}" if u else f"{b}{d}"
	return d or b


# ── 存量缓存重建 ──────────────────────────────────────────────────────────────
#
# 存量节点没有"项目名称/小区名称"列，需通过向上遍历父节点链重建完整路径。

def _build_existing_cache():
	all_units = frappe.db.get_all(
		"Property Unit",
		fields=["name", "node_type", "unit_name", "parent_property_unit",
		        "building_code", "unit_no", "door_no"],
		filters={"docstatus": ["<", 2]},
	)
	by_name = {r.name: r for r in all_units}

	def get_path(name):
		"""向上遍历，返回 (project, community_name, building, unit_no, door_no, node_type)"""
		node = by_name.get(name)
		if not node:
			return None
		nt = node.node_type
		if nt == "Project Group":
			return (node.unit_name, "", "", "", "", nt)
		if nt == "Community Group":
			parent_path = get_path(node.parent_property_unit)
			if not parent_path:
				return None
			return (parent_path[0], node.unit_name, "", "", "", nt)
		if nt == "Property Group":
			parent_path = get_path(node.parent_property_unit)
			if not parent_path:
				return None
			return (parent_path[0], parent_path[1], node.unit_name, "", "", nt)
		if nt == "Unit":
			parent_path = get_path(node.parent_property_unit)
			if not parent_path:
				return None
			return (parent_path[0], parent_path[1], parent_path[2], node.unit_name, "", nt)
		# 叶子
		parent_path = get_path(node.parent_property_unit)
		if not parent_path:
			return None
		return (parent_path[0], parent_path[1], parent_path[2], parent_path[3],
		        node.door_no or "", nt)

	cache = {}
	for unit in all_units:
		path = get_path(unit.name)
		if not path:
			continue
		p, c, b, u, d, nt = path
		r = {"node_type": nt, "project": p, "community_name": c,
		     "building": b, "unit_no": u, "door_no": d}
		cache[_node_key(r)] = unit.name

	return cache
