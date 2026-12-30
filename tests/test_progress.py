"""Счётчик прогресса в меню /train (разделы, темы, уровни), при показе задачи и после решения."""
import datetime as dt

from aiogram.types import Chat, Message, User

from bot.flow import TrainSession
from bot.handlers import train
from bot.topics import ANY_LEVEL, SECTION_NAMES, all_topics, mix_key, next_level, pool_ids, topic_title
from core.generator import generate
from tests.test_train_formula import BANK, STUDENT, w  # noqa: F401

TOPIC, LEVEL = "seq_limits.basic", "A"
SEQ_A = sorted(t.id for t in BANK.values() if t.topic == TOPIC and t.difficulty == LEVEL)
SEQ_ALL = sorted(t.id for t in BANK.values() if t.topic == TOPIC)


async def _mark(db, tid, status, mode="train", uid=STUDENT):
    st = await db.get_student_by_tg(uid)
    iid = await db.save_instance(generate(BANK[tid], 0), BANK[tid].topic, BANK[tid].difficulty)
    sid = await db.start_session(st.id, iid, mode)
    if status:
        await db.finish_session(sid, status)
    return sid


def _button_texts(markup):
    return [b.text for row in markup.inline_keyboard for b in row]


def _button_by_data(markup, data):
    for row in markup.inline_keyboard:
        for b in row:
            if b.callback_data == data:
                return b
    raise AssertionError(f"button {data!r} not found in {markup}")


def _last_with_markup(bot):
    for m in reversed(bot.sent):
        if getattr(m, "reply_markup", None) is not None:
            return m
    raise AssertionError(f"no message with reply_markup in {bot.sent}")


def _fake_msg(bot, uid=STUDENT):
    return Message(message_id=999, date=dt.datetime.now(), text="…",
                   chat=Chat(id=uid, type="private"),
                   from_user=User(id=uid, is_bot=False, first_name="a")).as_(bot)


# --- хелперы bot.topics -----------------------------------------------------------------

def test_pool_ids_basic_mix_any():
    assert pool_ids(BANK, TOPIC, LEVEL) == frozenset(SEQ_A)
    assert pool_ids(BANK, TOPIC, ANY_LEVEL) == frozenset(SEQ_ALL)
    assert pool_ids(BANK, mix_key("seq_limits"), ANY_LEVEL) == frozenset(SEQ_ALL)
    lim_all = frozenset(t.id for t in BANK.values() if any(tp.startswith("limits.") for tp in all_topics(t)))
    assert pool_ids(BANK, mix_key("limits"), ANY_LEVEL) == lim_all


def test_next_level():
    assert next_level(BANK, TOPIC, "A") == "B"
    assert next_level(BANK, TOPIC, "B") == "C"
    assert next_level(BANK, TOPIC, "C") is None
    assert next_level(BANK, TOPIC, ANY_LEVEL) is None


# --- меню: разделы, темы, уровни --------------------------------------------------------

async def test_main_menu_shows_section_counts(w):                             # noqa: F811
    await _mark(w.db, SEQ_A[0], "solved")
    await _mark(w.db, SEQ_A[1], "revealed")                                   # не в счёт
    await w.feed(text="/train")
    markup = _last_with_markup(w.bot).reply_markup
    btn = _button_by_data(markup, "s:seq_limits")
    assert btn.text == f"{SECTION_NAMES['seq_limits']} (1/{len(SEQ_ALL)})"


async def test_section_menu_shows_topic_and_mix_counts(w):                    # noqa: F811
    await _mark(w.db, SEQ_A[0], "solved")
    await w.feed(cb="s:seq_limits")
    markup = _last_with_markup(w.bot).reply_markup
    btn = _button_by_data(markup, f"t:{TOPIC}")
    assert btn.text == f"{topic_title(TOPIC)} (1/{len(SEQ_ALL)})"

    await w.feed(cb="s:limits")
    markup = _last_with_markup(w.bot).reply_markup
    mix_total = len(pool_ids(BANK, mix_key("limits"), ANY_LEVEL))
    assert _button_by_data(markup, f"t:{mix_key('limits')}").text == f"{topic_title(mix_key('limits'))} (0/{mix_total})"


async def test_topic_menu_shows_level_counts_and_checkmark(w):                # noqa: F811
    for tid in SEQ_A:
        await _mark(w.db, tid, "solved")
    await w.feed(cb=f"t:{TOPIC}")
    markup = _last_with_markup(w.bot).reply_markup
    assert _button_by_data(markup, f"l:{TOPIC}:A").text == f"A {len(SEQ_A)}/{len(SEQ_A)}✓"
    b_total = len(pool_ids(BANK, TOPIC, "B"))
    assert _button_by_data(markup, f"l:{TOPIC}:B").text == f"B 0/{b_total}"

    await w.feed(cb=f"t:{mix_key('seq_limits')}")
    mix_markup = _last_with_markup(w.bot).reply_markup
    assert _button_by_data(mix_markup, f"l:{mix_key('seq_limits')}:{ANY_LEVEL}").text == f"Любой {len(SEQ_A)}/{len(SEQ_ALL)}"


# --- карточка задачи и экран после решения ----------------------------------------------

async def test_offer_caption_shows_progress(w):                               # noqa: F811
    await _mark(w.db, SEQ_A[0], "solved")
    await w.feed(cb=f"l:{TOPIC}:A")
    caption = _last_with_markup(w.bot).caption
    assert f"📊 <b>Прогресс: 1/{len(SEQ_A)}</b>" in caption


async def test_offer_caption_when_all_solved(w):                              # noqa: F811
    for tid in SEQ_A:
        await _mark(w.db, tid, "solved")
    await w.feed(cb=f"l:{TOPIC}:A")
    caption = _last_with_markup(w.bot).caption
    assert f"✅ <b>Все {len(SEQ_A)}/{len(SEQ_A)} решены — идём по кругу</b>" in caption


async def test_finish_partial_and_complete(w):                                # noqa: F811
    st = await w.db.get_student_by_tg(STUDENT)
    msg = _fake_msg(w.bot)

    # 1) Решены 0 из 3 -> завершаем одну -> "Прогресс уровня A: 1/3."
    inst0 = generate(BANK[SEQ_A[0]], 0)
    iid0 = await w.db.save_instance(inst0, TOPIC, "A")
    sid0 = await w.db.start_session(st.id, iid0, "train")
    sess0 = TrainSession(inst0, seed=iid0, check=train.bot_check, direct=True)
    sess0.status = "solved"
    a0 = train.Active(sess0, sid0, TOPIC, "A", student_id=st.id,
                      pool_ids=frozenset(SEQ_A), next_level="B")
    train.ACTIVE[STUDENT] = a0
    w.bot.sent.clear()
    await train.finish(msg, a0, w.db)
    msg0 = _last_with_markup(w.bot)
    assert f"Прогресс уровня A: 1/{len(SEQ_A)}." in msg0.text
    assert "Следующая задача" in _button_texts(msg0.reply_markup)

    # 2) Дорешиваем остальные -> "✅ Все задачи уровня A решены (3/3)!" + кнопка перехода к B
    for tid in SEQ_A[1:-1]:
        await _mark(w.db, tid, "solved")
    inst_last = generate(BANK[SEQ_A[-1]], 0)
    iid_last = await w.db.save_instance(inst_last, TOPIC, "A")
    sid_last = await w.db.start_session(st.id, iid_last, "train")
    sess_last = TrainSession(inst_last, seed=iid_last, check=train.bot_check, direct=True)
    sess_last.status = "solved"
    a_last = train.Active(sess_last, sid_last, TOPIC, "A", student_id=st.id,
                          pool_ids=frozenset(SEQ_A), next_level="B")
    train.ACTIVE[STUDENT] = a_last
    w.bot.sent.clear()
    await train.finish(msg, a_last, w.db)
    msg_last = _last_with_markup(w.bot)
    assert f"Все задачи уровня A решены ({len(SEQ_A)}/{len(SEQ_A)})!" in msg_last.text
    assert _button_by_data(msg_last.reply_markup, f"l:{TOPIC}:B").text == "Перейти к уровню B"
    assert _button_by_data(msg_last.reply_markup, f"next:{TOPIC}:A").text == "Решать по кругу"
