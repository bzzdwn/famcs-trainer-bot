"""Команды преподавателя: /students, /rename, /kick, /broadcast, /assign, /reload, /preview, /export, /ocrdump. Доступны только ADMIN_TG_ID."""
import asyncio
import logging
from datetime import datetime
from html import escape
from io import BytesIO

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import commands
from bot.bank import reload_bank
from bot.assignment import AssignmentError, assignments_path, load_assignments
from bot.broadcast import Attachment, BroadcastError, broadcast, plan, recipients, validate_text
from bot.config import Settings
from bot.db import DB, DuplicateStudent
from bot.export import build_xlsx, collect
from bot.genpool import BlitzStock
from bot.preview import MAX_N, preview_items, preview_lines
from bot.render import render_lines
from bot.ocrdump import build_ocr_dump
from bot.waiting import waiting
from bot.registration import InvalidName, normalize_name


def btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def make_router(admin_tg_id: int) -> Router:
    router = Router()
    router.message.filter(F.from_user.id == admin_tg_id)
    router.callback_query.filter(F.from_user.id == admin_tg_id)
    pending: dict[str, str] = {}                     # текст рассылки, ожидающий подтверждения

    pending_att: dict[str, Attachment | None] = {}   # вложение рассылки, ожидающей подтверждения

    async def send_parts(bot, chat_id: int, parts, markup=None) -> None:
        """Отправить сообщения рассылки; кнопки (превью) — у последнего."""
        for k, (kind, file_id, text) in enumerate(parts):
            rm = markup if k == len(parts) - 1 else None
            if kind == "photo":
                await bot.send_photo(chat_id, file_id, caption=text or None, parse_mode=None, reply_markup=rm)
            elif kind == "document":
                await bot.send_document(chat_id, file_id, caption=text or None, parse_mode=None, reply_markup=rm)
            else:
                await bot.send_message(chat_id, text, parse_mode=None, reply_markup=rm)

    @router.message(Command("broadcast"))      # текст, а также подпись к фото / файлу (Command читает и caption)
    async def cmd_broadcast(message: Message, command: CommandObject, db: DB):
        att = Attachment("photo", message.photo[-1].file_id) if message.photo else \
            Attachment("document", message.document.file_id) if message.document else None
        try:
            text = validate_text(command.args or "", attachment=att is not None)
        except BroadcastError as e:
            await message.answer(escape(str(e)))
            return
        n = len(recipients(await db.list_students(), admin_tg_id))
        if n == 0:
            await message.answer("Некому отправлять: студентов пока нет.")
            return
        pending["text"], pending_att["att"] = text, att
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"Отправить всем ({n})", callback_data="bc:send"),
            InlineKeyboardButton(text="Отмена", callback_data="bc:cancel")]])
        if att is None:
            await message.answer(f"Разослать это всем студентам ({n})?\n\n{escape(text)}", reply_markup=kb)
            return
        await message.answer(f"Разослать всем студентам ({n}) — превью ниже, ровно так увидят студенты:")
        await send_parts(message.bot, message.chat.id, plan(text, att), markup=kb)

    @router.callback_query(F.data.startswith("bc:"))
    async def cb_broadcast(cb: CallbackQuery, db: DB):
        await cb.answer()
        await cb.message.edit_reply_markup(reply_markup=None)
        text, att = pending.pop("text", None), pending_att.pop("att", None)
        if cb.data == "bc:cancel" or text is None:
            await cb.message.answer("Рассылка отменена." if text is not None else "Это превью уже неактуально.")
            return
        parts = plan(text, att)
        async with waiting(cb.message, "Рассылаю…"):
            rep = await broadcast(recipients(await db.list_students(), admin_tg_id), text,
                                  lambda tg_id, _t: send_parts(cb.bot, tg_id, parts))
        msg = f"Доставлено: {rep.delivered}."
        if rep.failed:
            msg += f"\nНе доставлено ({len(rep.failed)}): " + escape(", ".join(rep.failed))
        await cb.message.answer(msg)

    @router.message(Command("students"))
    async def cmd_students(message: Message, db: DB):
        students = await db.list_students()
        if not students:
            await message.answer("Пока никто не зарегистрировался.")
            return
        lines = [f"{s.id}. {escape(s.full_name)}" for s in students]
        await message.answer(f"<b>Студенты ({len(students)})</b>\n" + "\n".join(lines))

    @router.message(Command("rename"))
    async def cmd_rename(message: Message, command: CommandObject, db: DB):
        args = (command.args or "").split(maxsplit=1)
        if len(args) != 2 or not args[0].isdigit():
            await message.answer("Формат: /rename &lt;id&gt; Фамилия Имя")
            return
        try:
            name = normalize_name(args[1])
            ok = await db.rename_student(int(args[0]), name)
        except InvalidName as e:
            await message.answer(escape(str(e)))
            return
        except DuplicateStudent:
            await message.answer("Это имя уже занято.")
            return
        await message.answer(f"Переименован: {escape(name)}" if ok else "Нет студента с таким id.")

    @router.message(Command("kick"))
    async def cmd_kick(message: Message, command: CommandObject, db: DB):
        arg = (command.args or "").strip()
        if not arg.isdigit():
            await message.answer("Формат: /kick &lt;id&gt; (id — из /students)")
            return
        target = next((s for s in await db.list_students() if s.id == int(arg)), None)
        ok = await db.delete_student(int(arg))
        if ok and target and target.tg_id != admin_tg_id:
            try:
                await commands.reset_chat(message.bot, target.tg_id)   # удалённому — снова меню гостя
            except Exception:
                pass
        await message.answer("Удалён." if ok else "Нет студента с таким id.")

    @router.message(Command("reload"))
    async def cmd_reload(message: Message, bank: dict, settings: Settings, stock: BlitzStock):
        await message.answer("Перечитываю шаблоны…")
        ok, msg = await asyncio.to_thread(reload_bank, bank, settings.templates_dir)
        if ok:
            stock.reset()                            # серии блица собраны по старым шаблонам
        await message.answer(("✅ " if ok else "❌ Банк не изменён.\n") + escape(msg))

    @router.message(Command("assign"))
    async def cmd_assign(message: Message, command: CommandObject, db: DB, bank: dict, settings: Settings):
        from bot.handlers.assign import intro_text   # ленивый импорт: assign тянет train
        try:
            alls = load_assignments(assignments_path(settings), bank)
        except AssignmentError as e:
            await message.answer(f"❌ data/assignments.yaml: {escape(str(e))}")
            return
        args = (command.args or "").split()
        aid = args.pop(0) if args and not args[0].isdigit() else (list(alls)[-1] if alls else None)
        if len(args) > 1 or (args and not args[0].isdigit()):
            await message.answer("Формат: /assign [задание] [id студента из /students]")
            return
        a = alls.get(aid) if aid else None
        if a is None:
            have = ", ".join(alls) or "—"
            await message.answer(f"Нет задания {escape(aid or '')}. Есть: {escape(have)}")
            return
        if args:
            st = next((s for s in await db.list_students() if s.id == int(args[0])), None)
            if st is None:
                await message.answer("Нет студента с таким id (см. /students).")
                return
            send = btn(f"Отправить: {st.full_name}", f"as:to:{st.id}:{a.id}")
            who = escape(st.full_name)
        else:
            n = len(recipients(await db.list_students(), admin_tg_id))
            send = btn(f"Разослать всем ({n})", f"as:send:{a.id}")
            who = f"все студенты ({n})"
        await message.answer(
            f"{intro_text(a)}\n\n<i>Разминка: {len(a.warmup)} вопр., задач: {len(a.items)}. Кому: {who}.</i>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [send], [btn("Пройти самому", f"as:go:{a.id}")], [btn("Отмена", "as:cancel")]]))

    @router.callback_query(F.data.startswith("as:send:") | F.data.startswith("as:to:") | (F.data == "as:cancel"))
    async def cb_assign(cb: CallbackQuery, db: DB, bank: dict, settings: Settings):
        from bot.handlers.assign import get, intro_kb, intro_text
        await cb.answer()
        await cb.message.edit_reply_markup(reply_markup=None)
        if cb.data == "as:cancel":
            await cb.message.answer("Рассылка задания отменена.")
            return
        parts = cb.data.split(":")
        a = get(settings, bank, parts[-1])
        if a is None:
            await cb.message.answer("Задание не найдено — проверь data/assignments.yaml.")
            return
        students = recipients(await db.list_students(), admin_tg_id) if parts[1] == "send" else \
            [s for s in await db.list_students() if s.id == int(parts[2])]
        text, markup = intro_text(a), intro_kb(a, bank)
        async with waiting(cb.message, "Рассылаю задание…"):
            rep = await broadcast(students, text, lambda tg_id, t: cb.bot.send_message(tg_id, t, reply_markup=markup))
        msg = f"Доставлено: {rep.delivered}."
        if rep.failed:
            msg += " Не доставлено: " + escape(", ".join(rep.failed))
        await cb.message.answer(msg)

    @router.message(Command("export"))
    async def cmd_export(message: Message, db: DB, bank: dict, settings: Settings):
        from bot.handlers.prep import prep_bank_of
        try:
            alls = load_assignments(assignments_path(settings), bank)
        except AssignmentError:
            alls = {}
        async with waiting(message, "Собираю отчёт…"):
            data = await collect(db, bank, assignments=alls, prep_bank=prep_bank_of(settings))
            xlsx = await asyncio.to_thread(build_xlsx, data)
        await message.answer_document(
            BufferedInputFile(xlsx, f"export_{datetime.now():%Y%m%d_%H%M}.xlsx"),
            caption=f"Студентов: {len(data.students)}. Листы: Студенты, Шаблоны, Блиц, Вразнобой"
                    + (", Задание" if data.assignment else "")
                    + (", Подготовка" if data.prep else ""))

    @router.message(Command("preview"))
    async def cmd_preview(message: Message, command: CommandObject, bank: dict):
        args = (command.args or "").split()
        if not args or args[0] not in bank:
            ids = "\n".join(sorted(bank))
            await message.answer(f"Формат: /preview &lt;id&gt; [сколько, до {MAX_N}]\n\nШаблоны:\n<code>{ids}</code>")
            return
        n = int(args[1]) if len(args) > 1 and args[1].isdigit() else 5
        tpl = bank[args[0]]
        async with waiting(message, "Генерирую примеры…"):
            items = await asyncio.to_thread(preview_items, tpl, n, int(datetime.now().timestamp()))
            cards = await asyncio.to_thread(lambda: [render_lines(preview_lines(it)) for it in items])
        for k, card in enumerate(cards, 1):
            await message.answer_photo(BufferedInputFile(card, f"preview_{k}.png"),
                                       caption=f"{escape(tpl.id)} · {k}/{len(cards)}")

    @router.message(Command("ocrdump"))
    async def cmd_ocrdump(message: Message, command: CommandObject, db: DB):
        arg = (command.args or "").strip()
        limit = int(arg) if arg.isdigit() else 200
        rows = await db.ocr_dump_rows(limit)
        if not rows:
            await message.answer("Распознаваний пока нет.")
            return
        photos: dict[int, bytes | None] = {}
        async with waiting(message, f"Собираю архив ({len(rows)} фото)…"):
            for r in rows:
                buf = BytesIO()
                try:
                    await message.bot.download(r.file_id, destination=buf)
                    photos[r.id] = buf.getvalue()
                except Exception as exc:
                    logging.warning("ocrdump: фото %s не скачалось: %s", r.id, exc)
                    photos[r.id] = None
            data = await asyncio.to_thread(build_ocr_dump, rows, photos)
        name = f"ocrdump_{datetime.now():%Y%m%d_%H%M}.zip"
        ok = sum(p is not None for p in photos.values())
        await message.answer_document(BufferedInputFile(data, name),
                                      caption=f"Распознаваний: {len(rows)}, фото скачано: {ok}")

    return router
