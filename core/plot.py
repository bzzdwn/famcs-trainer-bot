"""График к задаче «исследование функции»: кривая (возрастание / убывание цветом), точки max / min / без экстремума,
отрезок задачи, асимптоты. Показываем после ответа — иначе график подскажет решение."""
import io
import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import sympy as sp  # noqa: E402

from core.analysis import _num  # noqa: E402
from core.analysis_build import _Task, _short  # noqa: E402
from core.generator import _ev  # noqa: E402
from core.templates import Template  # noqa: E402

N_SAMPLES = 2000
UP, DOWN = "#2e9d5b", "#d9534f"
MARK = {"max": ("^", "#d9534f", "max"), "min": ("v", "#2481cc", "min"), "none": ("o", "#888888", "нет экстр.")}


def _numpy(f: sp.Expr, x: sp.Symbol):
    return sp.lambdify(x, f, modules=[{"cbrt": np.cbrt}, "numpy"])


def _range(t: _Task, st) -> tuple[float, float]:
    lo, hi = _num(t.lo), _num(t.hi)
    if t.period is not None:
        return (0.0, _num(t.period)) if math.isinf(lo) else (lo, hi)
    marks = [_num(p.x) for p in st.points] + [_num(b) for b in st.breaks]
    if math.isfinite(lo) and math.isfinite(hi):
        return lo, hi
    if marks:
        a, b = min(marks), max(marks)
    else:
        a, b = (lo, lo + 4) if math.isfinite(lo) else (hi - 4, hi) if math.isfinite(hi) else (-3, 3)
    span = max(b - a, 1.5)
    a = lo if math.isfinite(lo) else a - 0.6 * span
    b = hi if math.isfinite(hi) else b + 0.6 * span
    return a, b


def _focus(t: _Task, st, a: float, b: float) -> tuple[float, float]:
    """Где брать масштаб по y: около точек (у краёв многочлен улетает и сплющивает картинку)."""
    marks = [_num(p.x) for p in st.points]
    if t.spec.task == "segment" or not marks:
        return a, b
    lo, hi = min(marks), max(marks)
    pad = 0.3 * max(hi - lo, 1.0)
    return max(a, lo - pad), min(b, hi + pad)


def _ylim(ys: np.ndarray, keep: list[float]) -> tuple[float, float]:
    fin = ys[np.isfinite(ys)]
    if not fin.size:
        return -1, 1
    lo, hi = np.percentile(fin, [3, 97])
    lo, hi = min([lo, *keep]), max([hi, *keep])
    pad = 0.15 * (hi - lo or 1)
    return lo - pad, hi + pad


def plot_instance(tpl: Template, params: dict[str, int]) -> bytes:
    t = _Task(tpl, params)
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=110)
    try:
        if t.spec.task == "sequence":
            _plot_sequence(t, ax)
        elif t.spec.task == "proof":
            _plot_proof(t, ax)
        else:
            _plot_function(t, ax)
        ax.axhline(0, color="#999", lw=0.8)
        ax.grid(alpha=0.25)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        return buf.getvalue()
    finally:
        plt.close(fig)


def _plot_function(t: _Task, ax) -> None:
    st = t.study()
    a, b = _range(t, st)
    if t.spec.task == "sup" and math.isfinite(_num(t.lo)):
        a = _num(t.lo) + 1e-6
    xs = np.linspace(a, b, N_SAMPLES)
    for br in st.breaks:                                    # разрыв: точку убираем, линию через него не тянем
        xs = xs[np.abs(xs - _num(br)) > (b - a) * 1e-3]
    with np.errstate(all="ignore"):
        ys = np.asarray(_numpy(t.f, t.x)(xs), dtype=float) * np.ones_like(xs)
    ys[~np.isfinite(ys)] = np.nan
    for br in st.breaks:
        k = np.searchsorted(xs, _num(br))
        xs, ys = np.insert(xs, k, _num(br)), np.insert(ys, k, np.nan)
        ax.axvline(_num(br), color="#999", ls="--", lw=0.9)
    vals = [_num(p.value) for p in st.points]
    ends = []
    if t.spec.task == "segment":
        ends = [(_num(t.lo), float(sp.N(t.f.subs(t.x, t.lo)))), (_num(t.hi), float(sp.N(t.f.subs(t.x, t.hi))))]
        ax.axvspan(_num(t.lo), _num(t.hi), color="#2481cc", alpha=0.06)
    fa, fb = _focus(t, st, a, b)
    inner = (xs >= fa) & (xs <= fb)
    y0, y1 = _ylim(ys[inner] if inner.any() else ys, vals + [v for _, v in ends])
    ys = np.where((ys < y0 - (y1 - y0)) | (ys > y1 + (y1 - y0)), np.nan, ys)
    # цвет по знаку f′: численная производная
    dy = np.gradient(ys, xs)
    for sign, color, label in ((1, UP, "возрастает"), (-1, DOWN, "убывает")):
        seg = np.where(np.sign(dy) == sign, ys, np.nan)
        ax.plot(xs, seg, color=color, lw=2.2, label=label)
    shown = set()
    for p in st.points:
        m, c, lab = MARK[p.verdict]
        ax.plot(_num(p.x), _num(p.value), m, color=c, ms=10, zorder=5, label=None if lab in shown else lab)
        shown.add(lab)
        ax.annotate(f"${_short(p.x)}$", (_num(p.x), _num(p.value)), textcoords="offset points", xytext=(0, 10),
                    ha="center", fontsize=10)
    for ex, ey in ends:
        ax.plot(ex, ey, "s", color="#555", ms=7, zorder=5)
    pad = 0.04 * (b - a) if t.spec.task == "segment" else 0
    ax.set_xlim(a - pad, b + pad)
    ax.set_ylim(y0, y1)
    ax.legend(loc="best", fontsize=9, framealpha=0.85)


def _plot_sequence(t: _Task, ax) -> None:
    from core.analysis import sequence_max
    k, _ = sequence_max(t.a_n, t.n, int(_num(t.lo)))
    n_max = max(8, 3 * k)
    xs = np.linspace(_num(t.lo), n_max, N_SAMPLES)
    with np.errstate(all="ignore"):
        ys = np.asarray(_numpy(t.f, t.x)(xs), dtype=float)
    ax.plot(xs, ys, color="#bbb", lw=1.5, label="f(x)")
    ns = np.arange(int(_num(t.lo)), n_max + 1)
    an = [float(sp.N(t.a_n.subs(t.n, int(v)))) for v in ns]
    ax.plot(ns, an, "o", color="#2481cc", ms=6, label="$a_n$")
    ax.plot(k, float(sp.N(t.a_n.subs(t.n, k))), "^", color="#d9534f", ms=12, label=f"наибольший: n = {k}")
    ax.legend(loc="best", fontsize=9, framealpha=0.85)


def _plot_proof(t: _Task, ax) -> None:
    """Доказательство: кривые неравенства из шаблона (curves), иначе — g(x) и где она положительна."""
    lo, hi = _num(t.lo), _num(t.hi)
    a = lo if math.isfinite(lo) else -4.0
    b = hi if math.isfinite(hi) else a + 4.0
    xs = np.linspace(a, b, N_SAMPLES)

    def ys(expr):
        with np.errstate(all="ignore"):
            return np.asarray(_numpy(expr, t.x)(xs), dtype=float) * np.ones_like(xs)

    if t.spec.curves:
        colors = ["#2481cc", "#d9534f", UP, "#8e44ad"]
        curves = [_ev(src, t.params, t.tpl.var, real=True) for src in t.spec.curves]
        for k, c in enumerate(curves):
            ax.plot(xs, ys(c), color=colors[k % len(colors)], lw=2.2, label=f"${sp.latex(c)}$")
        ax.set_ylim(*_ylim(np.concatenate([ys(c) for c in curves]), []))
    else:
        g = ys(t.f)
        ax.plot(xs, g, color=UP, lw=2.2, label=f"$g(x)={sp.latex(t.f)}$")
        ax.fill_between(xs, 0, g, where=g > 0, color=UP, alpha=0.15, label="$g(x)>0$")
    ax.set_xlim(a, b)
    ax.legend(loc="best", fontsize=9, framealpha=0.85)
