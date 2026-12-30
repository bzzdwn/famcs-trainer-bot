"""Тесты единой навигации: /me как главное меню с кнопками /train и /blitz и кнопкой назад."""
import datetime as dt

from aiogram.types import CallbackQuery, Chat, Message, User

from pathlib import Path

from bot.config import Settings
from bot.handlers import blitz, me, prep, train
from tests.test_train_formula import ADMIN, BANK, STUDENT, w  # noqa: F401

SETTINGS = Settings(bot_token="x", admin_tg_id=ADMIN, group_code="test",
                    db_path=":memory:", templates_dir=Path("data/templates"))


def _btns(markup) -> dict[str, str]:
    if not markup:
        return {}
    return {b.text: b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data}


def _last_with_markup(bot):
    for m in reversed(bot.sent):
        if getattr(m, "reply_markup", None):
            return m
    raise AssertionError("нет сообщения с reply_markup")


def _fake_msg(bot, uid=STUDENT):
    msg = Message(
        message_id=1,
        date=dt.datetime.now(dt.timezone.utc),
        chat=Chat(id=uid, type="private"),
        from_user=User(id=uid, is_bot=False, first_name="Test"),
        text="",
    )
    return msg.as_(bot)


async def test_me_shows_train_and_blitz_buttons(w):
    msg = _fake_msg(w.bot)
    await me.cmd_me(msg, w.db, SETTINGS, BANK)
    buttons = _btns(_last_with_markup(w.bot).reply_markup)
    assert buttons.get("🏋️ Тренировка") == "menu"
    assert buttons.get("⚡ Блиц") == "blitz"


async def test_callback_me_deletes_message(w):
    msg = _fake_msg(w.bot)
    cb = CallbackQuery(
        id="1",
        from_user=User(id=STUDENT, is_bot=False, first_name="Test"),
        chat_instance="1",
        message=msg,
        data="me",
    ).as_(w.bot)
    await me.cb_me(cb)
    assert any(type(m).__name__ == "DeleteMessage" for m in w.bot.sent)


async def test_train_main_menu_has_back_to_me(w):
    msg = _fake_msg(w.bot)
    await train.main_menu(msg, BANK, {})
    buttons = _btns(_last_with_markup(w.bot).reply_markup)
    assert buttons.get("◀ Главное меню") == "me"


async def test_blitz_menus_have_back_to_me(w):
    msg = _fake_msg(w.bot)
    await blitz.ask_section(msg, STUDENT, w.db, BANK)
    buttons = _btns(_last_with_markup(w.bot).reply_markup)
    assert buttons.get("◀ Главное меню") == "me"

    await blitz.ask_time(msg, STUDENT, w.db)
    buttons = _btns(_last_with_markup(w.bot).reply_markup)
    assert buttons.get("◀ Главное меню") == "me"


def test_prep_menu_has_back_to_me():
    from types import SimpleNamespace
    buttons = _btns(prep._menu_kb(SimpleNamespace(paused=False)))
    assert buttons.get("◀ Главное меню") == "me"


async def test_train_section_deletes_prev_and_shows_toolkit(w):
    for sec in ("seq_limits", "limits"):
        w.bot.sent.clear()
        msg = _fake_msg(w.bot)
        cb = CallbackQuery(
            id="2",
            from_user=User(id=STUDENT, is_bot=False, first_name="Test"),
            chat_instance="1",
            message=msg,
            data=f"s:{sec}",
        ).as_(w.bot)
        await train.cb_section(cb, w.db, BANK)
        assert any(type(m).__name__ == "DeleteMessage" for m in w.bot.sent)
        sent_msg = _last_with_markup(w.bot)
        assert "Инструментарий" in sent_msg.text
        buttons = _btns(sent_msg.reply_markup)
        assert buttons.get("◀ Разделы") == "menu:back"
