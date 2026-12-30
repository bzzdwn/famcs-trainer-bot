"""Этап 2 — хэндлеры /prep, пуши по расписанию, автопауза, визуал и сводка в /export."""
import datetime as dt
import itertools
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pytest
from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Chat, Message, Update, User
from openpyxl import load_workbook

from bot.config import Settings
from bot.db import DB, TZ
from bot.export import build_xlsx, collect
from bot.handlers import prep as prep_h
from bot.prep import PrepPlan, load_prep_bank
from bot.prep_visuals import registered_visuals, render_question_card, render_visual
from bot.render import PNG_MAGIC
from tests.test_prep import _write_sample_bank
from tests.test_train_formula import FakeBot

_ids = itertools.count(1)
_PREP_DP = Dispatcher(storage=MemoryStorage())
_PREP_DP.include_router(prep_h.router)


def _msg_upd(uid: int, text: str) -> Update:
    user = User(id=uid, is_bot=False, first_name="a")
    chat = Chat(id=uid, type="private")
    m = Message(message_id=next(_ids), date=dt.datetime.now(), chat=chat, from_user=user, text=text)
    return Update(update_id=next(_ids), message=m)


def _cb_upd(uid: int, data: str) -> Update:
    user = User(id=uid, is_bot=False, first_name="a")
    chat = Chat(id=uid, type="private")
    m = Message(message_id=next(_ids), date=dt.datetime.now(), chat=chat, from_user=user, text=".")
    return Update(update_id=next(_ids), callback_query=CallbackQuery(
        id=str(next(_ids)), from_user=user, chat_instance="c", data=data, message=m))


@pytest.fixture
async def pw(tmp_path: Path):
    """Мир с FakeBot, DB и временным data/prep/."""
    prep_dir = tmp_path / "prep"
    prep_dir.mkdir()
    _write_sample_bank(prep_dir)
    tpl_dir = tmp_path / "templates"
    tpl_dir.mkdir()

    db = await DB.open(":memory:")
    sid = await db.add_student("Иванов Иван", 500)
    settings = Settings(bot_token="0:x", admin_tg_id=1, group_code="g",
                        db_path=":memory:", templates_dir=tpl_dir)
    bot = FakeBot()
    prep_h.PREP_QUIZ.clear()
    prep_h.PREP_WIZARD.clear()
    prep_h.PREP_REPORT.clear()
    try:
        yield bot, db, settings, sid, prep_dir
    finally:
        prep_h.PREP_QUIZ.clear()
        prep_h.PREP_WIZARD.clear()
        prep_h.PREP_REPORT.clear()
        await db.close()


async def test_prep_onboarding_today_question_and_quiz(pw):
    bot, db, settings, sid, prep_dir = pw
    kw = dict(db=db, settings=settings, bank={})

    # 1. /prep без плана → онбординг выбора темпа
    await _PREP_DP.feed_update(bot, _msg_upd(500, "/prep"), **kw)
    assert "темп" in bot.texts().lower()

    # 2. Выбираем 7 дней → разделы → далее → утро 10 → вечер 20 → политика shift → план создан
    for cb in ("pr:w_pace:7", "pr:w_sec_done", "pr:w_mh:10", "pr:w_eh:20", "pr:w_miss:shift"):
        bot.sent.clear()
        await _PREP_DP.feed_update(bot, _cb_upd(500, cb), **kw)

    plan = await db.get_prep_plan(sid)
    assert plan is not None
    assert (plan.pace_days, plan.morning_hour, plan.evening_hour, plan.push_enabled, plan.miss_policy) == (
        7, 10, 20, True, "shift"
    )

    # 3. План на сегодня → открыть вопрос q1 → отметить «Знаю»
    bot.sent.clear()
    await _PREP_DP.feed_update(bot, _cb_upd(500, "pr:today"), **kw)
    assert "Критерий различия чисел" in bot.texts()

    bot.sent.clear()
    await _PREP_DP.feed_update(bot, _cb_upd(500, "pr:q:q1"), **kw)
    assert any(type(m).__name__ == "SendPhoto" for m in bot.sent)
    assert "Критерий различия чисел" in bot.texts()

    await _PREP_DP.feed_update(bot, _cb_upd(500, "pr:st:q1:ok"), **kw)
    assert (await db.get_prep_states(sid))["q1"] == "ok"

    # 4. Прогон к тесту → ответить на 1-й вопрос
    bot.sent.clear()
    await _PREP_DP.feed_update(bot, _cb_upd(500, "pr:quiz:test"), **kw)
    assert 500 in prep_h.PREP_QUIZ
    await _PREP_DP.feed_update(bot, _cb_upd(500, "pr:qa:0"), **kw)
    assert len(await db.prep_answer_stats()) == 1


async def test_prep_pushes_and_autopause(pw):
    bot, db, settings, sid, prep_dir = pw
    kw = dict(db=db, settings=settings, bank={})
    bank = load_prep_bank(prep_dir)
    d1 = date(2026, 12, 28)
    await db.save_prep_plan(PrepPlan(
        student_id=sid, pace_days=5, exam_date=None, skip_sections=(),
        morning_hour=10, evening_hour=20, push_enabled=True,
        miss_policy="shift", started_at=d1,
    ))

    # День 1, 10:00 → утренний пуш
    n = await prep_h.run_prep_tick(bot, db, bank, datetime(2026, 12, 28, 10, 5, tzinfo=TZ))
    assert n == 1
    assert (await db.get_prep_plan(sid)).last_morning_date == "2026-12-28"

    # Повторный тик в 10:15 → дубля нет
    assert await prep_h.run_prep_tick(bot, db, bank, datetime(2026, 12, 28, 10, 15, tzinfo=TZ)) == 0

    # День 1, 20:00 → вечерний пуш (квиз ещё не проходил)
    assert await prep_h.run_prep_tick(bot, db, bank, datetime(2026, 12, 28, 20, 0, tzinfo=TZ)) == 1

    # День 2, 10:00 (активности не было 1 день) → missed_streak=1, ещё не пауза, шлёт утро
    await prep_h.run_prep_tick(bot, db, bank, datetime(2026, 12, 29, 10, 0, tzinfo=TZ))
    p2 = await db.get_prep_plan(sid)
    assert p2.missed_streak == 1 and p2.paused is False

    # День 3, 10:00 (активности не было 2 дня подряд) → автопауза!
    await prep_h.run_prep_tick(bot, db, bank, datetime(2026, 12, 30, 10, 0, tzinfo=TZ))
    p3 = await db.get_prep_plan(sid)
    assert p3.paused is True

    # День 4, 10:00 → на паузе ничего не шлёт
    assert await prep_h.run_prep_tick(bot, db, bank, datetime(2026, 12, 31, 10, 0, tzinfo=TZ)) == 0

    # Студент жмёт «Продолжить» → пауза снята
    await _PREP_DP.feed_update(bot, _cb_upd(500, "pr:resume"), **kw)
    assert (await db.get_prep_plan(sid)).paused is False


async def test_export_includes_prep_sheet(pw):
    bot, db, settings, sid, prep_dir = pw
    bank = load_prep_bank(prep_dir)
    await db.save_prep_plan(PrepPlan(
        student_id=sid, pace_days=7, exam_date=date(2027, 1, 15), skip_sections=(),
        morning_hour=10, evening_hour=20, push_enabled=True,
        miss_policy="shift", started_at=date(2026, 12, 28),
    ))
    await db.set_prep_question_status(sid, "q1", "ok")
    await db.log_prep_answer(sid, "q1", "q1_c1", correct=False, mode="daily")
    await db.log_prep_answer(sid, "q1", "q1_c1", correct=True, mode="test")

    data = await collect(db, {}, today=date(2026, 12, 28), prep_bank=bank)
    assert data.prep is not None
    wb = load_workbook(BytesIO(build_xlsx(data)))
    assert "Подготовка" in wb.sheetnames
    assert "Подготовка — вопросы" in wb.sheetnames
    ws = wb["Подготовка"]
    assert ws.cell(2, 1).value == "Иванов Иван"
    assert "7" in str(ws.cell(2, 2).value)


async def test_prep_error_report(pw):
    bot, db, settings, sid, prep_dir = pw
    kw = dict(db=db, settings=settings, bank={})

    bot.sent.clear()
    await _PREP_DP.feed_update(bot, _cb_upd(500, "pr:rep:q:q1"), **kw)
    assert 500 in prep_h.PREP_REPORT
    assert "неточно" in bot.texts().lower()

    bot.sent.clear()
    await _PREP_DP.feed_update(bot, _msg_upd(500, "Опечатка в знаке неравенства"), **kw)
    assert 500 not in prep_h.PREP_REPORT
    reports = await db.list_prep_reports()
    assert len(reports) == 1
    assert (reports[0][1], reports[0][2], reports[0][3], reports[0][4]) == (
        sid, "q", "q1", "Опечатка в знаке неравенства"
    )
    # Сообщение ушло и админу (chat_id=1), и подтверждение студенту (chat_id=500)
    chat_ids = {m.chat_id for m in bot.sent}
    assert {1, 500} <= chat_ids


def test_real_prep_bank_and_visuals():
    """Реальный data/prep/ (все 95/95 вопросов) и все схемы рендерятся без ошибок."""
    root = Path(__file__).resolve().parent.parent
    bank = load_prep_bank(root / "data" / "prep")
    assert len(bank.sections) == 9
    assert len(bank.questions) == 95
    assert [q.no for q in bank.questions] == list(range(1, 96))
    assert all(q.ready for q in bank.questions)
    reg = set(registered_visuals())
    for s in bank.sections:
        if s.overview_visual:
            assert s.overview_visual in reg
    for q in bank.questions:
        if q.visual:
            assert q.visual in reg
    for c in bank.all_cards():
        if c.explain_visual:
            assert c.explain_visual in reg
    for name in registered_visuals():
        png = render_visual(name)
        assert png is not None and png.startswith(PNG_MAGIC)
    for q in bank.questions:
        png = render_question_card(q, bank.section(q.section_id).title)
        assert png.startswith(PNG_MAGIC)
