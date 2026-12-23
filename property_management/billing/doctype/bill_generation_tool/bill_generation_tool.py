import frappe
from frappe.model.document import Document


class BillGenerationTool(Document):
    def onload(self):
        if not frappe.db.exists("Bill Generation Tool", "Bill Generation Tool"):
            doc = frappe.new_doc("Bill Generation Tool")
            doc.flags.ignore_permissions = True
            doc.save()
            frappe.db.commit()


@frappe.whitelist()
def run_bill_generation(target_type, target_value, target_end_date):
    frappe.has_permission("Bill Generation", "create", throw=True)
    frappe.has_permission("Bill Generation", "write", throw=True)
    frappe.has_permission("Bill", "create", throw=True)
    frappe.has_permission("Bill", "write", throw=True)
    if not target_type:
        frappe.throw("请选择目标类型")
    if not target_value:
        frappe.throw("请填写目标值")
    if not target_end_date:
        frappe.throw("请填写生成至日期")
    if target_type not in ("Community", "Property Unit", "Bill To Party"):
        frappe.throw("无效的目标类型")
    frappe.get_doc(target_type, target_value).check_permission("read")

    # 创建 Bill Generation 执行日志
    bg = frappe.get_doc({
        "doctype": "Bill Generation",
        "target_type": target_type,
        f"target_{'community' if target_type == 'Community' else 'unit' if target_type == 'Property Unit' else 'bill_to_party'}": target_value,
        "target_end_date": target_end_date,
        "status": "Generating",
    })
    bg.insert()

    from property_management.billing.utils.bill_generator import generate_bills
    result = generate_bills(target_type, target_value, target_end_date, bg.name)

    return {
        "bill_generation": bg.name,
        "generated": result["generated"],
        "skipped": result["skipped"],
        "error_count": len(result["errors"]),
        "errors": result["errors"][:20],
    }
