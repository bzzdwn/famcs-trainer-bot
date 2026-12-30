"""/blitz: 10 задач «выбери метод» с таймером 10 с. Логика серии — bot.blitz.BlitzRun."""
import asyncio
import time
from dataclasses import dataclass, field
from html import escape

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.blitz import OK, SKIP, TIME_LIMIT, BlitzAnswer, BlitzRun, InvalidTime, countdown_marks, parse_time
from bot.db import DB
from bot.genpool import GEN_FAILED, BlitzStock, BlitzStocks, GenError
from bot.topics import INTEGRALS, LIMITS, SECTION_NAMES, section_of, sections
from bot.render import render_or_text
from core.templates import Template

router = Router()


@dataclass
class BlitzState:
    run: BlitzRun
    run_id: int
    student_id: int
    images: list                       # PNG (bytes) или текст-fallback для каждого условия
    bank: dict[str, Template]          # для topic/difficulty экземпляров в БД
    message: Message                   # куда слать задачи
    sent_at: float = 0.0
    task_msg: Message | None = None
    timer: asyncio.Task | None = field(default=None, repr=False)
    countdown: list = field(default_factory=list)
    section: str = INTEGRALS   # «3…», «2…», «1…» текущей задачи — удалим по её окончании


BLITZ: dict[int, BlitzState] = {}      # chat_id → серия


def cancel_blitz(chat_id: int) -> bool:
    """Оборвать серию (недоигранная в «лучший блиц» не идёт). True — была серия."""
    st = BLITZ.pop(chat_id, None)
    if st and st.timer:
        st.timer.cancel()
    if st:
        asyncio.create_task(clear_countdown(st))
    was_waiting = chat_id in WAIT_TIME          # передумал вводить время — /stop или /train снимают ожидание
    WAIT_TIME.pop(chat_id, None)
    return st is not None or was_waiting


async def clear_countdown(st: BlitzState):
    msgs, st.countdown = st.countdown, []
    for m in msgs:
        try:
            await m.delete()
        except Exception:
            pass


def _idx(st: BlitzState) -> int:
    return st.run.tasks.index(st.run.current())


def _kb(st: BlitzState, idx: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=o, callback_data=f"z:{idx}:{i}")] for i, o in enumerate(st.run.tasks[idx].options)])


QUESTION = {LIMITS: "какая неопределённость?"}


def task_caption(section: str, idx: int, n: int, time_limit: float) -> str:
    return f"{idx + 1}/{n} · {int(time_limit)} с · {QUESTION.get(section, 'какой метод?')}"


async def send_task(chat_id: int, db: DB):
    st = BLITZ.get(chat_id)
    if st is None:
        return
    if st.run.finished:
        await finish(chat_id, db)
        return
    idx = _idx(st)
    caption = task_caption(st.section, idx, len(st.run.tasks), st.run.time_limit)
    img = st.images[idx]
    if isinstance(img, bytes):
        st.task_msg = await st.message.answer_photo(BufferedInputFile(img, "b.png"), caption=caption,
                                                    reply_markup=_kb(st, idx))
    else:
        st.task_msg = await st.message.answer(f"{caption}\n<code>{escape(img)}</code>", reply_markup=_kb(st, idx))
    st.sent_at = time.monotonic()
    st.timer = asyncio.create_task(_timeout(chat_id, idx, db))


def _same_task(chat_id: int, idx: int) -> BlitzState | None:
    st = BLITZ.get(chat_id)
    return st if st and not st.run.finished and _idx(st) == idx else None


async def _timeout(chat_id: int, idx: int, db: DB):
    """Отсчёт «3… 2… 1…» в последние секунды, затем — время вышло. Отменяется при ответе."""
    elapsed = 0.0
    limit = BLITZ[chat_id].run.time_limit if chat_id in BLITZ else TIME_LIMIT
    for at, text in countdown_marks(limit):
        await asyncio.sleep(at - elapsed)
        elapsed = at
        st = _same_task(chat_id, idx)
        if st is None:
            return
        st.countdown.append(await st.message.answer(text))
    await asyncio.sleep(limit - elapsed)
    st = _same_task(chat_id, idx)
    if st is None:
        return
    await clear_countdown(st)
    ans = st.run.answer(None, st.run.time_limit)
    try:
        await st.task_msg.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await st.message.answer(f"⏰ Время! Это: <b>{escape(st.run.tasks[idx].correct)}</b>")
    await record(st, ans, db)
    await send_task(chat_id, db)


async def record(st: BlitzState, ans: BlitzAnswer, db: DB):
    task = st.run.tasks[ans.idx]
    tpl = st.bank.get(task.template_id)
    iid = await db.save_instance(task.instance, tpl.topic if tpl else "", tpl.difficulty if tpl else "")
    sid = await db.start_session(st.student_id, iid, "blitz")
    await db.log_attempt(sid, checkpoint_idx=0, checkpoint_type="blitz", raw_input=ans.chosen or "",
                         verdict=ans.verdict, input_method="button", hint_used=False, attempt_no=1,
                         latency_ms=int(ans.elapsed * 1000))
    await db.finish_session(sid, "solved" if ans.verdict == OK else "revealed")


async def finish(chat_id: int, db: DB):
    st = BLITZ.pop(chat_id, None)
    if st is None:
        return
    sm = st.run.summary()
    await db.finish_blitz_run(st.run_id, sm.score, sm.total)
    lines = [f"<b>Блиц окончен: {sm.score}/{sm.total}</b>"]
    if sm.mistakes:
        lines.append("\nРазбор:")
        for m in sm.mistakes:
            you = "время вышло" if m.chosen is None else f"ты: {escape(m.chosen)}"
            line = f"{m.idx + 1}) <b>{escape(m.correct)}</b> ({you})"
            if m.hint:
                line += f"\n   Признак: {escape(m.hint)}"
            lines.append(line)
    else:
        lines.append("Без ошибок! 🔥")
    t, sec = int(st.run.time_limit), st.section
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Ещё блиц · {t} с", callback_data=f"bt:{t}:{sec}"),
         InlineKeyboardButton(text="Другое время", callback_data=f"bs:{sec}")],
        [InlineKeyboardButton(text="◀ Главное меню", callback_data="me")],
    ])
    await st.message.answer("\n".join(lines), reply_markup=kb)


WAIT_TIME: dict[int, str] = {}         # чат → раздел, где ждём число секунд сообщением
TASK_WORD = {INTEGRALS: "выбери метод", LIMITS: "назови тип неопределённости"}


def blitz_sections(bank: dict[str, Template]) -> list[str]:
    """Разделы, в которых есть шаблоны для блица."""
    return [s for s in sections(bank) if any(t.blitz_method and section_of(t.topic) == s for t in bank.values())]


async def ask_section(message: Message, tg_id: int, db: DB, bank: dict[str, Template]):
    """/blitz: раздел (если их больше одного), затем время."""
    if not await db.get_student_by_tg(tg_id):
        await message.answer("Сначала зарегистрируйся: /start")
        return
    secs = blitz_sections(bank)
    if len(secs) == 1:
        await ask_time(message, tg_id, db, secs[0])
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        *[[InlineKeyboardButton(text=SECTION_NAMES[s], callback_data=f"bs:{s}")] for s in secs],
        [InlineKeyboardButton(text="◀ Главное меню", callback_data="me")],
    ])
    await message.answer("⚡ Блиц: по какому разделу?", reply_markup=kb)


async def ask_time(message: Message, tg_id: int, db: DB, section: str = INTEGRALS):
    """Шаг перед блицем: стандартные 10 с или своё время."""
    if not await db.get_student_by_tg(tg_id):
        await message.answer("Сначала зарегистрируйся: /start")
        return
    WAIT_TIME.pop(message.chat.id, None)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"⏱ {int(TIME_LIMIT)} с", callback_data=f"bt:{int(TIME_LIMIT)}:{section}"),
        InlineKeyboardButton(text="Указать вручную", callback_data=f"bt:custom:{section}")],
        [InlineKeyboardButton(text="◀ Главное меню", callback_data="me")],
    ])
    await message.answer(f"⚡ Блиц: 10 задач — {TASK_WORD.get(section, 'выбери метод')}. "
                         "Сколько времени на карточку?", reply_markup=kb)


async def start_blitz(message: Message, tg_id: int, db: DB, bank: dict[str, Template], time_limit: int,
                      stock: BlitzStock, section: str = INTEGRALS):
    student = await db.get_student_by_tg(tg_id)
    if not student:
        await message.answer("Сначала зарегистрируйся: /start")
        return
    WAIT_TIME.pop(message.chat.id, None)
    await message.answer(f"⚡ Блиц: 10 задач, {time_limit} секунд на каждую — {TASK_WORD.get(section, 'выбери метод')}.\n"
                         "Готовлю задачи…")
    try:
        tasks = await stock.take()
    except GenError:                                  # прошлую задачу не закрываем: серии нет
        await message.answer(GEN_FAILED, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Ещё раз", callback_data=f"bt:{time_limit}:{section}")]]))
        return
    from bot.handlers.train import close_current      # ленивый импорт: train ↔ blitz
    await close_current(message.chat.id, db)
    cancel_blitz(message.chat.id)
    run = BlitzRun.from_tasks(tasks, time_limit=time_limit)
    images = await asyncio.to_thread(
        lambda: [render_or_text(t.instance.statement_latex, t.instance.statement_latex) for t in run.tasks])
    run_id = await db.start_blitz_run(student.id, time_limit=time_limit, section=section)
    BLITZ[message.chat.id] = BlitzState(run, run_id, student.id, images, dict(bank), message, section=section)
    for n in ("3", "2", "1"):
        await message.answer(n)
        await asyncio.sleep(1)
        if message.chat.id not in BLITZ:          # /stop во время отсчёта
            return
    await send_task(message.chat.id, db)


@router.message(Command("blitz"))
async def cmd_blitz(message: Message, db: DB, bank: dict[str, Template]):
    await ask_section(message, message.from_user.id, db, bank)


@router.callback_query(F.data == "blitz")              # старая кнопка в чатах: спросим раздел
async def cb_blitz(cb: CallbackQuery, db: DB, bank: dict[str, Template]):
    await cb.answer()
    await ask_section(cb.message, cb.from_user.id, db, bank)


@router.callback_query(F.data.startswith("bs:"))
async def cb_section(cb: CallbackQuery, db: DB, bank: dict[str, Template]):
    section = cb.data[3:]
    if section not in blitz_sections(bank):
        await cb.answer("В этом разделе блица пока нет", show_alert=True)
        return
    await cb.answer()
    await ask_time(cb.message, cb.from_user.id, db, section)


@router.callback_query(F.data.startswith("bt:"))
async def cb_time(cb: CallbackQuery, db: DB, bank: dict[str, Template], stock: BlitzStocks):
    await cb.answer()
    await cb.message.edit_reply_markup(reply_markup=None)
    choice, _, section = cb.data[3:].partition(":")
    section = section or INTEGRALS                     # старые кнопки «bt:10» — интегралы
    if choice == "custom":
        WAIT_TIME[cb.message.chat.id] = section
        await cb.message.answer("Напиши, сколько секунд на карточку: от 5 до 60, кратное 5 (например, 25).")
        return
    await start_blitz(cb.message, cb.from_user.id, db, bank, time_limit=int(choice), stock=stock[section],
                      section=section)


@router.message(F.text & ~F.text.startswith("/"), F.chat.id.func(lambda cid: cid in WAIT_TIME))
async def on_time_text(message: Message, db: DB, bank: dict[str, Template], stock: BlitzStocks):
    try:
        seconds = parse_time(message.text)
    except InvalidTime as e:
        await message.answer(escape(str(e)))
        return
    section = WAIT_TIME.get(message.chat.id, INTEGRALS)
    await start_blitz(message, message.from_user.id, db, bank, time_limit=seconds, stock=stock[section],
                      section=section)


@router.callback_query(F.data.startswith("z:"))
async def cb_answer(cb: CallbackQuery, db: DB):
    st = BLITZ.get(cb.message.chat.id)
    _, idx, i = cb.data.split(":")
    if st is None or st.run.finished or _idx(st) != int(idx):
        await cb.answer("Уже неактуально")
        return
    elapsed = time.monotonic() - st.sent_at         # фиксируем до любых await
    if st.timer:
        st.timer.cancel()
    ans = st.run.answer(int(i), elapsed)
    await clear_countdown(st)
    task = st.run.tasks[ans.idx]
    await cb.answer()
    await cb.message.edit_reply_markup(reply_markup=None)
    if ans.verdict == OK:
        await cb.message.answer("✅ Верно!")
    elif ans.verdict == SKIP:
        await cb.message.answer(f"⏰ Не успел. Это: <b>{escape(task.correct)}</b>")
    else:
        await cb.message.answer(f"❌ Неверно. Это: <b>{escape(task.correct)}</b>")
    await record(st, ans, db)
    await send_task(cb.message.chat.id, db)


@router.message(Command("stop"))
async def cmd_stop_blitz(message: Message):
    if not cancel_blitz(message.chat.id):
        raise SkipHandler()                            # нет блица — пусть /stop обработает тренировка
    await message.answer("Блиц прерван. /blitz — заново, /train — тренировка.")
