"""生成最终验收 PPT（docs/final-acceptance.pptx）与图表（docs/ppt-assets/）。

用法：python3 scripts/make_ppt.py
依赖：python-pptx、matplotlib、numpy 及中文字体（Noto Sans CJK / 微软雅黑 / PingFang / Hiragino）。
实验数字来自 docs/evaluation-results.md、docs/evaluation-results-desktop.md 与 docs/run-2026-12-23.md。
"""

from __future__ import annotations

import os
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import numpy as np
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(ROOT, "docs", "ppt-assets")
OUT = os.path.join(ROOT, "docs", "final-acceptance.pptx")

FONT = "Microsoft YaHei"
CODE_FONT = "Consolas"
INK = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x64, 0x74, 0x8B)
NAVY = RGBColor(0x14, 0x3A, 0x6B)
TEAL = RGBColor(0x1F, 0x8A, 0x8A)
ORANGE = RGBColor(0xE0, 0x8A, 0x1E)
RED = RGBColor(0xC0, 0x39, 0x2B)
LIGHT = RGBColor(0xF1, 0xF5, 0xF9)
LIGHT2 = RGBColor(0xE6, 0xF2, 0xF1)
AMBER_BG = RGBColor(0xFD, 0xF3, 0xE3)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BORDER = RGBColor(0xD3, 0xDC, 0xE6)

# ---------- facts (measured, 2026-12-23) ----------
F = {
    "users": 10000,
    "articles": 10000,
    "reads": 1_000_000,
    "hdfs_files": 40507,
    "hdfs_mb": 748,
    "beijing": 6024,
    "hongkong": 3976,
    "science": 4526,
    "technology": 5474,
    "load": {
        "users_s": 0.1,
        "articles_s": 390.9,
        "reads_s": 9.5,
        "other_s": 18.9,  # 索引创建与初始化（419.4 - 0.1 - 390.9 - 9.5）
        "total_s": 419.4,
        "hdfs_ok": 38098,
    },
    "e1": {"routed": (52.5, 59.9, 63.7), "fanout": (70.9, 72.0, 123.1)},
    "e2": {"articles": (39.1, 12.3), "userreads": (106.4, 59.9)},
    "e3": (57.7, 60.0, 67.6),
    "e4": (62.8, 24.4),
    "e5": (200.3, 22.2, 117, 18, 4),
    "od": {
        "copy_s": 552.3,
        "hdfs_files": 40507,
        "hdfs_bytes": 748280245,
        "docs": 1_039_191,
        "restore_s": 4.6,
        "total_s": 654.9,
    },
}


def _setup_fonts() -> None:
    for p in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    ):
        if os.path.exists(p):
            fm.fontManager.addfont(p)

    available = {f.name for f in fm.fontManager.ttflist}
    preferred = [
        "Noto Sans CJK SC",
        "Noto Sans CJK JP",
        "Microsoft YaHei",
        "Hiragino Sans GB",
        "PingFang SC",
        "Heiti SC",
        "SimHei",
        "STHeiti",
        "Arial Unicode MS",
    ]
    chosen = next((name for name in preferred if name in available), None)
    if chosen is None:
        cjk = sorted(name for name in available if "Noto Sans CJK" in name)
        chosen = cjk[0] if cjk else "DejaVu Sans"
    plt.rcParams["font.family"] = [chosen, "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False


# ---------- charts ----------
def make_charts() -> dict[str, str]:
    _setup_fonts()
    os.makedirs(ASSETS, exist_ok=True)
    out: dict[str, str] = {}
    for fn in ("chart-e1.png", "chart-e2.png", "chart-e4e5.png", "chart-load.png"):
        out[fn] = os.path.join(ASSETS, fn)

    # E1
    labels = ["均值", "p50", "p95"]
    r, f = F["e1"]["routed"], F["e1"]["fanout"]
    x = np.arange(3)
    w = 0.36
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.grid(axis="y", alpha=0.25, linestyle="--")
    ax.set_axisbelow(True)
    b1 = ax.bar(x - w / 2, r, w, label="定向路由", color="#143A6B")
    b2 = ax.bar(x + w / 2, f, w, label="fan-out", color="#E08A1E")
    ax.bar_label(b1, fmt="%.1f", fontsize=9, padding=2)
    ax.bar_label(b2, fmt="%.1f", fontsize=9, padding=2)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("延迟 (ms)")
    ax.set_title("E1 定向路由 vs fan-out（GET /users，limit=20，n=100）", fontsize=11, pad=8)
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, 142)
    fig.tight_layout()
    fig.savefig(out["chart-e1.png"], dpi=220)
    plt.close(fig)

    # E2
    ma, ha = F["e2"]["articles"]
    mu, hu = F["e2"]["userreads"]
    x = np.arange(2)
    w = 0.34
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.grid(axis="y", alpha=0.25, linestyle="--")
    ax.set_axisbelow(True)
    b1 = ax.bar(x - w / 2, [ma, mu], w, label="cache miss（冷）", color="#E08A1E")
    b2 = ax.bar(x + w / 2, [ha, hu], w, label="cache hit（热）", color="#1F8A8A")
    ax.bar_label(b1, fmt="%.1f", fontsize=9, padding=2)
    ax.bar_label(b2, fmt="%.1f", fontsize=9, padding=2)
    ax.set_xticks(x)
    ax.set_xticklabels(["/articles/{aid}", "/userreads/{uid}"])
    ax.set_ylabel("p50 延迟 (ms)")
    ax.set_title("E2 cache-aside：miss → hit（第二轮命中率 100%）", fontsize=11, pad=8)
    ax.annotate(
        "3.18×",
        (0, ma),
        xytext=(0, ma + 18),
        ha="center",
        fontsize=11,
        color="#1F8A8A",
        fontweight="bold",
    )
    ax.annotate(
        "1.78×",
        (1, mu),
        xytext=(1, mu + 18),
        ha="center",
        fontsize=11,
        color="#1F8A8A",
        fontweight="bold",
    )
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, 148)
    fig.tight_layout()
    fig.savefig(out["chart-e2.png"], dpi=220)
    plt.close(fig)

    # E4 + E5
    pop, ranks, _, _, _ = F["e5"]
    fig, (a1, a2) = plt.subplots(
        1, 2, figsize=(9.6, 3.05), gridspec_kw={"width_ratios": [1, 1.38]}
    )
    for ax in (a1, a2):
        ax.grid(axis="y", alpha=0.25, linestyle="--")
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    b = a1.bar(["POST /users", "POST /reads"], list(F["e4"]), width=0.48, color=["#143A6B", "#1F8A8A"])
    a1.bar_label(b, fmt="%.1f", fontsize=10, padding=2)
    a1.set_ylabel("ops/s")
    a1.set_title("E4 写入吞吐（100 次串行写，KVM）", fontsize=10.5, pad=8)
    a1.set_ylim(0, 80)

    b = a2.bar(
        ["populate-beread\n(1M reads → 10K 文章)", "compute-ranks\n(117/18/4 期榜单)"],
        [pop, ranks],
        width=0.44,
        color=["#E08A1E", "#1F8A8A"],
    )
    a2.bar_label(b, fmt="%.1f s", fontsize=10, padding=2)
    a2.set_ylabel("应用侧耗时 (s)")
    a2.set_title("E5 聚合管道下推（Mongo 侧 $group/$addToSet/$project）", fontsize=10.5, pad=8)
    a2.set_ylim(0, 250)
    fig.tight_layout()
    fig.savefig(out["chart-e4e5.png"], dpi=220)
    plt.close(fig)

    # load timeline (sums to exact 419.4s; fig.legend at bottom avoids any overlap)
    L = F["load"]
    fig, ax = plt.subplots(figsize=(8.6, 2.45))
    parts = [
        ("用户 10K (0.1s)", L["users_s"], "#143A6B"),
        ("文章 10K + HDFS 上传 (390.9s，首轮 38 098/40 507 文件)", L["articles_s"], "#E08A1E"),
        ("Read 1M (9.5s)", L["reads_s"], "#1F8A8A"),
        ("索引与初始化 (18.9s)", L["other_s"], "#64748B"),
    ]
    left = 0.0
    for name, val, c in parts:
        ax.barh([0], [val], left=left, color=c, height=0.52, label=name)
        if val > 25:
            ax.text(
                left + val / 2,
                0,
                f"{val:.1f}s",
                ha="center",
                va="center",
                color="white",
                fontsize=10.5,
                fontweight="bold",
            )
        left += val
    ax.set_xlim(0, left * 1.02)
    ax.set_ylim(-0.5, 0.5)
    ax.set_yticks([])
    ax.set_xlabel("加载耗时 (s)", labelpad=4)
    ax.set_title(
        f"全量加载分解：总耗时 {L['total_s']:.1f} s（KVM 实测；后续 repair_hdfs.py 补传后 fsck HEALTHY）",
        fontsize=10.5,
        pad=10,
    )
    ax.spines[["top", "right", "left"]].set_visible(False)
    fig.subplots_adjust(top=0.80, bottom=0.48, left=0.03, right=0.98)
    handles, leg_labels = ax.get_legend_handles_labels()
    fig.legend(
        handles,
        leg_labels,
        loc="lower center",
        bbox_to_anchor=(0.5, 0.02),
        frameon=False,
        fontsize=8.8,
        ncol=2,
        columnspacing=1.6,
    )
    fig.savefig(out["chart-load.png"], dpi=220)
    plt.close(fig)
    return out


# ---------- pptx helpers ----------
def set_font(run, size=16, bold=False, color=INK, italic=False, font_name=FONT) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    run.font.name = font_name
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", FONT)


_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def txt(
    slide,
    left,
    top,
    width,
    height,
    text,
    size=16,
    bold=False,
    color=INK,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    line_spacing=1.15,
    space_after=4,
):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.02)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        if line.startswith("• "):
            rb = p.add_run()
            rb.text = "▸ "
            set_font(rb, size=size, bold=True, color=TEAL if color != WHITE else RGBColor(0x9F, 0xD8, 0xD4))
            line = line[2:]
        pos = 0
        for m in _INLINE_RE.finditer(line):
            if m.start() > pos:
                r = p.add_run()
                r.text = line[pos : m.start()]
                set_font(r, size=size, bold=bold, color=color)
            tok = m.group(0)
            r = p.add_run()
            if tok.startswith("**"):
                r.text = tok[2:-2]
                set_font(r, size=size, bold=True, color=color)
            else:
                r.text = tok[1:-1]
                set_font(r, size=max(size - 0.5, 8.5), bold=bold, color=NAVY, font_name=CODE_FONT)
            pos = m.end()
        if pos < len(line) or not line:
            r = p.add_run()
            r.text = line[pos:]
            set_font(r, size=size, bold=bold, color=color)
    return box


def rect(
    slide,
    left,
    top,
    width,
    height,
    fill=LIGHT,
    line=BORDER,
    shape=MSO_SHAPE.ROUNDED_RECTANGLE,
    radius=0.08,
):
    s = slide.shapes.add_shape(shape, Inches(left), Inches(top), Inches(width), Inches(height))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(0.75)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        try:
            s.adjustments[0] = radius
        except Exception:
            pass
    s.shadow.inherit = False
    return s


def label_box(
    slide,
    left,
    top,
    width,
    height,
    title,
    body="",
    fill=LIGHT,
    line=BORDER,
    title_color=NAVY,
    title_size=13,
    body_size=10.5,
    body_align=PP_ALIGN.CENTER,
    title_align=PP_ALIGN.CENTER,
    line_spacing=1.12,
    space_after=3,
):
    rect(slide, left, top, width, height, fill=fill, line=line)
    pad = 0.16 if body_align == PP_ALIGN.LEFT else 0.10
    txt(
        slide,
        left + pad,
        top + 0.08,
        width - 2 * pad,
        0.32,
        title,
        size=title_size,
        bold=True,
        color=title_color,
        align=title_align,
        space_after=0,
    )
    if body:
        txt(
            slide,
            left + pad,
            top + 0.42,
            width - 2 * pad,
            height - 0.48,
            body,
            size=body_size,
            color=INK,
            align=body_align,
            line_spacing=line_spacing,
            space_after=space_after,
        )


def arrow(slide, x1, y1, x2, y2, color=MUTED, width_pt=1.5, both=False, dashed=False):
    c = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    c.line.color.rgb = color
    c.line.width = Pt(width_pt)
    ln = c.line._get_or_add_ln()
    if dashed:
        prst = OxmlElement("a:prstDash")
        prst.set("val", "dash")
        ln.append(prst)
    tail = OxmlElement("a:tailEnd")
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    ln.append(tail)
    if both:
        head = OxmlElement("a:headEnd")
        head.set("type", "triangle")
        head.set("w", "med")
        head.set("len", "med")
        ln.append(head)
    return c


def header(slide, num: str, title: str, sub: str = "") -> None:
    rect(slide, 0, 0, 0.14, 7.5, fill=NAVY, line=None, shape=MSO_SHAPE.RECTANGLE)
    txt(slide, 0.55, 0.30, 9.6, 0.3, num, size=11, bold=True, color=TEAL, space_after=0)
    txt(slide, 0.55, 0.56, 12.4, 0.58, title, size=24, bold=True, color=INK, space_after=0)
    if sub:
        txt(slide, 0.55, 1.13, 12.3, 0.35, sub, size=11.5, color=MUTED, space_after=0)
    rect(
        slide,
        0.55,
        1.52 if sub else 1.32,
        12.25,
        0.02,
        fill=BORDER,
        line=None,
        shape=MSO_SHAPE.RECTANGLE,
    )


def footer(slide, page: int) -> None:
    txt(
        slide,
        0.55,
        7.12,
        8.5,
        0.25,
        "分布式数据库课程项目验收 · Ylmy21/ddb-distributed-dbms",
        size=8.5,
        color=MUTED,
        space_after=0,
    )
    txt(
        slide,
        11.9,
        7.12,
        0.9,
        0.25,
        f"{page:02d}",
        size=9,
        color=MUTED,
        align=PP_ALIGN.RIGHT,
        space_after=0,
    )


def table(
    slide,
    data,
    left,
    top,
    width,
    height,
    col_widths=None,
    header_fill=NAVY,
    font_size=12,
    header_size=12,
    first_col_bold=False,
    row_heights=None,
    align_center_from=1,
):
    rows, cols = len(data), len(data[0])
    shp = slide.shapes.add_table(
        rows, cols, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    tbl = shp.table
    if col_widths:
        total = sum(col_widths)
        for i, cw in enumerate(col_widths):
            tbl.columns[i].width = Inches(width * cw / total)
    if row_heights:
        for i, rh in enumerate(row_heights):
            tbl.rows[i].height = Inches(rh)
    for ri, row in enumerate(data):
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text = ""
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if ci >= align_center_from else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = str(val)
            if ri == 0:
                set_font(r, size=header_size, bold=True, color=WHITE)
                cell.fill.solid()
                cell.fill.fore_color.rgb = header_fill
            else:
                set_font(r, size=font_size, bold=(first_col_bold and ci == 0), color=INK)
                cell.fill.solid()
                cell.fill.fore_color.rgb = WHITE if ri % 2 else LIGHT
    return tbl


# ---------- slides ----------
def build() -> str:
    charts = make_charts()
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    page = 0

    def slide(num, title, sub=""):
        nonlocal page
        page += 1
        s = prs.slides.add_slide(blank)
        header(s, num, title, sub)
        footer(s, page)
        return s

    # 01 cover
    page += 1
    s = prs.slides.add_slide(blank)
    rect(s, 0, 0, 13.333, 7.5, fill=RGBColor(0x0F, 0x2C, 0x52), line=None, shape=MSO_SHAPE.RECTANGLE)
    rect(s, 0, 0, 0.22, 7.5, fill=TEAL, line=None, shape=MSO_SHAPE.RECTANGLE)
    txt(
        s,
        0.95,
        1.35,
        11.6,
        0.4,
        "分布式数据库系统 · 课程项目最终验收",
        size=14,
        color=RGBColor(0x9F, 0xD8, 0xD4),
    )
    txt(
        s,
        0.95,
        1.85,
        11.8,
        1.9,
        "分片目录驱动的多 DBMS\n分布式阅读数据系统",
        size=40,
        bold=True,
        color=WHITE,
        line_spacing=1.08,
    )
    txt(
        s,
        0.95,
        4.05,
        11.6,
        0.8,
        "五表按规则分片 · 应用层路由 · 副本集热备 · 弹性扩缩容 · 跨中心迁移（O-d）· 实测评估",
        size=14.5,
        color=RGBColor(0xC9, 0xD8, 0xEA),
    )
    rect(s, 0.95, 5.10, 5.4, 0.02, fill=RGBColor(0x3E, 0x5C, 0x82), line=None, shape=MSO_SHAPE.RECTANGLE)
    txt(s, 0.95, 5.32, 8.5, 0.4, "团队：王浩然（lead）、袁琳", size=14, color=WHITE)
    txt(s, 0.95, 5.76, 8.5, 0.4, "仓库：Ylmy21/ddb-distributed-dbms", size=12, color=RGBColor(0x9F, 0xB5, 0xD0))
    txt(s, 0.95, 6.52, 8.5, 0.4, "2026-12-23", size=12, color=RGBColor(0x9F, 0xB5, 0xD0))

    # 02 requirements & design
    s = slide(
        "01 · 需求与设计",
        "五张表按业务规则分片，路由决策全部来自目录",
        "必做 (1)–(6) + 可选 O-a/b/c/d（热备容错、在线扩容、摘除节点、跨中心迁移）全部交付",
    )
    data = [
        ["表", "分片规则", "落点"],
        ["User", "region", "Beijing → DBMS1；HongKong → DBMS2"],
        ["Article", "category（science 双副本）", "science → DBMS1 + DBMS2；technology → DBMS2"],
        ["Read", "uid 的 region（随用户）", "Beijing → DBMS1；HongKong → DBMS2"],
        ["Be-Read", "aid 的 category（随文章）", "science → DBMS1 + DBMS2；technology → DBMS2"],
        ["Popular-Rank", "temporalGranularity", "daily → DBMS1；weekly / monthly → DBMS2"],
    ]
    table(
        s,
        data,
        0.55,
        1.78,
        7.65,
        3.42,
        col_widths=[1.35, 2.35, 3.95],
        font_size=11,
        header_size=12,
        first_col_bold=True,
        row_heights=[0.42] + [0.60] * 5,
        align_center_from=99,
    )
    txt(
        s,
        0.55,
        5.38,
        7.65,
        1.45,
        "**非结构化数据**：每篇文章含 1 个 text + 1–5 张图片，5% 带视频；表内仅存文件名，载荷统一存 HDFS（WebHDFS）。\n"
        "**派生数据**：Be-Read（按文章聚合阅读行为）与 Popular-Rank（日/周/月 Top-5 榜单）由聚合管线下推生成，写回对应分片。",
        size=11.5,
        color=INK,
        line_spacing=1.22,
    )
    label_box(
        s,
        8.48,
        1.78,
        4.32,
        1.55,
        "必做 (1)–(6)",
        "五表分片加载 · 非结构化入 HDFS\n目录驱动路由 · 分布式 join · Redis 缓存\n聚合榜单计算 · 实时监控面板",
        fill=LIGHT2,
        title_color=TEAL,
        body_size=10.5,
    )
    label_box(
        s,
        8.48,
        3.48,
        4.32,
        1.55,
        "可选 O-a / b / c / d（全完成）",
        "O-a 副本集热备容错（自动切主）\nO-b 在线扩容（DBMS3 接管）\nO-c 摘除节点 · O-d 跨中心迁移",
        fill=LIGHT,
        title_color=NAVY,
        body_size=10.5,
    )
    label_box(
        s,
        8.48,
        5.18,
        4.32,
        1.65,
        "交付物",
        "完整源码 + 英文论文报告 `docs/report.md`\n操作手册 `docs/manual.md` · 验收 PPT\n评估套件 `bench.py` · 随机测试 `fuzz.py`",
        fill=AMBER_BG,
        title_color=ORANGE,
        body_size=10.5,
    )

    # 03 architecture (clean 4-column layout, zero overlapping connectors)
    s = slide(
        "02 · 系统架构",
        "应用层路由 + 元数据目录 + 每 DBMS 副本集 + HDFS + 自建监控",
        "所有路由与存储定位均读 ddb_meta（nodes / fragments / stores），目录变更后写即失效（读 10s TTL）",
    )
    # Col 1: Client
    label_box(
        s,
        0.48,
        2.35,
        1.65,
        1.45,
        "客户端 / 控制台",
        "浏览器 Web UI\nSwagger / curl\n实时监控面板",
        fill=LIGHT,
        body_size=10,
    )
    # Col 2: App layer + Catalog + Redis
    label_box(
        s,
        2.50,
        1.75,
        3.20,
        2.55,
        "FastAPI 应用层",
        "Router（目录驱动分片路由）\nCRUD · 分布式 Join · 聚合下推\nWebHDFS 读写 · 2s 监控采样线程\n弹性运维接口（O-b / O-c / O-d）",
        fill=LIGHT2,
        title_color=TEAL,
        body_size=10.5,
        line_spacing=1.22,
    )
    label_box(
        s,
        2.50,
        4.75,
        1.54,
        1.35,
        "ddb_meta 目录",
        "nodes · fragments\nstores（寄宿 rs0）",
        fill=AMBER_BG,
        title_color=ORANGE,
        title_size=11.5,
        body_size=9.5,
    )
    label_box(
        s,
        4.16,
        4.75,
        1.54,
        1.35,
        "Redis 缓存",
        "cache-aside\nrequirepass 鉴权",
        fill=LIGHT,
        title_size=11.5,
        body_size=9.5,
    )
    # Col 3: DC1 Storage tier
    label_box(
        s,
        6.20,
        1.75,
        3.10,
        1.00,
        "DBMS1（MongoDB · rs0）",
        "北京用户 / 读 · science 副本 · daily 榜",
        fill=LIGHT,
        title_size=11.5,
        body_size=9.5,
    )
    label_box(
        s,
        6.20,
        2.92,
        3.10,
        1.00,
        "DBMS2（MongoDB · rs1）",
        "香港用户 / 读 · 全部文章 · 周/月榜",
        fill=LIGHT,
        title_size=11.5,
        body_size=9.5,
    )
    label_box(
        s,
        6.20,
        4.09,
        3.10,
        0.92,
        "DBMS3（O-b 可选扩容）",
        "mongo3a · 扩容后接管 technology 分片",
        fill=LIGHT,
        title_size=11.5,
        body_size=9.5,
    )
    label_box(
        s,
        6.20,
        5.18,
        3.10,
        0.92,
        "HDFS（DC1 非结构化）",
        "NameNode + DataNode · 正文/图片/视频",
        fill=LIGHT,
        title_size=11.5,
        body_size=9.5,
    )
    # Col 4: HA & DC2
    label_box(
        s,
        9.78,
        1.75,
        3.02,
        2.17,
        "副本集热备（O-a）",
        "rs0: mongo1a(P) / 1b(S) / arb1\nrs1: mongo2a(P) / 2b(S) / arb2\n\n主节点故障 → 自动选举切主\n应用按候选连接串自动重连",
        fill=LIGHT,
        title_size=12,
        body_size=9.5,
    )
    label_box(
        s,
        9.78,
        4.09,
        3.02,
        2.01,
        "DC2 独立备中心（O-d）",
        "独立网络 / 卷 / 环回端口\nmongo4a / mongo5a（独立 mongod）\nnamenode2 / datanode2（独立 HDFS）\n迁移后 ddb_meta 镜像 + 目录翻转",
        fill=LIGHT2,
        title_color=TEAL,
        title_size=12,
        body_size=9.5,
    )
    # Connectors (strictly in empty gutters, real arrowheads)
    arrow(s, 2.13, 3.05, 2.50, 3.05, both=True)
    arrow(s, 3.27, 4.30, 3.27, 4.75, both=True)
    arrow(s, 4.93, 4.30, 4.93, 4.75, both=True)
    arrow(s, 5.70, 2.25, 6.20, 2.25)
    arrow(s, 5.70, 3.42, 6.20, 3.42)
    arrow(s, 5.70, 3.85, 6.20, 4.55, dashed=True)
    arrow(s, 5.70, 4.15, 6.20, 5.62)
    arrow(s, 9.30, 2.83, 9.78, 2.83, both=True, dashed=True)
    arrow(s, 9.30, 5.10, 9.78, 5.10, color=TEAL, dashed=True)
    txt(
        s,
        0.55,
        6.38,
        12.2,
        0.45,
        "部署：Docker Compose（DC1 主栈 + DC2 独立备栈）；所有发布端口仅绑定 `127.0.0.1`，队友经受限 SSH 隧道接入。",
        size=10.5,
        color=MUTED,
    )

    # 04 routing & catalog
    s = slide(
        "03 · 元数据驱动路由",
        "一条请求怎样落到正确的分片",
        "目录即真相：改目录 = 改路由；读路径 10s 缓存 + 写后立即失效",
    )
    steps = [
        ("1 解析请求", "按主键 / 过滤条件查目录：\nUser→region、Article→category、\nRead→uid 的 region"),
        ("2 选节点", "fragments 里定位目标节点；\n副本片段（science / Be-Read）\n写路径同时落两处"),
        ("3 执行", "Mongo 查询 / 聚合下推；\nHDFS 拉取 text 与媒体；\nfan-out 结果按主键去重"),
        ("4 缓存", "Redis cache-aside：\n/articles/{aid}、/userreads/{uid}\n命中直接返回"),
    ]
    for i, (t, b) in enumerate(steps):
        label_box(
            s,
            0.55 + i * 3.15,
            1.80,
            2.85,
            1.48,
            t,
            b,
            fill=LIGHT,
            title_color=TEAL,
            body_size=10.5,
        )
        if i < 3:
            arrow(s, 0.55 + i * 3.15 + 2.86, 2.54, 0.55 + (i + 1) * 3.15 - 0.02, 2.54)
    data = [
        ["目录集合", "内容", "用途"],
        ["nodes", "逻辑节点 → 副本集候选连接串、角色与所属中心", "选主连接、故障重试"],
        ["fragments", "表 → 分片谓词 → 目标节点列表（支持多副本）", "路由、双副本写、扩缩/迁移"],
        ["stores", "HDFS / WebHDFS 入口、DataNode 地址与 JMX", "非结构化读写与存储切换"],
    ]
    table(
        s,
        data,
        0.55,
        3.58,
        12.2,
        1.68,
        col_widths=[1.5, 6.5, 4.2],
        font_size=11.5,
        header_size=12,
        first_col_bold=True,
        row_heights=[0.42, 0.42, 0.42, 0.42],
        align_center_from=99,
    )
    txt(
        s,
        0.55,
        5.50,
        12.2,
        1.35,
        "**为什么可靠**：目录更新采用 delete-all + insert-many，随后清空路由缓存；任一主节点不可达时按候选连接串自动重探切换。扩容、摘除与跨中心迁移都只改目录，上层查询代码零改动。\n"
        "**实现位置**：`app/ddb/router.py`（路由与缓存）、`app/ddb/ops.py`（O-b/O-c/O-d 运维）、`app/ddb/catalog_defaults.py`（初始目录）。",
        size=11.5,
        line_spacing=1.25,
    )

    # 05 correctness
    s = slide(
        "04 · 正确性验证",
        "加载对账、接口一致性、随机 fuzz 全部通过",
        "验证脚本：loader/verify.py、tests/test_api.py、scripts/fuzz.py",
    )
    data = [
        ["验证项", "结果", "细节"],
        ["加载对账", "10 / 10 通过", "用户 6 024 + 3 976；science 4 526 双副本一致；read 573 869 + 426 131"],
        ["接口一致性", "15 / 15 通过", "tests/test_api.py：定向路由、fan-out 去重、join 同分片、双写、缓存、HDFS 文本、B4 回归"],
        ["随机 fuzz（修复后）", "1 600 / 1 600 零报错", "先后抓出 4 类真实 bug（B1–B4）：非法分片键、改分片键、Hong Kong 拼写、半写副本"],
        ["Be-Read / 榜单", "10 000 篇 + 117/18/4 期", "Mongo 聚合下推结果与跨节点归并逻辑核验一致"],
        ["HDFS 完整性", "fsck HEALTHY（40 507 文件）", "repair_hdfs.py 修复 2 378 缺失 + 7 截断文件后，全树 0 损坏 / 0 缺失块"],
    ]
    table(
        s,
        data,
        0.55,
        1.78,
        12.2,
        3.65,
        col_widths=[2.1, 2.7, 7.4],
        font_size=11,
        header_size=12,
        first_col_bold=True,
        row_heights=[0.42, 0.58, 0.65, 0.72, 0.58, 0.65],
        align_center_from=99,
    )
    txt(
        s,
        0.55,
        5.68,
        12.2,
        1.05,
        "**结论**：五张表的数据分布与题目分片/副本规则完全对齐；查询、写入、聚合与 HDFS 文件均经独立对账脚本核验；fuzz 发现的 4 类 bug 均在 API 边界根治，1 600 次随机回归零失败。",
        size=12,
        line_spacing=1.25,
    )

    # 06 performance E1-E3
    s = slide(
        "05 · 性能：路由、缓存与 join",
        "定向路由省去广播合并，Redis 旁路缓存显著降低读延迟",
        "主图：KVM 容器实测（每容器 1 GiB，经本地端口转发）；下表附 Windows 11 本机同脚本对照",
    )
    s.shapes.add_picture(charts["chart-e1.png"], Inches(0.55), Inches(1.70), width=Inches(5.90))
    s.shapes.add_picture(charts["chart-e2.png"], Inches(6.75), Inches(1.70), width=Inches(5.90))
    txt(
        s,
        0.55,
        4.74,
        12.2,
        0.52,
        "**E1**：定向路由 p50 59.9 ms vs fan-out 72.0 ms（p95 63.7 vs 123.1 ms），避免跨节点广播与去重。"
        "  **E2**：第二轮命中率 100%，`/articles` 加速 **3.18×**，`/userreads` 加速 **1.78×**。",
        size=11,
        line_spacing=1.18,
    )
    table(
        s,
        [
            ["测试环境", "E1 定向 vs fan-out (p50)", "E2 缓存加速 (/articles · /userreads)", "E3 分布式 join (mean / p50 / p95)"],
            ["KVM 容器栈（主验收）", "59.9 vs 72.0 ms", "39.1→12.3 ms (3.18×) · 106.4→59.9 ms (1.78×)", "57.7 / 60.0 / 67.6 ms"],
            ["Windows 11 本机（对照）", "2.2 vs 3.0 ms", "3.0→1.5 ms (2.0×) · 12.8→2.0 ms (6.4×)", "2.0 / 2.0 / 2.3 ms"],
        ],
        0.55,
        5.36,
        12.2,
        1.32,
        col_widths=[2.5, 2.3, 4.4, 3.0],
        font_size=10.5,
        header_size=11,
        first_col_bold=True,
        row_heights=[0.42, 0.44, 0.44],
        align_center_from=1,
    )

    # 07 performance E4-E5 + load
    s = slide(
        "06 · 性能：写入、聚合与加载",
        "写入走目录路由与副本集；聚合在 Mongo 侧下推执行",
        "E4 为客户端 100 次串行写入吞吐（含 HTTP 与副本集确认）；右侧同步给出 Windows 11 本机对照",
    )
    s.shapes.add_picture(charts["chart-e4e5.png"], Inches(0.55), Inches(1.70), width=Inches(8.55))
    s.shapes.add_picture(charts["chart-load.png"], Inches(0.55), Inches(4.56), width=Inches(8.55))
    label_box(
        s,
        9.35,
        1.72,
        3.45,
        1.52,
        "E4 写入吞吐",
        "KVM：/users 62.8 · /reads 24.4 ops/s\nWin11 本机：418.9 · 273.1 ops/s\n（串行 100 次写，含 HTTP 与副本集 ack）",
        fill=LIGHT,
        body_size=9.8,
    )
    label_box(
        s,
        9.35,
        3.38,
        3.45,
        1.82,
        "E5 聚合下推（1M reads）",
        "KVM：populate 200.3 s · ranks 22.2 s\nWin11 本机：15.8 s · 11.6 s\n10 000 篇 Be-Read + 117/18/4 期榜单\n应用侧耗时与 Mongo 自报一致",
        fill=LIGHT2,
        title_color=TEAL,
        body_size=9.8,
    )
    label_box(
        s,
        9.35,
        5.34,
        3.45,
        1.48,
        "全量加载（419.4 s）",
        "用户 0.1 s · 文章+HDFS 390.9 s\nRead 1M 9.5 s · 索引等 18.9 s\n补传修复（16 并发）后 fsck HEALTHY",
        fill=AMBER_BG,
        title_color=ORANGE,
        body_size=9.8,
    )

    # 08 fault tolerance O-a/b/c
    s = slide(
        "07 · 容错与弹性（O-a / O-b / O-c）",
        "副本集热备、在线扩容、摘除节点全部实测跑通",
        "O-a / O-b / O-c 在 Windows 11 + Docker Desktop 真停/启容器实测；本轮在 KVM 栈上完成 O-d 全量复测",
    )
    data = [
        ["操作", "做法", "实测结果"],
        ["O-a 主节点故障", "kill DBMS1 主节点，副本集自动选主，应用按候选串重连", "≈10 s 自动恢复（选举 + 重探）"],
        ["O-c 摘除节点", "按目录迁移独占片段至剩余节点，更新目录并停机", "440 K 文档 10.8 s 迁完；查询不中断"],
        ["O-b 在线扩容", "DBMS3（mongo3a）加入集群，接管 technology 分片", "0.9 s 完成切换；读写随目录走"],
        ["目录翻转语义", "先搬数据、逐片段校验计数、最后改目录；异常即中止", "失败关闭（fail-closed），不会半迁移"],
    ]
    table(
        s,
        data,
        0.55,
        1.82,
        12.2,
        3.12,
        col_widths=[2.2, 6.2, 3.8],
        font_size=11.5,
        header_size=12,
        first_col_bold=True,
        row_heights=[0.44, 0.67, 0.67, 0.67, 0.67],
        align_center_from=99,
    )
    label_box(
        s,
        0.55,
        5.18,
        5.95,
        1.62,
        "故障处理策略",
        "• 节点不可达 → 候选连接串重试（副本集自动选主）\n"
        "• 迁移/扩容异常 → 中止并保持旧目录继续服务\n"
        "• 一键复原 → /admin/restore + rebalance 无损回切",
        fill=LIGHT,
        body_size=10.5,
        body_align=PP_ALIGN.LEFT,
        title_align=PP_ALIGN.LEFT,
    )
    label_box(
        s,
        6.75,
        5.18,
        6.00,
        1.62,
        "关于 KVM 环境为何不直接停容器",
        "KVM Docker proxy 重启容器会重置可写层并清空数据，因此 O-a/b/c 的停容器实测沿用 Windows 11 里程碑数据；"
        "KVM 上的 O-d 演练通过撤除 DC1 端口转发 + 切换 DC2 元数据锚点来验证 DC1 离线独立服务。",
        fill=AMBER_BG,
        title_color=ORANGE,
        body_size=10,
        body_align=PP_ALIGN.LEFT,
        title_align=PP_ALIGN.LEFT,
    )

    # 09 O-d
    s = slide(
        "08 · O-d 跨数据中心迁移",
        "搬结构化片段 + 搬 HDFS 文件树 + 目录原子翻转，DC1 保留可回切",
        "DC2：mongo4a / mongo5a（独立 mongod）+ namenode2 / datanode2（独立 HDFS）；迁移后目录指向 DC2",
    )
    od = F["od"]
    label_box(s, 0.55, 1.80, 2.60, 1.28, "DC1（主中心）", "DBMS1 / DBMS2\nHDFS · Redis · 监控", fill=LIGHT)
    label_box(
        s,
        3.55,
        1.80,
        2.90,
        1.28,
        "migrate_dc 执行",
        "① 注册 DC2 + 拷贝片段并建索引\n② 流式拷贝 HDFS 子树 + 对账\n③ 镜像 ddb_meta + 翻转目录",
        fill=LIGHT2,
        title_color=TEAL,
        body_size=9.5,
    )
    label_box(
        s,
        6.85,
        1.80,
        2.60,
        1.28,
        "DC2（备中心）",
        "mongo4a / mongo5a\nnamenode2 / datanode2",
        fill=LIGHT,
    )
    label_box(
        s,
        9.85,
        1.80,
        2.90,
        1.28,
        "验收核对",
        "查 /admin/stores、/stats\n读 /articles/{aid}/text\n（文本来自 DC2 DataNode）",
        fill=AMBER_BG,
        title_color=ORANGE,
        body_size=9.5,
    )
    arrow(s, 3.15, 2.44, 3.55, 2.44)
    arrow(s, 6.45, 2.44, 6.85, 2.44)
    arrow(s, 9.45, 2.44, 9.85, 2.44)
    data = [
        ["迁移项", "实测"],
        ["结构化片段", f"{od['docs']:,} 条文档，13 个成员片段计数一致（副本拓扑保持）"],
        ["HDFS 文件树", f"{od['hdfs_files']:,} 个文件，{od['hdfs_bytes']:,} B（整棵 /ddb/articles 子树）"],
        ["HDFS 搬运耗时", f"{od['copy_s']:.1f} s（16 并发，LISTSTATUS 3 次退避重试，0 失败）"],
        ["整次迁移 / 回切", f"{od['total_s']:.1f} s / restore {od['restore_s']:.1f} s；DC1 断连后仍由 DC2 完整服务"],
        ["迁移后状态", "路由与监控切至 DC2；/stats 总数不变；Redis 自动清空重建"],
    ]
    table(
        s,
        data,
        0.55,
        3.36,
        12.2,
        2.56,
        col_widths=[2.3, 9.9],
        font_size=11.5,
        header_size=12,
        first_col_bold=True,
        row_heights=[0.42] * 6,
        align_center_from=99,
    )
    txt(
        s,
        0.55,
        6.12,
        12.2,
        0.75,
        "**失败关闭**：任一 DC2 节点不可达、片段计数不一致或 HDFS 拷贝失败，迁移在目录翻转前中止，DC1 继续服务。"
        "执行 `/admin/restore` 仅将目录与存储指针拨回 DC1 并清空缓存（无需回搬数据）。",
        size=11,
        color=MUTED,
        line_spacing=1.22,
    )

    # 10 robustness & security
    s = slide(
        "09 · 健壮性与安全",
        "随机 fuzz 挖出 4 类真 bug；服务按最小暴露面收口加固",
        "fuzz 独立重算预期路由，不 import 系统代码，避免“自己验自己”",
    )
    data = [
        ["fuzz 发现的 bug", "修复方案"],
        ["B1 非法分片键值进入存储", "API 边界校验（region / category / 类型）"],
        ["B2 update 改分片键导致数据错位", "分片键不可变（更新请求直接拒绝）"],
        ["B3 “Hong Kong” 拼写变体", "所有路由与聚合比较统一归一化"],
        ["B4 重复 aid 跨类别造成半写副本", "写入前全节点查重 + 双写异常回滚"],
    ]
    table(
        s,
        data,
        0.55,
        1.82,
        6.65,
        2.62,
        col_widths=[3.45, 3.20],
        font_size=10.5,
        header_size=11,
        first_col_bold=True,
        row_heights=[0.42, 0.52, 0.55, 0.52, 0.60],
        align_center_from=99,
    )
    label_box(
        s,
        7.45,
        1.82,
        5.30,
        2.62,
        "安全加固（响应校园网扫描整改）",
        "• 所有发布端口仅绑定 127.0.0.1，禁止局域网/公网直连\n"
        "• Redis 启用 requirepass；check-env.py 断言无密码 PING 被拒\n"
        "• 队友经受限 SSH 隧道接入（禁 TTY / 无交互 shell）\n"
        "• scripts/security-evidence.py 一键生成 HTML 安全取证页",
        fill=LIGHT,
        title_color=NAVY,
        title_size=12,
        body_size=10.2,
        body_align=PP_ALIGN.LEFT,
        title_align=PP_ALIGN.LEFT,
        line_spacing=1.25,
    )
    label_box(
        s,
        0.55,
        4.72,
        12.2,
        1.70,
        "本轮 KVM 环境排障记录（已写入运行记录与报告）",
        "• KVM Docker proxy 下容器重启会重置可写层，导致 DataNode 数据丢失且 IP 变化；\n"
        "• 在 1 GiB 容器内存上限下，DataNode 默认堆配置在 40K 小文件并发上传中触发平台反复重启；\n"
        "• 处置：将 DataNode JVM 堆降至 256 MB、上传并发调至 16，并编写 loader/repair_hdfs.py 按 article.dat 全量核验补传，修复后 fsck HEALTHY。",
        fill=AMBER_BG,
        title_color=ORANGE,
        title_size=12,
        body_size=10.5,
        body_align=PP_ALIGN.LEFT,
        title_align=PP_ALIGN.LEFT,
        line_spacing=1.22,
    )

    # 11 environment & limitations
    s = slide(
        "10 · 环境、限制与后续",
        "所有结论基于可复现脚本实测，环境差异与限制如实披露",
        "实验数据可用 scripts/bench.py 复现，本文件与图表由 scripts/make_ppt.py 一键生成",
    )
    label_box(
        s,
        0.55,
        1.80,
        6.00,
        2.25,
        "运行环境",
        "• 主验收：Linux KVM 容器（Xeon 8468 宿主，单容器 1 GiB）\n"
        "• 对照/里程碑：Windows 11 + Docker Desktop（9800X3D，47 GB）\n"
        "• DC1：MongoDB 7 双副本集 + Redis 7 + HDFS 2.7.4\n"
        "• DC2：独立 MongoDB ×2（单节点）+ 独立 HDFS",
        fill=LIGHT,
        body_size=10.2,
        body_align=PP_ALIGN.LEFT,
        title_align=PP_ALIGN.LEFT,
        line_spacing=1.22,
    )
    label_box(
        s,
        6.80,
        1.80,
        5.95,
        2.25,
        "数据集（可复现）",
        "• 合成生成器 scripts/gen_data.py（seed=42，同五表结构）\n"
        "• 10 000 用户 / 10 000 文章 / 1 000 000 阅读（116 天跨度）\n"
        "• 40 507 个 HDFS 文件（text + 1–5 图 + 5% 视频，约 748 MB）\n"
        "• Be-Read 与 Popular-Rank 由离线聚合管线生成",
        fill=LIGHT2,
        title_color=TEAL,
        body_size=10.2,
        body_align=PP_ALIGN.LEFT,
        title_align=PP_ALIGN.LEFT,
        line_spacing=1.22,
    )
    label_box(
        s,
        0.55,
        4.25,
        6.00,
        2.25,
        "已知限制",
        "• 课程原始 10 GB 数据未导入 KVM 环境，改用同分布合成数据\n"
        "• KVM 环境下 O-d 断连用撤端口转发模拟，未物理停 DC1 容器\n"
        "• 单客户端串行压测与代理转发拉高了 KVM 绝对延迟\n"
        "• HDFS 副本因子为 1（单 DataNode），受限于演示栈规模",
        fill=LIGHT,
        body_size=10.2,
        body_align=PP_ALIGN.LEFT,
        title_align=PP_ALIGN.LEFT,
        line_spacing=1.22,
    )
    label_box(
        s,
        6.80,
        4.25,
        5.95,
        2.25,
        "后续可改进方向",
        "• 迁移改用 CDC / 增量流式同步，缩短大数据集割接窗口\n"
        "• 引入基于负载的自动重均衡策略与副本读分流\n"
        "• DataNode 挂载持久化卷，消除容器重启失块风险\n"
        "• 跨中心迁移增加断点续传与实时进度上报",
        fill=LIGHT,
        body_size=10.2,
        body_align=PP_ALIGN.LEFT,
        title_align=PP_ALIGN.LEFT,
        line_spacing=1.22,
    )

    # 12 summary
    s = slide(
        "11 · 总结与分工",
        "功能齐、数据对、实验真跑、迁移可回切",
        "演示建议：先展示 /stats 与分片查询，再演练 bench 片段与 /admin/migrate-dc 迁移回切",
    )
    txt(
        s,
        0.55,
        1.75,
        12.25,
        0.95,
        "**一句话结论**：用一张元数据目录（`nodes / fragments / stores`）统一五张表、双副本集、HDFS 与备中心——查询走最少节点、缓存显著加速、故障自动切主，跨中心迁移归结为“拷贝 + 对账 + 目录原子翻转”。",
        size=12.5,
        line_spacing=1.25,
    )
    data = [
        ["成员", "负责内容（与报告附录 A 一致）"],
        ["王浩然（lead）", "总体设计、基础设施与监控、热备（O-a）/ 安全加固、跨中心迁移（O-d）、报告主笔与验收"],
        ["袁琳", "批量加载器、查询 API、分布式 join 与聚合管线、弹性操作（O-b / O-c）、fuzz 测试"],
    ]
    table(
        s,
        data,
        0.55,
        2.92,
        7.55,
        1.68,
        col_widths=[1.85, 5.70],
        font_size=11,
        header_size=11.5,
        first_col_bold=True,
        row_heights=[0.42, 0.63, 0.63],
        align_center_from=99,
    )
    rect(s, 8.35, 2.92, 4.45, 1.68, fill=NAVY, line=None)
    txt(
        s,
        8.55,
        3.04,
        4.05,
        1.45,
        "**交付清单**\n"
        "• 源码仓库 + docs/report.md\n"
        "• docs/manual.md + run-2026-12-23.md\n"
        "• scripts/bench.py · scripts/fuzz.py\n"
        "• docs/final-acceptance.pptx（本文件）",
        size=10.5,
        color=WHITE,
        line_spacing=1.22,
    )
    txt(
        s,
        0.55,
        4.92,
        12.25,
        1.15,
        "**现场演示清单**：① `/health` + `/stats` 五表分片计数；② 定向路由 `/users?region=Beijing` 与 `/articles/{aid}/text`；"
        "③ `/userreads/{uid}` 分布式 join；④ Redis 缓存第二轮命中；⑤ `/admin/stores` 与跨中心迁移/回切；⑥ 随机 fuzz 抽样。",
        size=11.5,
        line_spacing=1.28,
    )
    txt(
        s,
        0.55,
        6.35,
        12.25,
        0.55,
        "详细数据与复现步骤见 docs/report.md 第 6 节、docs/manual.md 与 docs/run-2026-12-23.md；图表源数据见 docs/evaluation-results*.md。",
        size=10,
        color=MUTED,
    )

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    prs.save(OUT)
    return OUT


if __name__ == "__main__":
    print(build())
