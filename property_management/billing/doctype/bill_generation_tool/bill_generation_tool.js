frappe.ui.form.on("Bill Generation Tool", {
	refresh(frm) {
		frm.disable_save();
		frm.add_custom_button(__("生成账单"), () => run_tool(frm));
		frm.get_field("result_html").$wrapper.html("");
		_set_unit_query(frm);
	},

	target_type(frm) {
		frm.set_value("target_unit", null);
		frm.set_value("target_community", null);
		frm.set_value("target_bill_to_party", null);
		_set_unit_query(frm);
	},
});

function _set_unit_query(frm) {
	const type = frm.doc.target_type;
	if (type === "楼栋" || type === "单元") {
		frm.set_query("target_unit", () => ({
			query: "property_management.property.doctype.property_unit.property_unit.search_units_by_node_type",
			filters: { node_type: type },
		}));
		frm.fields_dict["target_unit"].df.label = type === "楼栋" ? "目标楼栋" : "目标单元";
	} else if (type === "资产单位") {
		frm.set_query("target_unit", () => ({
			query: "property_management.property.doctype.property_unit.property_unit.search_leaf_units",
		}));
		frm.fields_dict["target_unit"].df.label = "目标资产单位";
	} else {
		frm.set_query("target_unit", () => ({}));
		frm.fields_dict["target_unit"].df.label = "目标资产节点";
	}
	frm.refresh_field("target_unit");
}

function run_tool(frm) {
	const target_type = frm.doc.target_type;
	if (!target_type) {
		frappe.msgprint("请选择目标类型");
		return;
	}

	const backend_type_map = {
		"小区": "Community",
		"楼栋": "Property Unit",
		"单元": "Property Unit",
		"资产单位": "Property Unit",
		"收费对象": "Bill To Party",
	};

	const target_value_map = {
		"小区": frm.doc.target_community,
		"楼栋": frm.doc.target_unit,
		"单元": frm.doc.target_unit,
		"资产单位": frm.doc.target_unit,
		"收费对象": frm.doc.target_bill_to_party,
	};

	const backend_type = backend_type_map[target_type];
	const target_value = target_value_map[target_type];

	if (!target_value) {
		frappe.msgprint("请填写目标值");
		return;
	}
	if (!frm.doc.target_end_date) {
		frappe.msgprint("请填写生成至日期");
		return;
	}

	const $result = frm.get_field("result_html").$wrapper;
	$result.html(`<div class="text-muted" style="padding:8px">生成中，请稍候...</div>`);

	frappe.call({
		method: "property_management.billing.doctype.bill_generation_tool.bill_generation_tool.run_bill_generation",
		args: {
			target_type: backend_type,
			target_value,
			target_end_date: frm.doc.target_end_date,
		},
		callback(r) {
			if (!r.message) return;
			const { bill_generation } = r.message;
			frappe.set_route("Form", "Bill Generation", bill_generation);
		},
	});
}
