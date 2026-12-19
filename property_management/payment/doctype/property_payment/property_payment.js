frappe.ui.form.on("Property Payment", {
	onload(frm) {
		const bill_name = frappe.route_options && frappe.route_options.__onload_bill;
		if (!frm.is_new() || !bill_name) return;

		delete frappe.route_options.__onload_bill;
		frm._skip_bill_to_party_trigger = true;

		frappe.db.get_doc("Bill", bill_name).then(bill => {
			frm.set_value("bill_to_party", bill.bill_to_party);
			frm.clear_table("bills");
			const row = frm.add_child("bills");
			row.bill          = bill.name;
			row.bill_to_party = bill.bill_to_party;
			row.period_start  = bill.period_start;
			row.period_end    = bill.period_end;
			row.total_amount  = bill.total_amount;
			row.balance_amount = bill.balance_amount;
			row.write_off_amount = bill.balance_amount;
			frm.refresh_field("bills");
			_recalc_total(frm);
			frm._skip_bill_to_party_trigger = false;
		});
	},

	bill_to_party(frm) {
		if (frm._skip_bill_to_party_trigger) return;
		if (!frm.doc.bill_to_party) return;
		frm.clear_table("bills");
		frm.refresh_field("bills");

		frappe.call({
			method: "property_management.payment.doctype.property_payment.property_payment.get_outstanding_bills",
			args: { bill_to_party: frm.doc.bill_to_party },
			callback(r) {
				if (!r.message || !r.message.length) {
					frappe.msgprint({ message: "该收费对象没有待核销账单", indicator: "blue" });
					return;
				}
				r.message.forEach(bill => {
					const row = frm.add_child("bills");
					row.bill = bill.name;
					row.bill_to_party = bill.bill_to_party;
					row.period_start = bill.period_start;
					row.period_end = bill.period_end;
					row.total_amount = bill.total_amount;
					row.balance_amount = bill.balance_amount;
					row.write_off_amount = bill.balance_amount;
				});
				frm.refresh_field("bills");
				_recalc_total(frm);
			},
		});
	},
});

frappe.ui.form.on("Payment Bill Item", {
	write_off_amount(frm) {
		_recalc_total(frm);
	},
	bills_remove(frm) {
		_recalc_total(frm);
	},
});

function _recalc_total(frm) {
	const total = (frm.doc.bills || []).reduce((s, r) => s + (r.write_off_amount || 0), 0);
	frm.set_value("total_amount", total);
}
