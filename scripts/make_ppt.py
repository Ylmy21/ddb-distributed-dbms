"""生成分布式数据库课程大作业汇报 PPT（docs/final-acceptance.pptx）及配套图表。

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

FONT = "Microsoft YaHei"
CODE_FONT = "Consolas"

INK = RGBColor(0x0F, 0x17, 0x2A)
SLATE = RGBColor(0x33, 0x41, 0x55)
MUTED = RGBColor(0x64, 0x74, 0x8B)
NAVY = RGBColor(0x1E, 0x3A, 0x5F)
BLUE = RGBColor(0x25, 0x63, 0xEB)
TEAL = RGBColor(0x0D, 0x94, 0x88)
GREEN = RGBColor(0x05, 0x96, 0x69)
AMBER = RGBColor(0xD9, 0x77, 0x06)
BORDER = RGBColor(0xE2, 0xE8, 0xF0)
BG_SOFT = RGBColor(0xF8, 0xFA, 0xFC)
BG_BLUE = RGBColor(0xEF, 0xF6, 0xFF)
BG_DARK = RGBColor(0x0F, 0x17, 0x2A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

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
# Part 1: 清晰直观的示意图与实验图表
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

    # 1. 五表 ER 与分片落点图
    fig, ax = plt.subplots(figsize=(8.2, 5.15))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.4)
    ax.axis("off")
    ax.text(0.15, 6.18, "5 张结构化表（对应题目 Fig. 2）", fontsize=10.5, fontweight="bold", color=H_SLATE)
    ax.text(6.65, 6.18, "实际存放位置", fontsize=10.5, fontweight="bold", color=H_SLATE)

    tables = [
        (0.15, 4.75, 2.75, 1.15, "User", "按 region 分片", "10,000 行  (BJ 6,024 / HK 3,976)", H_NAVY),
        (3.30, 4.75, 2.75, 1.15, "Article", "按 category 分片", "10,000 篇  (Sci 4,526 / Tech 5,474)", H_BLUE),
        (0.15, 3.05, 2.75, 1.15, "Read", "随 User 的 region 分片", "1,000,000 条  (BJ 574K / HK 426K)", H_NAVY),
        (3.30, 3.05, 2.75, 1.15, "Be-Read", "随 Article 的 category", "10,000 条  (由 Read 聚合计算)", H_TEAL),
        (1.70, 1.35, 3.20, 1.15, "Popular-Rank", "按 temporalGranularity", "139 期 Top-5 (日117 / 周18 / 月4)", H_AMBER),
    ]
    for x, y, w, h, name, ktxt, mtxt, acc in tables:
        _rbox(ax, x, y, w, h, fc="#FFFFFF", ec=H_LINE, lw=1.2, r=0.10)
        _rbox(ax, x, y, 0.11, h, fc=acc, ec="none", lw=0, r=0.04, zorder=3)
        ax.text(x + 0.24, y + h - 0.30, name, fontsize=11.5, fontweight="bold", color=H_INK, va="center")
        ax.text(x + 0.24, y + h - 0.62, ktxt, fontsize=8.8, fontweight="bold", color=acc, va="center")
        ax.text(x + 0.24, y + 0.24, mtxt, fontsize=8.0, color=H_SLATE, va="center")

    _arr(ax, 1.52, 4.75, 1.52, 4.20, color=H_NAVY, lw=1.3)
    ax.text(1.62, 4.46, "uid 同节点", fontsize=7.8, color=H_NAVY, fontweight="bold")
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
    ax.text(6.85, 1.46, "Hadoop HDFS  (非结构化文件)", fontsize=10.2, fontweight="bold", color=H_GREEN, va="center")
    ax.text(6.85, 1.06, "• 正文 text.txt（每篇 1 个）", fontsize=8.4, color=H_INK)
    ax.text(6.85, 0.78, "• 图片 img*.jpg（每篇 1–5 张）", fontsize=8.4, color=H_INK)
    ax.text(6.85, 0.50, "• 视频 video.mp4（5% 文章）· 40,507 文件", fontsize=8.4, color=H_INK)

    _arr(ax, 6.08, 5.42, 6.62, 5.42, color=H_BLUE, lw=1.4)
    _arr(ax, 6.08, 5.02, 6.62, 3.60, color=H_BLUE, lw=1.3, ls="--", rad=-0.08)
    _arr(ax, 6.08, 3.78, 6.62, 4.42, color=H_TEAL, lw=1.3)
    _arr(ax, 6.08, 3.42, 6.62, 2.95, color=H_TEAL, lw=1.3)
    _arr(ax, 4.92, 1.92, 6.62, 2.35, color=H_AMBER, lw=1.3)
    ax.text(6.35, 5.56, "sci", fontsize=7.4, color=H_BLUE, fontweight="bold", ha="center")
    ax.text(6.36, 2.02, "w/m", fontsize=7.4, color=H_AMBER, fontweight="bold", ha="center")

    _rbox(ax, 0.15, 0.35, 6.10, 0.68, fc=H_BG_SOFT, ec=H_LINE, lw=1.0, r=0.08)
    ax.text(0.32, 0.69, "Article 表里只存文件名和 HDFS 路径，正文、图片、视频文件统一存在 HDFS", fontsize=8.8, color=H_INK, va="center")
    _arr(ax, 6.26, 0.69, 6.62, 0.85, color=H_GREEN, lw=1.4)

    out["er"] = os.path.join(ASSETS, "fig-er-sharding.png")
    fig.tight_layout(pad=0.2)
    fig.savefig(out["er"], dpi=260, facecolor="white")
    plt.close(fig)

    # 2. 系统架构图（对应题目 Fig. 1）
    fig, ax = plt.subplots(figsize=(12.2, 4.35))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 5.0)
    ax.axis("off")

    _rbox(ax, 5.75, 0.25, 4.95, 4.50, fc="#F8FAFC", ec="#94A3B8", lw=1.3, r=0.14, zorder=1)
    ax.text(5.95, 4.52, "数据中心 1 · DC1（Docker Compose 主栈）", fontsize=9.5, fontweight="bold", color=H_NAVY)
    _rbox(ax, 11.15, 0.25, 2.70, 4.50, fc="#F0FDFA", ec=H_TEAL, lw=1.3, r=0.14, ls="--", zorder=1)
    ax.text(11.32, 4.52, "数据中心 2 · DC2 (O-d)", fontsize=9.5, fontweight="bold", color=H_TEAL)

    _rbox(ax, 0.15, 1.75, 1.75, 1.75, fc="#FFFFFF", ec=H_NAVY, lw=1.4, r=0.12)
    ax.text(1.025, 3.16, "前端 / 客户端", fontsize=10, fontweight="bold", color=H_NAVY, ha="center")
    ax.text(1.025, 2.68, "Web 查询界面", fontsize=8.4, color=H_INK, ha="center")
    ax.text(1.025, 2.36, "实时监控页面", fontsize=8.4, color=H_INK, ha="center")
    ax.text(1.025, 2.04, "Swagger / curl", fontsize=8.4, color=H_SLATE, ha="center")

    _rbox(ax, 2.35, 1.85, 2.95, 2.85, fc=H_BG_TINT, ec=H_BLUE, lw=1.6, r=0.14)
    ax.text(3.825, 4.38, "FastAPI 应用层 (APP)", fontsize=10.5, fontweight="bold", color=H_BLUE, ha="center")
    for idx, line in enumerate([
        "• 分片路由（按条件直查 / 无条件汇总去重）",
        "• 三表联合查询（User⋈Read⋈Article）",
        "• Be-Read 与 Top-5 热门榜计算",
        "• 通过 WebHDFS 读写正文与媒体文件",
        "• 后台定时采样监控（每 2 秒更新）",
        "• 运维接口（扩容 / 摘除 / 跨中心迁移）",
    ]):
        ax.text(2.50, 3.92 - idx * 0.36, line, fontsize=8.2, color=H_INK, va="center")

    _rbox(ax, 2.35, 0.30, 1.42, 1.15, fc=H_BG_AMBER, ec=H_AMBER, lw=1.4, r=0.10)
    ax.text(3.06, 1.16, "ddb_meta 目录", fontsize=9.2, fontweight="bold", color=H_AMBER, ha="center")
    ax.text(3.06, 0.80, "nodes · fragments", fontsize=7.9, color=H_INK, ha="center")
    ax.text(3.06, 0.52, "stores (存在 rs0)", fontsize=7.7, color=H_SLATE, ha="center")

    _rbox(ax, 3.88, 0.30, 1.42, 1.15, fc="#FFFFFF", ec=H_CORAL, lw=1.4, r=0.10)
    ax.text(4.59, 1.16, "Redis 缓存", fontsize=9.2, fontweight="bold", color=H_CORAL, ha="center")
    ax.text(4.59, 0.80, "热点查询缓存", fontsize=7.9, color=H_INK, ha="center")
    ax.text(4.59, 0.52, "已开密码认证", fontsize=7.7, color=H_SLATE, ha="center")

    for x, y, w, h, t, b, fc, ec in [
        (5.95, 3.35, 2.55, 0.92, "DBMS1 · rs0 (主节点)", "BJ 用户/读 · science副本 · daily", "#FFFFFF", H_NAVY),
        (5.95, 2.30, 2.55, 0.92, "DBMS2 · rs1 (主节点)", "HK 用户/读 · 全部文章 · 周/月榜", "#FFFFFF", H_NAVY),
        (5.95, 1.32, 2.55, 0.84, "DBMS3 · mongo3a (扩容)", "选做 (b) 加入节点，接管 technology", H_BG_SOFT, H_SLATE),
        (5.95, 0.40, 4.55, 0.78, "Hadoop HDFS · DC1 (NameNode :50070 + DataNode :50075)", "存文章正文 text.txt、图片 1–5 张、视频 5%（40,507 文件）", H_BG_GREEN, H_GREEN),
    ]:
        _rbox(ax, x, y, w, h, fc=fc, ec=ec, lw=1.3, r=0.10)
        ax.text(x + 0.14, y + h - 0.28, t, fontsize=8.8, fontweight="bold", color=ec, va="center")
        ax.text(x + 0.14, y + 0.24, b, fontsize=7.8, color=H_INK, va="center")

    _rbox(ax, 8.72, 2.30, 1.78, 1.97, fc="#EFF6FF", ec=H_BLUE, lw=1.2, r=0.10, ls="--")
    ax.text(9.61, 3.98, "热备节点 (O-a)", fontsize=8.8, fontweight="bold", color=H_BLUE, ha="center")
    ax.text(9.61, 3.55, "rs0: mongo1b(备)", fontsize=7.8, color=H_INK, ha="center")
    ax.text(9.61, 3.28, "+ arb1 (仲裁)", fontsize=7.6, color=H_SLATE, ha="center")
    ax.text(9.61, 2.92, "rs1: mongo2b(备)", fontsize=7.8, color=H_INK, ha="center")
    ax.text(9.61, 2.65, "+ arb2 (仲裁)", fontsize=7.6, color=H_SLATE, ha="center")
    ax.text(9.61, 2.40, "主宕 ~10s 自动切主", fontsize=7.5, fontweight="bold", color=H_BLUE, ha="center")

    _rbox(ax, 11.33, 3.25, 2.34, 1.00, fc="#FFFFFF", ec=H_TEAL, lw=1.3, r=0.10)
    ax.text(12.50, 3.95, "DC2-DBMS1 (mongo4a)", fontsize=8.6, fontweight="bold", color=H_TEAL, ha="center")
    ax.text(12.50, 3.52, "接收 DBMS1 数据\n+ 同步 ddb_meta", fontsize=7.6, color=H_INK, ha="center")
    _rbox(ax, 11.33, 2.05, 2.34, 1.00, fc="#FFFFFF", ec=H_TEAL, lw=1.3, r=0.10)
    ax.text(12.50, 2.75, "DC2-DBMS2 (mongo5a)", fontsize=8.6, fontweight="bold", color=H_TEAL, ha="center")
    ax.text(12.50, 2.32, "接收 DBMS2 数据\n(保留 science 双副本)", fontsize=7.6, color=H_INK, ha="center")
    _rbox(ax, 11.33, 0.40, 2.34, 1.25, fc=H_BG_GREEN, ec=H_TEAL, lw=1.3, r=0.10)
    ax.text(12.50, 1.34, "HDFS · DC2", fontsize=8.8, fontweight="bold", color=H_TEAL, ha="center")
    ax.text(12.50, 0.88, "NameNode2 (:50071)\nDataNode2 (:50076)\n接收文章文件", fontsize=7.6, color=H_INK, ha="center")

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

    # 3. 联合查询与聚合计算示意图
    fig, ax = plt.subplots(figsize=(12.2, 2.65))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 3.0)
    ax.axis("off")

    _rbox(ax, 0.08, 0.12, 6.70, 2.76, fc=H_BG_SOFT, ec=H_LINE, lw=1.2, r=0.12)
    ax.text(0.32, 2.58, "三表联合查询：User ⋈ Read ⋈ Article（/userreads/{uid}）", fontsize=10.0, fontweight="bold", color=H_NAVY)
    for x, y, w, h, t, b, acc in [
        (0.30, 0.48, 1.80, 1.72, "① 查 User", "按 uid 找到用户\n所在的 DBMS 节点\n(如 mongo1a)", H_BLUE),
        (2.48, 0.48, 1.90, 1.72, "② 同节点查 Read", "Read 和 User 同片\n直接在本节点查阅读\n免跨节点搬运", H_GREEN),
        (4.76, 0.48, 1.82, 1.72, "③ 批量取 Article", "取出读过的 aid 列表\n向各节点 $in 批量查\n拼装文章详情返回", H_NAVY),
    ]:
        _rbox(ax, x, y, w, h, fc="#FFFFFF", ec=acc, lw=1.3, r=0.10)
        ax.text(x + w / 2, y + h - 0.30, t, fontsize=9.0, fontweight="bold", color=acc, ha="center", parse_math=False)
        ax.text(x + w / 2, y + 0.68, b, fontsize=7.9, color=H_INK, ha="center", va="center", linespacing=1.35, parse_math=False)
    _arr(ax, 2.12, 1.34, 2.46, 1.34, color=H_SLATE, lw=1.4)
    _arr(ax, 4.40, 1.34, 4.74, 1.34, color=H_SLATE, lw=1.4)

    _rbox(ax, 7.12, 0.12, 6.80, 2.76, fc=H_BG_SOFT, ec=H_LINE, lw=1.2, r=0.12)
    ax.text(7.36, 2.58, "派生表计算：100 万 Read → Be-Read 与 Top-5 Popular-Rank", fontsize=10.0, fontweight="bold", color=H_TEAL)
    for x, y, w, h, t, b, acc in [
        (7.34, 0.48, 1.96, 1.72, "① 各节点先聚合", "DBMS1 / DBMS2 各自\n执行 $group 统计\n不把 100 万行拉回应用", H_TEAL),
        (9.66, 0.48, 1.90, 1.72, "② 应用层合并结果", "阅读/点赞/评论数相加\n用户 uid 列表合并去重\n按期次排 Top-5", H_BLUE),
        (11.92, 0.48, 1.80, 1.72, "③ 按规则写回分片", "Be-Read 按类别双写\n日榜写 DBMS1\n周/月榜写 DBMS2", H_AMBER),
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

    # 4. E1 & E2 性能对比图
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.8, 3.10))
    labels = ["均值", "p50", "p95"]
    x = np.arange(3)
    w = 0.34
    ax1.grid(axis="y", color="#E2E8F0", linestyle="--", linewidth=0.8)
    ax1.set_axisbelow(True)
    b1 = ax1.bar(x - w / 2, [52.5, 59.9, 63.7], w, label="带分片键 (只查 DBMS1)", color=H_NAVY)
    b2 = ax1.bar(x + w / 2, [70.9, 72.0, 123.1], w, label="无条件 (查全部节点汇总)", color="#94A3B8")
    ax1.bar_label(b1, fmt="%.1f", fontsize=9.2, padding=3, color=H_INK, fontweight="bold")
    ax1.bar_label(b2, fmt="%.1f", fontsize=9.2, padding=3, color=H_SLATE)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9.8, color=H_INK)
    ax1.set_ylabel("延迟 (ms)", fontsize=9.5, color=H_SLATE)
    ax1.set_title("E1 带分片键定向查询 vs 全节点查询（GET /users）", fontsize=10.5, fontweight="bold", color=H_INK, pad=8)
    ax1.legend(frameon=False, fontsize=8.8, loc="upper left")
    ax1.spines[["top", "right"]].set_visible(False)
    ax1.spines[["left", "bottom"]].set_color("#CBD5E1")
    ax1.set_ylim(0, 148)
    ax1.annotate("p95 降低 48%", xy=(2 - w / 2, 75), xytext=(1.28, 114),
                 arrowprops=dict(arrowstyle="->", color=H_BLUE, lw=1.3),
                 fontsize=9.2, fontweight="bold", color=H_BLUE)

    x2 = np.arange(2)
    ax2.grid(axis="y", color="#E2E8F0", linestyle="--", linewidth=0.8)
    ax2.set_axisbelow(True)
    b3 = ax2.bar(x2 - w / 2, [39.1, 106.4], w, label="第一轮冷查 (未命中)", color="#F59E0B")
    b4 = ax2.bar(x2 + w / 2, [12.3, 59.9], w, label="第二轮热查 (命中率 100%)", color=H_GREEN)
    ax2.bar_label(b3, fmt="%.1f", fontsize=9.2, padding=3, color=H_INK)
    ax2.bar_label(b4, fmt="%.1f", fontsize=9.2, padding=3, color=H_GREEN, fontweight="bold")
    ax2.set_xticks(x2)
    ax2.set_xticklabels(["/articles/{aid}", "/userreads/{uid}"], fontsize=9.8, color=H_INK)
    ax2.set_ylabel("p50 延迟 (ms)", fontsize=9.5, color=H_SLATE)
    ax2.set_title("E2 Redis 缓存前后延迟对比（第二轮全命中）", fontsize=10.5, fontweight="bold", color=H_INK, pad=8)
    ax2.legend(frameon=False, fontsize=8.8, loc="upper left")
    ax2.spines[["top", "right"]].set_visible(False)
    ax2.spines[["left", "bottom"]].set_color("#CBD5E1")
    ax2.set_ylim(0, 152)
    ax2.text(0, 56, "快 3.18×\n(本机 2.0×)", ha="center", fontsize=9.0, fontweight="bold", color=H_GREEN)
    ax2.text(1, 126, "快 1.78×\n(本机 6.4×)", ha="center", fontsize=9.0, fontweight="bold", color=H_GREEN)

    out["e1e2"] = os.path.join(ASSETS, "fig-perf-e1e2.png")
    fig.tight_layout(w_pad=2.5)
    fig.savefig(out["e1e2"], dpi=260, facecolor="white")
    plt.close(fig)

    # 5. 全量批量加载耗时分解
    fig, ax = plt.subplots(figsize=(6.2, 2.05))
    left = 0.0
    for name, val, col in [
        ("User 10K (0.1s)", 0.1, H_NAVY),
        ("Article 10K + HDFS 4 万文件 (390.9s)", 390.9, H_AMBER),
        ("Read 1M (9.5s)", 9.5, H_GREEN),
        ("建索引等 (18.9s)", 18.9, "#64748B"),
    ]:
        ax.barh([0], [val], left=left, color=col, height=0.48, label=name)
        if val > 30:
            ax.text(left + val / 2, 0, "390.9 s (93% 花在 HDFS 小文件上传)", ha="center", va="center",
                    color="white", fontsize=9.2, fontweight="bold")
        left += val
    ax.set_xlim(0, 430)
    ax.set_ylim(-0.48, 0.48)
    ax.set_yticks([])
    ax.set_xlabel("耗时 (s)", fontsize=9.0, color=H_SLATE)
    ax.set_title("全量批量导入耗时分解（总计 419.4 s）", fontsize=10.2, fontweight="bold", color=H_INK, pad=6)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#CBD5E1")
    fig.subplots_adjust(top=0.78, bottom=0.48, left=0.02, right=0.98)
    handles, lbls = ax.get_legend_handles_labels()
    fig.legend(handles, lbls, loc="lower center", bbox_to_anchor=(0.5, 0.01),
               frameon=False, fontsize=8.2, ncol=2, columnspacing=1.2)
    out["load"] = os.path.join(ASSETS, "fig-perf-load.png")
    fig.savefig(out["load"], dpi=260, facecolor="white")
    plt.close(fig)

    # 6. O-d 跨中心迁移 4 步流程图（大白话，无黑话）
    fig, ax = plt.subplots(figsize=(12.2, 2.00))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 2.30)
    ax.axis("off")
    stages = [
        (0.10, "第 1 步", "检查并登记 DC2", "确认 DC2 节点可连接\n将 mongo4a/5a 写入目录\n连不上直接中止，不影响 DC1", H_NAVY, "#FFFFFF"),
        (3.65, "第 2 步", "拷贝数据与文件", "拷贝 5 张表共 13 个分片并建索引\n多线程拷贝 HDFS 全部文章文件\n保留 science 双副本结构", H_BLUE, H_BG_TINT),
        (7.20, "第 3 步", "核对数量无误", "逐个分片核对源/目标文档条数\n核对 HDFS 文件数和字节大小\n有任何遗漏就不切路由，保安全", H_AMBER, H_BG_AMBER),
        (10.75, "第 4 步", "切换路由与快速回切", "把路由和 HDFS 地址改指向 DC2\n同步元数据到 DC2 并清空缓存\n保留 DC1 数据，4.6s 可切回", H_GREEN, H_BG_GREEN),
    ]
    for idx, (x, tag, title, body, acc, fc) in enumerate(stages):
        _rbox(ax, x, 0.12, 3.15, 2.06, fc=fc, ec=acc, lw=1.4, r=0.12)
        ax.text(x + 0.16, 1.90, tag, fontsize=8.2, fontweight="bold", color=acc)
        ax.text(x + 0.16, 1.58, title, fontsize=10.2, fontweight="bold", color=H_INK)
        ax.text(x + 0.16, 0.78, body, fontsize=8.2, color=H_SLATE, va="center", linespacing=1.42)
        if idx < 3:
            _arr(ax, x + 3.19, 1.15, x + 3.51, 1.15, color=H_SLATE, lw=1.6)
    out["od"] = os.path.join(ASSETS, "fig-od-flow.png")
    fig.tight_layout(pad=0.12)
    fig.savefig(out["od"], dpi=260, facecolor="white")
    plt.close(fig)

    return out


# =====================================================================
# Part 2: 简洁无阴影 PPTX 工具函数
# =====================================================================

_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def _strip_shadow(shape) -> None:
    shape.shadow.inherit = False
    sp = shape._element
    spPr = sp.spPr
    for el in list(spPr):
        if el.tag.endswith("effectLst"):
            spPr.remove(el)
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
    flat_rect(slide, 0.65, 0.38, 0.42, 0.05, fill=BLUE)
    txt(slide, 1.18, 0.27, 6.0, 0.28, section, size=10.5, bold=True, color=BLUE, space_after=0)
    txt(slide, 0.65, 0.58, 12.0, 0.56, title, size=25, bold=True, color=INK, space_after=0)
    if subtitle:
        txt(slide, 0.65, 1.12, 12.0, 0.34, subtitle, size=12, color=MUTED, space_after=0)
    flat_rect(slide, 0.65, 1.50 if subtitle else 1.28, 12.03, 0.015, fill=BORDER)


def footer(slide, page: int, total: int = 11) -> None:
    flat_rect(slide, 0.65, 7.06, 12.03, 0.01, fill=BORDER)
    txt(
        slide, 0.65, 7.12, 9.0, 0.26,
        "分布式数据库系统课程大作业 · 袁琳、王浩然",
        size=9, color=MUTED, space_after=0,
    )
    txt(
        slide, 11.4, 7.12, 1.28, 0.26,
        f"{page:02d} / {total:02d}",
        size=9, bold=True, color=MUTED, align=PP_ALIGN.RIGHT, space_after=0,
    )


def clean_table(
    slide, data, left, top, width, height,
    col_widths=None, font_size=11.0, header_size=11.5,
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
# Part 3: 11 页课程大作业汇报（平实自然、紧扣课程要求）
# =====================================================================

def build() -> str:
    figs = make_figures()
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    total_pages = 11
    page = 0

    def new_slide(section: str, title: str, sub: str = ""):
        nonlocal page
        page += 1
        s = prs.slides.add_slide(blank)
        header(s, section, title, sub)
        footer(s, page, total_pages)
        return s

    # -----------------------------------------------------------------
    # Slide 1: 封面
    # -----------------------------------------------------------------
    page += 1
    s = prs.slides.add_slide(blank)
    flat_rect(s, 0, 0, 13.333, 7.5, fill=BG_DARK)
    flat_rect(s, 9.25, 0, 4.083, 7.5, fill=RGBColor(0x16, 0x22, 0x38))
    flat_rect(s, 9.25, 0, 0.04, 7.5, fill=BLUE)

    flat_rect(s, 0.95, 1.52, 0.65, 0.06, fill=BLUE)
    txt(s, 0.95, 1.76, 7.8, 0.36, "分布式数据库系统 · 课程大作业汇报",
        size=13.5, bold=True, color=RGBColor(0x60, 0xA5, 0xFA))
    txt(s, 0.95, 2.28, 8.0, 1.85, "分布式阅读数据管理系统\n设计与实现",
        size=38, bold=True, color=WHITE, line_spacing=1.20)
    txt(s, 0.95, 4.30, 7.8, 0.85,
        "五张关系表分片与双副本 · HDFS 非结构化存储 · 查询与实时监控\n热备容错 · 在线扩缩容 · 跨数据中心迁移（全部选做功能）",
        size=14, color=RGBColor(0xCB, 0xD5, 0xE1), line_spacing=1.45)

    flat_rect(s, 0.95, 5.55, 6.2, 0.015, fill=RGBColor(0x33, 0x41, 0x55))
    txt(s, 0.95, 5.78, 7.5, 0.40, "小组成员：袁琳（组长）、王浩然", size=15, bold=True, color=WHITE)
    txt(s, 0.95, 6.24, 7.5, 0.35, "代码仓库：github.com/Ylmy21/ddb-distributed-dbms   ·   2026 年 12 月",
        size=11.5, color=RGBColor(0x94, 0xA3, 0xB8))

    txt(s, 9.75, 1.52, 3.1, 0.35, "实验数据规模", size=12, bold=True, color=RGBColor(0x94, 0xA3, 0xB8))
    for idx, (num, desc) in enumerate([
        ("10,000", "用户数 / 文章数（5 张关系表）"),
        ("1,000,000", "用户阅读记录（Read 表）"),
        ("40,507", "HDFS 正文 / 图片 / 视频文件"),
        ("4 / 4", "选做功能（O-a ~ O-d 全部完成）"),
    ]):
        y = 2.10 + idx * 1.18
        txt(s, 9.75, y, 3.2, 0.48, num, size=26, bold=True, color=WHITE, space_after=0)
        txt(s, 9.75, y + 0.50, 3.2, 0.38, desc, size=11, color=RGBColor(0x94, 0xA3, 0xB8), space_after=0)
        if idx < 3:
            flat_rect(s, 9.75, y + 0.96, 2.8, 0.01, fill=RGBColor(0x27, 0x35, 0x4F))

    # -----------------------------------------------------------------
    # Slide 2: 任务要求与数据分片设计
    # -----------------------------------------------------------------
    s = new_slide(
        "01 · 题目要求与数据设计",
        "数据模型与五张表的分片、副本方案",
        "严格按照课程作业要求：5 张结构化表分布到 DBMS1 / DBMS2，文章正文、图片和视频存入 HDFS",
    )
    s.shapes.add_picture(figs["er"], Inches(0.60), Inches(1.70), width=Inches(8.15))

    rx = 9.05
    txt(s, rx, 1.72, 3.7, 0.34, "必做功能完成情况", size=14, bold=True, color=NAVY)
    flat_rect(s, rx, 2.08, 3.60, 0.02, fill=BLUE)
    for i, item in enumerate([
        "**批量分片导入**：导入 1 万用户、1 万文章、100 万阅读及 4 万多 HDFS 文件，自动写入 science 双副本",
        "**查询与联合查询**：支持按条件定向查、无条件全节点查询，以及 `User ⋈ Read ⋈ Article` 联合查询",
        "**Be-Read 与热门榜**：聚合 Read 生成 Be-Read，计算日 / 周 / 月 Top-5 热门文章及媒体详情",
        "**节点运行监控**：网页实时查看 DBMS 状态、数据量与存放位置、查询负载、Redis 与 HDFS 用量",
    ]):
        txt(s, rx, 2.22 + i * 0.65, 3.65, 0.62, item, size=10.6, color=SLATE, line_spacing=1.22, space_after=0)

    txt(s, rx, 4.94, 3.7, 0.34, "选做高级功能（4 项均已完成）", size=14, bold=True, color=TEAL)
    flat_rect(s, rx, 5.30, 3.60, 0.02, fill=TEAL)
    for i, item in enumerate([
        "**(a) 热备容错**：MongoDB 副本集自动切主",
        "**(b) 增加节点**：DBMS3 加入接管 `technology`",
        "**(c) 摘除节点**：迁移独占分片，查询不中断",
        "**(d) 跨中心迁移**：整体迁至独立 DC2 并可回切",
    ]):
        txt(s, rx, 5.42 + i * 0.39, 3.65, 0.36, item, size=11, color=INK, line_spacing=1.15, space_after=0)

    # -----------------------------------------------------------------
    # Slide 3: 系统整体架构与技术选型
    # -----------------------------------------------------------------
    s = new_slide(
        "02 · 系统架构与组件选型",
        "对应题目 Fig. 1 搭建分布式数据中心（DC1 + DC2）",
        "采用课程推荐技术栈：Docker Compose + MongoDB 7 + Redis 7 + Hadoop HDFS + Python FastAPI",
    )
    s.shapes.add_picture(figs["arch"], Inches(0.62), Inches(1.68), width=Inches(12.10))

    for i, (col, head, body) in enumerate([
        (BLUE, "应用层查目录做路由", "把节点地址、分片规则和 HDFS 入口都存在 `ddb_meta` 元数据表里，扩容、摘除和迁移只需搬数据 + 改表，不用改查询代码。"),
        (GREEN, "结构化与非结构化分工", "MongoDB 副本集存 5 张表并负责聚合计算，Redis 缓存热点请求，HDFS 统一存正文、图片和视频文件。"),
        (AMBER, "两套独立容器栈", "用 Docker Compose 分别编排 DC1 和 DC2，所有端口仅绑定本机 `127.0.0.1`，Redis 开启密码认证。"),
    ]):
        px = 0.65 + i * 4.10
        flat_rect(s, px, 5.88, 3.82, 0.035, fill=col)
        txt(s, px, 5.98, 3.82, 0.30, head, size=12.5, bold=True, color=INK, space_after=0)
        txt(s, px, 6.28, 3.82, 0.72, body, size=10.4, color=SLATE, line_spacing=1.25, space_after=0)

    # -----------------------------------------------------------------
    # Slide 4: 核心操作：路由、三表 Join 与聚合计算
    # -----------------------------------------------------------------
    s = new_slide(
        "03 · 核心功能实现",
        "分片路由、三表 Join 与 Be-Read / Top-5 榜单计算",
        "带分片键直接查单个节点；利用 Read 与 User 同节点的特点，减少跨节点数据传输",
    )
    cat_data = [
        ["元数据表 (ddb_meta)", "存放内容", "主要用途"],
        ["nodes", "节点名 → 副本集候选地址、状态、所属中心", "连接当前主节点、主节点挂掉后自动重连"],
        ["fragments", "表名 → 分片条件 → 存放节点列表", "读写路由、science 双写、扩缩容与迁移"],
        ["stores", "HDFS 的 WebHDFS 地址与 DataNode 端口", "读正文文件、监控 HDFS、跨中心切换存储"],
    ]
    clean_table(
        s, cat_data, 0.65, 1.72, 8.20, 2.02,
        col_widths=[1.80, 3.55, 2.85], font_size=10.6, header_size=11.5,
        row_heights=[0.42, 0.52, 0.54, 0.54],
    )
    flat_rect(s, 9.10, 1.72, 3.58, 2.02, fill=BG_SOFT, line=BORDER)
    flat_rect(s, 9.10, 1.72, 0.06, 2.02, fill=BLUE)
    txt(s, 9.32, 1.84, 3.25, 0.30, "查询处理细节", size=12.5, bold=True, color=NAVY)
    txt(
        s, 9.32, 2.18, 3.25, 1.50,
        "• **定向查询**：带 `region`/`category`/`uid` 只查目标节点\n"
        "• **汇总去重**：不带条件查全部节点，按业务 `id` 去重（避免双副本重复）\n"
        "• **拼写兼容**：同时兼容 `Hong Kong` 和 `HongKong`",
        size=10.5, color=SLATE, line_spacing=1.30, space_after=4,
    )

    s.shapes.add_picture(figs["join"], Inches(0.62), Inches(3.98), width=Inches(12.10))

    # -----------------------------------------------------------------
    # Slide 5: Web 界面与监控展示（实机截图）
    # -----------------------------------------------------------------
    s = new_slide(
        "04 · 系统界面与监控面板",
        "网页控制台：分片查询、Top-5 热门榜与节点监控",
        "以下均为本机运行实机截图（已导入 1 万用户 / 1 万文章 / 100 万阅读 / 139 期榜单）",
    )
    ui_mon = os.path.join(ASSETS, "ui-monitor-dc1.png")
    ui_pop = os.path.join(ASSETS, "ui-popular.png")
    ui_join = os.path.join(ASSETS, "ui-join.png")

    if os.path.exists(ui_mon):
        add_framed_image(s, ui_mon, 0.65, 1.68, height=4.84)
        txt(s, 0.65, 6.58, 6.10, 0.42,
            "**实时监控页面**：每 2 秒刷新 QPS 折线，展示 DBMS1/DBMS2 主备状态、五张表条数与位置、HDFS/Redis 用量和当前分片表。",
            size=9.8, color=SLATE, line_spacing=1.20)
    if os.path.exists(ui_pop):
        add_framed_image(s, ui_pop, 7.68, 1.68, width=5.00)
        txt(s, 7.68, 4.66, 5.00, 0.24, "Top-5 热门榜 · 点“查看”直接从 HDFS 读回正文", size=9.8, bold=True, color=NAVY)
    if os.path.exists(ui_join):
        add_framed_image(s, ui_join, 7.68, 4.96, width=5.00)
        txt(s, 7.68, 6.84, 5.00, 0.22, "用户阅读记录查询 · 展示 User ⋈ Read ⋈ Article 结果", size=9.8, bold=True, color=NAVY)

    # -----------------------------------------------------------------
    # Slide 6: 选做功能 (a)(b)(c)
    # -----------------------------------------------------------------
    s = new_slide(
        "05 · 选做功能（a–c）：热备、扩容与摘除",
        "主备自动切换、在线扩容与节点摘除全部跑通",
        "三个功能都围绕元数据目录实现：先搬数据并核对数量，再改目录；操作后可一键恢复初始分布",
    )
    for i, (col, tag, big, sub_h, body, foot) in enumerate([
        (BLUE, "(a) 热备容错", "~10 s", "主节点故障后自动切主",
         "• DBMS1(rs0) 和 DBMS2(rs1) 均配置主 + 备 + 仲裁节点\n"
         "• 停掉主节点 `mongo1a` 后，副本集自动把备节点选为主节点\n"
         "• 应用层自动重探候选地址并恢复查询，`ddb_meta` 也随之容错",
         "演示脚本：scripts/demo-failover.sh"),
        (GREEN, "(b) 在线扩容", "0.9 s", "加入 DBMS3 接管 technology",
         "• 启动新节点 `mongo3a`，调用 `/admin/add-node` 注册进目录\n"
         "• 自动把 `technology` 相关分片拷到新节点，改完目录后清理旧副本\n"
         "• 之后的写入、查询和监控页面自动识别 DBMS3",
         "演示脚本：scripts/demo-expand.sh"),
        (AMBER, "(c) 摘除节点", "10.8 s", "迁移 44 万条数据，查询不断",
         "• 摘除 DBMS2 时，把只有它存的分片（香港用户/阅读等）迁到 DBMS1\n"
         "• 双副本分片（science）无需搬数据，直接从目录里去掉该节点\n"
         "• 停掉 DBMS2 容器期间所有查询都能正常返回",
         "演示脚本：scripts/demo-drop-node.sh"),
    ]):
        cx = 0.65 + i * 4.10
        flat_rect(s, cx, 1.74, 3.82, 4.30, fill=BG_SOFT, line=BORDER)
        flat_rect(s, cx, 1.74, 3.82, 0.06, fill=col)
        txt(s, cx + 0.22, 1.92, 3.40, 0.30, tag, size=11.8, bold=True, color=col, space_after=0)
        txt(s, cx + 0.22, 2.28, 3.40, 0.68, big, size=36, bold=True, color=INK, space_after=0)
        txt(s, cx + 0.22, 3.00, 3.40, 0.32, sub_h, size=12, bold=True, color=SLATE, space_after=0)
        flat_rect(s, cx + 0.22, 3.38, 3.38, 0.012, fill=BORDER)
        txt(s, cx + 0.22, 3.50, 3.38, 2.12, body, size=10.5, color=SLATE, line_spacing=1.30, space_after=5)
        txt(s, cx + 0.22, 5.68, 3.38, 0.26, f"`{foot}`", size=9.2, color=MUTED, space_after=0)

    flat_rect(s, 0.65, 6.22, 12.03, 0.64, fill=BG_BLUE, line=BLUE, line_pt=0.75)
    txt(s, 0.88, 6.32, 11.6, 0.44,
        "**安全回退保障**：扩容或摘除过程中若节点不可达或拷贝出错，会直接中止并保持原目录继续服务；演示完调用 `/admin/restore` 可无损恢复初始 2 节点分布。",
        size=11, color=NAVY, line_spacing=1.22)

    # -----------------------------------------------------------------
    # Slide 7: 选做功能 (d) 跨数据中心迁移
    # -----------------------------------------------------------------
    s = new_slide(
        "06 · 选做功能（d）：跨数据中心迁移",
        "将五张表分片与 HDFS 文件整体迁至独立 DC2，并支持快速回切",
        "DC2 使用独立的 Docker 网络、数据卷和端口（mongo4a/5a + namenode2/datanode2），迁移后 DC1 断连仍可服务",
    )
    s.shapes.add_picture(figs["od"], Inches(0.62), Inches(1.66), width=Inches(12.10))

    od_tbl = [
        ["迁移检查项", "全量实测结果（DC1 → DC2）"],
        ["结构化数据", "共 1,039,191 条文档，13 个分片条数 100% 对齐（保留双副本）"],
        ["HDFS 文件树", "共 40,507 个文件、748 MB（16 线程拷贝，0 失败）"],
        ["迁移 / 回切耗时", "全量迁移 654.9 s；回切 /admin/restore 仅需 4.6 s"],
        ["DC1 离线验证", "断开 DC1 并改读 DC2 元数据后，查询、Join、读正文全部正常"],
    ]
    clean_table(
        s, od_tbl, 0.65, 3.90, 6.95, 2.52,
        col_widths=[1.95, 5.00], font_size=10.5, header_size=11,
        row_heights=[0.42, 0.52, 0.52, 0.52, 0.54],
    )
    txt(s, 0.65, 6.52, 6.95, 0.40,
        "迁移完成后自动清空 Redis 并把 `/admin/stores` 切到 DC2，网页监控和正文读取无需改代码即自动指向 DC2。",
        size=10, color=MUTED)

    ui_dc2 = os.path.join(ASSETS, "ui-monitor-dc2.png")
    if os.path.exists(ui_dc2):
        add_framed_image(s, ui_dc2, 7.86, 3.90, width=4.82)
        txt(s, 7.86, 6.54, 4.82, 0.36,
            "实机截图：迁移后监控页面自动显示 DC2-DBMS1 / DC2-DBMS2",
            size=9.8, bold=True, color=TEAL, align=PP_ALIGN.CENTER)

    # -----------------------------------------------------------------
    # Slide 8: 性能测试（路由、缓存、加载与聚合）
    # -----------------------------------------------------------------
    s = new_slide(
        "07 · 性能测试结果",
        "分片定向路由、Redis 缓存与批量加载 / 聚合实测",
        "使用 scripts/bench.py 在本机 Docker（Win11）和受限容器环境（KVM 1 GiB）分别测试对比",
    )
    s.shapes.add_picture(figs["e1e2"], Inches(0.65), Inches(1.64), width=Inches(12.00))

    s.shapes.add_picture(figs["load"], Inches(0.62), Inches(4.82), width=Inches(5.85))

    perf_tbl = [
        ["测试项", "本机 Docker", "KVM 容器 (1GiB)"],
        ["E1 定向 vs 全节点 (p50)", "2.2 vs 3.0 ms", "59.9 vs 72.0 ms"],
        ["E2 Redis 加速 (/userreads)", "12.8 → 2.0 ms (6.4×)", "106.4 → 59.9 ms (1.78×)"],
        ["E3 三表 Join (p50)", "2.0 ms", "60.0 ms"],
        ["E4 写入吞吐 (/users · /reads)", "419 · 273 ops/s", "62.8 · 24.4 ops/s"],
        ["E5 百万行聚合 (Be-Read · 榜单)", "15.8 s · 11.6 s", "200.3 s · 22.2 s"],
    ]
    clean_table(
        s, perf_tbl, 6.68, 4.82, 6.00, 2.08,
        col_widths=[2.45, 1.75, 1.80], font_size=9.6, header_size=10.0,
        row_heights=[0.34, 0.34, 0.35, 0.34, 0.35, 0.36], align_center_from=1,
    )

    # -----------------------------------------------------------------
    # Slide 9: 正确性验证与测试排错
    # -----------------------------------------------------------------
    s = new_slide(
        "08 · 正确性验证与测试排错",
        "数据对账、接口测试与随机测试（Fuzz）中发现的问题",
        "额外编写了独立路由逻辑的随机测试脚本 scripts/fuzz.py，随机发合法与非法请求检查数据是否错位",
    )
    for i, (col, val, title_t, desc_t) in enumerate([
        (GREEN, "10 / 10", "批量导入对账通过", "loader/verify.py 核对：北京 6,024 / 香港 3,976，science 4,526 双副本一致，Read 100 万对齐"),
        (BLUE, "15 / 15", "核心接口测试通过", "tests/test_api.py 覆盖：定向路由、广播去重、同节点 Join、双写、Redis 缓存与 HDFS 读正文"),
        (TEAL, "HEALTHY", "HDFS 40,507 文件完好", "hdfs fsck 检查 0 损块、0 缺失块；配套 repair_hdfs.py 解决小文件高并发上传丢块问题"),
        (NAVY, "1,600 次", "随机测试零报错", "seed=42 混合合法与非法请求（2xx=1,203, 4xx=580, BUG=0），数据总数与落点始终守恒"),
    ]):
        y = 1.74 + i * 1.24
        flat_rect(s, 0.65, y, 5.15, 1.08, fill=BG_SOFT, line=BORDER)
        flat_rect(s, 0.65, y, 0.06, 1.08, fill=col)
        txt(s, 0.85, y + 0.10, 1.70, 0.42, val, size=18, bold=True, color=col, space_after=0)
        txt(s, 2.60, y + 0.14, 3.05, 0.34, title_t, size=12, bold=True, color=INK, space_after=0)
        txt(s, 0.85, y + 0.54, 4.80, 0.48, desc_t, size=9.8, color=SLATE, line_spacing=1.20, space_after=0)

    txt(s, 6.10, 1.74, 6.58, 0.32, "随机测试帮我们找出的 4 个实际 Bug 及修复", size=13, bold=True, color=NAVY)
    bug_tbl = [
        ["测出来的问题", "修改方法"],
        ["1. 非法 region / category 直接写进了库", "在接口入口严格校验 region 和 category 合法值"],
        ["2. 修改用户时改了 region，数据留在旧节点", "禁止 PUT 直接修改分片键（调整分片走运维接口）"],
        ["3. 生成数据是 “Hong Kong”，题目是 “HongKong”", "所有路由和聚合比较统一先去空格、转小写"],
        ["4. 插入重复 aid 的 science 文章只写了一半", "写入前先在全部节点查重，双写出错时回滚已写副本"],
    ]
    clean_table(
        s, bug_tbl, 6.10, 2.12, 6.58, 3.10,
        col_widths=[3.38, 3.20], font_size=10.4, header_size=11,
        row_heights=[0.42, 0.65, 0.68, 0.66, 0.69],
    )
    flat_rect(s, 6.10, 5.46, 6.58, 1.20, fill=BG_SOFT, line=BORDER)
    flat_rect(s, 6.10, 5.46, 0.06, 1.20, fill=AMBER)
    txt(s, 6.32, 5.56, 6.20, 0.30, "补充：本机安全配置", size=11.8, bold=True, color=NAVY)
    txt(s, 6.32, 5.88, 6.20, 0.72,
        "开发期间将所有数据库与 HDFS 端口改为仅绑定 `127.0.0.1`，Redis 启用 `requirepass` 密码保护，队友通过 SSH 端口转发协同调试。",
        size=10.4, color=SLATE, line_spacing=1.25)

    # -----------------------------------------------------------------
    # Slide 10: 系统实机演示（内嵌 1080p 视频 + 6 步目录）
    # -----------------------------------------------------------------
    dur = _get_video_duration_str(DEMO_MP4)
    dur_label = f"（实机录屏 · {dur} · 1080p）" if dur else "（实机录屏 · 1080p）"
    s = new_slide(
        "09 · 系统实机演示",
        f"六项核心功能完整演示{dur_label}",
        "汇报时直接点击左侧播放（独立文件 docs/demo-live.mp4），左屏网页控制台与右屏命令输出同步对应",
    )

    poster = os.path.join(ASSETS, "demo-poster.png")
    if os.path.exists(DEMO_MP4):
        s.shapes.add_movie(
            DEMO_MP4,
            Inches(0.65), Inches(1.76), Inches(7.85), Inches(4.42),
            poster_frame_image=poster if os.path.exists(poster) else None,
            mime_type="video/mp4",
        )
        flat_rect(s, 0.65, 6.26, 7.85, 0.46, fill=BG_SOFT, line=BORDER)
        txt(s, 0.80, 6.35, 7.55, 0.30,
            "录制环境：本地 Docker 双副本集 (rs0/rs1) + Redis 7 + DC1/DC2 HDFS · 10K/10K/1M 数据 · `docs/demo-live.mp4`",
            size=9.6, color=SLATE, space_after=0)
    elif os.path.exists(poster):
        add_framed_image(s, poster, 0.65, 1.76, width=7.85)

    rx = 8.75
    txt(s, rx, 1.74, 3.92, 0.34, "演示清单与时间点", size=13, bold=True, color=NAVY)
    flat_rect(s, rx, 2.10, 3.92, 0.02, fill=BLUE)
    for i, (num, title_d, desc_d) in enumerate([
        ("①", "0:03  /health + /stats 五表分片计数", "副本集状态 + 10K/14.5K/1M/14.5K/139 条数核对"),
        ("②", "0:14  定向路由与 HDFS 正文读取", "`/users?region=Beijing` 与 `/articles/1/text`"),
        ("③", "0:23  /userreads/{uid} 分布式 Join", "User⋈Read 本地查 + 批量取跨节点文章详情"),
        ("④", "0:29  Redis 缓存第二轮命中", "第一轮 `miss` → 第二轮 `hit`（Join 提速 4.9×）"),
        ("⑤", "0:36  /admin/stores 与跨中心迁移/回切", "DC1→DC2 实机迁移 20.8s、监控切换 + 秒级回切"),
        ("⑥", "1:15  随机 Fuzz 抽样测试", "`scripts/fuzz.py` 120 次混合操作零报错 (`BUG=0`)"),
    ]):
        y = 2.24 + i * 0.77
        flat_rect(s, rx, y + 0.04, 0.34, 0.34, fill=BLUE if i % 2 == 0 else NAVY)
        txt(s, rx, y + 0.05, 0.34, 0.32, num, size=11.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER, space_after=0)
        txt(s, rx + 0.44, y, 3.48, 0.30, title_d, size=11.2, bold=True, color=INK, space_after=0)
        txt(s, rx + 0.44, y + 0.30, 3.48, 0.38, desc_d, size=9.6, color=SLATE, line_spacing=1.15, space_after=0)

    # -----------------------------------------------------------------
    # Slide 11: 总结与小组分工
    # -----------------------------------------------------------------
    s = new_slide(
        "10 · 总结与小组分工",
        "项目总结、成员分工与提交材料",
        "按课程评估要求明确组长与工作量分配，随代码一并提交英文研究报告、操作手册与实机演示视频",
    )
    for i, (col, head, body) in enumerate([
        (BLUE, "功能完整落地", "完成了题目全部 5 张表分片加载、查询与 Join、Be-Read / Top-5 榜单、网页监控，以及全部 4 项选做高级功能。"),
        (GREEN, "核心收获", "亲手实现应用层分片路由和元数据管理后，直观理解了副本一致性、本地 Join 优化以及跨中心迁移中的容错细节。"),
        (AMBER, "不足与改进方向", "目前跨中心迁移采用全量拷贝，HDFS 为单 DataNode；后续可改为增量同步（CDC）并增加多 DataNode 副本。"),
    ]):
        px = 0.65 + i * 4.10
        flat_rect(s, px, 1.74, 3.82, 1.62, fill=BG_SOFT, line=BORDER)
        flat_rect(s, px, 1.74, 3.82, 0.05, fill=col)
        txt(s, px + 0.20, 1.90, 3.44, 0.30, head, size=13, bold=True, color=INK, space_after=0)
        txt(s, px + 0.20, 2.26, 3.44, 1.00, body, size=10.6, color=SLATE, line_spacing=1.26, space_after=0)

    txt(s, 0.65, 3.64, 7.4, 0.32, "小组分工（与英文报告 Appendix A 一致）", size=13, bold=True, color=NAVY)
    team_tbl = [
        ["姓名", "角色", "主要负责内容"],
        ["袁琳", "组长 (Lead)", "批量分片加载器、查询/写入 API、分布式 Join 与聚合榜单计算、在线扩容/摘除节点 (O-b/O-c)、随机 Fuzz 测试"],
        ["王浩然", "成员", "总体架构与 Docker 部署、实时监控面板、副本集热备 (O-a)、跨中心迁移 (O-d)、安全配置与报告撰写"],
    ]
    clean_table(
        s, team_tbl, 0.65, 4.02, 7.65, 2.18,
        col_widths=[1.20, 1.40, 5.05], font_size=10.8, header_size=11.5,
        row_heights=[0.42, 0.88, 0.88],
    )

    flat_rect(s, 8.58, 3.64, 4.10, 2.56, fill=BG_DARK)
    flat_rect(s, 8.58, 3.64, 4.10, 0.05, fill=BLUE)
    txt(s, 8.82, 3.84, 3.62, 0.32, "提交材料清单", size=13, bold=True, color=WHITE)
    txt(
        s, 8.82, 4.24, 3.62, 1.80,
        "• 源码与编排：`app/` · `loader/` · `deploy/`\n"
        "• 英文论文报告：`docs/report.md`\n"
        "• 系统操作手册：`docs/manual.md`\n"
        "• 性能与测试脚本：`scripts/bench.py` · `fuzz.py`\n"
        "• 汇报与录屏：`final-acceptance.pptx` · `demo-live.mp4`",
        size=10.3, color=RGBColor(0xE2, 0xE8, 0xF0), line_spacing=1.42, space_after=2,
        code_color=RGBColor(0x93, 0xC5, 0xFD),
    )

    txt(s, 0.65, 6.46, 12.03, 0.42,
        "感谢老师和同学聆听，请批评指正！   ·   GitHub: https://github.com/Ylmy21/ddb-distributed-dbms",
        size=12.5, bold=True, color=NAVY, align=PP_ALIGN.CENTER)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    prs.save(OUT)
    return OUT


if __name__ == "__main__":
    print(build())
