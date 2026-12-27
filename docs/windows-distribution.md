# Windows 发布包第三方许可说明

## 运行环境

应用面向 Windows x64，依赖系统安装的 Microsoft Visual C++ x64 Redistributable。若系统缺少运行库，请从微软下载安装后再启动应用。 [微软官方下载说明](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170)

## 随包组件

项目源码的 MIT 条款见同目录的 `LICENSE`。第三方组件的版本、内部文件 SHA-256、主 EXE SHA-256 与构建源提交 见 `windows-build.json`，许可证和版权声明见 `licenses/`。

| 组件 | 随包许可资料 |
| --- | --- |
| Qt Base 6.12.0 的库与插件 | `licenses/QtBase/` 中的 LGPLv3、GPLv3 文本及上游第三方署名 |
| PySide6 Essentials 与 Shiboken6 6.12.0 | `licenses/Qt-for-Python/` 中的 LGPLv3、GPLv3 文本及上游第三方署名 |
| CPython 3.12.10 与其随附组件 | `licenses/Python/` 中的 Python 安装发行版许可证（含 libffi、bzip2），以及 Expat、libmpdec、Unicode 字符数据、XZ Utils 和 zlib 的上游声明 |
| python-docx、lxml、typing_extensions | `licenses/` 中对应组件目录的上游许可证 |
| PyInstaller 启动器 | `licenses/pyinstaller/` 中的许可和启动器例外 |

本应用使用按 GNU 宽通用公共许可证第 3 版（LGPLv3）分发的 Qt、PySide6 与 Shiboken 库。用户可修改这些库，也可为调试库的修改而对应用进行逆向工程。 [LGPLv3 条款](https://doc.qt.io/qt-6.12/lgpl.html) · [PyInstaller 启动器例外](https://pyinstaller.org/en/stable/license.html)

CPython 附带组件的声明取自相应上游版本。 [Expat](https://github.com/python/cpython/blob/v3.12.10/Modules/expat/COPYING) · [libmpdec](https://github.com/python/cpython/blob/v3.12.10/Modules/_decimal/libmpdec/mpdecimal.h) · [Unicode 15.0.0](https://www.unicode.org/Public/15.0.0/ucd/ReadMe.txt) · [Unicode 许可](https://www.unicode.org/license.txt) · [XZ Utils](https://github.com/python/cpython-source-deps/blob/xz-5.2.5/COPYING) · [zlib](https://github.com/python/cpython-source-deps/blob/zlib-1.3.1/LICENSE)

## 图标和文书模板

应用图标由项目所有者生成并授权随项目发布。文书由项目源码生成。发布包中的 Word 模板为 python-docx 1.2.0 自带的空白 `default.docx`，随其 MIT 许可分发。 [python-docx 上游许可证](https://github.com/python-openxml/python-docx/blob/v1.2.0/LICENSE)

## LGPL 对应源码

发布 ZIP 的 `sources/` 随附以下上游源码压缩包和构建文件。本项目核对了库的版本及上游发布的 SHA-256，随包库二进制来自同版本的上游 Python wheel。

| 压缩包 | 对应组件 |
| --- | --- |
| `qtbase-everywhere-src-6.12.0.tar.xz` | Qt Base 6.12.0 库与插件 |
| `pyside-setup-everywhere-src-6.12.0.tar.xz` | PySide6 Essentials 与 Shiboken6 6.12.0 |

上游源码和校验值见 [Qt Base 6.12.0](https://download.qt.io/official_releases/qt/6.12/6.12.0/submodules/) 和 [Qt for Python 6.12.0](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/)。

## 替换 Qt 和 Qt for Python 库

1. 关闭应用，保留发布包原件，并解压一份到可写目录。
2. 使用对应源码构建与随包版本接口兼容的 Windows x64 库。将匹配版本的 Qt DLL、插件和 PySide6 绑定替换到 `_internal/PySide6/` 中的相同位置。替换 Shiboken 时，将兼容的 DLL 和 Python 扩展放到 `_internal/shiboken6/`。两个目录中的 `.py` 文件也可直接替换。
3. 启动该目录下的 `民事立案文书助手.exe`，确认更新后的库能正常运行。替换涉及共同依赖时，可将 ABI 兼容的库与插件整组更新。
