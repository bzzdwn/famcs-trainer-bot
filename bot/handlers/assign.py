"""Задание глазами студента: сообщение из /assign → разминка → задачи по порядку («Пропустить» — в конец) → итог.
Состояние — в БД (assignment_progress / assignment_sessions): переживает рестарт, старые кнопки работают."""
from html import escape

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot.assignment import (HINTS, OK, REVEALED, Assignment, AssignmentError, assignments_path, load_assignments,
                            next_item, skip)
from bot.config import Settings
from bot.db import DB, Progress, Student
from bot.genpool import GenPool
from bot.handlers import train
from bot.handlers.train import btn, kb
from bot.topics import topic_title
from core.templates import Template

router = Router()
KNOWN: dict[str, Assignment] = {}        # задания, загруженные в этом процессе: итог из finish() без settings/bank


def get(settings: Settings, bank: dict[str, Template], aid: str) -> Assignment | None:
    try:
        a = load_assignments(assignments_path(settings), bank).get(aid)
    except AssignmentError:
        return None
    if a:
        KNOWN[a.id] = a
    return a


def deadline_text(a: Assignment) -> str:
    return a.deadline.strftime("%d.%m %H:%M")


def intro_text(a: Assignment) -> str:
    return f"<b>📋 {escape(a.title)}</b>\nСрок: до {deadline_text(a)}\n\n{escape(a.intro)}"


def cheat(a: Assignment, bank: dict[str, Template]) -> list:
    tpl = bank.get(a.items[0].template)
    return train.cheat_row(tpl.topic) if tpl else []


def intro_kb(a: Assignment, bank: dict[str, Template]) -> InlineKeyboardMarkup:
    return kb(cheat(a, bank), [btn("Начать ▶", f"as:go:{a.id}")])


def _order(a: Assignment, prog: Progress) -> list[str]:
    """Очередь студента, согласованная с файлом: убранные номера выкидываем, новые — в конец."""
    have = [n for n in prog.order if a.item(n)]
    return have + [n for n in a.order if n not in have]


def summary(a: Assignment, prog: Progress, results: dict) -> str:
    grades = [r.grade for r in results.values()]
    lines = [f"🎉 <b>Задание «{escape(a.title)}» выполнено!</b>",
             f"Разминка: {prog.warmup_score}/{len(a.warmup)}",
             f"✅ С первой попытки, без подсказок: {grades.count(OK)}",
             f"🟡 С ошибками или подсказками: {grades.count(HINTS)}",
             f"❌ С показом ответа: {grades.count(REVEALED)}"]
    weak: dict[str, list[str]] = {}
    for it in a.items:
        r = results.get(it.number)
        if r and r.grade != OK:
            weak.setdefault(topic_title(it.topic), []).append(it.number)
    if weak:
        lines.append("\n<b>Что повторить:</b>")
        lines += [f"• {escape(t)} — № {', '.join(nums)}" for t, nums in weak.items()]
    else:
        lines.append("\nВсё с первой попытки — отлично!")
    return "\n".join(lines)


async def ask(message: Message, a: Assignment, q_idx: int) -> None:
    q = a.warmup[q_idx]
    await message.answer(f"<b>Разминка {q_idx + 1}/{len(a.warmup)}.</b> {escape(q.prompt)}",
                         reply_markup=kb(*[[btn(o, f"as:w:{a.id}:{q_idx}:{k}")] for k, o in enumerate(q.options)]))


async def go(message: Message, db: DB, bank: dict[str, Template], gen: GenPool, st: Student, a: Assignment) -> None:
    """Следующий шаг задания: вопрос разминки, задача или итог."""
    prog = await db.start_assignment(st.id, a.id, a.order)
    if prog.warmup_idx < len(a.warmup):
        await ask(message, a, prog.warmup_idx)
        return
    results = {r.item: r for r in await db.assignment_results(a.id, st.id)}
    nxt = next_item(_order(a, prog), set(results))
    if nxt is None:
        if not prog.finished_at:
            await db.save_assignment(st.id, a.id, finished=True)
        await message.answer(summary(a, prog, results), reply_markup=kb(cheat(a, bank)) if cheat(a, bank) else None)
        return
    tpl = bank.get(a.item(nxt).template)
    if tpl is None:
        await message.answer("Эта задача сейчас недоступна — напиши преподавателю.")
        return
    await train.offer(message, db, gen, tpl, tpl.topic, tpl.difficulty, retry=f"as:go:{a.id}",
                      title=f"📋 {escape(a.title)} · задача {len(results) + 1}/{len(a.items)} · № {escape(nxt)}.",
                      extra_rows=([btn("Пропустить ⏭", f"as:skip:{a.id}:{nxt}")],), assignment=(a.id, nxt))


async def after_task(message: Message, db: DB, aid: str, student_tg: int, lines: list[str], plot: list) -> bool:
    """После решённой задачи задания: если номеров не осталось — разбор задачи и итог. True — отправлено."""
    a = KNOWN.get(aid)
    st = await db.get_student_by_tg(student_tg)
    if a is None or st is None:
        return False
    prog = await db.assignment_progress(st.id, aid)
    results = {r.item: r for r in await db.assignment_results(aid, st.id)}
    if prog is None or next_item(_order(a, prog), set(results)) is not None:
        return False
    if not prog.finished_at:
        await db.save_assignment(st.id, aid, finished=True)
    await message.answer("\n".join(lines), reply_markup=kb(plot) if plot else None)
    await message.answer(summary(a, prog, results))
    return True


async def _student_and_assignment(cb: CallbackQuery, db: DB, settings: Settings, bank: dict, aid: str):
    st = await train.require_student(cb.message, db, cb.from_user.id)
    if not st:
        return None, None
    a = get(settings, bank, aid)
    if a is None:
        await cb.message.answer("Это задание больше недоступно.")
        return st, None
    return st, a


@router.callback_query(F.data.startswith("as:go:"))
async def cb_go(cb: CallbackQuery, db: DB, bank: dict[str, Template], settings: Settings, gen: GenPool):
    await cb.answer()
    st, a = await _student_and_assignment(cb, db, settings, bank, cb.data.split(":", 2)[2])
    if a:
        await go(cb.message, db, bank, gen, st, a)


@router.callback_query(F.data.startswith("as:w:"))
async def cb_warmup(cb: CallbackQuery, db: DB, bank: dict[str, Template], settings: Settings, gen: GenPool):
    _, _, aid, q_idx, k = cb.data.split(":")
    st, a = await _student_and_assignment(cb, db, settings, bank, aid)
    if not a:
        await cb.answer()
        return
    prog = await db.start_assignment(st.id, a.id, a.order)
    q_idx, k = int(q_idx), int(k)
    if prog.warmup_idx != q_idx or q_idx >= len(a.warmup) or k >= len(a.warmup[q_idx].options):
        await cb.answer("Этот вопрос уже позади")
        return
    await cb.answer()
    await cb.message.edit_reply_markup(reply_markup=None)
    q = a.warmup[q_idx]
    right = q.options[k] == q.correct
    await db.save_assignment(st.id, a.id, warmup_idx=q_idx + 1, warmup_score=prog.warmup_score + right)
    head = "✅ Верно." if right else f"❌ Верный ответ: {escape(q.correct)}."
    await cb.message.answer(f"{head} {escape(q.explain)}")
    await go(cb.message, db, bank, gen, st, a)


@router.callback_query(F.data.startswith("as:skip:"))
async def cb_skip(cb: CallbackQuery, db: DB, bank: dict[str, Template], settings: Settings, gen: GenPool):
    _, _, aid, number = cb.data.split(":", 3)
    await cb.answer()
    st, a = await _student_and_assignment(cb, db, settings, bank, aid)
    if not a:
        return
    chat = cb.message.chat.id
    cur = train.ACTIVE.get(chat) or train.OFFERED.get(chat)
    if cur and cur.assignment == (aid, number):
        await train.close_current(chat, db)
    prog = await db.start_assignment(st.id, a.id, a.order)
    await db.save_assignment(st.id, a.id, order=skip(_order(a, prog), number))
    await go(cb.message, db, bank, gen, st, a)


async def me_lines(db: DB, settings: Settings, bank: dict[str, Template], st: Student) -> tuple[list[str], list]:
    """/me: строки о начатых заданиях и кнопки «Продолжить»."""
    try:
        alls = load_assignments(assignments_path(settings), bank)
    except AssignmentError:
        return [], []
    lines, rows = [], []
    for a in alls.values():
        prog = await db.assignment_progress(st.id, a.id)
        if prog is None:
            continue
        KNOWN[a.id] = a
        done = len(await db.assignment_results(a.id, st.id))
        state = "выполнено ✅" if prog.finished_at else f"до {deadline_text(a)}"
        lines.append(f"📋 {escape(a.title)}: {done}/{len(a.items)} · {state}")
        rows.append([btn("Итог задания" if prog.finished_at else f"Продолжить: {a.title}", f"as:go:{a.id}")])
    return lines, rows
