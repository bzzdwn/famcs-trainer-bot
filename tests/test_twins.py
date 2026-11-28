"""Шаблоны-близнецы (поле group) не идут подряд; подписи блица и «Вразнобой» у пределов — про неопределённость."""
import random
from pathlib import Path

from bot.handlers.blitz import task_caption
from bot.topics import INTEGRALS, LIMITS, build_method_step, mix_key, pick_template
from core.templates import load_templates, parse_template

BANK = load_templates(Path(__file__).resolve().parent.parent / "data" / "templates")
X2EXP = {"lim_ratio_powexp_01", "lim_prod_powexp_01"}                     # 1337, 1339
F_OVER_X = {"lim_pow_asinover_01", "lim_pow_sinover_01", "lim_pow_tgover_01",
            "lim_pow_atgover_01", "lim_pow_arshover_01"}                  # 1363–1363.4


def picks(bank, topic, level, exclude, solved=None, n=300):
    rng = random.Random(0)
    return {pick_template(bank, topic, level, rng, exclude=exclude, solved=solved).id for _ in range(n)}


# --- группы в банке --------------------------------------------------------------------------

def test_groups_in_bank():
    assert {t.id for t in BANK.values() if t.group == "x2exp"} == X2EXP
    assert {t.id for t in BANK.values() if t.group == "f_over_x"} == F_OVER_X
    assert all(t.group is None for t in BANK.values() if not t.limit)     # интегралы не трогаем


def test_group_is_optional_and_must_be_text():
    raw = {"id": "t", "topic": "indef_integral.basic", "difficulty": "A", "var": "x", "integrand": "x",
           "checkpoints": [{"type": "antiderivative", "prompt": "?", "reference": "x**2/2"}]}
    assert parse_template(raw).group is None
    assert parse_template({**raw, "group": "g"}).group == "g"


# --- выбор ---------------------------------------------------------------------------------

def test_twin_not_right_after():
    """Скриншот: после 1339 сразу 1337."""
    got = picks(BANK, "limits.lhopital", "A", exclude="lim_prod_powexp_01")
    assert "lim_ratio_powexp_01" not in got and len(got) > 3
    got = picks(BANK, "limits.lhopital", "A", exclude="lim_ratio_powexp_01")
    assert "lim_prod_powexp_01" not in got


def test_twins_in_mix_too():
    got = picks(BANK, mix_key(LIMITS), "C", exclude="lim_pow_sinover_01")
    assert not got & F_OVER_X and got


def test_unsolved_beats_twin():
    """Нерешённый важнее: если нерешённым остался только близнец — даём его."""
    pool = sorted(t.id for t in BANK.values() if t.topic == "limits.lhopital" and t.difficulty == "A")
    solved = {tid: f"2026-11-{10 + k:02d}T10:00:00+03:00" for k, tid in enumerate(pool) if tid not in X2EXP}
    got = picks(BANK, "limits.lhopital", "A", exclude="lim_prod_powexp_01", solved=solved)
    assert got == {"lim_ratio_powexp_01"}


def test_twin_avoided_among_solved():
    """Решено всё: самый давний, но не близнец прошлой задачи."""
    pool = sorted(t.id for t in BANK.values() if t.topic == "limits.lhopital" and t.difficulty == "A")
    solved = {tid: f"2026-11-{10 + k:02d}T10:00:00+03:00" for k, tid in enumerate(pool)}
    solved["lim_ratio_powexp_01"] = "2026-11-01T10:00:00+03:00"          # близнец — самый давний
    got = picks(BANK, "limits.lhopital", "A", exclude="lim_prod_powexp_01", solved=solved)
    assert got and "lim_ratio_powexp_01" not in got


def test_only_twins_left_still_gives_a_task():
    small = {k: BANK[k] for k in X2EXP}
    assert picks(small, "limits.lhopital", "A", exclude="lim_prod_powexp_01") == {"lim_ratio_powexp_01"}


def test_old_exclude_unknown_id_still_works():
    """LAST_TPL может хранить id шаблона, которого уже нет в банке."""
    assert picks(BANK, "limits.lhopital", "A", exclude="lim_gone_01")


# --- подписи -------------------------------------------------------------------------------

def test_blitz_caption_by_section():
    assert task_caption(LIMITS, 0, 10, 10).endswith("какая неопределённость?")
    assert task_caption(INTEGRALS, 2, 10, 15) == "3/10 · 15 с · какой метод?"


def test_mix_step_prompt_by_section():
    lim = next(t for t in BANK.values() if t.limit and t.blitz_method)
    integ = next(t for t in BANK.values() if not t.limit)
    assert build_method_step(BANK, lim).prompt == "Какая здесь неопределённость?"
    assert build_method_step(BANK, integ).prompt == "Каким методом будешь решать?"
