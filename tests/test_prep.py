"""Этап 1 — ядро подготовки к экзамену (bot/prep.py) и таблицы БД (bot/db.py)."""
import random
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from bot.db import DB
from bot.prep import (
    PrepBank,
    PrepError,
    PrepPlan,
    QuizCard,
    build_daily_plan,
    build_quiz,
    load_prep_bank,
)


def _write_sample_bank(tmp_path: Path) -> Path:
    """Минимальный валидный банк подготовки: 2 раздела, 6 вопросов, квиз-карточки + extra."""
    sections = {
        "sections": [
            {
                "id": "s1",
                "title": "Числа и грани",
                "short": "Числа",
                "train_section": None,
                "overview_visual": "s1_overview",
                "questions": [
                    {"id": "q1", "no": 1, "title": "Критерий различия чисел", "weight": 2, "in_test": False},
                    {"id": "q2", "no": 2, "title": "Плотность R", "weight": 1, "in_test": False},
                    {"id": "q3", "no": 3, "title": "Теорема о гранях", "weight": 2, "in_test": True},
                ],
            },
            {
                "id": "s2",
                "title": "Предел последовательности",
                "short": "Последовательности",
                "train_section": "seq_limits",
                "overview_visual": "s2_overview",
                "questions": [
                    {"id": "q4", "no": 4, "title": "Предел и M-лемма", "weight": 2, "in_test": True},
                    {"id": "q5", "no": 5, "title": "Единственность предела", "weight": 1, "in_test": False},
                    {"id": "q6", "no": 6, "title": "Критерий Коши", "weight": 3, "in_test": True},
                ],
            },
        ]
    }
    (tmp_path / "sections.yaml").write_text(yaml.safe_dump(sections, allow_unicode=True), encoding="utf-8")

    s1_content = {
        "section": "s1",
        "questions": {
            "q1": {
                "summary": "α < β ⇔ ∃k: α_k + 2·10⁻ᵏ ≤ β_k.",
                "proof_idea": ["Находим первый индекс i: α_i < β_i.", "Если разрыв 10⁻ⁱ — идём дальше."],
                "visual": "q1_dist",
                "quiz": [
                    {
                        "id": "q1_c1",
                        "type": "tf",
                        "prompt": "В критерии различия достаточно α_k + 10⁻ᵏ ≤ β_k.",
                        "correct": False,
                        "explain": "Нет: 0.5(0) и 0.4(9) имеют разрыв 10⁻ᵏ, но равны.",
                    }
                ],
            },
            "q3": {
                "summary": "Непустое ограниченное сверху X ⊂ R имеет sup X.",
                "proof_idea": ["Строим десятичные знаки по шагам."],
                "quiz": [
                    {
                        "id": "q3_c1",
                        "type": "choice",
                        "prompt": "Какое условие обязательно в теореме о гранях?",
                        "options": ["Непустота и огр. сверху", "Замкнутость X", "Конечность X", "Счётность X"],
                        "correct": 0,
                        "explain": "Для sup X нужны непустота и ограниченность сверху.",
                    }
                ],
            },
        },
        "extra_quiz": [
            {
                "id": "s1_ex1",
                "type": "tf",
                "in_test": True,
                "prompt": "У пустого множества существует точная верхняя грань в R.",
                "correct": False,
                "explain": "Теорема о гранях требует непустоту множества.",
            }
        ],
    }
    (tmp_path / "01_s1.yaml").write_text(yaml.safe_dump(s1_content, allow_unicode=True), encoding="utf-8")

    s2_content = {
        "section": "s2",
        "questions": {
            "q4": {
                "summary": "∀ε > 0 ∃N ∀n ≥ N: |x_n − a| < ε.",
                "proof_idea": ["M-лемма позволяет заменять ε на Mε."],
                "quiz": [
                    {
                        "id": "q4_c1",
                        "type": "tf",
                        "prompt": "В определении предела N может зависеть от n.",
                        "correct": False,
                        "explain": "N зависит только от ε, но не от n.",
                    }
                ],
            },
            "q6": {
                "summary": "Сходится ⇔ фундаментальна.",
                "proof_idea": ["⇒: неравенство треугольника.", "⇐: ограниченность → Больцано–Вейерштрасс."],
                "quiz": [
                    {
                        "id": "q6_c1",
                        "type": "choice",
                        "prompt": "На что опирается достаточность критерия Коши?",
                        "options": ["Принцип выбора", "Теорема Ролля", "Правило Лопиталя", "Формула Валлиса"],
                        "correct": 0,
                        "explain": "Из ограниченной выделяем сходящуюся подпоследовательность.",
                    }
                ],
            },
        },
    }
    (tmp_path / "02_s2.yaml").write_text(yaml.safe_dump(s2_content, allow_unicode=True), encoding="utf-8")
    return tmp_path


# --- Загрузка и валидация YAML ----------------------------------------------

def test_load_prep_bank_valid(tmp_path: Path):
    bank = load_prep_bank(_write_sample_bank(tmp_path))
    assert isinstance(bank, PrepBank)
    assert [s.id for s in bank.sections] == ["s1", "s2"]
    assert len(bank.questions) == 6
    assert bank.question("q1").ready is True
    assert bank.question("q2").ready is False          # нет контента в 01_s1.yaml → заглушка, но в списке есть
    assert bank.question("q3").in_test is True
    assert len(bank.cards_for_section("s1")) == 3       # q1_c1, q3_c1, s1_ex1
    assert len(bank.test_cards()) == 4                  # q3_c1, s1_ex1, q4_c1, q6_c1


def test_load_prep_bank_rejects_long_option(tmp_path: Path):
    _write_sample_bank(tmp_path)
    p = tmp_path / "01_s1.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    d["questions"]["q3"]["quiz"][0]["options"][0] = "Очень длинный вариант кнопки больше тридцати символов"
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    with pytest.raises(PrepError, match="30"):
        load_prep_bank(tmp_path)


def test_load_prep_bank_rejects_duplicate_card_id(tmp_path: Path):
    _write_sample_bank(tmp_path)
    p = tmp_path / "02_s2.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    d["questions"]["q4"]["quiz"][0]["id"] = "q1_c1"     # дубль из s1
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    with pytest.raises(PrepError, match="q1_c1"):
        load_prep_bank(tmp_path)


# --- Планировщик дня ---------------------------------------------------------

def test_daily_plan_respects_skip_sections_and_pace(tmp_path: Path):
    bank = load_prep_bank(_write_sample_bank(tmp_path))
    today = date(2026, 12, 28)
    plan = PrepPlan(
        student_id=1,
        pace_days=2,
        exam_date=today + timedelta(days=2),
        skip_sections=("s1",),
        morning_hour=10,
        evening_hour=20,
        push_enabled=True,
        miss_policy="shift",
        started_at=today,
    )
    day = build_daily_plan(bank, plan, states={}, today=today)
    assert [q.id for q in day.questions] == ["q4", "q5"]   # s1 пропущен; из s2 (веса 2,1,3 = 6) на 2 дня → ~3 веса
    assert day.remaining_count == 3
    assert day.days_left == 2


def test_daily_plan_shift_vs_compress(tmp_path: Path):
    bank = load_prep_bank(_write_sample_bank(tmp_path))
    start = date(2026, 12, 28)
    # 6 вопросов, суммарный вес 11; 3 дня.
    # Через 2 дня (остался 1 день до exam_date), студент ничего не отметил ok:
    # shift → всё равно даёт нормальную порцию (1/3), не заваливает всем сразу;
    # compress → уплотняет все оставшиеся вопросы на 1 оставшийся день.
    base = dict(student_id=1, pace_days=3, exam_date=start + timedelta(days=3),
                skip_sections=(), morning_hour=10, evening_hour=20,
                push_enabled=True, started_at=start)
    later = start + timedelta(days=2)

    day_shift = build_daily_plan(bank, PrepPlan(**base, miss_policy="shift"), states={}, today=later)
    day_compress = build_daily_plan(bank, PrepPlan(**base, miss_policy="compress"), states={}, today=later)
    assert len(day_shift.questions) < 6
    assert len(day_compress.questions) == 6
    assert day_compress.days_left == 1


def test_daily_plan_skips_ok_questions(tmp_path: Path):
    bank = load_prep_bank(_write_sample_bank(tmp_path))
    today = date(2026, 12, 28)
    plan = PrepPlan(student_id=1, pace_days=2, exam_date=None, skip_sections=(),
                    morning_hour=10, evening_hour=20, push_enabled=False,
                    miss_policy="shift", started_at=today)
    states = {"q1": "ok", "q2": "ok", "q3": "ok", "q4": "weak"}
    day = build_daily_plan(bank, plan, states=states, today=today)
    ids = [q.id for q in day.questions]
    assert "q1" not in ids and "q4" in ids
    assert day.done_count == 3
    assert day.total_count == 6


# --- Сборщик квизов ----------------------------------------------------------

def test_build_quiz_modes(tmp_path: Path):
    bank = load_prep_bank(_write_sample_bank(tmp_path))
    rng = random.Random(42)

    daily = build_quiz(bank, mode="daily", question_ids=["q1", "q3"], states={"q3": "repeat"}, limit=5, rng=rng)
    assert [c.id for c in daily] == ["q3_c1", "q1_c1"]   # repeat + in_test идёт первым

    topic = build_quiz(bank, mode="topic", section_id="s1", states={}, limit=5, rng=rng)
    assert {c.id for c in topic} == {"q1_c1", "q3_c1", "s1_ex1"}

    test_q = build_quiz(bank, mode="test", states={}, limit=10, rng=rng)
    assert {c.id for c in test_q} == {"q3_c1", "s1_ex1", "q4_c1", "q6_c1"}

    more = build_quiz(bank, mode="test", states={}, limit=10, exclude={"q3_c1", "q4_c1"}, rng=rng)
    assert {c.id for c in more} == {"s1_ex1", "q6_c1"}


# --- База данных -------------------------------------------------------------

async def test_db_prep_tables():
    db = await DB.open(":memory:")
    try:
        sid = await db.add_student("Иванов Иван", 101)
        assert await db.get_prep_plan(sid) is None

        plan = PrepPlan(
            student_id=sid,
            pace_days=7,
            exam_date=date(2027, 1, 14),
            skip_sections=("s1",),
            morning_hour=9,
            evening_hour=21,
            push_enabled=True,
            miss_policy="compress",
            started_at=date(2026, 12, 28),
        )
        await db.save_prep_plan(plan)
        got = await db.get_prep_plan(sid)
        assert got is not None
        assert (got.pace_days, got.exam_date, got.skip_sections, got.morning_hour,
                got.evening_hour, got.push_enabled, got.miss_policy, got.paused) == (
            7, date(2027, 1, 14), ("s1",), 9, 21, True, "compress", False
        )

        await db.set_prep_question_status(sid, "q1", "weak")
        await db.set_prep_question_status(sid, "q2", "ok")
        assert await db.get_prep_states(sid) == {"q1": "weak", "q2": "ok"}

        await db.log_prep_answer(sid, "q1", "q1_c1", correct=False, mode="daily")
        await db.log_prep_answer(sid, "q1", "q1_c1", correct=True, mode="test")
        stats = await db.prep_answer_stats()
        assert len(stats) == 2

        await db.mark_prep_push(sid, kind="morning", on_date="2026-12-28")
        got2 = await db.get_prep_plan(sid)
        assert got2.last_morning_date == "2026-12-28"

        await db.bump_prep_missed(sid, pause_after=2)
        assert (await db.get_prep_plan(sid)).paused is False
        await db.bump_prep_missed(sid, pause_after=2)
        assert (await db.get_prep_plan(sid)).paused is True
    finally:
        await db.close()
