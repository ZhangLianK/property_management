# 物业收费管理系统

基于 Frappe Framework v15 构建的物业收费管理系统，覆盖资产管理、租约管理、收费配置、账单生成、收款核销全链路。

---

## 功能模块

### 物业管理工作区

物业应用的 Property、Billing、Payment 模块在侧栏标题和模块菜单中分别显示为“资产”“账单”“收款”。应用使用专用翻译上下文 `Property Management Module` 并通过 `boot_session` 设置默认显示标签，保留其他应用的通用模块翻译、模块标识及用户自定义侧栏标题。

页面标题、侧栏菜单及 DocType 名称通过 `translations/zh.csv` 翻译：Community → 小区、Lease → 租约、Bill To Party → 收费方档案、Property Unit → 资产单位、Property Billing Relation → 资产收费关系、Property Payment → 收款单。Bill 统一显示为“账单”；费用项目、费用规则、费用分配及出账工具/调度也提供中文名称。更新后执行站点 `clear-cache` 并刷新浏览器，无需为名称翻译执行数据库迁移。

Frappe v16 的应用页面及应用切换器显示“物业管理”按钮，使用应用自带的楼宇图标，点击进入 `/desk/property-management` 工作区。具有 Property Unit、Bill 或 Property Payment 读取权限的用户可看到入口；各业务页面仍按原 DocType 权限访问。

入口通过 `hooks.py` 的 `add_to_apps_screen` 注册，新安装直接生效；更新应用后清理站点缓存并刷新页面。

Desk 侧边栏的“物业管理”工作区提供资产、业主、收费关系、费用配置、出账与收款入口。
中文界面显示“物业管理”，内部名称、标签和标题统一为 `Property Management`，访问路径为 `/app/property-management`。

Workspace 定义位于 `property_management/property/workspace/property_management/property_management.json`，归属已注册的 Property 模块；fixture 同步保留相同配置。
两份 JSON 定义均显式设置顶层 `type: "Workspace"`，满足 Frappe v16 的必填要求，避免安装或迁移时出现工作区类型缺失错误。
新站点或更新应用后执行 `bench --site <site> migrate` 同步工作区。

### 一、基础档案

#### Property Project（物业项目）
顶层组织单位，代表一个物业项目。

- 使用 `Property Project` DocType，避免与 ERPNext 的 `Project` 冲突。
- 新安装直接创建 `Property Project`；已有站点执行 `bench --site <site> migrate`，模型同步前的补丁将 Property 模块的旧 `Project` 重命名，保留项目编号、字段及业务关联。其他模块的 `Project` 不受影响；若两种物业项目类型同时存在，迁移会停止并提示检查，避免覆盖数据。
- Connections 中可查看该项目下所有小区

#### Community（小区）
隶属于项目，代表一个小区。

- 关联所属项目
- Connections 中可查看该小区下所有资产单位

#### Owner（业主）
业主档案，`name` 直接使用业主姓名。

- 创建业主时自动同步创建对应的**收费方档案（Bill To Party）**
- 修改业主信息时自动同步更新收费方档案
- Connections 中可查看该业主名下所有资产单位

#### Property Unit（资产单位）
采用树形结构管理所有资产，默认以**树形视图**展示。

**树形层级：**
```
全部项目（根节点）
└─ 项目（Project Group）
   └─ 小区（Community Group）
      └─ 楼栋/车库等（Property Group）
         └─ 单元（Unit，可选层级）
            └─ 房间 / 车位 / 储藏室 / 商铺（叶子节点）
```

**节点类型说明：**

| 节点类型 | 含义 | 是否分组节点 |
|---|---|---|
| Project Group | 项目 | ✓ |
| Community Group | 小区 | ✓ |
| Property Group | 楼栋、车库等分组 | ✓ |
| Unit | 单元 | ✓ |
| House | 住宅 | |
| Parking | 车位 | |
| Storage | 储藏室 | |
| Shop | 商铺 | |

**字段动态显示规则（根据节点类型自动显示/隐藏）：**

| 字段 | 显示条件 |
|---|---|
| 业主 | 叶子节点（非分组） |
| 所属小区 | 非 Project Group |
| 楼栋代号 | Property Group / Unit / House / Shop |
| 单元 | Unit / House |
| 楼层 | House / Storage / Shop |
| 门牌号 | House / Shop |
| 面积 | House / Storage / Shop |
| 房屋详情子表 | House / Storage / Shop |
| 车位详情子表 | Parking |

**列表视图：** 默认只显示叶子节点（非分组），显示名称、节点类型、所属小区、楼栋代号列。

资产树使用本应用专用的节点查询接口；根节点通过标准“未设置”筛选兼容 NULL 和空字符串，分支查询按父节点匹配，保持读取权限检查并返回全部子节点。避免将 SQL 表达式作为筛选字段传入 Frappe v16。其他 DocType 使用框架标准树查询；展开全部和移动节点继续使用同一资产树接口。CSV 上传成功后刷新当前树或列表视图。

资产 Link 下拉查询同时匹配资产编号和完整地址。选中后，Frappe v16 会用编号再次校验，查询仍能返回同一资产并正常回填表单；叶子节点、分组节点及指定节点类型的选择限制保持有效。该查询供收费关系、租约、账单明细、费用分配和出账相关入口共用。

**树索引维护：** 新增、移动及删除节点时自动维护 `lft/rgt` 索引；移动分组时同步更新其后代的完整地址，整个操作使用同一事务。叶子节点和空分组可按标准流程删除，有子节点的分组会被阻止直接删除。

已有站点更新应用后执行 `bench --site <site> migrate`，升级补丁会重建资产树索引并同步 `old_parent`，保留资产业务字段及编号。新安装时由节点创建流程自动生成索引。

**树形视图操作入口（Actions 菜单）：**

| 操作 | 说明 |
|---|---|
| 上传主数据 | 通过 CSV 批量创建资产单位节点 |
| 下载模板 | 下载带示例数据的 CSV 模板 |
| 按业主生成收费关系 | 批量为有业主的叶子资产创建 Owner 类型的 Property Billing Relation |

**按业主生成收费关系（批量操作）：**

在树形视图中选中任意分组节点后点击该按钮（不选则对全部资产生效），系统会：
1. 列出所选范围内所有叶子资产及其业主信息，无业主的资产自动跳过
2. 弹出确认对话框，可设置收费关系的开始日期和结束日期（留空表示长期有效）
3. 确认后批量提交 Property Billing Relation，同一资产上与新关系日期有交集的原有 PBR 由系统自动截止

此操作适用于新楼盘交付后，一次性为所有业主建立初始收费关系的场景。

---

### 二、租约管理

#### Lease（租约）
一份租约可包含多个资产单位（通过子表管理）。

- 子表中只能选择叶子节点（非分组）的资产
- **操作 → 批量添加资产**：选择一个分组节点，自动将其下所有叶子资产批量加入子表，跳过已存在的
- 提交租约时自动：
  1. 为每个资产单位创建资产收费关系（Property Billing Relation）
  2. 自动创建对应的 Fee Item、Fee Rule 和 Fee Assignment
- 取消租约时自动取消所有对应的收费关系和费用分配
- 保存和提交时在服务端校验资产存在且为叶子节点、结束日期不早于开始日期；已提交租约的更新也校验日期范围。

**操作菜单（已提交的租约）：**

| 操作 | 说明 |
|---|---|
| 租约变更 | 创建新租约，支持三种变更类型（见下） |
| 续期 | 延长结束日期，级联更新 PBR 和 FA |
| 提前结束 | 提前结束日期，级联更新 PBR 和 FA |
| 批量添加资产 | 草稿状态下批量选择叶子资产 |

**租约变更类型：**

| 变更类型 | PBR | Fee Assignment |
|---|---|---|
| 只改租金 | 沿用原 PBR | 旧 FA 截止，新建 FA（新 Fee Rule） |
| 只换租客 | 新建 PBR（旧 PBR 由 before_submit 自动截止） | 旧 FA 截止，新建 FA（复用旧 Fee Rule） |
| 租客和租金都变 | 新建 PBR（旧 PBR 由 before_submit 自动截止） | 旧 FA 截止，新建 FA（新 Fee Rule） |

- 变更后新租约通过 `previous_lease` 字段链接到原租约，形成租约变更链
- 续期/提前结束会沿 `previous_lease` 链向上追溯，更新整条链上与当前 `end_date` 一致的 PBR 和 FA
- 租约变更、续期及提前结束接口校验原租约的读取和修改权限，只允许操作已提交租约；变更还需要新租约的创建、提交权限。新结束日期不能早于租约开始日期，变更生效日期必须晚于原开始日期且不晚于原结束日期。租约、收费关系和费用配置使用同一请求事务，失败时由框架统一回滚。

**字段说明：**

| 字段 | 类型 | 说明 |
|---|---|---|
| 租客 | Link → Bill To Party | 支持快速新建 |
| 付款周期 | Select | 按月 / 按季 / 按年 |
| 结束日期 | Date | 只读，通过续期/提前结束操作修改 |
| 来源租约 | Link → Lease | 记录变更链上游租约 |

---

### 三、收费关系

#### Bill To Party（收费方档案）
账单的实际付款对象，可以是业主或租户。

- 业主创建时自动生成，`name` 使用业主姓名
- 支持快速新建（Link 字段弹窗直接创建）
- Connections 中可查看该收费方的所有收费关系记录

#### Property Billing Relation（资产收费关系）
绑定资产与收费方，记录谁负责支付哪个资产的费用，是账单生成的核心数据来源。

- `relation_type`：Owner（业主）/ Tenant（租户）/ Other
- `end_date` 为空表示不设结束日期
- 服务端校验资产存在且为叶子节点，开始日期必填，结束日期不能早于开始日期；保存、提交及已提交单据更新均执行校验，标准导入和业务接口使用同一校验。
- 提交时自动处理日期冲突：系统会找出同一资产下所有与新关系**日期有交集**的已提交 PBR，统一将其截止日期写为`新关系 start_date 前一天`
- 新关系的 `start_date` 必须严格晚于所有冲突记录的 `start_date`，否则提交报错
- 上述自动截止逻辑对所有来源（手动创建、租约提交、批量生成）一致生效
- 通过租约创建的 PBR，`end_date` 字段只读，须通过租约的续期/提前结束操作修改
- Connections 中显示关联的 Lease 和 Fee Assignment
- 内嵌 **Billing Progress Item** 子表，记录每个 fee_item 的最后出账日期

---

### 四、收费配置

#### Fee Item（费用项目）
定义收费科目，如物业费、停车费、租赁费等。

#### Fee Rule（费用规则）
定义计费方式，支持三种计算方式：

| 计算方式 | 说明 |
|---|---|
| 固定金额 | 每期固定收取 unit_price |
| 按面积 | 资产面积 × unit_price |
| 阶梯 | 按面积匹配阶梯表中的 unit_price |

- `billing_cycle`：按月 / 按季 / 按年
- 规则标题（`title`）由系统自动生成：`费项 计算方式 单价/周期`
- 通过 Lease 提交时自动创建（固定金额类型）
- 阶梯子表使用 `min_value`、`max_value` 和 `unit_price`。按起始值升序匹配，起始和截止值都包含；相邻阶梯边界重合时优先取起始值较小的一档，相同起始值按子表顺序匹配。截止值为空或0表示无上限，匹配到的0单价有效；没有匹配阶梯或资产未填写面积时报告错误，不推进出账进度。

#### Fee Assignment（费用分配）
将 Fee Rule 绑定到具体资产，提交后参与账单生成。

- 同一资产同一 fee_item 不允许日期重叠（提交时校验）
- 通过租约创建的 FA，`end_date` 字段只读
- `source_lease` 记录来源租约
- 服务端统一校验叶子资产和日期范围，覆盖草稿保存、提交、已提交单据更新及标准导入。

费用分配工具在执行前校验每条收费规则存在、启用且属于所选费用项目，并校验开始和结束日期。每个资产与费用项目的旧配置截止、新配置创建及提交共用保存点；单项失败会完整回滚，其他项目继续执行。`created`、`updated` 只统计成功提交的新配置及对应的旧配置截止。配置和批量取消接口校验创建、提交、修改或取消权限，资产范围按读取权限筛选。

---

### 五、账单管理

#### Bill Generation（出账记录）
手动触发出账，支持按小区、资产单位或收费方三种维度。

**关键字段：**

| 字段 | 说明 |
|---|---|
| 目标类型 | Community / Property Unit / Bill To Party |
| 生成至日期 | 出账截止日期（必填） |
| 状态 | Draft / Generating / Generated / Failed（只读） |
| 已生成账单 / 已跳过 / 错误数量 | 执行结果统计（只读） |

- Connections 区域"账单"分组下显示所有由本次出账生成的 Bill，方便追溯
- 支持补历史账单：收费关系和费用配置即使已经结束，仍按其有效区间与目标账期参与计算，不按执行当天排除。账期截断至收费关系、费用配置及目标日期中的最早结束日；已出账进度用于避免重复生成。按收费方出账时只处理所选收费方的关系。

#### Bill（账单）
系统生成的收费账单，包含明细子表（Bill Detail）。

- 相同收费方、相同账期的多个资产明细自动合并到一张账单
- 草稿账单可追加明细；已提交账单不可追加
- 账单保存和提交时校验明细资产为叶子节点，账期结束日期不能早于开始日期。
- 账单保存与对应 Billing Progress Item 更新共用保存点，全部成功后才推进进度。已提交账单冲突、保存或进度更新失败时，该账期保留重试能力；同一收费关系和费用项目的后续账期停止生成，避免跨过失败账期。其他不受影响的账单可继续生成。
- 出账工具校验出账记录的创建、修改权限、账单的创建、修改权限及目标档案的读取权限，执行结果只统计实际保存成功的账单。业务函数不自行提交，由请求或后台调用方统一提交事务。
- `bill_generation` 字段记录该账单由哪条出账记录生成（只读，不可复制）
- Connections 区域"收款"分组下显示核销了本账单的所有 Property Payment 及数量。关联收款计数查询指定 Property Payment 父单据上下文，继承收款单权限并完整统计；没有收款单读取权限时不发起该计数查询。

**账单状态：**

| 状态值 | 中文含义 | 指示颜色 |
|---|---|---|
| Unpaid | 未付款 | 灰色 |
| Partial | 部分付款 | 橙色 |
| Paid | 已付清 | 绿色 |
| Overdue | 已逾期 | 红色 |

提交后系统根据 `balance_amount` 和 `due_date` 自动判定并写入 `bill_status`：余额归零为 Paid，余额大于零且已过到期日为 Overdue，余额大于零且已有部分付款为 Partial，否则为 Unpaid。

**表单操作入口（已提交账单）：**

| 操作 | 条件 | 说明 |
|---|---|---|
| 创建 → 付款 | 已提交且未付清（非 Paid） | 跳转新建 Property Payment，自动预填本张账单信息 |

表单 Header 状态指示器：已提交账单显示彩色中文状态标签；草稿状态不显示。

**账单删除 / 取消约束：**

系统要求按账期倒序逐张操作，不允许跳过中间账期。取消账单时、以及通过标准删除流程删除草稿时，系统会检查同一资产同一收费项目下是否存在比本账单账期更晚的有效账单（`docstatus != 2`）。若存在，操作被阻止并提示用户先处理更晚的账单。删除检查在标准 `on_trash` 钩子中执行，并在进度回滚之前完成。已取消账单可直接删除，不再回滚进度。

**账单删除 / 取消后的进度回滚：**

取消账单或删除草稿后，系统按资产、费用项目、收费方及收费关系有效区间，重新计算剩余有效账单的最大账期结束日期，并更新对应的 Billing Progress Item。包括已经结束的历史收费关系；不同租客及同一收费方的不同关系区间分别计算，进度不超过该关系结束日期：
- 若剩余账单中仍有记录，将 `last_billed_date` 更新为新的最大 `period_end`
- 若剩余账单中已无记录，直接删除该 Billing Progress Item（进度归零）

#### 账期计算规则

每期终止日 = `add_months(period_start, N) − 1天`，不依赖自然月末：

| billing_cycle | N |
|---|---|
| 按月 | 1 |
| 按季 | 3 |
| 按年 | 12 |

**FA 切割与折算规则：**

| 情形 | 处理方式 |
|---|---|
| 账期完整落在同一 FA 内 | 正常出账，全额计费 |
| 账期被 FA 边界截断 | 截断到 FA 终止日，按天折算：`full_amount × actual_days / full_days` |
| 同一 fee_item 跨多个 FA | 每段 FA 各自生成一张独立账单 |

> 👉 [查看账期计算与整体流程图（交互版）](docs/bill_generator_diagram.html)

#### Bill Generation Schedule（账单生成调度）
配置定时自动生成账单的规则，按月触发。

#### Bill 列表视图

**默认 Filter：** 只显示已提交账单（`docstatus = 1`），草稿账单默认隐藏。

**快捷筛选按钮（列表页顶部）：**

| 按钮 | 筛选逻辑 |
|---|---|
| 未付款 | `bill_status` 为 Unpaid 或 Overdue |
| 本月账期 | `period_start` 落在当月范围内 |

**Standard Filter（内置筛选栏）：** 收费对象、账期开始、账单状态。

**列表状态指示器：** 与表单一致，按 `bill_status` 显示对应中文和颜色；草稿显示红色"草稿"。

---

### 六、收款核销

#### Property Payment（收款单）
登记实际收款记录，提交后自动核销对应账单。

- 一张收款单可核销多张账单
- 服务端校验收款总额和每行核销金额为正金额、账单不可重复且必须已提交，账单实际收费方必须与收款单一致，核销金额不能超过当前余额。无需核销的账单行应删除。
- 所有账单核销金额之和必须等于收款总额，比较和回写使用金额字段精度，避免小数误差。当前收款单用于账单核销，收款总额须全部分配，不支持未分配的预收款。
- 提交时按账单编号排序加行锁，重新读取已收金额和余额，拒绝超过余额的旧草稿；取消时反向核销并校验金额范围。账单查询接口按读取权限返回数据。
- 提交后自动更新各账单的 `paid_amount`、`balance_amount`、`bill_status`

**从账单跳转新建收款单：**

在 Bill 表单点击"创建 → 付款"时，系统通过 `frappe.route_options.__onload_bill` 传递账单名称。Property Payment 的 `onload` 钩子检测到该参数后，仅预填该单张账单的信息（收费对象、账单子表一行），不触发 `bill_to_party` 字段的全量加载逻辑，避免意外覆盖数据。

**手动新建收款单：**

直接新建 Property Payment 并选择收费对象后，系统自动查询该收费方所有未核销账单（Unpaid 和 Partial 状态），批量填入账单子表，每行的 `write_off_amount` 默认等于该账单余额，收款总额自动汇总。用户可在子表中调整各行的核销金额后提交。

---

## 资产单位主数据上传

### 入口

打开 **Property Unit** 页面（树形或列表视图），点击右上角 **Actions** 菜单：

- **下载模板** — 下载带示例数据的 CSV 模板
- **上传主数据** — 弹出上传对话框，选择 CSV 文件后提交

### CSV 格式说明

文件编码 UTF-8（含 BOM，Excel 可直接打开）。第一行为表头，每行描述一个节点。

| 列名 | 说明 | 必填 |
|---|---|---|
| 节点类型 | 见节点类型说明 | ✓ |
| 项目名称 | 所属项目名称 | ✓ |
| 项目代号 | Project Group 行填写，作为 Property Project 记录的唯一标识；留空时用项目名称代替 | |
| 小区名称 | 所属小区名称（Community Group 及以下填写） | |
| 小区代号 | Community Group 行填写，作为 Community 记录的唯一标识；留空时用小区名称代替 | |
| 楼栋 | 楼栋/分组名称（Property Group 及以下填写） | |
| 单元 | 单元名称，如"1单元"（Unit / House 填写） | |
| 门牌号 | 房间号/车位编号（House / Parking / Shop 填写） | |
| 楼层 | 数字（House / Storage / Shop 填写） | |
| 面积 | 数字，单位 ㎡（House / Storage / Shop 填写） | |
| 状态 | Active / Inactive，默认 Active | |

### 自动创建项目和小区

上传时，系统会根据 CSV 内容自动创建对应的 **Property Project** 和 **Community** 档案：

- `Project Group` 行 → 自动检查并创建 Property Project（以"项目代号"为 name，代号留空则用项目名称）
- `Community Group` 行 → 自动检查并创建 Community（以"小区代号"为 name，代号留空则用小区名称），并关联上方的 Property Project

### 父子关系推断规则

上传时**无需填写父节点列**，系统根据结构字段自动推断：

```
Project Group   → 挂在根节点下
Community Group → 找同项目的 Project Group
Property Group  → 找同项目同小区的 Community Group
Unit            → 找同项目同小区同楼栋的 Property Group
House（有单元）  → 找同项目同小区同楼栋同单元的 Unit
House（无单元）  → 找同项目同小区同楼栋的 Property Group
Parking / Storage / Shop → 同 House 规则
```

> 父节点行必须出现在子节点行之前。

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
节点类型,项目名称,项目代号,小区名称,小区代号,楼栋,单元,门牌号,楼层,面积,状态
Project Group,华南项目,HN001,,,,,,,,Active
Community Group,华南项目,,南山小区,HN-C01,,,,,Active
Property Group,华南项目,,南山小区,,1号楼,,,,Active
Unit,华南项目,,南山小区,,1号楼,1单元,,,Active
House,华南项目,,南山小区,,1号楼,1单元,101,1,90,Active
House,华南项目,,南山小区,,1号楼,1单元,102,1,90,Active
Property Group,华南项目,,南山小区,,地下车库,,,,Active
Parking,华南项目,,南山小区,,地下车库,,A01,,,Active
```

### 上传结果

上传完成后弹出汇总，显示新建数量、跳过数量（已存在节点）及错误明细。

自定义主数据上传接口要求 Property Unit、Property Project 和 Community 的创建权限；批量业主收费关系接口要求 Property Billing Relation 的创建、提交权限，并执行标准单据权限检查。

批量业主收费关系使用与表单、标准导入相同的叶子资产和日期校验。每行创建及提交共用保存点，失败行完整回滚并返回错误，其他有效行继续创建；事务由调用方统一提交。

---

## 标准批量数据导入

所有可独立导入的业务 DocType 已启用“允许导入”，并为已有的 System Manager 权限行开启“导入”权限：

- 资产档案：Property Project、Community、Owner、Property Unit、Bill To Party、Property Billing Relation、Lease。
- 收费与账单：Fee Item、Fee Rule、Fee Assignment、Bill、Bill Generation、Bill Generation Schedule。
- 收款：Property Payment。

在列表页通过“新建”下拉菜单或菜单中的“导入”进入 Frappe 标准 Data Import，也可直接打开“数据导入”。下载模板后填写 CSV/Excel，选择“插入新记录”或“更新已有记录”并导入。更新记录须使用真实单据编号；Link 字段填写关联记录编号。资产标准导入按父子关系填写，原有树页面“上传主数据”功能保留。

Bill Detail、Lease Property Item、Payment Bill Item、Fee Rule Tier 等子表随父单据模板一起导入，不提供独立导入入口。Bill Generation Tool、Fee Assignment Tool 是单例工具，Frappe 不支持标准批量导入。

导入继续执行 DocType 原有的校验、保存和提交逻辑；可提交单据默认作为草稿导入，只有在 Data Import 勾选“导入后提交”时才提交。已提交单据的更新仍受字段及业务校验限制。未新增角色或扩大其他权限。

新安装自动包含这些设置；已有站点更新应用后执行 migrate 同步，再 clear-cache 并刷新页面。

## Installation

安装时的数据写入、示例资产及重复执行行为见 [安装初始数据清单](docs/install_initial_data.md)。
收费规则初始化按费用项目、计算方式、周期、单价和完整阶梯配置去重，只补建缺少的默认规则，保留已有规则、停用状态及业务关联。
示例资产初始化按名称、节点类型、所属小区和父节点去重，保留已有资产的面积、业主及状态，不会复用其他小区或楼栋下的同名资产。
业务初始化共用调用方事务，各初始化函数不自行提交；任一步失败时回滚当前未提交数据并继续抛出错误，成功后由 Frappe 安装流程或 `bench execute` 提交。框架此前已提交的应用安装记录不在此回滚范围内。

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch develop
bench install-app property_management
```

## 本地 v16 开发

当前开发站点为 property-v16.localhost，bench 位于 /Users/alvin/frappe-venv-v16/frappe-bench-property。
bench 与站点启用开发模式，通过标准 bench start 运行 Python 自动重载和前端 bench watch。
已纳入 bundle 的前端文件保存后自动编译；表单、列表、树 JS 和直接引用的静态文件需刷新页面。
DocType JSON、Workspace、fixtures 或补丁变更后执行 migrate；hooks、翻译及权限变更后执行 clear-cache 并刷新。
新增或删除 bundle 时重启监听或执行 bench build --app property_management。
后台 worker / scheduler 已加载的代码及启动配置变更后，使用父目录的 Stop / Start 脚本重启本环境。

~~~bash
source /Users/alvin/frappe-venv-v16/activate-v16.sh
bench --site property-v16.localhost migrate
bench --site property-v16.localhost clear-cache
~~~

VS Code 工作区提供启动、停止、重启、迁移和清缓存任务，详细流程见 /Users/alvin/frappe-venv-v16/README.md。

### License

MIT
