# 界面状态清单（UI State Inventory）

本清单用于核对民事立案文书助手的界面行为。新增页面、控件、条件分支或弹窗时，同步更新状态说明、到达方式和核对方式。

- 自动截图以 [界面状态脚本](../tools/ui_states.py) 注册的状态 ID 为准。清单还列出组合场景、视口变体和需要人工核对的操作。例如，检查小窗口欢迎页时，使用 `welcome-default` 搭配 `min` 视口。
- 仅使用[虚构示例数据](../tests/helpers.py)，隔离用户主目录、偏好、草稿和常用档案。
- 清单描述核对要求。实际覆盖范围以截图清单、焦点记录和人工检查结果为准。未执行的场景不能标为通过。截图和 `manifest.json` 存在本地 `artifacts/`，复验报告保存在本地 `reports/`。

## 标记约定

| 标记 | 核对方式 |
|---|---|
| `O` | 离屏渲染，默认使用 100% 缩放 |
| `N` | Windows 原生平台隐藏窗口，使用当前系统缩放 |
| `O:def/min/d150` | 在三种离屏视口分别核对。视口缩写见第 15 节 |
| 序列图 | 对比操作前后的连续状态，涉及键盘时同时检查焦点顺序 |
| 人工核对 | 在交互式桌面按所列路径操作 |

## 0. 全局外壳（每个向导页共有）

### 0.1 页面骨架

| 区域 | 内容 | 控件 / objectName |
|---|---|---|
| 步骤条 | 5 个步骤芯片 + 4 条连接线 + 右侧案由标签（欢迎页无步骤条） | `#stepIndicator` · `#stepChip`（动态属性 `stepState`=todo/current/done，完成后文案变 `✓ 名称` 且可点击回退） · `#stepConnector` · `#caseContextLabel` |
| 标题行 | 页面标题 + 草稿操作栏；保存/打开草稿后，其下方出现最近一次草稿操作结果（可读、可选择的路径状态行） | `#titleHeaderRow` · `#pageTitleLabel`（21px/700） · `#draftActionBar`：保存草稿 / 打开草稿 / 常用档案 / 使用说明（4 个透明底 `#secondaryButton`，带自绘图标） |
| 分隔线 | 1px | `#headerDivider` |
| 页面主体 | 居中内容列，最大宽 1040（导出页 1240） | `#pageContentColumn` |
| 底部导航 | 上一步 / 下一步 / 退出（次要）；末页主操作为“生成 Word 初稿”；欢迎页隐藏“下一步” | `#secondaryButton` / `#primaryButton` |
| 窗口 | 默认 1180×800（不超过屏幕可用区 92%×90%），最小 960×620，可最大化 | — |

### 0.2 外壳状态

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `window-size-default` | 1920×1080@100% 屏的默认窗口 | 启动后 `resize(1180,800)` | `O:def` + `N` |
| `window-size-laptop` | 1366×768 屏默认窗口 | `resize(1180,655)` | `O:lap` |
| `window-size-min` | 最小窗口 | `resize(960,620)` | `O:min` + `N:min` |
| `window-size-max` | 最大化（1920×1040 可用区） | `resize(1920,1040)` | `O:max` |
| `dpi-125` / `dpi-150` | 高 DPI 渲染 | `QT_SCALE_FACTOR` / Windows 缩放 125% | `O:d150` + `N`（系统缩放设为 125%） |
| `toast-draft-saved` | 保存草稿后的非模态提示（含长路径） | `toast.show_toast(wizard, "草稿已保存", …)` | `O` |
| `toast-draft-opened` | 打开草稿后的提示 | 同上 | `O` |
| `window-draft-title` | 窗口标题带草稿文件名 | `set_active_draft_path()`（原生标题栏，不在 `grab()` 内） | 人工核对标题 |
| `step-strip-states` | 步骤芯片 todo / current / done / done+hover / 焦点 | 各页 + 合成悬停 | 序列图 |
| `nav-button-states` | 上一步 / 下一步 / 生成 的 normal·hover·pressed·focus·disabled | 合成鼠标事件 | 序列图 |
| `toolbar-button-states` | 草稿操作栏 4 个透明按钮的 normal·hover·focus | 同上 | 序列图 |
| `focus-walk-party` / `focus-walk-loan` / `focus-walk-export` | Tab 遍历序列 + 焦点顺序文本记录 | 连续 `Key_Tab` | 序列图 |

## 1. 欢迎页（`WelcomePage`，落地页，无步骤条）

版面（滚动区内）：引导语 → CTA（开始填写案件 / 打开已有草稿） → 流程提示 → “常见案由直达” 4×2 → 能力提示 → “配套生成文书” 2×2 文书卡 → 隐私信任条 → （演示模式）徽标 + 测试数据按钮。

欢迎页隐藏底部导航的“下一步”，CTA 行中的「开始填写案件」是唯一的主操作；进入案由选择页后恢复底部“下一步”。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `welcome-default` | 默认首屏 | 启动 | `O:def` + `N` |
| `welcome-min` / `welcome-laptop` / `welcome-max` | 窄/矮/最大化下的首屏 | 视口变体 | `O` |
| `welcome-dpi150` | 150% 缩放 | 视口变体 | `O` |
| `welcome-demo` | 演示模式（徽标 + “一键填写测试数据”） | `LawsuitWizard(demo_mode=True)` | `O` |
| `welcome-chip-states` | 案由直达按钮 normal·hover·focus | 合成事件 | 序列图 |
| `welcome-cta-states` | 主 CTA normal·hover·pressed·focus | 合成事件 | 序列图 |
| `welcome-demo-overwrite-confirm` | 演示覆盖确认弹窗 | 见 §14 | 弹窗 |
| `welcome-demo-filled` | 测试数据填入后的“提示”弹窗 | `fill_template_data()` | 人工核对 |

## 2. 案由选择页（`CaseSelectionPage`，第 1 步）

版面：引导语 → 3 个分组 × 2 列卡片（隐藏的 `case_combo` 持有真值）→ 滚动区外底部的劳动程序风险提示（仅劳动案由）。**没有“未选择”态**，默认即选中民间借贷。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `case-default-loan` | 默认（民间借贷选中） | `wizard.next()` | `O:def` + `N` |
| `case-selected-labor` | 选劳动报酬：底部出现长风险提示 | `_select_case_by_key("labor")` | `O` |
| `case-selected-contract` | 选买卖合同（角标“出卖人 / 买受人”） | `_select_case_by_key("contract")` | `O` |
| `case-selected-child_support` | 选抚养费（角标“1–5名子女 · 3份文书”） | `_select_case_by_key("child_support")` | `O` |
| `case-selected-{其余 5 项}` | property / divorce / rental / labor_service / loan 逐一选中态 | 同上 | 人工核对（外观同构） |
| `case-card-states` | 案由卡 normal·hover·focus·选中·选中+焦点 | 合成事件 | 序列图 |
| `case-min` / `case-max` / `case-dpi150` | 视口与 DPI 变体 | 视口变体 | `O` |
| `case-context-label` | 步骤条右侧案由标签 | 任一案由选中后各页可见 | 随各页 |

## 3. 当事人页（`PartyPage`，第 2 步）

版面：固定在滚动区外的校验消息 → 滚动区内：原告标题行 + “从常用档案填入…” → 原告卡 → 添加原告 → 被告同构 → 第三人（可选）→ 代理人（可选，折叠）。卡片内：分段切换（自然人 / 单位企业）+ 收起 + 删除 → 4 列网格（姓名*｜证件号码｜住址｜电话｜性别｜出生日期｜民族｜职业｜其他民族｜统一社会信用代码｜法定代表人｜送达地址来源）→ “展开补充信息（选填）” → 补充区 → 物业案由的被告住址提示。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `party-initial-untouched` | 首次进入时民族留空，无错误，下一步禁用 | 进入页面 | `O` + `N` |
| `party-ready` | 两张卡已填 | `helpers.set_parties()` | `O` |
| `party-touched-missing-names` | 失焦后出现“…姓名/名称不能为空。” | `_on_field_edited()` | `O` |
| `party-blocked-next-focus` | 点下一步被拦，焦点落到首个空姓名卡 | `wizard.next()`（含多余空卡） | `O` |
| `party-advisory-phone` | 姓名齐全，电话格式提醒不阻止前进 | `phone` 填 `123` 后失焦 | `O` |
| `party-advisory-birth` / `-credit-code` / `-ethnicity-other` | 其余三类仅提示 | 见枚举 | 人工核对 |
| `party-no-plaintiff` / `party-no-defendant` | 某侧无卡：“请至少填写一名…” | `remove_party_ui()` | 人工核对 |
| `party-plaintiff-company` | 原告为单位（信用代码 / 法定代表人行，性别等收起） | `is_company.setChecked(True)` | `O` |
| `party-defendant-company` | 被告为单位 | 同上 | `O` |
| `party-multi` | 2 原告 + 3 被告（含 1 单位）+ 第三人 | `add_party_ui()` | `O:def` + `O:min` + `N` |
| `party-card-collapsed` | 折叠卡片（摘要含姓名·类型·电话） | `_toggle_party_collapse(card)` | `O` |
| `party-card-collapsed-empty-name` | 空卡折叠（摘要“（未填写姓名/名称）”） | 同上 | 人工核对 |
| `party-optional-expanded` | 展开自然人补充信息（4 字段） | `_set_optional_expanded(card, True)` | `O` |
| `party-optional-expanded-company` | 展开单位补充信息（2 字段） | 先切单位再展开 | `O` |
| `party-ethnicity-other` | 民族选“其他”出现说明行 | `ethnicity.setCurrentText("其他")` | `O` |
| `party-agent-open` | 代理人区展开并填写 | `_toggle_agent_section()` / `set_agent_data()` | `O` |
| `party-property-addr-hint` | 物业案由被告卡底部的送达地址提示 | 案由 = property | `O` |
| `party-long-values` | 超长姓名 / 住址 / 标签不截断 | 填入虚构长文本 | `O:def` + `O:min` |
| `party-segment-states` | 分段按钮 active / inactive / hover | 合成事件 | 序列图 |
| `party-profiles-*` | 三种档案弹窗 | 见 §14 | 弹窗 |
| `party-birth-calendar-open` | 日历弹层 | 见 §14 | `O` |
| `party-laptop` / `party-dpi150` | 视口与 DPI 变体 | 视口变体 | `O` |
| `party-source-*` / `party-gender-*` | 送达地址来源、性别下拉各取值 | 下拉切换 | 人工核对（普通下拉） |
| `party-revisited` / `party-renumbered` / `party-agent-cleared` | 返回保留、重编号、关闭代理人清空 | 见枚举 | 人工核对 |

## 4. 民间借贷页（`LoanClaimPage`，第 3 步）

借贷页按借款事实、金额与利息、保证人、催款、补充内容及法院排列。“已还款”选中时显示整行还款明细及标题。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| 旧借贷草稿待确认 | 原草稿未选择出借方式或保证人情况时保留未确认状态，显示提示并阻止导出 | 打开旧草稿，核对选项后继续 | 人工核对 |
| `loan-default` | 初次进入：单笔出借，还款未确认提示可见 | 进入页面 | `O:def` + `N` |
| `loan-single-complete` | 单笔从未还款，全部填齐，无提示 | `helpers.fill_case_facts()` | `O` |
| `loan-multi-empty` | 多笔分次出借但无记录 | `set_disbursement_mode("multiple")` | `O` |
| `loan-multi-ready` | 多笔且 ≥2 条有效记录，“按明细合计填入本金”可用 | `set_disbursement_rows([...])` | `O` |
| `loan-multi-principal-mismatch` | 本金与明细合计不一致提示 | 同上 + `principal` 填不一致值 | `O` |
| `loan-multi-applied` / `-with-rate` / `-with-repayment` | 应用合计 / 含利率 / 含还款的多重提示 | 见枚举 | 人工核对 |
| `loan-repayment-yes-empty` | 选“已还款”但无记录 | `repayment_yes.setChecked(True)` | `O` |
| `loan-repayment-valid` | 还款明细 2 行 + 剩余本金 | `set_repayment_rows()` | `O` |
| `loan-repayment-rows-error` / `-remaining-missing` / `-over-principal` | 还款分支的错误提示 | 见枚举 | 人工核对 |
| `loan-guarantor-present-unmarked` | 有保证人但未标记任何被告 | `set_guarantor_mode("present")` | `O` |
| `loan-guarantor-marked-unconfigured` | 已标记但未选保证方式 / 期间 | `is_guarantor.setChecked(True)` | `O` |
| `loan-guarantor-general` | 一般保证配置完成 + 先诉抗辩权提示 | 见枚举 | `O:def` + `O:lap` |
| `loan-guarantor-all-joint` / `-unagreed` / `-period-text-missing` | 其余保证人分支 | 见枚举 | 人工核对 |
| `loan-rate-valid` | 填利率后的利率提示 | `rate.setText("14.6")` | `O` |
| `loan-demand-mismatch` | 催款时间 / 方式只填其一 | `demand_date.setText(...)` | `O` |
| `loan-single-principal-zero` | 本金为 0：无行内提示、仅下一步置灰 | `principal.setText("0")` | 人工核对 |
| `loan-min` / `loan-laptop` / `loan-dpi150` | 视口与 DPI 变体 | 视口变体 | `O` |
| `loan-facts-examples-dialog` / `loan-lawyer-fee-dialog` / `loan-calendar-popup` | 弹窗 | 见 §14 | `O` |
| `loan-validate-next-focus` | 点下一步被拦后的焦点与提示位置 | `wizard.next()` | 并入 `loan-multi-empty` |

## 5. 买卖合同页（`ContractClaimPage`，第 3 步）

版面：一、原告身份与合同基本事实 → 根级阻断提示 → 二、履行与签收（出卖人） → 三、尚欠货款与违约金（出卖人）；买受人形态为 二、标的物范围与违约事实 → 三、买受人诉讼请求与金额核对 → 买受人维权核对提示（折叠）→ 补充内容 → 四、建议管辖法院。**两组“二/三”同时只显示一组**。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `contract-default` | 角色未选：显示卖方版面 + 阻断提示 | 进入页面 | `O:def` |
| `contract-seller-default` | 出卖人，全部未确认 | `set_contract_role("seller")` | `O` |
| `contract-seller-complete` | 出卖人全部填齐 | `helpers.fill_case_facts()` | `O:def` + `N` |
| `contract-seller-conflict` | 未交货 + 已签收冲突提示 | `del_no` + `sign_yes` | `O` |
| `contract-seller-delivered-no-date` | 已交货但缺日期 | `del_yes.setChecked(True)` | `O` |
| `contract-penalty-calc-daily` | 辅助计算后的结果回填与提示 | `calc_penalty_daily_5_per_10k()` | `O` |
| `contract-buyer-default` | 买受人，其余未选 | `set_contract_role("buyer")` | `O:def` + `N` |
| `contract-buyer-realestate-blocked` | 选房屋 / 不动产的阻断长提示 | `buyer_subject_combo` 选 `real_estate` | `O:def` + `O:min` |
| `contract-buyer-quality` | 质量瑕疵：出现质量异议三态与日期行 | 见枚举 | `O` |
| `contract-buyer-claims-termination-notified` | 勾选解除 + 已发通知：出现日期行 | 见枚举 | `O` |
| `contract-buyer-claims-exclusive` | 交货 + 解除互斥阻断 | 同勾 `delivery` 与 `termination` | `O` |
| `contract-buyer-reference-expanded` | 展开买受人核对提示 | `buyer_reference_toggle.setChecked(True)` | `O:def` + `O:lap` |
| `contract-buyer-complete` | 买受人全部填齐（常驻提醒可见） | 见 `tests/test_v15_contract_buyer_a4.py` | `O` |
| `contract-buyer-claims-refund` / `-penalty` / `-none` | 只勾部分诉求（半行留白） | 见枚举 | 人工核对 |
| `contract-penalty-*` | 违约金框错误 / 计算失败弹窗 | 见 §14 | 人工核对 |
| `contract-min-buyer` / `contract-dpi150` | 视口与 DPI 变体 | 视口变体 | `O` |
| `contract-lawyer-fee-dialog` / `contract-facts-examples-dialog` | 弹窗 | 见 §14 | `O` |

## 6. 物业服务合同页（`PropertyClaimPage`，第 3 步）

版面：一、物业与计费情况 → 二、违约金与催缴 → 三、金额核对（系统计算） → 补充内容 → 四、建议管辖法院。无行级条件显隐。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `property-default` | 初次进入：“尚无法计算”提示 | 进入页面 | `O:def` |
| `property-calculated` | 四项有效：月数与总本金 | `helpers.fill_case_facts()` | `O` |
| `property-user-total-mismatch` | 自填总额与系统计算差异提示 | `total_input.setText("7000")` | `O` |
| `property-complete` | 全部填齐 | 同上 + 法院 | `O:def` + `N` |
| `property-demo-mode` | 演示模式徽标与按钮 | `set_demo_mode(True)` | `O` |
| `property-reversed-period` | 截止日期早于起始日期，错误显示在计费区，下一步禁用 | 填齐后将截止日改到起始日前 | `O:def/min/d150` |
| `property-calc-period-invalid` / `property-user-total-malformed` | 其余计算异常 | 见枚举 | 人工核对 |
| `property-min` | 最小窗口 | 视口变体 | `O` |

## 7. 劳动报酬页（`LaborClaimPage`，第 3 步）

版面：常显“仲裁前置程序提示” → 一、仲裁程序状态（行随 9 种程序状态塌缩）→ 员工侧参考提示面板（条件显示，含 2 个折叠按钮）→ 二、劳动关系基本事实 → 三、欠薪与加班 → 四、合同与社保 → 五、解除／终止补偿赔偿与年休假 → 补充内容 → 六、建议管辖法院。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `labor-procedure-unselected` | 初次进入即带阻断提示 | 进入页面 | `O` |
| `labor-invalid-employment` | 无效日期显示在劳动关系基本事实区 | 入职日期填 `2024-02-31` | `O:def/min/d150` |
| `labor-ambiguous-wage-period` | 无法可靠识别的期间提示人工核对 | 欠薪期间填“约3个月” | `O:def/min/d150` |
| `labor-not-applied-role-unconfirmed` | 尚未申请仲裁 + 身份未选 | `procedure_combo` 选 `not_applied` | `O` |
| `labor-not-applied-employer-blocked` | 用人单位身份阻断长提示 | `_role_buttons["employer"].setChecked(True)` | `O:def` + `O:min` |
| `labor-not-applied-eligible` | 仲裁申请书阶段可生成 | 身份 = employee + 仲裁委 | `O` |
| `labor-not-accepted-refusal-unselected` | 不予受理、理由未选 | 选 `not_accepted` | `O` |
| `labor-not-accepted-no-jurisdiction-blocked` | 以无管辖权为由：阻断 | `_refusal_buttons[GROUND_NO_JURISDICTION]` | `O` |
| `labor-acceptance-overdue-delay-unconfirmed` | 逾期未受理：迟延三态行 | 选 `acceptance_overdue` | `O` |
| `labor-non-final-award-complete` | 非终局裁决，员工方全部填齐 | `helpers.fill_case_facts()` | `O:def` + `N` |
| `labor-final-award-employer-blocked` | 终局裁决 + 用人单位：撤销裁决指引 | 见枚举 | `O` |
| `labor-mediation-effective-blocked` | 调解书生效阻断 | 选 `mediation_effective` | 人工核对 |
| `labor-no-contract-yes` | 未签合同：二倍工资两行 + 长说明 | `no_contract_yes.setChecked(True)` | `O:def` + `O:lap` |
| `labor-termination-n` | 主张 N：法定情形 + 经过 + 基数 + 公式提示 | 见枚举 | `O` |
| `labor-annual-leave-yes` | 未休年休假：天数 + 公式提示 | `annual_leave_yes.setChecked(True)` | `O` |
| `labor-tips-expanded` | 展开举证核对清单 | `employee_evidence_tips_toggle.setChecked(True)` | `O` |
| `labor-company-plaintiff-blocked` / `labor-court-missing` / `labor-no-substantive-claim` | 其余阻断分支 | 见枚举 | 人工核对 |
| `labor-min` / `labor-laptop` / `labor-dpi150` | 视口与 DPI 变体 | 视口变体 | `O` |
| `labor-combo-popup` | 程序状态下拉的展开列表（长选项） | `procedure_combo.showPopup()` | `O` |
| `labor-facts-examples-dialog` | 弹窗 | 见 §14 | 与 `dialog-facts-examples` 同构 |

## 8. 离婚页（`DivorceClaimPage`，第 3 步）

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `divorce-default` | 初次进入（无子女，无提示） | 进入页面 | `O:def` |
| `divorce-child-without-name-blocked` | 填写子女其他字段后显示姓名必填标记 | 填写出生日期，留空姓名 | `O` |
| `divorce-child-minor` | 未成年子女：出现“快捷填写：探望安排” | `helpers.fill_case_facts()` | `O:def` + `N` |
| `divorce-ref-expanded` | 展开离婚专项请求提示 | `special_claims_ref_toggle.setChecked(True)` | `O` |
| `divorce-child-invalid-birthday` / `divorce-child-adult` | 无效 / 成年子女（按钮隐藏无提示） | 见枚举 | 人工核对 |
| `divorce-min` | 最小窗口 | 视口变体 | `O` |
| `divorce-visitation-dialog` / `-with-custody` / `-issue` | 弹窗 | 见 §14 | `O` |

## 9. 租赁合同页（`RentalClaimPage`，第 3 步）

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `rental-role-unselected` | 初次进入即带阻断提示 | 进入页面 | `O:def` |
| `rental-lessor-empty` | 出租人，其余未填 | `set_rental_role("lessor")` | `O` |
| `rental-lessor-complete` | 出租人全部填齐 | `helpers.fill_case_facts()` | `O:def` + `N` |
| `rental-lessor-status-terminated` | 已解除：出现解除日期行 | `lease_status_combo` 选 `terminated` | `O` |
| `rental-lessee-default` | 承租人：诉求复选全未勾 | `set_rental_role("lessee")` | `O` |
| `rental-lessee-complete` | 承租人退押金路径填齐 | 见枚举 | `O` |
| `rental-lessee-claims-termination-only` | 仅勾解除：第三节为空壳 | `set_lessee_claims(["termination"])` | `O` |
| `rental-lessee-claims-delivery-conflict` | 交货 + 退押金互斥阻断 | `set_lessee_claims([...])` | `O` |
| `rental-multi-defendant` | 多被告义务行 | 当事人页 ≥2 具名被告 | `O:def` + `O:min` |
| `rental-ref-expanded-lessee` | 展开承租人核对提示 | `special_claims_ref_toggle.setChecked(True)` | `O:def` + `O:lap` |
| `rental-lessee-term-*` / `rental-lessee-delivered-*` / `rental-lessee-deposit-*` | 承租人其余条件行 | 见枚举 | 人工核对 |
| `rental-obligation-total-*` | 多被告合计三种文案 | 见枚举 | 人工核对 |
| `rental-min-lessee` / `rental-laptop` | 视口变体 | 视口变体 | `O` |

## 10. 抚养费页（`ChildSupportClaimPage`，第 3 步）

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `child_support-initial` | 初次进入：诉求与原告状态未选，长适用范围提示 | 进入页面 | `O:def` + `N` |
| `child_support-capacity-unselected` | 选追索欠付后原告状态未选 | `set_claim_mode("arrears")` | `O` |
| `child_support-arrears-minor` | 未成年 + 法定代理人：追索路径全部填齐 | `helpers.fill_case_facts()` | `O:def` + `N` |
| `child_support-payments-summed` | 实付明细 2 行 + 合计提示 | `add_payment_row()` ×2 | `O` |
| `child_support-adult-student` | 成年高中在读：两行三态，代理人区隐藏 | `set_plaintiff_capacity("adult_high_school")` | `O` |
| `child_support-adult-other-blocked` | 成年不在校：长阻断 | `set_plaintiff_capacity("adult_other")` | `O` |
| `child_support-enforcement-court-blocked` | 已有法院文书：引导强制执行的阻断 | `enforcement_basis_combo` | `O:def` + `O:min` |
| `child_support-increase` | 增加标准模式（标签改写、原标准依据出现） | `set_claim_mode("increase_standard")` | `O` |
| `child_support-increase-ready` | 增加标准全部填齐 | 见枚举 | `O` |
| `child_support-court-missing` / `-company-blocked` / `-minor-over-limit` | 其余阻断 | 见枚举 | 人工核对 |
| `child_support-min` / `child_support-laptop` / `child_support-dpi150` | 视口与 DPI 变体 | 视口变体 | `O` |

## 11. 劳务合同页（`LaborServiceClaimPage`，第 3 步）

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `labor_service-initial` | 五组三态全“未确认”，带第一道确认提示 | 进入页面 | `O:def` |
| `labor_service-blocked-labor` | 属用人单位劳动关系的阻断 | `not_labor_no.setChecked(True)` | `O` |
| `labor_service-partial-paid-valid` | 部分付款：明细 2 行 + 合计提示 | `partial_yes` + `add_payment_row()` | `O` |
| `labor_service-interest-agreed` | 约定利率：出现起算日与年利率 | `ls_interest_mode_combo` 选 `agreed_rate` | `O` |
| `labor_service-ready` | 全部填齐 | `helpers.fill_case_facts()` | `O:def` + `N` |
| `labor_service-required-missing` / `-company-blocked` / `-partial-paid-empty` | 其余分支 | 见枚举 | 人工核对 |
| `labor_service-min` | 最小窗口 | 视口变体 | `O` |

## 12. 证据页（`EvidencePage`，第 4 步）

案由说明及编辑提示下方为证据操作栏，可添加本人证据、删除、移动、查看全文，也可确认选中／全部待确认材料或撤销确认。确认列入需要用户明确选择本人确有且愿意列入；确认对话框默认取消。符合条件时展示关联候选。行标题显示序号和是否列入，摘要按实际确认非空、待确认和空白计数。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `evidence-suggested` | 默认建议显示待确认及底色 | 进入页面 | `O` + `N` |
| `evidence-selection-confirmed` | 仅第一行已确认，选中第三行，第二行仍待确认 | 选中第一行并点击“确认选中列入”，明确确认后再选第三行 | `O` + `N` |
| `evidence-mixed` | 全部确认后添加手工行 | 明确确认 `confirm_all_suggestions()` 后 `add_row()` | `O` |
| `evidence-all-confirmed` | 全部确认后摘要变化 | 明确确认 `confirm_all_suggestions()` | `O` |
| `evidence-empty-cleared` | 清空后的空表提示 | `clear_all_rows()` | `O` |
| `evidence-row-selected` | 选中中间行：删除 / 上移 / 下移可用性 | `table.selectRow(i)` | `O` |
| `evidence-linked` | 律师费快捷填写后的关联证据候选区 | `refresh_linked_candidates("loan")` | `O` |
| `evidence-scroll` | 12 行以上出现表内滚动 | `add_row()` ×N | `O` |
| `evidence-min` | 最小窗口 | 视口变体 | `O` |
| `evidence-row-editing` | 单元格编辑态 | 双击单元格 | 人工核对（需真实编辑器） |
| `evidence-*-dialog` | 上限 / 删除确认 / 关联提示弹窗 | 见 §14 | 删除确认弹窗及其他提示 |

## 13. 核对与导出页（`ExportPage`，第 5 步）

固定区显示必需问题与人工核对摘要。左栏依次显示生成前核对、文书卡片、可选财产保全、费用参考、保存位置和最近一次成功生成的文件（明确是否属于当前填写）；右栏显示当前文书近似预览，可通过卡片或标签切换并放大查看。阻止状态不直接生成，普通提醒不阻止原有合规路径。 技术输入边界核对使用相同的草稿长度/容量契约及实际模型日期、金额与 Word 字符检查；超限、不可解析等状态给出明确字段或对应页面的纠正位置，保留原文，不自动截断或替换。若该输入当前隐藏，仍保留历史分支状态，需切回相应填写选项后核对。

| 状态 ID | 说明 | 到达方式 | 核对方式 |
|---|---|---|---|
| `export-default` | 借贷三份文书卡片及主文书预览 | 走到第 5 步 | `O` + `N` |
| `export-review` | 阻止生成的项目优先显示，主按钮指引处理；人工核对项允许继续生成 | 物业费自填金额偏离估算，保留待确认建议并清空保全对象 | `O:def/min/d150` + `N` |
| `export-private-names` | 保存位置下显示命名选项及正文隐私提示 | 勾选省略当事人名称 | `O:def/min/d150` + `N` |
| `export-evidence-preview` | 证据顺序和证明目的 | 新增两条后点击证据标签 | `O` + `N` |
| `export-address-preview` | 多人及企业的送达信息 | 点击送达地址确认书卡片 | `O` + `N` |
| `export-arbitration` | 劳动未申请仲裁：仲裁申请书卡片组，送达卡隐藏，保全复选框禁用 | 劳动 `not_applied` 可生成态 | `O` |
| `export-evidence-empty-hint` | 无可导出证据的提示 | 证据页清空 | `O` |
| `export-fee-custom-valid` | 自定义标的额试算结果 | `court_fee_custom_input.setText("500000")` | `O` |
| `export-fee-custom-invalid` | 非法金额提示 | 填 `abc` | `O` |
| `export-fee-divorce` | 离婚案件按件收费文案 | 离婚案由走到导出页 | `O` |
| `export-fee-uncomputed` | 无可测标的额文案 | 物业未填总额 | 人工核对 |
| `export-preservation-on-incomplete` | 勾选保全但未配置：红色“待完善” | `preservation_checkbox.setChecked(True)` | `O` |
| `export-preservation-ready` | 保全配置完成：绿色就绪 + 第 4 张卡片 + 保全 tab | `set_preservation_data({...})` | `O` |
| `export-preservation-tab-unavailable` | 切到保全 tab：预览区“暂不可用” | `_switch_preview_tab("preservation")` | `O` |
| `export-preservation-arbitration-blocked` | 仲裁前仍有旧保全勾选时允许取消，取消后禁用 | 切到仲裁前并模拟原有选择 | `O` |
| `export-preservation-preview` | 预览已选对象的保全申请书 | 完成配置后点击保全标签 | `O:def/min/d150` |
| `export-result-success` | 显示确由本次填写实际生成的文件，打开文件夹按钮可见 | 在隔离目录实际导出 | `O` + `N` |
| `export-long-path` | 连续英文与特殊字符路径换行显示 | 滚动至保存位置 | `O:def/min/d150` |
| `export-preview-error` | 建模失败时的灰色提示 | 异常路径 | 人工核对 |
| `export-min` / `export-max` / `export-dpi150` | 视口与 DPI 变体 | 视口变体 | `O` |
| `export-preview-dialog` / `export-preservation-config-dialog` / `export-preservation-preview-dialog` | 弹窗 | 见 §14 | `O` |
| `export-finish-*` | 生成成功 / 失败弹窗 | 见 §14 | 成功、失败 |

## 14. 弹窗与浮层

| 状态 ID | 类型 | 触发 | 标题 | 正文与交互 | 核对方式 |
|---|---|---|---|---|---|
| `dialog-exit-confirm` | 确认（取消为默认 / Esc） | 关闭已填写的窗口 / 底部「退出」 | 退出确认 | 4 行 | `O` |
| `dialog-draft-save-confirm` | 确认（“保存”为默认） | 保存草稿 | （SAVE_TITLE） | 8 行长文 | `O` |
| `dialog-draft-overwrite` | 确认 | 覆盖同名草稿 | 覆盖草稿 | 含路径 | `O` |
| `dialog-replace-session` | 确认 | 打开草稿替换当前内容 | 替换当前内容 | 5 行 | `O` |
| `dialog-demo-overwrite` | 确认 | 演示覆盖 | 覆盖确认 | 1 行 | 人工核对 |
| `dialog-info-short` | 通知（确定） | 关联证据未勾选 | 提示 | 1 行 | `O` |
| `dialog-warning-long` | 警告（确定） | 导出被拦：“{长原因}\n本次未导出任何文件。” | 尚不能生成起诉状 | 长段落 | `O` + `N` |
| `dialog-export-success` | 通知 | 生成成功 | 生成成功 | 含文件夹路径 | `O` + `N` |
| `dialog-export-failed` | 错误（确定） | 目标路径不可写 | 生成失败 | 操作建议，隐藏原始异常 | `O` |
| `dialog-party-delete-confirm` | 默认取消 | 删除被告 | 删除当事人 | 说明关联影响 | `O` + `N` |
| `dialog-agent-delete-confirm` | 默认取消 | 清空已填代理人 | 移除代理人 | 清空说明 | `O` + `N` |
| `dialog-evidence-delete-confirm` | 确认（“确认删除”） | 删除有内容的证据行 | 确认删除 | 1 行 | `O` |
| `dialog-profile-empty` | 自定义对话框（3 个页签） | 顶部“常用档案” | 常用信息档案（本机加密） | 长隐私横幅 | `O` + `N`，三个页签分别截图 |
| `dialog-profile-filled` | 同上，列表有数据 + 选中详情 | 内存构造档案库 | 同上 | — | `O` |
| `dialog-profile-status` | 同上，保存成功 / 失败横幅 | `_set_status()` | 同上 | — | 人工核对 |
| 替换已有当事人 | 确认 | 用不同档案覆盖已有卡片 | 替换当事人 | 取消保留原关联，确认移除旧卡片关联 | 人工核对 |
| `dialog-profile-delete-confirm` | 确认 | 删除选中 | 删除常用档案 | 1 行 | 人工核对 |
| `dialog-profile-delete-all` | 确认 + 说明文字 | 删除全部档案 | 删除全部常用档案 | 含 informative | `O` |
| `dialog-help` | 只读浏览器 + 关闭 | 使用说明 / F1 | 使用说明 | 长 HTML | `O` + `N` |
| `dialog-facts-examples` | 左列表右只读文本 | 范例参考 | 事实与理由范例参考 | 长 | `O` |
| `dialog-preview-complaint` | 只读浏览器 + 关闭 | 预览起诉状 | 民事起诉状预览 | 长 HTML | `O` + `N` |
| `dialog-lawyer-fee` | 表单对话框 | 快捷填写：律师费 | 律师费快捷填写（试点） | — | `O` |
| `dialog-lawyer-fee-multi` | 同上（多被告下拉 + 提示） | 多被告时打开 | 同上 | — | `O` |
| `dialog-lawyer-fee-error` | 同上，表单错误态 | 直接点“填入请求” | 同上 | — | `O` |
| `dialog-visitation` | 表单对话框 | 快捷填写：探望安排 | 填写探望安排 | — | `O` |
| `dialog-visitation-issue` | 同上，未填即提交 | 同上 | 同上 | — | `O` |
| `dialog-preservation-config` | 长表单滚动对话框 | 配置保全信息… | 配置《诉讼中财产保全申请书》 | 6 个分区 | `O` + `N` |
| `dialog-preservation-config-specific` | 同上，具体线索模式 + 行 | 选“提供具体财产线索” | 同上 | — | `O` |
| `dialog-preservation-config-network` | 保全配置 | 网络查控模式 | 同上 | 原因输入区 | `O` |
| `dialog-preservation-manual-claim` | 保全配置 | 只有手填金钱诉请 | 同上 | 确认范围及有效期 | `O:def/min/d150` |
| `dialog-preservation-long-respondent` | 保全配置 | 长单位名称含 `&` | 同上 | 完整名称换行 | `O:def/min/d150` |
| `dialog-preservation-clue-delete-confirm` | 默认取消 | 删除已填财产线索 | 删除财产线索 | 删除确认 | `O` |
| `popup-calendar` | Popup 日历 | 日期框尾部图标 | — | — | `O` |
| `popup-combo` | 下拉展开列表 | `showPopup()` | — | 长选项 | `O` |
| `toast-draft-saved` / `toast-draft-opened` | 非模态 toast | 保存 / 打开草稿 | — | 含长路径 | 见 §0 |
| 文件对话框（保存 / 打开草稿、选择目录） | 原生窗口 | — | — | — | 人工核对 |
| 工具提示（QToolTip） | 原生浮层 | — | — | — | 人工核对 |

## 15. 视口与 DPI

以下尺寸为逻辑像素，与[截图工具](../tools/ui_capture.py)的 `VIEWPORTS` 和 `VARIANTS` 对应。

| 缩写 | 截图变体 | 窗口尺寸 | 缩放 |
|---|---|---|---|
| `O:def` | `default` | 1180×800 | 100% |
| `O:min` | `min` | 960×620 | 100% |
| `O:lap` | `laptop` | 1180×655 | 100% |
| `O:max` | `max` | 1920×1040 | 100% |
| `O:d150` | `dpi150` | 1177×620 | 模拟 150% |
| `N` | `native` | 1180×800 | 系统设置 |
| `N:min` | `native-min` | 960×620 | 系统设置 |

## 16. 交互核对要点

- **表单反馈**。姓名等阻断项与可继续操作的提醒应能区分。核对借贷页本金和法院缺失时的提示与焦点，检查物业页初始计算说明及日期倒置提示。
- **条件字段**。切换买卖、租赁角色及诉求时核对必填标记、字段可见性和空分组。填写或清空离婚页子女信息时检查姓名标记。切换劳动程序及补偿选项时检查两列表单的对齐和留白。
- **表格与预览**。检查借贷明细表的可见高度。证据行要能通过文字区分待确认、已确认和空白。切换案由后，在重新进入证据页之前核对草稿和导出预览中的证据归属。
- **导出操作**。切换至仲裁前状态时，如保全选项仍处于勾选状态，应允许取消。取消后检查该选项是否禁用，并核对文书列表。
- **核对与返回**。用 Tab 定位核对按钮，分别用空格和回车激活，确认焦点落到待处理字段且没有触发导出。修改后按“下一步”返回，核对原有输入与剩余提醒。
- **弹窗和键盘**。检查标签标点、内容边距、关闭按钮、默认按钮及焦点的可见性。破坏性操作应默认取消，按 Esc 后原有数据应保留。

## 17. 截图覆盖边界

- `QWidget.grab()` 仅捕获客户区。标题栏、系统阴影、真实最大化状态和原生弹窗边框需要在桌面检查。
- 工具提示、原生文件对话框、单元格编辑和分栏拖拽需要人工核对。
- 离屏缩放用于检查布局。真实高 DPI 显示效果、多显示器切换和不同系统缩放比例需要在对应设备上验证。
