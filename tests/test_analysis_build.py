"""Исследование функции, этап 1: генератор шагов. По шагам — кнопки, «Сразу ответ» — ввод (direct_only)."""
import copy

import pytest
import sympy as sp

from core.generator import GenerationError, build, check_example, generate, self_check
from core.templates import parse_template
from tests.test_analysis import GOOD, raw

TPL = {k: parse_template(v) for k, v in GOOD.items()}

ROLES = {   # шаги «По шагам» → финалы «Сразу ответ» (direct_only)
    "mono": (("deriv", "crit", "signs", "mono"), ("inc", "dec")),
    "extr": (("deriv", "crit", "signs", "classify"), ("max", "min")),
    "segment": (("deriv", "crit", "values", "extrema"), ("min", "max")),
    "sup": (("deriv", "crit", "ends", "bounds"), ("inf", "sup")),
    "sequence": (("aux", "deriv", "crit", "compare", "answer"), ("value",)),
}
DIRECT_TYPE = {("mono", "inc"): "intervals", ("mono", "dec"): "intervals", ("extr", "max"): "points",
               ("extr", "min"): "points", ("segment", "min"): "value", ("segment", "max"): "value",
               ("sup", "inf"): "value", ("sup", "sup"): "value", ("sequence", "value"): "value"}


def inst(key, seed=0):
    return generate(TPL[key], seed)


def roles(i):
    steps = tuple(c.role for c in i.checkpoints if not c.direct_only)
    finals = tuple(c.role for c in i.checkpoints if c.direct_only)
    return steps, finals


# --- структура ------------------------------------------------------------------------------

@pytest.mark.parametrize("key", ["mono", "extr", "segment", "sup", "sequence", "periodic", "param"])
def test_roles(key):
    task = TPL[key].analysis.task
    assert roles(inst(key)) == ROLES[task]


@pytest.mark.parametrize("key", sorted(GOOD))
def test_direct_finals_are_inputs(key):
    task = TPL[key].analysis.task
    for c in inst(key).checkpoints:
        if c.direct_only:
            assert c.type == DIRECT_TYPE[task, c.role] and c.expected is not None


@pytest.mark.parametrize("key", sorted(GOOD))
def test_steps_are_buttons_with_one_right_option(key):
    for c in inst(key).checkpoints:
        if c.direct_only:
            continue
        if c.role == "deriv":                       # f′ — формулы: эталон + 3 дистрактора
            assert c.type == "expr" and len(set(c.distractors)) == 3 and c.expected not in c.distractors
        elif c.type == "multi":                     # подозрительные точки — галочки (tests/test_multi.py)
            assert c.correct and set(c.correct) <= set(c.options) and set(c.labels) == set(c.options)
        else:
            assert c.type == "choice" and len(set(c.options)) == 4 and len(c.correct) == 1 and c.correct[0] in c.options
            assert c.labels and set(c.labels) == set(c.options)          # варианты — LaTeX, рисуем картинкой
        assert c.hint


def test_statement_and_params():
    """(x − a)⁴: точка минимума — a; points хранятся строкой «x₁; x₂»."""
    for seed in range(6):
        i = inst("param", seed)
        a = i.params["a"]
        assert a in (1, 2, 3) and i.statement_latex
        mins = next(c for c in i.checkpoints if c.role == "min")
        assert [sp.sympify(s) for s in mins.expected.split(";")] == [a]


def test_deterministic_build():
    a = build(TPL["extr"], {})
    assert a == build(TPL["extr"], {})


# --- неверные варианты — типичные ошибки ----------------------------------------------------

def opts(i, role):
    c = next(c for c in i.checkpoints if c.role == role)
    return c, [c.labels[o] for o in c.options if o not in c.correct]


def test_1436_crit_nondiff_point_is_right():
    c = next(c for c in inst("extr").checkpoints if c.role == "crit")
    assert "x = 1" in {c.labels[k] for k in c.correct}       # f′ не существует в x = 1 — её тоже отмечают


def test_1448_crit_trap_takes_point_outside_segment():
    c, wrong = opts(inst("segment"), "crit")
    assert "x = −1" in wrong


def test_1431_classify_trap_extremum_at_odd_root():
    t = parse_template(raw("extr", "x*(x - 1)**2*(x - 2)**3", ["-oo", "oo"],
                           {"max": ["1"], "min": ["(5 - sqrt(13))/6", "(5 + sqrt(13))/6"]}, 1431))
    c, wrong = opts(generate(t, 0), "classify")
    right = c.labels[c.correct[0]]
    assert "2" in right and any(w != right for w in wrong)
    assert len({c.labels[o] for o in c.options}) == 4


def test_1440_points_in_window():
    c = next(c for c in inst("periodic").checkpoints if c.role == "max")
    assert c.type == "points" and {sp.sympify(s) for s in c.expected.split(";")} == {0, sp.pi}


def test_segment_values_step_lists_ends():
    c = next(c for c in inst("segment").checkpoints if c.role == "values")
    right = c.labels[c.correct[0]]
    assert "100" in right and "2" in right                    # значения на концах и в x = 1


# --- самопроверка по книге ------------------------------------------------------------------

@pytest.mark.parametrize("key", sorted(GOOD))
def test_book_answer_matches(key):
    t = TPL[key]
    self_check(t, t.examples[0].params)
    check_example(t, t.examples[0])


@pytest.mark.parametrize("key, bad", [
    ("mono", {"inc": ["(-1; 2)"], "dec": ["(-oo; -1)", "(1; oo)"]}),
    ("extr", {"max": ["1"], "min": ["3/4"]}),                  # x = 1 — не экстремум
    ("segment", {"min": "2", "max": "100"}),
    ("sup", {"inf": "1", "sup": "(1 + sqrt(2))/2"}),
    ("sequence", {"n": 2, "value": "sqrt(2)"}),
])
def test_wrong_book_answer_caught(key, bad):
    r = copy.deepcopy(GOOD[key])
    r["examples"][0]["answer"] = bad
    t = parse_template(r)
    with pytest.raises(GenerationError):
        check_example(t, t.examples[0])


def test_proof_has_no_direct_mode():
    r = {"id": "an_proof", "topic": "analysis.mono", "difficulty": "C", "var": "x",
         "analysis": {"task": "proof", "f": "sin(x) - x + x**3/6", "on": ["0", "oo"]},
         "checkpoints": [{"type": "choice", "prompt": "?", "options": ["a", "b", "c", "d"], "correct": ["a"], "hint": "…"}]}
    i = generate(parse_template(r), 0)
    assert [c.type for c in i.checkpoints] == ["choice"] and not any(c.direct_only for c in i.checkpoints)


PROOF = {"id": "an_proof", "topic": "analysis.mono", "difficulty": "C", "var": "x",
         "statement": r"x-\frac{x^{3}}{6}<\sin x<x",
         "analysis": {"task": "proof", "f": "sin(x) - x + x**3/6", "on": ["0", "oo"]},
         "checkpoints": [{"type": "choice", "prompt": "?", "options": ["a", "b", "c", "d"], "correct": ["a"], "hint": "…"}]}


def test_proof_statement_from_template_and_no_direct():
    i = generate(parse_template(PROOF), 0)
    assert r"\sin x<x" in i.statement_latex and not i.direct
    assert inst("extr").direct


def test_yaml_bare_on_key():
    """В YAML 1.1 голое `on:` читается как True — шаблон всё равно разбирается."""
    import yaml
    r = yaml.safe_load("id: an_x\ntopic: analysis.extr\ndifficulty: A\nvar: x\n"
                       "analysis: {task: extr, f: 'x**2', on: ['-oo', 'oo']}\n")
    assert parse_template(r).analysis.on == ("-oo", "oo")


@pytest.mark.parametrize("f, on, period, window", [
    ("cos(x) + cos(2*x)/2", ["0", "2*pi"], "2*pi", "[0; 2π)"),                # 1440
    ("x + sin(x)", ["-oo", "oo"], "2*pi", "[0; 2π)"),                         # 1272: f′ = 1 + cos x
    ("x + sin(2*x)/2", ["-oo", "oo"], "pi", "[0; π)"),
])
def test_periodic_crit_prompt_names_window(f, on, period, window):
    """cos x = −1 — это π + 2πk: в вопросе сказано, на каком промежутке ищем точки."""
    t = parse_template(raw("mono", f, on, {"inc": ["(-oo; oo)"], "dec": []}, 1, period=period))
    c = next(c for c in generate(t, 0).checkpoints if c.role == "crit")
    assert window in c.prompt and "период" in c.prompt


def test_non_periodic_crit_prompt_unchanged():
    c = next(c for c in inst("extr").checkpoints if c.role == "crit")
    assert c.prompt == "Отметь все точки, подозрительные на экстремум"


def test_periodic_direct_prompts_name_window():
    """1272: в «Сразу ответ» сказано, где искать промежутки и что вся прямая — это R; 1440: точки на [0; 2π)."""
    t = parse_template(raw("mono", "x + sin(2*x)/2", ["-oo", "oo"], {"inc": ["(-oo; oo)"], "dec": []}, 1272,
                           period="pi"))
    i = generate(t, 0)
    for role in ("inc", "dec", "mono"):
        c = next(c for c in i.checkpoints if c.role == role)
        assert "[0; π)" in c.prompt and "R" in c.prompt, (role, c.prompt)
    i = inst("periodic")
    for role in ("max", "min", "classify"):
        c = next(c for c in i.checkpoints if c.role == role)
        assert "[0; 2π)" in c.prompt and "период" in c.prompt, (role, c.prompt)


def test_non_periodic_direct_prompts_unchanged():
    i = inst("mono")
    assert next(c for c in i.checkpoints if c.role == "inc").prompt == "Промежутки возрастания"
    assert next(c for c in inst("extr").checkpoints if c.role == "max").prompt == "Точки максимума"
