"""Программные графические сводки и схемы для /prep (matplotlib без pyplot)."""
from __future__ import annotations

from functools import lru_cache
from io import BytesIO
import re
from typing import Callable

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MaxNLocator
from PIL import Image, ImageDraw

DPI = 170
_REGISTRY: dict[str, Callable[[], bytes]] = {}


def _save(fig: Figure) -> bytes:
    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=DPI, bbox_inches="tight", pad_inches=0.18, facecolor="white")
    return buf.getvalue()


def _box(ax, x: float, y: float, w: float, h: float, text: str,
         fc: str = "#eef4ff", ec: str = "#3b6fd4", fontsize: int = 10, bold: bool = False):
    patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.04",
                           facecolor=fc, edgecolor=ec, linewidth=1.4)
    ax.add_patch(patch)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=fontsize, fontweight="bold" if bold else "normal", color="#1a2233")


def register(name: str):
    def deco(fn: Callable[[], bytes]) -> Callable[[], bytes]:
        _REGISTRY[name] = fn
        return fn
    return deco


def render_visual(name: str | None) -> bytes | None:
    """PNG по ключу визуализации или None, если схема не зарегистрирована."""
    if not name or name not in _REGISTRY:
        return None
    return _REGISTRY[name]()


def registered_visuals() -> list[str]:
    return sorted(_REGISTRY)


# --- Раздел 1: Числа и грани ------------------------------------------------

@register("s1_overview")
def _s1_overview() -> bytes:
    fig = Figure(figsize=(7.6, 4.2), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.5)
    ax.axis("off")

    ax.text(5, 5.15, "Раздел 1: Действительные числа и грани (логика доказательств)",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#1a2233")

    _box(ax, 0.4, 3.6, 4.1, 1.0, "№1. Критерий различия\n$\\alpha < \\beta \\Leftrightarrow \\exists k:\\; \\alpha_k + 2\\cdot 10^{-k} \\leq \\beta_k$",
         fc="#eef4ff", ec="#3b6fd4", fontsize=9.5)
    _box(ax, 5.5, 3.6, 4.1, 1.0, "№2. Плотность $\\mathbb{Q}$ в $\\mathbb{R}$\n$r = \\alpha_k + 10^{-k} + 5\\cdot 10^{-(k+1)}$\n$\\alpha < r < \\beta$",
         fc="#eefaf0", ec="#2e8b57", fontsize=9.5)
    _box(ax, 0.4, 1.8, 4.1, 1.1, "№3. Несчётность $\\mathbb{R}$ (Кантор)\nВложенные отрезки $[a_n, b_n]$\n$x_n \\notin [a_n, b_n] \\Rightarrow \\xi \\notin \\{x_n\\}$",
         fc="#fff6e8", ec="#d97706", fontsize=9.5)
    _box(ax, 5.5, 1.8, 4.1, 1.1, "№4. Теорема о гранях\nНепустое огр. сверху $X \\subset \\mathbb{R}$\nимеет $\\sup X$ (строим по знакам)",
         fc="#fdf2f8", ec="#be185d", fontsize=9.5)

    ax.annotate("", xy=(5.45, 4.1), xytext=(4.55, 4.1),
                arrowprops=dict(arrowstyle="->", lw=1.6, color="#3b6fd4"))
    ax.text(5.0, 4.35, "даёт $k$", ha="center", fontsize=8.5, color="#3b6fd4")

    _box(ax, 1.2, 0.35, 7.6, 0.9,
         "Главная ловушка: $0{,}5(0) = 0{,}4(9)$! Поэтому в №1 стоит $2\\cdot 10^{-k}$, а не $10^{-k}$.\n"
         "А в №4 без непустоты или ограниченности сверху $\\sup X$ в $\\mathbb{R}$ не существует.",
         fc="#f8fafc", ec="#64748b", fontsize=9)
    return _save(fig)


@register("q1_dist")
def _q1_dist() -> bytes:
    """Геометрия критерия различия: почему нужно 2*10^-k, а не 1*10^-k."""
    fig = Figure(figsize=(7.2, 3.2), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_xlim(-0.3, 4.3)
    ax.set_ylim(-0.6, 2.2)
    ax.axis("off")

    ax.text(2.0, 1.95, "Почему в критерии различия именно $2\\cdot 10^{-k}$, а не $10^{-k}$",
            ha="center", fontsize=11, fontweight="bold", color="#1a2233")

    # Верхняя ось: α_k + 10^-k = β_k — возможен случай 0.4(9) = 0.5(0)
    y1 = 1.25
    ax.plot([0.2, 3.8], [y1, y1], color="#94a3b8", lw=1.5)
    for x, lbl in [(1.0, "$\\alpha_k$"), (2.0, "$\\beta_k = \\alpha_k + 10^{-k}$"), (3.0, "$\\beta_k + 10^{-k}$")]:
        ax.plot([x, x], [y1 - 0.1, y1 + 0.1], color="#475569", lw=1.5)
        ax.text(x, y1 - 0.28, lbl, ha="center", fontsize=9)
    ax.plot([1.0, 2.0], [y1, y1], color="#ef4444", lw=5, alpha=0.35)
    ax.plot([2.0, 3.0], [y1, y1], color="#3b82f6", lw=5, alpha=0.35)
    ax.plot(2.0, y1, "o", color="#dc2626", ms=7)
    ax.text(2.0, y1 + 0.22, "Стык! $\\alpha = 0{,}4(9) = 0{,}5(0) = \\beta$",
            ha="center", fontsize=9, color="#dc2626", fontweight="bold")

    # Нижняя ось: α_k + 2*10^-k <= β_k — зазор гарантирован
    y2 = 0.2
    ax.plot([0.2, 3.8], [y2, y2], color="#94a3b8", lw=1.5)
    for x, lbl in [(0.7, "$\\alpha_k$"), (1.5, "$\\alpha_k + 10^{-k}$"),
                   (2.3, "$\\beta_k$"), (3.1, "$\\beta_k + 10^{-k}$")]:
        ax.plot([x, x], [y2 - 0.1, y2 + 0.1], color="#475569", lw=1.5)
        ax.text(x, y2 - 0.28, lbl, ha="center", fontsize=9)
    ax.plot([0.7, 1.5], [y2, y2], color="#ef4444", lw=5, alpha=0.35)
    ax.plot([2.3, 3.1], [y2, y2], color="#3b82f6", lw=5, alpha=0.35)
    ax.annotate("", xy=(2.3, y2 + 0.18), xytext=(1.5, y2 + 0.18),
                arrowprops=dict(arrowstyle="<->", lw=1.6, color="#16a34a"))
    ax.text(1.9, y2 + 0.34, "гарантированный зазор $\\geq 10^{-k} \\Rightarrow \\alpha < \\beta$",
            ha="center", fontsize=9, color="#15803d", fontweight="bold")
    return _save(fig)


@register("q2_density")
def _q2_density() -> bytes:
    """Плотность Q в R на числовой прямой: r попадает строго в зазор между α и β."""
    fig = Figure(figsize=(7.4, 2.9), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_xlim(-0.2, 5.2)
    ax.set_ylim(-0.75, 1.55)
    ax.axis("off")

    ax.text(2.5, 1.32, "Плотность $\\mathbb{Q}$ в $\\mathbb{R}$: выбор $r = \\alpha_k + 10^{-k} + 5\\cdot 10^{-(k+1)}$",
            ha="center", fontsize=10.8, fontweight="bold", color="#1a2233")

    y = 0.35
    ax.annotate("", xy=(5.0, y), xytext=(0.0, y),
                arrowprops=dict(arrowstyle="->", lw=1.5, color="#475569"))

    # Отрезки локализации α ∈ [α_k, α_k+10^-k] и β ∈ [β_k, β_k+10^-k]
    ax.plot([0.6, 1.8], [y, y], color="#ef4444", lw=6, alpha=0.35)
    ax.plot([3.0, 4.2], [y, y], color="#3b82f6", lw=6, alpha=0.35)

    ticks = [
        (0.6, "$\\alpha_k$"),
        (1.8, "$\\alpha_k + 10^{-k}$"),
        (3.0, "$\\beta_k$"),
        (4.2, "$\\beta_k + 10^{-k}$"),
    ]
    for x, lbl in ticks:
        ax.plot([x, x], [y - 0.12, y + 0.12], color="#475569", lw=1.4)
        ax.text(x, y - 0.34, lbl, ha="center", fontsize=9)

    ax.plot(1.25, y, "o", color="#dc2626", ms=7)
    ax.text(1.25, y + 0.25, "$\\alpha$", ha="center", fontsize=10.5, color="#dc2626", fontweight="bold")

    ax.plot(3.55, y, "o", color="#2563eb", ms=7)
    ax.text(3.55, y + 0.25, "$\\beta$", ha="center", fontsize=10.5, color="#2563eb", fontweight="bold")

    # Рациональная точка r строго в зазоре [α_k + 10^-k, β_k]
    ax.plot(2.4, y, "D", color="#16a34a", ms=8)
    ax.annotate("$r \\in \\mathbb{Q}$ (середина зазора)", xy=(2.4, y + 0.1), xytext=(2.4, y + 0.6),
                ha="center", arrowprops=dict(arrowstyle="->", lw=1.4, color="#16a34a"),
                fontsize=9.5, color="#15803d", fontweight="bold")
    ax.text(2.5, -0.52, "По критерию различия зазор $\\geq 10^{-k}$, поэтому $\\alpha < r < \\beta$ гарантировано.",
            ha="center", fontsize=8.8, color="#334155")
    return _save(fig)


@register("q3_uncountable")
def _q3_uncountable() -> bytes:
    """Несчётность R на прямой: вложенные отрезки Кантора [a_n, b_n] обходят все x_1, x_2, x_3, ..."""
    fig = Figure(figsize=(8.2, 4.0), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_xlim(-0.3, 8.6)
    ax.set_ylim(-0.5, 3.75)
    ax.axis("off")

    ax.text(4.15, 3.5, "Несчётность $\\mathbb{R}$ на прямой: метод вложенных отрезков",
            ha="center", fontsize=11.2, fontweight="bold", color="#1a2233")

    levels = [
        (2.65, 0.2, 5.0, 1.0, "$x_1$", "$a_1$", "$b_1$", "треть без $x_1$", 1.8, 3.4),
        (1.65, 1.8, 3.4, 3.05, "$x_2$", "$a_2$", "$b_2$", "треть без $x_2$", 1.8, 2.34),
        (0.65, 1.8, 2.34, 1.92, "$x_3$", "$a_3$", "$b_3$", "треть без $x_3$", 2.16, 2.34),
    ]
    # подпись исходного отрезка
    ax.text(0.2, 2.95, "$0$", ha="center", fontsize=9, color="#475569")
    ax.text(5.0, 2.95, "$1$", ha="center", fontsize=9, color="#475569")

    for y, l, r, xn, xlbl, albl, blbl, tlbl, nl, nr in levels:
        ax.plot([l, r], [y, y], color="#94a3b8", lw=3)
        t1, t2 = l + (r - l) / 3, l + 2 * (r - l) / 3
        for tx in (l, t1, t2, r):
            ax.plot([tx, tx], [y - 0.1, y + 0.1], color="#475569", lw=1.2)
        ax.plot([nl, nr], [y, y], color="#2563eb", lw=5.5, alpha=0.85)
        ax.plot([nl, nl], [y - 0.14, y + 0.14], color="#1d4ed8", lw=1.8)
        ax.plot([nr, nr], [y - 0.14, y + 0.14], color="#1d4ed8", lw=1.8)
        # Если отрезок узкий (уровень 3), слегка разводим подписи a_3 и b_3 влево/вправо
        dx = 0.08 if (nr - nl) < 0.3 else 0.0
        ax.text(nl - dx, y - 0.34, albl, ha="center", fontsize=9.5, color="#1d4ed8", fontweight="bold")
        ax.text(nr + dx, y - 0.34, blbl, ha="center", fontsize=9.5, color="#1d4ed8", fontweight="bold")
        ax.plot(xn, y, "x", color="#dc2626", ms=8, mew=2.2)
        ax.text(xn, y + 0.22, xlbl, ha="center", fontsize=9.5, color="#dc2626", fontweight="bold")
        ax.text(5.35, y, f"$[{albl.strip('$')}, {blbl.strip('$')}]$ — {tlbl}",
                ha="left", va="center", fontsize=9.2, color="#1e3a8a")

    ax.plot(2.25, -0.08, "o", color="#16a34a", ms=8)
    ax.annotate("Общая точка $\\xi \\in \\bigcap [a_n, b_n]$: $\\xi \\neq x_n$ для всех $n$!",
                xy=(2.32, -0.08), xytext=(2.95, -0.22),
                arrowprops=dict(arrowstyle="->", lw=1.4, color="#16a34a"),
                fontsize=9.3, color="#15803d", fontweight="bold")
    return _save(fig)


@register("q4_sup")
def _q4_sup() -> bytes:
    """Геометрический смысл inf X и sup X на одной числовой прямой."""
    fig = Figure(figsize=(7.6, 3.3), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_xlim(-0.2, 6.4)
    ax.set_ylim(-1.15, 1.55)
    ax.axis("off")

    ax.text(3.1, 1.32, "Точные грани $\\inf X$ и $\\sup X$ на числовой прямой",
            ha="center", fontsize=11, fontweight="bold", color="#1a2233")

    y = 0.38
    ax.annotate("", xy=(6.2, y), xytext=(0.0, y),
                arrowprops=dict(arrowstyle="->", lw=1.5, color="#475569"))

    xs = [1.32, 1.55, 2.0, 2.7, 3.4, 4.1, 4.6, 4.82, 4.92]
    ax.plot(xs, [y] * len(xs), "o", color="#2563eb", ms=6)
    ax.text(3.1, y + 0.25, "элементы $x \\in X$", ha="center", fontsize=9.2, color="#1e3a8a")

    # inf X слева
    ax.plot([1.2, 1.2], [y - 0.25, y + 0.25], color="#0d9488", lw=2.4)
    ax.text(1.2, y + 0.42, "$\\alpha = \\inf X$", ha="center", fontsize=10, color="#0f766e", fontweight="bold")
    ax.plot([1.85, 1.85], [y - 0.16, y + 0.16], color="#d97706", lw=1.6, ls="--")
    ax.text(1.85, y - 0.36, "$\\gamma > \\alpha$", ha="center", fontsize=9, color="#b45309")
    ax.plot([1.32], [y], "o", color="#16a34a", ms=7.5)
    ax.annotate("$\\exists\\,\\bar{x} < \\gamma$", xy=(1.32, y - 0.08), xytext=(0.7, -0.45),
                ha="center", arrowprops=dict(arrowstyle="->", lw=1.2, color="#16a34a"),
                fontsize=9.2, color="#15803d", fontweight="bold")

    # sup X справа
    ax.plot([5.0, 5.0], [y - 0.25, y + 0.25], color="#be185d", lw=2.4)
    ax.text(5.0, y + 0.42, "$\\beta = \\sup X$", ha="center", fontsize=10, color="#be185d", fontweight="bold")
    ax.plot([4.35, 4.35], [y - 0.16, y + 0.16], color="#d97706", lw=1.6, ls="--")
    ax.text(4.35, y - 0.36, "$\\gamma < \\beta$", ha="center", fontsize=9, color="#b45309")
    ax.plot([4.82], [y], "o", color="#16a34a", ms=7.5)
    ax.annotate("$\\exists\\,\\bar{x} > \\gamma$", xy=(4.82, y - 0.08), xytext=(5.5, -0.45),
                ha="center", arrowprops=dict(arrowstyle="->", lw=1.2, color="#16a34a"),
                fontsize=9.2, color="#15803d", fontweight="bold")

    ax.text(3.1, -0.92, "$\\forall x \\in X:\\; \\inf X \\leq x \\leq \\sup X$   (сами грани могут не принадлежать $X$!)",
            ha="center", fontsize=9, color="#334155")
    return _save(fig)


# --- Раздел 2: Предел последовательности --------------------------------------

@register("s2_overview")
def _s2_overview() -> bytes:
    fig = Figure(figsize=(8.0, 4.8), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.2)
    ax.axis("off")

    ax.text(5, 5.85, "Раздел 2: Предел последовательности — карта теорем (№5–12)",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#1a2233")

    _box(ax, 0.3, 4.15, 4.3, 1.15, "№5–8. База\nОпределение, M-лемма,\nединственность, огр., арифметика, сжатие",
         fc="#eef4ff", ec="#3b6fd4", fontsize=9.2)
    _box(ax, 5.3, 4.15, 4.4, 1.15, "№9. Монотонная + огр. $\\Rightarrow$ сходится\nОпора: теорема о гранях ($\\sup / \\inf$)\nДаёт №11: число $e = \\lim (1+1/n)^n$",
         fc="#eefaf0", ec="#2e8b57", fontsize=9.2)
    _box(ax, 0.3, 2.25, 4.3, 1.2, "№10. Принцип выбора\nИз любой огр. последовательности\nможно выделить сходящуюся подпосл.",
         fc="#fff6e8", ec="#d97706", fontsize=9.2)
    _box(ax, 5.3, 2.25, 4.4, 1.2, "№12. Критерий Коши\nСходится $\\Leftrightarrow$ фундаментальна\nДостаточность: огр. $\\to$ №10 $\\to$ сходимость",
         fc="#fdf2f8", ec="#be185d", fontsize=9.2)

    ax.annotate("", xy=(5.25, 2.85), xytext=(4.65, 2.85),
                arrowprops=dict(arrowstyle="->", lw=1.6, color="#be185d"))
    ax.annotate("", xy=(2.45, 3.5), xytext=(6.5, 4.12),
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#2e8b57", ls="--"))

    _box(ax, 0.3, 0.3, 9.4, 1.35,
         "Главное: «ограниченная ⇏ сходящаяся» (пример: $(-1)^n$),\n"
         "но «ограниченная + монотонная $\\Rightarrow$ сходится» (№9).\n"
         "M-лемма: достаточно $|a_n - a| \\leq M\\varepsilon$ с константой $M > 0$, не зависящей от $\\varepsilon$ и $n$.",
         fc="#f8fafc", ec="#64748b", fontsize=9.0)
    return _save(fig)


@register("q5_limit")
def _q5_limit() -> bytes:
    """Определение предела: сверху на числовой прямой (как в учебнике), снизу ε-коридор по целым n."""
    fig = Figure(figsize=(7.6, 5.0), dpi=DPI)
    FigureCanvasAgg(fig)
    gs = fig.add_gridspec(2, 1, height_ratios=[1.0, 2.1], hspace=0.38)

    # Верхняя панель: числовая прямая
    ax0 = fig.add_subplot(gs[0])
    ax0.set_xlim(-0.3, 2.5)
    ax0.set_ylim(-0.55, 0.85)
    ax0.axis("off")
    ax0.set_title("Определение предела: $\\forall\\varepsilon>0\\;\\exists n_0(\\varepsilon)\\;\\forall n\\geq n_0:\\; |a_n - a| \\leq \\varepsilon$",
                  fontsize=10.5, fontweight="bold", pad=6)

    y = 0.05
    a, eps = 1.0, 0.32
    ax0.annotate("", xy=(2.42, y), xytext=(-0.22, y),
                 arrowprops=dict(arrowstyle="->", lw=1.5, color="#475569"))
    ax0.plot([a - eps, a + eps], [y, y], color="#93c5fd", lw=10, solid_capstyle="butt", alpha=0.8)
    for xv, lbl, col in [(a - eps, "$a-\\varepsilon$", "#2563eb"), (a, "$a$", "#1d4ed8"), (a + eps, "$a+\\varepsilon$", "#2563eb")]:
        ax0.plot([xv, xv], [y - 0.14, y + 0.14], color=col, lw=1.6)
        ax0.text(xv, y - 0.34, lbl, ha="center", fontsize=9.2, color=col, fontweight="bold" if xv == a else "normal")

    # Внешние первые члены и внутренний хвост
    for xv, lbl in [(-0.02, "$a_1$"), (1.92, "$a_2$"), (0.45, "$a_3$")]:
        ax0.plot(xv, y, "o", color="#94a3b8", ms=6.5)
        ax0.text(xv, y + 0.22, lbl, ha="center", fontsize=8.8, color="#64748b")
    for xv in (0.78, 0.88, 0.94, 1.06, 1.15, 1.24):
        ax0.plot(xv, y, "o", color="#16a34a", ms=6.5)
    ax0.text(1.0, y + 0.36, "весь хвост $a_n$ ($n \\geq n_0$) внутри $(a-\\varepsilon, a+\\varepsilon)$",
             ha="center", fontsize=8.8, color="#15803d", fontweight="bold")

    # Нижняя панель: график (n, a_n) с целыми n
    ax = fig.add_subplot(gs[1])
    ns = np.arange(1, 21)
    xs = 1.0 + ((-1.0) ** ns) * 1.4 / (ns ** 0.75)
    eps2 = 0.28
    ax.axhspan(1 - eps2, 1 + eps2, color="#dbeafe", alpha=0.65, label="$\\varepsilon$-коридор $[a-\\varepsilon, a+\\varepsilon]$")
    ax.axhline(1.0, color="#2563eb", lw=1.5, ls="--")
    ax.axvline(9, color="#dc2626", lw=1.4, ls=":")
    ax.plot(ns[:8], xs[:8], "o", color="#94a3b8", ms=5.5)
    ax.plot(ns[8:], xs[8:], "o", color="#16a34a", ms=6)
    ax.text(9.35, 1.92, "$n_0(\\varepsilon) = 9$: правее все\nчлены внутри коридора", fontsize=8.8, color="#dc2626", fontweight="bold")
    ax.text(20.1, 1.05, "$a$", fontsize=10, color="#2563eb", fontweight="bold")
    ax.set_xlabel("$n$ (натуральные номера)", fontsize=9.5)
    ax.set_ylabel("$a_n$", fontsize=9.5)
    ax.set_ylim(-0.35, 2.35)
    ax.set_xlim(0.4, 20.8)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.legend(loc="lower right", fontsize=8.3, framealpha=0.9)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q6_osc")
def _q6_osc() -> bytes:
    """Контрпример a_n = (-1)^n: ограничена в [-1, 1], но расходится."""
    fig = Figure(figsize=(7.4, 3.2), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ns = np.arange(1, 17)
    xs = (-1.0) ** ns

    # Полоса ограниченности [-1, 1]
    ax.axhspan(-1.0, 1.0, color="#f1f5f9", alpha=0.8, label="Ограничена: $|a_n| \\leq 1$")
    # Пробный ε-коридор около +1 ширины ε = 0.4
    ax.axhspan(0.6, 1.4, color="#fee2e2", alpha=0.65, label="$\\varepsilon$-коридор около $1$ ($\\varepsilon = 0{,}4$)")
    ax.axhline(1.0, color="#dc2626", lw=1.1, ls="--")
    ax.axhline(-1.0, color="#64748b", lw=1.1, ls="--")

    even = ns % 2 == 0
    ax.plot(ns[even], xs[even], "o", color="#2563eb", ms=6.5)
    ax.plot(ns[~even], xs[~even], "o", color="#dc2626", ms=6.5)
    ax.plot(ns, xs, color="#94a3b8", lw=0.8, ls=":")

    ax.annotate("нечётные $a_{2k-1} = -1$ бесконечно\nчасто выпадают из коридора!",
                xy=(9, -1.0), xytext=(5.5, -1.65),
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#dc2626"),
                fontsize=9, color="#b91c1c", fontweight="bold")
    ax.set_xlabel("$n$", fontsize=10)
    ax.set_ylabel("$a_n = (-1)^n$", fontsize=10)
    ax.set_title("Ограниченная $\\neq$ сходящаяся: $a_n = (-1)^n$", fontsize=11, fontweight="bold")
    ax.set_ylim(-1.95, 1.65)
    ax.set_xlim(0.4, 16.6)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.legend(loc="upper right", fontsize=8.2, framealpha=0.9)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q8_squeeze")
def _q8_squeeze() -> bytes:
    """Лемма о сжатой последовательности: b_n <= a_n <= c_n и b_n, c_n -> d."""
    fig = Figure(figsize=(7.4, 3.2), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ns = np.arange(1, 21)
    d = 1.0
    cn = d + 1.5 / (ns ** 0.7)
    bn = d - 1.5 / (ns ** 0.7)
    an = d + 0.9 * np.sin(ns * 1.3) / (ns ** 0.7)

    ax.fill_between(ns, bn, cn, color="#dbeafe", alpha=0.5, label="Коридор $[b_n, c_n]$")
    ax.axhline(d, color="#16a34a", lw=1.4, ls="--", label="Общий предел $d$")
    ax.plot(ns, cn, "o-", color="#2563eb", ms=4.5, lw=1.3, label="$c_n \\to d$")
    ax.plot(ns, bn, "o-", color="#7c3aed", ms=4.5, lw=1.3, label="$b_n \\to d$")
    ax.plot(ns, an, "s", color="#dc2626", ms=5.5, label="$a_n$ (зажата)")

    ax.set_xlabel("$n$", fontsize=10)
    ax.set_ylabel("значения", fontsize=10)
    ax.set_title("Лемма о сжатии: $b_n \\leq a_n \\leq c_n$ и $b_n, c_n \\to d \\Rightarrow a_n \\to d$",
                 fontsize=10.5, fontweight="bold")
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.legend(loc="upper right", fontsize=8.2, ncol=2, framealpha=0.9)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q9_monotone")
def _q9_monotone() -> bytes:
    """Монотонная возрастающая и ограниченная сверху последовательность стремится к sup."""
    fig = Figure(figsize=(7.4, 3.2), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ns = np.arange(1, 19)
    a = 2.0
    xs = a - 1.7 / (ns ** 0.85)
    eps = 0.25

    ax.axhline(a, color="#be185d", lw=1.8, ls="--")
    ax.axhspan(a - eps, a, color="#fce7f3", alpha=0.7, label="Полоса $(a-\\varepsilon, a]$")
    ax.axvline(10, color="#d97706", lw=1.4, ls=":")
    ax.plot(ns[:9], xs[:9], "o-", color="#64748b", ms=5, lw=1.2)
    ax.plot(ns[9:], xs[9:], "o-", color="#be185d", ms=5.5, lw=1.4)

    ax.text(18.2, a + 0.04, "$a = \\sup\\{a_n\\}$", ha="right", fontsize=9.8, color="#be185d", fontweight="bold")
    ax.text(10.3, 0.75, "$n_\\varepsilon$: правее из монотонности\n$a - \\varepsilon < a_{n_\\varepsilon} \\leq a_n \\leq a$",
            fontsize=8.8, color="#b45309", fontweight="bold")
    ax.set_xlabel("$n$", fontsize=10)
    ax.set_ylabel("$a_n$", fontsize=10)
    ax.set_title("Возрастающая + огр. сверху $\\Rightarrow$ сходится к $\\sup\\{a_n\\}$",
                 fontsize=10.8, fontweight="bold")
    ax.set_ylim(0.2, 2.35)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.legend(loc="lower right", fontsize=8.5, framealpha=0.9)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q11_euler_e")
def _q11_euler_e() -> bytes:
    """Число e: слева (1 + 1/n)^n растет к e < 3; справа лестница сложных процентов -> e^t."""
    fig = Figure(figsize=(8.6, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)

    # Левая панель: a_n = (1 + 1/n)^n
    ns = np.arange(1, 21)
    an = (1.0 + 1.0 / ns) ** ns
    ax1.axhline(np.e, color="#16a34a", lw=1.6, ls="--", label="$e \\approx 2{,}71828$")
    ax1.axhline(3.0, color="#dc2626", lw=1.3, ls=":", label="Оценка сверху $< 3$")
    ax1.plot(ns, an, "o-", color="#2563eb", ms=4.5, lw=1.4, label="$a_n = (1+1/n)^n$")
    ax1.annotate("$a_1 = 2$", xy=(1, 2.0), xytext=(3.2, 1.98),
                 arrowprops=dict(arrowstyle="->", lw=1.1, color="#2563eb"), fontsize=8.5, color="#1e3a8a")
    ax1.set_title("Монотонность и потолок $3$", fontsize=10, fontweight="bold")
    ax1.set_xlabel("$n$", fontsize=9.5)
    ax1.set_ylabel("$a_n$", fontsize=9.5)
    ax1.set_ylim(1.85, 3.18)
    ax1.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax1.legend(loc="lower right", fontsize=7.8, framealpha=0.9)
    ax1.grid(alpha=0.25)

    # Правая панель: сложные проценты 100% за год (n = 1, 2, 6 и предел e^t)
    ts = np.linspace(0, 1, 200)
    ax2.plot(ts, np.exp(ts), color="#16a34a", lw=2.2, label="$n\\to\\infty:\\; y = e^t$")
    for n, col, lbl in [(1, "#94a3b8", "$n=1 \\to 2$"), (2, "#f59e0b", "$n=2 \\to 2{,}25$"),
                        (6, "#2563eb", "$n=6 \\to 2{,}52$")]:
        x_step = np.linspace(0, 1, n + 1)
        y_step = (1.0 + 1.0 / n) ** np.arange(n + 1)
        ax2.step(x_step, y_step, where="post", color=col, lw=1.5, label=lbl)
    ax2.plot(1.0, np.e, "o", color="#16a34a", ms=6.5)
    ax2.text(0.97, np.e + 0.08, "$e$", ha="right", fontsize=10, color="#15803d", fontweight="bold")
    ax2.set_title("Сложные проценты (100% за год)", fontsize=10, fontweight="bold")
    ax2.set_xlabel("доля года $t$", fontsize=9.5)
    ax2.set_ylabel("капитал", fontsize=9.5)
    ax2.set_ylim(0.9, 3.05)
    ax2.legend(loc="upper left", fontsize=7.8, framealpha=0.9)
    ax2.grid(alpha=0.25)

    fig.tight_layout(pad=1.2)
    return _save(fig)


@register("q12_cauchy")
def _q12_cauchy() -> bytes:
    """Фундаментальная последовательность: после n_0(ε) все пары (a_n, a_m) в окне высоты ε."""
    fig = Figure(figsize=(7.4, 3.2), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ns = np.arange(1, 21)
    xs = 1.2 + ((-1.0) ** ns) * 1.1 / (ns ** 0.85)
    ax.axvline(9, color="#be185d", lw=1.5, ls=":")
    ax.axhspan(1.02, 1.38, xmin=0.43, xmax=1.0, color="#fce7f3", alpha=0.7)
    ax.plot(ns[:8], xs[:8], "o", color="#94a3b8", ms=5.5)
    ax.plot(ns[8:], xs[8:], "o", color="#be185d", ms=6)

    # Показываем пару (a_n, a_m) в хвосте
    n1, n2 = 10, 15
    ax.plot([n1, n2], [xs[n1 - 1], xs[n2 - 1]], color="#2563eb", lw=1.5, ls="--")
    ax.annotate("$|a_n - a_m| \\leq \\varepsilon$", xy=(12.5, (xs[n1 - 1] + xs[n2 - 1]) / 2),
                xytext=(12.2, 1.85), ha="center",
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#2563eb"),
                fontsize=9.5, color="#1d4ed8", fontweight="bold")
    ax.text(9.3, 0.45, "$n_0(\\varepsilon)$: правее любые\nдва члена близки ($\\leq \\varepsilon$)",
            fontsize=8.8, color="#be185d", fontweight="bold")
    ax.set_xlabel("$n$", fontsize=10)
    ax.set_ylabel("$a_n$", fontsize=10)
    ax.set_title("Критерий Коши: сходится без знания предела $a$!", fontsize=10.8, fontweight="bold")
    ax.set_ylim(0.15, 2.35)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q12_harmonic_trap")
def _q12_harmonic_trap() -> bytes:
    """Разбор ловушки: гармонический ряд H_n имеет H_{n+1}-H_n -> 0, но H_{2n}-H_n >= 1/2!"""
    fig = Figure(figsize=(7.6, 3.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ns = np.arange(1, 33)
    hs = np.cumsum(1.0 / ns)

    ax.plot(ns, hs, "o-", color="#2563eb", ms=4, lw=1.5, label="$a_n = 1 + \\frac{1}{2} + \\dots + \\frac{1}{n}$")

    # Показываем блоки удвоения [4, 8], [8, 16], [16, 32] с подъёмом >= 0.5
    for a_i, b_i, col in [(4, 8, "#f59e0b"), (8, 16, "#dc2626"), (16, 32, "#9333ea")]:
        y1, y2 = hs[a_i - 1], hs[b_i - 1]
        ax.plot([a_i, b_i], [y1, y1], color=col, lw=1.4, ls="--")
        ax.annotate("", xy=(b_i, y2), xytext=(b_i, y1),
                    arrowprops=dict(arrowstyle="<->", lw=1.8, color=col))
        ax.text(b_i - 0.6, (y1 + y2) / 2, f"$\\geq 1/2$", ha="right", va="center",
                fontsize=8.8, color=col, fontweight="bold")

    ax.annotate("Соседние шаги $1/(n+1) \\to 0$,\nно сумма растёт бесконечно!",
                xy=(24, hs[23]), xytext=(6, 3.8),
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#1e3a8a"),
                fontsize=9.2, color="#1e3a8a", fontweight="bold")
    ax.set_xlabel("$n$", fontsize=10)
    ax.set_ylabel("$a_n$", fontsize=10)
    ax.set_title("Ловушка: $|a_{n+1} - a_n| \\to 0$, но $|a_{2n} - a_n| \\geq 1/2$ (НЕ фундаментальна!)",
                 fontsize=10.2, fontweight="bold")
    ax.set_ylim(0.8, 4.35)
    ax.set_xlim(0.5, 33.5)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.legend(loc="lower right", fontsize=8.8, framealpha=0.9)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q12_cauchy_compare")
def _q12_cauchy_compare() -> bytes:
    """Сравнение 4 последовательностей из квиза: 3 фундаментальные vs 1 нефундаментальная."""
    fig = Figure(figsize=(8.6, 5.6), dpi=DPI)
    FigureCanvasAgg(fig)
    axes = fig.subplots(2, 2)
    ns = np.arange(1, 25)

    # 1. Гармоническая сумма — НЕ фундаментальна
    ax = axes[0, 0]
    hs = np.cumsum(1.0 / ns)
    ax.plot(ns, hs, "o-", color="#dc2626", ms=3.5, lw=1.4)
    ax.plot([8, 16], [hs[7], hs[7]], color="#991b1b", lw=1.2, ls="--")
    ax.annotate("", xy=(16, hs[15]), xytext=(16, hs[7]),
                arrowprops=dict(arrowstyle="<->", lw=1.6, color="#991b1b"))
    ax.text(16.6, (hs[7] + hs[15]) / 2, "$\\geq 1/2$", va="center", fontsize=8.5, color="#991b1b", fontweight="bold")
    ax.set_title("НЕ фундаментальна: $1 + \\frac{1}{2} + \\dots + \\frac{1}{n}$", fontsize=9.5, fontweight="bold", color="#b91c1c")
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(alpha=0.25)

    # 2. (-1)^n / n — фундаментальна
    ax = axes[0, 1]
    ys = ((-1.0) ** ns) / ns
    ax.axhspan(-0.12, 0.12, xmin=0.33, xmax=1.0, color="#dcfce7", alpha=0.8)
    ax.axvline(9, color="#16a34a", lw=1.2, ls=":")
    ax.plot(ns[:8], ys[:8], "o", color="#94a3b8", ms=4)
    ax.plot(ns[8:], ys[8:], "o", color="#16a34a", ms=4.5)
    ax.set_title("Фундаментальна: $(-1)^n / n \\to 0$", fontsize=9.5, fontweight="bold", color="#15803d")
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(alpha=0.25)

    # 3. 1 / n^2 — фундаментальна
    ax = axes[1, 0]
    ys = 1.0 / (ns ** 2)
    ax.axhspan(-0.02, 0.06, xmin=0.18, xmax=1.0, color="#dcfce7", alpha=0.8)
    ax.axvline(5, color="#16a34a", lw=1.2, ls=":")
    ax.plot(ns[:4], ys[:4], "o-", color="#94a3b8", ms=4, lw=1.1)
    ax.plot(ns[4:], ys[4:], "o-", color="#16a34a", ms=4.5, lw=1.2)
    ax.set_title("Фундаментальна: $1 / n^2 \\to 0$", fontsize=9.5, fontweight="bold", color="#15803d")
    ax.set_xlabel("$n$", fontsize=9)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(alpha=0.25)

    # 4. (1 + 1/n)^n — фундаментальна
    ax = axes[1, 1]
    ys = (1.0 + 1.0 / ns) ** ns
    ax.axhspan(np.e - 0.16, np.e + 0.04, xmin=0.33, xmax=1.0, color="#dcfce7", alpha=0.8)
    ax.axhline(np.e, color="#16a34a", lw=1.2, ls="--")
    ax.axvline(9, color="#16a34a", lw=1.2, ls=":")
    ax.plot(ns[:8], ys[:8], "o-", color="#94a3b8", ms=4, lw=1.1)
    ax.plot(ns[8:], ys[8:], "o-", color="#16a34a", ms=4.5, lw=1.2)
    ax.set_title("Фундаментальна: $(1 + 1/n)^n \\to e$", fontsize=9.5, fontweight="bold", color="#15803d")
    ax.set_xlabel("$n$", fontsize=9)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(alpha=0.25)

    fig.suptitle("Сравнение: в зелёных хвост сжимается в полосу $\\varepsilon$, в красной — уходит вверх",
                 fontsize=10.5, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    return _save(fig)


# --- Раздел 3: Предел функции и непрерывность -------------------------------

@register("s3_overview")
def _s3_overview() -> bytes:
    fig = Figure(figsize=(7.6, 4.3), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.6)
    ax.axis("off")

    ax.text(5, 5.25, "Раздел 3: Предел функции и непрерывность (№13–31)",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#1a2233")

    _box(ax, 0.3, 3.6, 4.4, 1.1, "Предел функции (№13–15, 24–28)\nКоши ($\\varepsilon$-$\\delta$) $\\Leftrightarrow$ Гейне (последовательности)\n5 замечательных пределов",
         fc="#eef4ff", ec="#3b6fd4", fontsize=9)
    _box(ax, 5.2, 3.6, 4.5, 1.1, "Локальная непрерывность (№16–23)\nТочки разрыва (1-го и 2-го рода)\nСтабилизация знака, лок. огр.",
         fc="#eefaf0", ec="#2e8b57", fontsize=9)
    _box(ax, 0.3, 1.85, 9.4, 1.25,
         "Глобальные теоремы на отрезке $[a, b]$ (№29–31)\n"
         "• Больцано–Коши (промежуточные значения)   • Вейерштрасс (огр. + достигает $\\max/\\min$)\n"
         "• Кантор (непрерывна на $[a,b] \\Rightarrow$ равномерно непрерывна; на $(0,1)$ — неверно: $1/x$!)",
         fc="#fdf2f8", ec="#be185d", fontsize=9.2)
    _box(ax, 0.3, 0.35, 9.4, 1.0,
         "Зачем нужен критерий Гейне? Чтобы мгновенно доказывать ОТСУТСТВИЕ предела:\n"
         "подбираем две последовательности $x_n \\to c$ и $x'_n \\to c$, на которых $f(x_n)$ и $f(x'_n)$ дают разные пределы.",
         fc="#fff6e8", ec="#d97706", fontsize=8.8)
    return _save(fig)


@register("q13_func_limit")
def _q13_func_limit() -> bytes:
    """Определение предела функции: прямоугольник δ × ε вокруг (c, A), точка c выколота, f(c) ≠ A."""
    fig = Figure(figsize=(7.4, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.2, 3.8, 300)
    ys = 0.35 * (xs - 2.0) ** 2 + 0.55 * (xs - 2.0) + 1.5
    c, A, eps, delta = 2.0, 1.5, 0.35, 0.48

    ax.axhspan(A - eps, A + eps, color="#dbeafe", alpha=0.55)
    ax.axvspan(c - delta, c + delta, color="#fef3c7", alpha=0.45)
    ax.plot([c - delta, c + delta, c + delta, c - delta, c - delta],
            [A - eps, A - eps, A + eps, A + eps, A - eps], color="#2563eb", lw=1.6, ls="--")
    ax.plot(xs, ys, color="#1e293b", lw=2.0)
    # Выколотая точка (c, A) и отдельное значение f(c)
    ax.plot(c, A, "o", mfc="white", mec="#2563eb", ms=8, mew=2.0, zorder=5)
    ax.plot(c, 2.45, "o", color="#dc2626", ms=7.5, zorder=5)
    ax.annotate("$f(c) \\neq A$\n(не мешает пределу!)", xy=(c, 2.45), xytext=(2.65, 2.55),
                arrowprops=dict(arrowstyle="->", lw=1.2, color="#dc2626"),
                fontsize=8.8, color="#b91c1c", fontweight="bold")
    ax.set_xticks([c - delta, c, c + delta])
    ax.set_xticklabels(["$c-\\delta$", "$c$", "$c+\\delta$"], fontsize=9.5)
    ax.set_yticks([A - eps, A, A + eps])
    ax.set_yticklabels(["$A-\\varepsilon$", "$A$", "$A+\\varepsilon$"], fontsize=9.5)
    ax.set_title("Предел функции: в проколотой $\\delta$-полосе график внутри $(A-\\varepsilon, A+\\varepsilon)$",
                 fontsize=10.2, fontweight="bold")
    ax.set_xlim(0.4, 3.7)
    ax.set_ylim(0.5, 2.95)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q14_heine_sin")
def _q14_heine_sin() -> bytes:
    """Критерий Гейне на примере sin(1/x): две последовательности к 0 дают +1 и -1."""
    fig = Figure(figsize=(7.6, 3.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.035, 0.85, 1200)
    ax.plot(xs, np.sin(1.0 / xs), color="#64748b", lw=1.1, alpha=0.85, label="$y = \\sin(1/x)$")

    ns = np.arange(0, 5)
    x_plus = 1.0 / (np.pi / 2 + 2 * np.pi * ns)
    x_minus = 1.0 / (3 * np.pi / 2 + 2 * np.pi * ns)
    ax.plot(x_plus, np.ones_like(x_plus), "o", color="#16a34a", ms=6.5, zorder=5,
            label="$x'_n \\to 0:\\; f(x'_n) = 1 \\to 1$")
    ax.plot(x_minus, -np.ones_like(x_minus), "s", color="#dc2626", ms=6.5, zorder=5,
            label="$x''_n \\to 0:\\; f(x''_n) = -1 \\to -1$")
    ax.axhline(1.0, color="#16a34a", lw=1.0, ls=":")
    ax.axhline(-1.0, color="#dc2626", lw=1.0, ls=":")
    ax.set_xlabel("$x$", fontsize=9.5)
    ax.set_ylabel("$\\sin(1/x)$", fontsize=9.5)
    ax.set_title("Критерий Гейне: $x'_n, x''_n \\to 0$, но пределы разные ($1 \\neq -1$) $\\Rightarrow$ предела нет",
                 fontsize=10.0, fontweight="bold")
    ax.set_xlim(0.0, 0.85)
    ax.set_ylim(-1.45, 1.45)
    ax.legend(loc="lower right", fontsize=8.3, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q16_discont")
def _q16_discont() -> bytes:
    """Классификация точек разрыва (4 типа по Левакову) — сетка 2×2."""
    fig = Figure(figsize=(8.6, 5.4), dpi=DPI)
    FigureCanvasAgg(fig)
    axes = fig.subplots(2, 2)

    # 1. Устранимый разрыв
    ax = axes[0, 0]
    x = np.linspace(-1.5, 1.5, 200)
    ax.plot(x, np.sinc(x / np.pi), color="#2563eb", lw=2.0)
    ax.plot(0, 1, "o", mfc="white", mec="#2563eb", ms=7, mew=2)
    ax.plot(0, 0, "o", color="#dc2626", ms=6.5)
    ax.set_title("1-й род: устранимый ($\\lim = 1 \\neq f(0)$)", fontsize=9.3, fontweight="bold", color="#1e3a8a")
    ax.grid(alpha=0.25)

    # 2. Конечный скачок
    ax = axes[0, 1]
    xl = np.linspace(-1.5, -0.02, 80)
    xr = np.linspace(0.02, 1.5, 80)
    ax.plot(xl, -np.ones_like(xl), color="#2563eb", lw=2.2)
    ax.plot(xr, np.ones_like(xr), color="#2563eb", lw=2.2)
    ax.plot(0, -1, "o", mfc="white", mec="#2563eb", ms=7, mew=2)
    ax.plot(0, 1, "o", mfc="white", mec="#2563eb", ms=7, mew=2)
    ax.plot(0, 0, "o", color="#dc2626", ms=6.5)
    ax.set_ylim(-1.5, 1.5)
    ax.set_title("1-й род: конечный скачок ($\\mathrm{sgn}\\,x$)", fontsize=9.3, fontweight="bold", color="#1e3a8a")
    ax.grid(alpha=0.25)

    # 3. Бесконечный скачок
    ax = axes[1, 0]
    xl = np.linspace(-1.5, -0.15, 100)
    xr = np.linspace(0.15, 1.5, 100)
    ax.plot(xl, np.zeros_like(xl), color="#2563eb", lw=2.0)
    ax.plot(xr, 1.0 / xr, color="#2563eb", lw=2.0)
    ax.axvline(0, color="#dc2626", lw=1.2, ls="--")
    ax.set_ylim(-1.0, 6.5)
    ax.set_title("2-й род: бесконечный скачок ($1/x$ при $x>0$)", fontsize=9.3, fontweight="bold", color="#b91c1c")
    ax.grid(alpha=0.25)

    # 4. Точка неопределённости
    ax = axes[1, 1]
    xs = np.linspace(0.03, 0.8, 900)
    ax.plot(xs, np.sin(1.0 / xs), color="#dc2626", lw=1.0)
    ax.plot(-xs, np.sin(1.0 / (-xs)), color="#dc2626", lw=1.0)
    ax.set_ylim(-1.35, 1.35)
    ax.set_title("2-й род: точка неопределённости ($\\sin(1/x)$)", fontsize=9.3, fontweight="bold", color="#b91c1c")
    ax.grid(alpha=0.25)

    fig.suptitle("Классификация точек разрыва (№16)", fontsize=11, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    return _save(fig)


@register("q19_inverse")
def _q19_inverse() -> bytes:
    """Обратная функция f^{-1}: симметрия графика строго возрастающей непрерывной f относительно y = x."""
    fig = Figure(figsize=(6.8, 4.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.4, 2.2, 200)
    ys = 0.25 * xs ** 2 + 0.35 * xs + 0.2

    ax.plot([0, 2.6], [0, 2.6], color="#94a3b8", lw=1.3, ls="--", label="биссектриса $y = x$")
    ax.plot(xs, ys, color="#2563eb", lw=2.3, label="$y = f(x)$ на $[a, b]$")
    ax.plot(ys, xs, color="#16a34a", lw=2.3, label="$y = f^{-1}(x)$ на $[f(a), f(b)]$")

    # Симметричная пара точек (x0, y0) и (y0, x0)
    x0, y0 = 1.8, 0.25 * 1.8 ** 2 + 0.35 * 1.8 + 0.2
    ax.plot([x0, y0], [y0, x0], color="#dc2626", lw=1.2, ls=":")
    ax.plot(x0, y0, "o", color="#2563eb", ms=6.5)
    ax.plot(y0, x0, "o", color="#16a34a", ms=6.5)
    ax.text(x0 + 0.06, y0 - 0.1, "$(x_0, f(x_0))$", fontsize=8.8, color="#1e3a8a")
    ax.text(y0 - 0.55, x0 + 0.08, "$(f(x_0), x_0)$", fontsize=8.8, color="#15803d")

    ax.set_aspect("equal", adjustable="box")
    ax.set_xlim(0.1, 2.55)
    ax.set_ylim(0.1, 2.55)
    ax.set_xlabel("$x$", fontsize=9.5)
    ax.set_ylabel("$y$", fontsize=9.5)
    ax.set_title("Непрерывность обратной функции: отражение относительно $y = x$", fontsize=10.2, fontweight="bold")
    ax.legend(loc="upper left", fontsize=8.5, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q20_composite")
def _q20_composite() -> bytes:
    """Непрерывность сложной функции f(g(x)): обратная цепочка ε -> η -> δ."""
    fig = Figure(figsize=(8.4, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)

    # Левая панель: y = g(x) в точке c -> d = g(c)
    x1 = np.linspace(0.3, 2.7, 200)
    y1 = 0.5 * x1 + 0.7
    c, d, delta, eta = 1.5, 1.45, 0.45, 0.28
    ax1.axvspan(c - delta, c + delta, color="#fef3c7", alpha=0.6)
    ax1.axhspan(d - eta, d + eta, color="#dbeafe", alpha=0.6)
    ax1.plot(x1, y1, color="#2563eb", lw=2.2)
    ax1.plot(c, d, "o", color="#1d4ed8", ms=6.5)
    ax1.set_xticks([c - delta, c, c + delta])
    ax1.set_xticklabels(["$c-\\delta$", "$c$", "$c+\\delta$"], fontsize=8.8)
    ax1.set_yticks([d - eta, d, d + eta])
    ax1.set_yticklabels(["$d-\\eta$", "$d$", "$d+\\eta$"], fontsize=8.8)
    ax1.set_title("Шаг 2: по $\\eta$ берём $\\delta$ для $g(x)$", fontsize=9.6, fontweight="bold")
    ax1.set_xlim(0.4, 2.6)
    ax1.set_ylim(0.8, 2.1)
    ax1.grid(alpha=0.25)

    # Правая панель: z = f(y) в точке d -> f(d)
    x2 = np.linspace(0.7, 2.2, 200)
    y2 = 0.6 * (x2 - 1.45) ** 2 + 0.9 * (x2 - 1.45) + 1.6
    fd, eps = 1.6, 0.35
    ax2.axvspan(d - eta, d + eta, color="#dbeafe", alpha=0.6)
    ax2.axhspan(fd - eps, fd + eps, color="#dcfce7", alpha=0.65)
    ax2.plot(x2, y2, color="#16a34a", lw=2.2)
    ax2.plot(d, fd, "o", color="#15803d", ms=6.5)
    ax2.set_xticks([d - eta, d, d + eta])
    ax2.set_xticklabels(["$d-\\eta$", "$d$", "$d+\\eta$"], fontsize=8.8)
    ax2.set_yticks([fd - eps, fd, fd + eps])
    ax2.set_yticklabels(["$f(d)-\\varepsilon$", "$f(d)$", "$f(d)+\\varepsilon$"], fontsize=8.5)
    ax2.set_title("Шаг 1: по $\\varepsilon$ берём $\\eta$ для $f(y)$", fontsize=9.6, fontweight="bold")
    ax2.set_xlim(0.8, 2.1)
    ax2.set_ylim(0.95, 2.3)
    ax2.grid(alpha=0.25)

    fig.suptitle("Сложная функция $f(g(x))$: $\\varepsilon \\longrightarrow \\eta(\\varepsilon) \\longrightarrow \\delta(\\eta)$",
                 fontsize=10.6, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return _save(fig)


@register("q21_sign")
def _q21_sign() -> bytes:
    """Теорема о стабилизации знака: ε = f(c)/2 гарантирует f(x) >= f(c)/2 > 0 на [c-δ, c+δ]."""
    fig = Figure(figsize=(7.4, 3.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.2, 3.8, 300)
    ys = 1.2 * np.cos(0.9 * (xs - 1.7)) + 0.15
    c, fc = 1.7, 1.35
    eps, delta = fc / 2.0, 0.58

    ax.axhline(0, color="#1e293b", lw=1.3)
    ax.axhspan(fc - eps, fc + eps, color="#dcfce7", alpha=0.6, label="Полоса $[f(c)/2,\\; 3f(c)/2]$")
    ax.axvspan(c - delta, c + delta, color="#fef3c7", alpha=0.45)
    ax.plot(xs, ys, color="#2563eb", lw=2.2)
    ax.plot(c, fc, "o", color="#15803d", ms=7.5)
    ax.axhline(fc / 2, color="#16a34a", lw=1.3, ls="--")
    ax.text(3.65, fc / 2 + 0.06, "$f(c)/2 > 0$", ha="right", fontsize=9.2, color="#15803d", fontweight="bold")
    ax.set_xticks([c - delta, c, c + delta])
    ax.set_xticklabels(["$c-\\delta$", "$c$", "$c+\\delta$"], fontsize=9.5)
    ax.set_title("Стабилизация знака: при $\\varepsilon = f(c)/2$ в окрестности $[c-\\delta, c+\\delta]$ всюду $f(x) > 0$",
                 fontsize=10.0, fontweight="bold")
    ax.set_xlim(0.3, 3.7)
    ax.set_ylim(-0.6, 2.25)
    ax.legend(loc="lower left", fontsize=8.5, framealpha=0.9)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q22_local_bound")
def _q22_local_bound() -> bytes:
    """Локальная ограниченность: при ε = 1 график на [c-δ, c+δ] внутри [f(c)-1, f(c)+1]."""
    fig = Figure(figsize=(7.4, 3.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.35, 3.6, 300)
    ys = 1.0 / (xs - 0.1) + 0.4 * np.sin(2 * xs)
    c = 1.6
    fc = 1.0 / (c - 0.1) + 0.4 * np.sin(2 * c)
    delta = 0.55

    ax.axhspan(fc - 1.0, fc + 1.0, color="#dbeafe", alpha=0.55, label="Полоса $[f(c)-1,\\; f(c)+1]$ ($\\varepsilon=1$)")
    ax.axvspan(c - delta, c + delta, color="#fef3c7", alpha=0.5)
    ax.plot(xs, ys, color="#1e293b", lw=2.0)
    ax.plot(c, fc, "o", color="#2563eb", ms=7.5)
    ax.set_xticks([c - delta, c, c + delta])
    ax.set_xticklabels(["$c-\\delta$", "$c$", "$c+\\delta$"], fontsize=9.5)
    ax.set_yticks([fc - 1.0, fc, fc + 1.0])
    ax.set_yticklabels(["$f(c)-1$", "$f(c)$", "$f(c)+1$"], fontsize=9.2)
    ax.set_title("Локальная ограниченность: даже если глобально $f$ не огр., около $c$ она в коридоре $\\pm 1$",
                 fontsize=9.8, fontweight="bold")
    ax.set_xlim(0.35, 3.5)
    ax.set_ylim(-0.8, 3.3)
    ax.legend(loc="upper right", fontsize=8.4, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q24_sinx_x")
def _q24_sinx_x() -> bytes:
    """Единичный круг: S(△OAB) < S(сектор OAB) < S(△OAD) => sin x < x < tg x."""
    fig = Figure(figsize=(6.8, 4.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    theta = np.linspace(0, np.pi / 2 + 0.15, 200)
    ax.plot(np.cos(theta), np.sin(theta), color="#475569", lw=1.6)

    x = 0.72
    bx, by = np.cos(x), np.sin(x)
    dy = np.tan(x)

    # Закраска: △OAB, сектор OAB, △OAD
    ax.fill([0, 1, 1], [0, 0, dy], color="#fee2e2", alpha=0.45, label="$S(\\triangle OAD) = \\frac{1}{2}\\mathrm{tg}\\,x$")
    arc = np.linspace(0, x, 80)
    ax.fill(np.r_[0, np.cos(arc), 0], np.r_[0, np.sin(arc), 0], color="#dbeafe", alpha=0.6,
            label="$S(\\text{сектор } OAB) = \\frac{1}{2}x$")
    ax.fill([0, 1, bx], [0, 0, by], color="#bbf7d0", alpha=0.7, label="$S(\\triangle OAB) = \\frac{1}{2}\\sin x$")

    ax.plot([0, 1.18], [0, 0], color="#1e293b", lw=1.2)
    ax.plot([0, 0], [0, 1.15], color="#1e293b", lw=1.2)
    ax.plot([0, 1], [0, dy], color="#dc2626", lw=1.8)
    ax.plot([1, 1], [0, dy], color="#dc2626", lw=1.8)
    ax.plot([1, bx], [0, by], color="#16a34a", lw=1.8)
    ax.plot([bx, bx], [0, by], color="#16a34a", lw=1.2, ls="--")

    ax.text(-0.07, -0.07, "$O$", fontsize=10, fontweight="bold")
    ax.text(1.03, -0.07, "$A(1,0)$", fontsize=9.5, fontweight="bold")
    ax.text(bx - 0.08, by + 0.06, "$B$", fontsize=10, fontweight="bold", color="#15803d")
    ax.text(1.04, dy, "$D$", fontsize=10, fontweight="bold", color="#b91c1c")
    ax.text(0.27, 0.1, "$x$", fontsize=10, fontweight="bold")

    ax.set_aspect("equal", adjustable="box")
    ax.set_xlim(-0.15, 1.38)
    ax.set_ylim(-0.15, 1.18)
    ax.set_title("Геометрия первого замечательного предела: $\\sin x < x < \\mathrm{tg}\\,x$",
                 fontsize=10.4, fontweight="bold")
    ax.legend(loc="upper left", fontsize=8.4, framealpha=0.93)
    ax.axis("off")
    return _save(fig)


@register("q29_ivt")
def _q29_ivt() -> bytes:
    """Теорема о промежуточных значениях: непрерывная f пересекает y = C в точке x_0."""
    fig = Figure(figsize=(7.2, 3.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.5, 3.5, 300)
    ys = 0.25 * (xs - 1.8) ** 3 + 0.55 * (xs - 1.8) + 1.2
    A, B, C = ys[0], ys[-1], 1.2
    x0 = 1.8

    ax.axhline(C, color="#dc2626", lw=1.5, ls="--", label="Промежуточное значение $y = C$")
    ax.plot(xs, ys, color="#2563eb", lw=2.3)
    ax.plot([0.5, 3.5], [A, B], "o", color="#1e3a8a", ms=6.5)
    ax.plot(x0, C, "o", color="#dc2626", ms=8, zorder=5)
    ax.plot([x0, x0], [0.0, C], color="#dc2626", lw=1.2, ls=":")
    ax.set_xticks([0.5, x0, 3.5])
    ax.set_xticklabels(["$x_1$", "$x_0 = \\sup L$", "$x_2$"], fontsize=9.5)
    ax.set_yticks([A, C, B])
    ax.set_yticklabels(["$A = f(x_1)$", "$C$", "$B = f(x_2)$"], fontsize=9.2)
    ax.set_title("Теорема о промежуточных значениях: непрерывная кривая не «перепрыгнет» $y = C$",
                 fontsize=9.9, fontweight="bold")
    ax.set_ylim(A - 0.4, B + 0.55)
    ax.legend(loc="upper left", fontsize=8.5, framealpha=0.9)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q30_weierstrass")
def _q30_weierstrass() -> bytes:
    """Теорема Вейерштрасса: слева [a, b] с min и max; справа контрпример f(x)=x на (0, 1)."""
    fig = Figure(figsize=(8.4, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)

    # Левая панель: непрерывная на [a, b]
    xs = np.linspace(0.5, 3.5, 250)
    ys = np.sin(1.8 * xs) + 0.25 * xs + 1.2
    imax, imin = int(np.argmax(ys)), int(np.argmin(ys))
    ax1.plot(xs, ys, color="#2563eb", lw=2.2)
    ax1.plot([xs[0], xs[-1]], [ys[0], ys[-1]], "o", color="#1e293b", ms=6)
    ax1.plot(xs[imax], ys[imax], "o", color="#16a34a", ms=8, zorder=5)
    ax1.plot(xs[imin], ys[imin], "o", color="#be185d", ms=8, zorder=5)
    ax1.annotate("$\\max f$", xy=(xs[imax], ys[imax]), xytext=(xs[imax] + 0.35, ys[imax] + 0.15),
                 arrowprops=dict(arrowstyle="->", lw=1.2, color="#16a34a"),
                 fontsize=9.2, color="#15803d", fontweight="bold")
    ax1.annotate("$\\min f$", xy=(xs[imin], ys[imin]), xytext=(xs[imin] - 0.9, ys[imin] - 0.15),
                 arrowprops=dict(arrowstyle="->", lw=1.2, color="#be185d"),
                 fontsize=9.2, color="#be185d", fontweight="bold")
    ax1.set_xticks([0.5, 3.5])
    ax1.set_xticklabels(["$a$", "$b$"], fontsize=9.5)
    ax1.set_title("Отрезок $[a, b]$: $\\min$ и $\\max$ достигаются", fontsize=9.6, fontweight="bold", color="#15803d")
    ax1.set_ylim(0.2, 3.35)
    ax1.grid(alpha=0.25)

    # Правая панель: f(x) = x на (0, 1)
    x2 = np.linspace(0.01, 0.99, 100)
    ax2.plot(x2, x2, color="#dc2626", lw=2.2)
    ax2.plot([0, 1], [0, 1], "o", mfc="white", mec="#dc2626", ms=8, mew=2, zorder=5)
    ax2.text(0.58, 0.14, "Ограничена ($0 < f(x) < 1$),\nно $\\min$ и $\\max$ НЕ достигаются!",
             ha="center", fontsize=8.5, color="#b91c1c", fontweight="bold")
    ax2.set_xticks([0, 1])
    ax2.set_xticklabels(["$0$", "$1$"], fontsize=9.5)
    ax2.set_title("Интервал $(0, 1)$: $f(x) = x$ — контрпример", fontsize=9.6, fontweight="bold", color="#b91c1c")
    ax2.set_xlim(-0.1, 1.1)
    ax2.set_ylim(-0.1, 1.15)
    ax2.grid(alpha=0.25)

    fig.suptitle("Теорема Вейерштрасса: замкнутость отрезка $[a, b]$ критична", fontsize=10.6, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return _save(fig)


@register("q31_cantor")
def _q31_cantor() -> bytes:
    """Равномерная непрерывность (Кантор на [a,b]) vs контрпример 1/x на (0, 1)."""
    fig = Figure(figsize=(8.6, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)

    # Левая панель: x^2 на [0, 1] — одно δ работает везде
    x1 = np.linspace(0, 1, 200)
    ax1.plot(x1, x1 ** 2, color="#16a34a", lw=2.2)
    for x0 in (0.15, 0.78):
        dx = 0.12
        y0, y1 = x0 ** 2, (x0 + dx) ** 2
        ax1.add_patch(FancyBboxPatch((x0, y0), dx, y1 - y0, boxstyle="square,pad=0",
                                     fc="#dcfce7", ec="#16a34a", lw=1.3, alpha=0.8))
    ax1.text(0.45, 0.82, "Одно $\\delta$ даёт\n$|\\Delta y| \\leq \\varepsilon$ везде!",
             ha="center", fontsize=8.8, color="#15803d", fontweight="bold")
    ax1.set_title("Равномерно непр.: $x^2$ на $[0, 1]$", fontsize=9.6, fontweight="bold", color="#15803d")
    ax1.set_xlim(-0.05, 1.05)
    ax1.set_ylim(-0.05, 1.1)
    ax1.grid(alpha=0.25)

    # Правая панель: 1/x на (0, 1) — около 0 то же δ даёт огромный скачок
    x2 = np.linspace(0.11, 1.0, 300)
    ax2.plot(x2, 1.0 / x2, color="#dc2626", lw=2.2)
    for x0, col in [(0.72, "#2563eb"), (0.13, "#dc2626")]:
        dx = 0.12
        y0, y1 = 1.0 / (x0 + dx), 1.0 / x0
        ax2.add_patch(FancyBboxPatch((x0, y0), dx, y1 - y0, boxstyle="square,pad=0",
                                     fc="#fee2e2" if col == "#dc2626" else "#dbeafe",
                                     ec=col, lw=1.4, alpha=0.75))
    ax2.annotate("То же $\\delta$, но\nскачок $y$ огромный!", xy=(0.25, 5.5), xytext=(0.48, 6.2),
                 arrowprops=dict(arrowstyle="->", lw=1.2, color="#dc2626"),
                 fontsize=8.8, color="#b91c1c", fontweight="bold")
    ax2.set_title("НЕ равномерно непр.: $1/x$ на $(0, 1)$", fontsize=9.6, fontweight="bold", color="#b91c1c")
    ax2.set_xlim(0.0, 1.05)
    ax2.set_ylim(0.5, 9.2)
    ax2.grid(alpha=0.25)

    fig.suptitle("Равномерная непрерывность и теорема Кантора (№31)", fontsize=10.6, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return _save(fig)


# --- Раздел 4: Производная, дифференциал и теоремы о среднем ----------------

@register("s4_overview")
def _s4_overview() -> bytes:
    fig = Figure(figsize=(8.0, 4.8), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.2)
    ax.axis("off")

    ax.text(5, 5.85, "Раздел 4: Производная и цепочка теорем о среднем (№32–47)",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#1a2233")

    _box(ax, 0.3, 4.2, 4.4, 1.1, "№32–41. Техника дифференцирования\nПроизводная, дифференциал $df = f'(c)dx$,\nобратная, сложная, Лейбниц, параметр",
         fc="#eef4ff", ec="#3b6fd4", fontsize=9.1)
    _box(ax, 5.2, 4.2, 4.5, 1.1, "№42. Теорема Ферма\nЛокальный экстремум + дифф. $\\Rightarrow f'(x_0) = 0$\n(обратное неверно: $y = x^3$!)",
         fc="#eefaf0", ec="#2e8b57", fontsize=9.1)

    # Цепочка Ролль -> Лагранж -> Коши -> Лопиталь
    _box(ax, 0.3, 2.3, 2.1, 1.15, "№43. Ролль\n$f(a)=f(b)$\n$\\Rightarrow f'(c)=0$",
         fc="#fff6e8", ec="#d97706", fontsize=9.0)
    _box(ax, 2.75, 2.3, 2.2, 1.15, "№44. Лагранж\n$\\frac{f(b)-f(a)}{b-a}=f'(c)$\n(через $\\varphi$ к Роллю)",
         fc="#fff6e8", ec="#d97706", fontsize=8.8)
    _box(ax, 5.3, 2.3, 2.1, 1.15, "№45. Коши\n$\\frac{f(b)-f(a)}{g(b)-g(a)}=\\frac{f'(c)}{g'(c)}$\n($g' \\neq 0$)",
         fc="#fdf2f8", ec="#be185d", fontsize=8.8)
    _box(ax, 7.75, 2.3, 1.95, 1.15, "№47. Лопиталь\n$0/0$ и $\\infty/\\infty$\nчерез Коши",
         fc="#fdf2f8", ec="#be185d", fontsize=8.9)

    for x1, x2 in [(2.42, 2.72), (4.97, 5.27), (7.42, 7.72)]:
        ax.annotate("", xy=(x2, 2.88), xytext=(x1, 2.88),
                    arrowprops=dict(arrowstyle="->", lw=1.6, color="#be185d"))
    ax.annotate("", xy=(1.35, 3.48), xytext=(6.0, 4.18),
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#2e8b57", ls="--"))

    _box(ax, 0.3, 0.3, 9.4, 1.35,
         "Главная связь раздела: Вейерштрасс + Ферма $\\to$ Ролль $\\to$ Лагранж (и Коши) $\\to$ Лопиталь.\n"
         "Ловушка: $f'(x) \\equiv 0$ гарантирует постоянство только на ПРОМЕЖУТКЕ (№46), а не на объединении интервалов!",
         fc="#f8fafc", ec="#64748b", fontsize=9.0)
    return _save(fig)


@register("q32_deriv")
def _q32_deriv() -> bytes:
    """Геометрический смысл производной: секущая M_0 M_1 переходит в касательную."""
    fig = Figure(figsize=(7.4, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.3, 3.3, 250)
    f = lambda x: 0.32 * x ** 2 + 0.3
    c, dx = 1.2, 1.3
    fc, fcd = f(c), f(c + dx)
    slope_tan = 0.64 * c
    slope_sec = (fcd - fc) / dx

    ax.plot(xs, f(xs), color="#1e293b", lw=2.2, label="$y = f(x)$")
    ax.plot(xs, fc + slope_tan * (xs - c), color="#16a34a", lw=1.9, label="Касательная: $\\mathrm{tg}\\,\\beta = f'(c)$")
    ax.plot(xs, fc + slope_sec * (xs - c), color="#2563eb", lw=1.5, ls="--", label="Секущая: $\\mathrm{tg}\\,\\alpha = \\Delta y / \\Delta x$")

    ax.plot([c, c + dx], [fc, fc], color="#64748b", lw=1.1, ls=":")
    ax.plot([c + dx, c + dx], [fc, fcd], color="#64748b", lw=1.1, ls=":")
    ax.text(c + dx / 2, fc - 0.22, "$\\Delta x$", ha="center", fontsize=9.5, color="#475569")
    ax.text(c + dx + 0.08, (fc + fcd) / 2, "$\\Delta y$", va="center", fontsize=9.5, color="#475569")

    ax.plot(c, fc, "o", color="#16a34a", ms=7.5, zorder=5)
    ax.plot(c + dx, fcd, "o", color="#2563eb", ms=7, zorder=5)
    ax.text(c - 0.12, fc + 0.18, "$M_0$", fontsize=9.5, fontweight="bold", color="#15803d")
    ax.text(c + dx - 0.16, fcd + 0.18, "$M_1$", fontsize=9.5, fontweight="bold", color="#1e3a8a")

    ax.set_xticks([c, c + dx])
    ax.set_xticklabels(["$c$", "$c + \\Delta x$"], fontsize=9.5)
    ax.set_title("Производная $f'(c)$: при $\\Delta x \\to 0$ секущая $M_0 M_1$ поворачивается в касательную",
                 fontsize=10.0, fontweight="bold")
    ax.set_xlim(0.3, 3.2)
    ax.set_ylim(0.1, 3.6)
    ax.legend(loc="upper left", fontsize=8.5, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q38_diff")
def _q38_diff() -> bytes:
    """Геометрический смысл дифференциала: Δy = df + o(Δx)."""
    fig = Figure(figsize=(7.4, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.4, 3.1, 250)
    f = lambda x: 0.35 * x ** 2 + 0.25
    c, dx = 1.1, 1.35
    fc, fcd = f(c), f(c + dx)
    slope = 0.7 * c
    y_tan = fc + slope * dx

    ax.plot(xs, f(xs), color="#1e293b", lw=2.2, label="$y = f(x)$")
    ax.plot(xs, fc + slope * (xs - c), color="#16a34a", lw=1.8, label="Касательная")

    # Горизонталь f(c) и вертикаль в c + dx
    ax.plot([c, c + dx], [fc, fc], color="#94a3b8", lw=1.2, ls="--")
    ax.annotate("", xy=(c + dx, y_tan), xytext=(c + dx, fc),
                arrowprops=dict(arrowstyle="<->", lw=2.0, color="#16a34a"))
    ax.text(c + dx + 0.08, (fc + y_tan) / 2, "$df = f'(c)\\Delta x$", va="center",
            fontsize=9.5, color="#15803d", fontweight="bold")

    ax.annotate("", xy=(c + dx, fcd), xytext=(c + dx, y_tan),
                arrowprops=dict(arrowstyle="<->", lw=1.8, color="#dc2626"))
    ax.text(c + dx + 0.08, (y_tan + fcd) / 2, "$o(\\Delta x)$", va="center",
            fontsize=9.5, color="#b91c1c", fontweight="bold")

    ax.plot(c, fc, "o", color="#16a34a", ms=7, zorder=5)
    ax.plot(c + dx, fcd, "o", color="#1e293b", ms=6.5, zorder=5)
    ax.plot(c + dx, y_tan, "o", color="#16a34a", ms=6, zorder=5)

    ax.set_xticks([c, c + dx])
    ax.set_xticklabels(["$c$", "$c + \\Delta x$"], fontsize=9.5)
    ax.set_yticks([fc, fcd])
    ax.set_yticklabels(["$f(c)$", "$f(c+\\Delta x)$"], fontsize=9.2)
    ax.set_title("Дифференциал $df$: линейная часть приращения ($\\Delta y = df + o(\\Delta x)$)",
                 fontsize=10.2, fontweight="bold")
    ax.set_xlim(0.4, 3.25)
    ax.set_ylim(0.2, 3.15)
    ax.legend(loc="upper left", fontsize=8.6, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q42_fermat")
def _q42_fermat() -> bytes:
    """Теорема Ферма: в точках локального экстремума дифференцируемой функции касательная горизонтальна."""
    fig = Figure(figsize=(7.4, 3.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.2, 4.4, 300)
    # Лок. макс около 1.3, лок. мин около 3.3
    ys = 0.25 * (xs - 2.3) ** 3 - 0.75 * (xs - 2.3) + 1.5
    x_max, x_min = 1.3, 3.3
    y_max = 0.25 * (x_max - 2.3) ** 3 - 0.75 * (x_max - 2.3) + 1.5
    y_min = 0.25 * (x_min - 2.3) ** 3 - 0.75 * (x_min - 2.3) + 1.5

    ax.plot(xs, ys, color="#2563eb", lw=2.3)
    for xv, yv, col, lbl in [(x_max, y_max, "#16a34a", "лок. max: $f'(x_0)=0$"),
                             (x_min, y_min, "#be185d", "лок. min: $f'(x_1)=0$")]:
        ax.plot([xv - 0.6, xv + 0.6], [yv, yv], color=col, lw=2.0, ls="--")
        ax.plot(xv, yv, "o", color=col, ms=8, zorder=5)
        dy = 0.22 if xv == x_max else -0.32
        ax.text(xv, yv + dy, lbl, ha="center", fontsize=9.2, color=col, fontweight="bold")

    ax.set_xticks([x_max, x_min])
    ax.set_xticklabels(["$x_0$", "$x_1$"], fontsize=9.8)
    ax.set_title("Теорема Ферма: в точке экстремума гладкой функции касательная горизонтальна",
                 fontsize=10.1, fontweight="bold")
    ax.set_xlim(0.2, 4.4)
    ax.set_ylim(0.2, 2.75)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q42_fermat_trap")
def _q42_fermat_trap() -> bytes:
    """Две ловушки теоремы Ферма: y = x^3 (f'(0)=0, экстремума нет) и y = |x| (экстремум, f'(0) нет)."""
    fig = Figure(figsize=(8.4, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)

    xs = np.linspace(-1.3, 1.3, 200)
    ax1.plot(xs, xs ** 3, color="#dc2626", lw=2.2)
    ax1.plot([-0.65, 0.65], [0, 0], color="#16a34a", lw=1.8, ls="--")
    ax1.plot(0, 0, "o", color="#dc2626", ms=7.5, zorder=5)
    ax1.text(0, 1.15, "$f'(0) = 0$, но экстремума НЕТ!", ha="center", fontsize=9.0, color="#b91c1c", fontweight="bold")
    ax1.set_title("Обратное к Ферма неверно: $y = x^3$", fontsize=9.6, fontweight="bold", color="#b91c1c")
    ax1.set_ylim(-1.7, 1.7)
    ax1.grid(alpha=0.25)

    ax2.plot(xs, np.abs(xs), color="#2563eb", lw=2.2)
    ax2.plot(0, 0, "o", color="#be185d", ms=7.5, zorder=5)
    ax2.text(0, 0.95, "Экстремум есть, но\nпроизводной $f'(0)$ НЕТ!", ha="center", fontsize=9.0, color="#1e3a8a", fontweight="bold")
    ax2.set_title("Экстремум без дифф.: $y = |x|$", fontsize=9.6, fontweight="bold", color="#1e3a8a")
    ax2.set_ylim(-0.25, 1.45)
    ax2.grid(alpha=0.25)

    fig.suptitle("Ловушки теоремы Ферма (№42)", fontsize=10.6, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return _save(fig)


@register("q43_rolle")
def _q43_rolle() -> bytes:
    """Теорема Ролля: f(a) = f(b) => найдётся c ∈ (a, b) с горизонтальной касательной."""
    fig = Figure(figsize=(7.2, 3.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.6, 3.4, 250)
    f = lambda x: -0.55 * (x - 2.0) ** 2 + 2.1
    a, b, c = 0.6, 3.4, 2.0
    fa = f(a)

    ax.axhline(fa, color="#94a3b8", lw=1.3, ls="--")
    ax.plot(xs, f(xs), color="#2563eb", lw=2.3)
    ax.plot([a, b], [fa, fa], "o", color="#1e3a8a", ms=7, zorder=5)
    ax.plot([c - 0.75, c + 0.75], [f(c), f(c)], color="#16a34a", lw=2.0, ls="--")
    ax.plot(c, f(c), "o", color="#16a34a", ms=8, zorder=5)
    ax.plot([c, c], [0.6, f(c)], color="#16a34a", lw=1.1, ls=":")
    ax.text(c, f(c) + 0.18, "$f'(c) = 0$ (касательная $\\parallel Ox$)", ha="center",
            fontsize=9.5, color="#15803d", fontweight="bold")

    ax.set_xticks([a, c, b])
    ax.set_xticklabels(["$a$", "$c$", "$b$"], fontsize=9.8)
    ax.set_yticks([fa])
    ax.set_yticklabels(["$f(a)=f(b)$"], fontsize=9.2)
    ax.set_title("Теорема Ролля: равные значения на концах $\\Rightarrow$ горизонтальная касательная внутри",
                 fontsize=9.9, fontweight="bold")
    ax.set_ylim(0.6, 2.65)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q44_lagrange")
def _q44_lagrange() -> bytes:
    """Теорема Лагранжа: существует точка c ∈ (a, b), где касательная параллельна секущей AB."""
    fig = Figure(figsize=(7.4, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.5, 3.5, 250)
    f = lambda x: -0.35 * (x - 2.4) ** 2 + 0.65 * x + 0.5
    a, b = 0.5, 3.5
    fa, fb = f(a), f(b)
    k = (fb - fa) / (b - a)
    # Для квадратичной функции f'(c) = k ровно в середине c = (a+b)/2!
    c = (a + b) / 2.0
    fc = f(c)

    ax.plot(xs, f(xs), color="#2563eb", lw=2.3, label="$y = f(x)$")
    ax.plot([a, b], [fa, fb], color="#dc2626", lw=1.8, ls="--", label="Секущая $AB$: наклон $\\frac{f(b)-f(a)}{b-a}$")
    xt = np.linspace(c - 0.9, c + 0.9, 50)
    ax.plot(xt, fc + k * (xt - c), color="#16a34a", lw=2.1, label="Касательная в $c$: наклон $f'(c)$")

    ax.plot([a, b], [fa, fb], "o", color="#dc2626", ms=7, zorder=5)
    ax.plot(c, fc, "o", color="#16a34a", ms=8, zorder=5)
    ax.plot([c, c], [-0.4, fc], color="#16a34a", lw=1.1, ls=":")
    ax.text(a - 0.08, fa + 0.16, "$A$", fontsize=9.8, fontweight="bold", color="#b91c1c")
    ax.text(b + 0.05, fb - 0.15, "$B$", fontsize=9.8, fontweight="bold", color="#b91c1c")

    ax.set_xticks([a, c, b])
    ax.set_xticklabels(["$a$", "$c$", "$b$"], fontsize=9.8)
    ax.set_title("Теорема Лагранжа: касательная в точке $c$ параллельна секущей $AB$",
                 fontsize=10.2, fontweight="bold")
    ax.set_xlim(0.25, 3.75)
    ax.set_ylim(fa - 0.45, 3.05)
    ax.legend(loc="lower right", fontsize=8.4, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q47_lhopital")
def _q47_lhopital() -> bytes:
    """Геометрия правила Лопиталя (0/0): при приближении к a кривые сливаются с касательными."""
    fig = Figure(figsize=(8.6, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)

    # f(x) = sin(2(x-1)), g(x) = (x-1) + 0.4(x-1)^2; в a=1: f(1)=g(1)=0, f'(1)=2, g'(1)=1 -> предел 2
    a = 1.0
    f = lambda x: np.sin(2.0 * (x - a))
    g = lambda x: (x - a) + 0.45 * (x - a) ** 2

    # Левая панель: общий вид
    x1 = np.linspace(0.3, 1.85, 250)
    ax1.axhline(0, color="#94a3b8", lw=1.0)
    ax1.plot(x1, f(x1), color="#2563eb", lw=2.1, label="$f(x)$ ($f'(a)=2$)")
    ax1.plot(x1, g(x1), color="#dc2626", lw=2.1, label="$g(x)$ ($g'(a)=1$)")
    ax1.plot(x1, 2.0 * (x1 - a), color="#2563eb", lw=1.1, ls="--", alpha=0.6)
    ax1.plot(x1, 1.0 * (x1 - a), color="#dc2626", lw=1.1, ls="--", alpha=0.6)
    ax1.plot(a, 0, "o", color="#1e293b", ms=6.5, zorder=5)
    ax1.add_patch(FancyBboxPatch((0.85, -0.35), 0.3, 0.7, boxstyle="square,pad=0",
                                 fc="none", ec="#16a34a", lw=1.5, ls=":"))
    ax1.set_xticks([a])
    ax1.set_xticklabels(["$a$"], fontsize=9.8)
    ax1.set_title("Обе кривые проходят через $(a, 0)$", fontsize=9.6, fontweight="bold")
    ax1.set_ylim(-1.2, 1.35)
    ax1.legend(loc="upper left", fontsize=8.2, framealpha=0.92)
    ax1.grid(alpha=0.25)

    # Правая панель: зум около a
    x2 = np.linspace(0.86, 1.14, 200)
    ax2.axhline(0, color="#94a3b8", lw=1.0)
    ax2.plot(x2, f(x2), color="#2563eb", lw=2.3, label="$f(x) \\approx f'(a)(x-a)$")
    ax2.plot(x2, g(x2), color="#dc2626", lw=2.3, label="$g(x) \\approx g'(a)(x-a)$")
    xp = 1.10
    ax2.plot([xp, xp], [0, f(xp)], color="#16a34a", lw=1.6, ls=":")
    ax2.plot(xp, f(xp), "o", color="#2563eb", ms=6)
    ax2.plot(xp, g(xp), "o", color="#dc2626", ms=6)
    ax2.text(1.03, -0.18, "$\\frac{f(x)}{g(x)} \\approx \\frac{f'(a)(x-a)}{g'(a)(x-a)} = \\frac{f'(a)}{g'(a)}$",
             ha="center", fontsize=9.5, color="#15803d", fontweight="bold")
    ax2.set_xticks([a, xp])
    ax2.set_xticklabels(["$a$", "$x$"], fontsize=9.5)
    ax2.set_title("Зум у $a$: кривые = их касательные!", fontsize=9.6, fontweight="bold", color="#15803d")
    ax2.set_ylim(-0.32, 0.32)
    ax2.legend(loc="upper left", fontsize=8.0, framealpha=0.92)
    ax2.grid(alpha=0.25)

    fig.suptitle("Геометрия правила Лопиталя (0/0): отношение функций $\\to$ отношение наклонов касательных",
                 fontsize=10.2, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return _save(fig)


# --- Раздел 5: Формула Тейлора ----------------------------------------------

@register("s5_overview")
def _s5_overview() -> bytes:
    fig = Figure(figsize=(8.0, 4.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.9)
    ax.axis("off")

    ax.text(5, 5.55, "Раздел 5: Формула Тейлора — схема остатков (№48–52)",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#1a2233")

    _box(ax, 1.5, 4.0, 7.0, 1.05,
         "№48. Общая теорема об остатке $R_n(x) = f(x) - T_n(x)$\n"
         "Доказательство: теорема Коши для $\\psi(t)$ и произвольной $\\varphi(t)$",
         fc="#eef4ff", ec="#3b6fd4", fontsize=9.3)

    _box(ax, 0.3, 2.1, 2.9, 1.25,
         "№49. Лагранж\n$\\varphi(t) = (x-t)^{n+1}$\nОценка погрешности\nна отрезке",
         fc="#eefaf0", ec="#2e8b57", fontsize=8.9)
    _box(ax, 3.55, 2.1, 2.9, 1.25,
         "№50. Коши\n$\\varphi(t) = x - t$\nМножитель $(1-\\theta)^n$\nдля рядов/оценок",
         fc="#fff6e8", ec="#d97706", fontsize=8.9)
    _box(ax, 6.8, 2.1, 2.9, 1.25,
         "№51. Пеано\n$R_n(x) = o((x-x_0)^n)$\nЛокально ($x \\to x_0$):\nпределы и экстремумы",
         fc="#fdf2f8", ec="#be185d", fontsize=8.9)

    for tx in (1.75, 5.0, 8.25):
        ax.annotate("", xy=(tx, 3.38), xytext=(5.0, 3.98),
                    arrowprops=dict(arrowstyle="->", lw=1.4, color="#3b6fd4"))

    _box(ax, 0.3, 0.3, 9.4, 1.25,
         "№52. Пять базовых разложений при $x \\to 0$: $e^x$, $\\sin x$, $\\cos x$, $\\ln(1+x)$, $(1+x)^\\mu$.\n"
         "Частая ошибка: в $\\ln(1+x) = x - x^2/2 + x^3/3 - \\dots$ в знаменателе НЕТ факториала!",
         fc="#f8fafc", ec="#64748b", fontsize=9.0)
    return _save(fig)


@register("q52_taylor_sin")
def _q52_taylor_sin() -> bytes:
    """Приближение sin(x) многочленами Тейлора T_1, T_3, T_5."""
    fig = Figure(figsize=(7.6, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(-3.6, 3.6, 400)
    ax.plot(xs, np.sin(xs), color="#1e293b", lw=2.6, label="$y = \\sin x$")
    ax.plot(xs, xs, color="#94a3b8", lw=1.4, ls=":", label="$T_1(x) = x$")
    ax.plot(xs, xs - xs ** 3 / 6.0, color="#2563eb", lw=1.7, ls="--", label="$T_3(x) = x - x^3/3!$")
    ax.plot(xs, xs - xs ** 3 / 6.0 + xs ** 5 / 120.0, color="#16a34a", lw=1.9,
            label="$T_5(x) = x - x^3/3! + x^5/5!$")

    ax.axhline(0, color="#cbd5e1", lw=1.0)
    ax.axvline(0, color="#cbd5e1", lw=1.0)
    ax.set_xlim(-3.5, 3.5)
    ax.set_ylim(-2.1, 2.1)
    ax.set_xlabel("$x$", fontsize=9.5)
    ax.set_title("Разложение $\\sin x$ по Тейлору: с ростом степени приближение всё шире",
                 fontsize=10.2, fontweight="bold")
    ax.legend(loc="upper left", fontsize=8.4, framealpha=0.93)
    ax.grid(alpha=0.25)
    return _save(fig)


# --- Раздел 6: Исследование функций -----------------------------------------

@register("s6_overview")
def _s6_overview() -> bytes:
    fig = Figure(figsize=(8.0, 4.7), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.0)
    ax.axis("off")

    ax.text(5, 5.65, "Раздел 6: Исследование функций — карта критериев (№53–66)",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#1a2233")

    _box(ax, 0.3, 4.05, 4.4, 1.15,
         "№53–57. Первая производная $f'$\nМонотонность ($f' \\geq 0$)\nЭкстремум: 1-е (знак $f'$), 2-е ($f''$), 3-е ($f^{(n)}$)",
         fc="#eef4ff", ec="#3b6fd4", fontsize=8.9)
    _box(ax, 5.2, 4.05, 4.5, 1.15,
         "№58–64. Вторая производная $f''$\nВыпуклость ($f'$ растёт / $f'' \\geq 0$)\nПерегиб: 1-е (знак $f''$), 2-е ($f'''$), 3-е ($f^{(n)}$)",
         fc="#eefaf0", ec="#2e8b57", fontsize=8.9)
    _box(ax, 0.3, 2.25, 4.4, 1.15,
         "№65. Глобальный минимум выпуклой\nВыпуклая + дифф. + $f'(x_0) = 0$\n$\\Rightarrow x_0$ — глобальный минимум на $(a,b)$",
         fc="#fff6e8", ec="#d97706", fontsize=8.9)
    _box(ax, 5.2, 2.25, 4.5, 1.15,
         "№66. Асимптоты графика\nВертикальные ($f \\to \\infty$)\nНаклонные: $\\alpha = \\lim f(x)/x$, $\\beta = \\lim(f-\\alpha x)$",
         fc="#fdf2f8", ec="#be185d", fontsize=8.9)

    _box(ax, 0.3, 0.3, 9.4, 1.35,
         "Запомнить по чётности $n$ в 3-м достаточном условии (через формулу Тейлора):\n"
         "• Экстремум (№57): есть при ЧЁТНОМ $n$ (минимум если $f^{(n)} > 0$); при нечётном — нет.\n"
         "• Перегиб (№64): есть при НЕЧЁТНОМ $n$; при чётном ($x^4$) — нет!",
         fc="#f8fafc", ec="#64748b", fontsize=8.9)
    return _save(fig)


@register("q53_mono_trap")
def _q53_mono_trap() -> bytes:
    """Строгая vs нестрогая монотонность: f'(0)=0 в одной точке (x^3) vs на целом интервале."""
    fig = Figure(figsize=(8.4, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)

    xs = np.linspace(-1.4, 1.4, 300)
    # Левая панель: x^3 — строго возрастает!
    ax1.plot(xs, xs ** 3, color="#16a34a", lw=2.2)
    ax1.plot(0, 0, "o", color="#16a34a", ms=7)
    ax1.text(0, 1.35, "$f'(0) = 0$ лишь в ОДНОЙ точке\n$\\Rightarrow$ строго возрастает!",
             ha="center", fontsize=8.8, color="#15803d", fontweight="bold")
    ax1.set_title("Строго возрастает: $y = x^3$", fontsize=9.6, fontweight="bold", color="#15803d")
    ax1.set_ylim(-2.1, 2.1)
    ax1.grid(alpha=0.25)

    # Правая панель: плоская полка на [-0.5, 0.5]
    ys = np.where(xs < -0.5, (xs + 0.5) ** 3, np.where(xs > 0.5, (xs - 0.5) ** 3, 0.0))
    ax2.plot(xs, ys, color="#dc2626", lw=2.2)
    ax2.axvspan(-0.5, 0.5, color="#fee2e2", alpha=0.65)
    ax2.text(0, 0.55, "$f' \\equiv 0$ на $[-0{,}5; 0{,}5]$\n$\\Rightarrow$ НЕ строго возрастает!",
             ha="center", fontsize=8.8, color="#b91c1c", fontweight="bold")
    ax2.set_title("НЕ строго возрастает (полка)", fontsize=9.6, fontweight="bold", color="#b91c1c")
    ax2.set_ylim(-0.95, 0.95)
    ax2.grid(alpha=0.25)

    fig.suptitle("Критерий строгой монотонности (№53): важно, чтобы $f'$ ≢ $0$ на интервалах",
                 fontsize=10.3, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return _save(fig)


@register("q58_convex")
def _q58_convex() -> bytes:
    """Геометрия выпуклой функции: дуга лежит не выше секущей A_0 A_1."""
    fig = Figure(figsize=(7.4, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(0.3, 3.2, 250)
    f = lambda x: 0.4 * (x - 0.5) ** 2 + 0.3
    x0, x1 = 0.7, 2.8
    tau = 0.55
    xt = x0 + tau * (x1 - x0)
    yt = f(x0) + tau * (f(x1) - f(x0))

    ax.plot(xs, f(xs), color="#2563eb", lw=2.3, label="$y = f(x)$ (выпуклая)")
    ax.plot([x0, x1], [f(x0), f(x1)], color="#dc2626", lw=1.8, ls="--", label="Секущая $A_0 A_1$")
    ax.plot([x0, x1], [f(x0), f(x1)], "o", color="#dc2626", ms=7, zorder=5)
    ax.plot([xt, xt], [f(xt), yt], color="#16a34a", lw=2.0)
    ax.plot(xt, f(xt), "o", color="#2563eb", ms=7, zorder=5)
    ax.plot(xt, yt, "o", color="#dc2626", ms=6.5, zorder=5)
    ax.annotate("$f(x_\\tau) \\leq y_\\tau$", xy=(xt, (f(xt) + yt) / 2), xytext=(xt + 0.42, (f(xt) + yt) / 2 - 0.25),
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#16a34a"),
                fontsize=9.8, color="#15803d", fontweight="bold")
    ax.text(x0 - 0.14, f(x0) + 0.18, "$A_0$", fontsize=9.5, fontweight="bold", color="#b91c1c")
    ax.text(x1 + 0.05, f(x1) - 0.15, "$A_1$", fontsize=9.5, fontweight="bold", color="#b91c1c")

    ax.set_xticks([x0, xt, x1])
    ax.set_xticklabels(["$x_0$", "$x_\\tau$", "$x_1$"], fontsize=9.5)
    ax.set_title("Выпуклая функция: дуга графика лежит не выше любой секущей $A_0 A_1$",
                 fontsize=10.2, fontweight="bold")
    ax.set_xlim(0.3, 3.25)
    ax.set_ylim(0.05, 3.15)
    ax.legend(loc="upper left", fontsize=8.5, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q61_inflection")
def _q61_inflection() -> bytes:
    """Точка перегиба (смена знака f'' у x^3) vs ложная точка спрямления (x^4)."""
    fig = Figure(figsize=(8.4, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)

    xs = np.linspace(-1.3, 1.3, 250)
    # x^3: перегиб
    ax1.plot(xs[xs <= 0], xs[xs <= 0] ** 3, color="#dc2626", lw=2.3, label="$f'' < 0$ (вогнута)")
    ax1.plot(xs[xs >= 0], xs[xs >= 0] ** 3, color="#16a34a", lw=2.3, label="$f'' > 0$ (выпукла)")
    ax1.plot(0, 0, "o", color="#1e293b", ms=7.5, zorder=5)
    ax1.set_title("Перегиб в $0$: $y = x^3$ ($f''$ меняет знак)", fontsize=9.5, fontweight="bold", color="#15803d")
    ax1.legend(loc="upper left", fontsize=8.2, framealpha=0.92)
    ax1.grid(alpha=0.25)

    # x^4: f''(0) = 0, но перегиба нет
    ax2.plot(xs, xs ** 4, color="#2563eb", lw=2.3)
    ax2.plot(0, 0, "o", color="#dc2626", ms=7.5, zorder=5)
    ax2.text(0, 1.45, "$f''(0) = 0$, но $f''(x) = 12x^2 \\geq 0$\nвезде $\\Rightarrow$ перегиба НЕТ!",
             ha="center", fontsize=8.8, color="#b91c1c", fontweight="bold")
    ax2.set_title("Ловушка: $y = x^4$ ($f''(0)=0$, но без перегиба)", fontsize=9.5, fontweight="bold", color="#b91c1c")
    ax2.set_ylim(-0.2, 2.3)
    ax2.grid(alpha=0.25)

    fig.suptitle("Точка перегиба: $f''(x_0) = 0$ необходимо, но НЕ достаточно (№61)",
                 fontsize=10.3, fontweight="bold", y=0.99)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    return _save(fig)


@register("q65_global_convex")
def _q65_global_convex() -> bytes:
    """Глобальный минимум выпуклой функции: единственная стационарная точка = глобальный min."""
    fig = Figure(figsize=(7.2, 3.4), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xs = np.linspace(-1.6, 2.6, 250)
    f = lambda x: 0.65 * (x - 0.5) ** 2 + 0.5
    x0 = 0.5

    ax.axvspan(-1.6, x0, color="#fee2e2", alpha=0.35, label="$f'(x) \\leq 0$ (убывает)")
    ax.axvspan(x0, 2.6, color="#dcfce7", alpha=0.4, label="$f'(x) \\geq 0$ (возрастает)")
    ax.plot(xs, f(xs), color="#2563eb", lw=2.4)
    ax.plot([x0 - 0.7, x0 + 0.7], [f(x0), f(x0)], color="#16a34a", lw=2.0, ls="--")
    ax.plot(x0, f(x0), "o", color="#be185d", ms=8.5, zorder=5)
    ax.annotate("Глобальный минимум $x_0$\n($f'(x_0)=0$)", xy=(x0, f(x0)), xytext=(x0 + 0.55, 1.3),
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#be185d"),
                fontsize=9.2, color="#be185d", fontweight="bold")
    ax.set_xticks([x0])
    ax.set_xticklabels(["$x_0$"], fontsize=9.8)
    ax.set_title("Выпуклая дифф. функция: $f'$ растёт $\\Rightarrow$ стационарная точка = глобальный $\\min$",
                 fontsize=9.9, fontweight="bold")
    ax.set_xlim(-1.6, 2.6)
    ax.set_ylim(0.15, 3.4)
    ax.legend(loc="upper left", fontsize=8.4, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q66_asymptotes")
def _q66_asymptotes() -> bytes:
    """Вертикальная (x = 1) и наклонная (y = 0.5x + 0.5) асимптоты для f(x) = 0.5x + 0.5 + 1/(x - 1)."""
    fig = Figure(figsize=(7.4, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    xl = np.linspace(-2.5, 0.72, 200)
    xr = np.linspace(1.28, 5.5, 200)
    f = lambda x: 0.5 * x + 0.5 + 0.8 / (x - 1.0)
    xa = np.linspace(-2.5, 5.5, 200)

    ax.plot(xl, f(xl), color="#2563eb", lw=2.2, label="$y = f(x)$")
    ax.plot(xr, f(xr), color="#2563eb", lw=2.2)
    ax.axvline(1.0, color="#dc2626", lw=1.6, ls="--", label="Вертикальная: $x = x_0$")
    ax.plot(xa, 0.5 * xa + 0.5, color="#16a34a", lw=1.7, ls="--", label="Наклонная: $y = \\alpha x + \\beta$")

    ax.annotate("$f(x) - (\\alpha x + \\beta) \\to 0$", xy=(4.4, f(4.4)), xytext=(2.6, 4.1),
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#16a34a"),
                fontsize=9.2, color="#15803d", fontweight="bold")
    ax.set_xlim(-2.5, 5.5)
    ax.set_ylim(-3.5, 5.0)
    ax.set_title("Асимптоты: вертикальная ($f \\to \\infty$) и наклонная ($\\alpha = \\lim f/x,\\; \\beta = \\lim(f-\\alpha x)$)",
                 fontsize=9.8, fontweight="bold")
    ax.legend(loc="lower right", fontsize=8.4, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


# --- Раздел 7: Неопределённый интеграл --------------------------------------

@register("s7_overview")
def _s7_overview() -> bytes:
    fig = Figure(figsize=(8.0, 4.7), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.0)
    ax.axis("off")

    ax.text(5, 5.65, "Раздел 7: Неопределённый интеграл — карта методов (№67–75)",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#1a2233")

    _box(ax, 0.3, 4.05, 4.4, 1.15,
         "№67–69. База\nПервообразная $F(x) + C$,\nзамена переменной, по частям ($uv - \\int v\\,du$)",
         fc="#eef4ff", ec="#3b6fd4", fontsize=8.9)
    _box(ax, 5.2, 4.05, 4.5, 1.15,
         "№70–72. Рациональные функции\nЦелая часть + простейшие дроби\nРезультат ВСЕГДА элементарен!",
         fc="#eefaf0", ec="#2e8b57", fontsize=8.9)
    _box(ax, 0.3, 2.25, 4.4, 1.15,
         "№73–74. Иррациональности\nЭйлер ($\\sqrt{ax^2+bx+c}$)\nЧебышёв ($x^m(a+bx^n)^p$: ровно 3 случая)",
         fc="#fff6e8", ec="#d97706", fontsize=8.9)
    _box(ax, 5.2, 2.25, 4.5, 1.15,
         "№75. Тригонометрия $R(\\cos x, \\sin x)$\nУниверсальная: $t = \\mathrm{tg}(x/2)$\nЧастные: $t = \\cos x,\\; \\sin x,\\; \\mathrm{tg}\\,x$",
         fc="#fdf2f8", ec="#be185d", fontsize=8.9)

    _box(ax, 0.3, 0.3, 9.4, 1.35,
         "Все замены (Эйлер, Чебышёв, $t = \\mathrm{tg}(x/2)$) преследуют одну цель — свести интеграл к\n"
         "рациональной функции (№72). Но помни: существуют неберущиеся интегралы ($\\int e^{-x^2}dx$, $\\int \\frac{\\sin x}{x}dx$).",
         fc="#f8fafc", ec="#64748b", fontsize=8.9)
    return _save(fig)


# --- Раздел 8: Определённый интеграл Римана ---------------------------------

@register("s8_overview")
def _s8_overview() -> bytes:
    fig = Figure(figsize=(8.0, 4.8), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6.2)
    ax.axis("off")

    ax.text(5, 5.85, "Раздел 8: Интеграл Римана — от сумм до Ньютона–Лейбница (№76–90)",
            ha="center", va="center", fontsize=11.6, fontweight="bold", color="#1a2233")

    _box(ax, 0.3, 4.15, 4.4, 1.15,
         "№76–80. Определение и Коши\nИнтегральная сумма $\\sigma$, огр. необходима,\nКоши + Кантор $\\Rightarrow C[a,b]$ интегрируемы",
         fc="#eef4ff", ec="#3b6fd4", fontsize=8.9)
    _box(ax, 5.2, 4.15, 4.5, 1.15,
         "№87–90. Дарбу и классы\nКолебание $\\Omega = \\sum \\omega_k \\Delta x_k \\leq \\varepsilon$\nИнтегрируемы: $C[a,b]$, монотонные, кон. разр.",
         fc="#eefaf0", ec="#2e8b57", fontsize=8.9)
    _box(ax, 0.3, 2.25, 4.4, 1.2,
         "№81–83. Свойства и Барроу\nЛинейность, монотонность, аддитивность,\nсреднее $\\to$ Барроу: $(\\int_a^x f\\,dt)' = f(x)$",
         fc="#fff6e8", ec="#d97706", fontsize=8.9)
    _box(ax, 5.2, 2.25, 4.5, 1.2,
         "№84–86. Формула Ньютона–Лейбница\n$\\int_a^b f(x)\\,dx = F(b) - F(a)$\nЗамена переменной и по частям на $[a, b]$",
         fc="#fdf2f8", ec="#be185d", fontsize=8.9)

    ax.annotate("", xy=(5.15, 2.85), xytext=(4.75, 2.85),
                arrowprops=dict(arrowstyle="->", lw=1.7, color="#be185d"))

    _box(ax, 0.3, 0.3, 9.4, 1.35,
         "Связь критериев: Коши (№79) $\\Leftrightarrow$ Дарбу (№88–89).\n"
         "Главный мост анализа: Теорема о среднем (№82) $\\to$ Барроу (№83) $\\to$ Ньютон–Лейбниц (№84)!",
         fc="#f8fafc", ec="#64748b", fontsize=9.0)
    return _save(fig)


@register("q76_riemann_sum")
def _q76_riemann_sum() -> bytes:
    """Интегральная сумма Римана: прямоугольники высотой f(ξ_k) на [x_{k-1}, x_k]."""
    fig = Figure(figsize=(7.4, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    f = lambda x: 0.35 * np.sin(1.4 * x) + 0.25 * x + 0.7
    xs = np.linspace(0.5, 4.5, 250)
    ax.plot(xs, f(xs), color="#1e293b", lw=2.3, label="$y = f(x)$")

    pts = np.linspace(0.5, 4.5, 7)
    xis = pts[:-1] + np.array([0.4, 0.65, 0.3, 0.55, 0.7, 0.35]) * (pts[1] - pts[0])
    for i in range(len(pts) - 1):
        w = pts[i + 1] - pts[i]
        h = f(xis[i])
        ax.add_patch(FancyBboxPatch((pts[i], 0), w, h, boxstyle="square,pad=0",
                                    fc="#dbeafe", ec="#2563eb", lw=1.2, alpha=0.65))
        ax.plot(xis[i], h, "o", color="#dc2626", ms=5.5, zorder=5)
        ax.plot([xis[i], xis[i]], [0, h], color="#dc2626", lw=0.9, ls=":")

    ax.set_xticks([pts[0], pts[2], xis[2], pts[3], pts[-1]])
    ax.set_xticklabels(["$a=x_0$", "$x_{k-1}$", "$\\xi_k$", "$x_k$", "$b=x_n$"], fontsize=9.2)
    ax.set_title("Интегральная сумма Римана: $\\sigma = \\sum f(\\xi_k)\\Delta x_k \\to \\int_a^b f(x)\\,dx$",
                 fontsize=10.2, fontweight="bold")
    ax.set_xlim(0.25, 4.75)
    ax.set_ylim(0.0, 2.55)
    ax.legend(loc="upper left", fontsize=8.6, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q82_mean_val_int")
def _q82_mean_val_int() -> bytes:
    """Теорема о среднем: площадь под графиком равна площади прямоугольника f(c)(b - a)."""
    fig = Figure(figsize=(7.4, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    f = lambda x: 0.45 * np.sin(1.2 * x) + 0.2 * x + 0.9
    a, b = 0.5, 4.0
    xs = np.linspace(a, b, 300)
    ys = f(xs)
    avg = float(np.trapezoid(ys, xs) / (b - a))
    # Находим точку c на [a, b], где f(c) == avg
    idx = int(np.argmin(np.abs(ys - avg)))
    c = float(xs[idx])

    ax.fill_between(xs, 0, ys, color="#dbeafe", alpha=0.55, label="Площадь $\\int_a^b f(x)\\,dx$")
    ax.add_patch(FancyBboxPatch((a, 0), b - a, avg, boxstyle="square,pad=0",
                                fc="none", ec="#16a34a", lw=2.2, ls="--",
                                label="Прямоугольник $f(c)(b - a)$"))
    ax.plot(xs, ys, color="#2563eb", lw=2.3)
    ax.plot(c, avg, "o", color="#dc2626", ms=8, zorder=5)
    ax.plot([c, c], [0, avg], color="#dc2626", lw=1.2, ls=":")
    ax.set_xticks([a, c, b])
    ax.set_xticklabels(["$a$", "$c$", "$b$"], fontsize=9.8)
    ax.set_yticks([avg])
    ax.set_yticklabels(["$f(c)$"], fontsize=9.5)
    ax.set_title("Теорема о среднем: $\\int_a^b f(x)\\,dx = f(c)(b - a)$ — равновеликий прямоугольник",
                 fontsize=10.0, fontweight="bold")
    ax.set_xlim(0.2, 4.3)
    ax.set_ylim(0.0, 2.55)
    ax.legend(loc="upper left", fontsize=8.5, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q88_darboux")
def _q88_darboux() -> bytes:
    """Условие Дарбу: интегральное колебание Ω = Σ ω_k Δx_k — суммарная площадь «шапочек»."""
    fig = Figure(figsize=(7.4, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    f = lambda x: 0.35 * (x - 0.3) ** 1.4 + 0.5
    xs = np.linspace(0.5, 4.5, 300)
    ax.plot(xs, f(xs), color="#1e293b", lw=2.2, label="$y = f(x)$")

    pts = np.linspace(0.5, 4.5, 7)
    for i in range(len(pts) - 1):
        sub = np.linspace(pts[i], pts[i + 1], 40)
        lo, hi = float(np.min(f(sub))), float(np.max(f(sub)))
        w = pts[i + 1] - pts[i]
        # нижний прямоугольник
        ax.add_patch(FancyBboxPatch((pts[i], 0), w, lo, boxstyle="square,pad=0",
                                    fc="#eef4ff", ec="#94a3b8", lw=0.9, alpha=0.7))
        # «шапочка» колебания ω_k * Δx_k
        ax.add_patch(FancyBboxPatch((pts[i], lo), w, hi - lo, boxstyle="square,pad=0",
                                    fc="#fecdd3", ec="#be185d", lw=1.3, alpha=0.75,
                                    label="$\\Omega = \\sum \\omega_k\\Delta x_k$" if i == 0 else None))

    ax.set_xticks([pts[0], pts[-1]])
    ax.set_xticklabels(["$a$", "$b$"], fontsize=9.8)
    ax.set_title("Критерий Дарбу: интегрируема $\\Leftrightarrow$ площадь розовых «шапочек» $\\Omega \\leq \\varepsilon$",
                 fontsize=9.9, fontweight="bold")
    ax.set_xlim(0.25, 4.75)
    ax.set_ylim(0.0, 3.5)
    ax.legend(loc="upper left", fontsize=8.8, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


# --- Раздел 9: Приложения интеграла, Валлис и Стирлинг ----------------------

@register("s9_overview")
def _s9_overview() -> bytes:
    fig = Figure(figsize=(8.0, 4.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5.9)
    ax.axis("off")

    ax.text(5, 5.55, "Раздел 9: Приложения интеграла, Валлис и Стирлинг (№91–95)",
            ha="center", va="center", fontsize=11.8, fontweight="bold", color="#1a2233")

    _box(ax, 0.3, 3.9, 4.4, 1.15,
         "№91–92. Мера Жордана и площади\nКвадрируемость: $s_* = s^*$\nТрапеция $\\int f\\,dx$, сектор $\\frac{1}{2}\\int r^2(\\varphi)\\,d\\varphi$",
         fc="#eef4ff", ec="#3b6fd4", fontsize=8.9)
    _box(ax, 5.2, 3.9, 4.5, 1.15,
         "№93. Длина гладкой кривой\n$\\sup\\{\\text{дл. ломаной}\\} = \\int_a^b \\sqrt{(x')^2+(y')^2}\\,dt$\nОпора: Лагранж + колебание $W \\to 0$",
         fc="#eefaf0", ec="#2e8b57", fontsize=8.9)
    _box(ax, 0.3, 2.05, 4.4, 1.2,
         "№94. Формула Валлиса\n$\\lim \\frac{(m!)^2 2^{2m}}{(2m)!\\sqrt{m}} = \\sqrt{\\pi}$\nИз $I_n = \\int_0^{\\pi/2} \\sin^n x\\,dx$",
         fc="#fff6e8", ec="#d97706", fontsize=9.0)
    _box(ax, 5.2, 2.05, 4.5, 1.2,
         "№95. Формула Стирлинга\n$n! \\sim \\sqrt{2\\pi n}\\,(n/e)^n$\nПлощадь под $1/x$ + константа из Валлиса",
         fc="#fdf2f8", ec="#be185d", fontsize=9.0)

    ax.annotate("", xy=(5.15, 2.65), xytext=(4.75, 2.65),
                arrowprops=dict(arrowstyle="->", lw=1.7, color="#be185d"))

    _box(ax, 0.3, 0.3, 9.4, 1.2,
         "Внимательно к коэффициентам в тесте:\n"
         "• Сектор: $\\frac{1}{2}\\int r^2(\\varphi)\\,d\\varphi$ (не забудь $1/2$ и квадрат!)   • Валлис: $\\sqrt{\\pi}$   • Стирлинг: $\\sqrt{2\\pi n}\\,(n/e)^n$",
         fc="#f8fafc", ec="#64748b", fontsize=9.0)
    return _save(fig)


@register("q92_sector")
def _q92_sector() -> bytes:
    """Криволинейный сектор в полярных координатах: S = (1/2) ∫ r^2(φ) dφ."""
    fig = Figure(figsize=(6.8, 4.2), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    a, b = 0.25, 1.25
    phis = np.linspace(a, b, 200)
    r = 1.15 + 0.35 * np.sin(2.2 * phis)
    xs, ys = r * np.cos(phis), r * np.sin(phis)

    ax.fill(np.r_[0, xs, 0], np.r_[0, ys, 0], color="#dbeafe", alpha=0.65)
    ax.plot(xs, ys, color="#2563eb", lw=2.3, label="$r = r(\\varphi)$")
    ax.plot([0, xs[0]], [0, ys[0]], color="#1e293b", lw=1.5)
    ax.plot([0, xs[-1]], [0, ys[-1]], color="#1e293b", lw=1.5)
    ax.plot([0, 1.7], [0, 0], color="#94a3b8", lw=1.1, ls="--")

    # Один элементарный круговой сектор dφ
    p1, p2 = 0.68, 0.84
    r_mid = 1.15 + 0.35 * np.sin(2.2 * (p1 + p2) / 2)
    ps = np.linspace(p1, p2, 30)
    ax.fill(np.r_[0, r_mid * np.cos(ps), 0], np.r_[0, r_mid * np.sin(ps), 0],
            color="#bbf7d0", ec="#16a34a", lw=1.4, alpha=0.8, label="$dS \\approx \\frac{1}{2} r^2(\\varphi)\\,d\\varphi$")

    ax.text(0.45, 0.05, "$\\alpha$", fontsize=10, fontweight="bold")
    ax.text(0.22, 0.45, "$\\beta$", fontsize=10, fontweight="bold")
    ax.text(-0.08, -0.08, "$O$", fontsize=10, fontweight="bold")
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlim(-0.15, 1.75)
    ax.set_ylim(-0.15, 1.55)
    ax.set_title("Площадь криволинейного сектора: $S = \\frac{1}{2}\\int_\\alpha^\\beta r^2(\\varphi)\\,d\\varphi$",
                 fontsize=10.3, fontweight="bold")
    ax.legend(loc="upper right", fontsize=8.6, framealpha=0.92)
    ax.axis("off")
    return _save(fig)


@register("q93_arc_length")
def _q93_arc_length() -> bytes:
    """Длина кривой: вписанная ломаная M_0 M_1 ... M_n приближает гладкую кривую."""
    fig = Figure(figsize=(7.4, 3.5), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ts = np.linspace(0, 3.2, 300)
    fx = lambda t: t
    fy = lambda t: 0.7 * np.sin(1.7 * t) + 0.35 * t + 0.5
    ax.plot(fx(ts), fy(ts), color="#2563eb", lw=2.4, label="Гладкая кривая $(x(t), y(t))$")

    tk = np.linspace(0, 3.2, 6)
    ax.plot(fx(tk), fy(tk), "o--", color="#dc2626", lw=1.7, ms=6.5, label="Вписанная ломаная $L = M_0\\dots M_n$")
    for i, t in enumerate(tk):
        dy = 0.16 if i % 2 == 1 else -0.22
        ax.text(fx(t), fy(t) + dy, f"$M_{i}$", ha="center", fontsize=9.2, color="#b91c1c", fontweight="bold")

    ax.set_title("Длина кривой: $\\sup\\{\\text{дл. } L\\} = \\int_a^b \\sqrt{(x'(t))^2 + (y'(t))^2}\\,dt$",
                 fontsize=10.2, fontweight="bold")
    ax.set_xlim(-0.2, 3.45)
    ax.set_ylim(-0.3, 2.55)
    ax.legend(loc="upper left", fontsize=8.6, framealpha=0.92)
    ax.grid(alpha=0.25)
    return _save(fig)


@register("q95_stirling_hyp")
def _q95_stirling_hyp() -> bytes:
    """Геометрия леммы Стирлинга (Рис. 64 Левакова): площадь под 1/x на [n, n+1] между двумя трапециями."""
    fig = Figure(figsize=(7.4, 3.6), dpi=DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    n = 1.0
    xs = np.linspace(n, n + 1, 200)
    ys = 1.0 / xs
    mid = n + 0.5
    ymid = 1.0 / mid
    slope = -1.0 / (mid ** 2)
    # Касательная в середине n + 0.5
    ytan = ymid + slope * (xs - mid)

    ax.fill_between(xs, 0, ys, color="#dbeafe", alpha=0.55, label="$S = \\int_n^{n+1} \\frac{dx}{x} = \\ln(1+1/n)$")
    ax.plot(xs, ys, color="#2563eb", lw=2.4, label="$y = 1/x$")
    # Внешняя трапеция по хорде (n, 1/n) -- (n+1, 1/(n+1))
    ax.plot([n, n + 1], [1.0 / n, 1.0 / (n + 1)], color="#dc2626", lw=1.8, ls="--",
            label="Хорда: $S_{\\text{внеш}} = \\frac{1}{2}(\\frac{1}{n} + \\frac{1}{n+1})$")
    # Внутренняя трапеция по касательной в n + 1/2
    ax.plot(xs, ytan, color="#16a34a", lw=1.8, ls="-.",
            label="Касательная: $S_{\\text{внутр}} = \\frac{1}{n + 1/2}$")
    ax.plot(mid, ymid, "o", color="#16a34a", ms=7, zorder=5)

    ax.set_xticks([n, mid, n + 1])
    ax.set_xticklabels(["$n$", "$n + 0{,}5$", "$n + 1$"], fontsize=9.8)
    ax.set_title("Ключевая оценка в формуле Стирлинга: $\\frac{1}{n+1/2} < \\ln(1+\\frac{1}{n}) < \\frac{1}{2}(\\frac{1}{n}+\\frac{1}{n+1})$",
                 fontsize=9.6, fontweight="bold")
    ax.set_xlim(0.92, 2.08)
    ax.set_ylim(0.0, 1.15)
    ax.legend(loc="lower left", fontsize=8.3, framealpha=0.93)
    ax.grid(alpha=0.25)
    return _save(fig)


# --- Типографская LaTeX-карточка выжимки вопроса -----------------------------

CARD_DPI = 175
CARD_W_IN = 7.4               # ~1295 px при DPI=175 — идеально читается на телефоне
_MATH_TOKEN = re.compile(r"[^\s$]*\$[^$]+\$[^\s$]*|\S+")
_BIG_CMD = re.compile(r"\\(frac|sum|int|lim|sqrt|Leftrightarrow)")
_CYR = re.compile(r"[А-Яа-яЁё]")


def _is_big_math_token(tok: str) -> bool:
    """Крупная/ключевая формула, которую лучше выносить на отдельную строку по центру."""
    if "$" not in tok:
        return False
    return bool(_BIG_CMD.search(tok)) and len(tok) >= 24


def _is_pure_math_line(line: str) -> bool:
    """Строка состоит только из формулы (не одиночный символ) — выравниваем по центру."""
    return "$" in line and len(line) >= 10 and not _CYR.search(line)


def _wrap_mathtext(text: str, max_chars: int = 62) -> list[tuple[str, bool]]:
    """Перенос строк без разрыва $...$; крупные формулы выносятся отдельной строкой по центру."""
    out: list[tuple[str, bool]] = []
    for para in text.strip().splitlines():
        para = para.strip()
        if not para:
            continue
        tokens = _MATH_TOKEN.findall(para)
        cur: list[str] = []
        cur_len = 0
        for tok in tokens:
            if _is_big_math_token(tok):
                if cur:
                    line = " ".join(cur)
                    out.append((line, _is_pure_math_line(line)))
                    cur, cur_len = [], 0
                out.append((tok, True))
                continue
            vis_len = max(2, int(len(tok) * 0.55)) if "$" in tok else len(tok)
            if cur and cur_len + 1 + vis_len > max_chars:
                line = " ".join(cur)
                out.append((line, _is_pure_math_line(line)))
                cur = [tok]
                cur_len = vis_len
            else:
                cur.append(tok)
                cur_len += (1 if cur_len else 0) + vis_len
        if cur:
            line = " ".join(cur)
            out.append((line, _is_pure_math_line(line)))
    return out


def _render_card_body(no: int, title: str, sec_title: str, in_test: bool,
                      summary: str, proof_idea: tuple[str, ...]) -> bytes:
    """Собрать типографскую PNG-карточку с LaTeX-формулами (Computer Modern)."""
    title_lines = [l for l, _ in _wrap_mathtext(f"№{no}. {title}", max_chars=46)]
    sum_lines = _wrap_mathtext(summary, max_chars=64)
    proof_blocks: list[list[tuple[str, bool]]] = [
        _wrap_mathtext(f"{i}. {step}", max_chars=62) for i, step in enumerate(proof_idea, 1)
    ]

    def _line_h(s: str, base: float, centered: bool = False) -> float:
        if r"\sum" in s or r"\int" in s or r"\lim" in s:
            h = base * 1.95
        elif r"\frac" in s:
            h = base * 1.58
        else:
            h = base
        return h + (0.09 if centered else 0.0)

    h_in = 0.55 + sum(_line_h(l, 0.29) for l in title_lines) + 0.30
    h_in += 0.28 + sum(_line_h(l, 0.24, c) for l, c in sum_lines) + 0.22
    if proof_blocks:
        h_in += 0.36
        for blk in proof_blocks:
            h_in += sum(_line_h(l, 0.235, c) for l, c in blk) + 0.10
    h_in = max(2.2, h_in + 0.22)

    fig = Figure(figsize=(CARD_W_IN, h_in), dpi=CARD_DPI)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, CARD_W_IN)
    ax.set_ylim(0, h_in)
    ax.axis("off")

    ax.add_patch(FancyBboxPatch((0.22, h_in - 0.16), CARD_W_IN - 0.44, 0.08,
                                boxstyle="round,pad=0,rounding_size=0.04",
                                facecolor="#2563eb", edgecolor="none"))
    y = h_in - 0.34
    sub = sec_title + ("   •   Входит в тест" if in_test else "")
    ax.text(0.28, y, sub, fontsize=9.2, color="#2563eb" if in_test else "#64748b",
            fontweight="bold" if in_test else "normal", va="top")
    y -= 0.26

    for l in title_lines:
        ax.text(0.28, y, l, fontsize=13.0, fontweight="bold", color="#0f172a",
                va="top", math_fontfamily="cm")
        y -= _line_h(l, 0.29)
    y -= 0.10
    ax.plot([0.28, CARD_W_IN - 0.28], [y, y], color="#e2e8f0", lw=1.2)
    y -= 0.18

    ax.text(0.28, y, "СУТЬ И ФОРМУЛИРОВКА", fontsize=8.4, fontweight="bold", color="#475569", va="top")
    y -= 0.24
    for l, centered in sum_lines:
        if centered:
            y -= 0.04
            ax.text(CARD_W_IN / 2, y, l, fontsize=11.8, color="#0f172a",
                    ha="center", va="top", math_fontfamily="cm")
            y -= _line_h(l, 0.24, True) - 0.04
        else:
            ax.text(0.28, y, l, fontsize=10.8, color="#1e293b", va="top", math_fontfamily="cm")
            y -= _line_h(l, 0.24, False)

    if proof_blocks:
        y -= 0.14
        ax.plot([0.28, CARD_W_IN - 0.28], [y, y], color="#e2e8f0", lw=1.0, ls="--")
        y -= 0.18
        ax.text(0.28, y, "ИДЕЯ ДОКАЗАТЕЛЬСТВА", fontsize=8.4, fontweight="bold", color="#15803d", va="top")
        y -= 0.24
        for blk in proof_blocks:
            for l, centered in blk:
                if centered:
                    y -= 0.04
                    ax.text(CARD_W_IN / 2, y, l, fontsize=11.0, color="#0f172a",
                            ha="center", va="top", math_fontfamily="cm")
                    y -= _line_h(l, 0.235, True) - 0.04
                else:
                    ax.text(0.32, y, l, fontsize=10.2, color="#334155", va="top", math_fontfamily="cm")
                    y -= _line_h(l, 0.235, False)
            y -= 0.08

    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=CARD_DPI, facecolor="white")
    return buf.getvalue()


@lru_cache(maxsize=128)
def _render_question_cached(no: int, title: str, sec_title: str, in_test: bool,
                            summary: str, proof_idea: tuple[str, ...], visual: str | None) -> bytes:
    body_png = _render_card_body(no, title, sec_title, in_test, summary, proof_idea)
    vis_png = render_visual(visual) if visual else None
    if not vis_png:
        return body_png

    im_top = Image.open(BytesIO(body_png)).convert("RGB")
    im_bot = Image.open(BytesIO(vis_png)).convert("RGB")
    # Масштабируем схему аккуратно под ширину карточки (с боковыми полями)
    target_w = im_top.width - 48
    if im_bot.width != target_w:
        nh = max(1, int(im_bot.height * target_w / im_bot.width))
        im_bot = im_bot.resize((target_w, nh), Image.LANCZOS)

    gap = 20
    canvas = Image.new("RGB", (im_top.width, im_top.height + gap + im_bot.height + 24), "white")
    canvas.paste(im_top, (0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.line([(36, im_top.height + 6), (im_top.width - 36, im_top.height + 6)], fill="#e2e8f0", width=2)
    canvas.paste(im_bot, (24, im_top.height + gap))
    out = BytesIO()
    canvas.save(out, format="PNG")
    return out.getvalue()


def render_question_card(q, sec_title: str) -> bytes:
    """Рендер полной PNG-карточки вопроса (LaTeX-выжимка + идея доказательства + схема снизу, если есть)."""
    return _render_question_cached(
        q.no, q.title, sec_title, q.in_test, q.summary, q.proof_idea, q.visual
    )
