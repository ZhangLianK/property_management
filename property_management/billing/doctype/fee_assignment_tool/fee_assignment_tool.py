from uuid import uuid4

import frappe
from frappe.model.document import Document


class FeeAssignmentTool(Document):
    def onload(self):
        if not frappe.db.exists("Fee Assignment Tool", "Fee Assignment Tool"):
            doc = frappe.new_doc("Fee Assignment Tool")
            doc.flags.ignore_permissions = True
            doc.save()
            frappe.db.commit()


@frappe.whitelist()
def get_preview(scope_unit=None, reference_date=None):
    """返回矩阵：行=叶子资产，列=所有费用项目，格=参考日期有效的 Fee Assignment"""
    frappe.has_permission("Fee Assignment", "read", throw=True)
    units = _get_leaf_units(scope_unit)
    if not units:
        return {"units": [], "fee_items": [], "matrix": {}}

    unit_names = [u.name for u in units]

    fee_items = frappe.db.get_all("Fee Item", fields=["name", "fee_name"], order_by="fee_name")

    filters = {
        "property_unit": ["in", unit_names],
        "docstatus": 1,
    }
    if reference_date:
        filters["start_date"] = ["<=", reference_date]
        filters["end_date"] = ["is", "not set"]
        # 查两批：end_date 为空 且 start_date <= reference_date
        # 以及 end_date >= reference_date 且 start_date <= reference_date
        assignments_no_end = frappe.db.get_all(
            "Fee Assignment",
            filters={
                "property_unit": ["in", unit_names],
                "docstatus": 1,
                "start_date": ["<=", reference_date],
                "end_date": ["is", "not set"],
            },
            fields=["property_unit", "fee_item", "fee_rule", "name", "start_date", "end_date"],
        )
        assignments_with_end = frappe.db.get_all(
            "Fee Assignment",
            filters={
                "property_unit": ["in", unit_names],
                "docstatus": 1,
                "start_date": ["<=", reference_date],
                "end_date": [">=", reference_date],
            },
            fields=["property_unit", "fee_item", "fee_rule", "name", "start_date", "end_date"],
        )
        assignments = assignments_no_end + assignments_with_end
    else:
        assignments = frappe.db.get_all(
            "Fee Assignment",
            filters={
                "property_unit": ["in", unit_names],
                "docstatus": 1,
                "end_date": ["is", "not set"],
            },
            fields=["property_unit", "fee_item", "fee_rule", "name", "start_date", "end_date"],
        )

    # 批量查询涉及到的 Fee Rule 计费信息
    rule_names = list({a.fee_rule for a in assignments if a.fee_rule})
    rule_info = {}
    if rule_names:
        rules = frappe.db.get_all(
            "Fee Rule",
            filters={"name": ["in", rule_names]},
            fields=["name", "calculation_method", "unit_price", "billing_cycle"],
        )
        rule_info = {r.name: r for r in rules}

    matrix = {}
    for u in units:
        matrix[u.name] = {}
    for a in assignments:
        rule = rule_info.get(a.fee_rule, {})
        matrix[a.property_unit][a.fee_item] = {
            "fee_rule": a.fee_rule,
            "name": a.name,
            "start_date": str(a.start_date),
            "end_date": str(a.end_date) if a.end_date else "",
            "calculation_method": rule.get("calculation_method", ""),
            "unit_price": rule.get("unit_price", ""),
            "billing_cycle": rule.get("billing_cycle", ""),
        }

    return {
        "units": [{"name": u.name, "unit_name": u.unit_name} for u in units],
        "fee_items": [{"name": f.name, "fee_name": f.fee_name} for f in fee_items],
        "matrix": matrix,
    }


@frappe.whitelist()
def run_fee_assignment_tool(scope_unit, start_date, end_date, fee_items):
    frappe.has_permission("Fee Assignment", "create", throw=True)
    frappe.has_permission("Fee Assignment", "submit", throw=True)
    import json
    if isinstance(fee_items, str):
        fee_items = json.loads(fee_items)

    if not fee_items:
        frappe.throw("请至少添加一条收费项目配置")
    if not start_date:
        frappe.throw("请填写开始日期")
    start_date = frappe.utils.getdate(start_date)
    end_date = frappe.utils.getdate(end_date) if end_date else None
    if end_date and end_date < start_date:
        frappe.throw("结束日期不能早于开始日期")

    # 所有规则先校验，避免无效输入截断已有配置。
    seen = set()
    for row in fee_items:
        fee_item, fee_rule = row.get("fee_item"), row.get("fee_rule")
        if not fee_item or not fee_rule:
            frappe.throw("每条配置都必须填写费用项目和收费规则")
        if fee_item in seen:
            frappe.throw(f"费用项目 {fee_item} 重复出现")
        seen.add(fee_item)
        rule = frappe.get_doc("Fee Rule", fee_rule)
        rule.check_permission("read")
        if rule.fee_item != fee_item or rule.status != "Active":
            frappe.throw(f"收费规则 {fee_rule} 未启用或不属于费用项目 {fee_item}")

    units = _get_leaf_units(scope_unit or None)
    if not units:
        frappe.throw("所选范围下没有叶子资产节点")

    created = 0
    updated = 0
    errors = []

    for unit in units:
        for row in fee_items:
            fee_item = row.get("fee_item")
            fee_rule = row.get("fee_rule")
            save_point = "fee_assignment_" + uuid4().hex
            frappe.db.savepoint(save_point)
            try:
                existing = frappe.db.get_value(
                    "Fee Assignment",
                    {
                        "property_unit": unit.name,
                        "fee_item": fee_item,
                        "docstatus": 1,
                        "end_date": ["is", "not set"],
                    },
                    "name",
                    for_update=True,
                )
                if existing:
                    old_doc = frappe.get_doc("Fee Assignment", existing)
                    old_doc.check_permission("write")
                    if start_date <= frappe.utils.getdate(old_doc.start_date):
                        frappe.throw("新配置开始日期必须晚于已有配置开始日期")
                    old_doc.db_set("end_date", frappe.utils.add_days(start_date, -1))

                fa = frappe.get_doc({
                    "doctype": "Fee Assignment",
                    "property_unit": unit.name,
                    "fee_item": fee_item,
                    "fee_rule": fee_rule,
                    "start_date": start_date,
                    "end_date": end_date or None,
                })
                fa.insert()
                fa.submit()
                created += 1
                if existing:
                    updated += 1
            except Exception as e:
                frappe.db.rollback(save_point=save_point)
                errors.append(f"{unit.name} / {fee_item}：{e}")
            finally:
                frappe.db.release_savepoint(save_point)

    return {"created": created, "updated": updated, "errors": errors}


@frappe.whitelist()
def delete_fee_assignments(scope_unit, fee_items):
    frappe.has_permission("Fee Assignment", "cancel", throw=True)
    import json
    if isinstance(fee_items, str):
        fee_items = json.loads(fee_items)

    if not fee_items:
        frappe.throw("请至少添加一条收费项目配置")

    units = _get_leaf_units(scope_unit or None)
    if not units:
        frappe.throw("所选范围下没有叶子资产节点")

    unit_names = [u.name for u in units]
    fee_item_names = [r.get("fee_item") for r in fee_items if r.get("fee_item")]

    records = frappe.db.get_all(
        "Fee Assignment",
        filters={
            "property_unit": ["in", unit_names],
            "fee_item": ["in", fee_item_names],
            "docstatus": 1,
        },
        pluck="name",
    )

    cancelled = 0
    errors = []

    for name in records:
        save_point = "cancel_assignment_" + uuid4().hex
        frappe.db.savepoint(save_point)
        try:
            doc = frappe.get_doc("Fee Assignment", name)
            doc.cancel()
            cancelled += 1
        except Exception as e:
            frappe.db.rollback(save_point=save_point)
            errors.append(f"{name}：{e}")
        finally:
            frappe.db.release_savepoint(save_point)

    return {"cancelled": cancelled, "errors": errors}


def _get_leaf_units(scope_unit=None):
    if scope_unit:
        frappe.get_doc("Property Unit", scope_unit).check_permission("read")
        from frappe.utils.nestedset import get_descendants_of
        descendants = get_descendants_of("Property Unit", scope_unit, ignore_permissions=True)
        if not descendants:
            return []
        return frappe.get_list(
            "Property Unit",
            filters={"name": ["in", descendants], "is_group": 0},
            fields=["name", "unit_name"],
            order_by="unit_name",
            limit_page_length=0,
        )
    return frappe.get_list(
        "Property Unit",
        filters={"is_group": 0},
        fields=["name", "unit_name"],
        order_by="unit_name",
        limit_page_length=0,
    )
