"""Шаг «подозрительные точки» — галочки: у каждой точки-кандидата своя кнопка ☐/☑, «✔ Ответить» проверяет набор
целиком. Угадать комбинацию из 2⁶ труднее, чем один из 4 вариантов."""
import re

import sympy as sp
import pytest

from bot.export import CTYPE_RU
from bot.flow import MAX_ATTEMPTS, TrainSession
from bot.handlers import train
from bot.preview import preview_items
from core.analysis import _num
from core.checker import OK, PARSE_ERROR, WRONG
from core.generator import generate
from core.templates import parse_template
from tests.test_analysis import GOOD, raw
from tests.test_analysis_bot import AN, check
from tests.test_analysis_build import TPL, inst
from tests.test_train_formula import BANK, STUDENT, show, w  # noqa: F401

MAX_BUTTON = 30


def crit(i):
    return next(c for c in i.checkpoints if c.role == "crit")


def parse_label(label):
    """«x = (17 − √13)/6», «x = 2π/3» → число (для проверки порядка)."""
    e = label.split("=")[-1].replace("−", "-")
    e = re.sub(r"√(\d+)", r"sqrt(\1)", e).replace("√", "sqrt")
    e = re.sub(r"(\d)π", r"\1*pi", e).replace("π", "pi")
    return sp.sympify(e)


def pts(c, keys):
    return {c.labels[k] for k in keys}


# --- генератор --------------------------------------------------------------------------------

@pytest.mark.parametrize("key", sorted(GOOD))
def test_crit_is_multi(key):
    if TPL[key].analysis.task == "sequence":
        pytest.skip("у последовательности свой шаг crit — тоже галочки, но проверяем отдельно")
    c = crit(inst(key))
    assert c.type == "multi" and c.correct and set(c.correct) <= set(c.options)
    assert 4 <= len(c.options) <= 6 and len(c.options) - len(c.correct) >= 2       # минимум две ловушки
    assert set(c.labels) == set(c.options) and all(len(c.labels[o]) <= MAX_BUTTON for o in c.options)
    xs = [_num(parse_label(c.labels[k])) for k in c.options]
    assert xs == sorted(xs)                                                        # по возрастанию
    assert c.hint


def test_labels_are_plain_text():
    """Подписи — текст для кнопок, а не LaTeX: «x = (17 − √13)/6»."""
    t = parse_template(raw("extr", "x*(x - 1)**2*(x - 2)**3", ["-oo", "oo"],
                           {"max": ["1"], "min": ["(5 - sqrt(13))/6", "(5 + sqrt(13))/6"]}, 1431))
    c = crit(generate(t, 0))
    labels = [c.labels[o] for o in c.options]
    assert all(l.startswith("x = ") and "\\" not in l and "sqrt" not in l for l in labels)
    assert any("√13" in l for l in labels)
    assert {"x = 1", "x = 2"} <= pts(c, c.correct)                                 # 2 — тоже подозрительная


def test_traps_present():
    assert "x = 1" in pts(crit(inst("extr")), crit(inst("extr")).correct)         # x∛(x−1): f′ нет в x = 1 — верная
    c = crit(inst("segment"))                                                      # x + 1/x на [1/100; 100]
    assert "x = −1" in pts(c, set(c.options) - set(c.correct))                    # стационарная вне отрезка — ловушка
    t = parse_template(raw("mono", "x + 1/x", ["-oo", "oo"], {"inc": ["(-oo; -1)", "(1; oo)"],
                                                             "dec": ["(-1; 0)", "(0; 1)"]}, 1432))
    c = crit(generate(t, 0))
    assert "x = 0" in pts(c, set(c.options) - set(c.correct))                     # точка разрыва — не подозрительная


def test_periodic_window_kept():
    c = crit(inst("periodic"))
    assert "[0; 2π)" in c.prompt


# --- сессия -----------------------------------------------------------------------------------

def to_crit(key="extr", seed=0):
    i = inst(key, seed)
    s = TrainSession(i, seed=1, check=check)
    while i.checkpoints[s.current().idx].role != "crit":
        c, p = i.checkpoints[s.current().idx], s.current()
        want = c.labels[c.correct[0]] if c.type == "choice" else c.labels[c.expected]
        s.answer_button(p.options.index(want))
    return i, s


def idx_of(s, i, keys):
    c = i.checkpoints[s.current().idx]
    return {s.current().options.index(c.labels[k]) for k in keys}


def test_prompt_kind_and_toggle():
    i, s = to_crit()
    p = s.current()
    assert p.kind == "multi" and p.selected == () and len(p.options) >= 4
    s.toggle(0); s.toggle(2)
    assert s.current().selected == (0, 2)
    s.toggle(0)
    assert s.current().selected == (2,)                                           # повторное нажатие снимает


def test_submit_right_moves_on():
    i, s = to_crit()
    c = i.checkpoints[s.current().idx]
    for k in idx_of(s, i, c.correct):
        s.toggle(k)
    out = s.submit()
    assert out.verdict.status == OK and out.moved_on and s.current().kind != "multi"
    assert out.log["raw_input"] == "; ".join(c.labels[k] for k in c.options if k in c.correct)


def test_submit_wrong_keeps_selection_and_notes():
    i, s = to_crit()
    c = i.checkpoints[s.current().idx]
    wrong = idx_of(s, i, set(c.options) - set(c.correct))
    right = idx_of(s, i, c.correct)
    for k in right | {min(wrong)}:
        s.toggle(k)
    out = s.submit()
    assert out.verdict.status == WRONG and out.spent and "лишн" in out.verdict.note
    assert set(s.current().selected) == right | {min(wrong)}                      # галочки не сбрасываем
    s.toggle(min(wrong))
    s.toggle(min(right))
    out = s.submit()
    assert out.verdict.status == WRONG and "не все" in out.verdict.note


def test_empty_submit_not_spent():
    i, s = to_crit()
    out = s.submit()
    assert out.verdict.status == PARSE_ERROR and not out.spent


def test_three_wrong_reveal():
    i, s = to_crit()
    c = i.checkpoints[s.current().idx]
    s.toggle(min(idx_of(s, i, set(c.options) - set(c.correct))))
    outs = [s.submit() for _ in range(MAX_ATTEMPTS)]
    assert outs[-1].forced_reveal and outs[-1].answer == ", ".join(c.labels[k] for k in c.options if k in c.correct)


def test_toggle_only_on_multi():
    i = inst("extr")
    s = TrainSession(i, seed=1, check=check)
    with pytest.raises(ValueError):
        s.toggle(0)                                                               # первый шаг — f′, обычные кнопки


# --- бот --------------------------------------------------------------------------------------

async def at_crit(w):                                                             # noqa: F811
    i, s = to_crit()
    st = await w.db.get_student_by_tg(STUDENT)
    iid = await w.db.save_instance(i, "analysis.extr", "A")
    a = train.Active(s, await w.db.start_session(st.id, iid, s.mode), "analysis.extr", "A")
    train.ACTIVE[STUDENT] = a
    w.bank = {**BANK, **AN}
    return a


async def test_multi_keyboard(w):                                                 # noqa: F811
    a = await at_crit(w)
    await show(w, a)
    n = len(a.session.current().options)
    assert [f"m:{k}" for k in range(n)] + ["m:ok"] == [b for b in w.bot.buttons() if b and b.startswith("m:")]
    texts = [b.text for m in w.bot.sent for row in getattr(getattr(m, "reply_markup", None), "inline_keyboard", None) or []
             for b in row if b.callback_data and b.callback_data.startswith("m:") and b.callback_data != "m:ok"]
    assert all(t.startswith("☐ ") for t in texts)


async def test_multi_toggle_edits_same_message(w):                                # noqa: F811
    a = await at_crit(w)
    await w.feed(cb="m:0")
    edits = [m for m in w.bot.sent if type(m).__name__ == "EditMessageReplyMarkup"]
    assert edits and edits[0].reply_markup.inline_keyboard[0][0].text.startswith("☑ ")
    assert a.session.current().selected == (0,)
    assert not [m for m in w.bot.sent if type(m).__name__ == "SendMessage"]        # без нового сообщения


async def test_multi_submit_via_bot(w):                                           # noqa: F811
    a = await at_crit(w)
    i, s = a.session.inst, a.session
    c = i.checkpoints[s.current().idx]
    for k in idx_of(s, i, c.correct):
        await w.feed(cb=f"m:{k}")
    await w.feed(cb="m:ok")
    assert "Верно" in w.bot.texts() and s.current().kind != "multi"
    att = await w.attempts()
    assert att[-1][1] == "ok"


async def test_multi_stale_button(w):                                             # noqa: F811
    await w.feed(cb="m:0")                                                        # задачи нет — не падаем
    assert w.bot.sent


# --- выгрузка и /preview -------------------------------------------------------------------------

def test_export_and_preview():
    assert "multi" in CTYPE_RU
    it = preview_items(TPL["extr"], 1)[0]
    step = next(st for st in it.steps if "галоч" in st.title)
    assert "1" in step.correct and step.distractors


def test_preview_multi_renders():
    from bot.preview import preview_lines
    from bot.render import PNG_MAGIC, render_lines
    for key in ("extr", "sup", "periodic"):
        assert render_lines(preview_lines(preview_items(TPL[key], 1)[0])).startswith(PNG_MAGIC)


async def test_reveal_formula_choice_is_picture(w):                               # noqa: F811
    """«Показать ответ» у шага с вариантами-формулами — картинка, а не LaTeX-исходник текстом."""
    i, s = to_crit()
    c = i.checkpoints[s.current().idx]
    for k in idx_of(s, i, c.correct):
        s.toggle(k)
    s.submit()                                                                     # дальше — знаки f′ (формулы)
    st = await w.db.get_student_by_tg(STUDENT)
    iid = await w.db.save_instance(i, "analysis.extr", "A")
    train.ACTIVE[STUDENT] = train.Active(s, await w.db.start_session(st.id, iid, s.mode), "analysis.extr", "A")
    w.bank = {**BANK, **AN}
    await w.feed(cb="reveal")
    assert "\\" not in w.bot.texts().split("Ответ:")[-1][:200] if "Ответ:" in w.bot.texts() else True
    assert any(type(m).__name__ == "SendPhoto" and (m.caption or "").startswith("Ответ") for m in w.bot.sent)
