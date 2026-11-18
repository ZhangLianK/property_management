import csv
import io

import frappe
from frappe import _


TEMPLATE_HEADERS = [
	"名称",           # unit_name        必填
	"节点类型",        # node_type        必填
	"上级节点名称",    # parent unit_name  可选，留空则挂在 UNIT-0000 下
	"所属小区代号",    # community        可选
	"楼栋代号",        # building_code    可选
	"单元",            # unit_no          可选
	"楼层",            # floor            可选
	"面积",            # area             可选
	"状态",            # status           可选，默认 Active
]

VALID_NODE_TYPES = {
	"Project Group", "Community Group", "Property Group",
	"Unit", "House", "Parking", "Storage", "Shop",
}

GROUP_NODE_TYPES = {"Project Group", "Community Group", "Property Group", "Unit"}

HEADER_MAP = {
	"名称": "unit_name",
	"节点类型": "node_type",
	"上级节点名称": "parent_name",
	"所属小区代号": "community",
	"楼栋代号": "building_code",
	"单元": "unit_no",
	"楼层": "floor",
	"面积": "area",
	"状态": "status",
}


@frappe.whitelist()
def download_template():
	sample_rows = [
		TEMPLATE_HEADERS,
		["华南项目", "Project Group", "", "", "", "", "", "", "Active"],
		["南山小区", "Community Group", "华南项目", "DEMO-C01", "", "", "", "", "Active"],
		["1号楼", "Property Group", "南山小区", "DEMO-C01", "B01", "", "", "", "Active"],
		["1号楼1单元", "Unit", "1号楼", "DEMO-C01", "B01", "1单元", "", "", "Active"],
		["1号楼1单元101室", "House", "1号楼1单元", "DEMO-C01", "B01", "1单元", "1", "90", "Active"],
		["1号楼1单元102室", "House", "1号楼1单元", "DEMO-C01", "B01", "1单元", "1", "90", "Active"],
		["地下车库", "Property Group", "南山小区", "DEMO-C01", "G01", "", "", "", "Active"],
		["停车位A01", "Parking", "地下车库", "DEMO-C01", "", "", "", "", "Active"],
		["停车位A02", "Parking", "地下车库", "DEMO-C01", "", "", "", "", "Active"],
	]

	output = io.StringIO()
	writer = csv.writer(output)
	writer.writerows(sample_rows)
	csv_content = "﻿" + output.getvalue()  # BOM for Excel UTF-8

	frappe.response["filename"] = "property_unit_template.csv"
	frappe.response["filecontent"] = csv_content.encode("utf-8")
	frappe.response["type"] = "download"
	frappe.response["content_type"] = "text/csv; charset=utf-8"


@frappe.whitelist()
def upload_property_units(file_url, skip_existing=1):
	skip_existing = frappe.utils.cint(skip_existing)

	# 读取文件内容
	file_doc = frappe.get_doc("File", {"file_url": file_url})
	file_path = file_doc.get_full_path()
	with open(file_path, "rb") as f:
		raw = f.read()

	# 处理 BOM
	content = raw.decode("utf-8-sig")
	reader = csv.DictReader(io.StringIO(content))

	# 校验表头
	if not reader.fieldnames:
		frappe.throw(_("CSV 文件为空或格式错误"))
	missing = [h for h in TEMPLATE_HEADERS[:2] if h not in reader.fieldnames]
	if missing:
		frappe.throw(_("缺少必要列：{0}").format(", ".join(missing)))

	rows = list(reader)
	created = 0
	skipped = 0
	errors = []

	# 建立本次上传的 unit_name → name 映射（含已存在的）
	name_map = _build_existing_name_map()

	for idx, row in enumerate(rows, start=2):  # 从第2行开始（第1行是表头）
		try:
			data = {HEADER_MAP[k]: v.strip() for k, v in row.items() if k in HEADER_MAP}
			unit_name = data.get("unit_name", "")
			node_type = data.get("node_type", "")

			if not unit_name:
				errors.append({"row": idx, "msg": "名称不能为空"})
				continue
			if node_type not in VALID_NODE_TYPES:
				errors.append({"row": idx, "msg": f"节点类型 '{node_type}' 无效"})
				continue

			# 已存在则跳过
			if unit_name in name_map:
				skipped += 1
				continue

			# 解析父节点
			parent_name_val = data.pop("parent_name", "") or ""
			if parent_name_val:
				parent = name_map.get(parent_name_val)
				if not parent:
					errors.append({"row": idx, "msg": f"找不到上级节点 '{parent_name_val}'，请确认上级节点在本行之前"})
					continue
			else:
				parent = "UNIT-0000"

			# 构造文档
			doc_data = {
				"doctype": "Property Unit",
				"naming_series": "UNIT-.####",
				"unit_name": unit_name,
				"node_type": node_type,
				"parent_property_unit": parent,
				"status": data.get("status") or "Active",
			}
			if data.get("community"):
				doc_data["community"] = data["community"]
			if data.get("building_code"):
				doc_data["building_code"] = data["building_code"]
			if data.get("unit_no"):
				doc_data["unit_no"] = data["unit_no"]
			if data.get("floor"):
				doc_data["floor"] = frappe.utils.cint(data["floor"])
			if data.get("area"):
				doc_data["area"] = frappe.utils.flt(data["area"])

			doc = frappe.get_doc(doc_data)
			doc.insert(ignore_permissions=True)
			name_map[unit_name] = doc.name
			created += 1

		except Exception as e:
			errors.append({"row": idx, "msg": str(e)})

	frappe.db.commit()
	return {"created": created, "skipped": skipped, "errors": errors}


def _build_existing_name_map():
	"""返回 unit_name → name 的映射（已存在的所有记录）"""
	rows = frappe.db.get_all("Property Unit", fields=["name", "unit_name"])
	return {r.unit_name: r.name for r in rows}
