"""Банк «Исследование функции»: настоящие шаблоны data/templates/analysis.yaml (обязательные 13 к 09.12)."""
import io
from pathlib import Path

import pytest
from PIL import Image

from bot.render import PNG_MAGIC, render_latex, render_options
from bot.topics import ANALYSIS, available, sections
from core.generator import check_example, generate, self_check
from core.hints import answer_hints
from core.limits import MAX_CARD_PX
from core.plot import plot_instance
from core.templates import load_templates

ROOT = Path(__file__).resolve().parent.parent
BANK = load_templates(ROOT / "data" / "templates")
AN = {k: t for k, t in BANK.items() if t.analysis}
IDS = sorted(AN)
EXAMPLES = [(tid, ex) for tid in IDS for ex in AN[tid].examples]
N = 12
REQUIRED = {"1270", "1272", "1289в", "1415", "1416", "1421", "1431", "1436", "1440", "1447", "1448", "1452", "1455в"}


def unique(tid):
    seen = {}
    for seed in range(N):
        i = generate(AN[tid], seed)
        seen.setdefault(tuple(sorted(i.params.items())), i)
    return list(seen.values())


def test_required_list_covered():
    nums = {ex.number for _, ex in EXAMPLES} | {t.source.split("№ ")[-1] for t in AN.values()}
    assert REQUIRED <= nums


def test_menu():
    assert ANALYSIS in sections(BANK)
    topics = {t.topic for t in AN.values()}
    assert topics == {"analysis.mono", "analysis.extr", "analysis.global"}
    assert list(available(BANK, ANALYSIS))[:3] == ["analysis.mono", "analysis.extr", "analysis.global"]


@pytest.mark.parametrize("tid, ex", EXAMPLES, ids=[f"{t}-{e.number}" for t, e in EXAMPLES])
def test_book_answer(tid, ex):
    self_check(AN[tid], ex.params)
    check_example(AN[tid], ex)


@pytest.mark.parametrize("tid", IDS)
def test_generates_renders_and_plots(tid):
    insts = unique(tid)
    if AN[tid].params:
        assert len(insts) > 1
    for i in insts:
        assert render_latex(i.statement_latex).startswith(PNG_MAGIC)
        assert all(c.hint for c in i.checkpoints if not c.direct_only)
        assert plot_instance(AN[tid], i.params)[:8] == PNG_MAGIC
        if i.direct:
            assert answer_hints(i, direct=True)


@pytest.mark.parametrize("tid", IDS)
def test_cards_fit(tid):
    for i in unique(tid)[:3]:
        for c in i.checkpoints:
            if c.type == "multi":                    # галочки — текст кнопок, не карточка
                assert all(len(c.labels[o]) <= 30 for o in c.options)
                continue
            if c.labels:
                keys = list(c.options) if c.type == "choice" else [c.expected, *c.distractors]
                png = render_options([c.labels[k] for k in keys])
                assert Image.open(io.BytesIO(png)).width <= MAX_CARD_PX * 1.15, (tid, c.role, i.params)


@pytest.mark.parametrize("tid", IDS)
def test_step_count_is_constant(tid):
    """/export группирует по номеру шага: число шагов не зависит от параметров."""
    assert len({tuple(c.role for c in i.checkpoints) for i in unique(tid)}) == 1


MAX_BUTTON = 30          # длиннее — обрезается на телефоне («…»)


@pytest.mark.parametrize("tid", [t for t in IDS if AN[t].analysis.task == "proof"])
def test_proof_buttons_fit_phone(tid):
    for c in AN[tid].checkpoints:
        assert all(len(o) <= MAX_BUTTON for o in c.options), [o for o in c.options if len(o) > MAX_BUTTON]
        assert max(c.options, key=len) not in c.correct or \
            sorted(map(len, c.options))[-1] - sorted(map(len, c.options))[-2] <= 4   # верный не выделяется длиной
