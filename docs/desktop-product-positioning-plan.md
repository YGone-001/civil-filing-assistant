# 民事立案文书助手产品定位调整计划书

2026 年 11 月 29 日 · 实施方案

## 目标与用户体验

产品统一使用 **民事立案文书助手**。一句话介绍建议改为 **引导填写案情，生成可编辑的立案文书初稿。**

应用启动后直接进入欢迎页。设备联网、断网或网络发生变化时，用户均可在 Windows 桌面端填写案情、保存或打开本地加密草稿、预览并导出 Word 初稿。建议欢迎页和 README 统一采用这句数据处理说明。

> 案件信息在本机处理。草稿以加密文件保存到你选择的位置，应用不会主动上传案件信息。

本次实施范围是产品命名、启动行为和配套说明。案件模型、程序准入、计算规则、Word 模板、草稿格式和默认导出目录沿用现有实现。云同步、遥测、自动更新、在线法律检索和平台对接均需另行立项。

## 实施步骤

### 统一产品名称与使用说明

- 将主窗口标题和 README 标题统一为「民事立案文书助手」。更新 README 的简介、功能列表、工作流程、Mermaid 架构图、入口说明、目录树和隐私章节。更新 `AGENTS.md` 中的项目名称、入口职责和隐私约定，避免后续开发重新加入网络状态提醒。[主窗口](../views/main_window.py) · [README](../README.md) · [项目约定](../AGENTS.md)
- 欢迎页撤下网络状态检测、防火墙和断网提示，保留简短的本机处理说明。合同页继续明确 LPR 与倍数属于内置示例参数，提示用户核对适用日期和官方利率，保留手动修改结果的入口。README 改用「请核对适用规则和当地最新要求」的表述。同步清理主题模块中的旧产品描述。[欢迎页](../views/pages/welcome.py) · [合同页](../views/pages/contract.py) · [主题模块](../views/theme.py)
- 更新法律模板治理的现行条款和验收清单，将旧的「离线保证」改写成可验证的要求，例如案件信息在本机处理、核心流程无需访问外部服务。治理工具采用本地校验的技术事实和既往审阅结论按原意保留。[治理规则](legal-template-governance/governance.md) · [事实完整性约定](legal-template-governance/official-adaptation-planning/factual-integrity-contract.md) · [适配策略](legal-template-governance/official-adaptation-planning/adaptation-strategy.md) · [决策清单](legal-template-governance/official-adaptation-planning/decision-request.md) · [回归与回退计划](legal-template-governance/official-adaptation-planning/regression-and-rollback-plan.md)

### 移除启动网络探测

- 移除 `main.py` 中的网络状态查询、`_show_network_notice` 及其专用导入。清理 `utils/security_check.py` 中的 `NetworkStatus`、路由解析和子进程调用。保留 `SecurityGuard.wipe_memory()`、Presenter 的调用点及其尽力清理语义。[应用入口](../main.py) · [清理模块](../utils/security_check.py) · [导出 Presenter](../presenters/main_presenter.py)
- 移除旧的路由状态测试，把清理断言与现有清理回归测试合并。更新 EXE 冒烟脚本，启动后直接等待 `LawsuitWizard`，去掉自动点击「继续运行」或「确定」的分支及该分支专用的窗口切换代码。保留向导内提示处理和导出场景检查。[清理测试](../tests/test_sensitive_cleanup.py) · [EXE 冒烟脚本](../tools/exe_ui_smoke.ps1)

### 准备公开发布

- `build.bat` 目前已使用短名称打包。重新构建后核对产物名称、窗口标题和启动行为。发布时检查 GitHub 仓库简介、发布说明和下载文案是否仍使用旧定位。拉取代码、安装依赖、CI 和发布机签名时间戳属于开发与发布流程，运行验收以应用进程为准。[构建脚本](../build.bat) · [CI 配置](../.github/workflows/ci.yml) · [发布签名说明](development.md#为-windows-发布产物签名)
- 正式开源发布前，由项目所有者明确选定许可证，再按决定添加 `LICENSE` 并更新 README。发布前核对待公开的源码、资源、模板材料、提交历史和产物清单，确认授权及隐私边界。验证样本统一使用虚构数据，生成的文书、草稿、日志和签名私钥保存在版本控制之外。[项目发布约定](../AGENTS.md)

## 验收标准

| 检查项 | 通过条件 |
| --- | --- |
| 界面和发布文案 | 当前窗口、欢迎页、README 和发布说明采用短名称。启动与使用说明中删除「离线版」「离线使用建议」「网络状态未知」及要求用户断网的表述。 |
| Windows 启动 | 分别在正常联网和无可用网络的环境测试源码启动及新构建 EXE 的正式模式，均直接进入欢迎页。启动代码没有路由探测调用，EXE 演示模式冒烟脚本也直接进入向导。 |
| 核心功能 | 用虚构数据手动走完六类案由。劳动争议分别覆盖尚未申请仲裁和一个允许生成起诉状的员工方状态，核对各自产物。联网与无网络环境各完成一次加密草稿保存、重开及 Word 导出，并验证同一 Windows 用户能打开已有加密草稿。 |
| 数据处理 | 在联网环境使用虚构案情及普通本机目录，检查应用启动、预览、操作草稿和导出期间无主动出站连接。验证现有敏感字段清理、草稿加密及文书导出回归。 |
| 工程验证 | 运行下面的静态检查、自动化测试与 Windows 打包冒烟，记录使用的版本、环境及实际结果。 |

```powershell
python -m compileall -q main.py models presenters utils views drafts test_generator.py tools tests
python -m pytest -q
python test_generator.py
git diff --check
.\build.bat --development
powershell -ExecutionPolicy Bypass -File .\tools\exe_ui_smoke.ps1
```

## 交付与回退

预计 1–2 个工作日完成代码、文档和 Windows 验收，以现有构建环境可用为前提。许可证确认和正式发布按项目所有者的安排进行。交付包括源码与文档变更、Windows 验收记录和待发布包。实施时把定位调整集中在独立的变更中。若启动、草稿或导出出现回归，暂停发布并回退该变更，同步恢复对应文档。

## 实施验收记录

2026 年 11 月 29 日在联网的 Windows 11 x64 上验证，使用 Python 3.12.10、PySide6 6.12.0、python-docx 1.2.0 和 PyInstaller 6.22.3。

- 源码和新版 EXE 的正式模式均直接显示「民事立案文书助手」欢迎页。启动时的应用进程 TCP/UDP 端点采样为空。
- 源码向导自动化走查覆盖全部六类案由、预览和 Word 导出。民事路径各生成三份文书，仲裁前路径生成两份。同一 Windows 用户完成加密草稿保存和重开，并打开由仓库上一提交生成的虚构 v9 加密草稿。以 Python 网络调用阻断验证重复走查，未触发受监测的调用。
- Windows EXE 冒烟通过默认借贷、部分还款、尚未申请仲裁和非终局裁决四条界面路径。打包自检通过真实 DPAPI 草稿往返和劳动九种程序状态切换。
- pytest 全量通过 2174 项。编译检查、文书生成冒烟、测试声明重复检查、治理校验和 `git diff --check` 通过。
- 候选包为本机 `dist/desktop-positioning/release-candidate/Civil-Filing-Assistant-Windows-x64.zip`，包含未签名的 Windows EXE 和运行依赖。压缩包通过解压完整性检查，唯一的 Word 文件与 python-docx 自带空白模板一致。ZIP 的 SHA-256 为 `94493C67829501FF0120B41B5F2A09C55913CF24A2831D209A7604E0430C09EC`。

### 实际断网验收

2026 年 11 月 29 日完成首次实测。2026 年 11 月 30 日使用修订后的候选包复测。复测期间 Windows 的 Wi-Fi 处于断开状态，可用的 IPv4 和 IPv6 默认路由均为零，Windows 未识别到互联网连接。系统仍返回一条位于已断开的接口上的路由记录。各步骤完成后重新检查连接状态。

- 源码与正式 EXE 均直接进入「民事立案文书助手」欢迎页。两个进程的启动端点采样均为空。
- 源码在断网期间完成六类案由的预览、Word 导出及 Windows 当前用户的加密草稿往返，含旧版 v9 草稿恢复。
- 同一断网窗口内，修订版 EXE 打包自检通过 Windows DPAPI 草稿保存与恢复，以及九种劳动仲裁程序状态切换。
- Windows 于 2026 年 11 月 30 日 00:47:51（北京时间）重新连上原 Wi-Fi。复测日志位于本机忽略目录 `build/desktop-positioning/disconnected-check.log`。

### 六类案由桌面走查

2026 年 11 月 30 日，Codex 在正式模式的候选 EXE 中打开 DPAPI 加密的虚构草稿，从案由选择逐页操作到导出，目视核对预览，并检查导出的 Word 文件类型、数量和关键内容。文件保存在本机忽略目录 `build/desktop-positioning/manual-home/Desktop`。

| 路径 | 预览与 Word 核对 | 份数 |
| --- | --- | --- |
| 民间借贷 | 借款本金和利息请求 | 3 |
| 买卖合同 | 欠付货款与违约金请求 | 3 |
| 物业服务合同 | 欠费金额及用户确认的建议证据 | 3 |
| 租赁合同 | 解除、欠租及腾退返还请求 | 3 |
| 离婚析产与抚养费 | 离婚、抚养费及财产分割请求 | 3 |
| 劳动争议，员工方收到非终局裁决 | 民事起诉状载明欠付工资及裁决类型 | 3 |
| 劳动争议，尚未申请仲裁 | 劳动仲裁申请书和证据清单 | 2 |

首次走查的 20 份文件均可读取。仲裁前路径初次生成的文件准确，成功弹窗却显示民事文书类型。程序原先在清理敏感字段后读取仲裁状态，导致弹窗选错文书列表。现已在清理前读取文书类型，并补上成功提示回归断言。重建后在真实桌面复验，弹窗正确显示「劳动仲裁申请书 / 证据清单」及 2 份文件，文件夹中的产物与提示一致。

修订后，pytest 全量再次通过 2174 项。修订包位于本机 `dist/desktop-positioning/release-candidate-v2/Civil-Filing-Assistant-Windows-x64.zip`。ZIP 完整性检查通过，EXE 未签名。ZIP 的 SHA-256 为 `B04D0A651B7CFE40612CCCF5AA7FEF39DC9114C1297015BAA3FE8C4CE1947120`。

### 公开发布准备

GitHub 仓库简介已采用桌面应用定位。新版 README 随预览版源码同步，并提供下载入口。项目自有源码已采用 MIT 许可证。Windows 发布包附第三方组件清单、许可证、Qt 对应源码及库替换说明。图标由项目所有者生成。包内唯一的 Word 模板经比对为 python-docx 随附的空白模板，按其 MIT 许可分发。发布标签对应重建发布包的源码。 [Windows 发布包第三方许可说明](windows-distribution.md)

2026 年 11 月 30 日确定首发采用 **未签名的 Windows x64 公开预览版**。GitHub 以预发布方式提供完整 ZIP 和 SHA-256 校验值。发布说明注明 Windows 可能提示「未知发布者」。有公开版本和可核实的使用记录后，再按条件申请 [SignPath Foundation 免费签名](https://signpath.org/terms)。

**面向公众正式推广或提供给单位用户时**，启用受 Windows 信任的代码签名。届时以个人或组织名义申请证书，先为 EXE 签名并添加时间戳，验证签名后再组装 ZIP，为最终文件重新计算 SHA-256。 [签名流程](development.md#为-windows-发布产物签名)
