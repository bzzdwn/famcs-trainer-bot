"""Задача «исследование функции» → точки. По шагам — кнопки (choice / expr), в конце финалы «Сразу ответ» (direct_only)."""
import dataclasses
import math
import re
import random

import sympy as sp

from core.analysis import (AnalysisError, Study, bounds, check_intervals, check_points, cbrt, parse_function,
                           segment_extrema, sequence_max, study, _num)
from core.checker import OK
from core.generator import CheckpointInstance, GenerationError, Instance, _ev
from core.latex import ru_latex
from core.templates import DEFAULT_DOMAIN, Template

N_OPTIONS = 4
TASK_TEXT = {
    "mono": "Найди промежутки монотонности",
    "extr": "Найди точки экстремума",
    "segment": "Найди наименьшее и наибольшее значения на отрезке",
    "sup": "Найди точные нижнюю и верхнюю грани (inf и sup)",
    "sequence": "Найди наибольший член последовательности",
    "proof": "Докажи неравенство",
}
NONE_LATEX = r"\varnothing"


class _NoOptions(GenerationError):
    pass


# --- общее -----------------------------------------------------------------------------------------

class _Task:
    def __init__(self, tpl: Template, params: dict[str, int]):
        a = tpl.analysis
        self.tpl, self.params, self.spec = tpl, params, a
        self.var = tpl.var
        loc = {k: sp.Integer(v) for k, v in params.items()}
        if a.task == "sequence":
            self.n = sp.Symbol(tpl.var, positive=True, integer=True)
            self.x = sp.Symbol("x", positive=True)
            self.a_n = sp.sympify(a.f, locals={**loc, tpl.var: self.n, "cbrt": cbrt})
            self.f = self.a_n.subs(self.n, self.x)
        else:
            self.x = sp.Symbol(tpl.var, real=True)
            self.f = sp.sympify(a.f, locals={**loc, tpl.var: self.x, "cbrt": cbrt})
        self.lo, self.hi = (sp.sympify(e, locals=loc) for e in a.on)
        self.period = sp.sympify(a.period, locals=loc) if a.period else None

    def fail(self, what: str):
        raise GenerationError(f"{self.tpl.id} {self.params}: {what}")

    def study(self) -> Study:
        try:
            if self.spec.task == "sequence":
                return study(self.f, self.x, self.lo, self.hi)
            return study(self.f, self.x, self.lo, self.hi, period=self.period)
        except AnalysisError as e:
            self.fail(str(e))

    def window(self) -> tuple[float, float]:
        lo, hi = _num(self.lo), _num(self.hi)
        if self.period is not None and math.isinf(lo):
            lo, hi = 0.0, _num(self.period)
        lo = lo if math.isfinite(lo) else (hi - 6 if math.isfinite(hi) else -4.0)
        hi = hi if math.isfinite(hi) else lo + 6
        return lo, hi


def _txt(e) -> str:
    """Число для обычного текста подписи: 2*pi → 2π."""
    return str(sp.sympify(e)).replace("*", "").replace("pi", "π")


def _L(e) -> str:
    return ru_latex(e) if isinstance(e, sp.Basic) else str(e)


def _short(p) -> str:
    """Короткая запись точки: точная, а длинная иррациональная — приближённо (как в ответах книги: ≈0,23)."""
    tex = _L(p)
    if len(tex) <= 14 or not isinstance(p, sp.Basic) or p.is_Rational or p.has(sp.oo, -sp.oo, sp.pi):
        return tex
    return r"\approx" + f"{_num(p):.2f}".replace(".", "{,}")


def _pt_list(pts) -> str:
    return r",\ ".join(f"x={_L(p)}" for p in pts) if pts else NONE_LATEX


def _iv(a, b) -> str:
    return rf"({_L(a)};\ {_L(b)})"


def _iv_list(ivs) -> str:
    return r",\ ".join(_iv(a, b) for a, b in ivs) if ivs else NONE_LATEX


def _choice(prompt: str, hint: str, role: str, right: str, wrong: list[str], var: str, seed: str) -> CheckpointInstance:
    """Варианты — LaTeX; ключи s0…s3 (лог хранит ключ, показываем labels)."""
    opts = []
    for w in wrong:
        if w != right and w not in opts:
            opts.append(w)
    if len(opts) < N_OPTIONS - 1:
        raise _NoOptions(f"{role}: не набралось {N_OPTIONS - 1} неверных вариантов")
    shown = [right, *opts[:N_OPTIONS - 1]]
    keys = [f"s{i}" for i in range(N_OPTIONS)]
    return CheckpointInstance("choice", prompt, hint, var, DEFAULT_DOMAIN, options=tuple(keys), correct=("s0",),
                              labels=dict(zip(keys, shown)), role=role)


def _distinct(cands: list[sp.Expr], ref: sp.Expr, x, ts: list[float], k: int) -> list[sp.Expr]:
    def vals(e):
        out = []
        for t in ts:
            try:
                v = complex(sp.N(e.subs(x, t), 15))
                out.append(v.real if abs(v.imag) < 1e-9 and math.isfinite(v.real) else None)
            except (TypeError, ValueError, ZeroDivisionError):
                out.append(None)
        return out

    def differ(a, b):
        return any(u is not None and v is not None and abs(u - v) > 1e-6 * max(1, abs(u)) for u, v in zip(a, b))

    chosen, seen = [], [vals(ref)]
    for c in cands:
        vc = vals(c)
        if all(differ(vc, s) for s in seen):
            chosen.append(c)
            seen.append(vc)
        if len(chosen) == k:
            return chosen
    raise _NoOptions("f′: не набралось различимых дистракторов")


# --- шаги -----------------------------------------------------------------------------------------

def _deriv_point(t: _Task, f: sp.Expr, x, st: Study) -> CheckpointInstance:
    d = st.derivative
    shown = sp.simplify(d) if not d.atoms(sp.sign) else d
    cands = []
    num, den = sp.fraction(sp.together(f))
    if den.has(x) and num.has(x):
        u, v = num, den
        cands += [(sp.diff(u, x) * v + u * sp.diff(v, x)) / v ** 2, (sp.diff(u, x) * v - u * sp.diff(v, x)) / v]
    fac = [m for m in sp.Mul.make_args(f) if m.has(x)]
    if len(fac) >= 2:
        u, v = fac[0], sp.Mul(*fac[1:])
        cands += [sp.diff(u, x) * sp.diff(v, x), sp.diff(u, x) * v]
    terms = [m for m in sp.Add.make_args(f) if m.has(x)]
    if len(terms) >= 2:
        cands.append(d - 2 * sp.diff(terms[-1], x))
    cands += [-d, 2 * d, d + 1, x * d]
    lo, hi = t.window()
    ts = [lo + (hi - lo) * q for q in (0.13, 0.31, 0.47, 0.66, 0.87)]
    wrong = _distinct([sp.simplify(c) if not c.atoms(sp.sign) else c for c in cands], d, x, ts, N_OPTIONS - 1)
    srcs = [str(shown), *map(str, wrong)]
    labels = {s: ru_latex(e) for s, e in zip(srcs, [shown, *wrong])}
    return CheckpointInstance("expr", "Найди производную", "Правила дифференцирования: (uv)′ = u′v + uv′, "
                              "(u/v)′ = (u′v − uv′)/v², сложная функция — f′(g)·g′.", t.var, DEFAULT_DOMAIN,
                              expected=srcs[0], distractors=tuple(srcs[1:]), labels=labels, role="deriv")


def _roots_of_f(t: _Task, f, x) -> list:
    try:
        sol = sp.solveset(sp.fraction(sp.together(f))[0], x, sp.Interval(-10, 10))
        return list(sol) if isinstance(sol, sp.FiniteSet) else []
    except Exception:                                       # noqa: BLE001 — только для неверных вариантов
        return []


def _outside_stationary(t: _Task, st: Study, x) -> list:
    try:
        num = sp.fraction(sp.together(st.derivative))[0]
        sol = sp.solveset(num, x, sp.Reals)
    except Exception:                                       # noqa: BLE001
        return []
    if not isinstance(sol, sp.FiniteSet):
        return []
    lo, hi = _num(t.lo), _num(t.hi)
    return [s for s in sol if s.is_real and not lo < _num(s) < hi]


MULTI_MAX, MULTI_TRAPS, BUTTON_MAX = 6, 2, 30
F_PRIME_ROLES = {"crit", "signs", "mono", "classify"}   # шаги про f′
F_ROLES = {"ends", "bounds", "values", "extrema"}         # шаги про саму f


def _plain(p) -> str:
    """Точка для текста кнопки: (17 − sqrt(13))/6 → «(17 − √13)/6», 2*pi/3 → «2π/3»."""
    e = sp.together(p) if isinstance(p, sp.Basic) and not p.is_Rational else p
    out = re.sub(r"sqrt\((\d+)\)", r"√\1", str(e)).replace("sqrt(", "√(")
    out = out.replace("pi", "π").replace("*", "").replace(" - ", " − ").replace("-", "−")
    out = re.sub(r"(^|\()−([^()\s]+) \+ ([^()]+?)(\)|$)", r"\1\3 − \2\4", out)    # −1 + √2 → √2 − 1
    return re.sub(r"(^|\()(√\w+) \+ (\d+)(\)|$)", r"\1\3 + \2\4", out)              # √13 + 11 → 11 + √13


TRAP_MAX = 18


def _nice(label: str) -> bool:
    """Ловушка читается с одного взгляда: без функций (atan…) и коротко."""
    return len(label) <= TRAP_MAX and not re.search(r"[a-zA-Z]{2,}", label)


def _crit_point(t: _Task, st: Study, x, interior_only: bool = False) -> CheckpointInstance:
    """Галочки: у каждой точки-кандидата своя кнопка; ловушки — типичные ошибки (разрыв, вне промежутка, f = 0)."""
    pts = [p.x for p in st.points]
    prompt = "Отметь все точки, подозрительные на экстремум" if not interior_only else \
        "Отметь подозрительные точки внутри промежутка"
    if t.period is not None:                    # cos x = −1 — это π + 2πk: точки берём на одном периоде
        w0 = t.lo if t.lo.is_finite else sp.S.Zero
        prompt += (f" (рассматриваем x ∈ [{_txt(w0)}; {_txt(w0 + t.period)}) — дальше всё повторяется "
                   f"с периодом {_txt(t.period)})")
    hint = "Подозрительные: f′(x) = 0 и точки, где f определена, а f′ не существует. Точки вне области определения " \
           "и вне промежутка не берём."
    if not pts:                                 # подозрительных нет — галочкам нечего отмечать: выбор с ∅
        return _choice(prompt.replace("Отметь все точки, подозрительные", "Какие точки подозрительны")
                       .replace("Отметь подозрительные точки", "Какие подозрительные точки лежат") + "?",
                       hint, "crit", NONE_LATEX, [_pt_list([sp.S.Zero]), _pt_list([sp.S.One]), _pt_list([-sp.S.One])],
                       t.var, "crit")
    traps = list(st.breaks) + _outside_stationary(t, st, x)
    traps += [r for r in _roots_of_f(t, t.f, x) if r not in pts]
    traps += [q for p in pts for q in (p + 1, p - 1)] + [sp.S.Zero, sp.S.One, -sp.S.One, sp.Integer(2)]
    total = min(MULTI_MAX, max(4, len(pts) + MULTI_TRAPS + 1))
    chosen: list = []
    for q in traps:
        q = sp.nsimplify(q) if isinstance(q, float) else sp.sympify(q)
        if len(pts) + len(chosen) >= total:
            break
        if not q.is_real or any(sp.simplify(q - p) == 0 for p in pts + chosen) or not _nice(f"x = {_plain(q)}"):
            continue
        chosen.append(q)
    if len(chosen) < MULTI_TRAPS or any(len(f"x = {_plain(p)}") > BUTTON_MAX for p in pts):
        raise _NoOptions("crit: не набралось галочек")
    cands = sorted(pts + chosen, key=_num)
    keys = [f"p{k}" for k in range(len(cands))]
    labels = {k: f"x = {_plain(c)}" for k, c in zip(keys, cands)}
    correct = tuple(k for k, c in zip(keys, cands) if any(c == p for p in pts))
    # expected — LaTeX верного набора: для лесенки подсказок «Сразу ответ» (кнопки и проверка — по ключам)
    return CheckpointInstance("multi", prompt, hint, t.var, DEFAULT_DOMAIN, expected=_pt_list(pts),
                              options=tuple(keys), correct=correct, labels=labels, role="crit")


def _signs_point(t: _Task, st: Study) -> CheckpointInstance:
    signs = [s for *_, s in st.signs]
    flip = lambda s: "-" if s == "+" else "+"
    variants = [[flip(s) for s in signs]]
    variants += [[flip(s) if i == k else s for i, s in enumerate(signs)] for k in range(len(signs))]
    variants += [["+"] * len(signs), ["-"] * len(signs)]
    if len(signs) == 1:
        variants.append(None)
    marks = [b for a, b, _ in st.signs[:-1]]

    def scheme(ms, ss):
        r"""«−1, 1:  − + −» — точки деления (по порядку) и знаки f′ на интервалах между ними."""
        signs_tex = r"\ \ ".join(ss)
        if not ms:
            a, b, _ = st.signs[0]
            return rf"{_iv(a, b)}:\quad {signs_tex}"
        return r",\ ".join(_short(m) for m in ms) + rf":\quad {signs_tex}"

    lab = lambda ss: scheme(marks, ss)
    wrong = [lab(v) for v in variants if v]
    if len(st.signs) == 1:                  # один интервал: вариантов знака только два — добавим смешанные
        a, b, _ = st.signs[0]
        mid = (a + b) / 2 if a.is_finite and b.is_finite else (sp.S.Zero if not (a.is_finite or b.is_finite) else
                                                              (a + 1 if a.is_finite else b - 1))
        wrong += [scheme([mid], ["+", "-"]), scheme([mid], ["-", "+"])]
    return _choice("Какой знак у f′ на интервалах?", "Разложи f′ на множители и подставь по одной пробной точке "
                   "в каждый интервал. Множитель в чётной степени знак не меняет.", "signs", lab(signs), wrong, t.var, "signs")


def _mono_label(inc, dec) -> str:
    return rf"\nearrow\ {_iv_list(inc)};\quad \searrow\ {_iv_list(dec)}"


def _mono_point(t: _Task, st: Study) -> CheckpointInstance:
    inc, dec = st.increasing, st.decreasing
    variants = [(dec, inc)]                                                  # перепутал знак
    if st.breaks:
        def glue(ivs):
            out = []
            for a, b in ivs:
                if out and out[-1][1] == a:
                    out[-1] = (out[-1][0], b)
                else:
                    out.append((a, b))
            return tuple(out)
        variants.append((glue(inc), glue(dec)))                              # склеил через точку разрыва
    raw = [(a, b) for a, b, _ in st.signs]
    variants.append((tuple(raw[::2]), tuple(raw[1::2])))
    variants.append((tuple(raw[1::2]), tuple(raw[::2])))
    if len(raw) > 1:
        variants.append(((raw[0][0], raw[-1][1]),) and (((raw[0][0], raw[-1][1]),), ()))
        variants.append(((), ((raw[0][0], raw[-1][1]),)))
    else:
        a, b = raw[0]
        variants += [((), ((a, b),)) if inc else (((a, b),), ()), ((), ()), ((a, b),) and (((a, b),), ((a, b),))]
    return _choice("Промежутки монотонности?", "f′ > 0 — функция строго возрастает, f′ < 0 — строго убывает. "
                   "Через точку вне области определения промежутки не объединяют.", "mono",
                   _mono_label(inc, dec), [_mono_label(i, d) for i, d in variants], t.var, "mono")


VERDICT_LATEX = {"max": r"\max", "min": r"\min", "none": NONE_LATEX}


def _classify_label(pts, verdicts) -> str:
    return r";\ ".join(f"{_short(p)}{{:}}{VERDICT_LATEX[v]}" for p, v in zip(pts, verdicts))


def _classify_point(t: _Task, st: Study) -> CheckpointInstance:
    pts = [p.x for p in st.points]
    ver = [p.verdict for p in st.points]
    swap = {"max": "min", "min": "max", "none": "none"}
    variants = [[swap[v] for v in ver]]                                      # перепутал max и min
    for k, p in enumerate(st.points):
        if p.verdict == "none":                                              # f′ = 0 → экстремум
            for v in ("max", "min"):
                variants.append([v if i == k else w for i, w in enumerate(ver)])
    for k, p in enumerate(st.points):
        if p.verdict != "none":
            variants.append(["none" if i == k else w for i, w in enumerate(ver)])
            variants.append([swap[w] if i == k else w for i, w in enumerate(ver)])
    variants += [["max"] * len(pts), ["min"] * len(pts), ["none"] * len(pts)]
    wrong = [_classify_label(pts, v) for v in variants]
    if pts:                                  # точек мало — комбинаций не хватает: добавим лишнюю точку рядом
        extra = pts[-1] + 1
        wrong += [_classify_label(pts + [extra], ver + [w]) for w in ("max", "min")]
    return _choice("Что происходит в каждой точке?", "Смена знака f′: «+» → «−» — максимум, «−» → «+» — минимум, "
                   "знак не меняется — экстремума нет.", "classify", _classify_label(pts, ver), wrong, t.var, "classify")


def _value_table(f, x, cands) -> str:
    return r";\ \ ".join(rf"{_short(c)}\mapsto{_short(sp.simplify(f.subs(x, c)))}" for c in cands)


def _segment_points(t: _Task, st: Study, x) -> list[CheckpointInstance]:
    a, b, f = t.lo, t.hi, t.f
    inner = [p.x for p in st.points]
    cands = sorted(inner + [a, b], key=_num)
    out = _outside_stationary(t, st, x)
    nondiff = [p.x for p in st.points if p.kind == "nondiff"]
    variants = [inner, sorted(inner + out, key=_num) if out else None,
                sorted([c for c in cands if c not in nondiff], key=_num) if nondiff else None,
                [c for c in cands if c != a], [c for c in cands if c != b], sorted(cands + out, key=_num) if out else None]
    values = _choice("В каких точках сравниваем значения? (x ↦ f(x))", "Кандидаты на отрезке: подозрительные точки внутри и оба "
                     "конца. Точки вне отрезка выбрасываем.", "values", _value_table(f, x, cands),
                     [_value_table(f, x, v) for v in variants if v], t.var, "values")
    m, _, M, _ = segment_extrema(f, x, a, b)
    loc = [sp.simplify(f.subs(x, c)) for c in inner] or [m]
    wrong_vals = [sp.simplify(f.subs(x, c)) for c in out] + loc + [sp.simplify(f.subs(x, a)), sp.simplify(f.subs(x, b))]
    lab = lambda lo_, hi_: rf"m={_L(lo_)},\ M={_L(hi_)}"
    variants = [(M, m), (min(loc, key=_num), max(loc, key=_num))] + [(m, w) for w in wrong_vals] + [(w, M) for w in wrong_vals]
    extrema = _choice("Наименьшее m и наибольшее M?", "Из всех посчитанных значений выбери самое маленькое и самое "
                      "большое.", "extrema", lab(m, M), [lab(*v) for v in variants], t.var, "extrema")
    return [values, extrema]


def _sup_points(t: _Task, st: Study, x) -> list[CheckpointInstance]:
    f, a, b = t.f, t.lo, t.hi
    from core.analysis import _limit
    La, Lb = _limit(f, x, a, "+"), _limit(f, x, b, "-")
    pa = r"+\infty" if a == sp.oo else _L(a)
    pb = r"+\infty" if b == sp.oo else _L(b)
    side_a = "+0" if a.is_finite else ""
    side_b = "-0" if b.is_finite else ""
    lab = lambda u, v: rf"\lim_{{x\to {pa}{side_a}}} f={_L(u)},\ \lim_{{x\to {pb}{side_b}}} f={_L(v)}"
    vals = [sp.simplify(f.subs(x, p.x)) for p in st.points]
    pool = [La, Lb, sp.S.Zero, sp.S.One, sp.oo, *vals]
    variants = [(Lb, La)] + [(La, w) for w in pool] + [(w, Lb) for w in pool]
    ends = _choice("Чему равны пределы на концах?", "На интервале смотри, куда стремится f у концов: туда она может "
                   "подходить, не достигая.", "ends", lab(La, Lb), [lab(*v) for v in variants], t.var, "ends")
    inf, inf_at, sup, sup_at = bounds(f, x, a, b)
    bl = lambda lo_, lo_at, hi_, hi_at: rf"{'\\min' if lo_at else '\\inf'} f={_L(lo_)},\ {'\\max' if hi_at else '\\sup'} f={_L(hi_)}"
    variants = [(inf, not inf_at, sup, sup_at), (inf, inf_at, sup, not sup_at), (inf, not inf_at, sup, not sup_at)]
    variants += [(w, inf_at, sup, sup_at) for w in pool] + [(inf, inf_at, w, sup_at) for w in pool]
    bnd = _choice("inf и sup? (min/max — если достигаются)", "Сравни значения в точках с пределами на концах. "
                  "Если предел больше всех значений — sup не достигается.", "bounds", bl(inf, inf_at, sup, sup_at),
                  [bl(*v) for v in variants], t.var, "bounds")
    return [ends, bnd]


def _sequence_points(t: _Task, st: Study) -> list[CheckpointInstance]:
    x, n, f, a_n = t.x, t.n, t.f, t.a_n
    fl = lambda e: rf"f(x)={_L(e)}"
    aux = _choice("Какую функцию исследуем?", "Замени n на непрерывную переменную x ≥ 1 и найди максимум f(x).",
                  "aux", fl(f), [fl(a_n.subs(n, 1 / x)), fl(a_n.subs(n, x ** 2)), fl(x * f), fl(1 / f)], t.var, "aux")
    deriv = _deriv_point(t, f, x, st)
    mx = [p.x for p in st.points if p.verdict == "max"]
    k, value = sequence_max(a_n, n, int(_num(t.lo)))
    crit = _choice("Где максимум f(x)?", "f′ = 0 → смена знака «+» → «−».", "crit", _pt_list(mx),
                   [_pt_list([1 / p for p in mx]), _pt_list([sp.S.One]), _pt_list([p + 1 for p in mx]),
                    _pt_list([sp.S.Zero])], t.var, "crit")
    m0 = math.floor(_num(mx[0])) if mx else k
    nl = lambda ks: r"n=" + r",\ ".join(map(str, ks))
    compare = _choice("Какие члены сравнить?", "Максимум f в нецелой точке: сравни соседние целые слева и справа.",
                      "compare", nl([m0, m0 + 1]), [nl([m0 + 1]), nl([m0]), nl([m0 + 1, m0 + 2]), nl([max(1, m0 - 1), m0])],
                      t.var, "compare")
    al = lambda kk, v: rf"a_{{{kk}}}={_L(v)}"
    cont = sp.simplify(f.subs(x, mx[0])) if mx else value
    wrong = [al(kk, sp.simplify(a_n.subs(n, kk))) for kk in (m0, m0 + 1, 1, m0 + 2) if kk != k]
    wrong.insert(0, rf"f({_L(mx[0])})={_L(cont)}" if mx else al(k + 1, a_n.subs(n, k + 1)))
    answer = _choice("Наибольший член?", "Член последовательности — значение при целом n, а не максимум f(x).",
                     "answer", al(k, value), wrong, t.var, "answer")
    for c in (deriv,):
        pass
    return [aux, deriv, crit, compare, answer]


# --- финалы «Сразу ответ» --------------------------------------------------------------------------

def _pts_src(pts) -> str:
    return "; ".join(str(p) for p in pts)


def _ivs_src(ivs) -> str:
    return ", ".join(f"({a}; {b})" for a, b in ivs)


def _direct(type_: str, prompt: str, role: str, expected: str, var: str, hint: str) -> CheckpointInstance:
    return CheckpointInstance(type_, prompt, hint, var, DEFAULT_DOMAIN, expected=expected, role=role, direct_only=True)


PTS_HINT = "Через «;», например: 1/3; 1. Если таких точек нет — «нет»."
IVS_HINT = "Через запятую, концы через «;»: (-oo; -1), (1; +oo). Вся прямая — R, пусто — «нет»."


# --- сборка ---------------------------------------------------------------------------------------

def _statement(t: _Task) -> str:
    f = ru_latex(t.f)
    task = t.spec.task
    if task == "sequence":
        return rf"a_{{n}}={ru_latex(t.a_n.subs(t.n, sp.Symbol('n')))}"
    if task == "segment":
        return rf"f(x)={f},\quad x\in[{_L(t.lo)};\ {_L(t.hi)}]"
    if task == "sup":
        return rf"f(x)={f},\quad x\in{_iv(t.lo, t.hi)}"
    if t.period is not None and t.lo.is_finite:
        return rf"y={f},\quad x\in[{_L(t.lo)};\ {_L(t.hi)})"
    if t.lo.is_finite or t.hi.is_finite:
        return rf"y={f},\quad x\in{_iv(t.lo, t.hi)}"
    return rf"y={f}"


def build_analysis(tpl: Template, params: dict[str, int]) -> Instance:
    t = _Task(tpl, params)
    task = t.spec.task
    if task == "proof":
        cps = [CheckpointInstance(c.type, c.prompt, c.hint, tpl.var, DEFAULT_DOMAIN, options=c.options, correct=c.correct)
               for c in tpl.checkpoints]
        from core.generator import _fill, polish
        stmt = polish(_fill(tpl.statement, params)) if tpl.statement else _statement(t)
        return Instance(tpl.id, dict(params), str(t.f), stmt, tuple(cps), task_text=TASK_TEXT[task], direct=False)
    st = t.study()
    x = t.x
    try:
        if task == "sequence":
            cps = _sequence_points(t, st)
            k, value = sequence_max(t.a_n, t.n, int(_num(t.lo)))
            cps.append(_direct("value", "Наибольший член последовательности", "value", str(value), t.var,
                               "Значение, а не номер: например, sqrt(2)."))
        else:
            cps = [_deriv_point(t, t.f, x, st), _crit_point(t, st, x, interior_only=task in ("segment", "sup"))]
            if task == "mono":
                cps += [_signs_point(t, st), _mono_point(t, st),
                        _direct("intervals", "Промежутки возрастания", "inc", _ivs_src(st.increasing), t.var, IVS_HINT),
                        _direct("intervals", "Промежутки убывания", "dec", _ivs_src(st.decreasing), t.var, IVS_HINT)]
            elif task == "extr":
                mx = [p.x for p in st.points if p.verdict == "max"]
                mn = [p.x for p in st.points if p.verdict == "min"]
                cps += [_signs_point(t, st), _classify_point(t, st),
                        _direct("points", "Точки максимума", "max", _pts_src(mx), t.var, PTS_HINT),
                        _direct("points", "Точки минимума", "min", _pts_src(mn), t.var, PTS_HINT)]
            elif task == "segment":
                m, _, M, _ = segment_extrema(t.f, x, t.lo, t.hi)
                cps += _segment_points(t, st, x)
                cps += [_direct("value", "Наименьшее значение", "min", str(m), t.var, "Число: например, 2 или 1/4."),
                        _direct("value", "Наибольшее значение", "max", str(M), t.var, "Число: например, 2 или 1/4.")]
            elif task == "sup":
                inf, _, sup, _ = bounds(t.f, x, t.lo, t.hi)
                cps += _sup_points(t, st, x)
                cps += [_direct("value", "inf f", "inf", str(inf), t.var, "Число, oo или -oo."),
                        _direct("value", "sup f", "sup", str(sup), t.var, "Число, oo или -oo.")]
    except _NoOptions as e:
        t.fail(str(e))
    if task != "sequence":                      # над вариантами — что нарисовано (1452: пределы f, а не f′)
        d = cps[0]
        ctx = {**{r: f"f'(x)={d.labels[d.expected]}" for r in F_PRIME_ROLES}, **{r: f"f(x)={ru_latex(t.f)}" for r in F_ROLES}}
        cps = [dataclasses.replace(c, context=ctx[c.role]) if c.role in ctx and not c.direct_only else c for c in cps]
    if t.period is not None and task != "sequence":     # периодическая: где искать ответ (1272 — вся прямая, 1440 — окно)
        w0 = t.lo if t.lo.is_finite else sp.S.Zero
        win, per = f"[{_txt(w0)}; {_txt(w0 + t.period)})", _txt(t.period)
        tail = {**{r: f" (период f′ — {per}: промежутки на {win}, если это вся прямая — пиши R)" for r in ("inc", "dec")},
                "mono": f" (период f′ — {per}: промежутки на {win} или вся прямая R = (−∞; +∞))",
                "max": f" на {win} — дальше повторяются с периодом {per}",
                "min": f" на {win} — дальше повторяются с периодом {per}",
                "classify": f" (точки на {win}, дальше повторяются с периодом {per})"}
        cps = [dataclasses.replace(c, prompt=c.prompt + tail[c.role]) if c.role in tail else c for c in cps]
    return Instance(tpl.id, dict(params), str(t.f), _statement(t), tuple(cps), task_text=TASK_TEXT[task],
                    limit_hints=_answer_ladders(task, cps))


APPROACH = {
    "mono": "Найди f′, её нули и точки, где она не существует; знак f′ на каждом интервале даёт возрастание или убывание.",
    "extr": "Подозрительные точки: f′ = 0 или f′ не существует. Экстремум там, где f′ меняет знак.",
    "segment": "Сравни значения f в подозрительных точках внутри отрезка и на обоих концах.",
    "sup": "Сравни значения f в подозрительных точках с пределами f на концах интервала.",
    "sequence": "Замени n на x, найди максимум f(x), потом сравни соседние целые n.",
}
LADDER_ROLES = {   # шаги, которые открывает лестница «Сразу ответ», по порядку
    "mono": ("deriv", "crit", "signs"), "extr": ("deriv", "crit", "signs"),
    "segment": ("deriv", "crit", "values"), "sup": ("deriv", "crit", "ends"), "sequence": ("aux", "crit", "compare"),
}
LADDER_TEXT = {"deriv": "Производная:", "crit": "Подозрительные точки:", "signs": "Знаки f′ на интервалах:",
               "values": "Кандидаты и значения (x ↦ f(x)):", "ends": "Пределы на концах:",
               "aux": "Исследуем функцию:", "compare": "Сравни члены с номерами:"}


def _right_label(c: CheckpointInstance) -> str:
    if c.type == "multi":
        return c.expected
    return c.labels[c.correct[0]] if c.type == "choice" else c.labels[c.expected]


def _answer_ladders(task: str, cps: list[CheckpointInstance]) -> tuple:
    """(лестница «По шагам», лестница «Сразу ответ»): каждая — ((текст, LaTeX), …). По шагам финал — кнопки,
    поэтому первая почти не нужна; во «Сразу ответ» уровни открывают ход решения шаг за шагом."""
    by_role = {c.role: c for c in cps if not c.direct_only}
    direct = [(APPROACH[task], None)] + [(LADDER_TEXT[r], _right_label(by_role[r]))
                                         for r in LADDER_ROLES[task] if r in by_role]
    return ((APPROACH[task], None),), tuple(direct)


# --- самопроверка ---------------------------------------------------------------------------------

def self_check_analysis(tpl: Template, params: dict[str, int]) -> None:
    """Исследование проходит; тип каждой точки подтверждается значениями f по обе стороны."""
    t = _Task(tpl, params)
    if t.spec.task == "proof":
        return
    st = t.study()
    for p in st.points:
        c = _num(p.x)
        fc = _num(p.value)
        side = []
        for h in (1e-3, -1e-3):
            try:
                side.append(float(sp.N(t.f.subs(t.x, c + h))) - fc)
            except (TypeError, ValueError):
                t.fail(f"f не вычисляется около x = {p.x}")
        expect = {"max": lambda u, v: u < 0 and v < 0, "min": lambda u, v: u > 0 and v > 0,
                  "none": lambda u, v: u * v < 0 or (abs(u) < 1e-12 and abs(v) < 1e-12)}[p.verdict]
        if not expect(*side):
            t.fail(f"x = {p.x}: {p.verdict} не подтверждается значениями f рядом")


def check_analysis_example(tpl: Template, ex) -> None:
    """Ответ книги (словарь) совпадает с тем, что считает генератор."""
    t = _Task(tpl, ex.params)
    ans = ex.answer
    task = t.spec.task
    if task == "proof":
        return
    st = t.study()
    x = t.x

    def same_val(a, b):
        return abs(_num(sp.sympify(a)) - _num(sp.sympify(b))) < 1e-9 if not sp.sympify(a).has(sp.oo) else \
            sp.sympify(a) == sp.sympify(b)

    bad = None
    if task == "mono":
        for key, ivs in (("inc", st.increasing), ("dec", st.decreasing)):
            if check_intervals(", ".join(ans.get(key, [])) or "нет", ivs).status != OK:
                bad = f"{key}: книга {ans.get(key)}, генератор {ivs}"
    elif task == "extr":
        for key in ("max", "min"):
            got = tuple(p.x for p in st.points if p.verdict == key)
            if check_points("; ".join(ans.get(key, [])) or "нет", got).status != OK:
                bad = f"{key}: книга {ans.get(key)}, генератор {got}"
    elif task == "segment":
        m, _, M, _ = segment_extrema(t.f, x, t.lo, t.hi)
        if not (same_val(ans["min"], m) and same_val(ans["max"], M)):
            bad = f"книга {ans}, генератор m={m}, M={M}"
    elif task == "sup":
        inf, _, sup, _ = bounds(t.f, x, t.lo, t.hi)
        if not (same_val(ans["inf"], inf) and same_val(ans["sup"], sup)):
            bad = f"книга {ans}, генератор inf={inf}, sup={sup}"
    elif task == "sequence":
        k, v = sequence_max(t.a_n, t.n, int(_num(t.lo)))
        if int(ans["n"]) != k or not same_val(ans["value"], v):
            bad = f"книга {ans}, генератор n={k}, a={v}"
    if bad:
        raise GenerationError(f"{tpl.id} № {ex.number}: ответ книги не сходится — {bad}")
