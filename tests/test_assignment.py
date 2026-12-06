"""Этап 4: задание («пара через бота») — /assign, разминка, задачи по порядку, «Пропустить», итог, /me, /export."""
import copy
import io
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from openpyxl import load_workbook

from bot.assignment import (HINTS, OK, REVEALED, AssignmentError, grade, is_late, load_assignments, next_item,
                            parse_assignments, skip)
from bot.config import Settings
from bot.db import TZ
from bot.export import build_xlsx, collect
from bot.handlers import train
from tests.test_train_formula import ADMIN, BANK, STUDENT, w  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "assignments.yaml"
RAW = yaml.safe_load(PATH.read_text(encoding="utf-8"))
ORDER = ["1270", "1272", "1415", "1416", "1421", "1436", "1431", "1440", "1448", "1447", "1452", "1455в", "1289в"]


# --- файл заданий ------------------------------------------------------------------------

def test_real_assignment():
    a = load_assignments(PATH, BANK)["extremum"]
    assert a.title == "Монотонность и экстремумы"
    assert a.deadline == datetime(2026, 12, 13, 23, 59, tzinfo=TZ)
    assert len(a.warmup) == 6 and [i.number for i in a.items] == ORDER
    for i in a.items:                                                  # номер совпадает с источником шаблона
        assert BANK[i.template].source.endswith(f"№ {i.number}")
    for q in a.warmup:
        assert q.correct in q.options and q.explain and len(q.options) >= 2
    assert "1283" in a.warmup[0].prompt and "1425" in a.warmup[1].prompt


@pytest.mark.parametrize("patch", [
    {"items": [{"number": "1", "template": "no_such_template"}]},
    {"deadline": "13.12.2026"},
    {"warmup": [{"prompt": "?", "options": ["a", "b"], "correct": "c", "explain": "…"}]},
    {"items": []},
    {"title": ""},
])
def test_bad_assignment_rejected(patch):
    raw = copy.deepcopy(RAW)
    raw[0].update(patch)
    with pytest.raises(AssignmentError):
        parse_assignments(raw, BANK)


def test_duplicate_id_rejected():
    with pytest.raises(AssignmentError):
        parse_assignments(RAW + RAW, BANK)


# --- порядок, пропуск, оценка --------------------------------------------------------------

def test_next_and_skip():
    assert next_item(ORDER, set()) == "1270"
    assert next_item(ORDER, {"1270", "1272"}) == "1415"
    assert next_item(ORDER, set(ORDER)) is None
    order = skip(ORDER, "1270")
    assert order[0] == "1272" and order[-1] == "1270" and sorted(order) == sorted(ORDER)
    assert skip(order, "1270") == order                                # последний — остаётся последним


@pytest.mark.parametrize("status, first_try, total, hints, want", [
    ("solved", 4, 4, 0, OK),               # всё с первой попытки, без подсказок
    ("solved", 3, 4, 0, HINTS),            # были ошибки
    ("solved", 4, 4, 1, HINTS),            # брал подсказку
    ("revealed", 2, 4, 0, REVEALED),
])
def test_grade(status, first_try, total, hints, want):
    assert grade(status, first_try, total, hints) == want


def test_is_late():
    dl = datetime(2026, 12, 13, 23, 59, tzinfo=TZ)
    assert not is_late("2026-12-13T23:58:00+03:00", dl)
    assert is_late("2026-12-14T00:01:00+03:00", dl)


# --- БД -----------------------------------------------------------------------------------

async def test_db_progress(w):                                               # noqa: F811
    st = await w.db.get_student_by_tg(STUDENT)
    assert await w.db.assignment_progress(st.id, "extremum") is None
    p = await w.db.start_assignment(st.id, "extremum", ORDER)
    assert (p.order, p.warmup_idx, p.warmup_score, p.finished_at) == (ORDER, 0, 0, None)
    assert (await w.db.start_assignment(st.id, "extremum", ["x"])).order == ORDER   # повторный старт не сбрасывает
    await w.db.save_assignment(st.id, "extremum", warmup_idx=1, warmup_score=1, order=ORDER[::-1])
    p = await w.db.assignment_progress(st.id, "extremum")
    assert (p.warmup_idx, p.warmup_score, p.order) == (1, 1, ORDER[::-1])


async def test_db_results_best_grade(w):                                     # noqa: F811
    st = await w.db.get_student_by_tg(STUDENT)
    for g in (REVEALED, OK, HINTS):                                          # решал 1270 трижды — берём лучшее
        sid = await w.db.start_session(st.id, 1, "train")
        await w.db.link_assignment_session(sid, st.id, "extremum", "1270")
        await w.db.grade_assignment_session(sid, g)
    sid = await w.db.start_session(st.id, 1, "train")
    await w.db.link_assignment_session(sid, st.id, "extremum", "1272")      # начал и бросил — не решено
    res = await w.db.assignment_results("extremum")
    assert {(r.student_id, r.item): r.grade for r in res} == {(st.id, "1270"): OK}


# --- рассылка /assign --------------------------------------------------------------------

async def test_assign_preview_and_send(w):                                   # noqa: F811
    await w.feed(ADMIN, text="/assign")
    assert "Монотонность и экстремумы" in w.bot.texts() and "13.12" in w.bot.texts()
    assert "as:send:extremum" in w.bot.buttons() and "as:go:extremum" in w.bot.buttons()   # преподаватель может пройти сам
    await w.feed(ADMIN, cb="as:send:extremum")
    to_student = [m for m in w.bot.sent if getattr(m, "chat_id", None) == STUDENT]
    assert to_student and "as:go:extremum" in [b.callback_data for row in to_student[0].reply_markup.inline_keyboard
                                               for b in row]
    assert Settings.extremum_url in [b.web_app.url for row in to_student[0].reply_markup.inline_keyboard
                                     for b in row if b.web_app]
    assert "Доставлено: 1" in w.bot.texts()


async def test_assign_cancel_and_student_cannot(w):                          # noqa: F811
    await w.feed(ADMIN, text="/assign")
    await w.feed(ADMIN, cb="as:cancel")
    assert not [m for m in w.bot.sent if getattr(m, "chat_id", None) == STUDENT]
    await w.feed(STUDENT, text="/assign")
    assert "as:send:extremum" not in w.bot.buttons()


# --- студент: разминка → задачи ---------------------------------------------------------------

def warm_buttons(w):
    return [b for b in w.bot.buttons() if b and b.startswith("as:w:")]


async def pass_warmup(w, right=True):
    a = load_assignments(PATH, BANK)["extremum"]
    await w.feed(cb="as:go:extremum")
    for q_idx, q in enumerate(a.warmup):
        k = q.options.index(q.correct) if right else next(i for i, o in enumerate(q.options) if o != q.correct)
        assert f"as:w:extremum:{q_idx}:{k}" in warm_buttons(w)
        await w.feed(cb=f"as:w:extremum:{q_idx}:{k}")


async def test_warmup_then_first_task(w):                                    # noqa: F811
    await w.feed(cb="as:go:extremum")
    assert "1283" in w.bot.texts() and warm_buttons(w)
    await w.feed(cb="as:w:extremum:0:0")                                     # «Нет» — верно
    assert "1 + cos x" in w.bot.texts() and "1425" in w.bot.texts()          # пояснение и сразу следующий вопрос
    st = await w.db.get_student_by_tg(STUDENT)
    p = await w.db.assignment_progress(st.id, "extremum")
    assert (p.warmup_idx, p.warmup_score) == (1, 1)


async def test_stale_warmup_button(w):                                       # noqa: F811
    await w.feed(cb="as:go:extremum")
    await w.feed(cb="as:w:extremum:0:0")
    await w.feed(cb="as:w:extremum:0:1")                                     # старая кнопка того же вопроса
    st = await w.db.get_student_by_tg(STUDENT)
    p = await w.db.assignment_progress(st.id, "extremum")
    assert (p.warmup_idx, p.warmup_score) == (1, 1)


async def test_after_warmup_first_task_offered(w):                           # noqa: F811
    await pass_warmup(w)
    off = train.OFFERED[STUDENT]
    assert off.inst.template_id == "an_mono_frac_01" and off.assignment == ("extremum", "1270")
    assert "1/13" in w.bot.texts() and "1270" in w.bot.texts()
    assert {"path:steps", "path:direct", "as:skip:extremum:1270"} <= set(w.bot.buttons())


async def solve_offered_direct(w):
    """Решить предложенную задачу «Сразу ответ» эталонами."""
    await w.feed(cb="path:direct")
    a = train.ACTIVE[STUDENT]
    while not a.session.finished:
        c = a.session.inst.checkpoints[a.session.current().idx]
        await w.feed(text=c.expected or "нет")
        if "confirm" in w.bot.buttons():
            await w.feed(cb="confirm")


async def test_solve_shows_next_button_and_grades(w):                        # noqa: F811
    await pass_warmup(w)
    await solve_offered_direct(w)
    assert "as:go:extremum" in w.bot.buttons() and any(b.startswith("plot:") for b in w.bot.buttons())
    assert "next:" not in " ".join(b for b in w.bot.buttons() if b)          # не «следующая задача темы»
    res = await w.db.assignment_results("extremum")
    assert [(r.item, r.grade) for r in res] == [("1270", OK)]
    await w.feed(cb="as:go:extremum")
    assert train.OFFERED[STUDENT].assignment == ("extremum", "1272") and "2/13" in w.bot.texts()


async def test_skip_moves_to_end(w):                                         # noqa: F811
    await pass_warmup(w)
    await w.feed(cb="as:skip:extremum:1270")
    assert train.OFFERED[STUDENT].assignment == ("extremum", "1272")
    st = await w.db.get_student_by_tg(STUDENT)
    assert (await w.db.assignment_progress(st.id, "extremum")).order[-1] == "1270"


async def test_dropped_task_is_offered_again(w):                             # noqa: F811
    await pass_warmup(w)
    await w.feed(cb="path:steps")
    await w.feed(text="/stop")
    await w.feed(cb="as:go:extremum")
    assert train.OFFERED[STUDENT].assignment == ("extremum", "1270")


async def test_continues_after_restart(w):                                   # noqa: F811
    await pass_warmup(w)
    await solve_offered_direct(w)
    train.ACTIVE.clear(); train.OFFERED.clear()                              # рестарт бота: память пуста, БД цела
    await w.feed(cb="as:go:extremum")
    assert train.OFFERED[STUDENT].assignment == ("extremum", "1272")


async def finish_all_but_last(w, st):
    for item in ORDER[:-1]:
        sid = await w.db.start_session(st.id, 1, "train")
        await w.db.link_assignment_session(sid, st.id, "extremum", item)
        await w.db.grade_assignment_session(sid, HINTS if item in ("1431", "1436") else OK)


async def test_final_summary(w):                                             # noqa: F811
    st = await w.db.get_student_by_tg(STUDENT)
    await pass_warmup(w, right=False)
    await finish_all_but_last(w, st)
    await w.feed(cb="as:go:extremum")
    assert train.OFFERED[STUDENT].assignment == ("extremum", "1289в")       # доказательство — последнее
    await w.feed(cb="path:steps")
    a = train.ACTIVE[STUDENT]
    while not a.session.finished:
        p = a.session.current()
        c = a.session.inst.checkpoints[p.idx]
        await w.feed(cb=f"b:{p.options.index(c.correct[0])}")
    txt = w.bot.texts()
    assert "выполнено" in txt.lower() and "0/6" in txt                      # разминка
    assert "Экстремумы" in txt and "1431" in txt and "1436" in txt           # что повторить
    assert (await w.db.assignment_progress(st.id, "extremum")).finished_at
    await w.feed(cb="as:go:extremum")                                         # повторное нажатие — снова итог
    assert "выполнено" in w.bot.texts().lower() and STUDENT not in train.OFFERED


# --- /me и /export ----------------------------------------------------------------------------

async def test_me_shows_assignment(w):                                       # noqa: F811
    await w.feed(text="/me")
    assert "as:go:extremum" not in w.bot.buttons()                           # не начинал — не мешаем
    await pass_warmup(w)
    await w.feed(text="/me")
    assert "Монотонность и экстремумы" in w.bot.texts() and "0/13" in w.bot.texts()
    assert "as:go:extremum" in w.bot.buttons()


async def test_export_sheet(w):                                              # noqa: F811
    st = await w.db.get_student_by_tg(STUDENT)
    await w.db.start_assignment(st.id, "extremum", ORDER)
    await w.db.save_assignment(st.id, "extremum", warmup_idx=6, warmup_score=5)
    for item, g in (("1270", OK), ("1272", HINTS), ("1415", REVEALED)):
        sid = await w.db.start_session(st.id, 1, "train")
        await w.db.link_assignment_session(sid, st.id, "extremum", item)
        await w.db.grade_assignment_session(sid, g)
    await w.db.conn.execute("UPDATE assignment_sessions SET finished_at='2026-12-14T10:00:00+03:00' WHERE item='1415'")
    await w.db.conn.commit()
    data = await collect(w.db, BANK, assignments=load_assignments(PATH, BANK))
    wb = load_workbook(io.BytesIO(build_xlsx(data)))
    ws = wb["Задание"]
    header = [c.value for c in ws[1]]
    assert header[:3] == ["Студент", "Разминка", "Решено"] and header[3:] == [f"№ {n}" for n in ORDER]
    row = next(r for r in ws.iter_rows(values_only=True) if r[0] == "Иванов Иван")
    assert row[1] == "5/6" and row[2] == "3/13"
    assert row[3] == "✅" and row[4] == "🟡" and row[5].startswith("❌") and "⏰" in row[5] and not row[6]


# --- адресная выдача: /assign <id из /students> ------------------------------------------------

async def test_assign_to_one_student(w):                                     # noqa: F811
    other = 10
    await w.db.add_student("Петров Пётр", other)
    st = await w.db.get_student_by_tg(STUDENT)
    await w.feed(ADMIN, text=f"/assign {st.id}")
    assert "Иванов Иван" in w.bot.texts() and f"as:to:{st.id}:extremum" in w.bot.buttons()
    assert "as:send:extremum" not in w.bot.buttons()
    await w.feed(ADMIN, cb=f"as:to:{st.id}:extremum")
    got = {getattr(m, "chat_id", None) for m in w.bot.sent}
    assert STUDENT in got and other not in got and "Доставлено: 1" in w.bot.texts()


@pytest.mark.parametrize("args", ["999", "extremum 999", "nosuch", "nosuch 1"])
async def test_assign_bad_args(w, args):                                     # noqa: F811
    await w.feed(ADMIN, text=f"/assign {args}")
    assert not [b for b in w.bot.buttons() if b and b.startswith(("as:send", "as:to"))]
    assert "Формат" in w.bot.texts() or "Нет" in w.bot.texts()


async def test_assign_explicit_id_and_student(w):                            # noqa: F811
    st = await w.db.get_student_by_tg(STUDENT)
    await w.feed(ADMIN, text=f"/assign extremum {st.id}")
    assert f"as:to:{st.id}:extremum" in w.bot.buttons()


def test_intro_says_how_to_return():
    """Ушёл в /train или другую тему — вернуться к заданию можно через /me."""
    a = load_assignments(PATH, BANK)["extremum"]
    assert "/me" in a.intro and "Продолжить" in a.intro


def test_warmup_buttons_fit_phone():
    from tests.test_analysis_bank import MAX_BUTTON
    for q in load_assignments(PATH, BANK)["extremum"].warmup:
        assert all(len(o) <= MAX_BUTTON for o in q.options), [o for o in q.options if len(o) > MAX_BUTTON]
