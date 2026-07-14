from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Cm, Pt


OUT_DIR = Path("outputs")
OUT_PATH = OUT_DIR / "北美改装品类筛选机制V1.0_阶段性评审_6页极简版.pptx"

BLUE = RGBColor(31, 78, 121)
DARK = RGBColor(31, 41, 55)
MID = RGBColor(75, 85, 99)
LIGHT = RGBColor(243, 247, 252)
LINE = RGBColor(210, 220, 232)
GREEN = RGBColor(46, 125, 50)
AMBER = RGBColor(180, 112, 24)
RED = RGBColor(160, 55, 55)


def set_run(run, size=18, bold=False, color=DARK, font="Microsoft YaHei"):
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def set_text(frame, text, size=18, bold=False, color=DARK, align=None):
    frame.clear()
    p = frame.paragraphs[0]
    if align is not None:
        p.alignment = align
    run = p.add_run()
    run.text = text
    set_run(run, size=size, bold=bold, color=color)
    return p


def add_textbox(slide, x, y, w, h, text, size=18, bold=False, color=DARK, align=None):
    box = slide.shapes.add_textbox(Cm(x), Cm(y), Cm(w), Cm(h))
    box.text_frame.word_wrap = True
    set_text(box.text_frame, text, size=size, bold=bold, color=color, align=align)
    return box


def add_title(slide, title, subtitle=""):
    add_textbox(slide, 1.0, 0.55, 22.5, 0.8, title, size=25, bold=True, color=BLUE)
    if subtitle:
        add_textbox(slide, 1.03, 1.38, 22.3, 0.55, subtitle, size=10.5, color=MID)
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Cm(1.0), Cm(2.04), Cm(22.6), Cm(0.03))
    line.fill.solid()
    line.fill.fore_color.rgb = LINE
    line.line.fill.background()


def add_footer(slide, page):
    add_textbox(slide, 1.0, 13.0, 18.0, 0.35, "Suncentauto 北美改装品类筛选 V1.0", size=8.5, color=MID)
    add_textbox(slide, 23.1, 13.0, 0.8, 0.35, str(page), size=8.5, color=MID, align=PP_ALIGN.RIGHT)


def add_bullet(slide, x, y, w, text, size=17, color=DARK, bullet_color=BLUE):
    dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Cm(x), Cm(y + 0.15), Cm(0.12), Cm(0.12))
    dot.fill.solid()
    dot.fill.fore_color.rgb = bullet_color
    dot.line.fill.background()
    add_textbox(slide, x + 0.32, y, w, 0.55, text, size=size, color=color)


def add_round_box(slide, x, y, w, h, title, body="", accent=BLUE):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Cm(x), Cm(y), Cm(w), Cm(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = LIGHT
    shape.line.color.rgb = LINE
    add_textbox(slide, x + 0.35, y + 0.25, w - 0.7, 0.45, title, size=15, bold=True, color=accent)
    if body:
        add_textbox(slide, x + 0.35, y + 0.82, w - 0.7, h - 1.0, body, size=11.5, color=DARK)
    return shape


def add_table(slide, x, y, w, h, headers, rows, widths=None, font_size=9.5):
    table_shape = slide.shapes.add_table(len(rows) + 1, len(headers), Cm(x), Cm(y), Cm(w), Cm(h))
    table = table_shape.table
    if widths:
        for idx, width in enumerate(widths):
            table.columns[idx].width = Cm(width)
    for c, header in enumerate(headers):
        cell = table.cell(0, c)
        cell.fill.solid()
        cell.fill.fore_color.rgb = BLUE
        set_text(cell.text_frame, header, size=font_size, bold=True, color=RGBColor(255, 255, 255), align=PP_ALIGN.CENTER)
    for r, row in enumerate(rows, 1):
        for c, val in enumerate(row):
            cell = table.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(255, 255, 255) if r % 2 else RGBColor(248, 250, 252)
            set_text(cell.text_frame, str(val), size=font_size, color=DARK)
    return table_shape


def add_kpi(slide, x, y, label, value, note=""):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Cm(x), Cm(y), Cm(4.3), Cm(1.35))
    shape.fill.solid()
    shape.fill.fore_color.rgb = LIGHT
    shape.line.color.rgb = LINE
    add_textbox(slide, x + 0.25, y + 0.18, 3.8, 0.42, value, size=21, bold=True, color=BLUE)
    add_textbox(slide, x + 0.25, y + 0.75, 3.8, 0.3, label, size=9.5, color=MID)
    if note:
        add_textbox(slide, x + 0.25, y + 1.05, 3.8, 0.25, note, size=7.5, color=MID)


def build():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    prs.slide_width = Cm(25.4)
    prs.slide_height = Cm(14.29)
    blank = prs.slide_layouts[6]

    # 1
    s = prs.slides.add_slide(blank)
    add_title(s, "北美改装品类筛选机制 V1.0 及首轮机会评审", "从市场机会池收敛到开品候选：PPT讲结论，系统看证据")
    add_textbox(s, 1.2, 2.65, 22.5, 1.0, "今天主要汇报筛选机制如何从市场机会池收敛到开品候选，系统只是承载和验证这套逻辑的工具。", size=20, bold=True, color=DARK)
    add_bullet(s, 2.1, 4.45, 19.0, "建立统一的北美改装品类机会筛选口径", size=18)
    add_bullet(s, 2.1, 5.55, 19.0, "基于当前样本池完成首轮品类排序和分层", size=18)
    add_bullet(s, 2.1, 6.65, 19.0, "确认下一阶段重点验证方向与待补信息", size=18)
    add_kpi(s, 2.1, 8.6, "品类机会池", "25")
    add_kpi(s, 7.0, 8.6, "样品ASIN", "1,584")
    add_kpi(s, 11.9, 8.6, "产品库ASIN", "87")
    add_kpi(s, 16.8, 8.6, "评分体系", "V1.0 + Hill")
    add_footer(s, 1)

    # 2
    s = prs.slides.add_slide(blank)
    add_title(s, "筛选漏斗", "系统不直接给出开品结论，而是把机会逐层收敛")
    layers = [
        ("市场机会池", "收集 Amazon / Market / 产品观察线索"),
        ("Hill 六项标准快速初筛", "判断市场规模、壁垒、竞争结构"),
        ("多维指标深度诊断", "解释为什么值得看、风险在哪里"),
        ("产品与业务可行性过滤", "供应链、适配、合规、渠道及部门边界"),
        ("开品验证", "询价、样品、利润、GMV 预估"),
    ]
    y = 2.65
    widths = [18.4, 16.3, 14.2, 12.1, 10.0]
    for idx, ((title, body), width) in enumerate(zip(layers, widths)):
        x = 3.7 + idx * 0.55
        add_round_box(s, x, y + idx * 1.78, width, 1.25, title, body, accent=BLUE if idx < 2 else DARK)
        if idx < len(layers) - 1:
            add_textbox(s, 12.2, y + idx * 1.78 + 1.22, 1.0, 0.45, "↓", size=20, bold=True, color=BLUE, align=PP_ALIGN.CENTER)
    add_footer(s, 2)

    # 3
    s = prs.slides.add_slide(blank)
    add_title(s, "评分机制如何迭代", "两套标准放在不同筛选阶段，并存而不互相替代")
    add_round_box(
        s, 1.4, 2.8, 10.8, 6.2,
        "原多维评分体系 V1.0",
        "优点：拆解完整、原因可追溯。\n\n问题：指标偏多，前置筛选效率低。\n\n当前用途：候选品类的深度诊断，用来回答“为什么值得看、缺什么证据”。",
        accent=BLUE,
    )
    add_round_box(
        s, 13.1, 2.8, 10.8, 6.2,
        "Hill 判定标准",
        "优点：简洁，符合业务经验，排序更接近前置筛选预期。\n\n当前用途：第一层快速筛选，用来判断“是否值得进入下一步验证”。",
        accent=GREEN,
    )
    add_textbox(s, 2.1, 10.15, 21.2, 0.9, "V1.0 负责解释与追溯，Hill 负责快速筛选与排序；两者并存，不互相替代。", size=20, bold=True, color=BLUE, align=PP_ALIGN.CENTER)
    add_footer(s, 3)

    # 4
    s = prs.slides.add_slide(blank)
    add_title(s, "当前结果总览", "只看分层结论，详细分数和字段在系统中展开")
    headers = ["品类方向", "Hill初筛", "主要机会", "关键风险", "当前建议"]
    rows = [
        ["AFM / Range Disabler", "B / 75", "容量大、CR3适中、FBA基础好", "电子件定位与合规边界", "深入验证"],
        ["Transmission Cooler", "B / 74", "容量与评论壁垒较好", "适配和安装复杂度", "深入验证"],
        ["Multifunction Switches", "B / 73", "规模大、样本完整", "OEM替换属性强", "继续观察"],
        ["Exhaust Headers", "B / 71", "明确改装属性、星级空间好", "适配、排放、物流", "找单一切口"],
        ["Wheel Spacers", "B / 67", "市场容量大、FBA占比高", "安全责任和同质化", "谨慎验证"],
        ["Performance Carburetors", "D / 38", "高客单价，产品逻辑清晰", "样本少、集中度高", "不按高分推进"],
    ]
    add_table(s, 1.0, 2.65, 23.4, 7.0, headers, rows, widths=[4.4, 2.2, 5.6, 5.4, 3.8], font_size=8.6)
    add_textbox(s, 1.2, 10.35, 22.5, 0.55, "结论：高分只代表进入下一层验证，不等于直接立项；低分但产品逻辑清晰的品类可作为观察样本保留。", size=15.5, bold=True, color=DARK)
    add_footer(s, 4)

    # 5
    s = prs.slides.add_slide(blank)
    add_title(s, "重点案例：用产品逻辑解释评分", "评分用于筛选，产品判断用于决定是否推进")
    add_round_box(
        s, 1.2, 2.65, 11.1, 7.7,
        "案例 A：Exhaust Headers",
        "用户为什么买：提升排气效率、声浪和发动机响应。\n\n安装位置：排气系统前段，连接发动机排气侧。\n\n数据说明：Hill 评分靠前，评论壁垒低，改装属性明确。\n\n机会：可以从特定车型/发动机平台切入。\n\n风险：排放合规、安装难度、体积物流和售后责任。",
        accent=BLUE,
    )
    add_round_box(
        s, 13.1, 2.65, 11.1, 7.7,
        "案例 B：Performance Carburetors",
        "用户为什么买：老车/高性能发动机调校和替换升级。\n\n安装位置：燃油供给系统，与进气和点火调校关联。\n\n数据说明：客单价高，但当前样本容量和集中度不支持直接推进。\n\n机会：适合沉淀产品认知和供应链线索。\n\n风险：高分不等于立项，低分也不等于完全放弃。",
        accent=AMBER,
    )
    add_textbox(s, 2.0, 11.05, 21.5, 0.6, "这一页的目的：把“月销量不错”升级为“用户为什么买、装在哪里、我们能否做”。", size=16, bold=True, color=BLUE, align=PP_ALIGN.CENTER)
    add_footer(s, 5)

    # 6
    s = prs.slides.add_slide(blank)
    add_title(s, "本次会议需要确认的事项", "本次不直接决定量产立项，而是决定哪些方向进入下一阶段验证")
    cards = [
        ("01", "确认筛选机制", "是否认可 V1.0 作为北美改装品类前置筛选机制。"),
        ("02", "确认验证方向", "确认 1 个优先验证方向 + 1 个备选方向。"),
        ("03", "确认补充事项", "供应商、成本、适配、合规、渠道与部门边界。"),
    ]
    for idx, (num, title, body) in enumerate(cards):
        x = 1.6 + idx * 7.55
        shape = slide_shape = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Cm(x), Cm(3.15), Cm(6.65), Cm(4.15))
        shape.fill.solid()
        shape.fill.fore_color.rgb = LIGHT
        shape.line.color.rgb = LINE
        add_textbox(s, x + 0.35, 3.55, 1.0, 0.6, num, size=22, bold=True, color=BLUE)
        add_textbox(s, x + 0.35, 4.35, 5.8, 0.55, title, size=17, bold=True, color=DARK)
        add_textbox(s, x + 0.35, 5.25, 5.8, 1.4, body, size=13.5, color=MID)
    add_textbox(s, 2.0, 8.7, 21.5, 1.2, "建议会后输出一句话结论：某方向因为什么原因，通过补充供应商、成本、适配和风险信息，进入正式样品验证。", size=18, bold=True, color=BLUE, align=PP_ALIGN.CENTER)
    add_textbox(s, 2.2, 10.65, 21.0, 0.6, "系统演示路径：Hill评分结果页 → 品类总览 → 一个重点品类详情 → 多维诊断证据。", size=13.5, color=MID, align=PP_ALIGN.CENTER)
    add_footer(s, 6)

    prs.save(OUT_PATH)
    return OUT_PATH


if __name__ == "__main__":
    print(build())
