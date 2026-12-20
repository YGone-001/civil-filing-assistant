# 界面状态清单（UI State Inventory）

本文件是“民事立案文书助手”PySide6 界面**状态空间**的完整清单，也是界面迭代（捕获 → 审查 → 修复 → 复验）的截图依据。规则：**清单没有列出的状态不算已验证；清单里标“未验证”的状态不得在汇报中写成已完成。**

- 状态 ID 与截图脚本 `tools/ui_states.py` 中的注册名一一对应；证据存放在 `artifacts/round-{n}/`，每张图的 DPI、窗口尺寸、截取方式见同目录 `manifest.json`。
- 所有截图只使用**虚构示例数据**（`tests/helpers.py` 的“原告甲（测试）”“示例证件号-…”等），主目录被重定向到虚构路径 `C:\Users\示例用户`，不读写真实偏好、草稿或常用档案。
- 维护：新增页面、控件、条件分支或弹窗时同步增补本清单；每轮截图后更新“验证”列。
- 最近复验（round-2，HEAD `be55dc5`）：离屏 `default` / `min` / `laptop` / `max` / `dpi150` 五个变体全部成功（合计 243 条记录，0 failures）。下方“验证”列的 `✅ R2` 表示该状态 ID 已出现在 round-2 的成功 manifest 中；`native` 本轮未完成，详见 §15。

## 标记约定

| 标记 | 含义 |
|---|---|
| ✅ | 已按所述环境实际截图，可供审查 |
| ⬜ | 可到达，但尚未截图 |
| ✕ | 不可到达 / 仅内部态 / 原生窗口（文件对话框等），不由工具截图 |
| 环境 | `O` = 离屏渲染（DPR 1.0，FreeType 字体引擎）；`N` = 原生平台隐藏窗口（本机真实 DPI，Windows 字体引擎） |
| 视口 | `def` 1180×800 · `min` 960×620 · `lap` 1180×655（1366×768 屏默认） · `max` 1920×1040 · `d150` 1177×620@150%（1080p 屏 150% 缩放下的实际默认） · `d125` 1180×741@125% |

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

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `window-size-default` | 1920×1080@100% 屏的默认窗口 | 启动后 `resize(1180,800)` | R1 `O:def` + `N` | ⬜ |
| `window-size-laptop` | 1366×768 屏默认窗口 | `resize(1180,655)` | R1 `O:lap` | ⬜ |
| `window-size-min` | 最小窗口 | `resize(960,620)` | R1 `O:min` + `N:min` | ⬜ |
| `window-size-max` | 最大化（1920×1040 可用区） | `resize(1920,1040)` | R1 `O:max` | ⬜ |
| `dpi-125` / `dpi-150` | 高 DPI 渲染 | `QT_SCALE_FACTOR` / 本机 125% | R1 `O:d150` + `N`（本机即 125%） | ⬜ |
| `toast-draft-saved` | 保存草稿后的非模态提示（含长路径） | `toast.show_toast(wizard, "草稿已保存", …)` | R1 | ✅ R2 |
| `toast-draft-opened` | 打开草稿后的提示 | 同上 | R1 | ✅ R2 |
| `window-draft-title` | 窗口标题带草稿文件名 | `set_active_draft_path()`（原生标题栏，不在 `grab()` 内） | ✕ 仅记录文案 | ⬜ |
| `step-strip-states` | 步骤芯片 todo / current / done / done+hover / 焦点 | 各页 + 合成悬停 | R1 序列图 | ✅ R2 |
| `nav-button-states` | 上一步 / 下一步 / 生成 的 normal·hover·pressed·focus·disabled | 合成鼠标事件 | R1 序列图 | ⬜ |
| `toolbar-button-states` | 草稿操作栏 4 个透明按钮的 normal·hover·focus | 同上 | R1 序列图 | ✅ R2 |
| `focus-walk-party` / `focus-walk-loan` / `focus-walk-export` | Tab 遍历序列 + 焦点顺序文本记录 | 连续 `Key_Tab` | R1 序列图 | ✅ R2 |

## 1. 欢迎页（`WelcomePage`，落地页，无步骤条）

版面（滚动区内）：引导语 → CTA（开始填写案件 / 打开已有草稿） → 流程提示 → “常见案由直达” 4×2 → 能力提示 → “配套生成文书” 2×2 文书卡 → 隐私信任条 → （演示模式）徽标 + 测试数据按钮。

欢迎页隐藏底部导航的“下一步”，CTA 行中的「开始填写案件」是唯一的主操作；进入案由选择页后恢复底部“下一步”。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `welcome-default` | 默认首屏 | 启动 | R1 `O:def` + `N` | ✅ R2 |
| `welcome-min` / `welcome-laptop` / `welcome-max` | 窄/矮/最大化下的首屏 | 视口变体 | R1 | ⬜ |
| `welcome-dpi150` | 150% 缩放 | 视口变体 | R1 | ⬜ |
| `welcome-demo` | 演示模式（徽标 + “一键填写测试数据”） | `LawsuitWizard(demo_mode=True)` | R1 | ✅ R2 |
| `welcome-chip-states` | 案由直达按钮 normal·hover·focus | 合成事件 | R1 序列图 | ✅ R2 |
| `welcome-cta-states` | 主 CTA normal·hover·pressed·focus | 合成事件 | R1 序列图 | ✅ R2 |
| `welcome-demo-overwrite-confirm` | 演示覆盖确认弹窗 | 见 §14 | R1（弹窗） | ⬜ |
| `welcome-demo-filled` | 测试数据填入后的“提示”弹窗 | `fill_template_data()` | ⬜ 后续 | ⬜ |

## 2. 案由选择页（`CaseSelectionPage`，第 1 步）

版面：引导语 → 3 个分组 × 2 列卡片（隐藏的 `case_combo` 持有真值）→ 滚动区外底部的劳动程序风险提示（仅劳动案由）。**没有“未选择”态**，默认即选中民间借贷。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `case-default-loan` | 默认（民间借贷选中） | `wizard.next()` | R1 `O:def` + `N` | ✅ R2 |
| `case-selected-labor` | 选劳动报酬：底部出现长风险提示 | `_select_case_by_key("labor")` | R1 | ✅ R2 |
| `case-selected-contract` | 选买卖合同（角标“出卖人 / 买受人”） | `_select_case_by_key("contract")` | R1 | ✅ R2 |
| `case-selected-child_support` | 选抚养费（角标“1–5名子女 · 3份文书”） | `_select_case_by_key("child_support")` | R1 | ✅ R2 |
| `case-selected-{其余 5 项}` | property / divorce / rental / labor_service / loan 逐一选中态 | 同上 | ⬜ 后续（外观同构） | ⬜ |
| `case-card-states` | 案由卡 normal·hover·focus·选中·选中+焦点 | 合成事件 | R1 序列图 | ✅ R2 |
| `case-min` / `case-max` / `case-dpi150` | 视口与 DPI 变体 | 视口变体 | R1 | ⬜ |
| `case-context-label` | 步骤条右侧案由标签 | 任一案由选中后各页可见 | R1（随各页） | ⬜ |

## 3. 当事人页（`PartyPage`，第 2 步）

版面：固定在滚动区外的校验消息 → 滚动区内：原告标题行 + “从常用档案填入…” → 原告卡 → 添加原告 → 被告同构 → 第三人（可选）→ 代理人（可选，折叠）。卡片内：分段切换（自然人 / 单位企业）+ 收起 + 删除 → 4 列网格（姓名*｜证件号码｜住址｜电话｜性别｜出生日期｜民族｜职业｜其他民族｜统一社会信用代码｜法定代表人｜送达地址来源）→ “展开补充信息（选填）” → 补充区 → 物业案由的被告住址提示。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `party-initial-untouched` | 首次进入：空白卡片，无错误，“下一步”禁用 | 进入页面 | R1 `O:def` + `N` | ✅ R2 |
| `party-ready` | 两张卡已填 | `helpers.set_parties()` | R1 | ✅ R2 |
| `party-touched-missing-names` | 失焦后出现“…姓名/名称不能为空。” | `_on_field_edited()` | R1 | ✅ R2 |
| `party-blocked-next-focus` | 点下一步被拦，焦点落到首个空姓名卡 | `wizard.next()`（含多余空卡） | R1 | ✅ R2 |
| `party-advisory-phone` | 仅提示类消息（“仅提示，不阻止生成”） | `phone` 填 `123` 后失焦 | R1 | ✅ R2 |
| `party-advisory-birth` / `-credit-code` / `-ethnicity-other` | 其余三类仅提示 | 见枚举 | ⬜ 后续 | ⬜ |
| `party-no-plaintiff` / `party-no-defendant` | 某侧无卡：“请至少填写一名…” | `remove_party_ui()` | ⬜ 后续 | ⬜ |
| `party-plaintiff-company` | 原告为单位（信用代码 / 法定代表人行，性别等收起） | `is_company.setChecked(True)` | R1 | ✅ R2 |
| `party-defendant-company` | 被告为单位 | 同上 | R1 | ✅ R2 |
| `party-multi` | 2 原告 + 3 被告（含 1 单位）+ 第三人 | `add_party_ui()` | R1 + `O:min` + `N` | ✅ R2 |
| `party-card-collapsed` | 折叠卡片（摘要含姓名·类型·电话） | `_toggle_party_collapse(card)` | R1 | ✅ R2 |
| `party-card-collapsed-empty-name` | 空卡折叠（摘要“（未填写姓名/名称）”） | 同上 | ⬜ 后续 | ⬜ |
| `party-optional-expanded` | 展开自然人补充信息（4 字段） | `_set_optional_expanded(card, True)` | R1 | ✅ R2 |
| `party-optional-expanded-company` | 展开单位补充信息（2 字段） | 先切单位再展开 | R1 | ✅ R2 |
| `party-ethnicity-other` | 民族选“其他”出现说明行 | `ethnicity.setCurrentText("其他")` | R1 | ✅ R2 |
| `party-agent-open` | 代理人区展开并填写 | `_toggle_agent_section()` / `set_agent_data()` | R1 | ✅ R2 |
| `party-property-addr-hint` | 物业案由被告卡底部的送达地址提示 | 案由 = property | R1 | ✅ R2 |
| `party-long-values` | 超长姓名 / 住址 / 标签不截断 | 填入虚构长文本 | R1 + `O:min` | ✅ R2 |
| `party-segment-states` | 分段按钮 active / inactive / hover | 合成事件 | R1 序列图 | ⬜ |
| `party-profiles-*` | 三种档案弹窗 | 见 §14 | R1（弹窗） | ⬜ |
| `party-birth-calendar-open` | 日历弹层 | 见 §14 | R1 | ⬜ |
| `party-laptop` / `party-dpi150` | 视口与 DPI 变体 | 视口变体 | R1 | ⬜ |
| `party-source-*` / `party-gender-*` | 送达地址来源、性别下拉各取值 | 下拉切换 | ⬜ 后续（普通下拉） | ⬜ |
| `party-revisited` / `party-renumbered` / `party-agent-cleared` | 返回保留、重编号、关闭代理人清空 | 见枚举 | ⬜ 后续 | ⬜ |

## 4. 民间借贷页（`LoanClaimPage`，第 3 步）

版面（全部在滚动区内）：一、借款基本事实 → 二、借款金额与利息 → 三、保证人信息（如有） → 四、催款情况 → 补充内容（选填） → 五、建议管辖法院。两列表单；出借明细与还款明细面板各占左半列。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `loan-default` | 初次进入：单笔出借，还款未确认提示可见 | 进入页面 | R1 `O:def` + `N` | ✅ R2 |
| `loan-single-complete` | 单笔从未还款，全部填齐，无提示 | `helpers.fill_case_facts()` | R1 | ✅ R2 |
| `loan-multi-empty` | 多笔分次出借但无记录 | `set_disbursement_mode("multiple")` | R1 | ✅ R2 |
| `loan-multi-ready` | 多笔且 ≥2 条有效记录，“按明细合计填入本金”可用 | `set_disbursement_rows([...])` | R1 | ✅ R2 |
| `loan-multi-principal-mismatch` | 本金与明细合计不一致提示 | 同上 + `principal` 填不一致值 | R1 | ✅ R2 |
| `loan-multi-applied` / `-with-rate` / `-with-repayment` | 应用合计 / 含利率 / 含还款的多重提示 | 见枚举 | ⬜ 后续 | ⬜ |
| `loan-repayment-yes-empty` | 选“已还款”但无记录 | `repayment_yes.setChecked(True)` | R1 | ✅ R2 |
| `loan-repayment-valid` | 还款明细 2 行 + 剩余本金 | `set_repayment_rows()` | R1 | ✅ R2 |
| `loan-repayment-rows-error` / `-remaining-missing` / `-over-principal` | 还款分支的错误提示 | 见枚举 | ⬜ 后续 | ⬜ |
| `loan-guarantor-present-unmarked` | 有保证人但未标记任何被告 | `set_guarantor_mode("present")` | R1 | ✅ R2 |
| `loan-guarantor-marked-unconfigured` | 已标记但未选保证方式 / 期间 | `is_guarantor.setChecked(True)` | R1 | ✅ R2 |
| `loan-guarantor-general` | 一般保证配置完成 + 先诉抗辩权提示 | 见枚举 | R1 + `O:lap` | ✅ R2 |
| `loan-guarantor-all-joint` / `-unagreed` / `-period-text-missing` | 其余保证人分支 | 见枚举 | ⬜ 后续 | ⬜ |
| `loan-rate-valid` | 填利率后的利率提示 | `rate.setText("14.6")` | R1 | ✅ R2 |
| `loan-demand-mismatch` | 催款时间 / 方式只填其一 | `demand_date.setText(...)` | R1 | ✅ R2 |
| `loan-single-principal-zero` | 本金为 0：无行内提示、仅下一步置灰 | `principal.setText("0")` | ⬜ 后续 | ⬜ |
| `loan-min` / `loan-laptop` / `loan-dpi150` | 视口与 DPI 变体 | 视口变体 | R1 | ⬜ |
| `loan-facts-examples-dialog` / `loan-lawyer-fee-dialog` / `loan-calendar-popup` | 弹窗 | 见 §14 | R1 | ⬜ |
| `loan-validate-next-focus` | 点下一步被拦后的焦点与提示位置 | `wizard.next()` | R1（并入 `loan-multi-empty`） | ⬜ |

## 5. 买卖合同页（`ContractClaimPage`，第 3 步）

版面：一、原告身份与合同基本事实 → 根级阻断提示 → 二、履行与签收（出卖人） → 三、尚欠货款与违约金（出卖人）；买受人形态为 二、标的物范围与违约事实 → 三、买受人诉讼请求与金额核对 → 买受人维权核对提示（折叠）→ 补充内容 → 四、建议管辖法院。**两组“二/三”同时只显示一组**。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `contract-default` | 角色未选：显示卖方版面 + 阻断提示 | 进入页面 | R1 `O:def` | ✅ R2 |
| `contract-seller-default` | 出卖人，全部未确认 | `set_contract_role("seller")` | R1 | ✅ R2 |
| `contract-seller-complete` | 出卖人全部填齐 | `helpers.fill_case_facts()` | R1 `O:def` + `N` | ✅ R2 |
| `contract-seller-conflict` | 未交货 + 已签收冲突提示 | `del_no` + `sign_yes` | R1 | ✅ R2 |
| `contract-seller-delivered-no-date` | 已交货但缺日期 | `del_yes.setChecked(True)` | R1 | ✅ R2 |
| `contract-penalty-calc-daily` | 辅助计算后的结果回填与提示 | `calc_penalty_daily_5_per_10k()` | R1 | ✅ R2 |
| `contract-buyer-default` | 买受人，其余未选 | `set_contract_role("buyer")` | R1 `O:def` + `N` | ✅ R2 |
| `contract-buyer-realestate-blocked` | 选房屋 / 不动产的阻断长提示 | `buyer_subject_combo` 选 `real_estate` | R1 + `O:min` | ✅ R2 |
| `contract-buyer-quality` | 质量瑕疵：出现质量异议三态与日期行 | 见枚举 | R1 | ✅ R2 |
| `contract-buyer-claims-termination-notified` | 勾选解除 + 已发通知：出现日期行 | 见枚举 | R1 | ✅ R2 |
| `contract-buyer-claims-exclusive` | 交货 + 解除互斥阻断 | 同勾 `delivery` 与 `termination` | R1 | ✅ R2 |
| `contract-buyer-reference-expanded` | 展开买受人核对提示 | `buyer_reference_toggle.setChecked(True)` | R1 + `O:lap` | ✅ R2 |
| `contract-buyer-complete` | 买受人全部填齐（常驻提醒可见） | 见 `tests/test_v15_contract_buyer_a4.py` | R1 | ✅ R2 |
| `contract-buyer-claims-refund` / `-penalty` / `-none` | 只勾部分诉求（半行留白） | 见枚举 | ⬜ 后续 | ⬜ |
| `contract-penalty-*` | 违约金框错误 / 计算失败弹窗 | 见 §14 | ⬜ 后续 | ⬜ |
| `contract-min-buyer` / `contract-dpi150` | 视口与 DPI 变体 | 视口变体 | R1 | ⬜ |
| `contract-lawyer-fee-dialog` / `contract-facts-examples-dialog` | 弹窗 | 见 §14 | R1 | ⬜ |

## 6. 物业服务合同页（`PropertyClaimPage`，第 3 步）

版面：一、物业与计费情况 → 二、违约金与催缴 → 三、金额核对（系统计算） → 补充内容 → 四、建议管辖法院。无行级条件显隐。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `property-default` | 初次进入：“尚无法计算”提示 | 进入页面 | R1 `O:def` | ✅ R2 |
| `property-calculated` | 四项有效：月数与总本金 | `helpers.fill_case_facts()` | R1 | ✅ R2 |
| `property-user-total-mismatch` | 自填总额与系统计算差异提示 | `total_input.setText("7000")` | R1 | ✅ R2 |
| `property-complete` | 全部填齐 | 同上 + 法院 | R1 `O:def` + `N` | ⬜ |
| `property-demo-mode` | 演示模式徽标与按钮 | `set_demo_mode(True)` | R1 | ✅ R2 |
| `property-calc-period-invalid` / `-reversed` / `property-user-total-malformed` | 计算异常分支 | 见枚举 | ⬜ 后续 | ⬜ |
| `property-min` | 最小窗口 | 视口变体 | R1 | ⬜ |

## 7. 劳动报酬页（`LaborClaimPage`，第 3 步）

版面：常显“仲裁前置程序提示” → 一、仲裁程序状态（行随 9 种程序状态塌缩）→ 员工侧参考提示面板（条件显示，含 2 个折叠按钮）→ 二、劳动关系基本事实 → 三、欠薪与加班 → 四、合同与社保 → 五、解除／终止补偿赔偿与年休假 → 补充内容 → 六、建议管辖法院。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `labor-procedure-unselected` | 初次进入即带阻断提示 | 进入页面 | R1 `O:def` + `N` | ✅ R2 |
| `labor-not-applied-role-unconfirmed` | 尚未申请仲裁 + 身份未选 | `procedure_combo` 选 `not_applied` | R1 | ✅ R2 |
| `labor-not-applied-employer-blocked` | 用人单位身份阻断长提示 | `_role_buttons["employer"].setChecked(True)` | R1 + `O:min` | ✅ R2 |
| `labor-not-applied-eligible` | 仲裁申请书阶段可生成 | 身份 = employee + 仲裁委 | R1 | ✅ R2 |
| `labor-not-accepted-refusal-unselected` | 不予受理、理由未选 | 选 `not_accepted` | R1 | ✅ R2 |
| `labor-not-accepted-no-jurisdiction-blocked` | 以无管辖权为由：阻断 | `_refusal_buttons[GROUND_NO_JURISDICTION]` | R1 | ✅ R2 |
| `labor-acceptance-overdue-delay-unconfirmed` | 逾期未受理：迟延三态行 | 选 `acceptance_overdue` | R1 | ✅ R2 |
| `labor-non-final-award-complete` | 非终局裁决，员工方全部填齐 | `helpers.fill_case_facts()` | R1 `O:def` + `N` | ✅ R2 |
| `labor-final-award-employer-blocked` | 终局裁决 + 用人单位：撤销裁决指引 | 见枚举 | R1 | ✅ R2 |
| `labor-mediation-effective-blocked` | 调解书生效阻断 | 选 `mediation_effective` | ⬜ 后续 | ⬜ |
| `labor-no-contract-yes` | 未签合同：二倍工资两行 + 长说明 | `no_contract_yes.setChecked(True)` | R1 + `O:lap` | ✅ R2 |
| `labor-termination-n` | 主张 N：法定情形 + 经过 + 基数 + 公式提示 | 见枚举 | R1 | ✅ R2 |
| `labor-annual-leave-yes` | 未休年休假：天数 + 公式提示 | `annual_leave_yes.setChecked(True)` | R1 | ✅ R2 |
| `labor-tips-expanded` | 展开举证核对清单 | `employee_evidence_tips_toggle.setChecked(True)` | R1 | ✅ R2 |
| `labor-company-plaintiff-blocked` / `labor-court-missing` / `labor-no-substantive-claim` | 其余阻断分支 | 见枚举 | ⬜ 后续 | ⬜ |
| `labor-min` / `labor-laptop` / `labor-dpi150` | 视口与 DPI 变体 | 视口变体 | R1 | ⬜ |
| `labor-combo-popup` | 程序状态下拉的展开列表（长选项） | `procedure_combo.showPopup()` | R1 | ✅ R2 |
| `labor-facts-examples-dialog` | 弹窗 | 见 §14 | R1（与 `dialog-facts-examples` 同构） | ⬜ |

## 8. 离婚页（`DivorceClaimPage`，第 3 步）

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `divorce-default` | 初次进入（无子女，无提示） | 进入页面 | R1 `O:def` | ✅ R2 |
| `divorce-child-without-name-blocked` | 填了子女其他字段但缺姓名 | `child_birthday.setText(...)` | R1 | ✅ R2 |
| `divorce-child-minor` | 未成年子女：出现“快捷填写：探望安排” | `helpers.fill_case_facts()` | R1 `O:def` + `N` | ✅ R2 |
| `divorce-ref-expanded` | 展开离婚专项请求提示 | `special_claims_ref_toggle.setChecked(True)` | R1 | ✅ R2 |
| `divorce-child-invalid-birthday` / `divorce-child-adult` | 无效 / 成年子女（按钮隐藏无提示） | 见枚举 | ⬜ 后续 | ⬜ |
| `divorce-min` | 最小窗口 | 视口变体 | R1 | ⬜ |
| `divorce-visitation-dialog` / `-with-custody` / `-issue` | 弹窗 | 见 §14 | R1 | ⬜ |

## 9. 租赁合同页（`RentalClaimPage`，第 3 步）

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `rental-role-unselected` | 初次进入即带阻断提示 | 进入页面 | R1 `O:def` | ✅ R2 |
| `rental-lessor-empty` | 出租人，其余未填 | `set_rental_role("lessor")` | R1 | ✅ R2 |
| `rental-lessor-complete` | 出租人全部填齐 | `helpers.fill_case_facts()` | R1 `O:def` + `N` | ✅ R2 |
| `rental-lessor-status-terminated` | 已解除：出现解除日期行 | `lease_status_combo` 选 `terminated` | R1 | ✅ R2 |
| `rental-lessee-default` | 承租人：诉求复选全未勾 | `set_rental_role("lessee")` | R1 | ✅ R2 |
| `rental-lessee-complete` | 承租人退押金路径填齐 | 见枚举 | R1 | ✅ R2 |
| `rental-lessee-claims-termination-only` | 仅勾解除：第三节为空壳 | `set_lessee_claims(["termination"])` | R1 | ✅ R2 |
| `rental-lessee-claims-delivery-conflict` | 交货 + 退押金互斥阻断 | `set_lessee_claims([...])` | R1 | ✅ R2 |
| `rental-multi-defendant` | 多被告义务行 | 当事人页 ≥2 具名被告 | R1 + `O:min` | ✅ R2 |
| `rental-ref-expanded-lessee` | 展开承租人核对提示 | `special_claims_ref_toggle.setChecked(True)` | R1 + `O:lap` | ✅ R2 |
| `rental-lessee-term-*` / `rental-lessee-delivered-*` / `rental-lessee-deposit-*` | 承租人其余条件行 | 见枚举 | ⬜ 后续 | ⬜ |
| `rental-obligation-total-*` | 多被告合计三种文案 | 见枚举 | ⬜ 后续 | ⬜ |
| `rental-min-lessee` / `rental-laptop` | 视口变体 | 视口变体 | R1 | ⬜ |

## 10. 抚养费页（`ChildSupportClaimPage`，第 3 步）

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `child_support-initial` | 初次进入：诉求与原告状态未选，长适用范围提示 | 进入页面 | R1 `O:def` + `N` | ✅ R2 |
| `child_support-capacity-unselected` | 选追索欠付后原告状态未选 | `set_claim_mode("arrears")` | R1 | ✅ R2 |
| `child_support-arrears-minor` | 未成年 + 法定代理人：追索路径全部填齐 | `helpers.fill_case_facts()` | R1 `O:def` + `N` | ✅ R2 |
| `child_support-payments-summed` | 实付明细 2 行 + 合计提示 | `add_payment_row()` ×2 | R1 | ✅ R2 |
| `child_support-adult-student` | 成年高中在读：两行三态，代理人区隐藏 | `set_plaintiff_capacity("adult_high_school")` | R1 | ✅ R2 |
| `child_support-adult-other-blocked` | 成年不在校：长阻断 | `set_plaintiff_capacity("adult_other")` | R1 | ✅ R2 |
| `child_support-enforcement-court-blocked` | 已有法院文书：引导强制执行的阻断 | `enforcement_basis_combo` | R1 + `O:min` | ✅ R2 |
| `child_support-increase` | 增加标准模式（标签改写、原标准依据出现） | `set_claim_mode("increase_standard")` | R1 | ✅ R2 |
| `child_support-increase-ready` | 增加标准全部填齐 | 见枚举 | R1 | ✅ R2 |
| `child_support-court-missing` / `-company-blocked` / `-minor-over-limit` | 其余阻断 | 见枚举 | ⬜ 后续 | ⬜ |
| `child_support-min` / `child_support-laptop` / `child_support-dpi150` | 视口与 DPI 变体 | 视口变体 | R1 | ⬜ |

## 11. 劳务合同页（`LaborServiceClaimPage`，第 3 步）

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `labor_service-initial` | 五组三态全“未确认”，带第一道确认提示 | 进入页面 | R1 `O:def` | ✅ R2 |
| `labor_service-blocked-labor` | 属用人单位劳动关系的阻断 | `not_labor_no.setChecked(True)` | R1 | ✅ R2 |
| `labor_service-partial-paid-valid` | 部分付款：明细 2 行 + 合计提示 | `partial_yes` + `add_payment_row()` | R1 | ✅ R2 |
| `labor_service-interest-agreed` | 约定利率：出现起算日与年利率 | `ls_interest_mode_combo` 选 `agreed_rate` | R1 | ✅ R2 |
| `labor_service-ready` | 全部填齐 | `helpers.fill_case_facts()` | R1 `O:def` + `N` | ✅ R2 |
| `labor_service-required-missing` / `-company-blocked` / `-partial-paid-empty` | 其余分支 | 见枚举 | ⬜ 后续 | ⬜ |
| `labor_service-min` | 最小窗口 | 视口变体 | R1 | ⬜ |

## 12. 证据页（`EvidencePage`，第 4 步）

版面：说明行（随案由改写）→ “双击任意单元格即可编辑”提示 → 建议证据说明 → 按钮行（添加证据 / 删除选中行 / 上移 / 下移 / 确认建议证据）→ 关联证据候选（条件显示）→ 两列表格 → 摘要行。不在滚动区内；表格高度随行数增长，上限 420。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `evidence-suggested` | 借贷案由默认建议行（带底色） | 进入页面 | R1 `O:def` + `N` | ✅ R2 |
| `evidence-mixed` | 部分确认 + 手工添加行 | `confirm_all_suggestions()` 后 `add_row()` | R1 | ✅ R2 |
| `evidence-all-confirmed` | 全部确认后摘要变化 | `confirm_all_suggestions()` | R1 | ✅ R2 |
| `evidence-empty-cleared` | 清空后的空表提示 | `clear_all_rows()` | R1 | ✅ R2 |
| `evidence-row-selected` | 选中中间行：删除 / 上移 / 下移可用性 | `table.selectRow(i)` | R1 | ✅ R2 |
| `evidence-linked` | 律师费快捷填写后的关联证据候选区 | `refresh_linked_candidates("loan")` | R1 | ✅ R2 |
| `evidence-scroll` | 12 行以上出现表内滚动 | `add_row()` ×N | R1 | ✅ R2 |
| `evidence-min` | 最小窗口 | 视口变体 | R1 | ⬜ |
| `evidence-row-editing` | 单元格编辑态 | 双击单元格 | ⬜ 后续（需真实编辑器） | ⬜ |
| `evidence-*-dialog` | 上限 / 删除确认 / 关联提示弹窗 | 见 §14 | R1（删除确认）+ 后续 | ⬜ |

## 13. 核对与导出页（`ExportPage`，第 5 步）

版面：左栏滚动（将生成的文书卡片 → 可选第 4 文书保全 → 诉讼费参考（只读） → 保存位置 → 本次生成结果）；右栏预览（tab 按钮条 + 说明 + A4 风格文书预览）。分栏初始 46:54，左最小宽 340、右最小宽 380。

| 状态 ID | 说明 | 到达方式 | 计划 | 验证 |
|---|---|---|---|---|
| `export-default` | 借贷填齐：三张卡片 + 诉讼费 + 实时预览有内容 | 走到第 5 步 | R1 `O:def` + `N` | ✅ R2 |
| `export-arbitration` | 劳动未申请仲裁：仲裁申请书卡片组，送达卡隐藏，保全复选框禁用 | 劳动 `not_applied` 可生成态 | R1 | ✅ R2 |
| `export-evidence-empty-hint` | 无可导出证据的提示 | 证据页清空 | R1 | ✅ R2 |
| `export-fee-custom-valid` | 自定义标的额试算结果 | `court_fee_custom_input.setText("500000")` | R1 | ✅ R2 |
| `export-fee-custom-invalid` | 非法金额提示 | 填 `abc` | R1 | ✅ R2 |
| `export-fee-divorce` | 离婚案件按件收费文案 | 离婚案由走到导出页 | R1 | ✅ R2 |
| `export-fee-uncomputed` | 无可测标的额文案 | 物业未填总额 | ⬜ 后续 | ⬜ |
| `export-preservation-on-incomplete` | 勾选保全但未配置：红色“待完善” | `preservation_checkbox.setChecked(True)` | R1 | ✅ R2 |
| `export-preservation-ready` | 保全配置完成：绿色就绪 + 第 4 张卡片 + 保全 tab | `set_preservation_data({...})` | R1 | ✅ R2 |
| `export-preservation-tab-unavailable` | 切到保全 tab：预览区“暂不可用” | `_switch_preview_tab("preservation")` | R1 | ✅ R2 |
| `export-preservation-arbitration-blocked` | 仲裁阶段勾选保全：黄色提示 + 复选框禁用 | 见枚举 | R1 | ✅ R2 |
| `export-result-success` | 导出成功后的“本次生成结果”面板 | `show_export_result()`（虚构路径） | R1 `O:def` + `N` | ✅ R2 |
| `export-preview-error` | 建模失败时的灰色提示 | 异常路径 | ⬜ 后续 | ⬜ |
| `export-min` / `export-max` / `export-dpi150` | 视口与 DPI 变体 | 视口变体 | R1 | ⬜ |
| `export-preview-dialog` / `export-preservation-config-dialog` / `export-preservation-preview-dialog` | 弹窗 | 见 §14 | R1 | ⬜ |
| `export-finish-*` | 生成成功 / 失败弹窗 | 见 §14 | R1（成功、失败） | ⬜ |

## 14. 弹窗与浮层

| 状态 ID | 类型 | 触发 | 标题 | 正文长度 | 计划 | 验证 |
|---|---|---|---|---|---|---|
| `dialog-exit-confirm` | 确认（取消为默认 / Esc） | 关闭已填写的窗口 / 底部「退出」 | 退出确认 | 4 行 | R1 | ✅ R2 |
| `dialog-draft-save-confirm` | 确认（“保存”为默认） | 保存草稿 | （SAVE_TITLE） | 8 行长文 | R1 | ✅ R2 |
| `dialog-draft-overwrite` | 确认 | 覆盖同名草稿 | 覆盖草稿 | 含路径 | R1 | ✅ R2 |
| `dialog-replace-session` | 确认 | 打开草稿替换当前内容 | 替换当前内容 | 5 行 | R1 | ✅ R2 |
| `dialog-demo-overwrite` | 确认 | 演示覆盖 | 覆盖确认 | 1 行 | ⬜ 后续 | ⬜ |
| `dialog-info-short` | 通知（确定） | 关联证据未勾选 | 提示 | 1 行 | R1 | ✅ R2 |
| `dialog-warning-long` | 警告（确定） | 导出被拦：“{长原因}\n本次未导出任何文件。” | 尚不能生成起诉状 | 长段落 | R1 `O` + `N` | ⬜ |
| `dialog-export-success` | 通知 | 生成成功 | 生成成功 | 含文件夹路径 | R1 `O` + `N` | ✅ R2 |
| `dialog-export-failed` | 错误（确定） | 生成失败 | 生成失败 | 含异常 | R1 | ✅ R2 |
| `dialog-evidence-delete-confirm` | 确认（“确认删除”） | 删除有内容的证据行 | 确认删除 | 1 行 | R1 | ✅ R2 |
| `dialog-profile-empty` | 自定义对话框（3 个页签） | 顶部“常用档案” | 常用信息档案（本机加密） | 长隐私横幅 | R1（三页签各 1 张）`O` + `N` | ✅ R2 |
| `dialog-profile-filled` | 同上，列表有数据 + 选中详情 | 内存构造档案库 | 同上 | — | R1 | ✅ R2 |
| `dialog-profile-status` | 同上，保存成功 / 失败横幅 | `_set_status()` | 同上 | — | ⬜ 后续 | ⬜ |
| `dialog-profile-delete-confirm` | 确认 | 删除选中 | 删除常用档案 | 1 行 | ⬜ 后续 | ⬜ |
| `dialog-profile-delete-all` | 确认 + 说明文字 | 删除全部档案 | 删除全部常用档案 | 含 informative | R1 | ✅ R2 |
| `dialog-help` | 只读浏览器 + 关闭 | 使用说明 / F1 | 使用说明 | 长 HTML | R1 `O` + `N` | ✅ R2 |
| `dialog-facts-examples` | 左列表右只读文本 | 范例参考 | 事实与理由范例参考 | 长 | R1 | ✅ R2 |
| `dialog-preview-complaint` | 只读浏览器 + 关闭 | 预览起诉状 | 民事起诉状预览 | 长 HTML | R1 `O` + `N` | ✅ R2 |
| `dialog-lawyer-fee` | 表单对话框 | 快捷填写：律师费 | 律师费快捷填写（试点） | — | R1 | ✅ R2 |
| `dialog-lawyer-fee-multi` | 同上（多被告下拉 + 提示） | 多被告时打开 | 同上 | — | R1 | ✅ R2 |
| `dialog-lawyer-fee-error` | 同上，表单错误态 | 直接点“填入请求” | 同上 | — | R1 | ✅ R2 |
| `dialog-visitation` | 表单对话框 | 快捷填写：探望安排 | 填写探望安排 | — | R1 | ✅ R2 |
| `dialog-visitation-issue` | 同上，未填即提交 | 同上 | 同上 | — | R1 | ✅ R2 |
| `dialog-preservation-config` | 长表单滚动对话框 | 配置保全信息… | 配置《诉讼中财产保全申请书》 | 6 个分区 | R1 `O` + `N` | ✅ R2 |
| `dialog-preservation-config-specific` | 同上，具体线索模式 + 行 | 选“提供具体财产线索” | 同上 | — | R1 | ✅ R2 |
| `dialog-preservation-config-network` | 同上，网络查控模式 | 选“网络执行查控” | 同上 | — | R1 | ✅ R2 |
| `popup-calendar` | Popup 日历 | 日期框尾部图标 | — | — | R1 `O` | ✅ R2 |
| `popup-combo` | 下拉展开列表 | `showPopup()` | — | 长选项 | R1 `O` | ⬜ |
| `toast-draft-saved` / `toast-draft-opened` | 非模态 toast | 保存 / 打开草稿 | — | 含长路径 | R1（见 §0） | ✅ R2 |
| 文件对话框（保存 / 打开草稿、选择目录） | 原生窗口 | — | — | — | ✕ 不截图 | ✕ |
| 工具提示（QToolTip） | 原生浮层 | — | — | — | ✕ 不截图 | ✕ |

## 15. 视口与 DPI 矩阵与 round-2 捕获结果

最近一次成功捕获：2026-12-20，HEAD `be55dc5`，输出在 `artifacts/round-2/`（本地证据，不入库）。

| 变体 | 窗口 / 缩放 | round-2 结果 | 证据 |
|---|---|---|---|
| `default` | 1180×800，离屏 DPR 1.0 | ✅ 186 条记录，0 failures | `artifacts/round-2/manifest.json` |
| `min` | 960×620，离屏 DPR 1.0 | ✅ 23 条，0 failures | `artifacts/round-2/min-960x620/manifest.json` |
| `laptop` | 1180×655，离屏 DPR 1.0 | ✅ 16 条，0 failures | `artifacts/round-2/laptop-1180x655/manifest.json` |
| `max` | 1920×1040，离屏 DPR 1.0 | ✅ 6 条，0 failures | `artifacts/round-2/max-1920x1040/manifest.json` |
| `dpi150` | 1177×620，离屏 DPR 1.5 | ✅ 12 条，0 failures | `artifacts/round-2/dpi-150/manifest.json` |
| `native` / `native-min` | 真实 Windows 平台隐藏窗口 | ⚠ 未完成：连续抓取时进程崩溃（0xC0000005），已在 W6 之前的 `2e35fa4` 复现，属工具既有问题，不是本轮回归 | — |

- 表内“验证”列的 `✅ R2` 表示该行列出的状态 ID（含 `-*` 细分状态）出现在 round-2 的成功 manifest 中；`⬜` 表示本轮未截到，或仍是旧计划名称（如 `welcome-min`：当前脚本的状态 ID 统一为 `welcome-default`，变体由子目录区分）。
- 本机真实 DPR 为 125%；`dpi150` 为 `QT_SCALE_FACTOR=1.5` 的离屏渲染，不能替代真实 150% 显示器上的人工复核。

## 16. 已知仅由代码推导、需截图确认的疑点

以下来自状态枚举时的静态阅读，尚未经截图证实，列出以便审查员定向核查：

1. 当事人页阻断与“仅提示”消息共用同一红色样式（`#errorLabel`），只靠括号文字区分。
2. 买卖合同页的 `LPR(%)：`、`LPR倍数：` 仍用全角冒号，其余标签多为半角；买受人区必填星标已在 W1 修复（含交货日期、已付货款总额的条件必填）。
3. 已修复（保留记录）：租赁页两个角色共享的六项基本字段现在都带星标；承租人条件字段随所选诉求动态标注。
4. 离婚页“子女姓名*:”的星号是固定文案，实际为条件必填。
5. 租赁页仅勾“解除合同”时第三节只剩标题（空壳区块）。
6. 劳动页“不予受理理由”“身份”单选列多数情况下落在右列、左列留白；未主张补偿时“是否主张未休年休假工资”同样落右列。
7. 借贷页必填 / 法院缺失无行内提示，仅“下一步”置灰；出借明细与还款明细两张表最小高度不一致。
8. 物业页“系统计算”框在首次进入前是空的青色块。
9. 证据页建议行底色 `#F3F7FB` 与斑马纹交替色 `#F8FAFC` 非常接近。
10. 使用说明、范例参考、预览对话框的“关闭”按钮为整行通栏，而常用档案对话框为左危险 / 右关闭。
11. 对话框未设置内容边距（沿用样式默认值），与向导页 16px 内容边距可能不一致。
12. 自定义 `#primaryButton` 由样式表全权绘制，QMessageBox 的“默认按钮”可能没有可见的默认态指示。
13. 导出页仲裁阶段保全复选框被禁用，但提示文案要求“请取消勾选”，本页无法操作。

## 17. 未验证 / 不由工具覆盖的声明

- 原生窗口装饰（标题栏、系统阴影、最大化的真实窗口状态）不在 `QWidget.grab()` 内，所有截图均为客户区；弹窗合成图中的边框为工具绘制，不代表系统外观。
- 工具提示、文件对话框、单元格编辑器、拖拽分栏过程不截图。
- 真实显示器的 150% / 200% 物理渲染仅通过 `QT_SCALE_FACTOR` 离屏模拟；仅 125% 为本机真实 DPR。
- 多显示器混合 DPI、小于 960×620 的窗口（被最小尺寸约束阻止）不在覆盖范围。
