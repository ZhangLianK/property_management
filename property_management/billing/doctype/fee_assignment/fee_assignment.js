frappe.ui.form.on("Fee Assignment", {
	setup(frm) {
		frm.set_query("property_unit", () => ({
			query: "property_management.property.doctype.property_unit.property_unit.search_leaf_units",
		}));
	},
});
