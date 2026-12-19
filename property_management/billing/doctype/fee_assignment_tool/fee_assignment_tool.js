frappe.ui.form.on("Fee Assignment Tool", {
	setup(frm) {
		frm.doc.fee_items = frm.doc.fee_items || [];
	},

	refresh(frm) {
		frm.disable_save();
		frm.refresh_fields();
		frm.set_query("scope_unit", () => ({
			query: "property_management.property.doctype.property_unit.property_unit.search_group_units",
		}));
		frm.add_custom_button(__("执行批量设置"), () => run_tool(frm), __("操作"));
		frm.add_custom_button(__("执行批量删除"), () => delete_tool(frm), __("操作"));
		if (frm.doc.scope_unit) {
			render_preview(frm);
		} else {
			frm.get_field("preview_html").$wrapper.html("");
		}
	},

	scope_unit(frm) {
		if (frm.doc.scope_unit) {
			render_preview(frm);
		} else {
			frm.get_field("preview_html").$wrapper.html("");
		}
	},

	reference_date(frm) {
		if (frm.doc.scope_unit) {
			render_preview(frm);
		}
	},
});

function render_preview(frm) {
	const $wrapper = frm.get_field("preview_html").$wrapper;
	$wrapper.html(`<div class="text-muted" style="padding:8px">加载中...</div>`);

	frappe.call({
		method: "property_management.billing.doctype.fee_assignment_tool.fee_assignment_tool.get_preview",
		args: {
			scope_unit: frm.doc.scope_unit || "",
			reference_date: frm.doc.reference_date || "",
		},
		callback(r) {
			if (!r.message) return;
			const { units, fee_items, matrix } = r.message;

			if (!units.length) {
				$wrapper.html(`<div class="text-muted" style="padding:8px">所选范围下没有叶子资产</div>`);
				return;
			}

			let html = `
				<style>
				.fa-tip {
					position: relative;
					display: inline-block;
				}
				.fa-tip::after {
					content: attr(data-tip);
					position: absolute;
					bottom: calc(100% + 6px);
					left: 50%;
					transform: translateX(-50%);
					background: rgba(40,40,40,0.92);
					color: #fff;
					font-size: 11px;
					line-height: 1.6;
					white-space: pre;
					padding: 5px 9px;
					border-radius: 4px;
					pointer-events: none;
					opacity: 0;
					transition: opacity 0.15s;
					z-index: 9999;
					min-width: max-content;
				}
				.fa-tip:hover::after {
					opacity: 1;
				}
				</style>
				<div style="overflow-x:auto;margin-top:8px">
				<table class="table table-bordered table-sm" style="font-size:12px;min-width:600px">
				<thead><tr>
					<th style="white-space:nowrap;background:#f5f5f5">资产单位</th>`;

			fee_items.forEach(fi => {
				html += `<th style="white-space:nowrap;background:#f5f5f5;text-align:center">${fi.fee_name}</th>`;
			});
			html += `</tr></thead><tbody>`;

			units.forEach(u => {
				html += `<tr><td style="white-space:nowrap;font-weight:500">${u.unit_name}</td>`;
				fee_items.forEach(fi => {
					const cell = matrix[u.name] && matrix[u.name][fi.name];
					if (cell) {
						const url = `/app/fee-assignment/${cell.name}`;

						const date_line = cell.end_date
							? `${cell.start_date} ~ ${cell.end_date}`
							: `${cell.start_date} 起`;

						const method_label = {
							"固定金额": "固定",
							"按面积": "面积",
							"阶梯": "阶梯",
						}[cell.calculation_method] || cell.calculation_method || "";

						const price_line = (cell.unit_price !== "" && cell.unit_price !== null)
							? `${method_label}  ¥${parseFloat(cell.unit_price).toLocaleString("zh-CN", { minimumFractionDigits: 2 })} / ${cell.billing_cycle || "期"}`
							: "";

						const tip = [date_line, price_line].filter(Boolean).join("\n");

						html += `<td style="text-align:center">
							<span class="fa-tip" data-tip="${tip}">
							<a href="${url}" target="_blank"
							   style="color:#28a745;font-size:11px;white-space:nowrap">
							   ✓ ${cell.fee_rule}
							</a></span></td>`;
					} else {
						html += `<td style="text-align:center;color:#ccc">—</td>`;
					}
				});
				html += `</tr>`;
			});

			html += `</tbody></table></div>
				<div style="margin-top:4px;font-size:11px;color:#888">
				✓ 绿色：已有有效收费关系（可点击跳转）；— 灰色：未设置
				</div>`;

			$wrapper.html(html);
		},
	});
}

function delete_tool(frm) {
	if (!frm.doc.fee_items || !frm.doc.fee_items.length) {
		frappe.msgprint("请至少添加一条收费项目配置（指定要删除的费用项目）");
		return;
	}

	const scope_desc = frm.doc.scope_unit
		? `分组节点"${frm.doc.scope_unit}"下的所有叶子资产`
		: "全部叶子资产";

	frappe.confirm(
		`确认取消并删除 <b>${scope_desc}</b> 中 <b>${frm.doc.fee_items.length}</b> 种收费关系的所有有效记录？<br><span style="color:red">此操作不可恢复</span>`,
		() => {
			cur_dialog && cur_dialog.hide();
			frappe.show_alert({ message: "批量删除中...", indicator: "blue" });
			frappe.call({
				method: "property_management.billing.doctype.fee_assignment_tool.fee_assignment_tool.delete_fee_assignments",
				args: {
					scope_unit: frm.doc.scope_unit || "",
					fee_items: JSON.stringify(
						(frm.doc.fee_items || []).map(r => ({ fee_item: r.fee_item }))
					),
				},
				callback(r) {
					if (!r.message) return;
					const { cancelled, errors } = r.message;
					let msg = `<b>执行完成</b><br>已取消：${cancelled} 条`;
					if (errors.length) {
						msg += `<br><br><b>错误（${errors.length} 条）：</b><br>` +
							errors.slice(0, 20).join("<br>");
					}
					frappe.msgprint({
						title: "批量删除结果",
						message: msg,
						indicator: errors.length ? "orange" : "green",
					});
					render_preview(frm);
				},
			});
		}
	);
}

function run_tool(frm) {
	if (!frm.doc.start_date) {
		frappe.msgprint("请先填写开始日期");
		return;
	}
	if (!frm.doc.fee_items || !frm.doc.fee_items.length) {
		frappe.msgprint("请至少添加一条收费项目配置");
		return;
	}

	const scope_desc = frm.doc.scope_unit
		? `分组节点"${frm.doc.scope_unit}"下的所有叶子资产`
		: "全部叶子资产";

	frappe.confirm(
		`确认对 <b>${scope_desc}</b> 批量创建 <b>${frm.doc.fee_items.length}</b> 种收费关系？`,
		() => {
			cur_dialog && cur_dialog.hide();
			frappe.show_alert({ message: "批量设置中...", indicator: "blue" });
			frappe.call({
				method: "property_management.billing.doctype.fee_assignment_tool.fee_assignment_tool.run_fee_assignment_tool",
				args: {
					scope_unit: frm.doc.scope_unit || "",
					start_date: frm.doc.start_date,
					end_date: frm.doc.end_date || "",
					fee_items: JSON.stringify(
						(frm.doc.fee_items || []).map(r => ({
							fee_item: r.fee_item,
							fee_rule: r.fee_rule,
						}))
					),
				},
				callback(r) {
					if (!r.message) return;
					const { created, updated, errors } = r.message;
					let msg = `<b>执行完成</b><br>新建：${created} 条，覆盖更新：${updated} 条`;
					if (errors.length) {
						msg += `<br><br><b>错误（${errors.length} 条）：</b><br>` +
							errors.slice(0, 20).join("<br>");
						if (errors.length > 20) msg += `<br>…共 ${errors.length} 条错误`;
					}
					frappe.msgprint({
						title: "批量设置结果",
						message: msg,
						indicator: errors.length ? "orange" : "green",
					});
					render_preview(frm);
				},
			});
		}
	);
}
