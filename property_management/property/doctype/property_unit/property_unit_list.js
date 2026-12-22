frappe.listview_settings["Property Unit"] = {
	onload(listview) {
		listview.filter_area.add([["Property Unit", "is_group", "=", 0]]);
		_add_upload_buttons(listview.page, () => listview.refresh());
	},
};

frappe.treeview_settings["Property Unit"] = {
	get_tree_nodes: "property_management.overrides.treeview.get_children",
	get_label(node) {
		const title = node.data.title || node.label;
		const parts = title.split(" > ");
		return frappe.utils.escape_html(parts[parts.length - 1]);
	},
	onload(treeview) {
		_add_upload_buttons(treeview.page, () => treeview.make_tree());
		// 推迟到 set_menu_item 执行完毕后，再向 Actions 注入按钮
		setTimeout(() => {
			treeview.page.add_action_item(__("按业主生成收费关系"), () => {
				const selected = treeview.tree?.get_selected_node?.();
				const group_unit = selected?.data?.value || null;
				const group_label = selected?.data?.label || "全部资产";
				show_pbr_dialog(group_unit, group_label);
			});
		}, 0);
	},
};

function _add_upload_buttons(page, refresh) {
	page.add_action_item(__("上传主数据"), () => show_upload_dialog(refresh));
	page.add_action_item(__("下载模板"), () => {
		window.open(
			"/api/method/property_management.property.doctype.property_unit.property_unit_upload.download_template",
			"_blank"
		);
	});
}

function show_pbr_dialog(group_unit, group_label) {
	frappe.call({
		method: "property_management.property.doctype.property_unit.property_unit.get_units_with_owners",
		args: { group_unit: group_unit || "" },
		freeze: true,
		freeze_message: "正在读取资产列表...",
		callback(r) {
			if (!r.message || !r.message.length) {
				frappe.msgprint("该节点下没有叶子资产");
				return;
			}
			_show_confirm_dialog(r.message, group_label);
		},
	});
}

function _show_confirm_dialog(units, group_label) {
	const with_owner = units.filter(u => u.has_owner);
	const without_owner = units.filter(u => !u.has_owner);

	let table_html = `
		<div style="margin-bottom:12px;font-size:12px;color:#52514e">
			范围：<strong>${group_label}</strong>
			&nbsp;·&nbsp; 有业主：<strong>${with_owner.length}</strong> 条
			&nbsp;·&nbsp; 无业主（跳过）：<strong>${without_owner.length}</strong> 条
		</div>
		<div style="max-height:260px;overflow-y:auto;border:1px solid #e1e0d9;border-radius:4px">
		<table style="width:100%;border-collapse:collapse;font-size:11.5px">
			<thead>
				<tr style="background:#f9f9f7;border-bottom:1px solid #e1e0d9">
					<th style="padding:6px 10px;text-align:left;color:#52514e">资产</th>
					<th style="padding:6px 10px;text-align:left;color:#52514e">业主</th>
					<th style="padding:6px 10px;text-align:left;color:#52514e">收费对象</th>
				</tr>
			</thead>
			<tbody>`;

	with_owner.forEach(u => {
		table_html += `
			<tr style="border-bottom:1px solid #f0efec">
				<td style="padding:5px 10px">${u.unit_name}</td>
				<td style="padding:5px 10px">${u.owner_name || ""}</td>
				<td style="padding:5px 10px">${u.bill_to_party || ""}</td>
			</tr>`;
	});

	without_owner.forEach(u => {
		table_html += `
			<tr style="border-bottom:1px solid #f0efec;opacity:0.4">
				<td style="padding:5px 10px">${u.unit_name}</td>
				<td style="padding:5px 10px;color:#d03b3b">无业主</td>
				<td style="padding:5px 10px">—</td>
			</tr>`;
	});

	table_html += `</tbody></table></div>`;

	if (!with_owner.length) {
		frappe.msgprint({ title: "无可处理资产", message: "所选范围内所有资产均无业主，无法生成收费关系。", indicator: "orange" });
		return;
	}

	const d = new frappe.ui.Dialog({
		title: "按业主生成收费关系",
		fields: [
			{
				fieldname: "preview_html",
				fieldtype: "HTML",
				options: table_html,
			},
			{
				fieldname: "start_date",
				fieldtype: "Date",
				label: "开始日期",
				reqd: 1,
				description: "收费关系从此日期起生效，同一资产上已有的 Owner 类型收费关系将自动截止",
			},
			{
				fieldname: "end_date",
				fieldtype: "Date",
				label: "结束日期",
				description: "留空表示长期有效",
			},
		],
		primary_action_label: `生成 ${with_owner.length} 条收费关系`,
		primary_action(values) {
			const payload = with_owner.map(u => ({
				property_unit: u.property_unit,
				bill_to_party: u.bill_to_party,
			}));
			frappe.call({
				method: "property_management.property.doctype.property_unit.property_unit.bulk_create_owner_pbr",
				args: {
					units: JSON.stringify(payload),
					start_date: values.start_date,
					end_date: values.end_date || null,
				},
				freeze: true,
				freeze_message: "正在生成收费关系...",
				callback(r) {
					if (r.message) {
						d.hide();
						const { created, skipped, errors } = r.message;
						let msg = `成功生成：<strong>${created}</strong> 条`;
						if (skipped) msg += `，跳过：${skipped} 条`;
						if (errors.length) {
							msg += `<br><br><b>失败（${errors.length} 条）：</b><br>` +
								errors.map(e => `${e.property_unit}：${e.error}`).join("<br>");
						}
						frappe.msgprint({
							title: "生成结果",
							message: msg,
							indicator: errors.length ? "orange" : "green",
						});
					}
				},
			});
		},
	});
	d.show();
}

function show_upload_dialog(refresh) {
	const dialog = new frappe.ui.Dialog({
		title: "上传资产单位主数据",
		fields: [
			{
				fieldname: "info",
				fieldtype: "HTML",
				options: `<div class="alert alert-info">
					<b>上传说明：</b><br>
					• CSV 文件需包含表头行，编码为 UTF-8<br>
					• 每行填写完整的结构信息（项目、小区、楼栋、单元、门牌号），系统自动判断父子关系<br>
					• 父节点须在子节点之前出现（如先填楼栋行，再填房间行）<br>
					• House 名称由系统自动拼接：楼栋 + 单元（可选）+ 门牌号 + "室"<br>
					• 节点类型：Project Group / Community Group / Property Group / Unit / House / Parking / Storage / Shop<br>
					• <a href="/api/method/property_management.property.doctype.property_unit.property_unit_upload.download_template" target="_blank">点此下载模板</a>
				</div>`,
			},
			{
				fieldname: "file",
				fieldtype: "Attach",
				label: "CSV 文件",
				reqd: 1,
				options: { restrictions: { allowed_file_types: [".csv"] } },
			},
			{
				fieldname: "overwrite",
				fieldtype: "Check",
				label: "跳过已存在的节点（不覆盖）",
				default: 1,
			},
		],
		primary_action_label: "开始上传",
		primary_action(values) {
			dialog.disable_primary_action();
			frappe.call({
				method: "property_management.property.doctype.property_unit.property_unit_upload.upload_property_units",
				args: {
					file_url: values.file,
					skip_existing: values.overwrite,
				},
				callback(r) {
					dialog.enable_primary_action();
					if (r.message) {
						const { created, skipped, errors } = r.message;
						let msg = `<b>上传完成</b><br>新建：${created} 条，跳过：${skipped} 条`;
						if (errors.length) {
							msg += `<br><br><b>错误（${errors.length} 条）：</b><br>` +
								errors.map(e => `第 ${e.row} 行：${e.msg}`).join("<br>");
						}
						frappe.msgprint({ title: "上传结果", message: msg, indicator: errors.length ? "orange" : "green" });
						dialog.hide();
						refresh?.();
					}
				},
				error() {
					dialog.enable_primary_action();
				},
			});
		},
	});
	dialog.show();
}
