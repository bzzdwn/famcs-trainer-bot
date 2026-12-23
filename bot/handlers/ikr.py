"""Случайный вариант ИКР: /me → вступление → «Начать» → 80 мин (или «Сдать сейчас») → ответы.
Ввод не принимаем — студенты решают на бумаге и сверяются сами. Вариант хранится в БД и переживает рестарт."""
import asyncio
import json
import logging
import random
from datetime import datetime, timedelta
from html import escape

from aiogram import F, Router
from aiogram.types import BufferedInputFile, CallbackQuery

from bot.config import Settings
from bot.db import TZ, DB
from bot.handlers.train import btn, kb, require_student
from bot.ikr import (
    IkrPool,
    IkrVariant,
    generate_variant,
    ikr_pool_path,
    load_ikr_pool,
    render_ikr_answers,
    render_ikr_tasks,
)
from core.templates import Template

router = Router()
IKR_TASKS: dict[int, asyncio.Task] = {}              # tg_id → таймер выдачи ответов
CACHE: dict[str, tuple[float, IkrPool]] = {}
TIME_SCALE = 1.0                                     # минуты → реальные секунды; тесты ускоряют таймер


def ikr_pool_of(settings) -> IkrPool:
    """data/ikr_pool.yaml с кэшем по времени изменения."""
    path = ikr_pool_path(settings)
    stamp = path.stat().st_mtime
    hit = CACHE.get(str(path))
    if hit and hit[0] == stamp:
        return hit[1]
    p = load_ikr_pool(path)
    CACHE[str(path)] = (stamp, p)
    return p


def _mins(v: float) -> str:
    v = int(v) if v == int(v) else v
    if v == 1:
        return "1 минута"
    if 2 <= v % 10 <= 4 and not 12 <= v % 100 <= 14:
        return f"{v} минуты"
    return f"{v} минут"


def _pack(v: IkrVariant) -> str:
    return json.dumps({
        "tasks": list(v.tasks),
        "answers": list(v.answers),
        "item_ids": list(v.item_ids),
        "slot_names": list(v.slot_names),
    }, ensure_ascii=False)


def _unpack(payload_json: str) -> IkrVariant:
    d = json.loads(payload_json)
    return IkrVariant(
        tasks=tuple(d["tasks"]),
        answers=tuple(d["answers"]),
        item_ids=tuple(d.get("item_ids") or ()),
        slot_names=tuple(d.get("slot_names") or ()),
    )


async def _send_pages(message, pages: tuple[bytes, ...], caption: str = "", reply_markup=None) -> None:
    """Страницы условий/ответов; подпись и кнопка — к последней картинке."""
    for k, p in enumerate(pages):
        last = k == len(pages) - 1
        await message.answer_photo(
            BufferedInputFile(p, "ikr.png"),
            caption=caption if last else None,
            reply_markup=reply_markup if last else None,
        )


def _deadline(pool: IkrPool, started: datetime) -> datetime:
    return started + timedelta(minutes=pool.solve_min)


def _cancel_timer(tg_id: int) -> None:
    old = IKR_TASKS.pop(tg_id, None)
    if old and not old.done():
        old.cancel()


@router.callback_query(F.data == "ikr:intro")
async def cb_intro(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    try:
        pool = ikr_pool_of(settings)
    except (ValueError, OSError) as exc:
        await cb.message.answer(f"Тренажёр ИКР сейчас недоступен: {escape(str(exc))}")
        return
    await cb.message.answer(escape(pool.intro), reply_markup=kb([btn("🚀 Начать", "ikr:start")],
                                                                [btn("Назад", "ikr:back")]))


@router.callback_query(F.data == "ikr:back")
async def cb_back(cb: CallbackQuery):
    await cb.answer()
    try:
        await cb.message.delete()
    except Exception:
        pass


@router.callback_query(F.data == "ikr:start")
async def cb_start(cb: CallbackQuery, db: DB, settings: Settings, bank: dict[str, Template]):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    try:
        pool = ikr_pool_of(settings)
    except (ValueError, OSError) as exc:
        await cb.message.answer(f"Тренажёр ИКР сейчас недоступен: {escape(str(exc))}")
        return
    submit_kb = kb([btn("✅ Сдать сейчас", "ikr:submit")])
    run = await db.ikr_run(st.tg_id)
    if run:                                      # уже идёт: таймер не сбрасываем, показываем тот же вариант
        started = datetime.fromisoformat(run[0])
        v = _unpack(run[1])
        pages = await asyncio.to_thread(render_ikr_tasks, v)
        await _send_pages(
            cb.message, pages,
            caption=f"Вариант уже идёт — ответы придут в {_deadline(pool, started):%H:%M}. Условия ниже ещё раз:",
            reply_markup=submit_kb,
        )
        return
    recent = await db.recent_ikr_ids(st.tg_id)
    v = await asyncio.to_thread(generate_variant, pool, bank, random.Random(), recent)
    payload = _pack(v)
    await db.start_ikr_run(st.tg_id, payload)
    await db.add_ikr_history(st.tg_id, v.item_ids)
    started = datetime.now(TZ)
    pages = await asyncio.to_thread(render_ikr_tasks, v)
    await _send_pages(
        cb.message, pages,
        caption=f"🕐 Таймер пошёл — {_mins(pool.solve_min)} на решение. "
                f"Ответы придут в {_deadline(pool, started):%H:%M} (или нажми «Сдать сейчас»). Удачи!",
        reply_markup=submit_kb,
    )
    await _arm(db, cb.bot, st.tg_id, pool, started, v)


@router.callback_query(F.data == "ikr:submit")
async def cb_submit(cb: CallbackQuery, db: DB):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    run = await db.ikr_run(st.tg_id)
    if not run:
        await cb.message.answer("Сейчас нет активного варианта.")
        return
    _cancel_timer(st.tg_id)
    v = _unpack(run[1])
    await db.finish_ikr_run(st.tg_id)
    pages = await asyncio.to_thread(render_ikr_answers, v)
    await _send_pages(cb.message, pages, caption="✅ Вариант сдан — вот ответы. Сверься и оцени себя.")


async def _arm(db: DB, bot, tg_id: int, pool: IkrPool, started: datetime, v: IkrVariant) -> None:
    _cancel_timer(tg_id)
    now = datetime.now(TZ)
    delay = max(0.0, (_deadline(pool, started) - now).total_seconds()) * TIME_SCALE
    if delay:
        IKR_TASKS[tg_id] = asyncio.create_task(_deliver_answers(db, bot, tg_id, v, delay))
    else:
        await _deliver_answers(db, bot, tg_id, v, 0)


async def _deliver_answers(db: DB, bot, tg_id: int, v: IkrVariant, delay: float) -> None:
    try:
        if delay:
            await asyncio.sleep(delay)
        if not await db.ikr_run(tg_id):          # уже сдали досрочно
            return
        pages = await asyncio.to_thread(render_ikr_answers, v)
        for p in pages:
            await bot.send_photo(tg_id, BufferedInputFile(p, "ikr_answers.png"))
        await bot.send_message(tg_id, "⏱ Время истекло — вот ответы. Сверься и оцени себя.")
        await db.finish_ikr_run(tg_id)
    except asyncio.CancelledError:
        raise
    except Exception:
        logging.getLogger(__name__).exception("ikr answers %s", tg_id)
    finally:
        IKR_TASKS.pop(tg_id, None)


async def restore_ikr(db: DB, bot, pool: IkrPool | None) -> int:
    """После рестарта: перевзвести таймеры идущих вариантов ИКР."""
    if pool is None:
        return 0
    n = 0
    for tg_id, started_at, payload_json in await db.ikr_runs():
        await _arm(db, bot, tg_id, pool, datetime.fromisoformat(started_at), _unpack(payload_json))
        n += 1
    return n
