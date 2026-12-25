"""Волна 1: общие шаблоны (без integrand), подсказки answer_hints, банк пределов посл., пределов функций и непрерывности."""
from pathlib import Path

import pytest

from bot.flow import TrainSession
from bot.render import PNG_MAGIC, render_latex
from core.checker import OK, WRONG, check_expr, check_value
from core.generator import build, check_example, generate
from core.hints import answer_hints
from core.templates import TemplateError, load_templates, parse_template

ROOT = Path(__file__).resolve().parent.parent / "data" / "templates"
WAVE1_FILES = ("seq_limits.yaml", "func_limits.yaml", "continuity.yaml")
MAX_BUTTON = 30


# --- 1. Движок: общие шаблоны без integrand / limit / analysis ------------------------------

GENERIC_VALUE_RAW = {
    "id": "gen_seq_test",
    "topic": "seq_limits.basic",
    "source": "Колода A, A-01",
    "difficulty": "A",
    "var": "n",
    "params": {"a": {"int": [2, 5]}, "b": {"int": [2, 5]}},
    "statement": r"\lim_{n \to \infty} \frac{{{a}}n^2 + 2n - 1}{{{b}}n^2 - n + 4}",
    "task_text": "Вычисли предел последовательности",
    "checkpoints": [
        {
            "type": "value",
            "prompt": "Введи значение предела",
            "expected": "a/b",
            "hint": "Раздели числитель и знаменатель на старшую степень n².",
            "traps": {"0": "Степени числителя и знаменателя равны, предел не 0."},
        },
    ],
    "examples": [{"number": "A-01", "params": {"a": 3, "b": 5}, "answer": "3/5"}],
}

GENERIC_CHOICE_RAW = {
    "id": "gen_cont_test",
    "topic": "limits.continuity",
    "source": "Колода B, B3-03",
    "difficulty": "B",
    "var": "x",
    "statement": r"f(x) = \frac{1}{1 - e^{1/x}}",
    "task_text": "Классифицируй точку разрыва x = 0",
    "checkpoints": [
        {
            "type": "choice",
            "prompt": "Какой тип разрыва в x = 0?",
            "options": ["Устранимый разрыв", "Разрыв 1-го рода", "Разрыв 2-го рода", "Функция непрерывна"],
            "correct": ["Разрыв 1-го рода"],
            "hint": "Найди односторонние пределы при x → 0− и x → 0+.",
        },
    ],
    "examples": [{"number": "B3-03", "params": {}, "answer": "Разрыв 1-го рода"}],
}


def test_parse_and_build_generic_value_template():
    tpl = parse_template(GENERIC_VALUE_RAW)
    assert tpl.integrand == "" and tpl.limit is None and tpl.analysis is None
    inst = generate(tpl, seed=0)
    assert inst.steps is False and inst.direct is True
    assert inst.task_text == "Вычисли предел последовательности"
    assert len(inst.checkpoints) == 1 and inst.checkpoints[0].type == "value"
    assert render_latex(inst.statement_latex).startswith(PNG_MAGIC)
    check_example(tpl, tpl.examples[0])


def test_parse_and_build_generic_choice_template():
    tpl = parse_template(GENERIC_CHOICE_RAW)
    inst = generate(tpl, seed=0)
    assert inst.steps is True and inst.direct is False
    assert len(inst.checkpoints) == 1 and inst.checkpoints[0].type == "choice"
    assert render_latex(inst.statement_latex).startswith(PNG_MAGIC)
    check_example(tpl, tpl.examples[0])


def test_generic_example_wrong_answer_fails_check():
    bad = {**GENERIC_VALUE_RAW, "examples": [{"number": "A-01", "params": {"a": 3, "b": 5}, "answer": "5/3"}]}
    tpl = parse_template(bad)
    with pytest.raises(Exception):
        check_example(tpl, tpl.examples[0])


def test_generic_template_requires_statement():
    bad = {k: v for k, v in GENERIC_VALUE_RAW.items() if k != "statement"}
    with pytest.raises(TemplateError):
        parse_template(bad)


def test_generic_answer_hints_and_session():
    tpl = parse_template(GENERIC_VALUE_RAW)
    inst = build(tpl, {"a": 3, "b": 5})
    hints = answer_hints(inst, direct=True)
    assert len(hints) == 1 and "n²" in hints[0].text and hints[0].last

    def chk(k, u, e, v, d, **ex):
        return check_value(u, e, v, d, **ex)

    s = TrainSession(inst, seed=1, check=chk, direct=True)
    h = s.take_hint()
    assert h is not None and "n²" in h.text
    bad = s.answer_text("0")
    assert bad.verdict.status == WRONG and bad.verdict.note
    ok = s.answer_text("3/5")
    assert ok.verdict.status == OK and s.finished


def test_generic_expr_two_vars_in_yaml():
    raw = {
        "id": "gen_imp_test",
        "topic": "diff.implicit",
        "difficulty": "A",
        "var": "x,y",
        "statement": r"x^2 + y^2 = 9",
        "task_text": "Найди y'_x",
        "checkpoints": [
            {"type": "expr", "prompt": "Введи y'_x", "expected": "-x/y", "hint": "Дифференцируй по x."},
        ],
        "examples": [{"number": "A-10", "params": {}, "answer": "-x/y"}],
    }
    tpl = parse_template(raw)
    inst = generate(tpl, seed=0)
    assert inst.checkpoints[0].var == "x,y"
    check_example(tpl, tpl.examples[0])
    assert check_expr("-x/y", inst.checkpoints[0].expected, var="x,y").status == OK


# --- 2. Банк Волны 1 (seq_limits, func_limits, continuity) ----------------------------------

def _wave1_templates():
    bank = {}
    for name in WAVE1_FILES:
        path = ROOT / name
        assert path.exists(), f"нет файла {path}"
        bank.update(load_templates(path))
    return bank


def test_wave1_files_exist_and_counts():
    bank = _wave1_templates()
    by_topic: dict[str, int] = {}
    for t in bank.values():
        by_topic[t.topic] = by_topic.get(t.topic, 0) + 1
    assert by_topic.get("seq_limits.basic", 0) >= 17
    assert by_topic.get("limits.func", 0) >= 14
    assert by_topic.get("limits.continuity", 0) >= 10
    assert len(bank) >= 41


def test_wave1_bank_loads_with_full_bank():
    full = load_templates(ROOT)
    for t in _wave1_templates().values():
        assert t.id in full


def test_wave1_all_templates_valid():
    bank = _wave1_templates()
    for tid, tpl in sorted(bank.items()):
        assert tpl.examples, f"{tid}: нет examples"
        for ex in tpl.examples:
            check_example(tpl, ex)
        step_counts = set()
        for seed in range(12):
            inst = generate(tpl, seed)
            step_counts.add(len(inst.checkpoints))
            if seed == 0:
                png = render_latex(inst.statement_latex)
                assert png.startswith(PNG_MAGIC), f"{tid}: невалидный PNG"
                for cp in inst.checkpoints:
                    if cp.type == "choice":
                        for opt in cp.options:
                            assert len(opt) <= MAX_BUTTON, f"{tid}: кнопка «{opt}» > {MAX_BUTTON} симв."
                    elif cp.type == "value":
                        assert check_value(cp.expected, cp.expected, tol=cp.tol).status == OK, f"{tid}: value self-check"
                if inst.direct:
                    answer_hints(inst, direct=True)
        assert len(step_counts) == 1, f"{tid}: разное число шагов {step_counts}"
