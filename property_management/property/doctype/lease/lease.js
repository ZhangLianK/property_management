frappe.ui.form.on("Lease", {
	setup(frm) {
		frm.set_query("property_unit", "properties", () => ({
			filters: { is_group: 0 },
		}));
	},
});
