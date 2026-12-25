"""Волна 4: определённые интегралы (25 задач) и недостающие неопределённые (15 задач)."""
from pathlib import Path

from bot.flow import TrainSession
from bot.render import PNG_MAGIC, render_latex
from core.checker import OK, check_antiderivative, check_expr, check_value
from core.generator import check_example, generate
from core.hints import answer_hints
from core.templates import load_templates

ROOT = Path(__file__).resolve().parent.parent / "data" / "templates"
WAVE4_FILES = ("def_integral.yaml", "indef_extra.yaml")
MAX_BUTTON = 30


def _wave4_templates():
    bank = {}
    for name in WAVE4_FILES:
        path = ROOT / name
        assert path.exists(), f"нет файла {path}"
        bank.update(load_templates(path))
    return bank


def test_wave4_files_exist_and_counts():
    bank = _wave4_templates()
    def_cnt = sum(1 for t in bank.values() if t.topic == "def_integral.basic")
    indef_cnt = sum(1 for t in bank.values() if t.topic.startswith("indef_integral."))
    assert def_cnt >= 25
    assert indef_cnt >= 15
    assert len(bank) >= 40


def test_wave4_bank_loads_with_full_bank():
    full = load_templates(ROOT)
    for t in _wave4_templates().values():
        assert t.id in full


def test_wave4_all_templates_valid():
    bank = _wave4_templates()

    def dummy_check(k, u, e, v, d, **ex):
        if k == "antiderivative":
            return check_antiderivative(u, e, v, d)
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
                    elif cp.type == "antiderivative":
                        assert check_antiderivative(f"{cp.reference} + C", inst.integrand, var=cp.var,
                                                    domain=cp.domain, symbolic=False).status == OK, f"{tid}: F' != f"
                if inst.direct:
                    TrainSession(inst, seed=1, check=dummy_check, free_input=False, direct=True)
                    answer_hints(inst, direct=True)
                if inst.steps:
                    TrainSession(inst, seed=1, check=dummy_check, free_input=False, direct=False)
        assert len(step_counts) == 1, f"{tid}: разное число шагов {step_counts}"
