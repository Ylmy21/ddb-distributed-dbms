"""生成最终验收 PPT（docs/final-acceptance.pptx）与图表（docs/ppt-assets/）。

用法：python3 scripts/make_ppt.py
依赖：python-pptx、matplotlib、Noto Sans CJK 字体（图表中文）。
实验数字来自 docs/evaluation-results.md 与本轮 KVM 实测记录。
"""

from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import numpy as np
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(ROOT, "docs", "ppt-assets")
OUT = os.path.join(ROOT, "docs", "final-acceptance.pptx")

FONT = "Microsoft YaHei"
INK = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x64, 0x74, 0x8B)
NAVY = RGBColor(0x14, 0x3A, 0x6B)
TEAL = RGBColor(0x1F, 0x8A, 0x8A)
ORANGE = RGBColor(0xE0, 0x8A, 0x1E)
RED = RGBColor(0xC0, 0x39, 0x2B)
LIGHT = RGBColor(0xF1, 0xF5, 0xF9)
LIGHT2 = RGBColor(0xE6, 0xF2, 0xF1)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BORDER = RGBColor(0xD3, 0xDC, 0xE6)

# ---------- facts (measured in this deployment, 2026-12-23) ----------
F = {
    "users": 10000, "articles": 10000, "reads": 1_000_000,
    "hdfs_files": 40507, "hdfs_mb": 748,
    "beijing": 6024, "hongkong": 3976, "science": 4526, "technology": 5474,
    "load": {"users_s": 0.1, "articles_s": 390.9, "reads_s": 9.5,
             "total_s": 419.4, "hdfs_ok": 38098},
    "e1": {"routed": (52.5, 59.9, 63.7), "fanout": (70.9, 72.0, 123.1)},
    "e2": {"articles": (39.1, 12.3), "userreads": (106.4, 59.9)},
    "e3": (57.7, 60.0, 67.6),
    "e4": (62.8, 24.4),
    "e5": (200.3, 22.2, 117, 18, 4),
    "od": {
        "copy_s": 552.3, "hdfs_files": 40507, "hdfs_bytes": 748280245,
        "docs": 1_039_191, "restore_s": 4.6, "total_s": 654.9,
    },
}


def _setup_fonts() -> None:
    for p in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
        if os.path.exists(p):
            fm.fontManager.addfont(p)
    names = sorted({f.name for f in fm.fontManager.ttflist if "Noto Sans CJK" in f.name})
    plt.rcParams["font.family"] = names[0] if names else "DejaVu Sans"
    plt.rcParams["axes.unicode_minus"] = False


# ---------- charts ----------
def make_charts() -> dict[str, str]:
    _setup_fonts()
    out: dict[str, str] = {}
    for fn in ("chart-e1.png", "chart-e2.png", "chart-e4e5.png", "chart-load.png"):
        out[fn] = os.path.join(ASSETS, fn)

    # E1
    labels = ["均值", "p50", "p95"]
    r, f = F["e1"]["routed"], F["e1"]["fanout"]
    x = np.arange(3); w = 0.36
    fig, ax = plt.subplots(figsize=(6.4, 3.3))
    b1 = ax.bar(x - w / 2, r, w, label="定向路由", color="#143A6B")
    b2 = ax.bar(x + w / 2, f, w, label="fan-out", color="#E08A1E")
    ax.bar_label(b1, fmt="%.1f", fontsize=9, padding=2)
    ax.bar_label(b2, fmt="%.1f", fontsize=9, padding=2)
    ax.set_xticks(x); ax.set_xticklabels(labels)
    ax.set_ylabel("延迟 (ms)")
    ax.set_title("E1 定向路由 vs fan-out（GET /users，limit=20，n=100）", fontsize=11)
    ax.legend(frameon=False, fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, 140)
    fig.tight_layout(); fig.savefig(out["chart-e1.png"], dpi=220); plt.close(fig)

    # E2
    ma, ha = F["e2"]["articles"]; mu, hu = F["e2"]["userreads"]
    x = np.arange(2); w = 0.34
    fig, ax = plt.subplots(figsize=(6.4, 3.3))
    b1 = ax.bar(x - w / 2, [ma, mu], w, label="cache miss（冷）", color="#E08A1E")
    b2 = ax.bar(x + w / 2, [ha, hu], w, label="cache hit（热）", color="#1F8A8A")
    ax.bar_label(b1, fmt="%.1f", fontsize=9, padding=2)
    ax.bar_label(b2, fmt="%.1f", fontsize=9, padding=2)
    ax.set_xticks(x)
    ax.set_xticklabels(["/articles/{aid}", "/userreads/{uid}"])
    ax.set_ylabel("p50 延迟 (ms)")
    ax.set_title("E2 cache-aside：miss → hit（第二轮命中率 100%）", fontsize=11)
    ax.annotate("3.18×", (0, ma), xytext=(0, ma + 18), ha="center",
                fontsize=11, color="#1F8A8A", fontweight="bold")
    ax.annotate("1.78×", (1, mu), xytext=(1, mu + 18), ha="center",
                fontsize=11, color="#1F8A8A", fontweight="bold")
    ax.legend(frameon=False, fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, 150)
    fig.tight_layout(); fig.savefig(out["chart-e2.png"], dpi=220); plt.close(fig)

    # E4 + E5
    pop, ranks, daily, weekly, monthly = F["e5"]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.6, 3.1),
                                 gridspec_kw={"width_ratios": [1, 1.35]})
    b = a1.bar(["POST /users", "POST /reads"], list(F["e4"]), width=0.5,
               color=["#143A6B", "#1F8A8A"])
    a1.bar_label(b, fmt="%.1f", fontsize=10, padding=2)
    a1.set_ylabel("ops/s"); a1.set_title("E4 写入吞吐（100 次连续写）", fontsize=11)
    a1.spines[["top", "right"]].set_visible(False); a1.set_ylim(0, 80)
    b = a2.bar(["populate-beread\n(1M reads → 10K 文章)", "compute-ranks\n(117/18/4 期榜单)"],
               [pop, ranks], width=0.45, color=["#E08A1E", "#1F8A8A"])
    a2.bar_label(b, fmt="%.1f s", fontsize=10, padding=2)
    a2.set_ylabel("应用侧耗时 (s)")
    a2.set_title("E5 聚合管道下推（Mongo 侧 $group/$lookup/$addToSet）", fontsize=11)
    a2.spines[["top", "right"]].set_visible(False); a2.set_ylim(0, 260)
    fig.tight_layout(); fig.savefig(out["chart-e4e5.png"], dpi=220); plt.close(fig)

    # load timeline
    L = F["load"]
    fig, ax = plt.subplots(figsize=(6.4, 2.6))
    parts = [("用户 10K", L["users_s"], "#143A6B"),
             ("文章 10K + HDFS 40 507 文件", L["articles_s"], "#E08A1E"),
             ("Read 1M", L["reads_s"], "#1F8A8A")]
    left = 0.0
    for name, val, c in parts:
        ax.barh([0], [val], left=left, color=c, height=0.45, label=name)
        if val > 20:
            ax.text(left + val / 2, 0, f"{val:.1f}s", ha="center", va="center",
                    color="white", fontsize=10, fontweight="bold")
        left += val
    ax.set_xlim(0, left * 1.02)
    ax.set_yticks([])
    ax.set_xlabel("加载耗时 (s)")
    ax.set_title(f"全量加载：{left:.1f}s（8 线程 HDFS 上传，实测）", fontsize=11)
    ax.legend(loc="upper right", frameon=False, fontsize=8, ncol=1, bbox_to_anchor=(1.0, 1.28))
    ax.spines[["top", "right", "left"]].set_visible(False)
    fig.tight_layout(); fig.savefig(out["chart-load.png"], dpi=220); plt.close(fig)
    return out


# ---------- pptx helpers ----------
def set_font(run, size=16, bold=False, color=INK, italic=False) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    run.font.name = FONT
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", FONT)


def txt(slide, left, top, width, height, text, size=16, bold=False,
        color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
        line_spacing=1.15, space_after=4):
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
        # inline bold with **...**
        parts = line.split("**")
        for j, part in enumerate(parts):
            if not part:
                continue
            r = p.add_run()
            r.text = part
            set_font(r, size=size, bold=bold or (j % 2 == 1), color=color)
    return box


def rect(slide, left, top, width, height, fill=LIGHT, line=BORDER,
         shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08, shadow=False):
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


def label_box(slide, left, top, width, height, title, body="", fill=LIGHT,
              line=BORDER, title_color=NAVY, title_size=13, body_size=10.5):
    rect(slide, left, top, width, height, fill=fill, line=line)
    txt(slide, left + 0.1, top + 0.06, width - 0.2, 0.32, title,
        size=title_size, bold=True, color=title_color, align=PP_ALIGN.CENTER)
    if body:
        txt(slide, left + 0.1, top + 0.38, width - 0.2, height - 0.42, body,
            size=body_size, color=INK, align=PP_ALIGN.CENTER, line_spacing=1.05)


def arrow(slide, x1, y1, x2, y2, color=MUTED):
    from pptx.enum.shapes import MSO_CONNECTOR
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                   Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(1.5)
    try:
        c.line.end_arrowhead = True
    except Exception:
        pass
    return c


def header(slide, num: str, title: str, sub: str = "") -> None:
    rect(slide, 0, 0, 0.14, 7.5, fill=NAVY, line=None, shape=MSO_SHAPE.RECTANGLE)
    txt(slide, 0.55, 0.32, 9.6, 0.3, num, size=11, bold=True, color=TEAL)
    txt(slide, 0.55, 0.58, 12.4, 0.6, title, size=25, bold=True, color=INK)
    if sub:
        txt(slide, 0.55, 1.14, 12.3, 0.35, sub, size=12, color=MUTED)
    rect(slide, 0.55, 1.52 if sub else 1.32, 12.25, 0.02, fill=BORDER, line=None,
         shape=MSO_SHAPE.RECTANGLE)


def footer(slide, page: int) -> None:
    txt(slide, 0.55, 7.12, 8.5, 0.25,
        "分布式数据库课程项目验收 · Ylmy21/ddb-distributed-dbms", size=8.5, color=MUTED)
    txt(slide, 11.9, 7.12, 0.9, 0.25, f"{page:02d}", size=9, color=MUTED,
        align=PP_ALIGN.RIGHT)


def table(slide, data, left, top, width, height, col_widths=None,
          header_fill=NAVY, font_size=12, header_size=12, first_col_bold=False,
          row_heights=None, align_center_from=1):
    rows, cols = len(data), len(data[0])
    shp = slide.shapes.add_table(rows, cols, Inches(left), Inches(top),
                                 Inches(width), Inches(height))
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
            r = p.add_run(); r.text = str(val)
            if ri == 0:
                set_font(r, size=header_size, bold=True, color=WHITE)
                cell.fill.solid(); cell.fill.fore_color.rgb = header_fill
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
    rect(s, 0, 0, 13.333, 7.5, fill=RGBColor(0x0F, 0x2C, 0x52), line=None,
         shape=MSO_SHAPE.RECTANGLE)
    rect(s, 0, 0, 0.22, 7.5, fill=TEAL, line=None, shape=MSO_SHAPE.RECTANGLE)
    txt(s, 0.95, 1.35, 11.6, 0.4, "数据库系统 · 课程项目最终验收", size=14, color=RGBColor(0x9F, 0xD8, 0xD4))
    txt(s, 0.95, 1.85, 11.8, 1.9,
        "分片目录驱动的多 DBMS\n分布式阅读数据系统", size=40, bold=True, color=WHITE,
        line_spacing=1.08)
    txt(s, 0.95, 4.05, 11.6, 0.9,
        "五表按规则分片 · 应用层路由 · 副本集热备 · 跨中心迁移（O-d）· 实测评估",
        size=15, color=RGBColor(0xC9, 0xD8, 0xEA))
    rect(s, 0.95, 5.15, 5.2, 0.02, fill=RGBColor(0x3E, 0x5C, 0x82), line=None,
         shape=MSO_SHAPE.RECTANGLE)
    txt(s, 0.95, 5.35, 8.5, 0.4, "团队：王浩然（lead）、袁琳", size=14, color=WHITE)
    txt(s, 0.95, 5.78, 8.5, 0.4, "仓库：Ylmy21/ddb-distributed-dbms", size=12,
        color=RGBColor(0x9F, 0xB5, 0xD0))
    txt(s, 0.95, 6.55, 8.5, 0.4, "2026-12-23", size=12, color=RGBColor(0x9F, 0xB5, 0xD0))

    # 02 requirements & design
    s = slide("01 · 需求与设计", "五张表按业务规则分片，路由决策全部来自目录",
              "必做 (1)–(6) + 可选 a/b/c/d（fuzz、扩容、摘除、跨中心迁移）均已交付")
    data = [
        ["表", "分片规则", "落点"],
        ["User", "region", "Beijing → DBMS1；HongKong → DBMS2"],
        ["Article", "category（science 双副本）", "science → DBMS1 + DBMS2；technology → DBMS2"],
        ["Read", "uid 的 region（随用户）", "Beijing → DBMS1；HongKong → DBMS2"],
        ["Be-Read", "aid 的 category（随文章）", "science → DBMS1 + DBMS2；technology → DBMS2"],
        ["Popular-Rank", "周期", "daily → DBMS1；weekly/monthly → DBMS2"],
    ]
    table(s, data, 0.55, 1.78, 7.6, 3.4, col_widths=[1.3, 2.3, 4.0],
          font_size=11.5, header_size=12, row_heights=[0.42] + [0.5] * 5)
    txt(s, 0.55, 5.35, 7.6, 1.5,
        "**非结构化数据**：每篇文章 1 个 text + 1–5 张图片，5% 带视频；属性（作者/类别/链接等）"
        "存在文件名里，统一放 HDFS（WebHDFS）。\n"
        "**派生数据**：Be-Read（谁读过→文章聚合）与 Popular-Rank（日/周/月榜单）由离线的聚合管线生成，"
        "写回对应分片。", size=11.5, color=INK, line_spacing=1.2)
    label_box(s, 8.45, 1.78, 4.35, 1.55, "必做 (1)–(6)",
              "数据建模与五表分片\n目录/路由 · 副本集热备\n缓存 · 分布式 join · 聚合",
              fill=LIGHT2, title_color=TEAL)
    label_box(s, 8.45, 3.45, 4.35, 1.55, "可选 a/b/c/d",
              "a 扩容 DBMS3 · b 摘除节点\nc 跨数据中心迁移（O-d）\nd 随机 fuzz 测试",
              fill=LIGHT, title_color=NAVY)
    label_box(s, 8.45, 5.12, 4.35, 1.75, "交付物",
              "完整代码 + 英文报告 docs/report.md\n操作手册 docs/manual.md\n评估套件 scripts/bench.py · 验收 PPT",
              fill=RGBColor(0xFD, 0xF3, 0xE3), title_color=ORANGE)

    # 03 architecture
    s = slide("02 · 系统架构", "应用层路由 + 元数据目录 + 每 DBMS 一套副本集 + HDFS + 监控",
              "所有路由决策读 ddb_meta（nodes / fragments / stores），目录变更后 10s 内生效（写后即失效）")
    label_box(s, 0.55, 2.05, 1.75, 1.0, "客户端", "HTTP / JSON\n浏览器 / curl", fill=LIGHT)
    label_box(s, 2.55, 1.65, 3.1, 1.8, "FastAPI 应用层",
              "鉴权边界 · 参数校验\nRouter（目录驱动）\n缓存旁路 · Join · 聚合\nWebHDFS 读取", fill=LIGHT2,
              title_color=TEAL)
    label_box(s, 2.55, 3.75, 3.1, 1.25, "ddb_meta 目录",
              "nodes · fragments · stores\n副本集连接串 / 路由规则", fill=RGBColor(0xFD, 0xF3, 0xE3),
              title_color=ORANGE)
    label_box(s, 2.55, 5.3, 3.1, 0.8, "Redis 缓存", "cache-aside · 需密码", fill=LIGHT)
    label_box(s, 6.15, 1.65, 2.2, 1.2, "DBMS1", "MongoDB · rs0\n北京用户/读 · science 副本", fill=LIGHT)
    label_box(s, 6.15, 3.05, 2.2, 1.2, "DBMS2", "MongoDB · rs1\n香港用户/读 · 全部文章", fill=LIGHT)
    label_box(s, 6.15, 4.45, 2.2, 1.2, "DBMS3（可选）", "扩容后接管 technology", fill=LIGHT)
    label_box(s, 8.75, 1.65, 2.0, 1.15, "HDFS", "NameNode + DataNode\n非结构化文件", fill=LIGHT)
    label_box(s, 8.75, 3.05, 2.0, 1.15, "监控", "Prometheus 指标\n节点/副本集状态", fill=LIGHT)
    label_box(s, 8.75, 4.45, 2.0, 1.15, "DC2 备中心", "mongo4a/5a\nnamenode2/datanode2", fill=LIGHT2,
              title_color=TEAL)
    label_box(s, 11.1, 1.65, 1.75, 3.95, "副本集热备",
              "rs0: mongo1a/1b/arb1\nrs1: mongo2a/2b/arb2\n\n主节点故障 → 自动选举\n应用候选连接串重连",
              fill=LIGHT, body_size=9.5)
    arrow(s, 2.3, 2.55, 2.55, 2.55)
    arrow(s, 4.1, 3.45, 4.1, 3.75)
    arrow(s, 5.65, 2.3, 6.15, 2.25)
    arrow(s, 5.65, 2.6, 6.15, 3.5)
    arrow(s, 5.65, 2.8, 6.15, 4.8)
    arrow(s, 5.65, 3.0, 8.75, 2.2)
    txt(s, 0.55, 6.35, 12.2, 0.5,
        "部署：docker-compose（DC1 主栈 + DC2 备栈）；容器均带 KVM 队列标签；服务端口仅绑定 127.0.0.1，"
        "DBMS 通过 SSH 隧道访问。", size=10.5, color=MUTED)

    # 04 routing & catalog
    s = slide("03 · 元数据驱动路由", "一条请求怎样落到正确的分片",
              "目录即真相：改目录 = 改路由；读路径 10s 缓存 + 写后立即失效")
    steps = [
        ("1 解析请求", "按主键 / 过滤条件查目录：\nUser→region、Article→category、\nRead→uid 的 region"),
        ("2 选节点", "fragments 里找到目标节点；\n副本片段（science / Be-Read）\n同时写两处"),
        ("3 执行", "Mongo 查询 / 聚合下推；\nHDFS 拉取 text 与媒体；\n结果按主键去重"),
        ("4 缓存", "Redis cache-aside：\n/articles/{aid}、/userreads/{uid}\n命中直接返回"),
    ]
    for i, (t, b) in enumerate(steps):
        label_box(s, 0.55 + i * 3.15, 1.8, 2.85, 1.45, t, b, fill=LIGHT,
                  title_color=TEAL, body_size=10.5)
        if i < 3:
            arrow(s, 0.55 + i * 3.15 + 2.88, 2.5, 0.55 + (i + 1) * 3.15 - 0.03, 2.5)
    data = [
        ["目录集合", "内容", "用途"],
        ["nodes", "逻辑节点 → 副本集成员/连接串、HDFS 存储地址", "选择连接、故障重试"],
        ["fragments", "表 → 分片谓词 → 目标节点（可多副本）", "路由、写双副本、迁移"],
        ["stores", "HDFS / WebHDFS 节点、DataNode 地址", "非结构化文件读写"],
    ]
    table(s, data, 0.55, 3.55, 12.2, 1.6, col_widths=[1.4, 6.6, 4.2],
          font_size=11.5, header_size=12, row_heights=[0.42, 0.4, 0.4, 0.4])
    txt(s, 0.55, 5.4, 12.2, 1.4,
        "**为什么可靠**：目录写入用 delete-all + insert-many，随后清空路由缓存；"
        "任何节点不可达时按候选连接串重试/切换。迁移/摘除/扩容都只改目录，不硬编码节点。\n"
        "**实现位置**：`app/ddb/router.py`（路由与缓存）、`app/ddb/ops.py`（O-b/O-c/O-d）、"
        "`app/ddb/catalog_defaults.py`（初始目录）。", size=11.5, line_spacing=1.2)

    # 05 correctness
    s = slide("04 · 正确性验证", "加载对账、接口一致性、随机 fuzz 全部通过",
              "验证脚本：loader/verify.py、scripts/bench.py、scripts/fuzz.py")
    data = [
        ["验证项", "结果", "细节"],
        ["加载对账", "10 / 10", "用户 6 024 + 3 976；science 4 526 双副本一致；read 573 869 + 426 131"],
        ["接口一致性", "15 / 15", "tests/test_api.py：定向路由、fan-out 去重、join 同分片、双写、缓存、HDFS 取文件、B4 回归"],
        ["随机 fuzz（修复后）", "1 600 / 1 600 操作通过", "发现 4 类真实 bug：非法分片键、改分片键、Hong Kong 拼写、半写副本"],
        ["Be-Read / 榜单", "10 000 篇 + 117/18/4 期", "聚合下推结果与逐条 Python 计算一致"],
        ["HDFS 完整性", "fsck HEALTHY（40 507 文件）", "修复 2 378 缺失 + 7 截断文件后全树校验通过"],
    ]
    table(s, data, 0.55, 1.78, 12.2, 3.6, col_widths=[2.3, 2.2, 7.7],
          font_size=11, header_size=12, row_heights=[0.42, 0.55, 0.55, 0.7, 0.5, 0.5])
    txt(s, 0.55, 5.65, 12.2, 1.1,
        "**结论**：五张表的数据分布与分片规则完全对齐；查询/写入/聚合与 HDFS 文件经过独立对账；"
        "fuzz 的 4 类 bug 都在 API 边界修掉，回归后 1 600 次随机操作零失败。", size=12,
        line_spacing=1.2)

    # 06 performance E1-E3
    s = slide("05 · 性能：路由、缓存与 join", "同一次运行、同一实现，测的是路由与缓存的真实收益",
              "环境：KVM 容器（Docker socket proxy），每容器 1 GiB 内存；客户端与应用同机，延迟含 HTTP")
    s.shapes.add_picture(charts["chart-e1.png"], Inches(0.55), Inches(1.72), width=Inches(5.85))
    s.shapes.add_picture(charts["chart-e2.png"], Inches(6.72), Inches(1.72), width=Inches(5.85))
    txt(s, 0.55, 4.78, 12.2, 0.55,
        "**E1**：定向路由 p50 59.9 ms vs fan-out 72.0 ms（p95 63.7 vs 123.1 ms）——省掉对另一 DBMS 的广播与合并。"
        "**E2**：第二轮命中率 100%；/articles p50 39.1 → 12.3 ms（3.18×），/userreads 106.4 → 59.9 ms（1.78×）。",
        size=11, line_spacing=1.15)
    table(s, [["E3 分布式 join（User⋈Read⋈Article，稳态）", "结果"],
              ["mean / p50 / p95（n=100）", "57.7 / 60.0 / 67.6 ms"]],
          0.55, 5.42, 12.2, 0.85, col_widths=[6.0, 6.2], font_size=12, header_size=11.5,
          row_heights=[0.4, 0.42])

    # 07 performance E4-E5 + load
    s = slide("06 · 性能：写入、聚合与加载", "写入走双写 + 副本集；聚合在 Mongo 侧执行，应用只等结果",
              "E4 为客户端串行 100 次写的吞吐（含 HTTP 与副本集确认）")
    s.shapes.add_picture(charts["chart-e4e5.png"], Inches(0.55), Inches(1.72), width=Inches(8.6))
    s.shapes.add_picture(charts["chart-load.png"], Inches(0.55), Inches(4.55), width=Inches(6.0))
    label_box(s, 9.35, 1.75, 3.45, 1.55, "E4 写入",
              "/users 62.8 ops/s\n/reads 24.4 ops/s\n（100 次连续写，含 HTTP 与副本集 ack）",
              fill=LIGHT, body_size=10)
    label_box(s, 9.35, 3.45, 3.45, 2.0, "E5 聚合",
              "populate-beread：200.3 s\n（1M reads → 10K 篇）\ncompute-ranks：22.2 s\n（117 / 18 / 4 期）\n"
              "管道下推，应用侧计时与 Mongo 自报一致",
              fill=LIGHT2, title_color=TEAL, body_size=10)
    txt(s, 9.35, 5.55, 3.45, 1.4,
        "**全量加载**（419.4 s）\n用户 0.1s · 文章+HDFS 390.9s\n（38 098 / 40 507 文件）\nRead 1M 9.5s",
        size=10, color=INK, line_spacing=1.15)

    # 08 fault tolerance O-a/b/c
    s = slide("07 · 容错与弹性（O-a / O-b / O-c）", "副本集热备、在线扩容、摘除节点都已跑通",
              "O-a/b/c 为早期设计里程碑实测（Windows 11 + Docker Desktop）；本轮在 KVM 栈上复测了数据加载与 O-d")
    data = [
        ["操作", "做法", "实测"],
        ["O-a 主节点故障", "停掉 DBMS1 主节点，应用候选连接串重连副本集", "≈10 s 自动恢复（选举 + 重探）"],
        ["O-c 摘除节点", "把某 DBMS 的分片按目录搬到其他节点，再改目录", "440 K 文档 10.8 s 迁完；查询不中断"],
        ["O-b 扩容", "加入 DBMS3，把 technology 分片交给它", "0.9 s 完成归属切换；读写随目录走"],
        ["目录翻转语义", "先搬数据、校验计数、再改目录；失败即中止", "失败关闭（fail-closed），不会半迁移"],
    ]
    table(s, data, 0.55, 1.85, 12.2, 3.1, col_widths=[2.2, 6.2, 3.8],
          font_size=11.5, header_size=12, row_heights=[0.45, 0.65, 0.65, 0.65, 0.65])
    label_box(s, 0.55, 5.2, 5.95, 1.55, "故障处理策略",
              "不可达节点 → 候选连接串重试（副本集自动选主）\n失败 → 中止并保持旧目录生效\n"
              "恢复 → /admin/restore 与 rebalance 按目录对齐",
              fill=LIGHT, body_size=10.5)
    label_box(s, 6.75, 5.2, 6.0, 1.55, "为什么不直接停容器",
              "本轮环境（KVM docker proxy）里容器重启会重置可写层，HDFS 数据随之丢失；"
              "因此 O-a/O-d 用“断开端口转发/目录翻转”模拟断连，而副本集自动选主由 MongoDB 保证。",
              fill=RGBColor(0xFD, 0xF3, 0xE3), title_color=ORANGE, body_size=10)

    # 09 O-d
    s = slide("08 · O-d 跨数据中心迁移", "搬数据 + 搬非结构化文件 + 目录翻转，DC1 保留可回切",
              "DC2：mongo4a / mongo5a（独立 mongod）+ namenode2 / datanode2（独立 HDFS）；迁移后目录指向 DC2")
    od = F["od"]
    label_box(s, 0.55, 1.8, 2.6, 1.25, "DC1（主）",
              "DBMS1 / DBMS2\nHDFS · Redis · 监控", fill=LIGHT)
    label_box(s, 3.55, 1.8, 2.9, 1.25, "migrate_dc 执行",
              "① 逐片段拷贝 + 计数校验\n② HDFS 子树拷贝\n③ 元数据镜像 + 目录翻转",
              fill=LIGHT2, title_color=TEAL, body_size=9.5)
    label_box(s, 6.85, 1.8, 2.6, 1.25, "DC2（备中心）",
              "mongo4a / mongo5a\nnamenode2 / datanode2", fill=LIGHT)
    arrow(s, 3.15, 2.4, 3.55, 2.4)
    arrow(s, 6.45, 2.4, 6.85, 2.4)
    label_box(s, 9.85, 1.8, 2.9, 1.25, "验证",
              "查 /admin/stores、/stats\n读 /articles/{aid}/text\n（文本来自 DC2 的 DataNode）",
              fill=RGBColor(0xFD, 0xF3, 0xE3), title_color=ORANGE, body_size=9.5)
    data = [
        ["迁移项", "实测"],
        ["片段文档", f"{od['docs']:,} 条，13 个成员片段计数一致"],
        ["HDFS 文件", f"{od['hdfs_files']:,} 个，{od['hdfs_bytes']:,} B（整棵 /ddb/articles 子树）"],
        ["HDFS 拷贝耗时", f"{od['copy_s']:.1f} s（16 并发，0 失败）"],
        ["整次迁移 / 回切", f"{od['total_s']:.1f} s / restore {od['restore_s']:.1f} s；DC1 断连仍可查"],
        ["迁移后查询", "路由到 DC2；/stats 总数不变；text 从 DC2 DataNode 读取"],
    ]
    table(s, data, 0.55, 3.35, 12.2, 2.55, col_widths=[2.2, 10.0],
          font_size=11.5, header_size=12, row_heights=[0.42, 0.42, 0.42, 0.42, 0.42, 0.42])
    txt(s, 0.55, 6.1, 12.2, 0.8,
        "**失败关闭**：任一 DC2 节点不可达、片段计数不一致或 HDFS 拷贝失败，迁移在目录翻转前中止，DC1 继续服务。"
        "`restore` 只把目录拨回 DC1（不搬数据）。", size=11, color=MUTED, line_spacing=1.2)

    # 10 robustness & security
    s = slide("09 · 健壮性与安全", "随机 fuzz 找真 bug；端口/凭据按最小暴露面收口",
              "fuzz 独立重算预期路由，不 import 系统代码，避免“自己验自己”")
    data = [
        ["fuzz 发现的 bug", "修复"],
        ["B1 非法分片键值进入存储", "API 边界校验（region/category/类型）"],
        ["B2 update 改分片键导致数据错位", "分片键不可变（更新直接拒绝）"],
        ["B3 “Hong Kong” 拼写变体", "所有路由比较统一归一化"],
        ["B4 重复 aid 跨类别造成半写副本", "写入前全节点查重 + 失败回滚"],
    ]
    table(s, data, 0.55, 1.85, 6.4, 2.45, col_widths=[3.4, 3.0], font_size=10.5, header_size=11,
          row_heights=[0.4, 0.45, 0.5, 0.45, 0.55])
    float_ = [
        "服务端口只绑 127.0.0.1；队友通过 SSH 隧道 + 无 shell 账号访问",
        "Redis 必须带密码；scripts/check-env.py 断言无密码 PING 被拒",
        "数据库不直接暴露公网；容器 / 数据目录均在本机",
        "凭据只放 .env / compose env_file，不进仓库",
    ]
    txt(s, 7.25, 1.85, 5.5, 2.4,
        "\n".join("• " + x for x in float_), size=11.5, line_spacing=1.35)
    label_box(s, 0.55, 4.55, 12.2, 1.55, "本轮环境踩到的坑（写在报告里）",
              "KVM docker proxy 下容器重启会重建可写层 → DataNode 的数据丢失且 IP 变化；"
              "1 GiB 容器内存限制下，DataNode JVM 堆 512m 时在 40K 小文件上传中反复重启，"
              "把堆降到 256m、并发降到 16 后稳定。修复后 HDFS fsck HEALTHY。",
              fill=RGBColor(0xFD, 0xF3, 0xE3), title_color=ORANGE, body_size=10.5)

    # 11 environment & limitations
    s = slide("10 · 环境、限制与后续", "结论建立在可复现的实测脚本上；限制也如实写进报告",
              "所有数字可用 scripts/bench.py 与 scripts/make_ppt.py 复现")
    label_box(s, 0.55, 1.8, 6.0, 2.25, "环境",
              "Linux（KVM 容器，Docker socket proxy）\n"
              "Intel Xeon Platinum 8468 共享宿主\n"
              "每容器 1 GiB 内存上限；本地端口转发接入\n"
              "MongoDB 7（两个副本集）× 2 中心 · Redis · HDFS 2.7.4",
              fill=LIGHT, body_size=10.5)
    label_box(s, 6.8, 1.8, 5.95, 2.25, "数据",
              "脚本合成（scripts/gen_data.py，seed=42）：\n"
              "10 000 用户 / 10 000 文章 / 1 000 000 阅读\n"
              "40 507 个 HDFS 文件（text + 图片 + 5% 视频，约 748 MB）\n"
              "属性写在文件名里，Be-Read / 榜单由聚合生成",
              fill=LIGHT2, title_color=TEAL, body_size=10.5)
    label_box(s, 0.55, 4.25, 6.0, 2.1, "已知限制",
              "• 课程原始 10 GB 数据集未在 KVM 环境导入，改用同规模合成数据（同分布、同表结构）\n"
              "• O-d 的 DC1 物理下线用断连模拟，未在 KVM 上坚持停容器（会丢数据）\n"
              "• 写入吞吐受单客户端串行与跨机 HTTP 延迟限制",
              fill=LIGHT, body_size=10.5)
    label_box(s, 6.8, 4.25, 5.95, 2.1, "下一步 / 可改进",
              "• 用连接池批量写与本地 Mongo 直连，提高 E4 上限\n"
              "• DataNode 增加数据卷（KVM 队列不支持 named volume，需宿主 bind mount）\n"
              "• 用真正的课程 10 GB 数据再跑一次规模测试\n"
              "• 迁移可加断点续传与并行 HDFS 拷贝的进度上报",
              fill=LIGHT, body_size=10.5)

    # 12 summary
    s = slide("11 · 总结与分工", "功能齐、数据对、实验真跑、迁移可回切",
              "演示建议：先跑 /stats 与分片查询，再演示 bench 片段与 /admin/migrate-dc")
    txt(s, 0.55, 1.75, 12.25, 1.0,
        "**一句话结论**：用一张目录（nodes/fragments/stores）把五张表、两个副本集、HDFS 与备中心统一起来，"
        "查询走最少的节点、缓存抬高命中、故障自动切换，跨中心迁移只做“拷贝 + 目录翻转”。",
        size=13, line_spacing=1.25)
    data = [
        ["成员", "负责内容"],
        ["王浩然（lead）", "总体设计、部署与监控、热备/安全、跨中心迁移、报告与验收"],
        ["袁琳", "Loader、查询 API、join 与聚合管线、弹性操作（O-b/c/d）、fuzz 测试"],
    ]
    table(s, data, 0.55, 2.95, 7.4, 1.55, col_widths=[1.9, 5.5], font_size=11.5,
          header_size=11.5, row_heights=[0.4, 0.55, 0.55])
    box = rect(s, 8.25, 2.95, 4.5, 1.55, fill=NAVY, line=None)
    txt(s, 8.45, 3.08, 4.1, 1.3,
        "交付清单\n代码 · docs/report.md · docs/manual.md\nscripts/bench.py · scripts/fuzz.py\n"
        "docs/final-acceptance.pptx（本文件）",
        size=11, color=WHITE, line_spacing=1.2)
    txt(s, 0.55, 4.9, 12.25, 1.2,
        "**现场演示清单**：① /health + /stats 五表分片计数；② 定向路由 /users?region=Beijing 与 /articles/{aid}/text；"
        "③ /userreads/{uid} 的 join；④ 缓存第二轮命中；⑤ /admin/stores 与迁移/回切；"
        "⑥ 随机 fuzz 抽样。", size=11.5, line_spacing=1.25)
    txt(s, 0.55, 6.35, 12.25, 0.6,
        "（详细数字、步骤与失败处理见 docs/report.md 第 6 节与 docs/manual.md；图表数据源 docs/evaluation-results.md）",
        size=10, color=MUTED)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    prs.save(OUT)
    return OUT


if __name__ == "__main__":
    print(build())
