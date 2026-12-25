"""Волна 5 (финал): выпуклость/перегиб, асимптоты, неравенства + комбинированные из C (31 задача → 196/196)."""
from pathlib import Path

from bot.flow import TrainSession
from bot.render import PNG_MAGIC, render_latex
from core.checker import OK, _CHECKS, check_expr, check_value
from core.generator import check_example, generate
from core.hints import answer_hints
from core.templates import load_templates

ROOT = Path(__file__).resolve().parent.parent / "data" / "templates"
WAVE5_FILES = ("analysis_extra.yaml", "def_integral_apps.yaml", "func_limits_extra.yaml")
ALL_NEW_FILES = (
    "seq_limits.yaml", "func_limits.yaml", "continuity.yaml",
    "diff_basic.yaml", "diff_implicit.yaml", "diff_higher.yaml", "diff_point.yaml",
    "taylor_zero.yaml", "taylor_shift.yaml", "taylor_apps.yaml",
    "def_integral.yaml", "indef_extra.yaml",
    *WAVE5_FILES,
)
MAX_BUTTON = 30


def _wave5_templates():
    bank = {}
    for name in WAVE5_FILES:
        path = ROOT / name
        assert path.exists(), f"нет файла {path}"
        bank.update(load_templates(path))
    return bank


def test_wave5_files_exist_and_total_196():
    bank = _wave5_templates()
    assert len(bank) == 31
    topics = {t.topic for t in bank.values()}
    assert {"analysis.convex", "analysis.asymptotes", "analysis.ineq", "def_integral.apps"} <= topics

    total_new = {}
    for name in ALL_NEW_FILES:
        total_new.update(load_templates(ROOT / name))
    assert len(total_new) == 196, f"ожидалось ровно 196 новых задач, получено {len(total_new)}"


def test_wave5_bank_loads_with_full_bank():
    full = load_templates(ROOT)
    for t in _wave5_templates().values():
        assert t.id in full


def test_wave5_all_templates_valid():
    bank = _wave5_templates()

    def dummy_check(k, u, e, v, d, **ex):
        if k in _CHECKS:
            return _CHECKS[k](u, e, v, d, **ex)
        return check_expr(u, e, v, d)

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
                    elif cp.type in ("points", "intervals"):
                        assert _CHECKS[cp.type](cp.expected or "нет", cp.expected, cp.var, cp.domain).status == OK, (
                            f"{tid}: {cp.type} self-check"
                        )
                if inst.direct:
                    TrainSession(inst, seed=1, check=dummy_check, free_input=False, direct=True)
                    answer_hints(inst, direct=True)
                if inst.steps:
                    TrainSession(inst, seed=1, check=dummy_check, free_input=False, direct=False)
        assert len(step_counts) == 1, f"{tid}: разное число шагов {step_counts}"
