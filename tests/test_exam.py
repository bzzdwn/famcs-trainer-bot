"""Пробник итоговой контрольной работы: данные, сверка ответов, БД и сценарий.

Этап 1 — data/exams.yaml + bot/exam.py: 10 условий и 10 ответов, картинки рендером.
Этап 2 — /me → вступление → «Начать» → таймер 80 мин → уведомление → 83 мин → ответы.
Состояние в БД (tg_id, started_at, notified) — таймер переживает рестарт бота.
Ввод бот не принимает и не проверяет: студенты сверяются сами по ответам.
"""
import math
from datetime import timedelta
from pathlib import Path

import pytest
import sympy as sp
import yaml

from bot.db import TZ
from bot.exam import Exam, ExamError, load_exam, render_answers, render_tasks
from bot.render import PNG_MAGIC
from tests.test_train_formula import STUDENT, w  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "exams.yaml"
BASE = {"title": "Пробник итоговой контрольной работы", "intro": "Вступление.",
        "solve_min": 80, "check_min": 3, "tasks": ["$x$", "$y$"], "answers": ["$a$", "$b$"]}


def tmp_file(tmp_path, raw):
    p = tmp_path / "exam.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return p


# --- этап 1: файл и картинки --------------------------------------------------------------------

def test_real_file():
    e = load_exam(PATH)
    assert e.title == "Пробник итоговой контрольной работы"
    assert e.solve_min == 80 and e.check_min == 3
    assert "80 минут" in e.intro and "3 минуты" in e.intro
    assert len(e.tasks) == 10 and len(e.answers) == 10
    assert all(t.strip() and a.strip() for t, a in zip(e.tasks, e.answers))
    assert all(p[:8] == PNG_MAGIC for p in render_tasks(e) + render_answers(e))   # mathtext справился


@pytest.mark.parametrize("patch", [
    {"tasks": ["$x$"]},                                  # задач меньше, чем ответов
    {"answers": ["$a$"]},
    {"tasks": ["$x$", ""]},                              # пустое условие
    {"solve_min": 0},
    {"check_min": -1},
    {"title": ""},
    {"intro": ""},
])
def test_bad_file_rejected(tmp_path, patch):
    with pytest.raises(ExamError):
        load_exam(tmp_file(tmp_path, {**BASE, **patch}))


def test_render_pages(tmp_path):
    e = load_exam(tmp_file(tmp_path, BASE))
    for pages in (render_tasks(e), render_answers(e)):
        assert 1 <= len(pages) <= 3 and all(p[:8] == PNG_MAGIC for p in pages)


# --- сверка ответов (математика, не YAML) ---------------------------------------------------------

x = sp.Symbol("x", positive=True)


def test_answer_1():
    """lim cosⁿ(x/√n) = e^{−x²/2}: численно при больших n."""
    for xv in (0.5, 1.0, 2.0):
        got = math.cos(xv / math.sqrt(10 ** 7)) ** (10 ** 7)
        assert abs(got - math.exp(-xv ** 2 / 2)) < 1e-6


def test_answer_2():
    got = math.log(2.0 + math.exp(3.0 * 40)) / math.log(3.0 + math.exp(2.0 * 40))
    assert abs(got - 1.5) < 1e-9                         # β/α при α=2, β=3


def test_answer_3():
    """x ln x² → 0 с двух сторон: непрерывна ⇔ a = 0."""
    t = sp.Symbol("x")
    assert sp.limit(t * sp.log(t ** 2), t, 0, "+") == 0
    assert sp.limit(t * sp.log(t ** 2), t, 0, "-") == 0


def test_answer_4():
    f = sp.log(sp.exp(x) + sp.sqrt(1 + sp.exp(2 * x)))
    assert sp.simplify(sp.diff(f, x) - sp.exp(x) / sp.sqrt(1 + sp.exp(2 * x))) == 0


def test_answer_5():
    d10 = sp.diff(x * sp.cos(2 * x), x, 10)
    assert sp.simplify(d10 + 1024 * (x * sp.cos(2 * x) + 5 * sp.sin(2 * x))) == 0


def test_answer_6():
    f = x * (sp.sin(sp.log(x)) + sp.cos(sp.log(x))) / 2
    assert sp.simplify(sp.diff(f, x) - sp.cos(sp.log(x))) == 0


def test_answer_7():
    """Коэффициенты Тейлора sh 2x по (x+1): 2^k/k! · (e^{−2} − (−1)^k e²)/2."""
    t = sp.Symbol("t")
    for k in range(7):
        want = 2 ** k / math.factorial(k) * (math.exp(-2) - (-1) ** k * math.exp(2)) / 2
        d = float(sp.diff(sp.sinh(2 * t), t, k).subs(t, -1))
        assert abs(d / math.factorial(k) - want) < 1e-9


def test_answer_8():
    """√x ln x: минимум в e^{−2}, y_min = −2/e; до неё убывает, после возрастает."""
    f = sp.sqrt(x) * sp.log(x)
    assert sp.solve(sp.diff(f, x), x) == [sp.exp(-2)]
    assert sp.simplify(f.subs(x, sp.exp(-2)) + 2 / sp.E) == 0
    fp = sp.lambdify(x, sp.diff(f, x))
    assert fp(math.exp(-3)) < 0 < fp(math.exp(-1))


def test_answer_9():
    """x sin(ln x): перегибы ln x = π/4 + πk; вогнута вверх на (e^{2πk−3π/4}, e^{2πk+π/4}) — y″>0."""
    y2 = sp.diff(x * sp.sin(sp.log(x)), x, 2)
    f = sp.lambdify(x, y2)
    e = math.exp
    assert f(1.0) > 0                                    # x=1: вогнута (в «выпуклой» зоне с e^{−π/4} не попала бы)
    assert f(e(3 * math.pi / 4)) < 0                     # выпукла на (e^{π/4}, e^{5π/4})
    for t0 in (math.pi / 4, math.pi / 4 + math.pi):
        assert abs(f(e(t0))) < 1e-9                      # точки перегиба


def test_answer_10():
    val = float(sp.N(sp.Integral(1 / (sp.sin(x) ** 4 + sp.cos(x) ** 4), (x, 0, 2 * sp.pi)), 15))
    assert abs(val - 2 * math.pi * math.sqrt(2)) < 1e-6


# --- этап 2: БД -----------------------------------------------------------------------------------

async def test_exam_run_db(w):                                           # noqa: F811
    assert await w.db.exam_run(STUDENT) is None
    await w.db.start_exam_run(STUDENT)
    started, notified = await w.db.exam_run(STUDENT)
    assert notified == 0 and started
    await w.db.start_exam_run(STUDENT)                   # повторный старт не сбрасывает таймер
    assert (await w.db.exam_run(STUDENT))[0] == started
    await w.db.mark_exam_notified(STUDENT)
    assert (await w.db.exam_run(STUDENT))[1] == 1
    await w.db.finish_exam_run(STUDENT)
    assert await w.db.exam_run(STUDENT) is None


# --- этап 2: сценарий ------------------------------------------------------------------------------

import asyncio  # noqa: E402
import datetime as _dt  # noqa: E402

TINY = Exam(title="T", intro="I", solve_min=80, check_min=3, tasks=("$x$",) * 10, answers=("$y$",) * 10)


@pytest.fixture
def exam_on(monkeypatch):
    monkeypatch.setattr("bot.handlers.exam.exam_of", lambda settings: TINY)
    monkeypatch.setattr("bot.handlers.exam.TIME_SCALE", 1e-5)            # 80 мин → 0.048 с


async def test_me_has_exam_button(w):                                    # noqa: F811
    await w.feed(STUDENT, text="/me")
    assert "exam:intro" in w.bot.buttons()


async def test_intro(w):                                                 # noqa: F811
    await w.feed(STUDENT, cb="exam:intro")
    assert "exam:start" in w.bot.buttons() and "80 минут" in w.bot.texts()


async def test_intro_back_deletes_message(w):                            # noqa: F811
    await w.feed(STUDENT, cb="exam:intro")
    assert "exam:back" in w.bot.buttons()
    await w.feed(STUDENT, cb="exam:back")
    assert [m for m in w.bot.sent if type(m).__name__ == "DeleteMessage"]


async def test_start_sends_tasks_then_answers(w, exam_on):               # noqa: F811
    await w.feed(STUDENT, cb="exam:start")
    assert [m for m in w.bot.sent if type(m).__name__ == "SendPhoto"]    # условия картинкой
    assert await w.db.exam_run(STUDENT)
    await asyncio.sleep(0.35)
    txt = w.bot.texts()
    assert "3 минуты" in txt and "ответы" in txt.lower()                 # уведомление и выдача ответов
    assert len([m for m in w.bot.sent if type(m).__name__ == "SendPhoto"]) >= 2
    assert await w.db.exam_run(STUDENT) is None


async def test_second_start_shows_progress(w, exam_on):                  # noqa: F811
    await w.feed(STUDENT, cb="exam:start")
    started, _ = await w.db.exam_run(STUDENT)
    w.bot.sent.clear()
    await w.feed(STUDENT, cb="exam:start")
    assert "уже идёт" in w.bot.texts() and [m for m in w.bot.sent if type(m).__name__ == "SendPhoto"]
    assert (await w.db.exam_run(STUDENT))[0] == started
    await w.db.finish_exam_run(STUDENT)


async def test_unregistered_cannot_start(w):                             # noqa: F811
    await w.feed(9, cb="exam:intro")
    assert "Сначала зарегистрируйся" in w.bot.texts() and "exam:start" not in w.bot.buttons()


async def _backdate(w, uid, minutes):
    past = (_dt.datetime.now(TZ) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    await w.db._exec("UPDATE exam_runs SET started_at=? WHERE tg_id=?", past, uid)


async def test_restore_after_deadline(w, exam_on):                       # noqa: F811
    from bot.handlers.exam import restore_exam
    await w.db.start_exam_run(STUDENT)
    await _backdate(w, STUDENT, 200)
    await restore_exam(w.db, w.bot, TINY)
    assert "ответы" in w.bot.texts().lower() and await w.db.exam_run(STUDENT) is None


async def test_restore_reasks_notification(w, exam_on):                  # noqa: F811
    from bot.handlers import exam as ex
    from bot.handlers.exam import restore_exam
    await w.db.start_exam_run(STUDENT)
    await _backdate(w, STUDENT, 81)
    await restore_exam(w.db, w.bot, TINY)
    assert "3 минуты" in w.bot.texts() and await w.db.exam_run(STUDENT)   # уведомление сразу, ответы — по таймеру
    for t in ex.EXAM_TASKS.pop(STUDENT, []):
        t.cancel()
