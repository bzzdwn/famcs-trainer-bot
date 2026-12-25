"""Волна 0: 2 переменные (x, y) в check_expr, допуск tol в check_value, 5 разделов и новые темы в bot/topics.py."""
import copy

import pytest

from bot.flow import TrainSession
from bot.topics import (
    ANALYSIS, ANY_LEVEL, INTEGRALS, LIMITS, MIX, SECTION_NAMES, TOPIC_NAMES,
    available, mix_key, section_of, sections, topic_title,
)
from core.checker import (
    APPROX, FACTOR, OK, PARSE_ERROR, SIGN, WRONG,
    check_expr, check_value, check_with_timeout, shutdown_pool,
)
from core.generator import CheckpointInstance, Instance
from core.parser import ParseError, parse_answer, parse_trusted
from core.templates import parse_template
from tests.test_templates import VALID


# --- 1. Две переменные x, y в парсере и check_expr ------------------------------------------

def test_parse_two_vars():
    e = parse_answer("-(2x + y)/(x + 2y)", "x,y")
    assert {s.name for s in e.free_symbols} == {"x", "y"}
    e_tuple = parse_answer("-(2x + y)/(x + 2y)", ("x", "y"))
    assert e == e_tuple
    t = parse_trusted("-(2*x + y)/(x + 2*y)", "x,y")
    assert {s.name for s in t.free_symbols} == {"x", "y"}


def test_parse_two_vars_rejects_third():
    with pytest.raises(ParseError) as exc:
        parse_answer("x + y + z", "x,y")
    assert "x" in str(exc.value) and "y" in str(exc.value)


@pytest.mark.parametrize("user, expected", [
    ("-(2x + y)/(x + 2y)", "-(2*x + y)/(x + 2*y)"),
    ("(-2x - y)/(2y + x)", "-(2*x + y)/(x + 2*y)"),
    ("y*(1 - 2x)/(x^2 + 1)", "(y - 2*x*y)/(x**2 + 1)"),
    ("-y/x", "-(y)/(x)"),
    ("-cos(x)/sin(y)", "-cos(x)/sin(y)"),
])
@pytest.mark.parametrize("symbolic", [True, False])
def test_check_expr_two_vars_ok(user, expected, symbolic):
    assert check_expr(user, expected, var="x,y", symbolic=symbolic).status == OK


@pytest.mark.parametrize("user, status", [
    ("(2x + y)/(x + 2y)", SIGN),
    ("-2*(2x + y)/(x + 2y)", FACTOR),
    ("-(x + 2y)/(2x + y)", WRONG),
    ("-(2x + z)/(x + 2z)", PARSE_ERROR),
])
@pytest.mark.parametrize("symbolic", [True, False])
def test_check_expr_two_vars_mistakes(user, status, symbolic):
    assert check_expr(user, "-(2*x + y)/(x + 2*y)", var="x,y", symbolic=symbolic).status == status


def test_check_with_timeout_two_vars():
    try:
        v = check_with_timeout("expr", "-(2x + y)/(x + 2y)", "-(2*x + y)/(x + 2*y)", var="x,y")
        assert v.status == OK
    finally:
        shutdown_pool()


def test_train_session_two_vars_preview_and_check():
    cp = CheckpointInstance(
        type="expr", prompt="Найди y'(x)", hint=None, var="x,y", domain=(-3.0, 3.0),
        expected="-(2*x + y)/(x + 2*y)",
    )
    inst = Instance(template_id="diff_imp_test", params={}, integrand="",
                    statement_latex=r"x^2 + xy + y^2 = 1", checkpoints=(cp,))
    s = TrainSession(inst, seed=1, check=lambda k, u, e, v, d, **ex: check_expr(u, e, v, d), free_input=True)
    prev = s.preview("-(2x + y)/(x + 2y)")
    assert prev.ok and prev.latex
    out = s.answer_text("-(2x + y)/(x + 2y)")
    assert out.verdict.status == OK and s.finished


# --- 2. Допуск tol для приближённых вычислений в check_value --------------------------------

@pytest.mark.parametrize("user", ["1.0099", "1,0099", "1.00990", "1.03^(1/3)"])
def test_check_value_with_tol_ok(user):
    # 1.03**(1/3) ≈ 1.009901634
    assert check_value(user, "1.03**(1/3)", tol=1e-4).status == OK


def test_check_value_with_tol_outside_is_wrong_not_approx():
    v = check_value("1.0105", "1.03**(1/3)", tol=1e-4)
    assert v.status == WRONG


def test_check_value_with_tol_sign_error():
    assert check_value("-1.0099", "1.03**(1/3)", tol=1e-4).status == SIGN


def test_check_value_without_tol_still_returns_approx():
    # Прежнее поведение для точных пределов не сломано
    assert check_value("1.0099", "1.03**(1/3)").status == APPROX


def test_check_with_timeout_value_tol():
    try:
        v = check_with_timeout("value", "1.0099", "1.03**(1/3)", tol=1e-4)
        assert v.status == OK
    finally:
        shutdown_pool()


def test_train_session_passes_tol_to_checker():
    cp = CheckpointInstance(
        type="value", prompt="Вычисли с точностью 10^-4", hint=None, var="x",
        domain=(-3.0, 3.0), expected="1.03**(1/3)", tol=1e-4,
    )
    inst = Instance(template_id="taylor_approx_test", params={}, integrand="",
                    statement_latex=r"\sqrt[3]{1.03}", checkpoints=(cp,))
    s = TrainSession(inst, seed=1, check=lambda k, u, e, v, d, **ex: check_value(u, e, v, d, **ex))
    out = s.answer_text("1.0099")
    assert out.verdict.status == OK and s.finished


# --- 3. Расширение bot/topics.py на 7 разделов и новые темы ---------------------------------

def test_seven_sections_defined():
    from bot.topics import DEF_INTEGRAL, DIFF, SEQ_LIMITS, TAYLOR
    assert (SEQ_LIMITS, LIMITS, DIFF, INTEGRALS, TAYLOR, ANALYSIS, DEF_INTEGRAL) == (
        "seq_limits", "limits", "diff", "indef_integral", "taylor", "analysis", "def_integral",
    )
    assert list(SECTION_NAMES) == [SEQ_LIMITS, LIMITS, DIFF, INTEGRALS, TAYLOR, ANALYSIS, DEF_INTEGRAL]
    assert SECTION_NAMES[SEQ_LIMITS] == "Пределы последовательностей"
    assert SECTION_NAMES[LIMITS] == "Пределы функций"
    assert SECTION_NAMES[DIFF] == "Дифференцирование"
    assert SECTION_NAMES[INTEGRALS] == "Неопределённые интегралы"
    assert SECTION_NAMES[TAYLOR] == "Формула Тейлора"
    assert SECTION_NAMES[ANALYSIS] == "Исследование функции"
    assert SECTION_NAMES[DEF_INTEGRAL] == "Определённые интегралы"


EXPECTED_NEW_TOPICS = {
    "seq_limits.basic": "seq_limits",
    "limits.func": LIMITS,
    "limits.lhopital": LIMITS,
    "limits.continuity": LIMITS,
    "diff.basic": "diff",
    "diff.implicit": "diff",
    "diff.higher": "diff",
    "diff.point": "diff",
    "indef_integral.mixed": INTEGRALS,
    "taylor.zero": "taylor",
    "taylor.shift": "taylor",
    "taylor.apps": "taylor",
    "analysis.mono": ANALYSIS,
    "analysis.extr": ANALYSIS,
    "analysis.global": ANALYSIS,
    "analysis.convex": ANALYSIS,
    "analysis.asymptotes": ANALYSIS,
    "analysis.ineq": ANALYSIS,
    "def_integral.basic": "def_integral",
    "def_integral.apps": "def_integral",
    "def_integral.arc_length": "def_integral",
}


def test_new_topics_registered_and_mapped():
    for topic, sec in EXPECTED_NEW_TOPICS.items():
        assert topic in TOPIC_NAMES, f"нет темы {topic}"
        assert section_of(topic) == sec
        assert topic_title(topic) != topic
        assert section_of(mix_key(sec)) == sec
    assert TOPIC_NAMES["def_integral.arc_length"] == "Длина кривой"
    assert section_of(MIX) == INTEGRALS


def test_mixed_still_last_in_integrals():
    int_topics = [t for t in TOPIC_NAMES if t.startswith("indef_integral.")]
    assert int_topics[-1] == "indef_integral.mixed"


def test_empty_new_sections_hidden_until_populated():
    def toy(tid, topic):
        raw = copy.deepcopy(VALID)
        raw.update(id=tid, topic=topic, difficulty="A")
        return parse_template(raw)

    bank = {"t1": toy("t1", "diff.basic"), "t2": toy("t2", "indef_integral.basic"),
            "t3": toy("t3", "def_integral.basic")}
    assert sections(bank) == ["diff", INTEGRALS, "def_integral"]
    assert list(available(bank, "diff")) == ["diff.basic"]
    assert available(bank, "taylor") == {}
    assert available(bank, "seq_limits") == {}
    assert list(available(bank, "def_integral")) == ["def_integral.basic"]   # arc_length скрыта, пока пуста


def test_all_new_callbacks_fit_telegram_64_bytes():
    for topic in TOPIC_NAMES:
        assert len(f"next:{topic}:{ANY_LEVEL}".encode()) <= 64
        assert len(f"l:{topic}:{ANY_LEVEL}".encode()) <= 64
    for sec in SECTION_NAMES:
        assert len(f"next:{mix_key(sec)}:{ANY_LEVEL}".encode()) <= 64
