# 民事立案文书助手开发指南

从源码启动应用的命令见 [README](../README.md#快速开始)。

## 架构

应用采用 Model–View–Presenter。向导采集字段，Presenter 构建案件模型并编排导出，文书生成器负责 Word 排版。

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

| 位置 | 职责 |
| --- | --- |
| [main.py](../main.py) | 初始化 Qt 并组装向导与 Presenter |
| [views](../views) | 向导页面、字段校验、案由分支和文书预览 |
| [presenters](../presenters) | 构建案件模型、编排导出以及保存和还原草稿 |
| [models](../models) | 八类案件的请求与事实、金额计算和共享字段校验 |
| [drafts](../drafts) | 草稿迁移、格式校验、DPAPI 加密和原子写入 |
| [utils](../utils) | Word 排版、批量导出、证据建议、程序提示和敏感字段清理 |

详细开发约定和案件数据规则见 [AGENTS.md](../AGENTS.md)。模板来源、映射与审阅记录见 [法律模板治理](legal-template-governance/governance.md)。

## 草稿格式

草稿使用 v20 格式，由 [drafts/schema.py](../drafts/schema.py) 显式迁移 v1–v19。未知的未来版本会被拒绝。草稿记录案由、当事人、法定代理人及委托代理人、案情和金额输入、证据状态、结构化明细、可选诉讼中财产保全配置及当前向导步骤。

[views/draft_io.py](../views/draft_io.py) 在向导控件与草稿之间转换。[DraftPresenter](../presenters/draft_presenter.py) 编排快照、校验与还原。存储层在写盘前使用当前 Windows 用户的 DPAPI 加密，加密失败时保留当前填写内容。打开草稿时先在独立向导中还原并校验，成功后才替换当前窗口。

### 当事人标识与关联

每张原告、被告、第三人卡片都有独立的随机 `party_id`。重开和另存沿用标识，新增卡片和用不同常用档案替换卡片会分配新标识。标识不进入常用档案或 Word。读取旧草稿时，先校验旧下标和记录数量，再按原卡片顺序建立关联。旧数据中已有的错序无法自动辨认。仅打开旧文件不会写回，重复独立打开同一份旧文件会重新分配标识。

[drafts/party_links.py](../drafts/party_links.py) 在草稿文件与内存快照之间转换。文件以 `defendant_id` 关联保证人和租赁义务，以 `target_defendant_ids` 记录被保全人，以 `plaintiff_ids` 记录法定代理人所代理的原告。读取时拒绝重复、缺失、跨方及无对应卡片的引用，按当前卡片顺序还原明细和下标。`DraftDocument.to_payload()` 写回标识。恢复界面时先还原卡片标识，再绑定各组明细。原告成员变动后撤销法定代理人确认，保留可供核对的资料。

修改关联时运行[草稿关联测试](../tests/test_draft_party_links.py)和[常用档案测试](../tests/test_profiles.py)，覆盖同名、重排、删后新增、替换、旧版迁移、加密另存和错误引用。

### 跨案由证据与预览

切换案由后，隐藏的证据表可能仍显示上一个案由的内容。草稿快照和模型构建都通过 [EvidencePage](../views/pages/evidence.py) 的 `_rows_for_case` 读取所选案由。读取时保持页面和缓存不变，写入前由 `_activate_selected_case` 保存原表、加载目标表。新增表格操作时应确认旧选区不会作用于新表，并覆盖“切换后尚未进入证据页”的路径。

草稿保留建议标记及原始行。导出通过 `get_exportable_evidence_items()` 排除未确认和空白行。[文书内容模型](../models/document_ir.py) 为预览和 Word 生成提供相同的证据行与送达信息。修改取数逻辑时请运行 [证据状态](../tests/test_evidence_state.py)、[预览](../tests/test_document_preview.py) 和 [Word 内容一致性](../tests/test_document_ir_contract.py) 测试。

### 导出核对和返回路径

[导出页](../views/pages/export.py) 负责组装各面板和处理向导导航。每次进入页面、切换预览、放大预览或修改保全配置时，页面读取一次案情并按需评估保全条件。核对区、保全状态和预览共用本次结果。模型读取或保全评估失败时，面板显示待核对状态，下次操作再重新读取。各面板不缓存案件模型。

| 组件 | 职责与状态 |
|---|---|
| [文书卡片](../views/export_documents.py)与[预览面板](../views/export_preview.py) | 卡片与标签按文书类型对应，内嵌和放大预览共用渲染入口。返回编辑时清除文书内容，重新进入时保留仍适用的标签 |
| [保全面板](../views/export_preservation.py) | 按案由保留配置，以当事人标识关联被告。弹窗确认后更新，取消保留原值。离开页面后撤销本次手工金额确认 |
| [目录面板](../views/export_directory.py) | 管理目录偏好、匿名命名选项、最近生成结果和文件夹打开操作。切换案由清除上次生成结果，保留目录和命名选项 |
| [费用参考](../views/export_fees.py) | 进入页面时计算参考提示，离开时清空临时试算，不写入草稿和文书 |

[核对项目](../presenters/export_review.py)复用案情快照、保全评估结果和待确认证据数，[核对面板](../views/export_review.py)负责展示及键盘操作。返回编辑时按向导实际访问历史逐页回退。页面编号与步骤顺序不同，不能依赖编号大小判断前后。重新进入导出页时刷新核对项目，最终生成仍由 Presenter 对当前数据执行校验。

[MainPresenter](../presenters/main_presenter.py) 负责导出顺序、对话框和文件写入结果。`build_export_snapshot` 一次采集案件模型与原始选项。[案由及保全校验](../presenters/case_checks.py)使用这份快照调用各案由评估器，不直接访问 Qt 控件。未确认的选项在校验时保持未确认，避免套用文书展示默认值。

构建文书时，[模型构建器](../presenters/model_builder.py)只纳入有名称的当事人，并同步转换所选下标。若选择中含无名卡片，保留草稿原选择，文书模型清空该组选择以供用户核对。

文件命名选项仅传给批量导出器，不改变模型或草稿。修改上述流程时，运行[导出核对测试](../tests/test_export_review.py)、[目录偏好测试](../tests/test_preferences.py)、[草稿导航测试](../tests/test_draft_restore_navigation.py)和[保全测试](../tests/test_v19_preservation_application.py)。

## Windows 构建与验证

构建与验收使用 Windows。Python 固定为 3.12.10，其他依赖版本以 [requirements.txt](../requirements.txt) 和 [requirements-dev.txt](../requirements-dev.txt) 为准。

完成 README 的环境准备后，在项目根目录运行以下命令。激活虚拟环境后，`build.bat` 会使用其中的 Python。

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
.\build.bat --development
```

如果 PowerShell 的执行策略阻止激活脚本，可在命令提示符中先运行 `.venv\Scripts\activate.bat`，再运行 `build.bat --development`。

开发构建（--development）可用于本地冒烟验证，但不生成发布构建记录，不能用于 ZIP 或安装包发布。发布构建须从已提交的干净工作树执行以下命令，不能将旧版本 EXE 补记为新提交的发布产物。

```powershell
$ExpectedSha = (git rev-parse HEAD).Trim()
.\build.bat --expected-sha $ExpectedSha
```

PyInstaller 将结果写入 `dist/民事立案文书助手/`。生成的 `build/`、`dist/` 和 `.spec` 文件由 Git 忽略。

构建结果使用目录式打包，包含 Windows、ICO 和测试所需的 Qt 插件。运行 EXE 的系统需安装 Microsoft Visual C++ x64 Redistributable，下载说明见 [Windows 发布包第三方许可说明](windows-distribution.md)。

在已激活的环境中运行以下检查。文书冒烟测试使用虚构案情，在临时目录生成并校验 Word 文件。

```powershell
python -m compileall -q main.py models presenters utils views drafts test_generator.py tools tests
python test_generator.py
python -m pytest -q
git diff --check
```

构建完成后，可在交互式 Windows 桌面运行 EXE 冒烟脚本。

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\exe_ui_smoke.ps1
```

脚本在演示模式下检查默认借贷、部分还款、仲裁前与非终局裁决四条路径，还会运行打包自检，覆盖草稿保存与恢复、劳动程序九状态切换以及抚养费草稿与路由回放。生成的测试文件写入临时目录。Windows CI 的检查项见 [工作流](../.github/workflows/ci.yml)。

### 组装 Windows 发布 ZIP

从 [Windows 发布包第三方许可说明](windows-distribution.md#lgpl-对应源码) 中列出的上游目录下载两份 6.12.0 源码压缩包，放到 `build/windows-distribution-sources/`。在构建应用时使用的同一 Python 环境中执行组装命令。

```powershell
$ExpectedSha = (git rev-parse HEAD).Trim() # 必须与待发布的准确提交一致
python tools/package_windows_release.py --expected-sha $ExpectedSha --sources build/windows-distribution-sources --output dist/Civil-Filing-Assistant-1.0.0-Windows-x64-Portable.zip
```

脚本核对构建记录中的源提交、树、受跟踪文件和主 EXE 的 SHA-256，以及内部文件和依赖版本；还验证上游源码的 SHA-256，并把许可声明、上游许可证和对应源码加入同一 ZIP。构建与组装均应针对同一干净的源提交。若要发布签名版本，先对构建目录中的 EXE 签名并刷新构建记录，再组装 ZIP；不能在组装后替换 ZIP 中的 EXE。发布时使用组装好的完整 ZIP。

ZIP 组装脚本自动生成 .sha256 校验文件，发布前运行 Get-FileHash -Algorithm SHA256 核对最终文件，校验文件与 ZIP 一并发布，并在发布说明中准确注明 EXE 签名状态与源提交。核对打包工具许可和上游许可；正式推广或向单位交付时建议使用受信任签名。 [发布路线](desktop-product-positioning-plan.md#公开发布准备)

### 构建 Windows 安装程序（Inno Setup）

如需面向非技术用户提供标准安装引导、开始菜单／桌面快捷方式及「应用和功能」卸载入口，可使用项目提供的 [installer/civil_filing_assistant.iss](../installer/civil_filing_assistant.iss) 与 [tools/build_windows_installer.py](../tools/build_windows_installer.py) 构建安装包：

1. 安装 **Inno Setup 6**（例如在 PowerShell 中执行 `winget install --id JRSoftware.InnoSetup --exact`）。
2. 先确保已完成带 --expected-sha 的发布构建（build.bat 或 tools/build_windows.py），并将两份 Qt `6.12.0` 上游源码归档置于 `build/windows-distribution-sources/`。
3. 执行构建命令（默认输出到 `dist/installer/`，并同步生成 `.sha256` 校验文件及 `.release.json` 溯源记录）：

```powershell
python tools/build_windows_installer.py --expected-sha $ExpectedSha --sources build/windows-distribution-sources --version 1.0.0 --output-dir dist/installer
```

Qt 上游许可证目录较深；若 Windows 路径长度限制导致临时解压失败，请将当前 PowerShell 会话的 TEMP 和 TMP 指向一个已有、可写且路径较短的目录，再重新运行安装包构建。不会修改系统的长路径设置。

安装程序复用 `stage_distribution` 校验机制，随包写入 `LICENSE`、`THIRD_PARTY_NOTICES.md`、`licenses/` 与 Qt `6.12.0` LGPL 源码归档；默认以当前用户权限安装且支持覆写 Qt 库，**卸载程序绝不会删除用户保存的 `.cfdraft` 草稿、已导出的 Word 文书、`%USERPROFILE%\.civil_filing_assistant\preferences.json` 或常用档案 `profiles.cfprofiles`**。如需签名，先使用 `tools/sign_windows_release.ps1` 对构建目录中的 `民事立案文书助手.exe` 签名后再编译安装程序，最后再对最终生成的 `Setup.exe` 签名。

### 为 Windows 发布产物签名

在发布机准备 Windows SDK SignTool、当前用户个人证书存储中的代码签名证书及其可用私钥，以及 HTTPS RFC 3161 时间戳服务。在项目根目录运行下面的命令，替换证书指纹和服务地址。

```powershell
.\tools\sign_windows_release.ps1 `
    -ExecutablePath '.\dist\民事立案文书助手\民事立案文书助手.exe' `
    -ExpectedSha $ExpectedSha `
    -CertificateThumbprint '<证书的 40 位十六进制指纹>' `
    -TimestampServer '<HTTPS RFC 3161 服务 URL>'
```

SignTool 未加入 PATH 时可用 `-SignToolPath` 指定完整路径。脚本先为同卷副本执行 SHA-256 签名和时间戳操作，并核验 Authenticode。主 EXE 的签名前必须验证现有 windows-build.json 与指定提交、EXE 的 SHA-256 一致；通过签名和验签后，先原子替换 EXE，再更新记录中的 executable.sha256。随后组装 ZIP、编译安装程序，最后使用同一脚本对最终 Setup.exe 签名（使用同一个 -ExpectedSha）。安装程序构建时生成 .release.json，记录源提交、树、受跟踪文件、主 EXE 与 Setup 的摘要。Setup 签名前必须验证该记录和已有校验文件，签名成功后更新记录的 Setup 摘要并生成或刷新其 .sha256；保留主 EXE 与源提交字段不变。发布前重新核对最终 ZIP/Setup 的 SHA-256 与随附校验值，核对安装包 .release.json 中主 EXE、源提交与 ZIP 内 windows-build.json 一致。若签名或验签失败，原文件及记录保持不变；若在两个文件的替换之间异常中断，摘要不匹配即停止发布，重新构建，不得手工改写摘要掩盖不一致。 [Microsoft SignTool 文档](https://learn.microsoft.com/windows/win32/seccrypto/signtool)

## 目录索引

```text
civil-filing-assistant/
├── main.py                     # 桌面应用入口
├── models/
│   ├── case_model.py           # 当事人、法定代理人、证据与八类案件模型
│   ├── labor_service.py        # 个人劳务合同纠纷模型与已付明细核对
│   ├── labor_service_eligibility.py # 劳务合同纠纷准入门禁（LS0–LS6）
│   ├── preservation.py         # 诉讼中财产保全申请模型与准入门禁（PR0–PR5）
│   ├── calculations.py         # 金额、月份与日期计算
│   ├── court_fee.py            # 《诉讼费用交纳办法》诉讼费与保全费只读参考计算
│   └── validation.py           # 共享字段校验
├── presenters/
│   ├── main_presenter.py       # 导出编排与结果反馈
│   ├── case_checks.py          # 案由和保全导出校验
│   ├── export_review.py        # 导出前的核对项目
│   ├── model_builder.py        # 从向导字段构建案件模型与原始选项快照
│   └── draft_presenter.py      # 保存和打开草稿的编排
├── drafts/
│   ├── schema.py               # 草稿格式校验与迁移
│   ├── party_links.py          # 当事人标识与明细关联转换
│   ├── storage.py              # 加密信封与原子写入
│   ├── profiles.py             # 常用当事人/代理人/法院加密档案
│   ├── windows_protection.py   # Windows DPAPI
│   └── errors.py               # 草稿与档案校验保护异常
├── views/
│   ├── main_window.py          # 主向导、页面路由和演示填充
│   ├── draft_io.py             # 草稿与控件的适配
│   ├── export_review.py        # 导出核对面板
│   ├── export_documents.py     # 文书卡片与键盘选择
│   ├── export_preview.py       # 内嵌和放大预览
│   ├── export_directory.py     # 目录、命名选项和生成结果
│   ├── export_preservation.py  # 保全配置和状态反馈
│   ├── export_fees.py          # 只读费用参考与试算
│   ├── dialogs.py              # 中文按钮和标准消息对话框
│   ├── profile_dialog.py       # 常用信息档案管理弹窗
│   ├── preservation_dialog.py  # 诉讼中财产保全申请配置弹窗
│   ├── theme.py                # 界面样式
│   ├── widgets.py              # 日期输入和步骤指示器等控件
│   ├── facts_examples_dialog.py # 事实理由范例
│   ├── help_dialog.py          # 内置使用说明
│   ├── wizard_pages.py         # 兼容导入门面
│   └── pages/                  # 欢迎页、案由、当事人、案情、证据与导出
├── utils/
│   ├── batch_manager.py        # 输出目录、文件名与批量导出
│   ├── child_support_security.py # 抚养费纠纷准入门禁评估
│   ├── doc_generator.py        # Word 排版与保存
│   ├── document_preview.py     # 文书预览
│   ├── evidence_library.py     # 证据建议
│   ├── facts_examples.py       # 事实理由范例
│   ├── labor_security.py       # 劳动争议程序状态与准入
│   ├── labor_service_security.py # 个人劳务合同纠纷门禁导出
│   ├── preferences.py          # 本地导出目录偏好持久化
│   ├── preservation_security.py # 诉讼中财产保全申请门禁导出
│   ├── rental_security.py      # 租赁合同角色与承租人/出租人准入
│   └── security_check.py       # 进程内敏感字段尽力清理
├── tests/                      # pytest 测试套件
├── installer/                  # Inno Setup Windows 安装脚本
├── tools/                      # 校验、签名、打包与 EXE 冒烟脚本
├── docs/                       # 开发指南与法律模板治理
├── .github/workflows/ci.yml    # Windows CI
├── test_generator.py           # 文书冒烟测试
├── requirements.txt            # 固定运行与打包依赖
├── requirements-dev.txt        # 测试依赖
├── .python-version             # Python 版本
├── pytest.ini                  # pytest 配置
├── build.bat                   # Windows 构建入口
├── LICENSE                     # MIT 许可证
└── AGENTS.md                   # 项目约定
```
