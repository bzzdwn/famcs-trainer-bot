"""Случайный вариант ИКР (6 задач из 8 слотов): ядро, генерация, рендер.

Этап 1 — bot/ikr.py: разбор data/ikr_pool.yaml, генерация 6 задач из 8 слотов
(собственные параметризованные шаблоны + ref на существующий банк), антиповтор, рендер.
"""
import random
from pathlib import Path

import pytest
import yaml

from bot.ikr import (
    IkrError,
    IkrVariant,
    generate_variant,
    load_ikr_pool,
    render_ikr_answers,
    render_ikr_tasks,
)
from bot.render import PNG_MAGIC
from core.templates import load_templates

ROOT = Path(__file__).resolve().parent.parent
BANK = load_templates(ROOT / "data" / "templates")


def _sample_pool_dict(pick: int = 6) -> dict:
    """Минимальный валидный пул на 8 слотов: часть ref из банка, часть параметризованные."""
    lim_id = next(tid for tid, t in BANK.items() if t.topic.startswith("limit"))
    int_id = next(tid for tid, t in BANK.items() if t.topic.startswith("indef_integral"))
    an_id = next(tid for tid, t in BANK.items() if t.topic == "analysis.extr")
    return {
        "title": "Случайный вариант ИКР",
        "intro": "6 случайных задач, 80 минут на решение.",
        "solve_min": 80,
        "pick": pick,
        "required_groups": [
            ["seq_limit", "func_limit"],
            ["int_basic", "int_tech"],
        ],
        "slots": [
            {
                "name": "seq_limit",
                "title": "Предел последовательности",
                "items": [
                    {
                        "id": "seq_1",
                        "params": {"a": {"int": [2, 5]}, "b": {"int": [1, 4]}},
                        "constraints": ["a > b"],
                        "derived": {"s": "a + b"},
                        "task": "Найти предел последовательности:\n$\\lim_{{n\\to\\infty}} \\frac{{{a}n + {b}}}{{n}}$",
                        "answer": "${a}$ (сумма параметров: ${s}$)",
                    },
                    {
                        "id": "seq_2",
                        "params": {"k": {"choice": [2, 3, 5]}},
                        "task": "Найти предел последовательности:\n$\\lim_{{n\\to\\infty}} \\frac{{n}}{{{k}^n}}$",
                        "answer": "$0$",
                    },
                ],
            },
            {
                "name": "func_limit",
                "title": "Предел функции",
                "items": [{"ref": lim_id}],
            },
            {
                "name": "derivative",
                "title": "Производная",
                "items": [
                    {
                        "id": "der_1",
                        "params": {"a": {"int": [2, 6]}},
                        "task": "Найти производную:\n$f(x) = x^{{{a}}}$",
                        "answer": "$f'(x) = {a}x^{{{d}}}$",
                        "derived": {"d": "a - 1"},
                    }
                ],
            },
            {
                "name": "extremum",
                "title": "Локальный экстремум",
                "items": [{"ref": an_id}],
            },
            {
                "name": "int_basic",
                "title": "Интеграл 1",
                "items": [{"ref": int_id}],
            },
            {
                "name": "int_tech",
                "title": "Интеграл 2",
                "items": [{"ref": int_id}],
            },
            {
                "name": "taylor",
                "title": "Формула Тейлора",
                "items": [
                    {
                        "id": "tay_1",
                        "params": {"a": {"int": [1, 4]}},
                        "task": "Разложить по формуле Тейлора до $x^2$:\n$f(x) = e^{{{a}x}}$",
                        "answer": "$1 + {a}x + \\frac{{{a2}}}{{2}}x^2 + o(x^2)$",
                        "derived": {"a2": "a**2"},
                    }
                ],
            },
            {
                "name": "inequality",
                "title": "Доказательство неравенства",
                "items": [
                    {
                        "id": "ineq_1",
                        "params": {"a": {"int": [1, 3]}},
                        "task": "Доказать неравенство $e^{{{a}x}} > 1 + {a}x$ при $x > 0$.",
                        "answer": "$g(x)=e^{{{a}x}}-1-{a}x$: $g(0)=0$, $g'(x)={a}(e^{{{a}x}}-1)>0$ при $x>0$.",
                    }
                ],
            },
        ],
    }


def _write_pool(tmp_path: Path, raw: dict) -> Path:
    p = tmp_path / "ikr_pool.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return p


# --- этап 1: загрузка и валидация пула ------------------------------------------------------------

def test_load_pool_ok(tmp_path):
    pool = load_ikr_pool(_write_pool(tmp_path, _sample_pool_dict()))
    assert pool.title == "Случайный вариант ИКР"
    assert pool.solve_min == 80
    assert pool.pick == 6
    assert len(pool.slots) == 8


@pytest.mark.parametrize("patch", [
    {"title": ""},
    {"intro": ""},
    {"solve_min": 0},
    {"solve_min": -5},
    {"pick": 0},
    {"pick": 9},                                         # больше числа слотов
    {"slots": []},
    {"required_groups": [["nonexistent_slot"]]},         # неизвестный слот в группе
])
def test_load_pool_rejects_bad_config(tmp_path, patch):
    raw = {**_sample_pool_dict(), **patch}
    with pytest.raises(IkrError):
        load_ikr_pool(_write_pool(tmp_path, raw))


def test_load_pool_rejects_empty_slot(tmp_path):
    raw = _sample_pool_dict()
    raw["slots"][0]["items"] = []
    with pytest.raises(IkrError):
        load_ikr_pool(_write_pool(tmp_path, raw))


def test_load_pool_rejects_duplicate_item_ids(tmp_path):
    raw = _sample_pool_dict()
    raw["slots"][0]["items"][1]["id"] = "seq_1"
    with pytest.raises(IkrError):
        load_ikr_pool(_write_pool(tmp_path, raw))


# --- этап 1: генерация варианта -------------------------------------------------------------------

def test_generate_variant_picks_6_in_order_and_respects_groups(tmp_path):
    pool = load_ikr_pool(_write_pool(tmp_path, _sample_pool_dict()))
    slot_order = {s.name: i for i, s in enumerate(pool.slots)}
    seen_slot_sets = set()

    for seed in range(25):
        v = generate_variant(pool, BANK, random.Random(seed))
        assert isinstance(v, IkrVariant)
        assert len(v.tasks) == 6 and len(v.answers) == 6
        assert len(v.item_ids) == 6 and len(v.slot_names) == 6
        assert all(t.strip() and a.strip() for t, a in zip(v.tasks, v.answers))
        # естественный порядок слотов сохраняется
        idxs = [slot_order[name] for name in v.slot_names]
        assert idxs == sorted(idxs)
        # хотя бы 1 предел и хотя бы 1 интеграл
        assert set(v.slot_names) & {"seq_limit", "func_limit"}
        assert set(v.slot_names) & {"int_basic", "int_tech"}
        seen_slot_sets.add(v.slot_names)

    # за 25 запусков наборы слотов действительно меняются
    assert len(seen_slot_sets) > 1


def test_generate_variant_is_deterministic_by_seed(tmp_path):
    pool = load_ikr_pool(_write_pool(tmp_path, _sample_pool_dict()))
    v1 = generate_variant(pool, BANK, random.Random(42))
    v2 = generate_variant(pool, BANK, random.Random(42))
    assert v1 == v2


def test_generate_variant_avoids_recent_ids(tmp_path):
    pool = load_ikr_pool(_write_pool(tmp_path, _sample_pool_dict(pick=8)))
    # в слоте seq_limit два элемента: seq_1 и seq_2. Если seq_1 был недавно — берём seq_2
    for seed in range(10):
        v = generate_variant(pool, BANK, random.Random(seed), recent_ids={"seq_1"})
        assert "seq_2" in v.item_ids
        assert "seq_1" not in v.item_ids
    # если все элементы слота в recent_ids — всё равно генерирует без ошибки
    v_all = generate_variant(pool, BANK, random.Random(1), recent_ids={"seq_1", "seq_2"})
    assert len(v_all.tasks) == 8


def test_generate_variant_constraints_and_derived(tmp_path):
    pool = load_ikr_pool(_write_pool(tmp_path, _sample_pool_dict(pick=8)))
    for seed in range(15):
        v = generate_variant(pool, BANK, random.Random(seed), recent_ids={"seq_2"})
        idx = v.slot_names.index("seq_limit")
        for tok in ("{a}", "{b}", "{s}"):
            assert tok not in v.tasks[idx] and tok not in v.answers[idx]
        assert "сумма параметров" in v.answers[idx]


def test_render_ikr_pages(tmp_path):
    pool = load_ikr_pool(_write_pool(tmp_path, _sample_pool_dict()))
    v = generate_variant(pool, BANK, random.Random(7))
    task_pages = render_ikr_tasks(v)
    ans_pages = render_ikr_answers(v)
    assert len(task_pages) == 2 and len(ans_pages) == 2  # 6 задач по 3 на картинку
    assert all(p[:8] == PNG_MAGIC for p in task_pages + ans_pages)


# --- этап 2: БД, таймер (80 мин без 3-мин гейта), кнопка «Сдать сейчас», рестарт ------------------

import asyncio  # noqa: E402
import datetime as _dt  # noqa: E402
import json  # noqa: E402
from datetime import timedelta  # noqa: E402

from bot.db import TZ  # noqa: E402
from tests.test_train_formula import STUDENT, w  # noqa: F401, E402


async def test_ikr_db_run_and_history(w):  # noqa: F811
    assert await w.db.ikr_run(STUDENT) is None
    payload = json.dumps({"tasks": ["$x$"], "answers": ["$1$"], "item_ids": ["a"], "slot_names": ["s"]})
    await w.db.start_ikr_run(STUDENT, payload)
    started, got_payload = await w.db.ikr_run(STUDENT)
    assert started and got_payload == payload
    await w.db.start_ikr_run(STUDENT, "{}")              # повторный старт не перезаписывает
    assert (await w.db.ikr_run(STUDENT))[0] == started
    await w.db.add_ikr_history(STUDENT, ["seq_1", "der_1"])
    assert {"seq_1", "der_1"} <= await w.db.recent_ikr_ids(STUDENT)
    await w.db.finish_ikr_run(STUDENT)
    assert await w.db.ikr_run(STUDENT) is None


@pytest.fixture
def ikr_on(monkeypatch, tmp_path):
    pool = load_ikr_pool(_write_pool(tmp_path, _sample_pool_dict()))
    monkeypatch.setattr("bot.handlers.ikr.ikr_pool_of", lambda settings: pool)
    monkeypatch.setattr("bot.handlers.ikr.TIME_SCALE", 1e-5)             # 80 мин → 0.048 с
    return pool


async def test_me_has_ikr_button(w):  # noqa: F811
    await w.feed(STUDENT, text="/me")
    assert "ikr:intro" in w.bot.buttons()
    assert "exam:intro" in w.bot.buttons()               # старый пробник на месте


async def test_ikr_intro_and_back(w, ikr_on):  # noqa: F811
    await w.feed(STUDENT, cb="ikr:intro")
    assert "ikr:start" in w.bot.buttons() and "ikr:back" in w.bot.buttons()
    assert "80 минут" in w.bot.texts()
    await w.feed(STUDENT, cb="ikr:back")
    assert [m for m in w.bot.sent if type(m).__name__ == "DeleteMessage"]


async def test_ikr_start_timer_sends_answers_without_3min_gate(w, ikr_on):  # noqa: F811
    await w.feed(STUDENT, cb="ikr:start")
    assert len([m for m in w.bot.sent if type(m).__name__ == "SendPhoto"]) == 2
    assert "ikr:submit" in w.bot.buttons()               # кнопка «Сдать сейчас»
    assert await w.db.ikr_run(STUDENT)
    await asyncio.sleep(0.35)
    txt = w.bot.texts()
    assert "3 минуты" not in txt                         # 3-минутного гейта нет
    assert "ответы" in txt.lower()
    assert len([m for m in w.bot.sent if type(m).__name__ == "SendPhoto"]) == 4  # 2 условия + 2 ответа
    assert await w.db.ikr_run(STUDENT) is None


async def test_ikr_submit_early_cancels_timer_and_sends_answers(w, ikr_on, monkeypatch):  # noqa: F811
    monkeypatch.setattr("bot.handlers.ikr.TIME_SCALE", 1.0)              # реальный таймер не успеет
    await w.feed(STUDENT, cb="ikr:start")
    assert await w.db.ikr_run(STUDENT)
    await w.feed(STUDENT, cb="ikr:submit")
    assert len([m for m in w.bot.sent if type(m).__name__ == "SendPhoto"]) == 2
    assert "ответы" in w.bot.texts().lower()
    assert await w.db.ikr_run(STUDENT) is None
    # повторное нажатие «Сдать сейчас» безопасно
    await w.feed(STUDENT, cb="ikr:submit")
    assert "нет активного" in w.bot.texts().lower()


async def test_ikr_second_start_keeps_same_variant(w, ikr_on, monkeypatch):  # noqa: F811
    monkeypatch.setattr("bot.handlers.ikr.TIME_SCALE", 1.0)
    await w.feed(STUDENT, cb="ikr:start")
    started, payload = await w.db.ikr_run(STUDENT)
    await w.feed(STUDENT, cb="ikr:start")
    assert "уже идёт" in w.bot.texts()
    assert "ikr:submit" in w.bot.buttons()
    assert (await w.db.ikr_run(STUDENT)) == (started, payload)
    await w.feed(STUDENT, cb="ikr:submit")


async def test_ikr_restore_after_deadline(w, ikr_on):  # noqa: F811
    from bot.handlers.ikr import restore_ikr
    v = generate_variant(ikr_on, BANK, random.Random(1))
    payload = json.dumps({"tasks": list(v.tasks), "answers": list(v.answers),
                          "item_ids": list(v.item_ids), "slot_names": list(v.slot_names)})
    await w.db.start_ikr_run(STUDENT, payload)
    past = (_dt.datetime.now(TZ) - timedelta(minutes=200)).isoformat(timespec="seconds")
    await w.db._exec("UPDATE ikr_runs SET started_at=? WHERE tg_id=?", past, STUDENT)
    restored = await restore_ikr(w.db, w.bot, ikr_on)
    assert restored == 1
    assert "ответы" in w.bot.texts().lower()
    assert len([m for m in w.bot.sent if type(m).__name__ == "SendPhoto"]) == 2
    assert await w.db.ikr_run(STUDENT) is None

