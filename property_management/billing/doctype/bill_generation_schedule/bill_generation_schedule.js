frappe.ui.form.on("Bill Generation Schedule", {
	setup(frm) {
		// 资产单位选项：支持分组节点（楼栋/单元）和叶子节点
		frm.set_query("target_unit", () => ({
			query: "property_management.property.doctype.property_unit.property_unit.search_group_units",
		}));
	},
});
