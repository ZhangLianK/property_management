# 物业收费管理系统设计文档（Frappe v15）

## 一、系统概述

### 建设目标

基于 Frappe Framework v15 构建物业收费管理系统，实现以下核心能力：

- 项目与小区管理（Project / Community）
- 资产单元管理（Property Unit）
- 业主与承租人管理（Owner / Tenant）
- 收费对象管理（Bill To Party）
- 费用项目与规则管理（Fee Item / Fee Rule）
- 收费关系绑定（Fee Assignment）
- 批量账单生成（Bill Generation）
- 收款登记（Payment Entry）
- 账单核销（Write Off）
- 欠费预警与报表统计

### Frappe 开发约定

| 约定 | 说明 |
|------|------|
| 命名风格 | DocType 名称使用英文 Title Case，字段名使用 snake_case |
| 主键 | Frappe 默认使用 `name`（varchar）作为主键，无需手动定义 bigint ID；命名规则通过 autoname 配置 |
| 状态字段 | 使用 `docstatus`（0=草稿, 1=已提交, 2=已取消）代替自定义 Status，涉及财务的单据必须走提交/取消流程 |
| 金额字段 | 使用 `Currency` 字段类型，依赖系统货币设置 |
| 日期字段 | 使用 `Date` / `Datetime` 字段类型 |
| 关联字段 | 使用 `Link` 字段类型，Frappe 自动维护外键约束与跳转 |
| 子表 | 一对多关系使用 Child DocType + Table 字段，不单独建关联表 |
| 权限 | 基于 DocType Role Permission，无需自建 Permission 表 |
| 操作日志 | Frappe 内置 Document Version（版本历史）与 Activity Log，无需自建 OperationLog |
| 用户角色 | 使用 Frappe 内置 User / Role / Role Profile，无需自建 |

---

## 二、核心业务模型

### 组织结构

```
Project（项目）
 └─ Community（小区）
      └─ Property Unit（资产单元）
           ├─ type = House（住宅）
           ├─ type = Parking（车位）
           ├─ type = Shop（商铺）
           ├─ type = Warehouse（仓库）
           ├─ type = Advertise（广告位）
           └─ type = Charger（充电桩）
```

`Property Unit` 采用单表 + `unit_type` 枚举字段统一建模，不同类型的扩展属性通过各自的子 DocType（House Detail、Parking Detail 等）关联，避免多表继承带来的查询复杂度。

### 收费流程

```
Property Unit（收费资产）
        │  通过 Fee Assignment 绑定费用规则
        ▼
Fee Assignment（收费关系）
        │  批量生成
        ▼
Bill（账单）  ──── Bill Detail（账单明细，子表）
        │
        │  登记收款
        ▼
Payment Entry（收款单）
        │
        │  核销
        ▼
Payment Write Off（核销记录，子表）
```

---

## 三、DocType 清单与字段设计

### 3.1 Project（项目）

**autoname**: `field:project_code`

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| project_code | Data | 项目编码（作为 name） |
| project_name | Data | 项目名称 |
| address | Small Text | 地址 |
| status | Select | 启用 / 停用 |

---

### 3.2 Community（小区）

**autoname**: `field:community_code`

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| community_code | Data | 小区编码 |
| community_name | Data | 小区名称 |
| project | Link → Project | 所属项目 |
| delivery_date | Date | 交付日期 |
| status | Select | 启用 / 停用 |

---

### 3.3 Property Unit（资产单元）

**autoname**: `naming_series:{project_code}-{community_code}-.###`（如 `PRJ01-COM01-001`）
**title_field**: `unit_name`（树形视图、Link 下拉、表单标题均显示 `unit_name`）
**is_tree**: `true`（启用 Frappe NestedSet 树形结构）
**nsm_parent_field**: `parent_property_unit`

统一资产对象，启用树形结构，支持按项目→小区→楼栋→单元→房间的层级浏览与批量选择。不同类型通过 `node_type` 区分，扩展属性通过对应 Detail DocType 关联。

#### 树形层级设计

```
Property Unit（树形根节点可用于虚拟分组）
├─ 朝阳项目                          node_type = Project Group
│   └─ 朝阳项目 / A区                node_type = Community Group
│       ├─ 朝阳项目 / A区 / 1号楼    node_type = Building Group
│       │   ├─ A区 1号楼 1单元 101室  node_type = House
│       │   ├─ A区 1号楼 1单元 102室  node_type = House
│       │   └─ A区 1号楼 2单元 201室  node_type = House
│       └─ 朝阳项目 / A区 / 2号楼    node_type = Building Group
│           └─ A区 2号楼 1单元 101室  node_type = House
└─ 朝阳项目 / B区                    node_type = Community Group
    └─ B区 地下车库 B1-001            node_type = Parking
```

`node_type = Project Group / Community Group / Building Group` 的节点为**虚拟分组节点**（`is_group = 1`），不参与收费，仅用于树形导航与批量选择。叶子节点（`is_group = 0`）才是实际收费资产。

#### unit_name 拼接规则（`before_save` 自动生成）

| node_type | unit_name 格式 | 示例 |
|-----------|---------------|------|
| Project Group | `{project_name}` | 朝阳项目 |
| Community Group | `{project_name} / {community_name}` | 朝阳项目 / A区 |
| Building Group | `{project_name} / {community_name} / {building_no}` | 朝阳项目 / A区 / 1号楼 |
| House | `{community_name} {building_no} {unit_no} {room_no}室` | A区 1号楼 1单元 101室 |
| Parking | `{community_name} {garage_no} {parking_code}` | B区 地下车库 B1-001 |
| Shop | `{community_name} 商铺 {unit_code}` | A区 商铺 S-001 |
| Warehouse | `{community_name} 仓库 {unit_code}` | A区 仓库 W-001 |
| Advertise | `{community_name} 广告位 {unit_code}` | A区 广告位 AD-001 |
| Charger | `{community_name} 充电桩 {unit_code}` | A区 充电桩 CH-001 |

> 叶子节点的拼接字段来自对应的 Detail DocType（如 House Detail），在 Detail 保存时同步触发 Property Unit 的 `unit_name` 更新。

#### 字段设计

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| unit_name | Data | 显示名（自动拼接，`title_field`） |
| project | Link → Project | 所属项目（分组节点和叶子节点均填写） |
| community | Link → Community | 所属小区（叶子节点及 Community Group 填写） |
| parent_property_unit | Link → Property Unit | 父节点（树形关键字段） |
| is_group | Check | 由系统根据 `node_type` 自动维护，勿手动修改 |
| node_type | Select | Project Group / Community Group / Building Group / House / Parking / Shop / Warehouse / Advertise / Charger |
| status | Select | 空置 / 在租 / 自用 / 停用 |
| lft | Int | 嵌套集左值（Frappe 自动维护，勿手动修改） |
| rgt | Int | 嵌套集右值（Frappe 自动维护，勿手动修改） |

#### `is_group` 自动维护（`validate` hook）

`is_group` 由 `node_type` 派生，操作员只需选择 `node_type`，系统自动设置：

```python
GROUP_NODE_TYPES = {"Project Group", "Community Group", "Building Group"}

def validate(self):
    self.is_group = 1 if self.node_type in GROUP_NODE_TYPES else 0
```

> `lft`/`rgt` 由 Frappe NestedSet 自动管理，支持通过 `get_descendants_of("Property Unit", node_name)` 一次性获取某节点下的所有子孙资产，无需递归查询。

#### House Detail（住宅扩展）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| property_unit | Link → Property Unit | 关联资产（唯一） |
| building_no | Data | 楼栋 |
| unit_no | Data | 单元 |
| floor_no | Int | 楼层 |
| room_no | Data | 房号 |
| gross_area | Float | 建筑面积（㎡） |
| usable_area | Float | 使用面积（㎡） |

#### Parking Detail（车位扩展）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| property_unit | Link → Property Unit | 关联资产 |
| parking_code | Data | 车位编号 |
| garage_no | Data | 车库编号 |
| area | Float | 面积（㎡） |
| parking_type | Select | 地下 / 地上 / 机械 |

> 扩展属性通过 `property_unit` Link 关联 Property Unit，每个资产对应一条扩展记录。Detail 保存时触发 Property Unit 的 `unit_name` 重新拼接。

---

### 3.4 Owner（业主）

**autoname**: `naming_series:OWN-.YYYY.-`

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| owner_name | Data | 姓名 |
| id_number | Data | 身份证号 |
| phone | Data | 手机号 |
| email | Data | 邮箱 |
| linked_user | Link → User | 关联系统用户（可选） |

---

### 3.5 Lease（租约）

原 `Tenant` 改名为 `Lease`，语义更准确：一条记录代表一份租约合同，而非一个人。同一个承租人可以签多份租约（不同资产或不同时段）。

**autoname**: `naming_series:LSE-.YYYY.-`
**docstatus**: 启用（提交时自动创建/更新 Property Billing Relation）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| tenant_name | Data | 承租人姓名 |
| phone | Data | 手机号 |
| email | Data | 邮箱 |
| id_number | Data | 身份证号 |
| property_unit | Link → Property Unit | 租赁资产（必填） |
| contract_no | Data | 合同编号 |
| start_date | Date | 租约开始（必填） |
| end_date | Date | 租约结束（空=长期） |
| linked_user | Link → User | 关联系统用户（可选） |
| bill_to_party | Link → Bill To Party | 关联收费对象（提交时自动创建或关联，只读） |

#### 提交时自动维护 Property Billing Relation（`on_submit` hook）

Lease 提交时，系统自动：

1. 查找或创建对应的 `Bill To Party`（以 `tenant_name` + `phone` 匹配，找不到则新建）
2. 回写 `Lease.bill_to_party`
3. 新建一条 `Property Billing Relation` 并提交，触发自动关闭该资产上一条有效关系（见 3.7）

```python
def on_submit(self):
    # 1. 查找或创建 Bill To Party
    btp = frappe.db.get_value(
        "Bill To Party",
        {"party_type": "Tenant", "phone": self.phone},
        "name",
    )
    if not btp:
        btp_doc = frappe.get_doc({
            "doctype": "Bill To Party",
            "party_name": self.tenant_name,
            "party_type": "Tenant",
            "phone": self.phone,
            "email": self.email,
        })
        btp_doc.insert()
        btp = btp_doc.name

    # 2. 回写 bill_to_party
    self.db_set("bill_to_party", btp)

    # 3. 新建并提交 Property Billing Relation
    pbr = frappe.get_doc({
        "doctype": "Property Billing Relation",
        "property_unit": self.property_unit,
        "bill_to_party": btp,
        "relation_type": "Tenant",
        "start_date": self.start_date,
        "end_date": self.end_date,
    })
    pbr.insert()
    pbr.submit()  # 触发 before_submit 自动关闭上一条有效记录
```

#### 取消租约（`on_cancel` hook）

Lease 取消时，将对应的 `Property Billing Relation` 一并取消：

```python
def on_cancel(self):
    pbr = frappe.db.get_value(
        "Property Billing Relation",
        {
            "property_unit": self.property_unit,
            "bill_to_party": self.bill_to_party,
            "start_date": self.start_date,
            "docstatus": 1,
        },
        "name",
    )
    if pbr:
        frappe.get_doc("Property Billing Relation", pbr).cancel()
```

---

### 3.6 Bill To Party（收费对象）

收费对象是账单的实际收款方，可以是业主、承租人、企业或其他。**不建议**直接复用 Owner/Lease 作为账单对象，因为同一个人可能以不同身份收费（如既是业主也是承租人），独立建模更清晰。

**autoname**: `naming_series:BTP-.YYYY.-`

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| party_name | Data | 名称 |
| party_type | Select | Owner / Tenant / Company / Other |
| owner | Link → Owner | 当 party_type=Owner 时关联 |
| lease | Link → Lease | 当 party_type=Tenant 时关联 |
| phone | Data | 联系电话 |
| email | Data | 邮箱 |
| address | Small Text | 地址 |

---

### 3.7 Property Billing Relation（资产-收费对象关系）

记录资产与收费对象的绑定关系，支持历史变更追踪。`end_date` 为空表示当前有效，查任意时间点的收费对象只需按日期过滤，无需维护 `is_current` 标志位。

**autoname**: `naming_series:PBR-.YYYY.-`
**docstatus**: 启用（1=已提交后方可被账单生成引用）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| property_unit | Link → Property Unit | 资产 |
| bill_to_party | Link → Bill To Party | 收费对象 |
| relation_type | Select | Owner / Tenant / Manager / Other |
| start_date | Date | 开始日期（必填） |
| end_date | Date | 结束日期（空=当前有效）；`allow_on_submit=1`，提交后可直接修改以终止关系，无需取消单据 |

#### 自动关闭上一条记录（`before_submit` hook）

新增一条 `Property Billing Relation` 提交时，系统自动查找同一资产下当前有效记录（`end_date` 为空且 `docstatus=1`），将其 `end_date` 设为新记录 `start_date - 1天`：

```python
def before_submit(self):
    current = frappe.db.get_value(
        "Property Billing Relation",
        {
            "property_unit": self.property_unit,
            "end_date": ["is", "not set"],
            "docstatus": 1,
        },
        ["name", "start_date"],
        as_dict=True,
    )
    if current:
        if self.start_date <= current.start_date:
            frappe.throw("新关系的开始日期必须晚于当前有效记录的开始日期")
        frappe.db.set_value(
            "Property Billing Relation",
            current.name,
            "end_date",
            frappe.utils.add_days(self.start_date, -1),
        )
```

> hook 从 `before_insert` 改为 `before_submit`：普通保存草稿不触发关闭，只有提交时才生效，避免草稿阶段误操作影响线上数据。

#### 查询当前有效收费对象

```python
bill_to_party = frappe.db.get_value(
    "Property Billing Relation",
    {
        "property_unit": unit,
        "start_date": ["<=", today],
        "end_date": ["is", "not set"],
    },
    "bill_to_party",
)
```

#### 查询任意历史时间点的收费对象

```python
bill_to_party = frappe.db.get_value(
    "Property Billing Relation",
    {
        "property_unit": unit,
        "start_date": ["<=", as_of_date],
        "end_date": [">=", as_of_date],
    },
    "bill_to_party",
)
```

---

### 3.8 Fee Item（费用项目）

**autoname**: `field:fee_code`

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| fee_code | Data | 费用编码 |
| fee_name | Data | 费用名称 |
| charge_cycle | Select | Monthly / Quarterly / Semi-Annual / Annual / Once |
| tax_rate | Percent | 税率（%） |
| description | Small Text | 说明 |

---

### 3.9 Fee Rule（费用规则）

**autoname**: `naming_series:FRL-.YYYY.-`

支持多种计费方式：

| calc_type | 说明 | 关键参数 |
|-----------|------|----------|
| By Area | 按建筑面积 × 单价 | unit_price |
| Fixed | 固定金额 | fixed_amount |
| By Usage | 按用量 × 单价 | unit_price |
| Tiered | 阶梯收费 | 子表 Tier Detail |
| Formula | 自定义公式 | formula（Python 表达式） |

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| rule_name | Data | 规则名称 |
| fee_item | Link → Fee Item | 关联费用项目 |
| calc_type | Select | By Area / Fixed / By Usage / Tiered / Formula |
| unit_price | Currency | 单价（By Area / By Usage 时使用） |
| fixed_amount | Currency | 固定金额（Fixed 时使用） |
| formula | Code | Python 公式（Formula 时使用），变量：`area`, `usage`, `price` |
| effective_date | Date | 生效日期 |
| expiry_date | Date | 失效日期（空=长期有效） |
| tier_details | Table → Fee Rule Tier | 阶梯明细子表 |

#### Fee Rule Tier（阶梯明细，Child DocType）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| from_qty | Float | 起始数量 |
| to_qty | Float | 截止数量（空=不限） |
| unit_price | Currency | 该阶梯单价 |

---

### 3.10 Fee Assignment（收费关系）

绑定资产、费用项目与规则，只回答"收什么费、怎么算"。收费对象（bill_to_party）**统一从 `Property Billing Relation` 取得**，Fee Assignment 不涉及收费对象。

**autoname**: `naming_series:FAS-.YYYY.-`
**docstatus**: 启用（1=已提交后方可参与账单生成）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| property_unit | Link → Property Unit | 资产 |
| fee_item | Link → Fee Item | 费用项目 |
| fee_rule | Link → Fee Rule | 费用规则 |
| start_date | Date | 生效日期 |
| end_date | Date | 截止日期（空=长期有效）；`allow_on_submit=1`，提交后可直接修改以终止收费关系，无需取消单据 |

#### 日期重叠校验（`validate` hook）

同一 `(property_unit, fee_item)` 不允许存在日期重叠的已提交记录，否则账单生成时同一费用会被计算两次。

```python
def validate(self):
    existing = frappe.get_all(
        "Fee Assignment",
        filters={
            "property_unit": self.property_unit,
            "fee_item": self.fee_item,
            "docstatus": 1,
            "name": ["!=", self.name],
        },
        fields=["name", "start_date", "end_date"],
    )
    for row in existing:
        row_end = row.end_date or date(9999, 12, 31)
        self_end = self.end_date or date(9999, 12, 31)
        if self.start_date <= row_end and self_end >= row.start_date:
            frappe.throw(
                f"与已有收费关系 {row.name} 日期重叠"
                f"（{row.start_date} ~ {row.end_date or '长期'}），"
                "请先终止旧记录再新增。"
            )
```

> `Fee Assignment` 不自动关闭上一条，由操作员直接在已提交的旧记录上修改 `end_date`（该字段设为 `allow_on_submit=1`），再新增新记录。

---

### 3.11 Bill（账单）

**autoname**: `naming_series:BILL-.YYYY.MM.-`
**docstatus**: 启用（0=草稿, 1=已确认, 2=已作废）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| bill_mode | Select | By Property / By Bill To Party |
| bill_to_party | Link → Bill To Party | 收费对象 |
| bill_period_start | Date | 账期开始 |
| bill_period_end | Date | 账期结束 |
| due_date | Date | 到期日（生成时自动推算，允许手动覆盖） |
| total_amount | Currency | 应收合计（只读，由明细汇总） |
| paid_amount | Currency | 已收金额（只读，由核销更新） |
| balance_amount | Currency | 待收余额（只读，= total - paid） |
| bill_status | Select | Unpaid / Partial / Paid / Overdue（只读，自动维护） |
| bill_details | Table → Bill Detail | 账单明细子表 |
| remarks | Small Text | 备注 |

#### `due_date` 推算规则

账单生成时根据 `bill_period_end` 自动推算，默认为账期结束后 15 天，允许操作员手动覆盖：

```python
due_date = frappe.utils.add_days(bill_period_end, 15)
```

> 后续可在 `Community` 或 `Fee Item` 上配置宽限天数，满足不同小区/费用类型的差异化到期规则。

#### `bill_status` 维护规则

`bill_status` 在以下时机自动更新，操作员不可手动修改：

| 触发时机 | 更新逻辑 |
|----------|----------|
| 账单提交（`on_submit`） | `balance_amount == 0` → Paid；否则 → Unpaid |
| 核销更新 `paid_amount` 后 | `balance_amount == 0` → Paid；`paid_amount > 0` → Partial；否则 → Unpaid |
| 定时任务（每日凌晨） | `balance_amount > 0 AND due_date < today` → Overdue |

```python
def update_bill_status(bill_name):
    bill = frappe.db.get_value(
        "Bill", bill_name,
        ["balance_amount", "paid_amount", "due_date"],
        as_dict=True,
    )
    if bill.balance_amount == 0:
        status = "Paid"
    elif frappe.utils.getdate(bill.due_date) < frappe.utils.today():
        status = "Overdue"
    elif bill.paid_amount > 0:
        status = "Partial"
    else:
        status = "Unpaid"
    frappe.db.set_value("Bill", bill_name, "bill_status", status)
```

#### Bill Detail（账单明细，Child DocType）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| property_unit | Link → Property Unit | 资产 |
| fee_item | Link → Fee Item | 费用项目 |
| fee_rule | Link → Fee Rule | 使用规则（Link，用于跳转查看原始规则） |
| qty | Float | 数量（面积/用量/期数） |
| unit_price | Currency | 单价 |
| amount | Currency | 小计（qty × unit_price） |
| period_start | Date | 本行账期开始 |
| period_end | Date | 本行账期结束 |
| fee_rule_snapshot | JSON | 生成时的规则参数快照（只读） |
| remarks | Small Text | 备注 |

`fee_rule_snapshot` 在账单生成时将 `Fee Rule` 的完整计算参数序列化存入，规则事后修改不影响历史账单的审计追溯：

```python
def build_fee_rule_snapshot(fee_rule_doc):
    snapshot = {
        "calc_type": fee_rule_doc.calc_type,
        "unit_price": fee_rule_doc.unit_price,
        "fixed_amount": fee_rule_doc.fixed_amount,
        "formula": fee_rule_doc.formula,
        "tier_details": [
            {
                "from_qty": t.from_qty,
                "to_qty": t.to_qty,
                "unit_price": t.unit_price,
            }
            for t in fee_rule_doc.tier_details
        ],
    }
    return frappe.as_json(snapshot)
```

#### 反向查看收款记录

`Payment Write Off` 子表中的 `bill` 字段是指向 `Bill` 的 Link，Frappe 会自动在 Bill 表单底部的 **Connections** 区域列出所有核销过该账单的 `Payment Entry`，无需额外字段或开发，开箱即用。

---

### 3.12 Payment Entry（收款单）

**autoname**: `naming_series:PAY-.YYYY.MM.-`
**docstatus**: 启用（提交后触发核销逻辑）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| bill_to_party | Link → Bill To Party | 付款方 |
| pay_date | Date | 收款日期 |
| amount | Currency | 收款金额 |
| pay_method | Select | Cash / WeChat / Alipay / Bank Transfer / POS |
| transaction_id | Data | 第三方交易流水号（微信/支付宝/银行转账） |
| allocated_amount | Currency | 已分配金额（只读，= 各行 allocated_amount 合计） |
| unallocated_amount | Currency | 未核销余额（只读，= amount - allocated_amount） |
| bills | Table → Payment Bill Item | 关联账单子表 |
| write_offs | Table → Payment Write Off | 核销明细子表（提交后自动生成，只读） |
| remarks | Small Text | 备注 |

#### Payment Bill Item（关联账单，Child DocType）

操作员登记收款时，选择本次收款对应的账单，并填写本次分配金额。`bill_to_party` 填写后可点击**加载欠款账单**按钮，自动带出该收费对象下所有 `balance_amount > 0` 的已提交账单。

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| bill | Link → Bill | 账单 |
| bill_period_start | Date | 账期开始（只读，从 Bill fetch） |
| bill_period_end | Date | 账期结束（只读，从 Bill fetch） |
| total_amount | Currency | 账单总额（只读，从 Bill fetch） |
| balance_amount | Currency | 账单待收余额（只读，从 Bill fetch） |
| allocated_amount | Currency | 本次分配金额（操作员填写，默认等于 balance_amount） |

> 提交时 `on_submit` 以 `bills` 子表中的 `allocated_amount` 为准执行核销，写入 `write_offs` 子表；若操作员未手动填写 `bills`，则退回 FIFO 自动核销逻辑。
>
> `bills` 与 `write_offs` 的关系：`bills` 是收款前的意图（操作员填写），`write_offs` 是提交后的核销结果（系统生成），两者分开存储保持职责清晰。

#### Payment Write Off（核销明细，Child DocType）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| bill | Link → Bill | 核销的账单 |
| write_off_amount | Currency | 核销金额 |
| write_off_date | Date | 核销日期 |
| source_payment | Link → Payment Entry | 实际出款的收款单（为空则为本单，非空则来自预付款） |

---

## 四、账单生成逻辑

### 4.1 Bill Generation（批量账单生成单）

账单生成操作通过一个独立的 **Bill Generation** DocType 触发，不直接在 Bill 上操作，以便记录每次批量生成的参数与结果。

**autoname**: `naming_series:BGN-.YYYY.MM.-`
**is_submittable**: `0`（非财务单据，无需提交/取消流程，只用 `status` 控制操作阶段）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| bill_period_start | Date | 账期开始 |
| bill_period_end | Date | 账期结束 |
| bill_mode | Select | By Property / By Bill To Party |
| scope_type | Select | All / By Project / By Community / By Building / By Units |
| scope_node | Link → Property Unit | 当 scope_type 非 All 时，选择树形范围节点 |
| unit_items | Table → Bill Generation Unit | 预览/确认的资产明细子表 |
| status | Select | Draft / Previewed / Generated |
| generated_count | Int | 已生成账单数（只读） |
| remarks | Small Text | 备注 |

#### 状态流转与锁定（`validate` hook）

```
Draft → Previewed → Generated
```

状态一旦变为 `Generated`，单据进入只读锁定，禁止任何修改：

```python
def validate(self):
    if self.get_db_value("status") == "Generated":
        frappe.throw("账单生成单已完成，不允许修改。如需重新生成，请新建一张。")
```

#### Bill Generation Unit（资产明细，Child DocType）

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| property_unit | Link → Property Unit | 资产 |
| unit_name | Data | 资产名称（只读快照） |
| bill_to_party | Link → Bill To Party | 收费对象（只读，从 Property Billing Relation 取当前有效记录） |
| fee_assignments_count | Int | 有效收费关系数（只读） |
| included | Check | 是否纳入本次生成（默认勾选） |
| action | Select（只读） | Create / Append to Draft / Create New (Submitted Exists) / Skip - No Party |
| existing_bill | Link → Bill（只读） | 已有账单（有则显示，可点击跳转查看） |

### 4.2 批量选择范围（树形导航）

操作员通过 `scope_type` + `scope_node` 定义本次生成范围：

| scope_type | 说明 | 示例 |
|------------|------|------|
| All | 全部有效资产（is_group=0, status≠停用） | 全量生成 |
| By Project | 选择 node_type=Project Group 的节点 | 朝阳项目下所有资产 |
| By Community | 选择 node_type=Community Group 的节点 | A区下所有资产 |
| By Building | 选择 node_type=Building Group 的节点 | 1号楼下所有房间 |
| By Units | 手动勾选 unit_items 子表中的具体资产 | 指定几套房 |

选定范围后点击**预览**按钮，后端调用：

```python
from frappe.utils.nestedset import get_descendants_of

descendants = get_descendants_of("Property Unit", scope_node)
units = frappe.get_all(
    "Property Unit",
    filters={"name": ["in", descendants], "is_group": 0, "status": ["!=", "停用"]},
    fields=["name", "unit_name"]
)
```

结果填入 `unit_items` 子表供操作员确认，可手动取消勾选特定资产后再执行生成。

### 4.3 生成模式

账单生成时，`bill_to_party` **统一从 `Property Billing Relation` 取得**：查询该资产当前有效的关系记录（`end_date IS NULL` 且 `start_date <= today`）。若查不到有效记录，则跳过该资产，`action` 标记为 `Skip - No Party`。

| 模式 | 说明 |
|------|------|
| By Property | 每个资产生成独立账单，`bill_to_party` 从当前有效的 Property Billing Relation 取得 |
| By Bill To Party | 同一收费对象下所有资产汇总为一张账单，明细行按资产展开 |

### 4.4 重复校验规则

在组装账单前，对每个目标 `(bill_to_party, bill_period_start, bill_period_end)` 执行查重：

| 情况 | 条件 | 处理方式 |
|------|------|----------|
| 无已有账单 | `existing` 为空 | 正常新建 Bill |
| 草稿账单存在 | `existing.docstatus == 0` | 追加新明细行到草稿，重算 `total_amount` |
| 已提交账单存在 | `existing.docstatus == 1` | 新建独立 Bill（不干扰已提交单据） |

追加草稿时校验重复明细，相同 `(property_unit, fee_item, period_start, period_end)` 跳过不追加。

### 4.5 生成步骤（服务端 Python Controller）

1. 从 `unit_items` 取出所有 `included=1` 的 `property_unit` 列表
2. 查询每个资产在账期内有效的 `Fee Assignment`（`docstatus=1`，日期范围覆盖）
3. 按 `calc_type` 计算金额
4. 按生成模式将明细分组（By Property 按资产，By Bill To Party 按收费对象）
5. 对每组执行重复校验，确定 `action`，回写 `unit_items.action` 和 `unit_items.existing_bill`
6. 操作员确认后点击**生成**，后端按各行 `action` 分别执行
7. 所有结果单保存为草稿，更新 `Bill Generation.status=Generated`
8. 由操作员逐单审核后提交，或批量提交

---

### 4.6 Bill Generation Schedule（账单自动生成调度配置）

用户自定义定时生成规则，每条配置对应一个自动生成任务。

**autoname**: `naming_series:BGS-.YYYY.-`
**is_submittable**: `0`

| 字段名 | 字段类型 | 说明 |
|--------|----------|------|
| schedule_name | Data | 配置名称 |
| is_active | Check | 是否启用 |
| bill_mode | Select | By Property / By Bill To Party |
| scope_type | Select | All / By Project / By Community / By Building |
| scope_node | Link → Property Unit | 生成范围节点 |
| trigger_day | Int | 每月几号触发（1-28） |
| period_offset | Select | Current Month / Last Month |
| auto_submit | Check | 生成后是否自动提交账单 |
| last_run_date | Date | 上次执行日期（只读） |
| last_run_status | Select | Success / Failed / Never（只读） |
| last_error | Small Text | 上次失败原因（只读） |

Frappe Scheduled Job 每日凌晨扫描所有 `is_active=1` 的配置，命中 `trigger_day` 则自动创建 `Bill Generation` 并执行。每次执行留有完整记录可追溯，失败只记录日志不影响其他配置执行。

---

## 五、核销规则

### 5.1 核销（`on_submit`）

1. 若操作员已在 `bills` 子表中手动指定账单和分配金额，则按 `bills` 子表执行核销
2. 若 `bills` 子表为空，退回 FIFO：按 `bill_period_start` 升序依次核销
3. 更新 `Bill.paid_amount` 与 `Bill.balance_amount` 时使用 `for_update=True` 行锁，防止并发核销导致 lost update
4. 若收款金额超出所有欠款，剩余金额记录在 `unallocated_amount`

### 5.2 核销回滚（`on_cancel`）

遍历 `write_offs` 子表，逐条将对应 `Bill.paid_amount` 减回、`balance_amount` 加回，并重新计算 `bill_status`。

### 5.3 预付款抵扣

手动触发。点击**加载欠款账单**按钮时，系统检查该 `bill_to_party` 下是否有 `unallocated_amount > 0` 的历史收款单并提示，操作员确认后提交时扣减来源收款单的 `unallocated_amount`，`Payment Write Off` 的 `source_payment` 字段记录资金来源。

---

## 六、权限设计

| 角色 | 权限范围 |
|------|----------|
| Property Manager | 所有 DocType 读写提交 |
| Property Operator | 账单生成、收款登记、查询 |
| Property Viewer | 只读所有单据 |
| Owner Portal | 仅查看自己名下账单（基于 `User Permission` 限制 `bill_to_party`） |

---

## 七、核心 DocType 清单

```
# 组织与资产
Project
Community
Property Unit              ← is_tree=true，支持树形浏览与批量选择
House Detail
Parking Detail

# 客户
Owner
Lease
Bill To Party
Property Billing Relation

# 收费
Fee Item
Fee Rule
Fee Rule Tier              ← Child DocType
Fee Assignment

# 账单生成
Bill Generation Schedule
Bill Generation
Bill Generation Unit       ← Child DocType

# 账单
Bill
Bill Detail                ← Child DocType

# 收款与核销
Payment Entry
Payment Bill Item          ← Child DocType
Payment Write Off          ← Child DocType
```

> 以下均使用 Frappe 内置，无需自建：
> - User / Role / Role Profile（用户权限）
> - Document Version（操作日志/版本历史）
> - Activity Log（活动记录）
> - Naming Series（编号规则）
> - System Settings / Currency（货币与系统配置）

---

## 八、Installation

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch develop
bench install-app property_management
```

### License

MIT

---

## 资产单位主数据上传

### 入口

打开 **Property Unit Tree** 页面，点击右上角 ⋮ **Actions** 菜单：

- **下载模板** — 下载带示例数据的 CSV 模板
- **上传主数据** — 弹出上传对话框，选择 CSV 文件后提交

### CSV 模板格式

文件编码 UTF-8（含 BOM，Excel 可直接打开）。第一行为表头，之后每行描述一个节点。

| 列名 | 说明 | 必填 |
|---|---|---|
| 节点类型 | 见下方类型说明 | ✓ |
| 项目名称 | 所属项目的名称 | ✓ |
| 小区名称 | 所属小区的名称（Project Group 可留空） | |
| 楼栋 | 楼栋/分组名称（Property Group 及以下填写） | |
| 单元 | 单元名称，如"1单元"（Unit / House 填写） | |
| 门牌号 | 房间号/车位编号（House / Parking / Shop 填写） | |
| 楼层 | 数字（House / Storage / Shop 填写） | |
| 面积 | 数字，单位 ㎡（House / Storage / Shop 填写） | |
| 所属小区代号 | Community DocType 的 name（可选，用于关联） | |
| 状态 | Active / Inactive，默认 Active | |

### 节点类型说明

| 节点类型 | 含义 | is_group |
|---|---|---|
| Project Group | 项目 | ✓ |
| Community Group | 小区 | ✓ |
| Property Group | 楼栋、车库等分组节点 | ✓ |
| Unit | 单元（楼栋内的分组） | ✓ |
| House | 住宅 | |
| Parking | 车位 | |
| Storage | 储藏室 | |
| Shop | 商铺 | |

### 父子关系推断规则

上传时**无需填写父节点列**，系统根据结构字段自动推断：

```
Project Group   → 挂在根节点 UNIT-0000 下
Community Group → 找同项目的 Project Group
Property Group  → 找同项目同小区的 Community Group
Unit            → 找同项目同小区同楼栋的 Property Group
House（有单元）  → 找同项目同小区同楼栋同单元的 Unit
House（无单元）  → 找同项目同小区同楼栋的 Property Group
Parking/Storage/Shop → 同 House 规则
```

> **注意**：父节点行必须出现在子节点行之前。例如先填楼栋行，再填该楼栋下的房间行。

### 名称自动生成规则

| 节点类型 | 生成规则 | 示例 |
|---|---|---|
| Project Group | 项目名称 | 华南项目 |
| Community Group | 小区名称 | 南山小区 |
| Property Group | 楼栋 | 1号楼 |
| Unit | 楼栋 + 单元 | 1号楼1单元 |
| House（有单元） | 楼栋 + 单元 + 门牌号 + "室" | 1号楼1单元101室 |
| House（无单元） | 楼栋 + 门牌号 + "室" | 1号楼101室 |
| Parking | "车位" + 门牌号 | 车位A01 |
| Storage / Shop | 楼栋 + 单元（可选）+ 门牌号 | 1号楼102 |

### 示例 CSV

```csv
节点类型,项目名称,小区名称,楼栋,单元,门牌号,楼层,面积,所属小区代号,状态
Project Group,华南项目,,,,,,,,Active
Community Group,华南项目,南山小区,,,,,, DEMO-C01,Active
Property Group,华南项目,南山小区,1号楼,,,,, DEMO-C01,Active
Property Group,华南项目,南山小区,2号楼,,,,, DEMO-C01,Active
Unit,华南项目,南山小区,1号楼,1单元,,,, DEMO-C01,Active
Unit,华南项目,南山小区,1号楼,2单元,,,, DEMO-C01,Active
Unit,华南项目,南山小区,2号楼,1单元,,,, DEMO-C01,Active
Unit,华南项目,南山小区,2号楼,2单元,,,, DEMO-C01,Active
House,华南项目,南山小区,1号楼,1单元,101,1,90,DEMO-C01,Active
House,华南项目,南山小区,1号楼,1单元,102,1,90,DEMO-C01,Active
House,华南项目,南山小区,1号楼,2单元,101,1,88,DEMO-C01,Active
House,华南项目,南山小区,2号楼,1单元,101,1,90,DEMO-C01,Active
House,华南项目,南山小区,2号楼,2单元,101,1,90,DEMO-C01,Active
Property Group,华南项目,南山小区,地下车库,,,,, DEMO-C01,Active
Parking,华南项目,南山小区,地下车库,,A01,,, DEMO-C01,Active
Parking,华南项目,南山小区,地下车库,,A02,,, DEMO-C01,Active
```

### 上传结果

上传完成后弹出汇总对话框，显示：

- **新建**：成功创建的节点数量
- **跳过**：名称已存在的节点数量（不覆盖）
- **错误**：失败行号及原因（如找不到父节点、节点类型无效等）

