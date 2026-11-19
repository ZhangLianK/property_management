frappe.ui.form.on("Property Billing Relation", {
	setup(frm) {
		frm.set_query("property_unit", () => ({
			filters: { is_group: 0 },
		}));
	},
});
