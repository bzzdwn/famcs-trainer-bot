"""Волна 3: банк раздела taylor (29 задач: разложения в 0, в x0, пределы и приближения с tol)."""
from pathlib import Path

from bot.flow import TrainSession
from bot.render import PNG_MAGIC, render_latex
from core.checker import OK, check_expr, check_value
from core.generator import check_example, generate
from core.hints import answer_hints
from core.templates import load_templates

ROOT = Path(__file__).resolve().parent.parent / "data" / "templates"
WAVE3_FILES = ("taylor_zero.yaml", "taylor_shift.yaml", "taylor_apps.yaml")
MAX_BUTTON = 30


def _wave3_templates():
    bank = {}
    for name in WAVE3_FILES:
        path = ROOT / name
        assert path.exists(), f"нет файла {path}"
        bank.update(load_templates(path))
    return bank


def test_wave3_files_exist_and_counts():
    bank = _wave3_templates()
    by_topic: dict[str, int] = {}
    for t in bank.values():
        by_topic[t.topic] = by_topic.get(t.topic, 0) + 1
    assert by_topic.get("taylor.zero", 0) >= 17
    assert by_topic.get("taylor.shift", 0) >= 4
    assert by_topic.get("taylor.apps", 0) >= 8
    assert len(bank) >= 29


def test_wave3_bank_loads_with_full_bank():
    full = load_templates(ROOT)
    for t in _wave3_templates().values():
        assert t.id in full


def test_wave3_all_templates_valid():
    bank = _wave3_templates()

    def dummy_check(k, u, e, v, d, **ex):
        return check_value(u, e, v, d, **ex) if k == "value" else check_expr(u, e, v, d)

    approx_count = 0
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
                        if cp.tol is not None:
                            approx_count += 1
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
    assert approx_count >= 4, "ожидаются задачи на приближённые вычисления с tol"
