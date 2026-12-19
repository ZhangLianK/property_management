frappe.listview_settings["Property Billing Relation"] = {
	onload(listview) {
		// 默认只显示已提交记录
		listview.filter_area.add([
			["Property Billing Relation", "docstatus", "=", 1],
		]);

		// 快捷筛选：当前有效（end_date 为空）
		listview.page.add_action_item(__("仅显示当前有效"), () => {
			listview.filter_area.add([
				["Property Billing Relation", "docstatus", "=", 1],
				["Property Billing Relation", "end_date", "is", "not set"],
			]);
			listview.refresh();
		});

		// 快捷筛选：Owner 类型
		listview.page.add_action_item(__("仅显示业主关系"), () => {
			listview.filter_area.add([
				["Property Billing Relation", "relation_type", "=", "Owner"],
			]);
			listview.refresh();
		});

		// 快捷筛选：Tenant 类型
		listview.page.add_action_item(__("仅显示租户关系"), () => {
			listview.filter_area.add([
				["Property Billing Relation", "relation_type", "=", "Tenant"],
			]);
			listview.refresh();
		});
	},

	// 列表页默认显示列
	add_fields: ["property_unit", "bill_to_party", "relation_type", "start_date", "end_date"],

	get_indicator(doc) {
		if (doc.docstatus === 2) {
			return [__("已取消"), "red", "docstatus,=,2"];
		}
		if (!doc.end_date) {
			return [__("有效"), "green", "end_date,is,not set|docstatus,=,1"];
		}
		const today = frappe.datetime.get_today();
		if (doc.end_date >= today) {
			return [__("有效"), "green", `end_date,>=,${today}|docstatus,=,1`];
		}
		return [__("已终止"), "gray", `end_date,<,${today}|docstatus,=,1`];
	},
};
