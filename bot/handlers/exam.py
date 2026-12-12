"""Пробник итоговой контрольной: /me → вступление → «Начать» → 80 мин решать → уведомление → 83 мин → ответы.
Ввод не принимаем — студенты решают на бумаге и сверяются сами. Состояние в БД: таймер переживает рестарт."""
import asyncio
import logging
from datetime import datetime, timedelta
from html import escape

from aiogram import F, Router
from aiogram.types import BufferedInputFile, CallbackQuery

from bot.config import Settings
from bot.db import TZ, DB
from bot.exam import Exam, exam_path, load_exam, render_answers, render_tasks
from bot.handlers.train import btn, kb, require_student

router = Router()
EXAM_TASKS: dict[int, list[asyncio.Task]] = {}        # tg_id → таймеры пробника (сильная ссылка, иначе GC соберёт)
CACHE: dict[str, tuple[float, Exam]] = {}
TIME_SCALE = 1.0                                 # минуты → реальные секунды; тесты ускоряют таймер


def exam_of(settings) -> Exam:
    """data/exams.yaml с кэшем по времени изменения."""
    path = exam_path(settings)
    stamp = path.stat().st_mtime
    hit = CACHE.get(str(path))
    if hit and hit[0] == stamp:
        return hit[1]
    e = load_exam(path)
    CACHE[str(path)] = (stamp, e)
    return e


def _mins(v: float) -> str:
    v = int(v) if v == int(v) else v
    if v == 1:
        return "1 минута"
    if 2 <= v % 10 <= 4 and not 12 <= v % 100 <= 14:
        return f"{v} минуты"
    return f"{v} минут"


async def _send_pages(message, pages: tuple[bytes, ...], caption: str = "") -> None:
    """Страницы условий/ответов; подпись — к последней картинке."""
    for k, p in enumerate(pages):
        await message.answer_photo(BufferedInputFile(p, "exam.png"), caption=caption if k == len(pages) - 1 else None)


def _deadline(e: Exam, started: datetime) -> datetime:
    return started + timedelta(minutes=e.solve_min + e.check_min)


@router.callback_query(F.data == "exam:intro")
async def cb_intro(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    try:
        e = exam_of(settings)
    except (ValueError, OSError) as exc:
        await cb.message.answer(f"Пробник сейчас недоступен: {escape(str(exc))}")
        return
    await cb.message.answer(escape(e.intro), reply_markup=kb([btn("🚀 Начать", "exam:start")],
                                                             [btn("Назад", "exam:back")]))


@router.callback_query(F.data == "exam:back")
async def cb_back(cb: CallbackQuery):
    """«Назад» в меню пробника — просто убрать сообщение."""
    await cb.answer()
    try:
        await cb.message.delete()
    except Exception:                            # сообщение уже могло исчезнуть
        pass


@router.callback_query(F.data == "exam:start")
async def cb_start(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    try:
        e = exam_of(settings)
    except (ValueError, OSError) as exc:
        await cb.message.answer(f"Пробник сейчас недоступен: {escape(str(exc))}")
        return
    run = await db.exam_run(st.tg_id)
    if run:                                      # уже идёт: таймер не сбрасываем, условия показываем ещё раз
        at = _deadline(e, datetime.fromisoformat(run[0]))
        await _send_pages(cb.message, render_tasks(e),
                          caption=f"Пробник уже идёт — ответы придут в {at:%H:%M}. Условия ниже ещё раз:")
        return
    await db.start_exam_run(st.tg_id)
    started = datetime.now(TZ)
    await _send_pages(cb.message, render_tasks(e),
                      caption=f"🕐 Таймер пошёл — {_mins(e.solve_min)} на решение. "
                              f"Ответы придут в {_deadline(e, started):%H:%M}. Удачи!")
    await _arm(db, cb.bot, st.tg_id, e, started, notified=False)


async def _arm(db: DB, bot, tg_id: int, e: Exam, started: datetime, notified: bool) -> None:
    """Взвести таймеры от времени старта (старт из чата или восстановление после рестарта).
    Что уже пора отправить — отправляем сразу, остальное — задачами с остатком таймера."""
    now = datetime.now(TZ)
    for old in EXAM_TASKS.get(tg_id, []):
        old.cancel()
    EXAM_TASKS[tg_id] = []
    notify_at = started + timedelta(minutes=e.solve_min)
    answers_at = _deadline(e, started)
    if not notified or now < notify_at:
        delay = max(0.0, (notify_at - now).total_seconds()) * TIME_SCALE
        if delay:
            EXAM_TASKS[tg_id].append(asyncio.create_task(_notify(db, bot, tg_id, e, delay)))
        else:
            await _notify(db, bot, tg_id, e, 0)
    answers_delay = max(0.0, (answers_at - now).total_seconds()) * TIME_SCALE
    if answers_delay:
        EXAM_TASKS[tg_id].append(asyncio.create_task(_answers(db, bot, tg_id, e, answers_delay)))
    else:
        await _answers(db, bot, tg_id, e, 0)


async def _notify(db: DB, bot, tg_id: int, e: Exam, delay: float) -> None:
    try:
        if delay:
            await asyncio.sleep(delay)
        run = await db.exam_run(tg_id)
        if run and not run[1]:
            await bot.send_message(tg_id, f"⏰ Время вышло! У тебя {_mins(e.check_min)} на контрольную "
                                          f"проверку своей работы.")
            await db.mark_exam_notified(tg_id)
    except asyncio.CancelledError:
        raise
    except Exception:
        logging.getLogger(__name__).exception("exam notify %s", tg_id)


async def _answers(db: DB, bot, tg_id: int, e: Exam, delay: float) -> None:
    try:
        if delay:
            await asyncio.sleep(delay)
        for p in render_answers(e):
            await bot.send_photo(tg_id, BufferedInputFile(p, "answers.png"))
        await bot.send_message(tg_id, "⏱ Время истекло — вот ответы. Сверься и оцени себя.")
        await db.finish_exam_run(tg_id)
    except asyncio.CancelledError:
        raise
    except Exception:
        logging.getLogger(__name__).exception("exam answers %s", tg_id)


async def restore_exam(db: DB, bot, e: Exam | None) -> int:
    """После рестарта: перевзвесить таймеры идущих пробников. Возвращает число восстановленных."""
    if e is None:
        return 0
    n = 0
    for tg_id, started_at, notified in await db.exam_runs():
        await _arm(db, bot, tg_id, e, datetime.fromisoformat(started_at), bool(notified))
        n += 1
    return n
