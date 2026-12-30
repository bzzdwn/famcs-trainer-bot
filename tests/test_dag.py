"""DAG-ветвление (id / next / branches), промежуточный context и шаги уровня A пределов последовательностей."""
from pathlib import Path

import pytest

from bot.flow import TrainSession
from bot.render import PNG_MAGIC, render_latex, render_options
from core.checker import OK, check_expr, check_value
from core.generator import build, check_example, generate
from core.templates import TemplateError, load_templates, parse_template

SEQ_PATH = Path(__file__).resolve().parent.parent / "data" / "templates" / "seq_limits.yaml"
MAX_BUTTON = 30


def _chk(kind, user, expected, var, domain, **extra):
    if kind == "value":
        return check_value(user, expected, var, domain, **extra)
    return check_expr(user, expected, var, domain)


# --- 1. Валидация DAG в core/templates.py ---------------------------------------------------

def _base_tpl(checkpoints):
    return {
        "id": "dag_test",
        "topic": "seq_limits.basic",
        "difficulty": "A",
        "var": "n",
        "statement": "n",
        "checkpoints": checkpoints,
    }


def test_dag_rejects_duplicate_id():
    tpl = _base_tpl([
        {"id": "a", "type": "choice", "options": ["1", "2"], "correct": ["1"]},
        {"id": "a", "type": "value", "expected": "1"},
    ])
    with pytest.raises(TemplateError, match="дубль id"):
        parse_template(tpl)


def test_dag_rejects_unknown_next():
    tpl = _base_tpl([
        {"type": "choice", "options": ["1", "2"], "correct": ["1"], "next": "missing"},
        {"type": "value", "expected": "1"},
    ])
    with pytest.raises(TemplateError, match="неизвестная цель"):
        parse_template(tpl)


def test_dag_rejects_unknown_branch_target():
    tpl = _base_tpl([
        {"type": "choice", "options": ["1", "2"], "correct": ["1"], "branches": {"1": "nope"}},
        {"type": "value", "expected": "1"},
    ])
    with pytest.raises(TemplateError, match="неизвестная цель"):
        parse_template(tpl)


def test_dag_rejects_branches_on_non_choice():
    tpl = _base_tpl([
        {"type": "value", "expected": "1", "branches": {"1": "end"}},
        {"id": "end", "type": "value", "expected": "2"},
    ])
    with pytest.raises(TemplateError, match="branches"):
        parse_template(tpl)


def test_dag_rejects_branch_key_not_in_correct():
    tpl = _base_tpl([
        {"type": "choice", "options": ["1", "2"], "correct": ["1"], "branches": {"2": "end"}},
        {"id": "end", "type": "value", "expected": "1"},
    ])
    with pytest.raises(TemplateError, match="correct"):
        parse_template(tpl)


def test_dag_rejects_cycle_via_next():
    tpl = _base_tpl([
        {"id": "s1", "type": "choice", "options": ["1", "2"], "correct": ["1"], "next": "s2"},
        {"id": "s2", "type": "choice", "options": ["1", "2"], "correct": ["1"], "next": "s1"},
    ])
    with pytest.raises(TemplateError, match="цикл"):
        parse_template(tpl)


def test_dag_rejects_cycle_via_branches():
    tpl = _base_tpl([
        {"id": "s1", "type": "choice", "options": ["1", "2"], "correct": ["1"], "branches": {"1": "s2"}},
        {"id": "s2", "type": "choice", "options": ["1", "2"], "correct": ["1"], "branches": {"1": "s1"}},
    ])
    with pytest.raises(TemplateError, match="цикл"):
        parse_template(tpl)


# --- 2. Поведение TrainSession на вложенных ветках и частичном слиянии ----------------------

def test_dag_nested_and_partial_convergence():
    raw = _base_tpl([
        {
            "id": "root",
            "type": "choice",
            "options": ["A", "B", "C"],
            "correct": ["A", "B", "C"],
            "branches": {"A": "sub", "B": "mid", "C": "end"},
        },
        {
            "id": "sub",
            "type": "choice",
            "options": ["X", "Y"],
            "correct": ["X", "Y"],
            "branches": {"X": "mid", "Y": "end"},
        },
        {"id": "mid", "type": "choice", "options": ["M", "N"], "correct": ["M"], "next": "end"},
        {"id": "end", "type": "value", "expected": "42"},
    ])
    tpl = parse_template(raw)
    inst = generate(tpl, 0)

    # Путь A → X → mid → end (4 шага)
    s1 = TrainSession(inst, seed=1, check=_chk)
    assert s1.answer_button(s1.current().options.index("A")).verdict.status == OK
    assert s1.answer_button(s1.current().options.index("X")).verdict.status == OK
    assert s1.answer_button(s1.current().options.index("M")).verdict.status == OK
    assert s1.answer_text("42").verdict.status == OK
    assert s1.finished and s1.summary().total == 4 and s1.summary().first_try == 4

    # Путь C → end (2 шага)
    s2 = TrainSession(inst, seed=1, check=_chk)
    assert s2.answer_button(s2.current().options.index("C")).verdict.status == OK
    assert s2.current().cp_type == "value"
    assert s2.answer_text("42").verdict.status == OK
    assert s2.finished and s2.summary().total == 2 and s2.summary().first_try == 2


def test_dag_reveal_on_fork_enters_default_branch():
    raw = _base_tpl([
        {
            "id": "root",
            "type": "choice",
            "options": ["A", "B", "W"],
            "correct": ["A", "B"],
            "branches": {"A": "path_a", "B": "path_b"},
        },
        {"id": "path_b", "type": "choice", "options": ["okB", "no"], "correct": ["okB"], "next": "end"},
        {"id": "path_a", "type": "choice", "options": ["okA", "no"], "correct": ["okA"], "next": "end"},
        {"id": "end", "type": "value", "expected": "5"},
    ])
    tpl = parse_template(raw)
    inst = generate(tpl, 0)
    s = TrainSession(inst, seed=1, check=_chk)
    out = s.reveal()
    assert out.moved_on and s.current().idx == 2  # path_a — первая цель в correct


# --- 3. Три шаблона уровня A пределов последовательностей -----------------------------------

def test_seq_rat_quad_steps_and_context():
    bank = load_templates(SEQ_PATH)
    tpl = bank["seq_rat_quad_01"]
    check_example(tpl, tpl.examples[0])
    inst = build(tpl, {"a": 3, "b": 5})
    assert inst.steps is True and inst.direct is True

    # direct=True: сразу ответ без context
    sd = TrainSession(inst, seed=1, check=_chk, direct=True)
    assert sd.current().kind == "input" and sd.current().context is None

    # По шагам: тип → степень n² → value с картинкой context
    s = TrainSession(inst, seed=1, check=_chk)
    assert s.answer_button(s.current().options.index("∞/∞")).verdict.status == OK
    assert s.answer_button(s.current().options.index("На n²")).verdict.status == OK
    p = s.current()
    assert p.kind == "input" and p.context is not None
    assert render_latex(p.context).startswith(PNG_MAGIC)
    assert s.answer_text("3/5").verdict.status == OK
    assert s.finished and s.summary().total == 3 and s.summary().first_try == 3


@pytest.mark.parametrize("branch_opt, expect_label, expect_total", [
    ("Второй замечательный предел", r"\frac{2}{n} \cdot 3n", 4),
    ("Переход к e^(bₙ · ln aₙ)", r"e^{\lim_{n \to \infty} \left(3n \cdot \frac{2}{n}\right)}", 5),
])
def test_seq_exp_basic_both_branches(branch_opt, expect_label, expect_total):
    bank = load_templates(SEQ_PATH)
    tpl = bank["seq_exp_basic_01"]
    check_example(tpl, tpl.examples[0])
    inst = build(tpl, {"a": 2, "b": 3})
    assert inst.steps is True and inst.direct is True

    s = TrainSession(inst, seed=1, check=_chk)
    assert s.answer_button(s.current().options.index("1^∞")).verdict.status == OK
    p2 = s.current()
    assert all(len(o) <= MAX_BUTTON for o in p2.options)
    assert s.answer_button(p2.options.index(branch_opt)).verdict.status == OK

    p3 = s.current()
    if p3.cp_type == "choice":
        # Ветка exp_ln: сначала e^(bn·ln(1+a/n)) и выбор следующего шага без подсказки в условии
        assert p3.context is not None and render_latex(p3.context).startswith(PNG_MAGIC)
        assert all(len(o) <= MAX_BUTTON for o in p3.options)
        assert s.answer_button(p3.options.index("Замена ln(1 + αₙ) ~ αₙ")).verdict.status == OK
        p3 = s.current()

    assert p3.kind == "buttons" and p3.formulas is True
    assert expect_label in p3.options
    assert render_options(list(p3.options), head=p3.context).startswith(PNG_MAGIC)
    assert s.answer_button(p3.options.index(expect_label)).verdict.status == OK

    p4 = s.current()
    assert p4.kind == "input" and p4.context is not None
    assert render_latex(p4.context).startswith(PNG_MAGIC)
    assert s.answer_text("e^6").verdict.status == OK
    assert s.finished and s.summary().total == expect_total and s.summary().first_try == expect_total


def test_seq_sqrt_diff_steps_and_context():
    bank = load_templates(SEQ_PATH)
    tpl = bank["seq_sqrt_diff_01"]
    check_example(tpl, tpl.examples[0])
    inst = build(tpl, {"a": 4})

    s = TrainSession(inst, seed=1, check=_chk)
    assert s.answer_button(s.current().options.index("∞ − ∞")).verdict.status == OK
    p2 = s.current()
    assert p2.kind == "buttons" and p2.formulas is True and len(p2.options) == 4
    assert render_options(list(p2.options)).startswith(PNG_MAGIC)
    right_lbl = p2.options[next(iter(s._buttons[p2.idx][2]))]
    assert s.answer_button(p2.options.index(right_lbl)).verdict.status == OK

    p3 = s.current()
    assert p3.kind == "input" and p3.context is not None
    assert render_latex(p3.context).startswith(PNG_MAGIC)
    assert s.answer_text("0").verdict.status == OK
    assert s.finished and s.summary().total == 3 and s.summary().first_try == 3
