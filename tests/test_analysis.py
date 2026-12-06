"""Исследование функции, этап 1: математика (по ответам Демидовича), ввод ответов, шаблоны analysis."""
import pytest
import sympy as sp

from core.analysis import (bounds, check_intervals, check_points, parse_intervals, parse_points, segment_extrema,
                           sequence_max, study)
from core.checker import OK, PARSE_ERROR, WRONG
from core.parser import ParseError
from core.templates import TemplateError, parse_template

x = sp.Symbol("x", real=True)
n = sp.Symbol("n", positive=True, integer=True)
S = lambda s: sp.sympify(s, locals={"x": x})
oo = sp.oo


def F(src: str) -> sp.Expr:
    """Как в шаблоне: cbrt — вещественный корень (∛(x − 1) < 0 при x < 1)."""
    from core.analysis import parse_function
    return parse_function(src, "x")


def pts(st):
    """{x: (kind, verdict, value)}"""
    return {p.x: (p.kind, p.verdict, p.value) for p in st.points}


def same(a, b):
    return sp.simplify(sp.sympify(a) - sp.sympify(b)) == 0


# --- точки и их тип ------------------------------------------------------------------------

def test_cbrt_is_real():
    f = F("x*cbrt(x - 1)")
    assert same(f.subs(x, 0), 0) and f.subs(x, sp.Rational(1, 2)).is_real and float(f.subs(x, sp.Rational(1, 2))) < 0


def test_1415_stationary_but_no_extremum():
    assert pts(study(F("(x - 1)**3"), x, -oo, oo)) == {1: ("stationary", "none", 0)}


def test_1416_min_where_second_derivative_vanishes():
    assert pts(study(F("(x - 1)**4"), x, -oo, oo)) == {1: ("stationary", "min", 0)}


def test_1421_corner_point():
    assert pts(study(F("Abs(x)"), x, -oo, oo)) == {0: ("nondiff", "min", 0)}


def test_1431_even_and_odd_multiplicity():
    p = pts(study(F("x*(x - 1)**2*(x - 2)**3"), x, -oo, oo))
    r = sp.sqrt(13)
    assert set(p) == {(5 - r) / 6, 1, (5 + r) / 6, 2}
    assert p[1] == ("stationary", "max", 0) and p[2][1] == "none"
    assert p[(5 - r) / 6][1] == p[(5 + r) / 6][1] == "min"
    assert abs(float(p[(5 - r) / 6][2]) + 0.76) < 0.01 and abs(float(p[(5 + r) / 6][2]) + 0.05) < 0.01


def test_1436_nondiff_point_is_not_extremum():
    p = pts(study(F("x*cbrt(x - 1)"), x, -oo, oo))
    assert set(p) == {sp.Rational(3, 4), 1}
    assert p[1][:2] == ("nondiff", "none")
    assert p[sp.Rational(3, 4)][:2] == ("stationary", "min") and same(p[sp.Rational(3, 4)][2], "-3*2**(1/3)/8")


def test_1422_two_nondiff_points_sympy_misses_zero():
    p = pts(study(F("cbrt(x)*cbrt((1 - x)**2)"), x, -oo, oo))
    assert set(p) == {0, sp.Rational(1, 3), 1}
    assert p[0][:2] == ("nondiff", "none") and p[1] == ("nondiff", "min", 0)
    assert p[sp.Rational(1, 3)][1] == "max" and same(p[sp.Rational(1, 3)][2], "4**(1/3)/3")


def test_1440_periodic_window():
    """На [0; 2π): max в 0 и π (в π — локальный максимум −1/2), min в 2π/3 и 4π/3."""
    p = pts(study(F("cos(x) + cos(2*x)/2"), x, 0, 2 * sp.pi, period=2 * sp.pi))
    assert set(p) == {0, 2 * sp.pi / 3, sp.pi, 4 * sp.pi / 3}
    assert p[0][1:] == ("max", sp.Rational(3, 2)) and p[sp.pi][1:] == ("max", -sp.Rational(1, 2))
    assert p[2 * sp.pi / 3][1:] == p[4 * sp.pi / 3][1:] == ("min", -sp.Rational(3, 4))


def test_1432_break_is_not_a_point():
    st = study(F("x + 1/x"), x, -oo, oo)
    assert pts(st) == {-1: ("stationary", "max", -2), 1: ("stationary", "min", 2)}
    assert st.breaks == (0,)


# --- знаки и промежутки --------------------------------------------------------------------

def test_1270_signs_and_intervals():
    st = study(F("2*x/(1 + x**2)"), x, -oo, oo)
    assert st.signs == ((-oo, -1, "-"), (-1, 1, "+"), (1, oo, "-"))
    assert st.increasing == ((-1, 1),) and st.decreasing == ((-oo, -1), (1, oo))


def test_1272_merges_through_isolated_zeros():
    """x + sin x: f′ = 1 + cos x ≥ 0, нули отдельные — возрастает на всей прямой (теорема 29.2)."""
    st = study(F("x + sin(x)"), x, -oo, oo, period=2 * sp.pi)
    assert st.increasing == ((-oo, oo),) and st.decreasing == ()


def test_1432_no_merge_through_break():
    st = study(F("x + 1/x"), x, -oo, oo)
    assert st.decreasing == ((-1, 0), (0, 1)) and st.increasing == ((-oo, -1), (1, oo))


def test_1431_merges_through_double_root_of_derivative():
    st = study(F("x*(x - 1)**2*(x - 2)**3"), x, -oo, oo)
    r = sp.sqrt(13)
    assert st.increasing == (((5 - r) / 6, 1), ((5 + r) / 6, oo))      # через x = 2 знак не меняется


# --- глобальные --------------------------------------------------------------------------

def test_1447_segment_with_corners():
    m, at_m, M, at_M = segment_extrema(F("Abs(x**2 - 3*x + 2)"), x, -10, 10)
    assert (m, set(at_m), M, set(at_M)) == (0, {1, 2}, 132, {-10})


def test_1448_max_on_both_ends():
    m, at_m, M, at_M = segment_extrema(F("x + 1/x"), x, sp.Rational(1, 100), 100)
    assert (m, set(at_m), M, set(at_M)) == (2, {1}, sp.Rational(10001, 100), {sp.Rational(1, 100), 100})


def test_1452_sup_attained_inf_not():
    inf, inf_at, sup, sup_at = bounds(F("(1 + x**2)/(1 + x**4)"), x, 0, oo)
    assert inf == 0 and not inf_at and same(sup, "(1 + sqrt(2))/2") and sup_at


def test_1455v_sequence():
    k, v = sequence_max(sp.sympify("n**(1/n)", locals={"n": n}), n, 1)
    assert k == 3 and same(v, "3**(1/3)")


# --- ввод «Сразу ответ» ------------------------------------------------------------------

@pytest.mark.parametrize("raw, want", [
    ("1/3; 1", (sp.Rational(1, 3), 1)), ("нет", ()), ("Нет", ()), ("-", ()), (" 2 ", (2,)),
    ("pi; 2*pi/3", (sp.pi, 2 * sp.pi / 3)), ("(5 - sqrt(13))/6", ((5 - sp.sqrt(13)) / 6,)),
])
def test_parse_points(raw, want):
    assert parse_points(raw) == want


@pytest.mark.parametrize("raw", ["", "1;;2", "x + 1", "1; abc"])
def test_parse_points_errors(raw):
    with pytest.raises(ParseError):
        parse_points(raw)


@pytest.mark.parametrize("raw, want", [
    ("(-1; 1)", ((-1, 1),)), ("(-oo; -1), (1; +oo)", ((-oo, -1), (1, oo))), ("[-1; 1]", ((-1, 1),)),
    ("(-∞; -1) ∪ (1; +∞)", ((-oo, -1), (1, oo))), ("R", ((-oo, oo),)), ("нет", ()),
    ("(-1; 0), (0; 1)", ((-1, 0), (0, 1))), ("(0; 2/ln(2))", ((0, 2 / sp.log(2)),)),
])
def test_parse_intervals(raw, want):
    assert parse_intervals(raw) == want


@pytest.mark.parametrize("raw", ["(-1, 1)", "(1; -1)", "(-1; 1", "-1; 1"])
def test_parse_intervals_errors(raw):
    """Внутри промежутка — «;» (запятая — между промежутками); левый конец меньше правого."""
    with pytest.raises(ParseError):
        parse_intervals(raw)


def test_check_points():
    want = (sp.Rational(1, 3), 1)
    assert check_points("1; 1/3", want).status == OK                     # порядок не важен
    assert check_points("0.333333333; 1", want).status == WRONG          # нужно точное значение
    v = check_points("1/3", want)
    assert v.status == WRONG and "не все" in v.note
    v = check_points("1/3; 1; 2", want)
    assert v.status == WRONG and "лишн" in v.note
    assert check_points("нет", ()).status == OK and check_points("1", ()).status == WRONG
    assert check_points("1;;", want).status == PARSE_ERROR


def test_check_intervals():
    want = ((-oo, -1), (1, oo))
    assert check_intervals("(1; +oo), (-oo; -1)", want).status == OK
    assert check_intervals("[1; +oo), (-oo; -1]", want).status == OK     # концы не важны
    assert check_intervals("(-oo; -1)", want).status == WRONG
    v = check_intervals("(-1; 1)", ((-1, 0), (0, 1)))
    assert v.status == WRONG and v.note                                   # объединять через точку разрыва нельзя
    assert check_intervals("(-1; 1", want).status == PARSE_ERROR


# --- шаблон --------------------------------------------------------------------------------

def raw(task, f, on, answer, number=1, params=None, var="x", **extra):
    params = params or {}
    return {"id": f"an_{task}", "topic": "analysis.extr", "source": f"Демидович, № {number}", "difficulty": "A",
            "var": var, "params": {k: v for k, (v, _) in params.items()},
            "analysis": {"task": task, "f": f, "on": on, **extra},
            "examples": [{"number": number, "params": {k: e for k, (_, e) in params.items()}, "answer": answer}]}


GOOD = {
    "mono": raw("mono", "2*x/(1 + x**2)", ["-oo", "oo"], {"inc": ["(-1; 1)"], "dec": ["(-oo; -1)", "(1; oo)"]}, 1270),
    "extr": raw("extr", "x*cbrt(x - 1)", ["-oo", "oo"], {"max": [], "min": ["3/4"]}, 1436),
    "segment": raw("segment", "x + 1/x", ["1/100", "100"], {"min": "2", "max": "10001/100"}, 1448),
    "sup": raw("sup", "(1 + x**2)/(1 + x**4)", ["0", "oo"], {"inf": "0", "sup": "(1 + sqrt(2))/2"}, 1452),
    "sequence": raw("sequence", "n**(1/n)", ["1", "oo"], {"n": 3, "value": "3**(1/3)"}, 1455, var="n"),
    "periodic": raw("extr", "cos(x) + cos(2*x)/2", ["0", "2*pi"], {"max": ["0", "pi"], "min": ["2*pi/3", "4*pi/3"]},
                    1440, period="2*pi"),
    "param": raw("extr", "(x - a)**4", ["-oo", "oo"], {"max": [], "min": ["1"]}, 1416, params={"a": ({"int": [1, 3]}, 1)}),
}


@pytest.mark.parametrize("key", sorted(GOOD))
def test_template_parses(key):
    t = parse_template(GOOD[key])
    assert t.analysis is not None and t.limit is None and t.analysis.task == GOOD[key]["analysis"]["task"]


def test_proof_template_uses_hand_written_choices():
    r = {"id": "an_proof", "topic": "analysis.mono", "difficulty": "C", "var": "x",
         "analysis": {"task": "proof", "f": "sin(x) - x + x**3/6", "on": ["0", "oo"]},
         "checkpoints": [{"type": "choice", "prompt": "Какую функцию исследуем?", "options": ["a", "b", "c", "d"],
                          "correct": ["a"], "hint": "…"}]}
    t = parse_template(r)
    assert t.analysis.task == "proof" and len(t.checkpoints) == 1


@pytest.mark.parametrize("patch", [
    {"analysis": {"task": "magic", "f": "x", "on": ["0", "1"]}},
    {"analysis": {"task": "segment", "f": "x", "on": ["0", "oo"]}},            # отрезок — оба конца конечны
    {"analysis": {"task": "extr", "f": "x", "on": ["0"]}},
    {"analysis": {"task": "extr", "f": "x + q", "on": ["-oo", "oo"]}},         # неизвестный параметр
    {"analysis": {"task": "extr", "f": "x", "on": ["1", "0"]}},
    {"limit": {"to": "0", "side": "both"}},                                    # предел и исследование вместе
    {"integrand": "x"},
])
def test_bad_template_rejected(patch):
    with pytest.raises(TemplateError):
        parse_template({**GOOD["extr"], **patch})


@pytest.mark.parametrize("curves", [["x", "y"], "x", [1]])
def test_bad_curves_rejected(curves):
    with pytest.raises(TemplateError):
        parse_template({**GOOD["mono"], "analysis": {**GOOD["mono"]["analysis"], "curves": ["x"]}})   # не proof
    r = {"id": "an_proof", "topic": "analysis.mono", "difficulty": "C", "var": "x",
         "analysis": {"task": "proof", "f": "sin(x)", "on": ["0", "oo"], "curves": curves},
         "checkpoints": [{"type": "choice", "prompt": "?", "options": ["a", "b"], "correct": ["a"], "hint": "…"}]}
    with pytest.raises(TemplateError):
        parse_template(r)
