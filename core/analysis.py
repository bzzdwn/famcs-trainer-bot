"""Исследование функции: подозрительные точки, знаки f′, промежутки монотонности, глобальные экстремумы.
Плюс разбор и проверка ввода «Сразу ответ»: списки точек и промежутков."""
import math
import re
from dataclasses import dataclass

import sympy as sp

from core.checker import OK, PARSE_ERROR, WRONG, Verdict
from core.parser import ParseError, parse_answer

TOL = 1e-9
NONE_WORDS = {"нет", "-", "—", "∅", "no"}
NOTE_MISSING_PTS = "Указаны не все точки"
NOTE_EXTRA_PTS = "Есть лишняя точка"
NOTE_MISSING_INT = "Указаны не все промежутки"
NOTE_EXTRA_INT = "Есть лишний промежуток"
NOTE_MERGED = "Через точку, где функция не определена, промежутки не объединяют — запиши их по отдельности"
NOTE_EXACT = "Нужно точное значение: дробь, корень, π — а не приближение"


class AnalysisError(ValueError):
    """Не удалось исследовать функцию (точки не находятся, f′ ≡ 0 на интервале и т. п.)."""


# --- вещественный кубический корень ------------------------------------------------------------

class cbrt(sp.Function):
    """∛u, вещественный: ∛(−8) = −2. У sympy cbrt — главное значение (комплексное при u < 0)."""

    @classmethod
    def eval(cls, u):
        if u.is_Number:
            if u.is_zero:
                return sp.S.Zero
            if u.is_negative:
                return -sp.root(-u, 3)
            return sp.root(u, 3)

    def fdiff(self, argindex=1):
        return 1 / (3 * cbrt(self.args[0]) ** 2)

    def _eval_power(self, e):
        if e.is_Integer and e % 3 == 0:
            return self.args[0] ** (e // 3)

    def _eval_evalf(self, prec):
        v = self.args[0].evalf(prec)
        if v.is_real:
            return sp.sign(v) * sp.Abs(v) ** sp.Rational(1, 3)

    def _eval_is_real(self):
        return self.args[0].is_real

    def _latex(self, printer, exp=None):
        tex = r"\sqrt[3]{%s}" % printer._print(self.args[0])
        return tex if exp is None else r"\left(%s\right)^{%s}" % (tex, exp)


def parse_function(src: str, var: str) -> sp.Expr:
    """Функция из шаблона: переменная вещественная, cbrt — вещественный корень."""
    return sp.sympify(src, locals={var: sp.Symbol(var, real=True), "cbrt": cbrt})


# --- результат исследования ----------------------------------------------------------------------

@dataclass(frozen=True)
class Point:
    x: sp.Expr
    kind: str          # stationary | nondiff
    verdict: str       # max | min | none
    value: sp.Expr


@dataclass(frozen=True)
class Study:
    points: tuple[Point, ...]
    breaks: tuple[sp.Expr, ...]                       # не входят в D(f), но делят промежуток
    signs: tuple[tuple[sp.Expr, sp.Expr, str], ...]   # (a, b, "+" | "-")
    increasing: tuple[tuple[sp.Expr, sp.Expr], ...]
    decreasing: tuple[tuple[sp.Expr, sp.Expr], ...]
    derivative: sp.Expr


def _num(e) -> float:
    if e == sp.oo:
        return math.inf
    if e == -sp.oo:
        return -math.inf
    return float(sp.N(e, 30))


def _val(f: sp.Expr, x: sp.Symbol, t: float) -> float | None:
    try:
        v = complex(sp.N(f.subs(x, sp.Float(t, 30)), 20))
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if not math.isfinite(v.real) or abs(v.imag) > 1e-12:
        return None
    return v.real


def _factors(e: sp.Expr) -> list[sp.Expr]:
    """Множители, нули которых — нули e (у степени — основание, у ∛u, |u|, sign u — сам u)."""
    out = []
    for m in sp.Mul.make_args(sp.factor(e)):
        if m.is_Pow and m.exp.is_positive:
            m = m.base
        elif m.is_Pow:
            continue
        if isinstance(m, (cbrt, sp.Abs, sp.sign)):
            out += _factors(m.args[0])
        elif m.has(sp.Symbol) and not m.is_number:
            out.append(m)
    return out


def _zeros(e: sp.Expr, x: sp.Symbol, dom: sp.Interval) -> set[sp.Expr]:
    found = set()
    for m in _factors(e):
        sol = sp.solveset(m, x, dom)
        if sol is sp.S.EmptySet:
            continue
        if not isinstance(sol, sp.FiniteSet):
            raise AnalysisError(f"не нахожу нули «{m}» на {dom}")
        found |= {sp.nsimplify(s) if s.is_Float else s for s in sol}
    return found


def _kinks(e: sp.Expr, x: sp.Symbol, dom: sp.Interval) -> set[sp.Expr]:
    """Где f′ может не существовать: нули под |·|, sign, ∛ и в знаменателях."""
    pts = set()
    for a in e.atoms(sp.Abs, sp.sign, cbrt):
        pts |= _zeros(a.args[0], x, dom)
    for p in e.atoms(sp.Pow):
        if p.exp.is_negative or (p.exp.is_Rational and not p.exp.is_Integer):
            pts |= _zeros(p.base, x, dom)
    return pts


def _plain(f: sp.Expr) -> sp.Expr:
    """cbrt → sign·|u|^(1/3): так с ним умеет работать sp.limit."""
    return f.replace(lambda e: isinstance(e, cbrt), lambda e: sp.sign(e.args[0]) * sp.Abs(e.args[0]) ** sp.Rational(1, 3))


def _limit(f, x, c, d) -> sp.Expr:
    return sp.limit(_plain(f), x, c, d)


def _side_slope(fp, x, c, d: int) -> float | None:
    """f′ у точки c с одной стороны (численно, с проверкой сходимости); None — уходит в ∞ или не сходится."""
    vs = [_val(fp, x, _num(c) + d * h) for h in (1e-6, 1e-8, 1e-10)]
    if any(v is None for v in vs) or abs(vs[-1] - vs[-2]) > 1e-4 * max(1.0, abs(vs[-1])):
        return None
    return vs[-1]


def _sorted(pts) -> list:
    return sorted(set(pts), key=_num)


def _test_point(a, b) -> float:
    fa, fb = _num(a), _num(b)
    if math.isinf(fa) and math.isinf(fb):
        return 0.0
    if math.isinf(fa):
        return fb - 1
    if math.isinf(fb):
        return fa + 1
    return (fa + fb) / 2


def study(f: sp.Expr, x: sp.Symbol, lo, hi, period=None) -> Study:
    """Точки внутри (lo, hi), знаки f′, промежутки. period — f периодическая: точки ищем на [lo, lo + period)
    (при бесконечном lo — на [0, period)); если знак f′ один, монотонна на всём (lo, hi)."""
    lo, hi = sp.sympify(lo), sp.sympify(hi)
    fp = sp.diff(f, x).replace(lambda e: isinstance(e, sp.DiracDelta), lambda e: sp.S.Zero)
    if period is not None:
        period = sp.sympify(period)
        w0 = lo if lo.is_finite else sp.S.Zero
        w1 = w0 + period
        dom = sp.Interval.Ropen(w0, w1)
    else:
        w0, w1 = lo, hi
        dom = sp.Interval.open(lo, hi)

    num, den = sp.fraction(sp.together(fp))
    fnum, fden = sp.fraction(sp.together(f))
    breaks = {c for c in _zeros(fden, x, dom) if _val(f, x, _num(c)) is None} if fden.has(x) else set()
    kinks = (_kinks(fp, x, dom) | (_zeros(den, x, dom) if den.has(x) else set())) - breaks
    cands = (_zeros(num, x, dom) - breaks) | kinks

    pts_kind = {}
    for c in cands:
        fc = sp.simplify(f.subs(x, c))
        if fc.has(sp.zoo, sp.nan, sp.oo, -sp.oo) or not fc.is_real:
            continue
        if c not in kinks:                       # f′ здесь честно определена: стационарная
            pts_kind[c] = "stationary"
            continue
        l, r = _side_slope(fp, x, c, -1), _side_slope(fp, x, c, +1)
        if l is not None and r is not None and abs(l - r) < 1e-4 * max(1.0, abs(l)):
            if abs(l) < 1e-4:
                pts_kind[c] = "stationary"
        else:
            pts_kind[c] = "nondiff"

    marks = _sorted(list(pts_kind) + list(breaks))
    edges = [w0, *marks, w1] if not marks or marks[0] != w0 else [*marks, w1]
    if period is None:
        edges = [w0, *[m for m in marks], w1]
    signs = []
    for a, b in zip(edges, edges[1:]):
        if _num(a) == _num(b):
            continue
        v = _val(fp, x, _test_point(a, b))
        if v is None or abs(v) < TOL:
            raise AnalysisError(f"знак f′ на ({a}, {b}) не определяется")
        signs.append((a, b, "+" if v > 0 else "-"))

    def sign_left(c):
        for a, b, s in signs:
            if b == c:
                return s
        return signs[-1][2] if period is not None and c == w0 else None

    def sign_right(c):
        for a, b, s in signs:
            if a == c:
                return s
        return None

    points = []
    for c in _sorted(pts_kind):
        l, r = sign_left(c), sign_right(c)
        verdict = "max" if (l, r) == ("+", "-") else "min" if (l, r) == ("-", "+") else "none"
        points.append(Point(c, pts_kind[c], verdict, sp.simplify(f.subs(x, c))))

    if period is not None and len({s for *_, s in signs}) == 1:
        whole = ((lo, hi),)
        inc, dec = (whole, ()) if signs[0][2] == "+" else ((), whole)
    else:
        merged = []
        for a, b, s in signs:
            if merged and merged[-1][2] == s and a not in breaks:
                merged[-1] = (merged[-1][0], b, s)
            else:
                merged.append((a, b, s))
        inc = tuple((a, b) for a, b, s in merged if s == "+")
        dec = tuple((a, b) for a, b, s in merged if s == "-")
    return Study(tuple(points), tuple(_sorted(breaks)), tuple(signs), inc, dec, fp)


# --- глобальные экстремумы -----------------------------------------------------------------------

def _eq(a, b) -> bool:
    a, b = sp.sympify(a), sp.sympify(b)
    if a.has(sp.oo, -sp.oo) or b.has(sp.oo, -sp.oo):
        return a == b
    return abs(_num(a) - _num(b)) < TOL


def segment_extrema(f, x, a, b):
    """(m, точки m, M, точки M) на [a, b]: подозрительные внутри и концы."""
    a, b = sp.sympify(a), sp.sympify(b)
    cands = [p.x for p in study(f, x, a, b).points] + [a, b]
    vals = {c: sp.simplify(f.subs(x, c)) for c in cands}
    m = min(vals.values(), key=_num)
    M = max(vals.values(), key=_num)
    at = lambda v: tuple(_sorted(c for c in cands if _eq(vals[c], v)))
    return m, at(m), M, at(M)


def bounds(f, x, a, b):
    """(inf, достигается, sup, достигается) на интервале (a, b): значения в точках и пределы на концах."""
    a, b = sp.sympify(a), sp.sympify(b)
    vals = [sp.simplify(f.subs(x, p.x)) for p in study(f, x, a, b).points]
    ends = [_limit(f, x, a, "+"), _limit(f, x, b, "-")]
    sup_end, inf_end = max(ends, key=_num), min(ends, key=_num)
    top = max(vals, key=_num) if vals else None
    bot = min(vals, key=_num) if vals else None
    sup, sup_at = (top, True) if top is not None and _num(top) >= _num(sup_end) else (sup_end, False)
    inf, inf_at = (bot, True) if bot is not None and _num(bot) <= _num(inf_end) else (inf_end, False)
    return inf, inf_at, sup, sup_at


def sequence_max(a_n: sp.Expr, n: sp.Symbol, n0: int = 1):
    """Наибольший член a_n при n ≥ n0: максимум f(x) = a_x на (n0, ∞) и соседние целые."""
    x = sp.Symbol("x", positive=True)
    f = a_n.subs(n, x)
    st = study(f, x, n0, sp.oo)
    cands = {n0}
    for p in st.points:
        if p.verdict == "max":
            fl = math.floor(_num(p.x))
            cands |= {k for k in (fl, fl + 1) if k >= n0}
    best = max(cands, key=lambda k: _num(a_n.subs(n, k)))
    return best, sp.simplify(a_n.subs(n, best))


# --- ввод «Сразу ответ» ------------------------------------------------------------------------

def _number(src: str) -> sp.Expr:
    s = src.strip().replace("∞", "oo").replace("−", "-")
    if s in ("oo", "+oo"):
        return sp.oo
    if s == "-oo":
        return -sp.oo
    e = parse_answer(s, "x")
    if e.free_symbols:
        raise ParseError("Здесь нужно число, без x")
    return e


def _is_none(raw: str) -> bool:
    return raw.strip().lower() in NONE_WORDS


def parse_points(raw: str) -> tuple:
    """«1/3; 1» → (1/3, 1); «нет» → ()."""
    if _is_none(raw):
        return ()
    parts = raw.split(";")
    if any(not p.strip() for p in parts):
        raise ParseError("Точки разделяй «;», без пустых мест. Если точек нет — напиши «нет»")
    return tuple(_number(p) for p in parts)


_INTERVAL_RE = re.compile(r"^[\(\[](.+)[\)\]]$")


def _split_top(s: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def _depth_ok(s: str) -> bool:
    d = 0
    for ch in s:
        d += ch in "(["
        d -= ch in ")]"
        if d < 0:
            return False
    return d == 0


def parse_intervals(raw: str) -> tuple:
    """«(-oo; -1), (1; +oo)» → ((-oo, -1), (1, oo)). Скобки любые, «∪» = «,», R — вся прямая, «нет» — пусто."""
    s = raw.strip()
    if _is_none(s):
        return ()
    if s in ("R", "ℝ", "(-oo; +oo)", "(-oo; oo)"):
        return ((-sp.oo, sp.oo),)
    s = s.replace("∪", ",").replace(" U ", ",").replace("∞", "oo").replace("−", "-")
    out = []
    for part in _split_top(s):
        m = _INTERVAL_RE.match(part.strip().replace(" ", ""))
        ends = m and m.group(1).split(";")
        if not m or len(ends) != 2 or not all(ends) or _depth_ok(m.group(1)) is False:
            raise ParseError("Промежуток пиши так: (a; b). Несколько — через запятую: (-oo; -1), (1; +oo)")
        a, b = _number(ends[0]), _number(ends[1])
        if not _num(a) < _num(b):
            raise ParseError("Левый конец промежутка должен быть меньше правого")
        out.append((a, b))
    return tuple(out)


def _has_float(e) -> bool:
    return isinstance(e, sp.Basic) and bool(e.atoms(sp.Float))


def _match(given: list, want: list, eq) -> tuple[int, int]:
    """(сколько эталонных не найдено, сколько лишних)."""
    left = list(given)
    missing = 0
    for w in want:
        k = next((i for i, g in enumerate(left) if eq(g, w)), None)
        if k is None:
            missing += 1
        else:
            left.pop(k)
    return missing, len(left)


def _note(missing: int, extra: int, miss_txt: str, extra_txt: str) -> str:
    return " и ".join(t for t, on in ((extra_txt, extra), (miss_txt.lower() if extra else miss_txt, missing)) if on)


def check_points(raw: str, expected: tuple) -> Verdict:
    try:
        given = parse_points(raw)
    except ParseError as e:
        return Verdict(PARSE_ERROR, str(e))
    if any(_has_float(g) for g in given):
        return Verdict(WRONG, NOTE_EXACT)
    missing, extra = _match(list(given), list(expected), _eq)
    if not missing and not extra:
        return Verdict(OK)
    return Verdict(WRONG, _note(missing, extra, NOTE_MISSING_PTS, NOTE_EXTRA_PTS))


def check_intervals(raw: str, expected: tuple) -> Verdict:
    try:
        given = parse_intervals(raw)
    except ParseError as e:
        return Verdict(PARSE_ERROR, str(e))
    if any(_has_float(e) for g in given for e in g):
        return Verdict(WRONG, NOTE_EXACT)
    same = lambda g, w: _eq(g[0], w[0]) and _eq(g[1], w[1])
    missing, extra = _match(list(given), list(expected), same)
    if not missing and not extra:
        return Verdict(OK)
    # объединил соседние через точку вне области определения: (−1; 1) вместо (−1; 0), (0; 1)
    for g in given:
        inside = [w for w in expected if _num(g[0]) - TOL <= _num(w[0]) and _num(w[1]) <= _num(g[1]) + TOL]
        if len(inside) > 1 and _eq(inside[0][0], g[0]) and _eq(inside[-1][1], g[1]):
            return Verdict(WRONG, NOTE_MERGED)
    return Verdict(WRONG, _note(missing, extra, NOTE_MISSING_INT, NOTE_EXTRA_INT))
