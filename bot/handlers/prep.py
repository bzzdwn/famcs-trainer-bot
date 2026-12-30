"""/prep — подготовка к экзамену: выбор темпа, дневной план, выжимки, квизы, 2 пуша в день."""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from bot.config import Settings
from bot.db import TZ, DB
from bot.formula import formula_keyboard
from bot.handlers.train import btn, kb, require_student
from bot.prep import (
    STATUS_ICON,
    DailyPlan,
    GeneralQuizItem,
    PrepBank,
    PrepError,
    PrepPlan,
    PrepQuestion,
    QuizCard,
    build_daily_plan,
    build_general_blitz,
    build_quiz,
    load_general_quiz_cached,
    load_prep_cached,
    prep_dir_of,
)
from bot.prep_grader import JevGrader, extract_theory_latex
from bot.prep_visuals import render_question_card, render_visual

router = Router()

TIME_SCALE = 1.0                        # тесты ускоряют планировщик
MORNING_HOURS = (8, 9, 10, 11, 12, 14)
EVENING_HOURS = (18, 19, 20, 21, 22)
DAILY_QUIZ_LIMIT = 8
MORE_QUIZ_LIMIT = 5
BLITZ_LIMIT = 8
BLITZ_MORE_LIMIT = 5
AUTO_PAUSE_DAYS = 2


@dataclass
class WizardState:
    pace_days: int = 7
    exam_date: date | None = None
    skip_sections: set[str] = field(default_factory=set)
    morning_hour: int = 10
    evening_hour: int = 20
    push_enabled: bool = True
    miss_policy: str = "shift"
    awaiting_pace: bool = False


@dataclass
class QuizSession:
    mode: str                           # "daily" | "topic" | "test"
    cards: list[QuizCard]
    idx: int = 0
    score: int = 0
    seen: set[str] = field(default_factory=set)
    question_ids: list[str] = field(default_factory=list)
    section_id: str | None = None


@dataclass
class BlitzSession:
    items: list[GeneralQuizItem]
    idx: int = 0
    score: int = 0
    seen: set[str] = field(default_factory=set)
    awaiting_self: bool = False
    formula_kb_shown: bool = False


PREP_WIZARD: dict[int, WizardState] = {}       # tg_id → мастер настройки
PREP_QUIZ: dict[int, QuizSession] = {}         # tg_id → текущий квиз
PREP_BLITZ: dict[int, BlitzSession] = {}       # tg_id → сквозной блиц по семестру (свободный ввод)
PREP_REPORT: dict[int, tuple[str, str]] = {}   # tg_id → (kind: 'q'|'c', target_id) для отправки жалобы


def prep_bank_of(settings: Settings) -> PrepBank | None:
    p = prep_dir_of(settings)
    if not (p / "sections.yaml").exists():
        return None
    try:
        return load_prep_cached(p)
    except (PrepError, OSError) as exc:
        logging.warning("prep: %s", exc)
        return None


def _today() -> date:
    return datetime.now(TZ).date()


def _chunks(items: list, n: int) -> list[list]:
    return [items[i:i + n] for i in range(0, len(items), n)]


def _parse_custom_pace(text: str, today: date) -> tuple[int, date | None] | None:
    """Разобрать ввод студента: число дней «10» или дата «14.01» / «14.01.2027»."""
    s = text.strip()
    if s.isdigit():
        d = int(s)
        if 1 <= d <= 60:
            return d, today + timedelta(days=d)
        return None
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?", s)
    if not m:
        return None
    day, mon = int(m.group(1)), int(m.group(2))
    year = int(m.group(3)) if m.group(3) else today.year
    try:
        dt = date(year, mon, day)
    except ValueError:
        return None
    if not m.group(3) and dt <= today:
        try:
            dt = date(year + 1, mon, day)
        except ValueError:
            return None
    diff = (dt - today).days
    if diff < 1 or diff > 90:
        return None
    return diff, dt


# --- Тексты и клавиатуры -----------------------------------------------------

def _pace_kb() -> InlineKeyboardMarkup:
    return kb(
        [btn("5 дней", "pr:w_pace:5"), btn("7 дней", "pr:w_pace:7")],
        [btn("10 дней", "pr:w_pace:10"), btn("14 дней", "pr:w_pace:14")],
        [btn("Своё число / дата", "pr:w_pace_custom"), btn("Свой темп (без пушей)", "pr:w_pace:0")],
    )


def _sections_kb(bank: PrepBank, skip: set[str]) -> InlineKeyboardMarkup:
    rows = []
    for s in bank.sections:
        mark = "⬜️" if s.id in skip else "✅"
        rows.append([btn(f"{mark} {s.short} ({len(s.questions)})", f"pr:w_sec:{s.id}")])
    rows.append([btn("Дальше →", "pr:w_sec_done")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _hours_kb(hours: tuple[int, ...], prefix: str, allow_off: bool = False) -> InlineKeyboardMarkup:
    btns = [btn(f"{h:02d}:00", f"{prefix}:{h}") for h in hours]
    rows = _chunks(btns, 3)
    if allow_off:
        rows.append([btn("Без пушей", "pr:w_nopush")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _miss_kb() -> InlineKeyboardMarkup:
    return kb(
        [btn("Сдвигать план (без долга)", "pr:w_miss:shift")],
        [btn("Уплотнять до даты экзамена", "pr:w_miss:compress")],
    )


def _menu_text(bank: PrepBank, plan: PrepPlan, states: dict[str, str], today: date) -> str:
    day = build_daily_plan(bank, plan, states, today)
    pace = f"{plan.pace_days} дн." + (f" (до {plan.exam_date:%d.%m})" if plan.exam_date else "")
    if not plan.push_enabled:
        push = "выключены"
    elif plan.paused:
        push = "на паузе"
    else:
        push = f"{plan.morning_hour:02d}:00 и {plan.evening_hour:02d}:00"
    pol = "сдвиг очереди" if plan.miss_policy == "shift" else "уплотнение до даты"
    skip_cnt = len(plan.skip_sections)
    lines = [
        "<b>📚 Подготовка к экзамену</b>",
        f"Прогресс: <b>{day.done_count} / {day.total_count}</b> вопросов отмечено «✅ Знаю»",
        f"Темп: {pace} · пропуск: {pol}",
        f"Пуши: {push}" + (f" · пропущено разделов: {skip_cnt}" if skip_cnt else ""),
    ]
    if day.questions:
        lines.append(f"\nНа сегодня в плане: <b>{len(day.questions)}</b> вопр.")
    else:
        lines.append("\n🎉 Все выбранные вопросы отмечены «Знаю»! Можно гонять тест и слабые места.")
    return "\n".join(lines)


def _menu_kb(plan: PrepPlan) -> InlineKeyboardMarkup:
    rows = [
        [btn("📅 План на сегодня", "pr:today"), btn("📝 Вечерний опрос", "pr:quiz:daily")],
        [btn("🎯 Прогон к тесту", "pr:quiz:test"), btn("📚 Опрос по теме", "pr:quiz_topics")],
        [btn("⚡ Блиц по семестру", "pb:start")],
        [btn("📋 Все вопросы (карта)", "pr:map"), btn("⚙️ Настройки", "pr:settings")],
    ]
    if plan.paused:
        rows.insert(0, [btn("▶️ Возобновить пуши", "pr:resume")])
    rows.append([btn("◀ Главное меню", "me")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _daily_text(day: DailyPlan, states: dict[str, str], *, header: str = "📅 План на сегодня") -> str:
    if not day.questions:
        return "🎉 На сегодня новых вопросов нет — все выбранные уже отмечены «✅ Знаю»!\nМожно пройти «🎯 Прогон к тесту»."
    sec_title = day.primary_section.title if day.primary_section else ""
    lines = [
        f"<b>{header}</b> ({len(day.questions)} вопр. · осталось {day.remaining_count}, дн.: {day.days_left})",
    ]
    if sec_title:
        lines.append(f"<i>Раздел: {escape(sec_title)}</i>")
    lines.append("")
    for q in day.questions:
        ico = STATUS_ICON.get(states.get(q.id, "new"), "⚪️")
        tag = " 🎯" if q.in_test else ""
        lines.append(f"{ico} <b>№{q.no}</b>. {escape(q.title)}{tag}")
    lines.append("\nНажми на номер вопроса, чтобы открыть выжимку и отметить прогресс.")
    return "\n".join(lines)


def _daily_kb(day: DailyPlan, *, with_pause: bool = False) -> InlineKeyboardMarkup:
    q_btns = [btn(f"№{q.no}", f"pr:q:{q.id}") for q in day.questions]
    rows = _chunks(q_btns, 5)
    rows.append([btn("📝 Опрос по дню", "pr:quiz:daily"), btn("📚 Опрос по теме", "pr:quiz_topics")])
    if day.primary_section and day.primary_section.train_section:
        rows.append([btn("🧮 Задачи по теме (/train)", f"sec:{day.primary_section.train_section}")])
    if with_pause:
        rows.append([btn("🔕 Пауза пушей", "pr:pause"), btn("Меню /prep", "pr:menu")])
    else:
        rows.append([btn("⬅️ Меню", "pr:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _question_text(q: PrepQuestion, sec_title: str, status: str) -> str:
    ico = STATUS_ICON.get(status, "⚪️")
    tag = " · 🎯 <i>входит в тест</i>" if q.in_test else ""
    lines = [f"<b>№{q.no}. {escape(q.title)}</b>", f"<i>{escape(sec_title)}</i>{tag} · статус: {ico}", ""]
    if not q.ready:
        lines.append("Краткая выжимка по этому вопросу ещё готовится — пока можно свериться с конспектом и отметить свой статус.")
        return "\n".join(lines)
    lines.append(escape(q.summary))
    if q.proof_idea:
        lines.append("\n<b>Идея доказательства:</b>")
        for i, step in enumerate(q.proof_idea, 1):
            lines.append(f"{i}. {escape(step)}")
    return "\n".join(lines)


def _question_kb(q: PrepQuestion) -> InlineKeyboardMarkup:
    rows = [
        [btn("✅ Знаю", f"pr:st:{q.id}:ok"), btn("🤔 Слабо", f"pr:st:{q.id}:weak"),
         btn("❌ Повторить", f"pr:st:{q.id}:repeat")],
    ]
    if q.quiz:
        rows.append([btn("📝 Мини-опрос по вопросу", f"pr:quiz_q:{q.id}")])
    rows.append([btn("🚩 Сообщить об ошибке", f"pr:rep:q:{q.id}")])
    rows.append([btn("⬅️ К плану дня", "pr:today"), btn("📋 Раздел", f"pr:sec:{q.section_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _send_today(target, bank: PrepBank, plan: PrepPlan, states: dict[str, str],
                      today: date, *, header: str = "📅 План на сегодня", with_pause: bool = False) -> None:
    day = build_daily_plan(bank, plan, states, today)
    text = _daily_text(day, states, header=header)
    markup = _daily_kb(day, with_pause=with_pause)
    vis = render_visual(day.primary_section.overview_visual) if (day.questions and day.primary_section) else None
    if vis:
        await target.answer_photo(BufferedInputFile(vis, "overview.png"),
                                  caption=f"Схема: {escape(day.primary_section.title)}")
    await target.answer(text, reply_markup=markup)


async def _send_quiz_card(message, sess: QuizSession) -> None:
    card = sess.cards[sess.idx]
    tag = " 🎯" if card.in_test else ""
    title = {"daily": "Вечерний опрос", "topic": "Опрос по теме", "test": "Прогон к тесту"}[sess.mode]
    text = f"<b>{title}</b> ({sess.idx + 1}/{len(sess.cards)}){tag}\n\n{escape(card.prompt)}"
    rows = [[btn(opt, f"pr:qa:{i}")] for i, opt in enumerate(card.options)]
    rows.append([btn("🚩 Ошибка в вопросе", f"pr:rep:c:{card.id}"), btn("✖ Завершить", "pr:qstop")])
    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


# --- Команда /prep и вход из /me --------------------------------------------

async def _open_prep(message: Message, tg_id: int, db: DB, settings: Settings) -> None:
    st = await require_student(message, db, tg_id)
    if not st:
        return
    bank = prep_bank_of(settings)
    if bank is None:
        await message.answer("Материалы для подготовки к экзамену ещё не загружены.")
        return
    await db.reset_prep_missed(st.id)
    plan = await db.get_prep_plan(st.id)
    if plan is None:
        PREP_WIZARD[tg_id] = WizardState()
        await message.answer(
            "<b>📚 Подготовка к экзамену по матанализу</b>\n\n"
            "Настроим твой личный темп — можно поменять в любой момент.\n"
            "<b>Шаг 1/4.</b> За сколько дней хочешь пройти программу?",
            reply_markup=_pace_kb(),
        )
        return
    states = await db.get_prep_states(st.id)
    await message.answer(_menu_text(bank, plan, states, _today()), reply_markup=_menu_kb(plan))


@router.message(Command("prep"))
async def cmd_prep(message: Message, db: DB, settings: Settings):
    await _open_prep(message, message.from_user.id, db, settings)


@router.callback_query(F.data == "pr:menu")
async def cb_menu(cb: CallbackQuery, db: DB, settings: Settings):
    await cb.answer()
    await _open_prep(cb.message, cb.from_user.id, db, settings)


# --- Мастер настройки --------------------------------------------------------

@router.callback_query(F.data == "pr:settings")
async def cb_settings(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    old = await db.get_prep_plan(st.id)
    PREP_WIZARD[cb.from_user.id] = WizardState(
        pace_days=old.pace_days if old else 7,
        exam_date=old.exam_date if old else None,
        skip_sections=set(old.skip_sections) if old else set(),
        morning_hour=old.morning_hour if old else 10,
        evening_hour=old.evening_hour if old else 20,
        push_enabled=old.push_enabled if old else True,
        miss_policy=old.miss_policy if old else "shift",
    )
    await cb.message.answer("<b>⚙️ Настройка темпа · Шаг 1/4</b>\nЗа сколько дней хочешь пройти программу?",
                            reply_markup=_pace_kb())


@router.callback_query(F.data == "pr:w_pace_custom")
async def cb_pace_custom(cb: CallbackQuery):
    await cb.answer()
    w = PREP_WIZARD.setdefault(cb.from_user.id, WizardState())
    w.awaiting_pace = True
    await cb.message.answer("Напиши число дней (например, <code>12</code>) или дату экзамена (например, <code>15.01</code>):")


@router.message(lambda m: m.from_user is not None and m.from_user.id in PREP_WIZARD
                and PREP_WIZARD[m.from_user.id].awaiting_pace and bool(m.text))
async def msg_custom_pace(message: Message, settings: Settings):
    w = PREP_WIZARD[message.from_user.id]
    parsed = _parse_custom_pace(message.text, _today())
    if not parsed:
        await message.answer("Не понял. Введи число от 1 до 60 или дату в формате <code>15.01</code>.")
        return
    w.pace_days, w.exam_date = parsed
    w.awaiting_pace = False
    bank = prep_bank_of(settings)
    if not bank:
        return
    await message.answer(
        "<b>Шаг 2/4.</b> Какие разделы включить в план? Нажми на раздел, чтобы пропустить его:",
        reply_markup=_sections_kb(bank, w.skip_sections),
    )


@router.callback_query(F.data.startswith("pr:w_pace:"))
async def cb_pace(cb: CallbackQuery, settings: Settings):
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    days = int(cb.data.split(":")[2])
    w = PREP_WIZARD.setdefault(cb.from_user.id, WizardState())
    w.awaiting_pace = False
    if days == 0:
        w.pace_days = 14
        w.exam_date = None
        w.push_enabled = False
    else:
        w.pace_days = days
        w.exam_date = _today() + timedelta(days=days)
        w.push_enabled = True
    await cb.message.answer(
        "<b>Шаг 2/4.</b> Какие разделы включить в план? Нажми на раздел, чтобы пропустить его:",
        reply_markup=_sections_kb(bank, w.skip_sections),
    )


@router.callback_query(F.data.startswith("pr:w_sec:"))
async def cb_toggle_section(cb: CallbackQuery, settings: Settings):
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    sec_id = cb.data.split(":", 2)[2]
    w = PREP_WIZARD.setdefault(cb.from_user.id, WizardState())
    if sec_id in w.skip_sections:
        w.skip_sections.remove(sec_id)
    elif len(w.skip_sections) + 1 < len(bank.sections):
        w.skip_sections.add(sec_id)
    try:
        await cb.message.edit_reply_markup(reply_markup=_sections_kb(bank, w.skip_sections))
    except Exception:
        pass


@router.callback_query(F.data == "pr:w_sec_done")
async def cb_sec_done(cb: CallbackQuery):
    await cb.answer()
    w = PREP_WIZARD.setdefault(cb.from_user.id, WizardState())
    if not w.push_enabled:
        await cb.message.answer(
            "<b>Шаг 4/4.</b> Что делать, если пропустишь день?",
            reply_markup=_miss_kb(),
        )
        return
    await cb.message.answer(
        "<b>Шаг 3/4.</b> Во сколько присылать утренний план (время Минска)?",
        reply_markup=_hours_kb(MORNING_HOURS, "pr:w_mh", allow_off=True),
    )


@router.callback_query(F.data == "pr:w_nopush")
async def cb_nopush(cb: CallbackQuery):
    await cb.answer()
    w = PREP_WIZARD.setdefault(cb.from_user.id, WizardState())
    w.push_enabled = False
    await cb.message.answer("<b>Шаг 4/4.</b> Что делать, если пропустишь день?", reply_markup=_miss_kb())


@router.callback_query(F.data.startswith("pr:w_mh:"))
async def cb_morning_hour(cb: CallbackQuery):
    await cb.answer()
    w = PREP_WIZARD.setdefault(cb.from_user.id, WizardState())
    w.morning_hour = int(cb.data.split(":")[2])
    w.push_enabled = True
    await cb.message.answer(
        "Во сколько присылать вечерний опрос?",
        reply_markup=_hours_kb(EVENING_HOURS, "pr:w_eh", allow_off=False),
    )


@router.callback_query(F.data.startswith("pr:w_eh:"))
async def cb_evening_hour(cb: CallbackQuery):
    await cb.answer()
    w = PREP_WIZARD.setdefault(cb.from_user.id, WizardState())
    w.evening_hour = int(cb.data.split(":")[2])
    await cb.message.answer(
        "<b>Шаг 4/4.</b> Что делать, если пропустишь день?",
        reply_markup=_miss_kb(),
    )


@router.callback_query(F.data.startswith("pr:w_miss:"))
async def cb_miss_policy(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    w = PREP_WIZARD.pop(cb.from_user.id, WizardState())
    w.miss_policy = cb.data.split(":")[2]
    plan = PrepPlan(
        student_id=st.id,
        pace_days=w.pace_days,
        exam_date=w.exam_date,
        skip_sections=tuple(sorted(w.skip_sections)),
        morning_hour=w.morning_hour,
        evening_hour=w.evening_hour,
        push_enabled=w.push_enabled,
        miss_policy=w.miss_policy,
        started_at=_today(),
    )
    await db.save_prep_plan(plan)
    bank = prep_bank_of(settings)
    if not bank:
        return
    states = await db.get_prep_states(st.id)
    await cb.message.answer("✅ План сохранён!\n\n" + _menu_text(bank, plan, states, _today()),
                            reply_markup=_menu_kb(plan))


# --- План дня, карточка вопроса, светофор, карта -----------------------------

@router.callback_query(F.data == "pr:today")
async def cb_today(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    bank = prep_bank_of(settings)
    plan = await db.get_prep_plan(st.id)
    if not bank or not plan:
        await _open_prep(cb.message, cb.from_user.id, db, settings)
        return
    await db.reset_prep_missed(st.id)
    states = await db.get_prep_states(st.id)
    await _send_today(cb.message, bank, plan, states, _today())


@router.callback_query(F.data.startswith("pr:q:"))
async def cb_question(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    q_id = cb.data.split(":", 2)[2]
    if q_id not in bank._by_id:
        await cb.message.answer("Вопрос не найден.")
        return
    await db.reset_prep_missed(st.id)
    q = bank.question(q_id)
    sec = bank.section(q.section_id)
    states = await db.get_prep_states(st.id)
    status = states.get(q.id, "new")
    markup = _question_kb(q)
    if q.ready:
        try:
            card_png = await asyncio.to_thread(render_question_card, q, sec.title)
            ico = STATUS_ICON.get(status, "⚪️")
            tag = " · 🎯 <i>тест</i>" if q.in_test else ""
            cap = f"<b>№{q.no}. {escape(q.title)}</b>{tag} · {ico}"
            await cb.message.answer_photo(BufferedInputFile(card_png, f"{q.id}.png"),
                                          caption=cap, reply_markup=markup)
            return
        except Exception as exc:
            logging.warning("prep card render %s: %s", q.id, exc)
    text = _question_text(q, sec.title, status)
    await cb.message.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("pr:st:"))
async def cb_set_status(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    _, _, q_id, status = cb.data.split(":", 3)
    await db.set_prep_question_status(st.id, q_id, status)
    await db.reset_prep_missed(st.id)
    lbl = {"ok": "✅ Отмечено: Знаю", "weak": "🤔 Отмечено: Слабо", "repeat": "❌ Отмечено: Повторить"}[status]
    await cb.answer(lbl)


@router.callback_query(F.data == "pr:map")
async def cb_map(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    states = await db.get_prep_states(st.id)
    rows = []
    for s in bank.sections:
        done = sum(states.get(q.id) == "ok" for q in s.questions)
        rows.append([btn(f"{s.short}: {done}/{len(s.questions)}", f"pr:sec:{s.id}")])
    rows.append([btn("⬅️ Меню", "pr:menu")])
    await cb.message.answer("<b>📋 Все разделы курса</b>\nВыбери раздел, чтобы открыть любой вопрос:",
                            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("pr:sec:"))
async def cb_section(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    sec_id = cb.data.split(":", 2)[2]
    if sec_id not in bank._sec_by_id:
        return
    sec = bank.section(sec_id)
    states = await db.get_prep_states(st.id)
    lines = [f"<b>{escape(sec.title)}</b>\n"]
    for q in sec.questions:
        ico = STATUS_ICON.get(states.get(q.id, "new"), "⚪️")
        tag = " 🎯" if q.in_test else ""
        lines.append(f"{ico} <b>№{q.no}</b>. {escape(q.title)}{tag}")
    rows = _chunks([btn(f"№{q.no}", f"pr:q:{q.id}") for q in sec.questions], 5)
    rows.append([btn("📝 Опрос по разделу", f"pr:quiz_sec:{sec.id}")])
    rows.append([btn("⬅️ К разделам", "pr:map"), btn("Меню", "pr:menu")])
    await cb.message.answer("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


# --- Квизы (дневной, по теме, по вопросу, прогон к тесту) --------------------

@router.callback_query(F.data == "pr:quiz_topics")
async def cb_quiz_topics(cb: CallbackQuery, settings: Settings):
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    rows = []
    for s in bank.sections:
        cnt = len(bank.cards_for_section(s.id))
        if cnt:
            rows.append([btn(f"{s.short} ({cnt} вопр.)", f"pr:quiz_sec:{s.id}")])
    rows.append([btn("🎯 Прогон к тесту", "pr:quiz:test")])
    rows.append([btn("⬅️ Меню", "pr:menu")])
    await cb.message.answer("<b>📚 Выбери тему для опроса:</b>",
                            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


async def _start_quiz(cb: CallbackQuery, db: DB, bank: PrepBank, student_id: int,
                      mode: str, *, question_ids: list[str] | None = None, section_id: str | None = None) -> None:
    states = await db.get_prep_states(student_id)
    cards = build_quiz(bank, mode, question_ids=question_ids, section_id=section_id,
                       states=states, limit=DAILY_QUIZ_LIMIT)
    if not cards:
        await cb.message.answer("Для этого выбора пока нет квиз-вопросов — попробуй «🎯 Прогон к тесту» или другую тему.",
                                reply_markup=kb([btn("📚 Выбрать тему", "pr:quiz_topics")], [btn("⬅️ Меню", "pr:menu")]))
        return
    sess = QuizSession(mode=mode, cards=cards, seen={c.id for c in cards},
                       question_ids=list(question_ids or ()), section_id=section_id)
    PREP_QUIZ[cb.from_user.id] = sess
    await _send_quiz_card(cb.message, sess)


@router.callback_query(F.data.startswith("pr:quiz:"))
async def cb_quiz_start(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    await db.reset_prep_missed(st.id)
    mode = cb.data.split(":")[2]
    if mode == "daily":
        plan = await db.get_prep_plan(st.id)
        if not plan:
            await _open_prep(cb.message, cb.from_user.id, db, settings)
            return
        states = await db.get_prep_states(st.id)
        day = build_daily_plan(bank, plan, states, _today())
        q_ids = [q.id for q in day.questions]
        await _start_quiz(cb, db, bank, st.id, "daily", question_ids=q_ids)
    else:
        await _start_quiz(cb, db, bank, st.id, "test")


@router.callback_query(F.data.startswith("pr:quiz_sec:"))
async def cb_quiz_sec(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    await db.reset_prep_missed(st.id)
    sec_id = cb.data.split(":", 2)[2]
    await _start_quiz(cb, db, bank, st.id, "topic", section_id=sec_id)


@router.callback_query(F.data.startswith("pr:quiz_q:"))
async def cb_quiz_q(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    bank = prep_bank_of(settings)
    if not bank:
        return
    await db.reset_prep_missed(st.id)
    q_id = cb.data.split(":", 2)[2]
    await _start_quiz(cb, db, bank, st.id, "daily", question_ids=[q_id])


@router.callback_query(F.data.startswith("pr:qa:"))
async def cb_quiz_answer(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    sess = PREP_QUIZ.get(cb.from_user.id)
    if not sess or sess.idx >= len(sess.cards):
        await cb.answer("Опрос уже завершён.")
        return
    await cb.answer()
    idx = int(cb.data.split(":")[2])
    card = sess.cards[sess.idx]
    ok = idx == card.correct
    if ok:
        sess.score += 1
    await db.log_prep_answer(st.id, card.question_id, card.id, correct=ok, mode=sess.mode)
    await db.reset_prep_missed(st.id)

    verdict = "✅ <b>Верно!</b>" if ok else f"❌ <b>Неверно.</b> Верный ответ: <b>{escape(card.options[card.correct])}</b>"
    exp_vis = render_visual(card.explain_visual)
    sess.idx += 1
    if sess.idx < len(sess.cards):
        fb = f"{verdict}\n{escape(card.explain)}"
        if exp_vis and len(fb) <= 950:
            await cb.message.answer_photo(BufferedInputFile(exp_vis, f"{card.id}_exp.png"), caption=fb)
        else:
            if exp_vis:
                await cb.message.answer_photo(BufferedInputFile(exp_vis, f"{card.id}_exp.png"))
            await cb.message.answer(fb)
        await _send_quiz_card(cb.message, sess)
    else:
        total = len(sess.cards)
        summary = f"{verdict}\n{escape(card.explain)}\n\n<b>Итог опроса:</b> {sess.score} из {total}"
        end_kb = kb(
            [btn("➕ Ещё 5 вопросов", "pr:qmore"), btn("📚 Другая тема", "pr:quiz_topics")],
            [btn("📅 План дня", "pr:today"), btn("⬅️ Меню", "pr:menu")],
        )
        if exp_vis and len(summary) <= 950:
            await cb.message.answer_photo(BufferedInputFile(exp_vis, f"{card.id}_exp.png"),
                                          caption=summary, reply_markup=end_kb)
        else:
            if exp_vis:
                await cb.message.answer_photo(BufferedInputFile(exp_vis, f"{card.id}_exp.png"))
            await cb.message.answer(summary, reply_markup=end_kb)


@router.callback_query(F.data == "pr:qmore")
async def cb_quiz_more(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    bank = prep_bank_of(settings)
    sess = PREP_QUIZ.get(cb.from_user.id)
    if not bank or not sess:
        await cb.message.answer("Выбери новый опрос в меню.", reply_markup=kb([btn("⬅️ Меню", "pr:menu")]))
        return
    states = await db.get_prep_states(st.id)
    more = build_quiz(bank, sess.mode, question_ids=sess.question_ids, section_id=sess.section_id,
                      states=states, limit=MORE_QUIZ_LIMIT, exclude=sess.seen)
    if not more:
        await cb.message.answer("В этой подборке вопросы закончились — выбери другую тему или «Прогон к тесту».",
                                reply_markup=kb([btn("📚 Другая тема", "pr:quiz_topics")], [btn("⬅️ Меню", "pr:menu")]))
        return
    sess.cards = more
    sess.idx = 0
    sess.score = 0
    sess.seen.update(c.id for c in more)
    await _send_quiz_card(cb.message, sess)


@router.callback_query(F.data == "pr:qstop")
async def cb_quiz_stop(cb: CallbackQuery):
    await cb.answer()
    PREP_QUIZ.pop(cb.from_user.id, None)
    await cb.message.answer("Опрос остановлен.", reply_markup=kb([btn("⬅️ Меню /prep", "pr:menu")]))


# --- Сквозной «Блиц по семестру» (свободный текст / формула + JevGrader) -----

def _general_quiz_of(settings: Settings) -> tuple[GeneralQuizItem, ...]:
    try:
        return load_general_quiz_cached(prep_dir_of(settings))
    except (PrepError, OSError) as exc:
        logging.warning("prep general_quiz: %s", exc)
        return ()


async def _send_blitz_card(message, sess: BlitzSession, settings: Settings) -> None:
    item = sess.items[sess.idx]
    hint = (
        "Напиши ответ своими словами в чат или введи формулой через кнопку снизу."
        if item.formula_input
        else "Напиши ответ своими словами прямо в чат."
    )
    text = (
        f"<b>⚡ Блиц по семестру</b> ({sess.idx + 1}/{len(sess.items)})\n"
        f"<i>{escape(item.title)}</i>\n\n"
        f"{escape(item.prompt)}\n\n"
        f"<i>{hint}</i>"
    )
    markup = kb([btn("⏭ Пропустить", "pb:skip"), btn("✖ Завершить", "pb:stop")])
    await message.answer(text, reply_markup=markup)
    if item.formula_input and not sess.formula_kb_shown:
        theory_url = f"{settings.formula_url}?mode=theory"
        await message.answer(
            "⌨️ Для формул с кванторами можно открыть редактор кнопкой снизу.",
            reply_markup=formula_keyboard(theory_url),
        )
        sess.formula_kb_shown = True


async def _finish_blitz(message, tg_id: int, sess: BlitzSession, prefix: str = "") -> None:
    total = len(sess.items)
    if sess.formula_kb_shown:
        sess.formula_kb_shown = False
        await message.answer("Блиц завершён.", reply_markup=ReplyKeyboardRemove())
    summary = f"{prefix}\n\n<b>Итог блица:</b> {sess.score} из {total}".strip()
    end_kb = kb(
        [btn("➕ Ещё 5 вопросов", "pb:more"), btn("⬅️ Меню /prep", "pr:menu")],
    )
    await message.answer(summary, reply_markup=end_kb)


@router.callback_query(F.data == "pb:start")
async def cb_blitz_start(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    items = _general_quiz_of(settings)
    if not items:
        await cb.message.answer("Вопросы для сквозного блица пока не загружены.",
                                reply_markup=kb([btn("⬅️ Меню", "pr:menu")]))
        return
    await db.reset_prep_missed(st.id)
    chosen = build_general_blitz(items, limit=BLITZ_LIMIT)
    sess = BlitzSession(items=chosen, seen={it.id for it in chosen})
    PREP_BLITZ[cb.from_user.id] = sess
    await _send_blitz_card(cb.message, sess, settings)


@router.callback_query(F.data == "pb:more")
async def cb_blitz_more(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    items = _general_quiz_of(settings)
    sess = PREP_BLITZ.get(cb.from_user.id)
    seen = sess.seen if sess else set()
    more = build_general_blitz(items, limit=BLITZ_MORE_LIMIT, exclude=seen)
    if not more:
        PREP_BLITZ.pop(cb.from_user.id, None)
        await cb.message.answer("🎉 Ты прошёл все вопросы сквозного блица! Можно начать заново.",
                                reply_markup=kb([btn("🔄 Начать заново", "pb:start"), btn("⬅️ Меню", "pr:menu")]))
        return
    new_sess = BlitzSession(items=more, seen=seen | {it.id for it in more})
    PREP_BLITZ[cb.from_user.id] = new_sess
    await _send_blitz_card(cb.message, new_sess, settings)


@router.callback_query(F.data == "pb:skip")
async def cb_blitz_skip(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    sess = PREP_BLITZ.get(cb.from_user.id)
    if not sess or sess.idx >= len(sess.items):
        await cb.answer("Блиц уже завершён.")
        return
    await cb.answer()
    item = sess.items[sess.idx]
    sess.awaiting_self = False
    await db.log_prep_answer(st.id, None, item.id, correct=False, mode="general_blitz")
    await db.reset_prep_missed(st.id)
    fb = f"⏭ <b>Пропущено.</b>\n<b>Эталон:</b> {escape(item.reference)}\n{escape(item.explain)}"
    sess.idx += 1
    if sess.idx < len(sess.items):
        await cb.message.answer(fb)
        await _send_blitz_card(cb.message, sess, settings)
    else:
        await _finish_blitz(cb.message, cb.from_user.id, sess, prefix=fb)


@router.callback_query(F.data == "pb:stop")
async def cb_blitz_stop(cb: CallbackQuery):
    await cb.answer()
    sess = PREP_BLITZ.pop(cb.from_user.id, None)
    if sess and sess.formula_kb_shown:
        await cb.message.answer("Блиц остановлен.", reply_markup=ReplyKeyboardRemove())
        await cb.message.answer("Возвращаемся в меню подготовки:", reply_markup=kb([btn("⬅️ Меню /prep", "pr:menu")]))
    else:
        await cb.message.answer("Блиц остановлен.", reply_markup=kb([btn("⬅️ Меню /prep", "pr:menu")]))


@router.callback_query(F.data.in_({"pb:self:ok", "pb:self:no"}))
async def cb_blitz_self(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    sess = PREP_BLITZ.get(cb.from_user.id)
    if not sess or not sess.awaiting_self or sess.idx >= len(sess.items):
        await cb.answer("Уже обработано.")
        return
    await cb.answer()
    ok = cb.data == "pb:self:ok"
    item = sess.items[sess.idx]
    sess.awaiting_self = False
    if ok:
        sess.score += 1
    await db.log_prep_answer(st.id, None, item.id, correct=ok, mode="general_blitz")
    await db.reset_prep_missed(st.id)
    fb = "✅ Засчитано!" if ok else "❌ Отмечено как неверно."
    sess.idx += 1
    if sess.idx < len(sess.items):
        await cb.message.answer(fb)
        await _send_blitz_card(cb.message, sess, settings)
    else:
        await _finish_blitz(cb.message, cb.from_user.id, sess, prefix=fb)


async def _handle_blitz_answer(message: Message, db: DB, settings: Settings, answer_text: str) -> None:
    tg_id = message.from_user.id
    st = await require_student(message, db, tg_id)
    if not st:
        PREP_BLITZ.pop(tg_id, None)
        return
    sess = PREP_BLITZ.get(tg_id)
    if not sess or sess.idx >= len(sess.items):
        return
    item = sess.items[sess.idx]
    res = await JevGrader(settings.jev_api_key).grade(item, answer_text)
    if res.status == "fallback":
        sess.awaiting_self = True
        await message.answer(
            "⚖️ Автопроверка временно недоступна — сверься с эталоном:\n\n"
            f"<b>Эталон:</b> {escape(item.reference)}\n"
            f"<i>{escape(item.explain)}</i>",
            reply_markup=kb([btn("✅ Засчитать", "pb:self:ok"), btn("❌ Неверно", "pb:self:no")]),
        )
        return

    ok = res.status == "correct"
    if ok:
        sess.score += 1
        fb = f"✅ <b>Верно!</b>\n{escape(item.explain)}"
    elif res.status == "partial":
        fb = (
            f"🟡 <b>Почти!</b> Упущено важное условие:\n<i>{escape(item.key_condition)}</i>\n\n"
            f"<b>Эталон:</b> {escape(item.reference)}"
        )
    else:
        fb = f"❌ <b>Неверно.</b>\n<b>Эталон:</b> {escape(item.reference)}\n{escape(item.explain)}"

    await db.log_prep_answer(st.id, None, item.id, correct=ok, mode="general_blitz")
    await db.reset_prep_missed(st.id)
    sess.idx += 1
    if sess.idx < len(sess.items):
        await message.answer(fb)
        await _send_blitz_card(message, sess, settings)
    else:
        await _finish_blitz(message, tg_id, sess, prefix=fb)


@router.message(lambda m: m.from_user is not None and m.from_user.id in PREP_BLITZ
                and not PREP_BLITZ[m.from_user.id].awaiting_self and bool(m.web_app_data))
async def msg_blitz_formula(message: Message, db: DB, settings: Settings):
    try:
        latex = extract_theory_latex(message.web_app_data.data)
    except ValueError as exc:
        await message.answer(f"⚠️ {escape(str(exc))}")
        return
    await _handle_blitz_answer(message, db, settings, latex)


@router.message(lambda m: m.from_user is not None and m.from_user.id in PREP_BLITZ
                and m.from_user.id not in PREP_REPORT
                and not PREP_BLITZ[m.from_user.id].awaiting_self
                and bool(m.text) and not m.text.startswith("/"))
async def msg_blitz_text(message: Message, db: DB, settings: Settings):
    await _handle_blitz_answer(message, db, settings, message.text)


# --- Жалоба / корректировка от студента --------------------------------------

@router.callback_query(F.data.startswith("pr:rep:"))
async def cb_report_start(cb: CallbackQuery, db: DB):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await cb.answer()
    _, _, kind, target_id = cb.data.split(":", 3)
    PREP_REPORT[cb.from_user.id] = (kind, target_id)
    await cb.message.answer(
        "🚩 Напиши коротко, что именно неточно или ошибочно в этом пункте — сообщение уйдёт преподавателю:",
        reply_markup=kb([btn("Отмена", "pr:rep_cancel")]),
    )


@router.callback_query(F.data == "pr:rep_cancel")
async def cb_report_cancel(cb: CallbackQuery):
    await cb.answer("Отменено")
    PREP_REPORT.pop(cb.from_user.id, None)
    await cb.message.answer("Отправка корректировки отменена.")


@router.message(lambda m: m.from_user is not None and m.from_user.id in PREP_REPORT and bool(m.text))
async def msg_report_submit(message: Message, db: DB, settings: Settings):
    st = await require_student(message, db, message.from_user.id)
    if not st:
        PREP_REPORT.pop(message.from_user.id, None)
        return
    kind, target_id = PREP_REPORT.pop(message.from_user.id)
    comment = message.text.strip()
    if not comment:
        await message.answer("Пустое сообщение не отправлено.")
        return
    await db.add_prep_report(st.id, kind, target_id, comment)
    bank = prep_bank_of(settings)
    label = target_id
    if bank:
        if kind == "q" and target_id in bank._by_id:
            q = bank.question(target_id)
            label = f"Вопрос №{q.no} ({q.title})"
        elif kind == "c":
            c = bank.card(target_id)
            if c:
                label = f"Квиз {c.id}: {c.prompt[:80]}"
    try:
        await message.bot.send_message(
            settings.admin_tg_id,
            f"🚩 <b>Корректировка по /prep</b>\n"
            f"От: {escape(st.full_name)} (id={st.id})\n"
            f"Пункт: {escape(label)}\n\n"
            f"{escape(comment)}",
        )
    except Exception as exc:
        logging.warning("prep report notify admin: %s", exc)
    await message.answer("✅ Спасибо! Передал корректировку преподавателю.")


# --- Пауза / возобновление пушей ---------------------------------------------

@router.callback_query(F.data == "pr:pause")
async def cb_pause(cb: CallbackQuery, db: DB):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await db.set_prep_paused(st.id, True)
    await cb.answer("Пуши на паузе")
    await cb.message.answer("🔕 Пуши подготовки поставлены на паузу. В любой момент можно вернуться через /prep.",
                            reply_markup=kb([btn("▶️ Возобновить", "pr:resume")]))


@router.callback_query(F.data == "pr:resume")
async def cb_resume(cb: CallbackQuery, db: DB, settings: Settings):
    st = await require_student(cb.message, db, cb.from_user.id)
    if not st:
        await cb.answer()
        return
    await db.set_prep_paused(st.id, False)
    await cb.answer("Пуши возобновлены")
    await _open_prep(cb.message, cb.from_user.id, db, settings)


# --- Фоновый планировщик 2 пушей в день -------------------------------------

async def _had_prep_activity_on(db: DB, student_id: int, on_date: str) -> bool:
    async with db.conn.execute(
        "SELECT 1 FROM prep_quiz_answers WHERE student_id=? AND substr(created_at, 1, 10)=? LIMIT 1",
        (student_id, on_date),
    ) as cur:
        if await cur.fetchone():
            return True
    async with db.conn.execute(
        "SELECT 1 FROM prep_question_state WHERE student_id=? AND substr(updated_at, 1, 10)=? LIMIT 1",
        (student_id, on_date),
    ) as cur:
        return (await cur.fetchone()) is not None


async def _had_quiz_today(db: DB, student_id: int, on_date: str) -> bool:
    async with db.conn.execute(
        "SELECT 1 FROM prep_quiz_answers WHERE student_id=? AND substr(created_at, 1, 10)=? LIMIT 1",
        (student_id, on_date),
    ) as cur:
        return (await cur.fetchone()) is not None


async def run_prep_tick(bot: Bot, db: DB, bank: PrepBank, now: datetime) -> int:
    """Один тик планировщика: отправить утренние/вечерние пуши, вернуть число отправок."""
    today = now.date()
    today_s = today.isoformat()
    sent = 0
    students = {s.id: s for s in await db.list_students()}

    for plan in await db.list_prep_plans():
        if not plan.push_enabled or plan.paused:
            continue
        st = students.get(plan.student_id)
        if not st:
            continue

        # Утреннее касание
        if now.hour == plan.morning_hour and plan.last_morning_date != today_s:
            # Проверка пропуска предыдущего дня пуша
            if plan.last_morning_date and not await _had_prep_activity_on(db, st.id, plan.last_morning_date):
                paused_now = await db.bump_prep_missed(st.id, pause_after=AUTO_PAUSE_DAYS)
                if paused_now:
                    await db.mark_prep_push(st.id, "morning", today_s)
                    try:
                        await bot.send_message(
                            st.tg_id,
                            "🔕 Вижу, пару дней было не до подготовки — поставил напоминания на паузу, чтобы не спамить.\n"
                            "Когда будешь готов продолжить — нажми кнопку ниже.",
                            reply_markup=kb([btn("▶️ Продолжить подготовку", "pr:resume")]),
                        )
                    except Exception as exc:
                        logging.warning("prep pause msg %s: %s", st.tg_id, exc)
                    continue

            states = await db.get_prep_states(st.id)
            day = build_daily_plan(bank, plan, states, today)
            await db.mark_prep_push(st.id, "morning", today_s)
            if day.questions:
                try:
                    vis = render_visual(day.primary_section.overview_visual) if day.primary_section else None
                    if vis:
                        await bot.send_photo(st.tg_id, BufferedInputFile(vis, "overview.png"),
                                             caption=f"Схема: {escape(day.primary_section.title)}")
                    await bot.send_message(
                        st.tg_id,
                        _daily_text(day, states, header="☀️ Утренний план подготовки"),
                        reply_markup=_daily_kb(day, with_pause=True),
                    )
                    sent += 1
                except Exception as exc:
                    logging.warning("prep morning push %s: %s", st.tg_id, exc)

        # Вечернее касание
        if now.hour == plan.evening_hour and plan.last_evening_date != today_s:
            await db.mark_prep_push(st.id, "evening", today_s)
            if await _had_quiz_today(db, st.id, today_s):
                continue
            try:
                await bot.send_message(
                    st.tg_id,
                    "🌙 <b>Вечерняя проверка</b>\n5 минут, чтобы закрепить сегодняшние определения и теоремы:",
                    reply_markup=kb(
                        [btn("📝 Пройти опрос по дню", "pr:quiz:daily")],
                        [btn("📚 Выбрать другую тему", "pr:quiz_topics"), btn("🎯 Прогон к тесту", "pr:quiz:test")],
                        [btn("🔕 Пауза пушей", "pr:pause")],
                    ),
                )
                sent += 1
            except Exception as exc:
                logging.warning("prep evening push %s: %s", st.tg_id, exc)

    return sent


async def prep_scheduler_loop(bot: Bot, db: DB, settings: Settings) -> None:
    """Фоновый цикл в bot/__main__.py: раз в минуту проверяет пуши подготовки."""
    while True:
        try:
            bank = prep_bank_of(settings)
            if bank is not None:
                await run_prep_tick(bot, db, bank, datetime.now(TZ))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.warning("prep_scheduler: %s", exc)
        await asyncio.sleep(60 * TIME_SCALE)
