# 民事立案文书助手

Windows 桌面向导，帮助个人和基层法律服务人员填写案情、整理证据并生成可编辑的 Word 文书初稿。

Windows x64 预览包和 SHA-256 校验文件见 [GitHub Releases](https://github.com/YGone-001/civil-filing-assistant/releases)。预览版 EXE 未签名，Windows 可能显示「未知发布者」。

## 从源码运行

在 Windows 安装 Git 和 Python 3.12.10 后，在 PowerShell 中运行以下命令。

```powershell
git clone https://github.com/YGone-001/civil-filing-assistant.git
Set-Location civil-filing-assistant
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

启动后选择案由，填写当事人和案情，确认需要导出的证据，再到「核对与导出」预览并生成 Word。文书默认保存到桌面，导出位置可更改并记住上次选择，也可一键恢复默认桌面。

## 支持的案由与文书

| 案由 | 可整理的内容 |
| --- | --- |
| 民间借贷 | 借款、还款明细和剩余本金 |
| 买卖合同 | 标的、交付、欠款和违约金 |
| 租赁合同 | 租期、欠租、解除、返还和多被告义务 |
| 物业服务合同 | 房屋信息、欠费期间和物业费 |
| 劳动报酬／工资追索 | 欠薪、加班报酬和仲裁程序状态 |
| 离婚析产／抚养费 | 离婚、财产分割、子女抚养和抚养费 |
| 抚养费纠纷 | 离婚后未成年子女或高中及以下在校成年子女追索欠付抚养费或请求增加标准 |

- **民事立案**生成民事起诉状、证据清单和送达地址确认书。
- **劳动争议**文书面向劳动者（员工方）。尚未申请仲裁时生成劳动仲裁申请书和证据清单。符合工具生成条件的起诉情形按民事立案路径导出。

> 文书为辅助生成的可编辑初稿。正式提交前，请核对事实、金额、证据、管辖、程序前置条件和当地要求。

## 草稿与隐私

案件信息在本机处理，核心功能无需访问在线服务。可在向导中手动保存或打开 `.cfdraft` 草稿。草稿使用当前 Windows 用户的密钥加密，请在原电脑和原账户恢复。导出的 Word 文件含案件信息，请妥善保存。

## 开发

架构、草稿格式、Windows 构建、签名和测试命令见 [开发指南](docs/development.md)。

## 许可证

项目自有源码采用 MIT 许可证。分发源码的副本或实质性部分时，须保留版权声明和许可证文本。 [查看 LICENSE](LICENSE)

第三方依赖、资源和模板材料适用各自的许可证或授权条款。再分发 Windows 构建产物时，请遵守随包组件的分发条件。
