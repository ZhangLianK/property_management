import frappe
from frappe.model.document import Document

CYCLE_MAP = {"按月": "月", "按季": "季", "按年": "年"}
METHOD_MAP = {"固定金额": "固定", "按面积": "按面积", "阶梯": "阶梯"}


class FeeRule(Document):
    def before_save(self):
        self._update_title()

    def _update_title(self):
        parts = []
        if self.fee_item:
            parts.append(self.fee_item)
        if self.calculation_method:
            parts.append(METHOD_MAP.get(self.calculation_method, self.calculation_method))
        if self.unit_price and self.calculation_method != "阶梯":
            parts.append(f"{self.unit_price}元")
        if self.billing_cycle:
            parts.append(f"/{CYCLE_MAP.get(self.billing_cycle, self.billing_cycle)}")
        self.title = " ".join(parts)
