frappe.listview_settings["Property Unit"] = {
	onload(listview) {
		_add_upload_buttons(listview.page);
	},
};

frappe.treeview_settings["Property Unit"] = {
	onload(treeview) {
		_add_upload_buttons(treeview.page);
	},
};

function _add_upload_buttons(page) {
	page.add_action_item(__("上传主数据"), () => show_upload_dialog());
	page.add_action_item(__("下载模板"), () => {
		window.open(
			"/api/method/property_management.property.doctype.property_unit.property_unit_upload.download_template",
			"_blank"
		);
	});
}

function show_upload_dialog() {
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
						cur_list.refresh();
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
