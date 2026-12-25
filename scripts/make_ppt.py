"""生成课程最终汇报 PPT（docs/final-acceptance.pptx）及配套图表（docs/ppt-assets/）。

用法：python3 scripts/make_ppt.py
依赖：python-pptx、matplotlib、numpy、Pillow。
实验数据来源：docs/evaluation-results.md、docs/evaluation-results-desktop.md、docs/run-2026-12-23.md。
演示视频与实机截图：docs/demo-live.mp4、docs/ppt-assets/ui-*.png。
"""

from __future__ import annotations

import os
import re
import subprocess

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as fm
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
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
DEMO_MP4 = os.path.join(ROOT, "docs", "demo-live.mp4")
OUT = os.path.join(ROOT, "docs", "final-acceptance.pptx")

# Typography & restrained academic-engineering palette
FONT = "Microsoft YaHei"
CODE_FONT = "Consolas"

INK = RGBColor(0x0F, 0x17, 0x2A)       # Deep slate ink
SLATE = RGBColor(0x33, 0x41, 0x55)     # Secondary body text
MUTED = RGBColor(0x64, 0x74, 0x8B)     # Captions / footers
NAVY = RGBColor(0x1E, 0x3A, 0x5F)      # Structural primary
BLUE = RGBColor(0x25, 0x63, 0xEB)      # Primary accent
TEAL = RGBColor(0x0D, 0x94, 0x88)      # Secondary accent
GREEN = RGBColor(0x05, 0x96, 0x69)     # Success / hit / pass
AMBER = RGBColor(0xD9, 0x77, 0x06)     # Warning / highlight
BORDER = RGBColor(0xE2, 0xE8, 0xF0)    # Hairline divider
BG_SOFT = RGBColor(0xF8, 0xFA, 0xFC)   # Subtle structural tint
BG_BLUE = RGBColor(0xEF, 0xF6, 0xFF)
BG_DARK = RGBColor(0x0F, 0x17, 0x2A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

# Hex palette for matplotlib
H_INK = "#0F172A"
H_SLATE = "#475569"
H_LINE = "#CBD5E1"
H_BG_SOFT = "#F8FAFC"
H_BG_TINT = "#EFF6FF"
H_BG_GREEN = "#ECFDF5"
H_BG_AMBER = "#FFFBEB"
H_NAVY = "#1E3A5F"
H_BLUE = "#2563EB"
H_TEAL = "#0D9488"
H_GREEN = "#059669"
H_AMBER = "#D97706"
H_CORAL = "#E11D48"


# =====================================================================
# Part 1: Publication-grade diagrams & charts (Matplotlib, 260 DPI)
# =====================================================================

def _setup_mpl_fonts() -> None:
    for p in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    ):
        if os.path.exists(p):
            fm.fontManager.addfont(p)
    available = {f.name for f in fm.fontManager.ttflist}
    for name in ("PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Heiti SC"):
        if name in available:
            plt.rcParams["font.family"] = [name, "DejaVu Sans"]
            break
    plt.rcParams["axes.unicode_minus"] = False


def _rbox(ax, x, y, w, h, fc="#FFFFFF", ec=H_LINE, lw=1.2, r=0.12, ls="-", zorder=2):
    p = FancyBboxPatch(
        (x, y), w, h,
        boxstyle=f"round,pad=0,rounding_size={r}",
        facecolor=fc, edgecolor=ec, linewidth=lw, linestyle=ls, zorder=zorder,
    )
    ax.add_patch(p)
    return p


def _arr(ax, x1, y1, x2, y2, color=H_SLATE, lw=1.4, ls="-", style="-|>", rad=0.0, zorder=3):
    a = FancyArrowPatch(
        (x1, y1), (x2, y2),
        arrowstyle=style,
        mutation_scale=12,
        linewidth=lw,
        linestyle=ls,
        color=color,
        connectionstyle=f"arc3,rad={rad}",
        zorder=zorder,
    )
    ax.add_patch(a)
    return a


def make_figures() -> dict[str, str]:
    _setup_mpl_fonts()
    os.makedirs(ASSETS, exist_ok=True)
    out: dict[str, str] = {}

    # 1. ER + Sharding Map
    fig, ax = plt.subplots(figsize=(8.2, 5.15))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.4)
    ax.axis("off")
    ax.text(0.15, 6.18, "逻辑关系模型（5 张结构化表 + HDFS 非结构化）", fontsize=10.5, fontweight="bold", color=H_SLATE)
    ax.text(6.65, 6.18, "物理存储落点", fontsize=10.5, fontweight="bold", color=H_SLATE)

    tables = [
        (0.15, 4.75, 2.75, 1.15, "User", "分片键: region", "10,000 行  (BJ 6,024 / HK 3,976)", H_NAVY),
        (3.30, 4.75, 2.75, 1.15, "Article", "分片键: category", "10,000 篇  (Sci 4,526 / Tech 5,474)", H_BLUE),
        (0.15, 3.05, 2.75, 1.15, "Read", "随 User.region 分片", "1,000,000 条  (BJ 574K / HK 426K)", H_NAVY),
        (3.30, 3.05, 2.75, 1.15, "Be-Read", "随 Article.category", "10,000 篇聚合  (由 Read 下推计算)", H_TEAL),
        (1.70, 1.35, 3.20, 1.15, "Popular-Rank", "分片键: temporalGranularity", "139 期 Top-5 (日117 / 周18 / 月4)", H_AMBER),
    ]
    for x, y, w, h, name, ktxt, mtxt, acc in tables:
        _rbox(ax, x, y, w, h, fc="#FFFFFF", ec=H_LINE, lw=1.2, r=0.10)
        _rbox(ax, x, y, 0.11, h, fc=acc, ec="none", lw=0, r=0.04, zorder=3)
        ax.text(x + 0.24, y + h - 0.30, name, fontsize=11.5, fontweight="bold", color=H_INK, va="center")
        ax.text(x + 0.24, y + h - 0.62, ktxt, fontsize=8.8, fontweight="bold", color=acc, va="center")
        ax.text(x + 0.24, y + 0.24, mtxt, fontsize=8.0, color=H_SLATE, va="center")

    _arr(ax, 1.52, 4.75, 1.52, 4.20, color=H_NAVY, lw=1.3)
    ax.text(1.62, 4.46, "uid 同片", fontsize=7.8, color=H_NAVY, fontweight="bold")
    _arr(ax, 2.90, 3.62, 3.30, 3.62, color=H_TEAL, lw=1.3)
    _arr(ax, 4.67, 4.75, 4.67, 4.20, color=H_BLUE, lw=1.2, style="<->")
    _arr(ax, 4.67, 3.05, 3.80, 2.50, color=H_AMBER, lw=1.3, rad=-0.12)
    ax.text(4.42, 2.66, "Top-5", fontsize=7.8, color=H_AMBER, fontweight="bold")

    _rbox(ax, 6.65, 4.15, 3.20, 1.75, fc=H_BG_TINT, ec=H_BLUE, lw=1.5, r=0.12)
    ax.text(6.85, 5.62, "DBMS1  (MongoDB · rs0)", fontsize=10.5, fontweight="bold", color=H_NAVY, va="center")
    ax.text(6.85, 5.20, "• User: region = Beijing  (6,024)", fontsize=8.4, color=H_INK)
    ax.text(6.85, 4.90, "• Read: Beijing 用户  (573,869)", fontsize=8.4, color=H_INK)
    ax.text(6.85, 4.60, "• Article & Be-Read: science 副本", fontsize=8.4, color=H_BLUE, fontweight="bold")
    ax.text(6.85, 4.30, "• Popular-Rank: daily  (117 期)", fontsize=8.4, color=H_INK)

    _rbox(ax, 6.65, 2.05, 3.20, 1.85, fc=H_BG_SOFT, ec=H_NAVY, lw=1.5, r=0.12)
    ax.text(6.85, 3.62, "DBMS2  (MongoDB · rs1)", fontsize=10.5, fontweight="bold", color=H_NAVY, va="center")
    ax.text(6.85, 3.20, "• User: region = HongKong  (3,976)", fontsize=8.4, color=H_INK)
    ax.text(6.85, 2.90, "• Read: HongKong 用户  (426,131)", fontsize=8.4, color=H_INK)
    ax.text(6.85, 2.60, "• Article & Be-Read: sci(副本)+tech", fontsize=8.4, color=H_BLUE, fontweight="bold")
    ax.text(6.85, 2.30, "• Popular-Rank: weekly + monthly (22)", fontsize=8.4, color=H_INK)

    _rbox(ax, 6.65, 0.35, 3.20, 1.40, fc=H_BG_GREEN, ec=H_GREEN, lw=1.5, r=0.12)
    ax.text(6.85, 1.46, "Hadoop HDFS  (非结构化载荷)", fontsize=10.2, fontweight="bold", color=H_GREEN, va="center")
    ax.text(6.85, 1.06, "• 正文 text.txt (每篇 1 份)", fontsize=8.4, color=H_INK)
    ax.text(6.85, 0.78, "• 图片 img*.jpg (每篇 1–5 张)", fontsize=8.4, color=H_INK)
    ax.text(6.85, 0.50, "• 视频 video.mp4 (5% 文章) · 40,507 文件", fontsize=8.4, color=H_INK)

    _arr(ax, 6.08, 5.42, 6.62, 5.42, color=H_BLUE, lw=1.4)
    _arr(ax, 6.08, 5.02, 6.62, 3.60, color=H_BLUE, lw=1.3, ls="--", rad=-0.08)
    _arr(ax, 6.08, 3.78, 6.62, 4.42, color=H_TEAL, lw=1.3)
    _arr(ax, 6.08, 3.42, 6.62, 2.95, color=H_TEAL, lw=1.3)
    _arr(ax, 4.92, 1.92, 6.62, 2.35, color=H_AMBER, lw=1.3)
    ax.text(6.35, 5.56, "sci", fontsize=7.4, color=H_BLUE, fontweight="bold", ha="center")
    ax.text(6.36, 2.02, "w/m", fontsize=7.4, color=H_AMBER, fontweight="bold", ha="center")

    _rbox(ax, 0.15, 0.35, 6.10, 0.68, fc=H_BG_SOFT, ec=H_LINE, lw=1.0, r=0.08)
    ax.text(0.32, 0.69, "非结构化解耦：Article 表仅保存文件名与 hdfsDir，大对象统一经 WebHDFS 落盘", fontsize=8.8, color=H_INK, va="center")
    _arr(ax, 6.26, 0.69, 6.62, 0.85, color=H_GREEN, lw=1.4)

    out["er"] = os.path.join(ASSETS, "fig-er-sharding.png")
    fig.tight_layout(pad=0.2)
    fig.savefig(out["er"], dpi=260, facecolor="white")
    plt.close(fig)

    # 2. Architecture
    fig, ax = plt.subplots(figsize=(12.2, 4.35))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 5.0)
    ax.axis("off")

    _rbox(ax, 5.75, 0.25, 4.95, 4.50, fc="#F8FAFC", ec="#94A3B8", lw=1.3, r=0.14, zorder=1)
    ax.text(5.95, 4.52, "DATA CENTER 1  (主数据中心 · Docker Compose)", fontsize=9.5, fontweight="bold", color=H_NAVY)
    _rbox(ax, 11.15, 0.25, 2.70, 4.50, fc="#F0FDFA", ec=H_TEAL, lw=1.3, r=0.14, ls="--", zorder=1)
    ax.text(11.32, 4.52, "DATA CENTER 2 (O-d)", fontsize=9.5, fontweight="bold", color=H_TEAL)

    _rbox(ax, 0.15, 1.75, 1.75, 1.75, fc="#FFFFFF", ec=H_NAVY, lw=1.4, r=0.12)
    ax.text(1.025, 3.16, "客户端 / 控制台", fontsize=10, fontweight="bold", color=H_NAVY, ha="center")
    ax.text(1.025, 2.68, "Web 查询控制台", fontsize=8.4, color=H_INK, ha="center")
    ax.text(1.025, 2.36, "实时监控面板", fontsize=8.4, color=H_INK, ha="center")
    ax.text(1.025, 2.04, "Swagger / CLI", fontsize=8.4, color=H_SLATE, ha="center")

    _rbox(ax, 2.35, 1.85, 2.95, 2.85, fc=H_BG_TINT, ec=H_BLUE, lw=1.6, r=0.14)
    ax.text(3.825, 4.38, "FastAPI 应用与路由层 (APP)", fontsize=10.5, fontweight="bold", color=H_BLUE, ha="center")
    for idx, line in enumerate([
        "• 目录驱动分片路由 (定向 / Fan-out 去重)",
        "• 分布式三表 Join (User⋈Read⋈Article)",
        "• MongoDB 聚合下推 (Be-Read / Top-5)",
        "• WebHDFS 307 代理读写非结构化文件",
        "• 2s 后台监控采样线程 (15 min 环形缓冲)",
        "• 弹性运维控制面 (O-b / O-c / O-d)",
    ]):
        ax.text(2.52, 3.92 - idx * 0.36, line, fontsize=8.2, color=H_INK, va="center")

    _rbox(ax, 2.35, 0.30, 1.42, 1.15, fc=H_BG_AMBER, ec=H_AMBER, lw=1.4, r=0.10)
    ax.text(3.06, 1.16, "ddb_meta 目录", fontsize=9.2, fontweight="bold", color=H_AMBER, ha="center")
    ax.text(3.06, 0.80, "nodes · fragments", fontsize=7.9, color=H_INK, ha="center")
    ax.text(3.06, 0.52, "stores (寄宿 rs0)", fontsize=7.7, color=H_SLATE, ha="center")

    _rbox(ax, 3.88, 0.30, 1.42, 1.15, fc="#FFFFFF", ec=H_CORAL, lw=1.4, r=0.10)
    ax.text(4.59, 1.16, "Redis 7 缓存", fontsize=9.2, fontweight="bold", color=H_CORAL, ha="center")
    ax.text(4.59, 0.80, "Cache-Aside", fontsize=7.9, color=H_INK, ha="center")
    ax.text(4.59, 0.52, "requirepass 鉴权", fontsize=7.7, color=H_SLATE, ha="center")

    for x, y, w, h, t, b, fc, ec in [
        (5.95, 3.35, 2.55, 0.92, "DBMS1 · rs0 (Primary)", "BJ 用户/读 · science副本 · daily", "#FFFFFF", H_NAVY),
        (5.95, 2.30, 2.55, 0.92, "DBMS2 · rs1 (Primary)", "HK 用户/读 · 全部文章 · 周/月榜", "#FFFFFF", H_NAVY),
        (5.95, 1.32, 2.55, 0.84, "DBMS3 · mongo3a (O-b)", "弹性扩容节点，接管 technology", H_BG_SOFT, H_SLATE),
        (5.95, 0.40, 4.55, 0.78, "Hadoop HDFS · DC1 (NameNode :50070 + DataNode :50075)", "文章正文 text.txt · 图片 1–5 张 · 视频 5%  (40,507 文件)", H_BG_GREEN, H_GREEN),
    ]:
        _rbox(ax, x, y, w, h, fc=fc, ec=ec, lw=1.3, r=0.10)
        ax.text(x + 0.14, y + h - 0.28, t, fontsize=8.8, fontweight="bold", color=ec, va="center")
        ax.text(x + 0.14, y + 0.24, b, fontsize=7.8, color=H_INK, va="center")

    _rbox(ax, 8.72, 2.30, 1.78, 1.97, fc="#EFF6FF", ec=H_BLUE, lw=1.2, r=0.10, ls="--")
    ax.text(9.61, 3.98, "Hot Standby (O-a)", fontsize=8.8, fontweight="bold", color=H_BLUE, ha="center")
    ax.text(9.61, 3.55, "rs0: mongo1b(S)", fontsize=7.8, color=H_INK, ha="center")
    ax.text(9.61, 3.28, "+ arb1 (Arbiter)", fontsize=7.6, color=H_SLATE, ha="center")
    ax.text(9.61, 2.92, "rs1: mongo2b(S)", fontsize=7.8, color=H_INK, ha="center")
    ax.text(9.61, 2.65, "+ arb2 (Arbiter)", fontsize=7.6, color=H_SLATE, ha="center")
    ax.text(9.61, 2.40, "主宕 ~10s 自动切主", fontsize=7.5, fontweight="bold", color=H_BLUE, ha="center")

    _rbox(ax, 11.33, 3.25, 2.34, 1.00, fc="#FFFFFF", ec=H_TEAL, lw=1.3, r=0.10)
    ax.text(12.50, 3.95, "DC2-DBMS1 (mongo4a)", fontsize=8.6, fontweight="bold", color=H_TEAL, ha="center")
    ax.text(12.50, 3.52, "承接 DBMS1 分片\n+ 镜像 ddb_meta", fontsize=7.6, color=H_INK, ha="center")
    _rbox(ax, 11.33, 2.05, 2.34, 1.00, fc="#FFFFFF", ec=H_TEAL, lw=1.3, r=0.10)
    ax.text(12.50, 2.75, "DC2-DBMS2 (mongo5a)", fontsize=8.6, fontweight="bold", color=H_TEAL, ha="center")
    ax.text(12.50, 2.32, "承接 DBMS2 分片\n(保持双副本拓扑)", fontsize=7.6, color=H_INK, ha="center")
    _rbox(ax, 11.33, 0.40, 2.34, 1.25, fc=H_BG_GREEN, ec=H_TEAL, lw=1.3, r=0.10)
    ax.text(12.50, 1.34, "HDFS · DC2", fontsize=8.8, fontweight="bold", color=H_TEAL, ha="center")
    ax.text(12.50, 0.88, "NameNode2 (:50071)\nDataNode2 (:50076)\nWebHDFS 流式同步", fontsize=7.6, color=H_INK, ha="center")

    _arr(ax, 1.90, 2.62, 2.35, 2.62, color=H_NAVY, lw=1.5, style="<->")
    _arr(ax, 3.06, 1.85, 3.06, 1.45, color=H_AMBER, lw=1.4, style="<->")
    _arr(ax, 4.59, 1.85, 4.59, 1.45, color=H_CORAL, lw=1.4, style="<->")
    bus_x = 5.55
    ax.plot([5.30, bus_x], [3.25, 3.25], color=H_NAVY, lw=1.5)
    ax.plot([bus_x, bus_x], [0.79, 3.81], color=H_NAVY, lw=1.5)
    _arr(ax, bus_x, 3.81, 5.95, 3.81, color=H_NAVY, lw=1.4)
    _arr(ax, bus_x, 2.76, 5.95, 2.76, color=H_NAVY, lw=1.4)
    _arr(ax, bus_x, 1.74, 5.95, 1.74, color=H_SLATE, lw=1.2, ls="--")
    _arr(ax, bus_x, 0.79, 5.95, 0.79, color=H_GREEN, lw=1.4)
    _arr(ax, 8.50, 3.78, 8.72, 3.78, color=H_BLUE, lw=1.2, style="<->")
    _arr(ax, 8.50, 2.78, 8.72, 2.78, color=H_BLUE, lw=1.2, style="<->")
    _arr(ax, 10.70, 3.20, 11.15, 3.20, color=H_TEAL, lw=1.8, ls="--")
    _arr(ax, 10.70, 0.85, 11.15, 0.85, color=H_TEAL, lw=1.8, ls="--")
    ax.text(10.92, 2.02, "O-d\n迁移", fontsize=8.0, fontweight="bold", color=H_TEAL, ha="center", va="center")

    out["arch"] = os.path.join(ASSETS, "fig-architecture.png")
    fig.tight_layout(pad=0.15)
    fig.savefig(out["arch"], dpi=260, facecolor="white")
    plt.close(fig)

    # 3. Join + Aggregation Pushdown
    fig, ax = plt.subplots(figsize=(12.2, 2.65))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 3.0)
    ax.axis("off")

    _rbox(ax, 0.08, 0.12, 6.70, 2.76, fc=H_BG_SOFT, ec=H_LINE, lw=1.2, r=0.12)
    ax.text(0.32, 2.58, "分布式三表 Join：User ⋈ Read ⋈ Article（同片本地优先）", fontsize=10.0, fontweight="bold", color=H_NAVY)
    for x, y, w, h, t, b, acc in [
        (0.30, 0.48, 1.80, 1.72, "① 定位 User", "按 uid 命中节点\n(如 mongo1a)\n解析 region", H_BLUE),
        (2.48, 0.48, 1.90, 1.72, "② 本地查 Read", "Read 与 User 同片\n同节点零跨网拉取\njoin_node_local", H_GREEN),
        (4.76, 0.48, 1.82, 1.72, "③ 批量取 Article", "提取 aid 集合\n跨节点 $in 批量取\n内存拼装返回", H_NAVY),
    ]:
        _rbox(ax, x, y, w, h, fc="#FFFFFF", ec=acc, lw=1.3, r=0.10)
        ax.text(x + w / 2, y + h - 0.30, t, fontsize=9.0, fontweight="bold", color=acc, ha="center", parse_math=False)
        ax.text(x + w / 2, y + 0.68, b, fontsize=7.9, color=H_INK, ha="center", va="center", linespacing=1.35, parse_math=False)
    _arr(ax, 2.12, 1.34, 2.46, 1.34, color=H_SLATE, lw=1.4)
    _arr(ax, 4.40, 1.34, 4.74, 1.34, color=H_SLATE, lw=1.4)

    _rbox(ax, 7.12, 0.12, 6.80, 2.76, fc=H_BG_SOFT, ec=H_LINE, lw=1.2, r=0.12)
    ax.text(7.36, 2.58, "聚合管线下推：100 万 Read → Be-Read 与 Popular-Rank", fontsize=10.0, fontweight="bold", color=H_TEAL)
    for x, y, w, h, t, b, acc in [
        (7.34, 0.48, 1.96, 1.72, "① 节点侧下推", "DBMS1 / DBMS2 各自\n$group + $addToSet\n不回传 100 万原始行", H_TEAL),
        (9.66, 0.48, 1.90, 1.72, "② 应用侧轻量归并", "局部计数相加\nuid 集合取并集\n时间戳取最大值", H_BLUE),
        (11.92, 0.48, 1.80, 1.72, "③ 按目录写回", "Be-Read 写回双副本\n日/周/月 Top-5\n分片写回榜单表", H_AMBER),
    ]:
        _rbox(ax, x, y, w, h, fc="#FFFFFF", ec=acc, lw=1.3, r=0.10)
        ax.text(x + w / 2, y + h - 0.30, t, fontsize=9.0, fontweight="bold", color=acc, ha="center", parse_math=False)
        ax.text(x + w / 2, y + 0.68, b, fontsize=7.9, color=H_INK, ha="center", va="center", linespacing=1.35, parse_math=False)
    _arr(ax, 9.32, 1.34, 9.64, 1.34, color=H_SLATE, lw=1.4)
    _arr(ax, 11.58, 1.34, 11.90, 1.34, color=H_SLATE, lw=1.4)

    out["join"] = os.path.join(ASSETS, "fig-join-pushdown.png")
    fig.tight_layout(pad=0.15)
    fig.savefig(out["join"], dpi=260, facecolor="white")
    plt.close(fig)

    # 4. E1 & E2
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 3.45))
    labels = ["均值", "p50", "p95"]
    x = np.arange(3)
    w = 0.34
    ax1.grid(axis="y", color="#E2E8F0", linestyle="--", linewidth=0.8)
    ax1.set_axisbelow(True)
    b1 = ax1.bar(x - w / 2, [52.5, 59.9, 63.7], w, label="定向路由 (region=Beijing)", color=H_NAVY)
    b2 = ax1.bar(x + w / 2, [70.9, 72.0, 123.1], w, label="全节点 Fan-out (无条件)", color="#94A3B8")
    ax1.bar_label(b1, fmt="%.1f", fontsize=9.5, padding=3, color=H_INK, fontweight="bold")
    ax1.bar_label(b2, fmt="%.1f", fontsize=9.5, padding=3, color=H_SLATE)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=10, color=H_INK)
    ax1.set_ylabel("延迟 (ms)", fontsize=10, color=H_SLATE)
    ax1.set_title("E1 定向路由 vs Fan-out（GET /users, n=100）", fontsize=11, fontweight="bold", color=H_INK, pad=10)
    ax1.legend(frameon=False, fontsize=9, loc="upper left")
    ax1.spines[["top", "right"]].set_visible(False)
    ax1.spines[["left", "bottom"]].set_color("#CBD5E1")
    ax1.set_ylim(0, 148)
    ax1.annotate("p95 降低 48%", xy=(2 - w / 2, 75), xytext=(1.32, 114),
                 arrowprops=dict(arrowstyle="->", color=H_BLUE, lw=1.3),
                 fontsize=9.5, fontweight="bold", color=H_BLUE)

    x2 = np.arange(2)
    ax2.grid(axis="y", color="#E2E8F0", linestyle="--", linewidth=0.8)
    ax2.set_axisbelow(True)
    b3 = ax2.bar(x2 - w / 2, [39.1, 106.4], w, label="第一轮冷查 (Cache Miss)", color="#F59E0B")
    b4 = ax2.bar(x2 + w / 2, [12.3, 59.9], w, label="第二轮热查 (Cache Hit · 100%)", color=H_GREEN)
    ax2.bar_label(b3, fmt="%.1f", fontsize=9.5, padding=3, color=H_INK)
    ax2.bar_label(b4, fmt="%.1f", fontsize=9.5, padding=3, color=H_GREEN, fontweight="bold")
    ax2.set_xticks(x2)
    ax2.set_xticklabels(["/articles/{aid}", "/userreads/{uid}"], fontsize=10, color=H_INK)
    ax2.set_ylabel("p50 延迟 (ms)", fontsize=10, color=H_SLATE)
    ax2.set_title("E2 Redis Cache-Aside 加速（第二轮命中率 100%）", fontsize=11, fontweight="bold", color=H_INK, pad=10)
    ax2.legend(frameon=False, fontsize=9, loc="upper left")
    ax2.spines[["top", "right"]].set_visible(False)
    ax2.spines[["left", "bottom"]].set_color("#CBD5E1")
    ax2.set_ylim(0, 152)
    ax2.text(0, 56, "3.18× 加速\n(本机 2.0×)", ha="center", fontsize=9.2, fontweight="bold", color=H_GREEN)
    ax2.text(1, 126, "1.78× 加速\n(本机 6.4×)", ha="center", fontsize=9.2, fontweight="bold", color=H_GREEN)

    out["e1e2"] = os.path.join(ASSETS, "fig-perf-e1e2.png")
    fig.tight_layout(w_pad=2.5)
    fig.savefig(out["e1e2"], dpi=260, facecolor="white")
    plt.close(fig)

    # 5. Load breakdown
    fig, ax = plt.subplots(figsize=(7.6, 2.25))
    left = 0.0
    for name, val, col in [
        ("User 10K (0.1s)", 0.1, H_NAVY),
        ("Article 10K + HDFS 上传 (390.9s · 93.2%)", 390.9, H_AMBER),
        ("Read 1M (9.5s)", 9.5, H_GREEN),
        ("索引与初始化 (18.9s)", 18.9, "#64748B"),
    ]:
        ax.barh([0], [val], left=left, color=col, height=0.46, label=name)
        if val > 30:
            ax.text(left + val / 2, 0, "390.9 s  (HDFS 小文件 I/O 主导)", ha="center", va="center",
                    color="white", fontsize=10, fontweight="bold")
        left += val
    ax.set_xlim(0, 430)
    ax.set_ylim(-0.48, 0.48)
    ax.set_yticks([])
    ax.set_xlabel("耗时 (s)", fontsize=9.5, color=H_SLATE)
    ax.set_title("全量加载耗时分解（总计 419.4 s · 10K 用户 / 10K 文章 / 1M 阅读 / 40,507 文件）",
                 fontsize=10.5, fontweight="bold", color=H_INK, pad=8)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#CBD5E1")
    fig.subplots_adjust(top=0.80, bottom=0.46, left=0.02, right=0.98)
    handles, lbls = ax.get_legend_handles_labels()
    fig.legend(handles, lbls, loc="lower center", bbox_to_anchor=(0.5, 0.02),
               frameon=False, fontsize=8.5, ncol=2, columnspacing=1.5)
    out["load"] = os.path.join(ASSETS, "fig-perf-load.png")
    fig.savefig(out["load"], dpi=260, facecolor="white")
    plt.close(fig)

    # 6. E4 & E5
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.6, 2.75), gridspec_kw={"width_ratios": [1, 1.15]})
    for a in (a1, a2):
        a.grid(axis="y", color="#E2E8F0", linestyle="--", linewidth=0.8)
        a.set_axisbelow(True)
        a.spines[["top", "right"]].set_visible(False)
        a.spines[["left", "bottom"]].set_color("#CBD5E1")
    x = np.arange(2)
    b1 = a1.bar(x - w / 2, [418.9, 273.1], w, label="Win11 本机", color=H_BLUE)
    b2 = a1.bar(x + w / 2, [62.8, 24.4], w, label="KVM 容器", color=H_NAVY)
    a1.bar_label(b1, fmt="%.0f", fontsize=8.8, padding=2, color=H_BLUE, fontweight="bold")
    a1.bar_label(b2, fmt="%.1f", fontsize=8.8, padding=2, color=H_NAVY)
    a1.set_xticks(x)
    a1.set_xticklabels(["POST /users", "POST /reads"], fontsize=9.2)
    a1.set_ylabel("ops/s", fontsize=9.5, color=H_SLATE)
    a1.set_title("E4 串行写入吞吐", fontsize=10.5, fontweight="bold", color=H_INK, pad=8)
    a1.set_ylim(0, 490)
    a1.legend(frameon=False, fontsize=8.2, loc="upper right")

    b3 = a2.bar(x - w / 2, [15.8, 11.6], w, label="Win11 本机", color=H_GREEN)
    b4 = a2.bar(x + w / 2, [200.3, 22.2], w, label="KVM (1GiB)", color=H_AMBER)
    a2.bar_label(b3, fmt="%.1fs", fontsize=8.8, padding=2, color=H_GREEN, fontweight="bold")
    a2.bar_label(b4, fmt="%.1fs", fontsize=8.8, padding=2, color=H_AMBER)
    a2.set_xticks(x)
    a2.set_xticklabels(["populate-beread\n(1M→10K)", "compute-ranks\n(139 期)"], fontsize=9.0)
    a2.set_ylabel("耗时 (s)", fontsize=9.5, color=H_SLATE)
    a2.set_title("E5 聚合管线下推耗时", fontsize=10.5, fontweight="bold", color=H_INK, pad=8)
    a2.set_ylim(0, 245)
    a2.legend(frameon=False, fontsize=8.2, loc="upper right")
    out["e4e5"] = os.path.join(ASSETS, "fig-perf-e4e5.png")
    fig.tight_layout(w_pad=1.6)
    fig.savefig(out["e4e5"], dpi=260, facecolor="white")
    plt.close(fig)

    # 7. O-d Migration Flow
    fig, ax = plt.subplots(figsize=(12.2, 2.05))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 2.35)
    ax.axis("off")
    stages = [
        (0.10, "STAGE 01", "探测与注册 DC2", "校验 DC2 节点可达性\nmongo4a/5a 写入 nodes\n不可达即中止（零影响）", H_NAVY, "#FFFFFF"),
        (3.65, "STAGE 02", "全量数据搬运", "13 成员片段拷贝 + 建索引\nWebHDFS 16 并发流式复制\n保持 science 双副本拓扑", H_BLUE, H_BG_TINT),
        (7.20, "STAGE 03", "双对账 (Fail-Closed)", "逐片段核验源/目标文档数\n核验 HDFS 文件数与字节数\n任一偏差即在翻转前中止", H_AMBER, H_BG_AMBER),
        (10.75, "STAGE 04", "目录翻转与秒级回切", "原子重写 fragments & stores\nddb_meta 镜像至 DC2 + 清缓存\nDC1 保留数据 → 4.6s 回切", H_GREEN, H_BG_GREEN),
    ]
    for idx, (x, tag, title, body, acc, fc) in enumerate(stages):
        _rbox(ax, x, 0.12, 3.15, 2.10, fc=fc, ec=acc, lw=1.4, r=0.12)
        ax.text(x + 0.16, 1.94, tag, fontsize=8.0, fontweight="bold", color=acc)
        ax.text(x + 0.16, 1.62, title, fontsize=10.2, fontweight="bold", color=H_INK)
        ax.text(x + 0.16, 0.80, body, fontsize=8.2, color=H_SLATE, va="center", linespacing=1.42)
        if idx < 3:
            _arr(ax, x + 3.19, 1.17, x + 3.51, 1.17, color=H_SLATE, lw=1.6)
    out["od"] = os.path.join(ASSETS, "fig-od-flow.png")
    fig.tight_layout(pad=0.12)
    fig.savefig(out["od"], dpi=260, facecolor="white")
    plt.close(fig)

    return out


# =====================================================================
# Part 2: Clean flat editorial PPTX helpers (Zero drop shadows!)
# =====================================================================

_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def _strip_shadow(shape) -> None:
    shape.shadow.inherit = False
    sp = shape._element
    spPr = sp.spPr
    for el in list(spPr):
        if el.tag.endswith("effectLst"):
            spPr.remove(el)
    # Also zero out default style effectRef (which adds drop shadow in LibreOffice & PowerPoint)
    style = sp.find(qn("p:style"))
    if style is not None:
        eff = style.find(qn("a:effectRef"))
        if eff is not None:
            eff.set("idx", "0")


def _set_run_font(run, size=14, bold=False, color=INK, font_name=FONT) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = font_name
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", FONT)


def txt(
    slide, left, top, width, height, text,
    size=13.5, bold=False, color=INK, align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP, line_spacing=1.24, space_after=4,
    code_color=BLUE,
):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.02)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    for i, line in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        pos = 0
        for m in _INLINE_RE.finditer(line):
            if m.start() > pos:
                r = p.add_run()
                r.text = line[pos : m.start()]
                _set_run_font(r, size=size, bold=bold, color=color)
            tok = m.group(0)
            r = p.add_run()
            if tok.startswith("**"):
                r.text = tok[2:-2]
                _set_run_font(r, size=size, bold=True, color=color)
            else:
                r.text = tok[1:-1]
                _set_run_font(r, size=max(size - 0.8, 9.5), bold=bold, color=code_color, font_name=CODE_FONT)
            pos = m.end()
        if pos < len(line) or not line:
            r = p.add_run()
            r.text = line[pos:]
            _set_run_font(r, size=size, bold=bold, color=color)
    return box


def flat_rect(slide, left, top, width, height, fill=BG_SOFT, line=None, line_pt=0.75):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(line_pt)
    _strip_shadow(s)
    return s


def add_framed_image(slide, img_path, left, top, width=None, height=None):
    kw = {}
    if width is not None:
        kw["width"] = Inches(width)
    if height is not None:
        kw["height"] = Inches(height)
    pic = slide.shapes.add_picture(img_path, Inches(left), Inches(top), **kw)
    pic.line.color.rgb = BORDER
    pic.line.width = Pt(0.75)
    return pic


def header(slide, section: str, title: str, subtitle: str = "") -> None:
    # Subtle top accent bar (editorial, not heavy sidebar)
    flat_rect(slide, 0.65, 0.38, 0.42, 0.05, fill=BLUE)
    txt(slide, 1.18, 0.27, 6.0, 0.28, section, size=10.5, bold=True, color=BLUE, space_after=0)
    txt(slide, 0.65, 0.58, 12.0, 0.56, title, size=25, bold=True, color=INK, space_after=0)
    if subtitle:
        txt(slide, 0.65, 1.12, 12.0, 0.34, subtitle, size=12, color=MUTED, space_after=0)
    flat_rect(slide, 0.65, 1.50 if subtitle else 1.28, 12.03, 0.015, fill=BORDER)


def footer(slide, page: int, total: int = 12) -> None:
    flat_rect(slide, 0.65, 7.06, 12.03, 0.01, fill=BORDER)
    txt(
        slide, 0.65, 7.12, 9.0, 0.26,
        "分布式数据库系统课程项目 · DDB (Ylmy21/ddb-distributed-dbms)",
        size=9, color=MUTED, space_after=0,
    )
    txt(
        slide, 11.4, 7.12, 1.28, 0.26,
        f"{page:02d} / {total:02d}",
        size=9, bold=True, color=MUTED, align=PP_ALIGN.RIGHT, space_after=0,
    )


def clean_table(
    slide, data, left, top, width, height,
    col_widths=None, font_size=11.5, header_size=11.5,
    first_col_bold=True, row_heights=None, align_center_from=99,
):
    rows, cols = len(data), len(data[0])
    shp = slide.shapes.add_table(rows, cols, Inches(left), Inches(top), Inches(width), Inches(height))
    tbl = shp.table
    if col_widths:
        tot = sum(col_widths)
        for i, cw in enumerate(col_widths):
            tbl.columns[i].width = Inches(width * cw / tot)
    if row_heights:
        for i, rh in enumerate(row_heights):
            tbl.rows[i].height = Inches(rh)
    for ri, row in enumerate(data):
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.margin_left = cell.margin_right = Inches(0.10)
            cell.margin_top = cell.margin_bottom = Inches(0.05)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text = ""
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if ci >= align_center_from else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = str(val)
            if ri == 0:
                _set_run_font(r, size=header_size, bold=True, color=WHITE)
                cell.fill.solid()
                cell.fill.fore_color.rgb = NAVY
            else:
                _set_run_font(r, size=font_size, bold=(first_col_bold and ci == 0), color=INK)
                cell.fill.solid()
                cell.fill.fore_color.rgb = WHITE if ri % 2 else BG_SOFT
    return tbl


def _get_video_duration_str(mp4_path: str) -> str:
    if not os.path.exists(mp4_path):
        return ""
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", mp4_path],
            text=True,
        ).strip()
        secs = int(round(float(out)))
        return f"{secs // 60}:{secs % 60:02d}"
    except Exception:
        return ""


# =====================================================================
# Part 3: 12-Slide Human-Centered Presentation Deck
# =====================================================================

def build() -> str:
    figs = make_figures()
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    total_pages = 12
    page = 0

    def new_slide(section: str, title: str, sub: str = ""):
        nonlocal page
        page += 1
        s = prs.slides.add_slide(blank)
        header(s, section, title, sub)
        footer(s, page, total_pages)
        return s

    # -----------------------------------------------------------------
    # Slide 1: Cover (Clean editorial dark slate + crisp geometric accent)
    # -----------------------------------------------------------------
    page += 1
    s = prs.slides.add_slide(blank)
    flat_rect(s, 0, 0, 13.333, 7.5, fill=BG_DARK)
    # Right subtle structural panel
    flat_rect(s, 9.25, 0, 4.083, 7.5, fill=RGBColor(0x16, 0x22, 0x38))
    flat_rect(s, 9.25, 0, 0.04, 7.5, fill=BLUE)

    # Left main title block
    flat_rect(s, 0.95, 1.48, 0.65, 0.06, fill=BLUE)
    txt(s, 0.95, 1.72, 7.8, 0.35, "DISTRIBUTED DATABASE SYSTEMS · COURSE PROJECT",
        size=12, bold=True, color=RGBColor(0x60, 0xA5, 0xFA))
    txt(s, 0.95, 2.22, 8.0, 1.95, "DDB：元数据目录驱动的\n分布式阅读数据中心",
        size=38, bold=True, color=WHITE, line_spacing=1.18)
    txt(s, 0.95, 4.30, 7.8, 0.85,
        "五表规则分片 · 非结构化 HDFS 托管 · 分布式 Join 与聚合下推\n副本集热备 · 在线扩缩容 · 跨数据中心整体迁移（O-a ~ O-d）",
        size=14, color=RGBColor(0xCB, 0xD5, 0xE1), line_spacing=1.45)

    flat_rect(s, 0.95, 5.55, 6.2, 0.015, fill=RGBColor(0x33, 0x41, 0x55))
    txt(s, 0.95, 5.78, 7.5, 0.40, "汇报团队：王浩然（组长）、袁琳", size=14.5, bold=True, color=WHITE)
    txt(s, 0.95, 6.22, 7.5, 0.35, "代码仓库：github.com/Ylmy21/ddb-distributed-dbms   ·   2026 年 12 月",
        size=11.5, color=RGBColor(0x94, 0xA3, 0xB8))

    # Right side: crisp system scale snapshot
    txt(s, 9.75, 1.50, 3.1, 0.35, "系统实测规模", size=12, bold=True, color=RGBColor(0x94, 0xA3, 0xB8))
    metrics = [
        ("1,000,000", "Read 行为记录（5 张关系表）"),
        ("40,507", "HDFS 非结构化文件（748 MB）"),
        ("2 + 1 + 2", "DC1 双副本集 + 扩容 + DC2 备中心"),
        ("4 / 4", "全部可选高级功能（O-a ~ O-d）"),
    ]
    for idx, (num, desc) in enumerate(metrics):
        y = 2.08 + idx * 1.18
        txt(s, 9.75, y, 3.2, 0.48, num, size=26, bold=True, color=WHITE, space_after=0)
        txt(s, 9.75, y + 0.50, 3.2, 0.38, desc, size=11, color=RGBColor(0x94, 0xA3, 0xB8), space_after=0)
        if idx < 3:
            flat_rect(s, 9.75, y + 0.96, 2.8, 0.01, fill=RGBColor(0x27, 0x35, 0x4F))

    # -----------------------------------------------------------------
    # Slide 2: Course Requirements & Data Modeling (§2 & §3)
    # -----------------------------------------------------------------
    s = new_slide(
        "01 · 题目需求与数据建模",
        "五张关系表按业务语义分片，非结构化载荷托管至 HDFS",
        "严格对齐课程任务书 §2–§5：4 项核心数据操作 + 实时监控 + 4 项可选高可用/迁移能力全部实现",
    )
    s.shapes.add_picture(figs["er"], Inches(0.60), Inches(1.70), width=Inches(8.15))

    # Right editorial checklist (no boxes, clean typographic hierarchy)
    rx = 9.05
    txt(s, rx, 1.72, 3.7, 0.34, "核心要求（100% 交付）", size=14, bold=True, color=NAVY)
    flat_rect(s, rx, 2.08, 3.60, 0.02, fill=BLUE)
    core_items = [
        "**批量分片加载**：10K 用户 / 10K 文章 / 1M 阅读，自动维护 science 双副本与 HDFS 写入",
        "**查询与分布式 Join**：条件定向路由、无条件 fan-out 去重、`User ⋈ Read ⋈ Article`",
        "**派生表计算**：聚合 `Read` 填充 `Be-Read`，生成日/周/月 Top-5 `Popular-Rank`",
        "**实时运行监控**：2s 采集节点状态、数据量与落点、QPS 负载、Redis/HDFS 指标",
    ]
    for i, item in enumerate(core_items):
        txt(s, rx, 2.22 + i * 0.64, 3.65, 0.60, item, size=10.8, color=SLATE, line_spacing=1.22, space_after=0)

    txt(s, rx, 4.92, 3.7, 0.34, "可选高级功能（O-a ~ O-d 全完成）", size=14, bold=True, color=TEAL)
    flat_rect(s, rx, 5.28, 3.60, 0.02, fill=TEAL)
    opt_items = [
        "**O-a 热备容错**：rs0 / rs1 副本集自动选主",
        "**O-b 在线扩容**：DBMS3 加入接管 `technology`",
        "**O-c 摘除节点**：独占片段迁移，查询不中断",
        "**O-d 跨中心迁移**：DC1 → DC2 全栈搬迁与回切",
    ]
    for i, item in enumerate(opt_items):
        txt(s, rx, 5.40 + i * 0.39, 3.65, 0.36, item, size=11, color=INK, line_spacing=1.15, space_after=0)

    # -----------------------------------------------------------------
    # Slide 3: System Architecture (mapped to Fig. 1)
    # -----------------------------------------------------------------
    s = new_slide(
        "02 · 系统整体架构",
        "应用层目录路由 + 双副本集 DBMS + HDFS + 独立备中心",
        "对应任务书 Fig. 1 数据中心拓扑：所有分片落点、主备连接与 HDFS 入口统一由 ddb_meta 目录驱动",
    )
    s.shapes.add_picture(figs["arch"], Inches(0.62), Inches(1.68), width=Inches(12.10))

    # Bottom 3 clean editorial pillars (top colored line, NO rounded shadow boxes)
    pillars = [
        (BLUE, "单一事实源（ddb_meta）", "应用代码不写死任何节点与分片规则；扩容、摘除与跨中心迁移全部转化为“数据搬运 + 目录原子翻转”。"),
        (GREEN, "结构化与非结构化解耦", "MongoDB 副本集承载高频结构化查询与聚合，HDFS 经 WebHDFS 307 重定向流式托管正文、图片与视频。"),
        (AMBER, "安全与可复现部署", "DC1 / DC2 均以 Docker Compose 编排，端口仅绑定 `127.0.0.1` + Redis 密码鉴权，并提供固定种子生成器。"),
    ]
    for i, (col, head, body) in enumerate(pillars):
        px = 0.65 + i * 4.10
        flat_rect(s, px, 5.88, 3.82, 0.035, fill=col)
        txt(s, px, 5.98, 3.82, 0.30, head, size=12.5, bold=True, color=INK, space_after=0)
        txt(s, px, 6.28, 3.82, 0.72, body, size=10.5, color=SLATE, line_spacing=1.25, space_after=0)

    # -----------------------------------------------------------------
    # Slide 4: Catalog-Driven Routing, Distributed Join & Pushdown
    # -----------------------------------------------------------------
    s = new_slide(
        "03 · 核心机制：路由、Join 与聚合下推",
        "目录驱动最小节点访问，同片共置避免跨网大表 Join",
        "读路径 10s 目录缓存 + 写操作立即失效；写路径自动展开多副本节点并做前置唯一性校验",
    )
    # Top: Clean hairline catalog table (left) + key routing rules (right)
    cat_data = [
        ["目录集合", "核心字段", "运行时职责"],
        ["nodes", "逻辑节点 → 副本集候选串、角色、DC 归属", "探测 hello() 选主、故障自动重连"],
        ["fragments", "表 → 分片条件 / 派生规则 → 目标节点列表", "定向路由、science 双写、扩缩与迁移"],
        ["stores", "WebHDFS 入口、DataNode 映射、JMX 地址", "非结构化读写与 O-d 存储指针翻转"],
    ]
    clean_table(
        s, cat_data, 0.65, 1.72, 8.20, 2.02,
        col_widths=[1.45, 3.85, 2.90], font_size=10.8, header_size=11.5,
        row_heights=[0.42, 0.52, 0.54, 0.54],
    )
    flat_rect(s, 9.10, 1.72, 3.58, 2.02, fill=BG_SOFT, line=BORDER)
    flat_rect(s, 9.10, 1.72, 0.06, 2.02, fill=BLUE)
    txt(s, 9.32, 1.84, 3.25, 0.30, "路由与一致性要点", size=12.5, bold=True, color=NAVY)
    txt(
        s, 9.32, 2.18, 3.25, 1.50,
        "• **定向优先**：带 `region`/`category`/`uid` 只访问目标分片\n"
        "• **Fan-out 去重**：无条件查询广播后按业务 `id` 去重（消除双副本重复）\n"
        "• **拼写归一化**：统一兼容 `Hong Kong` 与 `HongKong`",
        size=10.6, color=SLATE, line_spacing=1.30, space_after=4,
    )

    # Bottom: Join & Pushdown diagram
    s.shapes.add_picture(figs["join"], Inches(0.62), Inches(3.98), width=Inches(12.10))

    # -----------------------------------------------------------------
    # Slide 5: Live Web Console & Real-Time Monitoring Screenshots
    # -----------------------------------------------------------------
    s = new_slide(
        "04 · Web 控制台与实时监控",
        "统一控制台覆盖分片查询、Top-5 榜单与集群运行监控",
        "截图直接采自本机运行的 FastAPI + Docker 实机集群（10K 用户 / 10K 文章 / 1M 阅读）",
    )
    ui_mon = os.path.join(ASSETS, "ui-monitor-dc1.png")
    ui_pop = os.path.join(ASSETS, "ui-popular.png")
    ui_join = os.path.join(ASSETS, "ui-join.png")

    if os.path.exists(ui_mon):
        add_framed_image(s, ui_mon, 0.65, 1.68, height=4.84)
        txt(s, 0.65, 6.58, 6.10, 0.42,
            "**实时监控面板**：2s 采集应用 QPS 与双 DBMS 速率，同屏显示副本集主备、五表分布、HDFS/Redis 与分片目录。",
            size=9.8, color=SLATE, line_spacing=1.20)
    if os.path.exists(ui_pop):
        add_framed_image(s, ui_pop, 7.68, 1.68, width=5.00)
        txt(s, 7.68, 4.66, 5.00, 0.24, "Top-5 热门榜 · 点击“查看”实时拉取 HDFS 正文", size=9.8, bold=True, color=NAVY)
    if os.path.exists(ui_join):
        add_framed_image(s, ui_join, 7.68, 4.96, width=5.00)
        txt(s, 7.68, 6.84, 5.00, 0.22, "User ⋈ Read ⋈ Article 控制台 · 显示本地同片聚合节点", size=9.8, bold=True, color=NAVY)

    # -----------------------------------------------------------------
    # Slide 6: Performance Evaluation I (E1, E2, E3)
    # -----------------------------------------------------------------
    s = new_slide(
        "05 · 性能评估（一）：路由、缓存与分布式 Join",
        "定向路由显著收敛尾延迟，Redis 缓存实现 2×–6.4× 读加速",
        "使用 scripts/bench.py 在 KVM 受限容器栈（1 GiB/容器）与 Win11 本机双环境独立复测",
    )
    s.shapes.add_picture(figs["e1e2"], Inches(0.65), Inches(1.66), width=Inches(12.00))

    perf_tbl = [
        ["测试环境", "E1 定向 vs Fan-out (p50 / p95)", "E2 缓存加速 (/articles · /userreads)", "E3 分布式 Join (mean / p50 / p95)"],
        ["Windows 11 本机 (无代理直连)", "2.2 vs 3.0 ms  (p95: 2.6 vs 3.5)", "3.0→1.5 ms (2.0×) · 12.8→2.0 ms (6.4×)", "2.0 / 2.0 / 2.3 ms"],
        ["KVM 容器栈 (1 GiB + 端口转发)", "59.9 vs 72.0 ms  (p95: 63.7 vs 123.1)", "39.1→12.3 ms (3.18×) · 106.4→59.9 ms (1.78×)", "57.7 / 60.0 / 67.6 ms"],
    ]
    clean_table(
        s, perf_tbl, 0.65, 5.26, 12.03, 1.38,
        col_widths=[3.1, 3.1, 3.5, 2.33], font_size=10.5, header_size=11,
        row_heights=[0.42, 0.48, 0.48], align_center_from=1,
    )
    txt(s, 0.65, 6.72, 12.03, 0.28,
        "注：两个环境绝对延迟因宿主机转发开销不同呈量级差异，但路由收益、100% 第二轮缓存命中率及 Join 同片优势定性完全一致。",
        size=9.8, color=MUTED)

    # -----------------------------------------------------------------
    # Slide 7: Performance Evaluation II (Bulk Load, E4, E5)
    # -----------------------------------------------------------------
    s = new_slide(
        "06 · 性能评估（二）：批量加载、写入与聚合下推",
        "百万阅读 9.5 秒入库；聚合下推免除大表跨网传输",
        "加载瓶颈集中在 40,507 个 HDFS 小文件并发上传（占比 93%）；关系数据批量写入与聚合效率高",
    )
    s.shapes.add_picture(figs["load"], Inches(0.62), Inches(1.66), width=Inches(7.75))
    s.shapes.add_picture(figs["e4e5"], Inches(0.62), Inches(4.06), width=Inches(7.75))

    # Right side: 3 crisp editorial insights with headline numbers
    rx = 8.68
    insights = [
        (BLUE, "9.5 s", "百万 Read 记录分片入库",
         "按节点分桶 2,000 行 `insert_many` 批量写；10K 用户仅 0.1 s，1M 阅读 9.5 s 完成全部路由落盘。"),
        (GREEN, "15.8 s", "百万行 Be-Read 聚合下推",
         "MongoDB 节点侧完成 `$group` 与 `$addToSet`，仅回传紧凑聚合摘要；139 期榜单计算仅耗时 11.6 s（本机）。"),
        (AMBER, "40,507", "HDFS 全树校验 HEALTHY",
         "针对小文件高并发上传调优为 16 并发 + 256 MB 堆上限，并配套 `repair_hdfs.py` 全量核验补传，0 损块。"),
    ]
    for i, (col, big, sub_h, body) in enumerate(insights):
        y = 1.72 + i * 1.74
        flat_rect(s, rx, y, 4.00, 1.56, fill=BG_SOFT, line=BORDER)
        flat_rect(s, rx, y, 0.06, 1.56, fill=col)
        txt(s, rx + 0.22, y + 0.12, 1.55, 0.45, big, size=24, bold=True, color=col, space_after=0)
        txt(s, rx + 1.82, y + 0.20, 2.08, 0.38, sub_h, size=11.5, bold=True, color=INK, space_after=0)
        txt(s, rx + 0.22, y + 0.66, 3.65, 0.82, body, size=10.3, color=SLATE, line_spacing=1.24, space_after=0)

    # -----------------------------------------------------------------
    # Slide 8: High Availability & Elasticity (O-a / O-b / O-c)
    # -----------------------------------------------------------------
    s = new_slide(
        "07 · 高可用与弹性扩缩容（O-a / O-b / O-c）",
        "故障自动切主、在线扩容与节点摘除全部实测验证",
        "所有弹性运维复用同一抽象：先搬数据并核验计数，再原子更新目录；配套一键 /admin/restore 无损复原",
    )
    cols_spec = [
        (BLUE, "O-a · 副本集热备容错", "~10 s", "主节点被杀后透明恢复",
         "• DBMS1(rs0) 与 DBMS2(rs1) 均配置 Primary + Secondary + Arbiter\n"
         "• 杀掉 `mongo1a` 后副本集自动选主，应用按候选串探测 `hello()` 重连\n"
         "• `ddb_meta` 寄宿在 rs0 副本集，元数据层同步具备故障自动切换",
         "演示脚本：scripts/demo-failover.sh"),
        (GREEN, "O-b · DBMS 级在线扩容", "0.9 s", "DBMS3 接管 technology 分片",
         "• 启动新节点 `mongo3a`，调用 `/admin/add-node` 注册并接管 `technology` 片段\n"
         "• 数据拷贝完成后原子更新 `fragments`，随后 `rebalance` 清理旧副本\n"
         "• 后续读写与监控面板自动识别 DBMS3，上层查询零改代码",
         "演示脚本：scripts/demo-expand.sh"),
        (AMBER, "O-c · 在线摘除节点", "10.8 s", "迁移 44 万文档，查询不中断",
         "• 调用 `/admin/drop-node` 摘除 DBMS2：仅迁移独占片段（HK 用户/读/tech）\n"
         "• 多副本片段（science）无需拷贝，直接从目录移除该节点即可\n"
         "• 停止 DBMS2 容器期间全量查询正常服务；restore + rebalance 可逆回退",
         "演示脚本：scripts/demo-drop-node.sh"),
    ]
    for i, (col, tag, big, sub_h, body, foot) in enumerate(cols_spec):
        cx = 0.65 + i * 4.10
        flat_rect(s, cx, 1.74, 3.82, 4.30, fill=BG_SOFT, line=BORDER)
        flat_rect(s, cx, 1.74, 3.82, 0.06, fill=col)
        txt(s, cx + 0.22, 1.92, 3.40, 0.30, tag, size=11.5, bold=True, color=col, space_after=0)
        txt(s, cx + 0.22, 2.28, 3.40, 0.68, big, size=36, bold=True, color=INK, space_after=0)
        txt(s, cx + 0.22, 3.00, 3.40, 0.32, sub_h, size=12, bold=True, color=SLATE, space_after=0)
        flat_rect(s, cx + 0.22, 3.38, 3.38, 0.012, fill=BORDER)
        txt(s, cx + 0.22, 3.50, 3.38, 2.12, body, size=10.5, color=SLATE, line_spacing=1.30, space_after=5)
        txt(s, cx + 0.22, 5.68, 3.38, 0.26, f"`{foot}`", size=9.2, color=MUTED, space_after=0)

    # Bottom fail-closed bar
    flat_rect(s, 0.65, 6.22, 12.03, 0.66, fill=BG_BLUE, line=BLUE, line_pt=0.75)
    txt(s, 0.88, 6.32, 11.6, 0.46,
        "**失败关闭（Fail-Closed）与幂等复原**：任一节点不可达或拷贝异常均在目录修改前中止，原拓扑继续服务；"
        "`/admin/restore` 严格按“重写目录 → 数据回迁 → 更新注册表 → 清理错位”四步保证不丢数据。",
        size=11, color=NAVY, line_spacing=1.22)

    # -----------------------------------------------------------------
    # Slide 9: Cross-Data-Center Migration (O-d) + Real DC2 Screenshot
    # -----------------------------------------------------------------
    s = new_slide(
        "08 · 跨数据中心整体迁移（O-d）",
        "结构化分片 + HDFS 文件树同步搬迁，双对账后原子切换至 DC2",
        "DC2 由独立 Compose 栈部署（独立网络/卷/端口），迁移保留 DC1 数据支持秒级无损回切",
    )
    s.shapes.add_picture(figs["od"], Inches(0.62), Inches(1.66), width=Inches(12.10))

    # Bottom Left: Real measured metrics table
    od_tbl = [
        ["迁移验证项", "全量实测结果（DC1 → DC2）"],
        ["结构化片段", "1,039,191 文档 · 13 成员片段计数 100% 一致（保留双副本）"],
        ["HDFS 文件树", "40,507 文件 · 748,280,245 B（WebHDFS 16 并发，0 失败）"],
        ["全量迁移 / 回切", "654.9 s 端到端迁移 / POST /admin/restore 仅 4.6 s 回切 DC1"],
        ["DC1 断连独立服务", "切至 DC2 镜像目录后，/stats、Join、正文读取全部由 DC2 完成"],
    ]
    clean_table(
        s, od_tbl, 0.65, 3.92, 6.95, 2.52,
        col_widths=[1.95, 5.00], font_size=10.5, header_size=11,
        row_heights=[0.42, 0.52, 0.52, 0.52, 0.54],
    )
    txt(s, 0.65, 6.54, 6.95, 0.40,
        "注：迁移完成自动刷新 Redis 缓存并翻转 `/admin/stores` 活跃指针，上层正文读取与监控零代码改动。",
        size=10, color=MUTED)

    # Bottom Right: REAL DC2 Monitor screenshot
    ui_dc2 = os.path.join(ASSETS, "ui-monitor-dc2.png")
    if os.path.exists(ui_dc2):
        add_framed_image(s, ui_dc2, 7.86, 3.92, width=4.82)
        txt(s, 7.86, 6.56, 4.82, 0.36,
            "实机截图：迁移后控制台自动切换显示 DC2-DBMS1 / DC2-DBMS2",
            size=9.8, bold=True, color=TEAL, align=PP_ALIGN.CENTER)

    # -----------------------------------------------------------------
    # Slide 10: Correctness Verification & Independent Fuzzing
    # -----------------------------------------------------------------
    s = new_slide(
        "09 · 正确性验证与随机 Fuzz 回归",
        "独立路由预言机挖出 4 类真实边界缺陷，修复后 1,600 次零违例",
        "scripts/fuzz.py 不 import 被测代码，独立重算分片期望并实时校验总数守恒、落点与副本一致性",
    )
    # Left: 4 crisp verification score rows
    scores = [
        (GREEN, "10 / 10", "加载对账检查通过", "loader/verify.py：BJ 6,024 / HK 3,976；science 4,526 双副本一致；Read 1M 对齐"),
        (BLUE, "15 / 15", "API 契约一致性测试", "tests/test_api.py：定向路由、fan-out 去重、同片 Join、双写、缓存与 HDFS 正文"),
        (TEAL, "HEALTHY", "HDFS 40,507 文件完整", "hdfs fsck /ddb/articles：0 损坏块、0 缺失块；单元测试覆盖跨栈迁移路径"),
        (NAVY, "1,600 次", "随机 Fuzz 回归零报错", "seed=42 混合合法与恶意输入（2xx=1,203, 4xx=580, BUG=0）"),
    ]
    for i, (col, val, title_t, desc_t) in enumerate(scores):
        y = 1.74 + i * 1.24
        flat_rect(s, 0.65, y, 5.15, 1.08, fill=BG_SOFT, line=BORDER)
        flat_rect(s, 0.65, y, 0.06, 1.08, fill=col)
        txt(s, 0.85, y + 0.10, 1.75, 0.42, val, size=18, bold=True, color=col, space_after=0)
        txt(s, 2.65, y + 0.14, 3.00, 0.34, title_t, size=12, bold=True, color=INK, space_after=0)
        txt(s, 0.85, y + 0.54, 4.80, 0.48, desc_t, size=9.8, color=SLATE, line_spacing=1.20, space_after=0)

    # Right: 4 real bugs caught by fuzzer + security summary
    txt(s, 6.10, 1.74, 6.58, 0.32, "随机 Fuzz 发现并根治的 4 类真实 Bug（B1–B4）", size=13, bold=True, color=NAVY)
    bug_tbl = [
        ["缺陷编号与现象", "根治方案（API 边界与路由器）"],
        ["B1  非法分片键值绕过校验写入存储", "写入口严格校验 region / category 枚举值与类型"],
        ["B2  PUT 更新分片键导致文档滞留错位节点", "强制分片键不可变，拒绝更新请求（迁移走 /admin）"],
        ["B3  “Hong Kong” 与 “HongKong” 拼写分叉", "路由与聚合条件统一执行去空格小写归一化"],
        ["B4  跨类别重复 aid 双写失败残留半写副本", "写入前全节点查重 + 双写异常自动回滚副本"],
    ]
    clean_table(
        s, bug_tbl, 6.10, 2.12, 6.58, 3.05,
        col_widths=[3.28, 3.30], font_size=10.5, header_size=11,
        row_heights=[0.42, 0.64, 0.66, 0.64, 0.69],
    )
    flat_rect(s, 6.10, 5.42, 6.58, 1.24, fill=BG_SOFT, line=BORDER)
    flat_rect(s, 6.10, 5.42, 0.06, 1.24, fill=AMBER)
    txt(s, 6.32, 5.52, 6.20, 0.30, "最小暴露面安全加固", size=11.8, bold=True, color=NAVY)
    txt(s, 6.32, 5.84, 6.20, 0.76,
        "全部容器端口仅绑定 `127.0.0.1`，Redis 启用 `requirepass` 密码认证（`check-env.py` 自动断言无密码拒连），协作访问走受限无 Shell SSH 隧道。",
        size=10.4, color=SLATE, line_spacing=1.25)

    # -----------------------------------------------------------------
    # Slide 11: Live System Demo Video (Embedded MP4 + 6-Step Index)
    # -----------------------------------------------------------------
    dur = _get_video_duration_str(DEMO_MP4)
    dur_label = f"（实机录屏 · {dur} · 1080p）" if dur else "（实机录屏 · 1080p）"
    s = new_slide(
        "10 · 系统实机演示",
        f"六步核心功能完整演示{dur_label}",
        "点击左侧视频直接播放（配套独立文件 docs/demo-live.mp4），左屏实时 Web 控制台与右屏 API/CLI 同步联动",
    )

    poster = os.path.join(ASSETS, "demo-poster.png")
    if os.path.exists(DEMO_MP4):
        s.shapes.add_movie(
            DEMO_MP4,
            Inches(0.65), Inches(1.76), Inches(7.85), Inches(4.42),
            poster_frame_image=poster if os.path.exists(poster) else None,
            mime_type="video/mp4",
        )
        # Subtle clean border caption under video
        flat_rect(s, 0.65, 6.26, 7.85, 0.46, fill=BG_SOFT, line=BORDER)
        txt(s, 0.80, 6.35, 7.55, 0.30,
            "实机环境：Docker 双副本集 (rs0/rs1) + Redis 7 + DC1/DC2 HDFS · 10K/10K/1M 数据 · `docs/demo-live.mp4`",
            size=9.8, color=SLATE, space_after=0)
    elif os.path.exists(poster):
        add_framed_image(s, poster, 0.65, 1.76, width=7.85)

    # Right: Clean 6-step video index matching user's exact 6-item checklist
    rx = 8.75
    txt(s, rx, 1.74, 3.92, 0.34, "视频演示清单（按序实机执行）", size=13, bold=True, color=NAVY)
    flat_rect(s, rx, 2.10, 3.92, 0.02, fill=BLUE)
    demo_steps = [
        ("①", "0:03  /health + /stats 五表分片计数", "双副本集在线状态 + 10K/14.5K/1M/14.5K/139 核对"),
        ("②", "0:14  定向路由与 HDFS 正文读取", "`/users?region=Beijing` 直达 DBMS1 + `/articles/1/text`"),
        ("③", "0:23  /userreads/{uid} 分布式 Join", "User⋈Read 同片本地聚合 + 跨节点批量拼装文章"),
        ("④", "0:29  Redis 缓存第二轮命中", "冷查 `cache: miss` → 热查 `cache: hit`（Join 加速 4.9×）"),
        ("⑤", "0:36  /admin/stores 与跨中心迁移/回切", "DC1→DC2 实机搬迁 20.8s、监控切换 + 秒级回切"),
        ("⑥", "1:15  随机 Fuzz 抽样与实时 QPS", "`scripts/fuzz.py` 120 ops 实时零违例 (`BUG=0`)"),
    ]
    for i, (num, title_d, desc_d) in enumerate(demo_steps):
        y = 2.24 + i * 0.77
        flat_rect(s, rx, y + 0.04, 0.34, 0.34, fill=BLUE if i % 2 == 0 else NAVY)
        txt(s, rx, y + 0.05, 0.34, 0.32, num, size=11.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER, space_after=0)
        txt(s, rx + 0.44, y, 3.48, 0.30, title_d, size=11.2, bold=True, color=INK, space_after=0)
        txt(s, rx + 0.44, y + 0.30, 3.48, 0.38, desc_d, size=9.6, color=SLATE, line_spacing=1.15, space_after=0)

    # -----------------------------------------------------------------
    # Slide 12: Summary & Team Division of Labor
    # -----------------------------------------------------------------
    s = new_slide(
        "11 · 总结与团队分工",
        "项目总结、成员分工与交付物清单",
        "符合课程评估要求：完整源码、英文研究论文报告、系统操作手册、可复现基准与实机演示视频",
    )
    # Top 3 crisp takeaway points
    takeaways = [
        (BLUE, "架构简洁可扩展", "以单一元数据目录 `ddb_meta` 贯通结构化分片、副本集容错与 HDFS 存储定位，所有弹性运维归结为“数据搬运 + 目录翻转”。"),
        (GREEN, "必做与可选全覆盖", "完成五表分片加载、分布式 Join、聚合下推与实时监控，并完整落地 O-a 热备、O-b 扩容、O-c 摘除与 O-d 跨中心迁移。"),
        (AMBER, "工程验证闭环", "10/10 加载对账、15/15 接口测试、1,600 次独立 Fuzz 零违例，全部实验数据与图表均可通过仓库脚本一键复现。"),
    ]
    for i, (col, head, body) in enumerate(takeaways):
        px = 0.65 + i * 4.10
        flat_rect(s, px, 1.74, 3.82, 1.62, fill=BG_SOFT, line=BORDER)
        flat_rect(s, px, 1.74, 3.82, 0.05, fill=col)
        txt(s, px + 0.20, 1.90, 3.44, 0.30, head, size=13, bold=True, color=INK, space_after=0)
        txt(s, px + 0.20, 2.26, 3.44, 1.00, body, size=10.6, color=SLATE, line_spacing=1.26, space_after=0)

    # Middle: Team division table (left) + Deliverables panel (right)
    txt(s, 0.65, 3.64, 7.4, 0.32, "团队分工（与英文报告 Appendix A 一致）", size=13, bold=True, color=NAVY)
    team_tbl = [
        ["成员", "角色", "主要负责模块"],
        ["王浩然", "组长 (Lead)", "总体架构设计、Docker 基础设施与实时监控、副本集热备 (O-a)、安全加固、跨中心迁移 (O-d)、报告主笔与验收"],
        ["袁琳", "核心成员", "批量分片加载器、查询/写入 REST API、分布式 Join 与聚合下推管线、在线扩缩容 (O-b/O-c)、独立 Fuzz 测试"],
    ]
    clean_table(
        s, team_tbl, 0.65, 4.02, 7.65, 2.18,
        col_widths=[1.25, 1.35, 5.05], font_size=10.8, header_size=11.5,
        row_heights=[0.42, 0.88, 0.88],
    )

    flat_rect(s, 8.58, 3.64, 4.10, 2.56, fill=BG_DARK)
    flat_rect(s, 8.58, 3.64, 4.10, 0.05, fill=BLUE)
    txt(s, 8.82, 3.84, 3.62, 0.32, "仓库交付物清单", size=13, bold=True, color=WHITE)
    txt(
        s, 8.82, 4.24, 3.62, 1.80,
        "• 源码与编排：`app/` · `loader/` · `deploy/`\n"
        "• 研究报告：`docs/report.md`\n"
        "• 操作手册：`docs/manual.md`\n"
        "• 评估与测试：`scripts/bench.py` · `fuzz.py`\n"
        "• 汇报材料：`final-acceptance.pptx` · `demo-live.mp4`",
        size=10.5, color=RGBColor(0xE2, 0xE8, 0xF0), line_spacing=1.42, space_after=2,
        code_color=RGBColor(0x93, 0xC5, 0xFD),
    )

    # Bottom clean closing line
    txt(s, 0.65, 6.46, 12.03, 0.42,
        "感谢老师与各位同学聆听，欢迎提问交流！   ·   GitHub: https://github.com/Ylmy21/ddb-distributed-dbms",
        size=12.5, bold=True, color=NAVY, align=PP_ALIGN.CENTER)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    prs.save(OUT)
    return OUT


if __name__ == "__main__":
    print(build())
