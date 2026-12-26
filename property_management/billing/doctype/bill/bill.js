frappe.ui.form.on("Bill", {
	setup(frm) {
		frm.set_query("property_unit", "details", () => ({
			query: "property_management.property.doctype.property_unit.property_unit.search_leaf_units",
		}));
	},

	refresh(frm) {
		const color_map = {
			"Paid":    "green",
			"Partial": "orange",
			"Overdue": "red",
			"Unpaid":  "gray",
		};
		const label_map = {
			"Paid":    "已付清",
			"Partial": "部分付款",
			"Overdue": "已逾期",
			"Unpaid":  "未付款",
		};
		const status = frm.doc.bill_status;
		if (frm.doc.docstatus === 1 && status) {
			frm.page.set_indicator(label_map[status] || status, color_map[status] || "gray");
		}

		if (frm.doc.docstatus === 1 && frm.doc.bill_status !== "Paid") {
			frm.add_custom_button(__("付款"), () => {
				frappe.route_options = {
					bill_to_party: frm.doc.bill_to_party,
					__onload_bill: frm.doc.name,
				};
				frappe.new_doc("Property Payment");
			}, __("创建"));
		}

		if (frm.doc.docstatus === 1 && frappe.model.can_read("Property Payment")) {
			frappe.db.get_list("Payment Bill Item", {
				parent_doctype: "Property Payment",
				filters: { bill: frm.doc.name, parenttype: "Property Payment" },
				fields: ["parent"],
				limit: 0,
			}).then(rows => {
				const count = new Set(rows.map(r => r.parent)).size;
				if (!count) return;
				const inject = () => frm.dashboard.set_badge_count_for_external_link("Property Payment", 0, count);
				if (typeof frm.dashboard?.update_badges === "function") {
					const _orig = frm.dashboard.update_badges.bind(frm.dashboard);
					frm.dashboard.update_badges = function(badge_count) {
						_orig(badge_count);
						inject();
					};
				}
				inject();
			});
		}
	},
});
