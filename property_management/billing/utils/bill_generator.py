from uuid import uuid4

import frappe
from frappe.utils import getdate, add_days, add_months

CYCLE_MONTHS = {"按月": 1, "按季": 3, "按年": 12}


def generate_bills(target_type, target_value, target_end_date, bill_generation_name=None):
    """
    核心出账逻辑。
    target_type: 'Community' | 'Property Unit' | 'Bill To Party'
    target_value: 对应 DocType 的 name
    target_end_date: 生成账单到此日期（含）
    bill_generation_name: Bill Generation 记录名，用于写入执行结果
    返回 {generated, skipped, errors}
    """
    target_end_date = getdate(target_end_date)

    units = _collect_leaf_units(target_type, target_value)
    if not units:
        return {"generated": 0, "skipped": 0, "errors": [
            {"property_unit": "", "fee_item": "", "error_message": "目标范围下没有叶子资产"}
        ]}

    # bill_buffer: {(bill_to_party, period_start, period_end): [detail_rows]}
    bill_buffer = {}
    # 进度按实际账单分组，和账单写入共用保存点。
    progress_updates = {}
    errors = []
    skipped = 0

    for unit_name in units:
        # 查该资产所有已提交的 PBR，start_date <= target_end_date，按时间升序
        relation_filters = {
            "property_unit": unit_name,
            "docstatus": 1,
            "start_date": ["<=", target_end_date],
        }
        if target_type == "Bill To Party":
            relation_filters["bill_to_party"] = target_value
        relations = frappe.db.get_all(
            "Property Billing Relation",
            filters=relation_filters,
            fields=["name", "bill_to_party", "start_date", "end_date", "relation_type"],
            order_by="start_date asc",
        )
        if not relations:
            errors.append({
                "property_unit": unit_name,
                "fee_item": "",
                "error_message": "没有有效的收费关系（Property Billing Relation）",
            })
            continue

        # 查该资产所有已提交的 FA，start_date <= target_end_date，按 start_date 升序
        all_assignments = frappe.db.get_all(
            "Fee Assignment",
            filters={
                "property_unit": unit_name,
                "docstatus": 1,
                "start_date": ["<=", target_end_date],
            },
            fields=["name", "fee_item", "fee_rule", "start_date", "end_date"],
            order_by="start_date asc",
        )
        if not all_assignments:
            skipped += 1
            errors.append({
                "property_unit": unit_name,
                "fee_item": "",
                "error_message": "跳过：没有有效的费用分配（Fee Assignment）",
            })
            continue

        # 按每条 PBR 分段出账
        for relation in relations:
            pbr_start = getdate(relation.start_date)
            pbr_end = getdate(relation.end_date) if relation.end_date else None
            bill_to_party = relation.bill_to_party

            # 本 PBR 的出账窗口
            window_end = min(pbr_end, target_end_date) if pbr_end else target_end_date

            # 读取本 PBR 的出账进度
            progress_map = _get_billing_progress(relation.name)

            # 筛选在本 PBR 窗口内有效的 Fee Assignment，按 start_date 升序
            assignments = sorted(
                [
                    a for a in all_assignments
                    if getdate(a.start_date) <= window_end
                    and (not a.end_date or getdate(a.end_date) >= pbr_start)
                ],
                key=lambda a: getdate(a.start_date),
            )

            if not assignments:
                skipped += 1
                errors.append({
                    "property_unit": unit_name,
                    "fee_item": "",
                    "error_message": f"跳过：收费关系 {relation.name} 窗口内无匹配的费用分配",
                })
                continue

            # 按 fee_item 分组处理，每个 fee_item 独立推进 period_start
            # 先按 fee_item 聚合 assignments
            from collections import defaultdict
            assignments_by_fee_item = defaultdict(list)
            for a in assignments:
                assignments_by_fee_item[a.fee_item].append(a)

            generated_any = False

            for fee_item, fa_list in assignments_by_fee_item.items():
                # 计算该 fee_item 的初始 period_start
                last_billed = progress_map.get(fee_item)
                if last_billed:
                    period_start = add_days(getdate(last_billed), 1)
                else:
                    period_start = max(pbr_start, getdate(fa_list[0].start_date))

                # 遍历该 fee_item 的每个 FA 分段
                for assignment in fa_list:
                    assign_start = getdate(assignment.start_date)
                    assign_end = getdate(assignment.end_date) if assignment.end_date else None

                    # 先跳过已完整出账的配置，再校验本次实际需要的规则。
                    effective_end = min(assign_end, window_end) if assign_end else window_end
                    period_start = max(period_start, assign_start)
                    if period_start > effective_end:
                        continue

                    fee_rule_name = assignment.fee_rule
                    if not fee_rule_name:
                        errors.append({
                            "property_unit": unit_name,
                            "fee_item": fee_item,
                            "error_message": "Fee Assignment 没有关联 Fee Rule",
                        })
                        break

                    fee_rule = _get_fee_rule(fee_rule_name)
                    if not fee_rule:
                        errors.append({
                            "property_unit": unit_name,
                            "fee_item": fee_item,
                            "error_message": f"Fee Rule {fee_rule_name} 不存在或未启用",
                        })
                        break

                    # 循环生成完整账期
                    calculation_failed = False
                    while period_start <= effective_end:
                        # 自然账期终止日：start + N个月 - 1天
                        natural_end = _calc_period_end(period_start, fee_rule.billing_cycle)

                        if natural_end <= effective_end:
                            # 完整账期，正常金额
                            period_end = natural_end
                            try:
                                amount, quantity, unit_price = _calc_amount(fee_rule, unit_name)
                            except Exception as e:
                                errors.append({
                                    "property_unit": unit_name,
                                    "fee_item": fee_item,
                                    "error_message": str(e),
                                })
                                calculation_failed = True
                                break
                        else:
                            # 不完整账期：截断到 effective_end，按天折算金额
                            period_end = effective_end
                            try:
                                full_amount, quantity, unit_price = _calc_amount(fee_rule, unit_name)
                            except Exception as e:
                                errors.append({
                                    "property_unit": unit_name,
                                    "fee_item": fee_item,
                                    "error_message": str(e),
                                })
                                calculation_failed = True
                                break
                            full_days = (natural_end - period_start).days + 1
                            actual_days = (period_end - period_start).days + 1
                            amount = round(full_amount * actual_days / full_days, 2)

                        detail = {
                            "property_unit": unit_name,
                            "fee_item": fee_item,
                            "fee_rule": fee_rule_name,
                            "description": f"{fee_rule.title} {str(period_start)} ~ {str(period_end)}",
                            "quantity": quantity,
                            "unit_price": unit_price,
                            "amount": amount,
                        }

                        key = (bill_to_party, str(period_start), str(period_end))
                        bill_buffer.setdefault(key, []).append(detail)
                        progress_updates.setdefault(key, []).append((relation.name, fee_item, fee_rule_name, period_end))
                        generated_any = True

                        if natural_end <= effective_end:
                            # 完整账期，推进到下一期
                            period_start = add_days(natural_end, 1)
                        else:
                            # 不完整账期已出完，退出本 FA 循环
                            period_start = add_days(period_end, 1)
                            break
                    if calculation_failed:
                        break

            if not generated_any:
                skipped += 1
                errors.append({
                    "property_unit": unit_name,
                    "fee_item": "",
                    "error_message": "跳过：所有账期均已出账或超出目标日期范围",
                })

    # 创建 Bill 记录
    generated = 0
    bill_errors = []
    blocked_progress = set()
    # 先写早期账单；失败后阻止同一关系/费项跨过该期推进进度。
    for key in sorted(bill_buffer, key=lambda key: (key[1], key[2], key[0])):
        bill_to_party, period_start, period_end = key
        details = bill_buffer[key]
        updates = progress_updates[key]
        streams = {(rel_name, fee_item) for rel_name, fee_item, _, _ in updates}
        if streams & blocked_progress:
            blocked_progress.update(streams)
            bill_errors.append({
                "property_unit": "", "fee_item": "",
                "error_message": f"跳过账单 {bill_to_party} {period_start}~{period_end}：较早账期出账失败，请修复后重试",
            })
            continue
        save_point = "generate_bill_" + uuid4().hex
        frappe.db.savepoint(save_point)
        try:
            existing = frappe.db.get_value(
                "Bill",
                {"bill_to_party": bill_to_party, "period_start": period_start, "period_end": period_end, "docstatus": 0},
                "name",
                for_update=True,
            )
            if existing:
                bill = frappe.get_doc("Bill", existing)
                for d in details:
                    bill.append("details", d)
                bill.save()
            else:
                submitted = frappe.db.get_value(
                    "Bill",
                    {"bill_to_party": bill_to_party, "period_start": period_start, "period_end": period_end, "docstatus": 1},
                    "name",
                )
                if submitted:
                    raise ValueError(f"账单 {submitted}（{bill_to_party} {period_start}~{period_end}）已提交，不可追加")
                bill = frappe.get_doc({
                    "doctype": "Bill",
                    "bill_to_party": bill_to_party,
                    "period_start": period_start,
                    "period_end": period_end,
                    "bill_generation": bill_generation_name,
                    "details": details,
                })
                bill.insert()
            best_progress = {}
            for rel_name, fee_item, fee_rule_name, last_date in updates:
                stream = (rel_name, fee_item)
                if stream not in best_progress or last_date > best_progress[stream][1]:
                    best_progress[stream] = (fee_rule_name, last_date)
            for (rel_name, fee_item), (fee_rule_name, last_date) in best_progress.items():
                _update_billing_progress(rel_name, fee_item, fee_rule_name, last_date)
            generated += 1
        except Exception as e:
            frappe.db.rollback(save_point=save_point)
            blocked_progress.update(streams)
            bill_errors.append({
                "property_unit": "",
                "fee_item": "",
                "error_message": f"创建账单 {bill_to_party} {period_start}~{period_end} 失败：{e}",
            })
        finally:
            frappe.db.release_savepoint(save_point)

    errors.extend(bill_errors)

    # 更新 Bill Generation 记录
    if bill_generation_name:
        try:
            bg = frappe.get_doc("Bill Generation", bill_generation_name)
            bg.generated_count = generated
            bg.skipped_count = skipped
            bg.error_count = len(errors)
            bg.status = "Failed" if errors and not generated else "Generated"
            for e in errors:
                bg.append("errors", e)
            bg.save()
        except Exception:
            pass

    return {"generated": generated, "skipped": skipped, "errors": errors}


def _collect_leaf_units(target_type, target_value):
    if target_type == "Community":
        return frappe.db.get_all(
            "Property Unit",
            filters={"community": target_value, "is_group": 0},
            pluck="name",
        )
    elif target_type == "Property Unit":
        unit = frappe.db.get_value("Property Unit", target_value, ["is_group", "name"], as_dict=True)
        if not unit:
            return []
        if not unit.is_group:
            return [unit.name]
        from frappe.utils.nestedset import get_descendants_of
        descendants = get_descendants_of("Property Unit", target_value, ignore_permissions=True)
        if not descendants:
            return []
        return frappe.db.get_all(
            "Property Unit",
            filters={"name": ["in", descendants], "is_group": 0},
            pluck="name",
        )
    elif target_type == "Bill To Party":
        relations = frappe.db.get_all(
            "Property Billing Relation",
            filters={"bill_to_party": target_value, "docstatus": 1},
            pluck="property_unit",
        )
        return list(set(relations))
    return []


def _get_billing_progress(relation_name):
    """返回 {fee_item: last_billed_date}"""
    rows = frappe.db.get_all(
        "Billing Progress Item",
        filters={"parent": relation_name, "parenttype": "Property Billing Relation"},
        fields=["fee_item", "last_billed_date"],
    )
    return {r.fee_item: r.last_billed_date for r in rows if r.last_billed_date}


def _get_fee_rule(fee_rule_name):
    rule = frappe.db.get_value(
        "Fee Rule",
        fee_rule_name,
        ["name", "title", "calculation_method", "unit_price", "billing_cycle", "status"],
        as_dict=True,
    )
    if not rule or rule.status != "Active":
        return None
    if rule.calculation_method == "阶梯":
        rule.tiers = frappe.db.get_all(
            "Fee Rule Tier",
            filters={"parent": fee_rule_name},
            fields=["min_value", "max_value", "unit_price"],
            order_by="min_value asc, idx asc",
        )
    return rule


def _calc_period_end(period_start, billing_cycle):
    """账期终止日：start_date + N个月 - 1天，适用所有 relation_type"""
    period_start = getdate(period_start)
    months = CYCLE_MONTHS.get(billing_cycle, 1)
    return add_days(add_months(period_start, months), -1)


def _calc_amount(fee_rule, unit_name):
    method = fee_rule.calculation_method
    if method == "固定金额":
        return fee_rule.unit_price, 1, fee_rule.unit_price
    elif method in ("按面积", "阶梯"):
        area = frappe.db.get_value("Property Unit", unit_name, "area") or 0
        if not area:
            raise ValueError(f"资产 {unit_name} 面积为 0 或未填写，无法按面积计费")
        if method == "按面积":
            return area * fee_rule.unit_price, area, fee_rule.unit_price
        else:
            unit_price = None
            for tier in (fee_rule.tiers or []):
                min_a = tier.min_value or 0
                max_a = tier.max_value or float("inf")
                if min_a <= area <= max_a:
                    unit_price = tier.unit_price
                    break
            if unit_price is None:
                raise ValueError(f"资产 {unit_name} 面积 {area} 未匹配到任何阶梯定价")
            return area * unit_price, area, unit_price
    raise ValueError(f"未知计算方式：{method}")


def _update_billing_progress(relation_name, fee_item, fee_rule, last_billed_date):
    existing = frappe.db.get_value(
        "Billing Progress Item",
        {"parent": relation_name, "parenttype": "Property Billing Relation", "fee_item": fee_item},
        "name",
    )
    if existing:
        frappe.db.set_value("Billing Progress Item", existing, {
            "fee_rule": fee_rule,
            "last_billed_date": last_billed_date,
        })
    else:
        frappe.get_doc({
            "doctype": "Billing Progress Item",
            "parent": relation_name,
            "parenttype": "Property Billing Relation",
            "parentfield": "billing_progress",
            "fee_item": fee_item,
            "fee_rule": fee_rule,
            "last_billed_date": last_billed_date,
        }).insert(ignore_permissions=True)
