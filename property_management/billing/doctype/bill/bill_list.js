frappe.listview_settings["Bill"] = {
	filters: [["docstatus", "=", 1]],

	onload(listview) {
		listview.page.add_inner_button(__("未付款"), () => {
			listview.filter_area.add([[listview.doctype, "bill_status", "in", "Unpaid,Overdue"]]);
		});
		listview.page.add_inner_button(__("本月账期"), () => {
			const now = frappe.datetime.get_today();
			const start = frappe.datetime.month_start(now);
			const end = frappe.datetime.month_end(now);
			listview.filter_area.add([
				[listview.doctype, "period_start", ">=", start],
				[listview.doctype, "period_start", "<=", end],
			]);
		});
	},

	get_indicator(doc) {
		const map = {
			"Paid":    ["已付清",   "green"],
			"Partial": ["部分付款", "orange"],
			"Overdue": ["已逾期",   "red"],
			"Unpaid":  ["未付款",   "gray"],
		};
		const entry = map[doc.bill_status];
		if (entry) return entry;
		// fallback to docstatus
		if (doc.docstatus === 0) return ["草稿", "red"];
		if (doc.docstatus === 1) return ["已提交", "blue"];
		return ["已取消", "gray"];
	},
};
