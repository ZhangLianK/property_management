frappe.ui.form.on("Property Billing Relation", {
	setup(frm) {
		frm.set_query("property_unit", () => ({
			query: "property_management.property.doctype.property_unit.property_unit.search_leaf_units",
		}));
	},
});
