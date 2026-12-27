# File: views/help_dialog.py
# Purpose: In-app usage guide for the filing wizard.
# Encoding: UTF-8
"""The shared "使用说明" dialog.

The guide is intentionally read-only and uses the same restrained visual
language as the rest of the wizard. It explains the eight supported case
categories, the suggested filling order and the points that must be checked
before filing, without turning any of them into a legal conclusion.
"""

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from views.theme import SECONDARY_BUTTON, SPACING_MD

HELP_HTML = """
<style>
    h2 { margin: 0 0 8px 0; }
    h3 { margin: 18px 0 6px 0; }
    p, li { line-height: 1.7; }
    ul, ol { margin-top: 4px; margin-bottom: 8px; }
</style>
<h2>使用说明</h2>
<p>本工具用于辅助整理民事立案材料。请按向导逐步填写，并在生成后逐项核对文书内容。</p>

<h3>一、适用案由与输出</h3>
<ul>
    <li>当前支持八类案由：民间借贷、买卖合同、物业服务合同、劳动报酬／工资追索、离婚析产／抚养费、租赁合同、抚养费纠纷、劳务合同纠纷（个人提供劳务报酬追索）。</li>
    <li>按案件类型和劳动程序阶段生成可编辑 Word 初稿：民事案件为民事起诉状、证据清单、送达地址确认书；劳动争议在申请仲裁前为劳动仲裁申请书、证据清单。</li>
    <li>文书内容由您填写的结构化信息生成；如模板未覆盖您的请求或事实，可在案情页的“补充内容”中填写，补充内容会原样追加。</li>
    <li>可在各页顶部使用“常用档案”手动保存并一键填入常用当事人、委托代理人与常用法院名称；档案使用当前 Windows 用户 DPAPI 加密保存于本机，支持在弹窗中随时“删除全部档案”。</li>
    <li>在“核对与导出”页提供基于《诉讼费用交纳办法》（第 13、15、16 条）的诉讼费只读参考（含简易程序减半及劳动/离婚/抚养费分流提示），仅作参考，不写入文书或草稿，实际金额以受诉法院核定为准。</li>
    <li>在“核对与导出”页可选开启第 4 文书《财产保全申请书（诉讼中）》（默认关闭）：仅限随民事起诉状向同一受诉法院同步提交（不含诉前保全及劳动仲裁前阶段），内含《诉讼费用交纳办法》第 14 条第 2 项保全费只读试算（每件 5,000 元封顶）及《民事诉讼法》第 108 条错误保全赔偿风险提示。</li>
    <li>每方当事人最多 20 人、证据清单最多 50 条。超长文字按提示修正，原文不会被截断；草稿总内容最多 512 KiB，保存失败时保留当前填写和原文件。无法无损填入的旧草稿或档案不会覆盖当前内容。完整日期与金额输入不合格式时，先核对修正再生成。</li>
    <li>最终内容和修改请以导出的 Word 文件为准，并逐项核对。</li>
</ul>

<h3>二、建议填写顺序</h3>
<ol>
    <li>选择案由。</li>
    <li>填写申请人／原告、被申请人／被告及可选的委托代理人。</li>
    <li>填写案情事实、请求和接收机关（法院，或劳动仲裁的仲裁委员会）。</li>
    <li>系统建议不是已取得的证据。仅将本人确有、愿意列入的材料记录在清单中：可“添加本人证据（列入）”，或选择待确认行后点击“确认选中列入”；全部待确认材料均确有并愿意列入时，才使用“确认全部列入”。修改建议文字不会自动确认。勾选关联候选也不等于列入，需“确认并添加选中关联证据”。可“撤销选中确认”保留内容但不列入，或选中一行“查看全文”。证明目的只是拟证明的内容，不代表事实已证实或法院已采信。</li>
    <li>在“核对与导出”页先处理阻止生成的必需问题，再人工核对普通提醒、文书件数、当事人、金额、证据、送达地址及保存位置。预览为近似效果，请打开生成的 Word 文件检查实际排版。修改后既有成功结果仍是历史文件，不代表当前修改已生成；失败时请按提示核对保存位置及可能的残余临时文件。</li>
    <li>开启保全时请明确勾选被保全人。若仅在手填内容中提出金钱给付请求，需在保全配置中核对确认。返回上一步或重新打开草稿后需再次确认。</li>
</ol>

<h3>三、提交前重点核对</h3>
<ul>
    <li>当事人姓名／名称、证件号码、住所地和联系电话是否准确。</li>
    <li>住所地会影响管辖和送达，请按省、市、区、街道、门牌号填写。</li>
    <li>管辖法院或仲裁机构、案由和请求是否与实际情况一致。</li>
    <li>借款本金（单笔或多笔分次出借明细合计）、利率、欠款期间、物业费、抚养费等金额是否经过人工复核（多笔出借与存在还款时不自动暂计利息或分配冲抵顺序；涉及保证人时须显式确认一般保证／连带保证与保证期间，系统不代为推定）。</li>
    <li>证据名称、证明目的和原件是否齐全；证据清单是否需要补充或删除。</li>
    <li>劳动争议支持员工侧追索欠薪、加班费、未签书面劳动合同二倍工资差额、经济补偿金（N）／违法解除赔偿金（2N，互斥）及未休带薪年休假工资；N／2N 封顶标准及金额须由使用者核对后自行确认。</li>
    <li>买卖合同买受人路径仅支持动产货物买卖纠纷（交货、解约、退货退款、质量减价与违约金），不支持房屋／不动产买卖，质量瑕疵情形请核对检验期异议通知（《民法典》第621条）。</li>
    <li>劳动争议案件请如实选择仲裁程序状态和原告身份。</li>
    <li>如已向法院预交财产保全申请费，可核对是否归入诉讼费用由败诉方负担，避免与末尾诉讼费请求重复主张；第三方保全担保／保险费须结合合同约定及实付凭证审慎核对。</li>
</ul>

<h3>四、劳动报酬案件的特别提示</h3>
<p>
    劳动争议通常需要先经过劳动仲裁。本工具在“尚未申请劳动仲裁”阶段生成劳动者一方的劳动仲裁申请书与证据清单；
    在其他阶段，只对符合法定起诉条件、且原告为劳动者（员工方）的状态生成起诉状。
    用人单位作为申请人／原告、程序进行中或其他不确定状态会被阻止，并说明原因。
    该限制是本工具员工方模板的产品边界，不否定用人单位依法享有的权利；相关情形请另行准备文书或咨询专业人士。
</p>

<h3>五、免责声明</h3>
<p>
    本工具生成的是辅助整理的可编辑初稿，不构成法律意见，也不能替代律师、仲裁机构或人民法院的专业判断。
    文书中的事实、金额、证据、管辖法院、程序前置条件和当地最新要求，均需由使用者自行核对。
    使用者应对填写内容的真实性、合法性负责；复杂案件、涉及重大权益或特殊情形，请咨询专业律师。
</p>
"""


class HelpDialog(QDialog):
    """A scrollable, read-only usage guide."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("使用说明")

        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING_MD)

        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(False)
        self.browser.setReadOnly(True)
        self.browser.setAccessibleName("使用说明内容")
        self.browser.setAccessibleDescription("民事立案文书助手的使用说明与免责声明")
        self.browser.document().setDocumentMargin(12)
        self.browser.setHtml(HELP_HTML)
        layout.addWidget(self.browser)

        close_btn = QPushButton("关闭")
        close_btn.setObjectName(SECONDARY_BUTTON)
        close_btn.setAccessibleName("关闭使用说明")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

        # Keep the dialog inside the available screen, including on high-DPI or
        # small displays; the content itself scrolls.
        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None and available.isValid():
            self.resize(
                min(860, int(available.width() * 0.82)),
                min(680, int(available.height() * 0.82)),
            )
        else:
            self.resize(820, 620)
