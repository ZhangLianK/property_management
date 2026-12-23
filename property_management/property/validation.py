"""Shared server-side validation for property business documents."""

import frappe
from frappe.utils import getdate


def validate_leaf_unit(property_unit):
    if not property_unit:
        frappe.throw("请选择资产单位。")
    unit = frappe.db.get_value("Property Unit", property_unit, ["name", "is_group"], as_dict=True)
    if not unit:
        frappe.throw(f"资产单位 {property_unit} 不存在。")
    if unit.is_group:
        frappe.throw(f"资产单位 {property_unit} 是分组节点，请选择叶子资产。")


def validate_date_range(start_date, end_date):
    if not start_date:
        frappe.throw("请填写开始日期。")
    if end_date and getdate(end_date) < getdate(start_date):
        frappe.throw("结束日期不能早于开始日期。")
