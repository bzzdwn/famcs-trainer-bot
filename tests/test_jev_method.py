"""Тесты Jev-шага выбора приёма: валидация YAML, TrainSession, JevMethodGrader и бот."""
from pathlib import Path

import pytest

from bot.flow import OUT_OF_SCOPE, TrainSession
from bot.handlers import train
from bot.jev_method import DEFAULT_OUT_OF_SCOPE_REPLY, JevMethodGrader, JevMethodResult
from core.checker import OK, WRONG
from core.generator import build, generate
from core.templates import TemplateError, load_templates

ROOT = Path(__file__).resolve().parent.parent


def _load_one(tmp_path: Path, body: str):
    p = tmp_path / "t.yaml"
    p.write_text(body, encoding="utf-8")
    return load_templates(tmp_path)


BASE_TPL = """
- id: jev_demo
  topic: seq_limits.basic
  difficulty: B
  var: n
  params:
    a: {int: [1, 3]}
  statement: "\\\\lim_{n \\\\to \\\\infty} (\\\\sqrt{n^2 + {{a}}n} - n)"
  checkpoints:
    - type: choice
      prompt: "Какой приём применим?"
      options: ["Домножение на сопряжённое", "Второй замечательный предел"]
      correct: ["Домножение на сопряжённое"]
      jev:
        reference: "Домножить на сопряжённое с параметром {{a}}"
        out_of_scope: "Формула Тейлора, Лопиталь"
        out_of_scope_reply: "Это проходим позже."
    - type: value
      prompt: "Ответ"
      expected: "a/2"
"""


# --- валидация и генерация --------------------------------------------------------------

def test_jev_valid_and_fills_params(tmp_path):
    bank = _load_one(tmp_path, BASE_TPL)
    inst = build(bank["jev_demo"], {"a": 2})
    assert inst.checkpoints[0].jev["reference"] == "Домножить на сопряжённое с параметром 2"
    assert inst.checkpoints[0].jev["out_of_scope_reply"] == "Это проходим позже."


@pytest.mark.parametrize("bad_jev,err", [
    ("jev: {unknown: x}", "неизвестные ключи"),
    ("jev: {out_of_scope: x}", "reference"),
    ("jev: {reference: 'см. {{bad}}'}", "неизвестные параметры"),
])
def test_jev_validation_errors(tmp_path, bad_jev, err):
    body = BASE_TPL.replace(
        'jev:\n        reference: "Домножить на сопряжённое с параметром {{a}}"\n'
        '        out_of_scope: "Формула Тейлора, Лопиталь"\n'
        '        out_of_scope_reply: "Это проходим позже."',
        bad_jev,
    )
    with pytest.raises(TemplateError, match=err):
        _load_one(tmp_path, body)


def test_jev_only_on_choice(tmp_path):
    body = """
- id: jev_bad_type
  topic: seq_limits.basic
  difficulty: B
  var: n
  statement: "\\\\lim_{n \\\\to \\\\infty} 1"
  checkpoints:
    - type: value
      prompt: "Ответ"
      expected: "1"
      jev:
        reference: "Что-то"
"""
    with pytest.raises(TemplateError, match="только у choice"):
        _load_one(tmp_path, body)


# --- TrainSession -----------------------------------------------------------------------

def _make_session(jev_enabled: bool):
    bank = load_templates(ROOT / "data" / "templates")
    inst = generate(bank["seq_sqrt_conj_01"], 0)
    s = TrainSession(inst, seed=1, check=train.bot_check, jev_enabled=jev_enabled)
    # Пропускаем шаг 1 (неопределённость ∞ − ∞)
    p0 = s.current()
    idx_ok = p0.options.index("∞ − ∞")
    assert s.answer_button(idx_ok).verdict.status == OK
    return s


def test_jev_disabled_uses_buttons():
    s = _make_session(jev_enabled=False)
    p = s.current()
    assert p.kind == "buttons"
    assert not p.jev


def test_jev_enabled_correct_flow():
    s = _make_session(jev_enabled=True)
    p = s.current()
    assert p.kind == "input"
    assert p.jev is True
    out = s.answer_jev("домножу на сопряжённое", "correct")
    assert out.verdict.status == OK
    assert out.spent is True
    assert out.moved_on is True
    assert out.log["input_method"] == "jev"
    assert s.current().idx == 2


def test_jev_out_of_scope_does_not_spend_attempt():
    s = _make_session(jev_enabled=True)
    out = s.answer_jev("разложу по Тейлору", OUT_OF_SCOPE, note="Идея рабочая, но рано.")
    assert out.verdict.status == OUT_OF_SCOPE
    assert out.spent is False
    assert out.moved_on is False
    assert s.current().idx == 1
    assert s.current().jev is True
    # После out_of_scope всё ещё можно ответить с первой попытки
    out2 = s.answer_jev("домножу на сопряжённое", "correct")
    assert out2.verdict.status == OK
    assert out2.attempt_no == 1


def test_jev_wrong_three_times_reveals():
    s = _make_session(jev_enabled=True)
    assert s.answer_jev("два милиционера", "wrong").moved_on is False
    assert s.answer_jev("второй замечательный", "wrong").moved_on is False
    out = s.answer_jev("не знаю", "wrong")
    assert out.verdict.status == WRONG
    assert out.forced_reveal is True
    assert out.answer == "Домножение на сопряжённое"
    assert s.current().idx == 2


def test_jev_fallback_to_buttons():
    s = _make_session(jev_enabled=True)
    assert s.current().jev is True
    p = s.fallback_to_buttons()
    assert p.kind == "buttons"
    assert not p.jev
    assert "Домножение на сопряжённое" in p.options


# --- JevMethodGrader --------------------------------------------------------------------

async def test_jev_method_grader_no_key_falls_back():
    res = await JevMethodGrader(None).grade(
        statement_latex=r"\lim_{n\to\infty}(\sqrt{n^2+n}-n)",
        question="Какой приём применим?",
        reference="Домножить на сопряжённое",
        student_answer="на сопряжённое",
    )
    assert res.status == "fallback"
    assert res.error == "no_api_key"


def test_jev_method_default_reply():
    assert "позже" in DEFAULT_OUT_OF_SCOPE_REPLY


# --- Интеграция с ботом (через monkeypatch JevMethodGrader.grade) -----------------------

async def test_bot_jev_flow(monkeypatch):
    from bot.config import Settings
    from bot.db import DB
    from tests.test_train_formula import ADMIN, BANK, STUDENT, FakeBot, World, DP
    from aiogram.types import CallbackQuery, Chat, Message, Update, User
    import datetime as dt

    db = await DB.open(":memory:")
    await db.add_student("Test Student", STUDENT)
    bot = FakeBot()
    w = World(db, bot)
    settings = Settings("1:A", ADMIN, "code", ":memory:", ROOT / "data" / "templates", jev_api_key="test-key")

    async def feed_with_key(*, text=None, cb=None):
        bot.sent.clear()
        user, chat = User(id=STUDENT, is_bot=False, first_name="a"), Chat(id=STUDENT, type="private")
        msg = Message(message_id=1, date=dt.datetime.now(), chat=chat, from_user=user, text=text or "…")
        if cb is not None:
            upd = Update(update_id=1, callback_query=CallbackQuery(id="1", from_user=user, chat_instance="1", data=cb, message=msg))
        else:
            upd = Update(update_id=2, message=msg)
        await DP.feed_update(bot, upd, db=db, bank=BANK, settings=settings, ocr=None, gen=w.gen, stock=w.stock)

    inst = generate(BANK["seq_sqrt_conj_01"], 0)
    st = await db.get_student_by_tg(STUDENT)
    iid = await db.save_instance(inst, "seq_limits.basic", "B")
    sess = TrainSession(inst, seed=iid, check=train.bot_check, jev_enabled=True)
    sid = await db.start_session(st.id, iid, sess.mode)
    train.ACTIVE[STUDENT] = train.Active(sess, sid, "seq_limits.basic", "B")
    # шаг 1 → ∞ − ∞
    assert sess.answer_button(sess.current().options.index("∞ − ∞")).verdict.status == OK

    async def fake_oos(self, **kw):
        return JevMethodResult(status="out_of_scope", reply="Рано для Тейлора.")

    monkeypatch.setattr(JevMethodGrader, "grade", fake_oos)
    await feed_with_key(text="по Тейлору")
    assert "Рано для Тейлора." in bot.texts()
    assert "Попытка не засчитана" in bot.texts()
    assert sess.current().idx == 1

    async def fake_ok(self, **kw):
        return JevMethodResult(status="correct")

    monkeypatch.setattr(JevMethodGrader, "grade", fake_ok)
    await feed_with_key(text="домножу на сопряжённое")
    assert "Верно!" in bot.texts()
    assert sess.current().idx == 2

    await db.close()


# --- Ветвление Jev (branch_refs) --------------------------------------------------------

def test_jev_branch_spec_and_validation(tmp_path):
    from bot.jev_method import build_method_spec

    spec, key_map = build_method_spec({
        "Вынести n! и сократить": "Вынести n!",
        "Разделить на (n+1)!": "Поделить на (n+1)!",
    })
    crit = spec["verdict"]["criteria"]
    assert set(crit) == {"branch_0", "branch_1", "out_of_scope", "wrong"}
    assert key_map == {
        "branch_0": "Вынести n! и сократить",
        "branch_1": "Разделить на (n+1)!",
    }

    bad_no_branches = """
- id: jev_br_bad
  topic: seq_limits.basic
  difficulty: B
  var: n
  statement: "\\\\lim_{n \\\\to \\\\infty} 1"
  checkpoints:
    - type: choice
      prompt: "Как?"
      options: ["A", "B"]
      correct: ["A"]
      jev:
        branch_refs:
          "A": "Способ A"
"""
    with pytest.raises(TemplateError, match="только вместе с branches"):
        _load_one(tmp_path, bad_no_branches)


def test_jev_branch_routes_dag():
    bank = load_templates(ROOT / "data" / "templates")
    inst = generate(bank["seq_factorial_01"], 0)

    # Ветка 1: Вынести n! и сократить → factor_fact (idx 2)
    s1 = TrainSession(inst, seed=1, check=train.bot_check, jev_enabled=True)
    assert s1.answer_button(s1.current().options.index("∞/∞")).verdict.status == OK
    out1 = s1.answer_jev("вынесу n!", "correct", branch="Вынести n! и сократить")
    assert out1.verdict.status == OK
    assert inst.checkpoints[s1.current().idx].id == "factor_fact"

    # Ветка 2: Разделить на (n+1)! → div_np1 (idx 3)
    s2 = TrainSession(inst, seed=1, check=train.bot_check, jev_enabled=True)
    assert s2.answer_button(s2.current().options.index("∞/∞")).verdict.status == OK
    out2 = s2.answer_jev("поделю на (n+1)!", "correct", branch="Разделить на (n+1)!")
    assert out2.verdict.status == OK
    assert inst.checkpoints[s2.current().idx].id == "div_np1"


def test_jev_branch_validation_missing_ref_or_branch(tmp_path):
    bad_empty = """
- id: jev_empty
  topic: seq_limits.basic
  difficulty: B
  var: n
  statement: "\\\\lim_{n \\\\to \\\\infty} 1"
  checkpoints:
    - type: choice
      prompt: "Как?"
      options: ["A", "B"]
      correct: ["A"]
      jev:
        out_of_scope: "Тейлор"
"""
    with pytest.raises(TemplateError, match="reference или branch_refs"):
        _load_one(tmp_path, bad_empty)

    bad_key = """
- id: jev_bad_key
  topic: seq_limits.basic
  difficulty: B
  var: n
  statement: "\\\\lim_{n \\\\to \\\\infty} 1"
  checkpoints:
    - type: choice
      prompt: "Как?"
      options: ["A", "B"]
      correct: ["A"]
      branches:
        "A": next_s
      jev:
        branch_refs:
          "B": "Способ B"
    - id: next_s
      type: value
      prompt: "Ответ"
      expected: "1"
"""
    with pytest.raises(TemplateError, match="отсутствует в branches"):
        _load_one(tmp_path, bad_key)


async def test_bot_jev_branch_integration(monkeypatch):
    from bot.config import Settings
    from bot.db import DB
    from tests.test_train_formula import ADMIN, BANK, STUDENT, FakeBot, World, DP
    from aiogram.types import CallbackQuery, Chat, Message, Update, User
    import datetime as dt

    db = await DB.open(":memory:")
    await db.add_student("Test Student", STUDENT)
    bot = FakeBot()
    w = World(db, bot)
    settings = Settings("1:A", ADMIN, "code", ":memory:", ROOT / "data" / "templates", jev_api_key="test-key")

    async def feed_text(txt):
        bot.sent.clear()
        user, chat = User(id=STUDENT, is_bot=False, first_name="a"), Chat(id=STUDENT, type="private")
        msg = Message(message_id=1, date=dt.datetime.now(), chat=chat, from_user=user, text=txt)
        upd = Update(update_id=1, message=msg)
        await DP.feed_update(bot, upd, db=db, bank=BANK, settings=settings, ocr=None, gen=w.gen, stock=w.stock)

    inst = generate(BANK["seq_factorial_01"], 0)
    st = await db.get_student_by_tg(STUDENT)
    iid = await db.save_instance(inst, "seq_limits.basic", "B")
    sess = TrainSession(inst, seed=iid, check=train.bot_check, jev_enabled=True)
    sid = await db.start_session(st.id, iid, sess.mode)
    train.ACTIVE[STUDENT] = train.Active(sess, sid, "seq_limits.basic", "B")
    assert sess.answer_button(sess.current().options.index("∞/∞")).verdict.status == OK

    seen = {}

    async def fake_branch(self, **kw):
        seen["branch_refs"] = kw.get("branch_refs")
        return JevMethodResult(status="correct", branch="Разделить на (n+1)!")

    monkeypatch.setattr(JevMethodGrader, "grade", fake_branch)
    await feed_text("поделю на (n+1)!")
    assert seen["branch_refs"] is not None
    assert "Разделить на (n+1)!" in seen["branch_refs"]
    assert inst.checkpoints[sess.current().idx].id == "div_np1"

    await db.close()
