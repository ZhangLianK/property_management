frappe.ui.form.on("Lease", {
	setup(frm) {
		frm.set_query("property_unit", "properties", () => ({
			query: "property_management.property.doctype.property_unit.property_unit.search_leaf_units",
		}));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("租约变更"), () => {
				show_change_dialog(frm);
			}, __("操作"));

			frm.add_custom_button(__("续期"), () => {
				show_extend_dialog(frm, false);
			}, __("操作"));

			frm.add_custom_button(__("提前结束"), () => {
				show_extend_dialog(frm, true);
			}, __("操作"));
		}

		if (frm.doc.docstatus === 0 && !frm.doc.__islocal) {
			frm.add_custom_button(__("批量添加资产"), () => {
				show_bulk_add_dialog(frm);
			}, __("操作"));
		}
	},
});

function show_change_dialog(frm) {
	// 动态生成租金输入行（每个资产一行）
	const rent_fields = (frm.doc.properties || []).flatMap((row, idx) => [
		{
			fieldname: `unit_label_${idx}`,
			fieldtype: "HTML",
			options: `<div style="padding:4px 0;font-weight:500">${row.property_unit}${row.node_type ? " (" + row.node_type + ")" : ""}</div>`,
		},
		{
			fieldname: `rent_${idx}`,
			fieldtype: "Currency",
			label: "月租金",
			default: row.rent_amount,
			description: `原租金：${row.rent_amount || 0}`,
		},
	]);

	const d = new frappe.ui.Dialog({
		title: "租约变更",
		fields: [
			{
				fieldname: "change_type",
				fieldtype: "Select",
				label: "变更类型",
				options: "只改租金\n只换租客\n租客和租金都变",
				reqd: 1,
				default: "只改租金",
				description: "只改租金：沿用原收费关系，新建收费规则；只换租客：原收费规则不变，新建收费关系；都变：全部重新创建",
			},
			{
				fieldname: "change_date",
				fieldtype: "Date",
				label: "变更生效日期",
				reqd: 1,
				description: "新租约从此日期开始，旧租约及其费用分配将在前一天结束",
			},
			{
				fieldname: "new_tenant",
				fieldtype: "Link",
				label: "新租客",
				options: "Bill To Party",
				depends_on: "eval:['只换租客','租客和租金都变'].includes(doc.change_type)",
				mandatory_depends_on: "eval:['只换租客','租客和租金都变'].includes(doc.change_type)",
				description: "变更后的租客",
			},
			{
				fieldname: "sec_rent",
				fieldtype: "Section Break",
				label: "新租金",
				depends_on: "eval:['只改租金','租客和租金都变'].includes(doc.change_type)",
			},
			...rent_fields.map(f => ({
				...f,
				depends_on: "eval:['只改租金','租客和租金都变'].includes(doc.change_type)",
			})),
		],
		primary_action_label: "确认变更",
		primary_action(values) {
			const change_type_map = {
				"只改租金": "rent",
				"只换租客": "tenant",
				"租客和租金都变": "both",
			};
			// 收集各资产的新租金
			const properties = (frm.doc.properties || []).map((row, idx) => ({
				property_unit: row.property_unit,
				rent_amount: values[`rent_${idx}`] !== undefined ? values[`rent_${idx}`] : row.rent_amount,
			}));
			frappe.call({
				method: "property_management.property.doctype.lease.lease.renew_lease",
				args: {
					source_lease: frm.doc.name,
					change_date: values.change_date,
					change_type: change_type_map[values.change_type],
					new_tenant: values.new_tenant || null,
					properties: JSON.stringify(properties),
				},
				freeze: true,
				freeze_message: "正在创建新租约...",
				callback(r) {
					if (r.message) {
						d.hide();
						frappe.show_alert({
							message: `新租约 ${r.message} 已创建并提交`,
							indicator: "green",
						});
						frappe.set_route("Form", "Lease", r.message);
					}
				},
			});
		},
	});
	d.show();
}

function show_extend_dialog(frm, early_termination = false) {
	const title = early_termination ? "提前结束" : "续期";
	const label = early_termination ? "提前结束日期" : "新结束日期";
	const desc = early_termination
		? "租约将提前结束至此日期，同步更新关联的收费关系和费用分配"
		: "延长租约至此日期，同步更新关联的收费关系和费用分配";

	const d = new frappe.ui.Dialog({
		title: title,
		fields: [
			{
				fieldname: "new_end_date",
				fieldtype: "Date",
				label: label,
				reqd: 1,
				default: frm.doc.end_date,
				description: desc,
			},
		],
		primary_action_label: "确认",
		primary_action(values) {
			if (early_termination) {
				if (frm.doc.end_date && values.new_end_date >= frm.doc.end_date) {
					frappe.msgprint("提前结束日期必须早于当前结束日期");
					return;
				}
			} else {
				if (frm.doc.end_date && values.new_end_date <= frm.doc.end_date) {
					frappe.msgprint("新结束日期必须晚于当前结束日期");
					return;
				}
			}
			frappe.call({
				method: "property_management.property.doctype.lease.lease.extend_lease",
				args: {
					source_lease: frm.doc.name,
					new_end_date: values.new_end_date,
				},
				freeze: true,
				freeze_message: early_termination ? "正在更新结束日期..." : "正在更新租约...",
				callback(r) {
					if (r.message) {
						d.hide();
						frappe.show_alert({
							message: early_termination ? "提前结束日期已更新" : "续期成功，相关记录已同步更新",
							indicator: "green",
						});
						frm.reload_doc();
					}
				},
			});
		},
	});
	d.show();
}

function show_bulk_add_dialog(frm) {
	const d = new frappe.ui.Dialog({
		title: "批量添加资产",
		fields: [
			{
				fieldname: "group_unit",
				fieldtype: "Link",
				label: "选择分组节点",
				options: "Property Unit",
				reqd: 1,
				get_query: () => ({
					query: "property_management.property.doctype.property_unit.property_unit.search_group_units",
				}),
				description: "选择项目、小区、楼栋或单元节点，将自动添加其下所有叶子资产",
			},
		],
		primary_action_label: "添加",
		primary_action(values) {
			frappe.call({
				method: "property_management.property.doctype.lease.lease.get_leaf_units",
				args: { group_unit: values.group_unit },
				callback(r) {
					if (!r.message || !r.message.length) {
						frappe.msgprint("该节点下没有可用的叶子资产");
						return;
					}
					const existing = new Set(
						(frm.doc.properties || []).map(row => row.property_unit)
					);
					let added = 0;
					r.message.forEach(unit => {
						if (!existing.has(unit.name)) {
							const row = frm.add_child("properties");
							row.property_unit = unit.name;
							existing.add(unit.name);
							added++;
						}
					});
					frm.refresh_field("properties");
					frappe.show_alert({
						message: `已添加 ${added} 个资产，跳过 ${r.message.length - added} 个（已存在）`,
						indicator: "green",
					});
					d.hide();
				},
			});
		},
	});
	d.show();
}
