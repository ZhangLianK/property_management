frappe.ui.form.on("Fee Assignment", {
	setup(frm) {
		frm.set_query("property_unit", () => ({
			filters: { is_group: 0 },
		}));
	},
});
