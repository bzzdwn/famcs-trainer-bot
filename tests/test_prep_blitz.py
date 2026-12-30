"""Тесты для сквозного «Блица по семестру» в /prep (general_quiz.yaml + JevGrader + хендлеры)."""
import datetime as dt
import itertools
import json
from pathlib import Path

import pytest
from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Chat, Message, Update, User, WebAppData

from bot.config import Settings
from bot.db import DB
from bot.handlers import prep as prep_h
from bot.prep import (
    GeneralQuizItem,
    PrepError,
    PrepPlan,
    build_general_blitz,
    load_general_quiz,
    load_prep_bank,
)
from bot.prep_grader import GradeResult, JevGrader, decide_grade, extract_theory_latex
from tests.test_prep import _write_sample_bank
from tests.test_prep_bot import _PREP_DP as _DP
from tests.test_train_formula import FakeBot

_ids = itertools.count(1000)


def _msg_upd(uid: int, text: str) -> Update:
    user = User(id=uid, is_bot=False, first_name="a")
    chat = Chat(id=uid, type="private")
    m = Message(message_id=next(_ids), date=dt.datetime.now(), chat=chat, from_user=user, text=text)
    return Update(update_id=next(_ids), message=m)


def _webapp_upd(uid: int, payload: str) -> Update:
    user = User(id=uid, is_bot=False, first_name="a")
    chat = Chat(id=uid, type="private")
    m = Message(
        message_id=next(_ids),
        date=dt.datetime.now(),
        chat=chat,
        from_user=user,
        web_app_data=WebAppData(data=payload, button_text="⌨️ Ввести формулой"),
    )
    return Update(update_id=next(_ids), message=m)


def _cb_upd(uid: int, data: str) -> Update:
    user = User(id=uid, is_bot=False, first_name="a")
    chat = Chat(id=uid, type="private")
    m = Message(message_id=next(_ids), date=dt.datetime.now(), chat=chat, from_user=user, text=".")
    return Update(
        update_id=next(_ids),
        callback_query=CallbackQuery(id=str(next(_ids)), from_user=user, chat_instance="c", data=data, message=m),
    )


def _write_sample_general_quiz(prep_dir: Path) -> None:
    (prep_dir / "general_quiz.yaml").write_text(
        """
items:
  - id: g_d1
    block: definitions
    title: Предел последовательности
    prompt: "Сформулируй определение предела последовательности lim x_n = a."
    reference: "∀ε > 0 ∃N ∀n ≥ N: |x_n − a| < ε."
    key_condition: "Порядок кванторов ∀ε>0 ∃N ∀n≥N."
    explain: "Сначала выбирается ε > 0, затем по нему номер N."
    formula_input: true

  - id: g_t1
    block: theorems
    title: Теорема Кантора
    prompt: "Как называется теорема о равномерной непрерывности функции на [a, b]?"
    reference: "Теорема Кантора."
    key_condition: "Название «теорема Кантора»."
    explain: "Непрерывная на отрезке функция равномерно непрерывна — теорема Кантора."
    formula_input: false
""",
        encoding="utf-8",
    )


# --- 1. Загрузка general_quiz.yaml и совместимость с load_prep_bank ----------

def test_general_quiz_loads_and_does_not_break_prep_bank(tmp_path: Path):
    prep_dir = tmp_path / "prep"
    prep_dir.mkdir()
    _write_sample_bank(prep_dir)
    _write_sample_general_quiz(prep_dir)

    bank = load_prep_bank(prep_dir)
    assert len(bank.sections) >= 1

    items = load_general_quiz(prep_dir)
    assert len(items) == 2
    assert items[0].id == "g_d1" and items[0].formula_input is True
    assert items[1].id == "g_t1" and items[1].formula_input is False


def test_real_general_quiz_yaml_is_valid():
    root = Path(__file__).resolve().parent.parent
    items = load_general_quiz(root / "data" / "prep")
    assert len(items) >= 24
    assert any(it.formula_input for it in items)
    assert any(not it.formula_input for it in items)
    # Также проверяем, что реальный load_prep_bank не ломается от general_quiz.yaml
    bank = load_prep_bank(root / "data" / "prep")
    assert len(bank.questions) == 95


def test_general_quiz_duplicate_id_raises(tmp_path: Path):
    (tmp_path / "general_quiz.yaml").write_text(
        """
items:
  - {id: dup, block: definitions, title: T1, prompt: P, reference: R, key_condition: K, explain: E}
  - {id: dup, block: definitions, title: T2, prompt: P, reference: R, key_condition: K, explain: E}
""",
        encoding="utf-8",
    )
    with pytest.raises(PrepError):
        load_general_quiz(tmp_path)


def test_build_general_blitz_respects_limit_and_exclude(tmp_path: Path):
    _write_sample_general_quiz(tmp_path)
    items = load_general_quiz(tmp_path)
    picked = build_general_blitz(items, limit=1, exclude={"g_d1"})
    assert [x.id for x in picked] == ["g_t1"]


# --- 2. Пороги грейдера, разбор web_app_data и fallback ----------------------

@pytest.mark.parametrize("corr, key, verdict, expected", [
    (0.95, 0.96, "correct", "correct"),
    (0.51, 0.85, "correct", "correct"),     # D4-A: краткая формула f'(x0)=0
    (0.57, 0.64, "partial", "partial"),     # I6-B: key < 0.75 → не зачёт, а partial
    (0.34, 0.44, "partial", "partial"),
    (0.11, 0.21, "partial", "partial"),
    (0.04, 0.04, "wrong", "wrong"),
    (0.10, 0.19, "wrong", "wrong"),
])
def test_decide_grade(corr, key, verdict, expected):
    assert decide_grade(corr, key, verdict) == expected


def test_extract_theory_latex_valid_and_invalid():
    raw = json.dumps({"v": 1, "latex": r"\forall\varepsilon>0\;\exists N"})
    assert extract_theory_latex(raw) == r"\forall\varepsilon>0\;\exists N"
    with pytest.raises(ValueError):
        extract_theory_latex(json.dumps({"v": 1, "latex": r"\frac{x}{\placeholder{}}"}))
    with pytest.raises(ValueError):
        extract_theory_latex(json.dumps({"v": 1, "latex": "   "}))
    with pytest.raises(ValueError):
        extract_theory_latex("not json")


async def test_jev_grader_without_key_returns_fallback():
    grader = JevGrader(api_key=None)
    item = GeneralQuizItem(
        id="g1", block="definitions", title="T", prompt="P",
        reference="R", key_condition="K", explain="E", formula_input=True,
    )
    res = await grader.grade(item, "ответ")
    assert res.status == "fallback"


# --- 3. Сквозной сценарий хендлеров /prep блица ------------------------------

@pytest.fixture
async def bw(tmp_path: Path):
    prep_dir = tmp_path / "prep"
    prep_dir.mkdir()
    _write_sample_bank(prep_dir)
    _write_sample_general_quiz(prep_dir)
    tpl_dir = tmp_path / "templates"
    tpl_dir.mkdir()

    db = await DB.open(":memory:")
    sid = await db.add_student("Петров Пётр", 600)
    await db.save_prep_plan(PrepPlan(
        student_id=sid, pace_days=7, exam_date=None, skip_sections=(),
        morning_hour=10, evening_hour=20, push_enabled=False,
        miss_policy="shift", started_at=dt.date(2026, 12, 30),
    ))
    settings = Settings(bot_token="0:x", admin_tg_id=1, group_code="g",
                        db_path=":memory:", templates_dir=tpl_dir, jev_api_key="test-key")
    bot = FakeBot()
    prep_h.PREP_BLITZ.clear()
    try:
        yield bot, db, settings, sid
    finally:
        prep_h.PREP_BLITZ.clear()
        await db.close()


async def test_blitz_flow_text_formula_and_fallback(bw, monkeypatch):
    bot, db, settings, sid = bw
    kw = dict(db=db, settings=settings, bank={})

    # Делаем порядок детерминированным: сначала g_d1 (formula_input=True), потом g_t1
    monkeypatch.setattr(prep_h, "build_general_blitz", lambda items, **_: list(items))

    grades = iter([
        GradeResult(status="correct", is_correct=0.97, has_key_condition=0.98, verdict="correct"),
        GradeResult(status="fallback", error="timeout"),
    ])

    async def fake_grade(self, item, answer):
        return next(grades)

    monkeypatch.setattr(JevGrader, "grade", fake_grade)

    # 1. В меню /prep есть кнопка блица
    await _DP.feed_update(bot, _cb_upd(600, "pr:menu"), **kw)
    assert any("pb:start" in str(m) for m in bot.sent)

    # 2. Запускаем блиц → видим 1-й вопрос (g_d1) и кнопку мини-аппа (?mode=theory)
    bot.sent.clear()
    await _DP.feed_update(bot, _cb_upd(600, "pb:start"), **kw)
    assert 600 in prep_h.PREP_BLITZ
    assert "Предел последовательности" in bot.texts() or "lim x_n" in bot.texts()
    assert any("mode=theory" in str(m) for m in bot.sent)

    # 3. Отвечаем формулой из мини-аппа (F.web_app_data) → Jev даёт correct → переход к g_t1
    bot.sent.clear()
    payload = json.dumps({"v": 1, "latex": r"\forall\varepsilon>0\;\exists N\;\forall n\ge N:\;\left|x_{n}-a\right|<\varepsilon"})
    await _DP.feed_update(bot, _webapp_upd(600, payload), **kw)
    assert "Верно" in bot.texts()
    assert "Кантора" in bot.texts() or "равномерной непрерывности" in bot.texts()

    # 4. Отвечаем текстом на 2-й вопрос → fallback → кнопки самооценки pb:self:ok / pb:self:no
    bot.sent.clear()
    await _DP.feed_update(bot, _msg_upd(600, "Теорема Кантора"), **kw)
    assert any("pb:self:ok" in str(m) for m in bot.sent)

    # 5. Жмём самооценку «Засчитать» → итог блица 2 из 2, сессия завершена, 2 записи в БД
    bot.sent.clear()
    await _DP.feed_update(bot, _cb_upd(600, "pb:self:ok"), **kw)
    assert "2 из 2" in bot.texts()
    stats = await db.prep_answer_stats()
    assert len(stats) == 2
