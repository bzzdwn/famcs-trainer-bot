"""Автопроверка реального пула data/ikr_pool.yaml:
- структура, 8 слотов, непустота, все ref есть в банке;
- генерация 12 вариантов с проверкой рендера render_lines (без RenderError);
- математическая самопроверка через sympy для каждого параметризованного шаблона (check).
"""
import math
import random
import re
from pathlib import Path

import pytest
import sympy as sp

from bot.ikr import (
    _render_item,
    _sample_item_params,
    generate_variant,
    load_ikr_pool,
    render_ikr_answers,
    render_ikr_tasks,
)
from bot.render import PNG_MAGIC, render_lines
from core.templates import load_templates

ROOT = Path(__file__).resolve().parent.parent
POOL_PATH = ROOT / "data" / "ikr_pool.yaml"
BANK = load_templates(ROOT / "data" / "templates")


def _pool():
    return load_ikr_pool(POOL_PATH)


def test_real_pool_structure_and_refs():
    pool = _pool()
    assert pool.solve_min == 80
    assert pool.pick == 6
    assert len(pool.slots) == 8
    for slot in pool.slots:
        assert len(slot.items) >= 8, f"в слоте {slot.name} мало задач: {len(slot.items)}"
        for it in slot.items:
            if it.ref is not None:
                assert it.ref in BANK, f"неизвестный ref {it.ref} в слоте {slot.name}"


def test_generate_12_real_variants_and_render():
    pool = _pool()
    seen_slots = set()
    for seed in range(12):
        v = generate_variant(pool, BANK, random.Random(seed))
        assert len(v.tasks) == 6 and len(v.answers) == 6
        seen_slots.add(v.slot_names)
        if seed < 4:                                     # рендер PNG на 4 полных вариантах
            tp = render_ikr_tasks(v)
            ap = render_ikr_answers(v)
            assert len(tp) == 2 and len(ap) == 2
            assert all(p[:8] == PNG_MAGIC for p in tp + ap)
    assert len(seen_slots) > 1


def _sym_locals(params: dict) -> dict:
    loc = {k: sp.sympify(v) if isinstance(v, (int, float)) else v for k, v in params.items()}
    loc.setdefault("x", sp.Symbol("x", real=True))
    loc.setdefault("n", sp.Symbol("n", positive=True, integer=True))
    loc.setdefault("k", sp.Symbol("k", integer=True, nonnegative=True))
    return loc


def _verify_check(item_id: str, check: dict, params: dict) -> None:
    kind = check["kind"]
    loc = _sym_locals(params)
    x, n, k = loc["x"], loc["n"], loc["k"]

    if kind == "limit":
        var = n if check.get("var") == "n" else x
        to = sp.sympify(check["to"], locals=loc)
        side = check.get("side", "+")
        expr = sp.sympify(check["expr"], locals=loc)
        want = sp.sympify(check["expected"], locals=loc)
        got = sp.limit(expr, var, to, side)
        assert sp.simplify(got - want) == 0, f"{item_id} {params}: limit={got} != {want}"

    elif kind == "numeric_seq":
        # для сумм / осциллирующих последовательностей, где символьный limit медленный
        expr = sp.sympify(check["expr"], locals=loc)
        want = float(sp.N(sp.sympify(check["expected"], locals=loc)))
        got = float(sp.N(expr.subs(n, int(check.get("at", 50000)))))
        assert abs(got - want) < float(check.get("tol", 1e-3)), f"{item_id} {params}: {got} != {want}"

    elif kind == "derivative":
        f = sp.sympify(check["f"], locals=loc)
        want = sp.sympify(check["df"], locals=loc)
        pts = check.get("points", [0.7, 1.3, 2.1])
        df = sp.diff(f, x)
        for pt in pts:
            v_got = complex(sp.N(df.subs(x, pt)))
            v_want = complex(sp.N(want.subs(x, pt)))
            assert abs(v_got - v_want) < 1e-7, f"{item_id} {params} @ {pt}: {v_got} != {v_want}"

    elif kind == "integral":
        f = sp.sympify(check["integrand"], locals=loc)
        F = sp.sympify(check["antiderivative"], locals=loc)
        dF = sp.diff(F, x)
        for pt in check.get("points", [0.5, 1.4, 2.3]):
            v_got = float(sp.N(dF.subs(x, pt)))
            v_want = float(sp.N(f.subs(x, pt)))
            assert abs(v_got - v_want) < 1e-7, f"{item_id} {params} @ {pt}: {v_got} != {v_want}"

    elif kind == "extremum":
        f = sp.sympify(check["f"], locals=loc)
        df = sp.diff(f, x)
        eps = 1e-4
        for pt_expr in check.get("min", []):
            pt = float(sp.N(sp.sympify(pt_expr, locals=loc)))
            assert float(sp.N(df.subs(x, pt - eps))) < 0 < float(sp.N(df.subs(x, pt + eps))), \
                f"{item_id} {params}: {pt} не минимум"
        for pt_expr in check.get("max", []):
            pt = float(sp.N(sp.sympify(pt_expr, locals=loc)))
            assert float(sp.N(df.subs(x, pt - eps))) > 0 > float(sp.N(df.subs(x, pt + eps))), \
                f"{item_id} {params}: {pt} не максимум"

    elif kind == "taylor_poly":
        f = sp.sympify(check["f"], locals=loc)
        x0 = sp.sympify(check.get("x0", 0), locals=loc)
        order = int(check["order"])
        want = sp.sympify(check["poly"], locals=loc)
        got = sp.series(f, x, x0, order + 1).removeO()
        assert sp.simplify(sp.expand(got - want)) == 0, f"{item_id} {params}: {got} != {want}"

    elif kind == "taylor_coeff":
        f = sp.sympify(check["f"], locals=loc)
        x0 = sp.sympify(check.get("x0", 0), locals=loc)
        k_start = int(check.get("k_start", 0))
        coeff = sp.sympify(check["coeff"], locals=loc)
        for kv in range(k_start, k_start + 5):
            got = sp.diff(f, x, kv).subs(x, x0) / math.factorial(kv)
            want = coeff.subs(k, kv)
            assert sp.simplify(got - want) == 0, f"{item_id} {params} k={kv}: {got} != {want}"

    elif kind == "inequality":
        g = sp.sympify(check["lhs"], locals=loc) - sp.sympify(check["rhs"], locals=loc)
        lo = float(sp.N(sp.sympify(check.get("lo", "0.05"), locals=loc)))
        hi = float(sp.N(sp.sympify(check.get("hi", "2.0"), locals=loc)))
        dg = sp.diff(g, x)
        for i in range(8):
            pt = lo + (hi - lo) * i / 7
            assert float(sp.N(g.subs(x, pt))) > 0, f"{item_id} {params}: g({pt}) <= 0"
            if check.get("monotone", True):
                assert float(sp.N(dg.subs(x, pt))) > 0, f"{item_id} {params}: g'({pt}) <= 0"
    else:
        raise AssertionError(f"неизвестный тип проверки: {kind}")


def _all_custom_items():
    pool = _pool()
    return [(s.name, it) for s in pool.slots for it in s.items if it.ref is None]


_AWKWARD = re.compile(
    r"(?<![0-9.])1(?:\\,|\s)*(?:[xn](?![a-zA-Z])|e\^|\\(?:ln|sin|cos|sqrt|mathrm|left\()|\()|\^\{1\}(?![0-9])|\+\s*0(?![0-9])"
)


@pytest.mark.parametrize("slot_name,item", _all_custom_items(), ids=lambda v: v.id if hasattr(v, "id") else str(v))
def test_custom_item_math_and_render(slot_name, item):
    rng = random.Random(101)
    assert item.check is not None, f"{item.id}: нет блока check для самопроверки"
    # проверяем математику на 3 случайных наборах параметров + чистоту записи на 20 + рендер
    for trial in range(3):
        params = _sample_item_params(item, rng)
        _verify_check(item.id, item.check, params)
    for seed in range(20):
        t_str, a_str = _render_item(item, BANK, random.Random(seed))
        for m in re.finditer(r"\$([^$]+)\$", t_str + " " + a_str):
            bad = _AWKWARD.search(m.group(1))
            assert not bad, f"{item.id} seed={seed}: неряшливая запись {bad.group(0)!r} в ${m.group(1)}$"
    t_str, a_str = _render_item(item, BANK, random.Random(7))
    assert render_lines(t_str.split("\n"))[:8] == PNG_MAGIC
    assert render_lines(a_str.split("\n"))[:8] == PNG_MAGIC
