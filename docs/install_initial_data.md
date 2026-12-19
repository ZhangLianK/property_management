# 应用安装时的数据写入清单

核对日期：2026-12-20。范围：当前 property_management 应用源码和本地 Frappe 安装流程。
清单最初于 2026-12-05 通过源码及内存调用追踪整理；2026-12-20 已通过全新站点实际安装验证初始数量、资产树索引及 Property Project 类型，并验证已有站点的项目重命名迁移。
数量按“成功安装到没有这些同名业务记录的站点”计算，实际新增数量受已有数据及安装是否成功影响。

## 安装入口和执行顺序

应用 `property_management/hooks.py` 注册：

```python
after_install = "property_management.install.after_install"
```

当前没有启用 before_install、after_sync、after_migrate 或自定义 scheduler_events。
`property_management/patches.txt` 已登记两个升级补丁：pre_model_sync 将本应用的旧 `Project` 重命名为 `Property Project`，post_model_sync 重建旧资产树索引。新安装直接同步 `Property Project`，无需迁移旧项目。

Frappe 安装流程先创建模块并同步 DocType、Workspace 等定义，登记已安装应用，再调用 after_install。
应用安装钩子的调用顺序如下：

```text
after_install
├─ create_fee_items         → 收费项目
├─ create_fee_rules         → 收费规则及阶梯子表
└─ create_sample_data
   ├─ _create_project       → 示例项目
   ├─ _create_community     → 示例小区
   └─ _create_property_unit_tree → 示例资产树
```

安装钩子完成后，Frappe 继续同步定时任务、fixture 等配置。
收费项目、收费规则、示例项目、小区及资产在同一个调用方事务中创建；安装钩子不会中途提交。
任一步出错，after_install 回滚当前事务的未提交写入并重新抛出原错误；成功后由 Frappe 安装流程提交。

## 业务初始化数据总览

| DocType | 预期数量 | 内容 | 是否跳过已有数据 |
|---|---:|---|---|
| Fee Item | 7 | 收费科目 | 按 fee_name 跳过 |
| Fee Rule | 8 | 月度收费规则 | 按费用项目、计算方式、周期、单价及完整阶梯配置跳过 |
| Fee Rule Tier | 6 行 | 水费、电费各 3 行阶梯 | 跟随新 Fee Rule 创建 |
| Property Project | 1 | DEMO / 示例项目 | 按 name = DEMO 跳过 |
| Community | 1 | DEMO-C01 / 示例小区 | 按 name = DEMO-C01 跳过 |
| Property Unit | 19 | 8 个分组、11 个叶子资产 | 根节点按固定 name，其余按 unit_name + node_type + community + parent_property_unit 查询 |

共 36 条业务主记录，另有 6 行 Fee Rule Tier 子表记录。
以上 Fee Item、Fee Rule、Property Project、Community、Property Unit 均以 Active 状态创建。

## 收费项目：7 个

来源：`property_management/install.py` 的 FEE_ITEMS。记录 name 使用 fee_name。

| 名称 | fee_type | unit_of_measure |
|---|---|---|
| 物业费 | 物业费 | 元/㎡/月 |
| 停车费 | 停车费 | 元/车位/月 |
| 水费 | 水费 | 元/吨 |
| 电费 | 电费 | 元/度 |
| 燃气费 | 燃气费 | 元/方 |
| 垃圾处理费 | 其他 | 元/月 |
| 租赁费 | 其他 | 元/月 |

已有同名 Fee Item 会被跳过，安装函数不会覆盖其类型、单位或状态。

## 收费规则：8 条

来源：FEE_RULES。全部使用 billing_cycle = 按月，name 由 RULE-.#### 自动生成，title 在 Fee Rule.before_save 中生成。

| 费用项目 | calculation_method | unit_price | 阶梯子表 |
|---|---|---:|---|
| 物业费 | 按面积 | 2.5 | 无 |
| 物业费 | 按面积 | 5.0 | 无 |
| 停车费 | 固定金额 | 300.0 | 无 |
| 停车费 | 固定金额 | 150.0 | 无 |
| 水费 | 阶梯 | 0 | 3 行 |
| 电费 | 阶梯 | 0 | 3 行 |
| 燃气费 | 固定金额 | 3.5 | 无 |
| 垃圾处理费 | 固定金额 | 20.0 | 无 |

水费阶梯原始字段值：

| min_value | max_value | unit_price |
|---:|---:|---:|
| 0 | 5 | 3.0 |
| 5 | 10 | 4.5 |
| 10 | 空（源码 None） | 6.0 |

电费阶梯原始字段值：

| min_value | max_value | unit_price |
|---:|---:|---:|
| 0 | 50 | 0.52 |
| 50 | 200 | 0.57 |
| 200 | 空（源码 None） | 0.82 |

这些是配置字段值，不代表本次已验证阶梯区间的计费语义。
租赁费只初始化 Fee Item，没有在 FEE_RULES 中提供对应规则。
所有规则只作为配置创建，安装时没有分配给任何资产。

再次初始化时，完整配置相同的规则会被跳过，不修改其编号、状态、备注或业务关联。
停用的同配置规则也视为已存在，不会被重新启用。不同价格或不同阶梯的规则分别保留。
阶梯比较包含每行的上下限、单价及顺序，并统一空数值与数据库中的零值表示。
已有规则若缺少默认阶梯或配置不同，原规则保留，另外补建完整的默认规则。
默认价格若被用户改成其他价格，再次初始化会保留修改后的规则，并补建缺少的原默认价格规则。
安装代码通过复制配置创建记录，不再修改模块级 FEE_RULES。

## 示例项目、小区和资产树

项目（Property Project）：name / project_code = DEMO，project_name = 示例项目。
小区的 `project` 字段名称保留，Link 目标为 `Property Project`；出账计划的 `target_project` 和工作区项目入口也使用新类型。已有站点升级保留项目编号、字段和关联，补丁不会重命名其他模块（如 ERPNext）的 `Project`。
小区：name / community_code = DEMO-C01，community_name = 示例小区，project = DEMO。
二者 address 均为“某市某区某街道1号”。

资产树共 19 条 Property Unit：

```text
全部项目（UNIT-0000，项目类型）
└─ 示例项目（项目类型）
   └─ 示例小区（小区类型，community = DEMO-C01）
      ├─ 1号楼（楼栋，B01）
      │  ├─ 1号楼101室（1 层，90 ㎡）
      │  ├─ 1号楼102室（1 层，90 ㎡）
      │  └─ 1号楼201室（2 层，90 ㎡）
      ├─ 2号楼（楼栋，B02）
      │  ├─ 2号楼1单元（单元）
      │  │  ├─ 2号楼1单元101室（1 层，85 ㎡）
      │  │  ├─ 2号楼1单元102室（1 层，85 ㎡）
      │  │  ├─ 2号楼1单元201室（2 层，85 ㎡）
      │  │  └─ 2号楼1单元202室（2 层，85 ㎡）
      │  └─ 2号楼2单元（单元）
      │     ├─ 2号楼2单元101室（1 层，85 ㎡）
      │     └─ 2号楼2单元102室（1 层，85 ㎡）
      └─ 地下车库（楼栋，G01）
         ├─ 停车位A01（停车位）
         └─ 停车位A02（停车位）
```

分组：虚拟根、项目、小区、3 个楼栋/车库、2 个单元，共 8 个。
叶子：9 套住宅、2 个停车位，共 11 个。

虚拟根和项目资产节点未指定 community；小区及以下节点使用 DEMO-C01。
住宅节点写入 floor、area、building_code；2号楼单元及住宅额外写入 unit_no。
Property Unit.validate 根据节点类型设置 is_group，before_save 计算 full_path。
Property Unit 使用 Frappe NestedSet，节点创建、移动、删除时自动维护 lft/rgt 和 old_parent；安装创建资产时同样生效。升级现有站点时，post_model_sync 补丁重建旧索引并同步 old_parent。
没有给这些资产指定业主，也没有填充 House Detail 或 Parking Detail 子表。

示例资产去重同时比较名称、节点类型、小区和父节点。
同名但位于其他小区、楼栋或单元的节点不会被复用，安装函数会在目标范围内补建节点。
项目节点等允许小区为空；空小区、空父节点会同时匹配数据库中的 NULL 和空字符串，不会忽略相应范围条件。
同范围的已有节点会原样保留，不覆盖面积、业主、状态或其他字段，不移动已有资产。
移动分组时，索引更新和后代完整地址更新处于同一事务，地址更新函数不自行提交。

## 工作区：1 个

内部 name、label、title = Property Management，中文翻译显示“物业管理”，module = Property，public = 1。

来源有两份相同定义：

- 标准模块文件：`property_management/property/workspace/property_management/property_management.json`。
- Fixture：`property_management/fixtures/workspace_property_management.json`。

它们写入同一个 Workspace，不会创建两个工作区。
子表包括 8 个快捷入口及 22 行 links（6 个 Card Break + 16 个功能链接）。
没有初始化角色限制、图表、数字卡片、快捷列表或自定义 HTML 块。

## 框架配置数据

Frappe 同时写入应用定义及元数据，与上方业务记录分别计数：

- 3 个 Module Def：Property、Billing、Payment。
- 27 个 DocType 定义及其字段、权限、关联配置；其中 11 个为子表、2 个为单例工具、14 个为其他普通 DocType。
- 创建或更新相应数据库表结构、安装应用清单及应用版本信息。
- 当前 DocType 权限只引用已有的 System Manager，没有配置应用专用角色或新增用户。
- 两个单例工具是 Bill Generation Tool、Fee Assignment Tool；安装函数没有预填其业务参数。

DocType 定义数量为 Property 10 个、Billing 14 个、Payment 3 个。
创建 DocType 定义或数据库表并不表示其中已创建业务单据。
当前没有其他 fixture、Custom Field / Property Setter 配置或应用自定义定时任务初始化。

## 安装时没有自动创建的数据

- Owner、Bill To Party。
- Lease、Lease Property Item。
- Property Billing Relation、Billing Progress Item。
- Fee Assignment、Fee Assignment Tool Item。
- Bill Generation、Bill Generation Error、Bill Generation Unit。
- Bill、Bill Detail。
- Bill Generation Schedule 的调度规则记录。
- Property Payment、Payment Bill Item、Payment Write Off。
- House Detail、Parking Detail。

所以当前示例资产并没有形成完整的“收费关系 → 费用分配 → 账单 → 收款”演示链路。
`install.py` 中的 rebuild_nsm 是独立辅助函数，不在 after_install 调用链内。

## 重复执行和事务行为

| 操作 | 当前行为 |
|---|---|
| 首次正常安装 | 同步配置，执行 after_install，写入上述初始化数据 |
| 对已安装应用再次普通 install-app | Frappe 提前返回，不再执行 after_install |
| bench migrate | 同步模型及 fixture；不会调用当前 after_install 来补充上述业务数据 |
| 手动再次调用 after_install / 强制安装 | Fee Item、示例项目、小区及资产按现有判断跳过；Fee Rule 仅补建缺少的完整默认配置 |
| 再次同步 Workspace fixture | 按同名记录重新导入，可能覆盖站点中对该工作区的修改 |

已处理的问题（2026-12-05）：

1. 收费规则重复创建：现在按完整业务配置去重，已有规则原样保留。
2. `rule.pop("tiers", [])` 修改常量：现在复制配置创建单据，同一进程重复执行不会丢失阶梯。
3. 资产去重范围不完整：现在同时匹配名称、节点类型、小区和父节点，保留已有节点，仅补建目标范围内缺少的资产。
4. 业务初始化分段提交：create_fee_items、create_sample_data 已取消内部 commit；after_install 出错时执行 rollback 并继续抛出错误，成功时由调用方提交。

事务边界和使用方式：

- 初始化函数不会自行提交，也不会吞掉错误。若调用方在初始化完成后、提交之前遇到其他错误，仍可整体回滚这批业务初始数据。
- 已提交的既有业务数据保持原样。rollback 针对当前事务，包括调用方在这个事务中其他尚未提交的写入。
- Frappe 在 after_install 之前已经提交了模块、DocType 和应用安装信息；这些记录不会由业务初始化的 rollback 撤销。因此本修复不等于整个 app 安装过程可整体回滚。框架后续同步也存在自己的提交点。
- 初始化失败后，普通 install-app 可能因应用已登记为安装状态而提前返回。排除错误后，可使用以下命令重新补建缺少的初始化数据；它不执行完整安装或模型同步。

```bash
bench --site <site> execute property_management.install.after_install
```

- `bench execute` 在调用成功后提交；如果直接在 Python / bench console 调用初始化函数，需要由调用方明确提交或回滚事务。
- `rebuild_nsm` 是独立的树结构重建工具，保留其原提交行为；它不在初始化调用链中。

## 后续初始化设计建议

建议先确定安装时必须提供的收费科目、资产虚拟根和工作区，再确定是否默认创建示例项目、资产和价格规则。
若继续扩展初始化逻辑，应统一去重规则、保留已有自定义配置、避免修改常量，并明确哪些数据需要在升级现有站点时补齐。

初始化回归测试：从 bench 根目录运行 `env/bin/python -m unittest property_management.test_install -v`。
19 项测试覆盖规则重复执行、补缺、自定义价格、停用状态、阶梯差异，以及资产跨范围同名、空关联、示例树重复初始化和缺失节点补建。
其中事务测试使用真实的内存 SQLite 事务及最小文档适配器，覆盖收费项目、规则、阶梯、项目、小区和资产阶段的失败回滚、保留已提交数据、失败后重试、由调用方提交及后续回滚；未连接真实 Frappe 站点数据库。
