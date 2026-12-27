<p align="center">
  <img src="./assets/app_icon.png" alt="民事立案文书助手 Logo" width="96" />
</p>

<h1 align="center">民事立案文书助手</h1>

<p align="center">
  引导填写案情，生成可编辑的立案文书初稿——起诉状／劳动仲裁申请书、证据清单与送达地址确认书的一站式 Windows 桌面生成工具。
</p>

<p align="center">
  <a href="https://github.com/YGone-001/civil-filing-assistant/actions/workflows/ci.yml"><img src="https://github.com/YGone-001/civil-filing-assistant/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/YGone-001/civil-filing-assistant/releases/tag/v1.0.0"><img src="https://img.shields.io/github/v/release/YGone-001/civil-filing-assistant?include_prereleases" alt="GitHub Release" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <a href="./.python-version"><img src="https://img.shields.io/badge/Python-3.12.10-3776AB" alt="Python 3.12.10" /></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/Platform-Windows%20x64-0078D6" alt="Platform: Windows x64" /></a>
</p>

<p align="center">
  <a href="#项目简介">项目简介</a> ·
  <a href="#演示预览">演示预览</a> ·
  <a href="#核心特性">核心特性</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#使用示例">使用示例</a> ·
  <a href="#配置说明">配置说明</a> ·
  <a href="#项目结构">项目结构</a> ·
  <a href="#路线图">路线图</a> ·
  <a href="#贡献指南">贡献指南</a> ·
  <a href="#许可证">许可证</a>
</p>

## 项目简介

**民事立案文书助手**（Civil Filing Assistant）是一款基于 PySide6 与 `python-docx` 构建的本地运行 Windows 桌面向导工具，面向需要整理常见民事与劳动立案材料的个人和基层法律服务场景。

工具在用户本机完成全部填写、草稿加解密与 Word 导出流程——无论设备是否联网均可使用，无遥测、无云同步，也不接入法院、仲裁机构或电子诉讼平台。

> [!WARNING]
> 本工具生成的 Word 文件均为**辅助生成的可编辑初稿**，不构成法律意见，也不代表已通过律师、人民法院或劳动仲裁机构审核。正式提交前，请务必核对事实、金额、证据材料、管辖法院／仲裁机构、程序前置条件及当地最新要求。

## 演示预览

以下为本版本 Windows 原生界面的实际截图，所有姓名、证件、地址、电话、金额及案情均为虚构示例，不代表真实案件或法律意见。

![欢迎页](./assets/screenshots/01-welcome.png)

| 选择案由（无默认预选） | 填写当事人（分角色管理） |
| :---: | :---: |
| ![八类案由选择](./assets/screenshots/04-case-selection.png) | ![当事人填写](./assets/screenshots/05-parties.png) |
| **案情与请求** | **证据确认** |
| ![民间借贷填写页](./assets/screenshots/02-loan-claim.png) | ![证据清单确认](./assets/screenshots/06-evidence.png) |

![生成前核对、计划文书和初稿预览](./assets/screenshots/03-export-preview.png)

如需立即体验完整向导流程，可使用内置虚构示例数据的演示模式启动应用：

```powershell
.\.venv\Scripts\python.exe main.py --demo
```

## 核心特性

### 支持的案由与文书

| 案由 | 可整理的内容 |
| --- | --- |
| 民间借贷 | 单笔或多笔分次出借明细汇总核对、保证人（一般／连带保证及保证期间显式确认）、还款明细和剩余本金人工确认 |
| 买卖合同 | 出卖人追讨货款与违约金，或动产货物买受人诉请交货、退货退款、质量减价与解约（含《民法典》第621条质量异议确认，不含房屋买卖） |
| 租赁合同 | 出租人追索欠租与腾退（含多被告义务），或承租人诉请退还押金、退还预付未到期租金与解约／交房 |
| 物业服务合同 | 房屋信息、欠费期间和物业费。核对起止日期，按整月估算，优先采用自填总额 |
| 劳动报酬／工资追索 | 仅面向劳动者（员工方）：欠薪、加班费、未签书面劳动合同二倍工资差额、经济补偿金（N）或违法解除赔偿金（2N，与 N 互斥）、未休年休假工资提示，以及仲裁程序状态分流 |
| 离婚析产／抚养费 | 离婚、夫妻共同财产分割、子女抚养权和抚养费 |
| 抚养费纠纷 | 离婚后依民政局备案离婚协议追索欠付抚养费或请求增加未来标准；支持 1–5 名同质未成年子女合并起诉，或单名高中及以下在校成年子女独立起诉 |
| 劳务合同纠纷 | 个人（自然人）提供劳务者追索已到期未付劳务报酬／已结算欠款，显式排除劳动关系、提供劳务者受害人身损害及工程造价争议，支持已付明细核对 |

### 五步填写与核对工作台

- **从真实案情开始**：首页八类案由直达，案由页展示通俗说明，不会替用户预选；原告、被告、第三人分区，案情页可按章节跳转，填写进度仅表示当前文本是否填写，并不代表校验或法律审核通过。
- **建议证据不等于已持有证据**：明确区分待确认、不列入与已确认、列入；可编辑、撤销确认和查看全文。确认后仍须核对材料和证明目的。
- **生成前核对**：阻止生成与普通提醒分开，尽量提供直接定位入口；可逐份预览初稿，检查保存位置、文书件数、命名隐私。修改或生成失败时，上次成功文件仅为历史结果，不代表本次生成成功。
- **输入保护和草稿状态**：超长输入不静默截断，技术格式异常提示修正；草稿显示尚未保存、修改后未保存、已保存或保存失败状态，支持 Ctrl+S。关闭或替换时对未保存改动提示保存、放弃或取消。没有自动保存或上传；其他案由的窗口内内容不随当前案由草稿保存。
- **桌面使用体验**：支持缩放、紧凑窗口、键盘和长内容滚动；Word 文书使用可编辑文本和表格，不依赖截图，较长表格支持跨页重复表头。预览不等同于实际 Word 分页，正式提交前仍须打开生成文件人工核对。

### 文书输出与程序门禁

- **民事立案路径**：默认生成三份 `.docx` 文书初稿——《民事起诉状》《证据清单》和《送达地址确认书》；另可在导出页可选开启第 4 文书《财产保全申请书（诉讼中）》（默认关闭，仅随民事起诉状同步提交，不含诉前保全与无明确金钱诉求案件，含第 14 条第 2 项 5,000 元封顶只读测算与《民诉法》第 108 条错误保全风险提示）。
- **劳动争议路径（仅面向劳动者）**：在「尚未申请劳动仲裁」阶段仅生成《劳动仲裁申请书》和《证据清单》（共 2 份，不生成面向法院的送达地址确认书或财产保全申请书）；符合可诉条件的仲裁后员工方状态按民事立案路径导出文书。
- **统一程序与主体准入评估**：向导页风险提示、字段完整性校验与导出拦截共用 `utils/*_security.py` 评估器；涉及金额、利息、违约金与抚养费的计算均保留人工核对入口，不静默覆盖用户输入。
- **诉讼费只读参考提示**：「核对与导出」步骤依据《诉讼费用交纳办法》第 13、15、16 条展示案件受理费只读参考值（含简易程序减半及劳动争议、离婚、抚养费分流提示），绝不写入 Word 文书或 `.cfdraft` 草稿，最终数额以受诉法院核定为准。

### 本机处理、加密草稿与常用档案

- **纯本机处理**：案件信息在本地处理，不主动上传任何业务数据，无遥测与云端同步。
- **DPAPI 加密草稿（`.cfdraft`）**：支持手动保存和打开草稿（当前 schema 为 v20，显式迁移 v1–v19，拒绝未知未来版本），使用当前 Windows 用户的 DPAPI 密钥加密，需在原电脑与原 Windows 账户下恢复。
- **填写和容量**：原告、被告、第三人每方最多 20 人，证据清单最多 50 条；分笔出借、还款、实付等记录按各自既有上限。字段长度按 Unicode 字符计（统一社会信用代码保留 18 位输入约束），超限不截断，应按提示核对修正。草稿序列化上限为 512 KiB，单项未超限不代表总大小一定可保存。不能无损恢复的旧草稿或档案会明确拒绝，原文件和当前填写仍保留；合法但未完成的案情可按既有草稿契约继续保存。金额和完整日期的技术格式错误应先修正，金额含义、日期及法律适用仍需人工核实。
- **当事人关联**随草稿保存，重新打开或另存后，同名被告的保证责任、租赁义务和保全选择仍各自独立。更换当事人请删除后新增，或从常用档案替换。直接修改卡片上的姓名会保留原有关联。变更抚养费案件的原告成员后，需重新确认法定代理人。
- **旧草稿**按原卡片顺序迁移，请核对关联和未确认的选项。仅打开不会改写原文件。早期程序可能无法打开 v20 草稿；本版本不支持降级保存，请保留迁移前的旧版原件。
- **DPAPI 加密常用档案（`.cfprofiles`，schema v1）**：可在向导各页顶部手动将常用当事人、委托代理人和常用法院保存至 `%USERPROFILE%\.civil_filing_assistant\profiles.cfprofiles`（绝不静默自动保存），并支持带破坏性确认的一键「删除全部档案」。
- **内存尽力清理与安全卸载**：导出后调用 `SecurityGuard.wipe_memory()` 对进程内敏感字段执行尽力清理；Windows 卸载程序不会删除用户保存的 `.cfdraft` 草稿、`.cfprofiles` 档案、`preferences.json` 或已导出的 Word 文书。

## 快速开始

### 前置要求

- **操作系统**：Windows x64（当前唯一支持的桌面目标平台）。
- **使用预构建安装包／便携包**：需系统已安装 Microsoft Visual C++ x64 Redistributable（详见 [docs/windows-distribution.md](./docs/windows-distribution.md)）。
- **从源码运行**：Git 与 Python `3.12.10`（版本锁定于 [`.python-version`](./.python-version)）。

### 方式一：下载 Windows 预构建发布包

请从 [v1.0.0 发布页](https://github.com/YGone-001/civil-filing-assistant/releases/tag/v1.0.0) 下载与该次发布说明及源提交相符的文件。只需选择一种使用方式：

| 文件 | 使用方式 |
| --- | --- |
| `Civil-Filing-Assistant-1.0.0-Windows-x64-Portable.zip` | 解压完整目录，运行其中的 `民事立案文书助手.exe`，无需安装；不要只复制单个 EXE |
| `Civil-Filing-Assistant-1.0.0-Windows-x64-Setup.exe` | 安装版；按安装向导操作（可能呈英文界面），应用本身仍为中文 |
| 两个对应的 `.sha256` 文件 | 下载所选文件对应的校验文件，比较完整 SHA-256（64 位十六进制） |

在下载目录打开 PowerShell，例如校验便携包（安装包使用相同方法并换成安装包文件名）：

```powershell
$File = 'Civil-Filing-Assistant-1.0.0-Windows-x64-Portable.zip'
$Expected = ((Get-Content -LiteralPath "$File.sha256" -Raw).Trim() -split '\s+')[0]
if ($Expected -notmatch '^[0-9a-fA-F]{64}$' -or (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -ine $Expected) {
    throw '校验失败，请勿运行该文件。'
}
```

> [!NOTE]
> 当前发行包未进行受信任的 Authenticode 代码签名，Windows 可能提示「未知发布者」或 SmartScreen 警告。SHA-256 校验只检查下载文件是否与发布页给定的文件一致，不等同于发布者签名或安全认证。此前下载的同名版本请勿混用校验值；如发布页尚无上述完整匹配的文件，请等待发布完成。

### 方式二：从源码运行

```powershell
git clone https://github.com/YGone-001/civil-filing-assistant.git
Set-Location civil-filing-assistant
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## 使用示例

### 基本使用流程

1. 启动向导，选择八类受支持案由之一。
2. 填写当事人及适用的代理人信息。自然人的民族默认留空，可通过「常用档案」手动读取或保存常用条目。
3. 填写案情、请求、程序及对应的法院或仲裁机构。物业费自填总额会保留，欠薪期间无法可靠解析时，初稿保留原文和待人工核对的金额位置。
4. 系统建议不代表实际持有证据。本人确有且选择列入的材料可「添加本人证据（列入）」，或选中待确认行点击「确认选中列入」；全部待确认材料都确有并愿意列入时才点「确认全部列入」，并明确确认。勾选关联候选后须「确认并添加选中关联证据」，编辑建议文字不会自动确认；「撤销选中确认」保留内容但不列入；选中一行可「查看全文」。只有已确认且非空的行写入清单，证明目的并不代表事实已证实。
5. 在「核对与导出」页查看「生成前核对」。若出现「阻止生成」，请按提示修改或取消不适用的可选文书。「请人工核对」允许继续生成，例如欠薪金额待填、物业费自填总额与估算差异较大、建议证据尚未确认。点击提示旁的按钮可定位到对应位置，修改后按「下一步」返回。
6. 点击文书卡片或预览标签，逐份核对内容。检查计划文书件数、保存位置及命名隐私选项；处理必需问题后点击「生成 Word 初稿」，打开实际生成的 `.docx` 文件检查排版。修改后最近成功文件仍是历史结果，当前修改需重新生成；失败时按明确提示核对保存位置及可能的残余临时文件。

**文件命名与隐私**。如需在新建文件夹和文件名中省略当事人名称，可在「保存位置」勾选「新建文件夹和文件名不含当事人姓名或名称」。此项默认关闭，仅在当前窗口有效，不写入草稿。勾选后仍需检查原保存路径和文书正文中的个人信息。

**需要同时生成财产保全申请书时**，请在配置中明确勾选被保全人，只有一名被告也要勾选。若金钱给付请求只写在补充诉请或财产分割描述中，请人工核对给付方向和金额。该项确认仅对当前这次进入导出页有效，返回上一步或重新打开草稿后需再次核对。切换案由时，各案由的保全配置在当前窗口中分别保留，保存草稿只写入当前案由的配置。

> [!TIP]
> 文书默认导出至当前用户的桌面。工具会在本地（`preferences.json`）记住最近选择的有效自定义目录，支持一键恢复默认桌面。路径过长时，工具会缩短文件名或文件夹名，文书正文保留当事人全称。重复生成会新建文件夹。

### 命令行参数（演示与开发调试）

```powershell
# 以演示模式启动（显示虚构测试数据填充按钮）
.\.venv\Scripts\python.exe main.py --demo

# 配合演示模式预设借贷部分还款路径
.\.venv\Scripts\python.exe main.py --demo --demo-loan-repayment

# 配合演示模式预设劳动争议仲裁状态（not_applied | non_final_award）
.\.venv\Scripts\python.exe main.py --demo --demo-labor-status not_applied
```

## 配置说明

| 环境变量 | 是否必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `CFA_PREFS_PATH` | 否 | `%USERPROFILE%\.civil_filing_assistant\preferences.json` | 覆盖非敏感本地界面偏好文件（用于记录最近选择的导出目录）的存储路径。 |
| `CFA_PROFILES_PATH` | 否 | `%USERPROFILE%\.civil_filing_assistant\profiles.cfprofiles` | 覆盖 Windows DPAPI 加密的常用当事人／代理人／法院档案存储路径。 |
| `QT_QPA_PLATFORM` | 否 | *（Qt Windows 默认值）* | 在无图形界面的环境中运行自动化 Qt 测试时可设为 `offscreen`（见 `.github/workflows/ci.yml`）。 |

## 项目结构

应用采用 Model–View–Presenter（MVP）架构分层：

```mermaid
flowchart LR
    Entry["main.py"] --> View["LawsuitWizard<br/>向导界面"]
    View --> Presenter["MainPresenter<br/>收集数据与编排导出"]
    Presenter --> Models["CaseModel<br/>生成请求与事实理由"]
    Presenter --> Batch["BatchExportManager<br/>命名与批量导出"]
    Models --> Generator["DocumentGenerator<br/>Word 排版"]
    Batch --> Generator
    Presenter --> Cleanup["SecurityGuard<br/>导出后尽力清理敏感字段"]
    View --> DraftPresenter["DraftPresenter<br/>保存与还原草稿"]
    DraftPresenter --> Drafts["drafts<br/>格式校验与 DPAPI 加密"]
```

<details>
<summary>展开查看仓库目录结构</summary>

```text
civil-filing-assistant/
├── main.py                      # 桌面应用入口与命令行参数解析
├── models/                      # 八类案件模型、金额计算、诉讼中财产保全、共享校验与文书 IR
├── presenters/                  # MainPresenter、ModelBuilder 与 DraftPresenter
├── drafts/                      # 草稿 schema v20 迁移、DPAPI 加密存储与常用档案
├── views/                       # PySide6 向导页面、弹窗（含保全配置弹窗）、主题与草稿／档案交互
├── utils/                       # Word 排版、批量导出、证据库与各类程序准入门禁
├── tests/                       # pytest 自动化测试套件
├── installer/                   # Inno Setup Windows 安装包脚本
├── tools/                       # 构建、打包、签名、EXE 冒烟与模板治理检查脚本
├── docs/                        # 开发指南、分发许可说明与法律模板治理记录
├── assets/                      # 应用图标与脱敏界面截图
├── .github/workflows/ci.yml     # Windows CI 工作流配置
├── test_generator.py            # Word 文书生成冒烟测试
├── requirements.txt             # 固定的运行与 PyInstaller 打包依赖
├── requirements-dev.txt         # 固定的测试依赖
├── .python-version              # 固定的 Python 版本（3.12.10）
├── build.bat                    # Windows PyInstaller 构建入口
├── LICENSE                      # MIT 许可证
└── AGENTS.md                    # 仓库工程规范与法律内容治理约定
```

</details>

## 路线图

当前基础版本（`v1.0.0`）已交付能力：

- [x] 八类常见民事与劳动争议案由向导、角色／程序分流、可选第 4 文书《诉讼中财产保全申请书》及统一 `utils/*_security.py` 门禁评估
- [x] Windows DPAPI 加密草稿（schema v20 及 v1–v19 显式迁移）与常用信息加密档案
- [x] 五步工作台、通俗案由说明、草稿修改状态、证据确认与生成前核对、输入完整性保护
- [x] Windows x64 便携 ZIP、Inno Setup 安装程序构建与源提交／文件 SHA-256 校验流程

后续计划：

- [ ] 为公开或面向机构分发的 Windows 发布包启用受信任的代码签名（`tools/sign_windows_release.ps1`／符合条件后申请 SignPath Foundation 签名）
- [ ] 持续进行真实用户易用性、实际 Word/WPS 排版、独立 Windows 安装／卸载及兼容性验收；适时扩展案由

## 贡献指南

欢迎参与贡献！提交代码或文档前，请先阅读 [docs/development.md](./docs/development.md)（架构说明、Windows 构建、安装包与签名流程）以及 [AGENTS.md](./AGENTS.md)（工程规范与法律模板治理约定）。

请在激活虚拟环境后运行以下完整检查（与 `.github/workflows/ci.yml` 保持一致）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m compileall -q main.py models presenters utils views drafts test_generator.py tools tests
.\.venv\Scripts\python.exe tools/check_duplicate_tests.py
.\.venv\Scripts\python.exe tools/check_template_governance.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe test_generator.py
git diff --check
```

- **提交信息规范**：须通过 `tools/check_commit_message.py` 校验——仅允许单句简洁摘要，不得包含阶段或里程碑标签（示例：`fix: stabilize civil filing workflows and document export`）。
- **数据与隐私约束**：测试与示例只能使用明显虚构的占位数据，禁止提交任何真实姓名、证件号、电话、住址或案件材料。
- `TODO:` 如后续开放更多外部协作，建议补充独立的 `CONTRIBUTING.md` 及 Issue / PR 模板。

## 许可证

本项目自有源码采用 [MIT License](./LICENSE) 开源许可证。

第三方依赖、资源及 Windows 发布包随附组件——包括 Qt Base `6.12.0` 与 PySide6 `6.12.0`（LGPLv3）、CPython `3.12.10`、`python-docx` `1.2.0`（MIT）及 PyInstaller 启动器例外条款——均适用各自上游许可证。再分发及 LGPL 库替换说明详见 [docs/windows-distribution.md](./docs/windows-distribution.md)。

## 致谢

- [PySide6 / Qt for Python](https://doc.qt.io/qtforpython-6/) 提供 Windows 桌面向导与高 DPI 界面框架
- [python-docx](https://python-docx.readthedocs.io/) 提供 `.docx` 文书生成能力
- [PyInstaller](https://pyinstaller.org/) 与 [Inno Setup](https://jrsoftware.org/isinfo.php) 提供 Windows 打包与安装程序构建支持
- [pytest](https://docs.pytest.org/) 提供自动化测试框架支持
