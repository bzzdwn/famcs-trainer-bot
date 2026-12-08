"""Исследование функции, этап 2: сессия (кнопки по шагам, «Сразу ответ» — несколько вводов подряд), проверка ввода,
меню, шпаргалка, график после ответа."""
import pytest

from bot.config import Settings
from bot.export import CTYPE_RU
from bot.flow import DIRECT_VALUE_ATTEMPTS, TrainSession
from bot.handlers import train
from bot.render import PNG_MAGIC
from bot.topics import SECTION_NAMES, TOPIC_NAMES, sections
from core.checker import OK, PARSE_ERROR, WRONG, check_with_timeout
from core.hints import answer_hints
from core.plot import plot_instance
from tests.test_analysis_build import TPL, inst
from tests.test_train_formula import BANK, STUDENT, show, w  # noqa: F401


def check(kind, user, expected, var, domain, **kw):
    return check_with_timeout(kind, user, expected, var, domain, **kw)


def session(key="extr", direct=False, seed=0):
    i = inst(key, seed)
    return i, TrainSession(i, seed=1, check=check, direct=direct)


def cur(s, i):
    return i.checkpoints[s.current().idx]


def right(s, i):
    c, p = cur(s, i), s.current()
    want = c.labels[c.correct[0]] if c.type == "choice" else c.labels[c.expected]
    return p.options.index(want)


def step_right(s, i):
    """Верно ответить на текущий шаг: кнопкой или галочками («подозрительные точки»)."""
    if s.current().kind == "multi":
        c = cur(s, i)
        for k, o in enumerate(c.options):
            if o in c.correct:
                s.toggle(k)
        return s.submit()
    return s.answer_button(right(s, i))


def to_choice(s, i):
    """Пройти шаги до первого выбора из формул (после f′ и галочек)."""
    while not (s.current().kind == "buttons" and cur(s, i).type == "choice"):
        step_right(s, i)


# --- по шагам: только кнопки --------------------------------------------------------------

@pytest.mark.parametrize("key", ["mono", "extr", "segment", "sup", "sequence", "periodic"])
def test_steps_are_all_buttons_and_skip_direct_finals(key):
    i, s = session(key)
    n = 0
    while not s.finished:
        assert s.current().kind in ("buttons", "multi")                          # ввода по шагам нет
        assert step_right(s, i).verdict.status == OK
        n += 1
    steps = [c for c in i.checkpoints if not c.direct_only]
    assert n == len(steps)
    sm = s.summary()
    assert (sm.total, sm.first_try, sm.status) == (len(steps), len(steps), "solved")


def test_choice_options_are_formulas():
    i, s = session("extr")
    to_choice(s, i)                                                  # f′, точки → знаки f′
    p = s.current()
    c = cur(s, i)
    assert p.formulas and set(p.options) == {c.labels[o] for o in c.options}


def test_reveal_of_choice_shows_formula_not_key():
    i, s = session("extr")
    to_choice(s, i)
    c = cur(s, i)
    out = s.reveal()
    assert out.answer == c.labels[c.correct[0]]


def test_wrong_button_three_times_reveals():
    i, s = session("mono")
    to_choice(s, i)
    at = s.current().idx
    wrong = next(k for k in range(4) if k != right(s, i))
    outs = [s.answer_button(wrong) for _ in range(3)]
    assert outs[-1].forced_reveal and s.current().idx == at + 1


# --- «Сразу ответ»: вводы подряд --------------------------------------------------------------

def test_direct_two_inputs_in_a_row():
    i, s = session("extr", direct=True)
    p = s.current()
    assert p.kind == "input" and p.cp_type == "points" and cur(s, i).role == "max"
    assert s.answer_text("нет").verdict.status == OK                  # у x∛(x−1) максимумов нет
    assert not s.finished and cur(s, i).role == "min"
    assert s.answer_text("3/4").verdict.status == OK and s.finished
    sm = s.summary()
    assert (sm.total, sm.first_try, sm.status) == (2, 2, "solved")


def test_direct_attempts_then_next_final():
    i, s = session("extr", direct=True)
    outs = [s.answer_text("1") for _ in range(DIRECT_VALUE_ATTEMPTS)]
    assert outs[-1].forced_reveal and cur(s, i).role == "min" and not s.finished


def test_direct_parse_error_not_spent():
    i, s = session("mono", direct=True)
    out = s.answer_text("(-1, 1)")
    assert out.verdict.status == PARSE_ERROR and not out.spent and cur(s, i).role == "inc"


def test_direct_intervals_and_values():
    i, s = session("mono", direct=True)
    assert s.answer_text("(-1; 1)").verdict.status == OK
    assert s.answer_text("(-oo; -1), (1; +oo)").verdict.status == OK and s.finished
    i, s = session("segment", direct=True)
    assert s.answer_text("2").verdict.status == OK
    assert s.answer_text("10001/100").verdict.status == OK and s.finished


def test_switch_to_steps_from_direct():
    i, s = session("extr", direct=True)
    s.answer_text("1")
    s.switch_to_steps()
    assert s.current().kind == "buttons" and cur(s, i).role == "deriv"


def test_preview_points_and_intervals():
    i, s = session("extr", direct=True)
    ok = s.preview("1/3; 1")
    assert ok.ok and "frac" in ok.latex
    assert not s.preview("1;;").ok
    i, s = session("mono", direct=True)
    assert s.preview("(-oo; -1), (1; +oo)").ok and not s.preview("(-1, 1)").ok


def test_direct_hints_exist():
    i = inst("extr")
    assert answer_hints(i, direct=True) and answer_hints(i, direct=False)


# --- проверка ввода в боте (тот же check_with_timeout) ------------------------------------------

def test_check_kinds():
    assert check("points", "1; 1/3", "1/3; 1", "x", (-3, 3)).status == OK
    assert check("points", "нет", "", "x", (-3, 3)).status == OK
    assert check("points", "1", "", "x", (-3, 3)).status == WRONG
    assert check("intervals", "(1; +oo), (-oo; -1)", "(-oo; -1), (1; oo)", "x", (-3, 3)).status == OK
    assert check("intervals", "нет", "", "x", (-3, 3)).status == OK


# --- меню и экспорт ---------------------------------------------------------------------------

def test_section_and_topics():
    assert SECTION_NAMES["analysis"] == "Исследование функции"
    assert TOPIC_NAMES["analysis.mono"] == "Монотонность"
    assert TOPIC_NAMES["analysis.extr"] == "Экстремумы"
    assert TOPIC_NAMES["analysis.global"] == "Наибольшее и наименьшее"
    assert list(SECTION_NAMES)[-1] == "analysis"
    assert "analysis" in sections({**BANK, **{t.id: t for t in TPL.values()}})


def test_export_names_new_steps():
    for role in ("deriv", "crit", "signs", "mono", "classify", "values", "extrema", "ends", "bounds",
                 "aux", "compare", "answer", "inc", "dec", "max", "min", "inf", "sup", "points", "intervals"):
        assert role in CTYPE_RU


# --- бот: условие, шпаргалка, график -----------------------------------------------------------

AN = {t.id: t for t in TPL.values()}


async def an_task(w, key="extr", direct=False):                               # noqa: F811
    i = inst(key)
    st = await w.db.get_student_by_tg(STUDENT)
    iid = await w.db.save_instance(i, "analysis.extr", "A")
    s = TrainSession(i, seed=1, check=check, direct=direct)
    a = train.Active(s, await w.db.start_session(st.id, iid, s.mode), "analysis.extr", "A")
    train.ACTIVE[STUDENT] = a
    w.bank = {**BANK, **AN}
    return a


def web_urls(w):
    return [b.web_app.url for m in w.bot.sent
            for row in getattr(getattr(m, "reply_markup", None), "inline_keyboard", None) or [] for b in row if b.web_app]


async def test_offer_shows_task_text_and_cheatsheet(w):                       # noqa: F811
    w.bank = {**BANK, **AN}
    await w.feed(cb="l:analysis.extr:A")
    assert "Найди" in w.bot.texts()
    assert Settings.extremum_url in web_urls(w)


async def test_cheatsheet_button_on_steps(w):                                 # noqa: F811
    a = await an_task(w)
    await show(w, a)
    assert Settings.extremum_url in web_urls(w)


async def test_no_cheatsheet_for_limits(w):                                   # noqa: F811
    from tests.test_limit_dialog import task
    a = await task(w)
    await show(w, a)
    assert Settings.extremum_url not in web_urls(w)


async def test_plot_button_after_finish(w):                                   # noqa: F811
    a = await an_task(w, "segment", direct=True)
    s = a.session
    s.answer_text("2")
    w.bot.sent.clear()
    await w.feed(text="10001/100")
    await w.feed(cb="confirm")                                                # подтверждение превью
    plot = [b for b in w.bot.buttons() if b and b.startswith("plot:")]
    assert plot
    await w.feed(cb=plot[0])
    photos = [m for m in w.bot.sent if type(m).__name__ == "SendPhoto"]
    assert photos


async def test_plot_unknown_session_does_not_crash(w):                        # noqa: F811
    await w.feed(cb="plot:999999")
    assert w.bot.sent                                                         # ответили, а не упали


async def test_no_plot_button_for_limits(w):                                  # noqa: F811
    from tests.test_limit_dialog import task
    from tests.test_limit_flow import to_value
    a = await task(w, "1354")
    to_value(a.session, a.session.inst)
    await w.feed(text=a.session.inst.checkpoints[-1].expected)
    await w.feed(cb="confirm")
    assert not [b for b in w.bot.buttons() if b and b.startswith("plot:")]


# --- картинка графика ------------------------------------------------------------------------

@pytest.mark.parametrize("key", ["mono", "extr", "segment", "sup", "sequence", "periodic", "param"])
def test_plot_png(key):
    png = plot_instance(TPL[key], inst(key).params)
    assert png[:8] == PNG_MAGIC


def test_plot_handles_asymptote():
    """x + 1/x: около нуля не рисуем вертикальную линию через разрыв и не сплющиваем график."""
    from tests.test_analysis import raw
    from core.templates import parse_template
    t = parse_template(raw("mono", "x + 1/x", ["-oo", "oo"], {"inc": ["(-oo; -1)", "(1; oo)"],
                                                             "dec": ["(-1; 0)", "(0; 1)"]}, 1432))
    assert plot_instance(t, {})[:8] == PNG_MAGIC


async def test_level_c_steps_stay_buttons(w):                                 # noqa: F811
    """Уровень C у исследования: f′ — тоже кнопки (ввод только в «Сразу ответ»)."""
    from core.templates import parse_template
    from tests.test_analysis import GOOD
    t = parse_template({**GOOD["sup"], "id": "an_sup_c", "topic": "analysis.global", "difficulty": "C"})
    w.bank = {**BANK, t.id: t}
    await w.feed(cb="l:analysis.global:C")
    await w.feed(cb="path:steps")
    a = train.ACTIVE[STUDENT]
    assert a.session.current().kind == "buttons"


async def test_proof_offer_has_no_direct(w):                                  # noqa: F811
    from core.templates import parse_template
    from tests.test_analysis_build import PROOF
    t = parse_template(PROOF)
    w.bank = {**BANK, t.id: t}
    await w.feed(cb="l:analysis.mono:C")
    assert "path:steps" in w.bot.buttons() and "path:direct" not in w.bot.buttons()


def test_plot_proof():
    from core.templates import parse_template
    from tests.test_analysis_build import PROOF
    assert plot_instance(parse_template(PROOF), {})[:8] == PNG_MAGIC


def test_plot_proof_curves():
    """У доказательства можно задать кривые неравенства — рисуем их, а не g(x)."""
    from core.templates import parse_template
    from tests.test_analysis_build import PROOF
    r = {**PROOF, "analysis": {**PROOF["analysis"], "curves": ["x - x**3/6", "sin(x)", "x"]}}
    t = parse_template(r)
    assert t.analysis.curves == ("x - x**3/6", "sin(x)", "x")
    assert plot_instance(t, {})[:8] == PNG_MAGIC


@pytest.mark.parametrize("key", ["mono", "extr", "segment", "sup", "sequence"])
def test_preview_analysis(key):
    """/preview: у шагов-кнопок — формулы вариантов, у «Сразу ответ» — точки / промежутки списком."""
    from bot.preview import preview_items, preview_lines
    from bot.render import render_lines
    it = preview_items(TPL[key], 1)[0]
    assert all("s0" not in st.correct for st in it.steps)
    assert render_lines(preview_lines(it)).startswith(PNG_MAGIC)


def test_reveal_empty_points():
    """У x∛(x−1) максимумов нет: «Показать ответ» — ∅, а не ошибка."""
    i, s = session("extr", direct=True)
    assert cur(s, i).role == "max" and cur(s, i).expected == ""
    out = s.reveal()
    assert out.answer == r"\varnothing"


# --- над вариантами подписано, что нарисовано: f′ или f ------------------------------------------

F_PRIME_ROLES = {"crit", "signs", "mono", "classify"}
F_ROLES = {"ends", "bounds", "values", "extrema"}


@pytest.mark.parametrize("key", ["mono", "extr", "segment", "sup", "periodic"])
def test_context_is_labelled(key):
    """1452: над «пределами на концах» была f′ без подписи — студент считал пределы f′ (оба 0)."""
    i, s = session(key)
    while not s.finished:
        c, p = cur(s, i), s.current()
        if c.role in F_PRIME_ROLES:
            assert p.context and p.context.startswith("f'(x)="), (c.role, p.context)
        if c.role in F_ROLES:
            assert p.context and p.context.startswith("f(x)="), (c.role, p.context)
        step_right(s, i)


def test_sup_ends_context_is_f_itself():
    i, s = session("sup")
    while cur(s, i).role != "ends":
        step_right(s, i)
    ctx = s.current().context
    assert ctx.startswith("f(x)=") and "x^{4}" in ctx and "x^{8}" not in ctx       # сама f, а не f′
