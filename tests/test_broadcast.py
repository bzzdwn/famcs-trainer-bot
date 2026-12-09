import pytest

from bot.broadcast import MAX_LEN, BroadcastError, broadcast, recipients, validate_text
from bot.db import Student

ADMIN = 100
S = [Student(1, "Иванов Иван", 11, "2026-11-20T12:00:00+03:00"),
     Student(2, "Петров Пётр", 22, "2026-11-20T12:00:00+03:00"),
     Student(3, "Бовт Тимофей", ADMIN, "2026-11-20T12:00:00+03:00")]   # преподаватель тоже зарегистрирован


class FakeSend:
    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], set(fail_for)

    async def __call__(self, tg_id, text):
        if tg_id in self.fail_for:
            raise RuntimeError("Forbidden: bot was blocked by the user")
        self.sent.append((tg_id, text))


def test_validate_text():
    assert validate_text("  К среде пройдите блиц  \n") == "К среде пройдите блиц"
    assert validate_text("строка 1\nстрока 2") == "строка 1\nстрока 2"         # многострочный — ок
    for bad in ("", "   \n ", "x" * (MAX_LEN + 1)):
        with pytest.raises(BroadcastError) as e:
            validate_text(bad)
        assert str(e.value)
    assert len(validate_text("x" * MAX_LEN)) == MAX_LEN                        # ровно лимит — можно


def test_recipients_exclude_admin():
    assert [s.tg_id for s in recipients(S, ADMIN)] == [11, 22]


async def test_broadcast_all():
    send = FakeSend()
    text = "Блиц <по> Лопиталю *к среде*"                                      # спецсимволы — как есть
    rep = await broadcast(recipients(S, ADMIN), text, send, delay=0)
    assert send.sent == [(11, text), (22, text)]
    assert (rep.delivered, rep.failed) == (2, [])


async def test_broadcast_failure_does_not_stop():
    send = FakeSend(fail_for={11})
    rep = await broadcast(recipients(S, ADMIN), "текст", send, delay=0)
    assert send.sent == [(22, "текст")]                                        # второму дошло
    assert (rep.delivered, rep.failed) == (1, ["Иванов Иван"])


async def test_broadcast_empty_list():
    rep = await broadcast([], "текст", FakeSend(), delay=0)
    assert (rep.delivered, rep.failed) == (0, [])


# --- вложения: фото и файлы (PDF и любые документы) ---------------------------------------------

from bot.broadcast import CAPTION_MAX, Attachment, plan, validate_text  # noqa: E402


def test_text_optional_with_attachment():
    assert validate_text("", attachment=True) == ""                            # фото без подписи — можно
    with pytest.raises(BroadcastError):
        validate_text("")                                                       # без вложения — нельзя


def test_plan_short_caption_goes_with_attachment():
    att = Attachment("photo", "FILE1")
    assert plan("Разбор контрольной", att) == [("photo", "FILE1", "Разбор контрольной")]
    assert plan("", Attachment("document", "DOC1")) == [("document", "DOC1", "")]
    assert plan("Текст", None) == [("text", None, "Текст")]


def test_plan_long_text_after_attachment():
    """Подпись к фото у Telegram — до 1024 символов: длинный текст — отдельным сообщением следом."""
    long = "x" * (CAPTION_MAX + 1)
    assert plan(long, Attachment("photo", "F")) == [("photo", "F", ""), ("text", None, long)]
    assert plan("x" * CAPTION_MAX, Attachment("photo", "F")) == [("photo", "F", "x" * CAPTION_MAX)]


# --- бот: /broadcast в подписи к фото или файлу ----------------------------------------------------

import datetime as dt  # noqa: E402

from aiogram.types import Chat, Document, Message, PhotoSize, Update, User  # noqa: E402

from tests.test_train_formula import ADMIN as BOT_ADMIN, DP, SETTINGS, STUDENT, _ids, w  # noqa: E402,F401


async def feed_media(w, uid, caption, photo=None, document=None):                     # noqa: F811
    w.bot.sent.clear()
    user, chat = User(id=uid, is_bot=False, first_name="a"), Chat(id=uid, type="private")
    extra = {}
    if photo:
        extra["photo"] = [PhotoSize(file_id=f"{photo}_small", file_unique_id="s", width=90, height=90),
                          PhotoSize(file_id=photo, file_unique_id="b", width=1280, height=960)]
    if document:
        extra["document"] = Document(file_id=document, file_unique_id="d", file_name="razbor.pdf")
    msg = Message(message_id=next(_ids), date=dt.datetime.now(), chat=chat, from_user=user, caption=caption, **extra)
    await DP.feed_update(w.bot, Update(update_id=next(_ids), message=msg), db=w.db, bank=w.bank, settings=SETTINGS,
                         ocr=None, gen=w.gen, stock=w.stock)


def sent(w, kind, chat_id=None):
    return [m for m in w.bot.sent if type(m).__name__ == kind and (chat_id is None or m.chat_id == chat_id)]


async def test_photo_broadcast(w):                                                      # noqa: F811
    await feed_media(w, BOT_ADMIN, "/broadcast Разбор контрольной", photo="PHOTO1")
    prev = sent(w, "SendPhoto", BOT_ADMIN)
    assert prev and prev[0].photo == "PHOTO1" and "Разбор контрольной" in prev[0].caption
    assert "bc:send" in w.bot.buttons()
    await w.feed(BOT_ADMIN, cb="bc:send")
    got = sent(w, "SendPhoto", STUDENT)
    assert got and got[0].photo == "PHOTO1" and got[0].caption == "Разбор контрольной"   # самое большое фото
    assert "Доставлено: 1" in w.bot.texts()


async def test_document_broadcast_without_text(w):                                      # noqa: F811
    await feed_media(w, BOT_ADMIN, "/broadcast", document="PDF1")
    assert sent(w, "SendDocument", BOT_ADMIN) and "bc:send" in w.bot.buttons()
    await w.feed(BOT_ADMIN, cb="bc:send")
    got = sent(w, "SendDocument", STUDENT)
    assert got and got[0].document == "PDF1"


async def test_long_caption_split(w):                                                   # noqa: F811
    long = "Слово " * 300                                                               # > 1024 символов
    await feed_media(w, BOT_ADMIN, "/broadcast " + long, photo="P2")
    await w.feed(BOT_ADMIN, cb="bc:send")
    assert sent(w, "SendPhoto", STUDENT) and long.strip() in [m.text for m in sent(w, "SendMessage", STUDENT)]


async def test_text_broadcast_unchanged(w):                                             # noqa: F811
    await w.feed(BOT_ADMIN, text="/broadcast Привет")
    await w.feed(BOT_ADMIN, cb="bc:send")
    assert [m.text for m in sent(w, "SendMessage", STUDENT)] == ["Привет"]


async def test_photo_without_command_is_not_broadcast(w):                               # noqa: F811
    """Фото без /broadcast — как раньше (фото формулы), никому не рассылается."""
    await feed_media(w, BOT_ADMIN, None, photo="P3")
    assert "bc:send" not in w.bot.buttons() and not sent(w, "SendPhoto", STUDENT)


async def test_student_cannot_broadcast_photo(w):                                       # noqa: F811
    await feed_media(w, STUDENT, "/broadcast спам", photo="P4")
    assert "bc:send" not in w.bot.buttons()
