"""Волна 2: одиночный expr в TrainSession (direct=True), банк раздела diff (47 задач)."""
from pathlib import Path

import pytest

from bot.flow import TrainSession
from bot.render import PNG_MAGIC, render_latex
from core.checker import OK, SIGN, check_expr, check_value
from core.generator import check_example, generate
from core.hints import answer_hints
from core.templates import load_templates, parse_template

ROOT = Path(__file__).resolve().parent.parent / "data" / "templates"
WAVE2_FILES = ("diff_basic.yaml", "diff_implicit.yaml", "diff_higher.yaml", "diff_point.yaml")
MAX_BUTTON = 30


# --- 1. TrainSession: одиночный expr (без дистракторов) работает как финальный ввод в direct=True ---

def test_train_session_single_expr_direct_mode():
    raw = {
        "id": "diff_expr_direct_test",
        "topic": "diff.implicit",
        "difficulty": "A",
        "var": "x,y",
        "statement": "x^2 + y^2 = 9",
        "task_text": "Найди y'_x",
        "checkpoints": [
            {"type": "expr", "prompt": "Введи y'_x", "expected": "-x/y", "hint": "Дифференцируй обе части по x."},
        ],
        "examples": [{"number": "A-10", "params": {}, "answer": "-x/y"}],
    }
    tpl = parse_template(raw)
    inst = generate(tpl, seed=0)
    assert inst.steps is False and inst.direct is True

    def chk(k, u, e, v, d, **ex):
        return check_expr(u, e, v, d)

    # Даже при free_input=False (уровень A) одиночный expr без дистракторов — ввод текстом, не кнопки
    s = TrainSession(inst, seed=1, check=chk, free_input=False, direct=True)
    p = s.current()
    assert p.kind == "input" and p.cp_type == "expr"
    prev = s.preview("-x/y")
    assert prev.ok and prev.latex
    bad = s.answer_text("x/y")
    assert bad.verdict.status == SIGN
    h = s.take_hint()
    assert h is not None and "Дифференцируй" in h.text
    ok = s.answer_text("-x/y")
    assert ok.verdict.status == OK and s.finished


# --- 2. Банк Волны 2 (diff.basic, diff.implicit, diff.higher, diff.point) --------------------

def _wave2_templates():
    bank = {}
    for name in WAVE2_FILES:
        path = ROOT / name
        assert path.exists(), f"нет файла {path}"
        bank.update(load_templates(path))
    return bank


def test_wave2_files_exist_and_counts():
    bank = _wave2_templates()
    by_topic: dict[str, int] = {}
    for t in bank.values():
        by_topic[t.topic] = by_topic.get(t.topic, 0) + 1
    assert by_topic.get("diff.basic", 0) >= 15
    assert by_topic.get("diff.implicit", 0) >= 10
    assert by_topic.get("diff.higher", 0) >= 15
    assert by_topic.get("diff.point", 0) >= 7
    assert len(bank) >= 47


def test_wave2_bank_loads_with_full_bank():
    full = load_templates(ROOT)
    for t in _wave2_templates().values():
        assert t.id in full


def test_wave2_all_templates_valid():
    bank = _wave2_templates()

    def dummy_check(k, u, e, v, d, **ex):
        return check_value(u, e, v, d, **ex) if k == "value" else check_expr(u, e, v, d)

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
                    elif cp.type == "expr":
                        assert check_expr(cp.expected, cp.expected, var=cp.var, domain=cp.domain,
                                          symbolic=False).status == OK, f"{tid}: expr numeric self-check"
                if inst.direct:
                    TrainSession(inst, seed=1, check=dummy_check, free_input=False, direct=True)
                    answer_hints(inst, direct=True)
                if inst.steps:
                    TrainSession(inst, seed=1, check=dummy_check, free_input=False, direct=False)
        assert len(step_counts) == 1, f"{tid}: разное число шагов {step_counts}"
