"""Тесты многотемных шаблонов (extra_topics + topic_entry) и переноса B2-01..B2-03."""
import random
from pathlib import Path

import pytest

from bot.flow import TrainSession
from bot.topics import (
    ANY_LEVEL,
    all_topics,
    available,
    mix_key,
    pick_template,
    pool_ids,
    sections,
)
from core.checker import Verdict
from core.generator import generate
from core.templates import TemplateError, load_templates, parse_template

ROOT = Path(__file__).resolve().parent.parent


def _base_raw(**overrides) -> dict:
    raw = {
        "id": "multi_test_01",
        "topic": "limits.lhopital",
        "difficulty": "B",
        "var": "x",
        "statement": "\\lim_{x \\to 0} \\frac{\\sin x}{x}",
        "checkpoints": [
            {
                "id": "fork",
                "type": "choice",
                "prompt": "Каким методом?",
                "options": ["Лопиталь", "Тейлор"],
                "correct": ["Лопиталь", "Тейлор"],
                "branches": {"Лопиталь": "lh", "Тейлор": "ty"},
            },
            {
                "id": "lh",
                "type": "choice",
                "prompt": "Шаг Лопиталя",
                "options": ["cos x / 1", "sin x / 1"],
                "correct": ["cos x / 1"],
                "next": "final",
            },
            {
                "id": "ty",
                "type": "choice",
                "prompt": "Шаг Тейлора",
                "options": ["1 - x²/6", "1 + x²/6"],
                "correct": ["1 - x²/6"],
                "next": "final",
            },
            {
                "id": "final",
                "type": "value",
                "prompt": "Ответ",
                "expected": "1",
            },
        ],
    }
    raw.update(overrides)
    return raw


def test_parse_extra_topics_and_entry_valid():
    tpl = parse_template(_base_raw(
        extra_topics=["taylor.apps"],
        topic_entry={"limits.lhopital": "lh", "taylor.apps": "ty"},
    ))
    assert tpl.extra_topics == ("taylor.apps",)
    assert tpl.topic_entry == {"limits.lhopital": "lh", "taylor.apps": "ty"}
    assert all_topics(tpl) == ("limits.lhopital", "taylor.apps")


@pytest.mark.parametrize("extra", [
    "taylor.apps",
    [""],
    ["limits.lhopital"],
    ["taylor.apps", "taylor.apps"],
])
def test_parse_extra_topics_invalid(extra):
    with pytest.raises(TemplateError):
        parse_template(_base_raw(extra_topics=extra))


@pytest.mark.parametrize("entry", [
    ["lh"],
    {"limits.func": "lh"},
    {"limits.lhopital": "nonexistent"},
    {"limits.lhopital": ""},
])
def test_parse_topic_entry_invalid(entry):
    with pytest.raises(TemplateError):
        parse_template(_base_raw(extra_topics=["taylor.apps"], topic_entry=entry))


def test_topics_helpers_include_extra_topics():
    tpl = parse_template(_base_raw(
        extra_topics=["taylor.apps"],
        topic_entry={"limits.lhopital": "lh", "taylor.apps": "ty"},
    ))
    bank = {tpl.id: tpl}
    assert sections(bank) == ["limits", "taylor"]
    assert available(bank, "limits") == {"limits.lhopital": ["B"]}
    assert available(bank, "taylor") == {"taylor.apps": ["B"]}
    assert pool_ids(bank, "limits.lhopital", "B") == {tpl.id}
    assert pool_ids(bank, "taylor.apps", "B") == {tpl.id}
    assert pool_ids(bank, mix_key("taylor"), ANY_LEVEL) == {tpl.id}
    rng = random.Random(0)
    assert pick_template(bank, "taylor.apps", "B", rng).id == tpl.id
    assert pick_template(bank, mix_key("taylor"), "B", rng).id == tpl.id


def test_session_start_node_skips_to_branch():
    tpl = parse_template(_base_raw(
        extra_topics=["taylor.apps"],
        topic_entry={"limits.lhopital": "lh", "taylor.apps": "ty"},
    ))
    inst = generate(tpl, seed=0)
    check = lambda *_args, **_kw: Verdict("ok")

    s_lh = TrainSession(inst, seed=0, check=check, start_node="lh")
    assert s_lh.current().text == "Шаг Лопиталя"

    s_ty = TrainSession(inst, seed=0, check=check, start_node="ty")
    assert s_ty.current().text == "Шаг Тейлора"

    s_mix = TrainSession(inst, seed=0, check=check, start_node=None)
    assert s_mix.current().text == "Каким методом?"

    s_direct = TrainSession(inst, seed=0, check=check, direct=True, start_node="lh")
    assert s_direct.current().text == "Ответ"


def test_moved_b2_tasks_in_right_topics():
    bank = load_templates(ROOT / "data" / "templates")
    for tid in ("flim_sinh_sin_01", "flim_sinc_pow_01", "flim_cos_exp_01"):
        tpl = bank[tid]
        topics = set(all_topics(tpl))
        assert "limits.func" not in topics, f"{tid} не должен быть в базовом limits.func"
        assert "limits.lhopital" in topics
        assert "taylor.apps" in topics
        assert tid in pool_ids(bank, "limits.lhopital", "B")
        assert tid in pool_ids(bank, "taylor.apps", "B")
        assert tid not in pool_ids(bank, "limits.func", ANY_LEVEL)

    b201 = bank["flim_sinh_sin_01"]
    assert b201.topic_entry == {"limits.lhopital": "lhopital_1", "taylor.apps": "taylor_deg"}
