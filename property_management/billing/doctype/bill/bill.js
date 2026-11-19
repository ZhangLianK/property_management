frappe.ui.form.on("Bill", {
	setup(frm) {
		frm.set_query("property_unit", () => ({
			filters: { is_group: 0 },
		}));
	},
});
