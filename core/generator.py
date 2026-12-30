"""Генерация экземпляров задач из шаблонов: параметры → подстановка → самопроверка → дистракторы."""
import random
import re
from dataclasses import dataclass

import sympy as sp

from core.checker import OK, Cmp, check_expr, check_value, numeric_compare
from core.latex import integral_latex, polish
from core.parser import parse_trusted, parse_vars
from core.templates import DEFAULT_DOMAIN, Template

MAX_TRIES = 100
N_DISTRACTORS = 3


class GenerationError(RuntimeError):
    """Не удалось сгенерировать экземпляр: constraints невыполнимы или шаблон не прошёл самопроверку."""


@dataclass(frozen=True)
class CheckpointInstance:
    type: str
    prompt: str
    hint: str | None
    var: str
    domain: tuple[float, float]
    options: tuple[str, ...] = ()
    correct: tuple[str, ...] = ()
    expected: str | None = None        # с подставленными параметрами
    reference: str | None = None
    distractors: tuple[str, ...] = ()  # ровно N_DISTRACTORS для expr / transformed_integrand
    skippable: bool = False
    substitution: str | None = None    # transformed_integrand: чему равна новая переменная (для подсказок)
    role: str | None = None            # предел: type | reduce | lhopital | value
    alternatives: tuple[str, ...] = () # reduce: верно, но длиннее
    labels: dict[str, str] | None = None  # вариант → LaTeX, если показывать надо дробью, а не как её сворачивает sympy
    notes: dict[str, str] | None = None   # предел: неверный вариант → пояснение, почему он неверен
    extra_hints: tuple = ()            # предел: следующие уровни подсказки после hint, каждый — (текст, LaTeX)
    dead: tuple[str, ...] = ()         # reduce: верно, но неопределённость не исчезнет
    traps: dict[str, str] | None = None   # value: типичное неверное значение → диагноз
    tol: float | None = None           # value: абсолютный допуск для приближённых вычислений
    direct_only: bool = False          # только в «Сразу ответ» (исследование функции: по шагам — кнопки)
    context: str | None = None         # LaTeX над вариантами с подписью (f′(x) = … / f(x) = …); None — по предыдущему шагу
    id: str | None = None              # DAG: имя шага для переходов next / branches
    next: str | None = None            # DAG: следующий шаг по умолчанию
    branches: dict[str, str] | None = None  # DAG: вариант choice → имя следующего шага
    jev: dict | None = None  # choice: свободный ввод приёма через Jev API (fallback → кнопки)


@dataclass(frozen=True)
class Instance:
    template_id: str
    params: dict[str, int]
    integrand: str
    statement_latex: str               # для предела integrand — функция под знаком предела
    checkpoints: tuple[CheckpointInstance, ...]
    steps: bool = True                 # False — только «Сразу ответ»
    limit_hints: tuple | None = None   # предел: (подсказки финала «По шагам», «Сразу ответ»), каждая — (текст, LaTeX)
    task_text: str | None = None       # исследование функции: что найти («Найди точки экстремума»)
    direct: bool = True                # False — только «По шагам» (доказательство: вводить нечего)


# --- вычисление формул шаблона ------------------------------------------------

def _ev(src: str, params: dict[str, int], var: str | None = None, real: bool = False) -> sp.Expr:
    """Формула шаблона с подставленными числами. Функции sympy (cancel, expand) вычисляются уже на числах.
    Integral(…) берётся тоже на числах (doit), а ln u в результате заменяется на ln|u|."""
    loc = {k: sp.Integer(v) for k, v in params.items()}
    vnames = parse_vars(var) if var else ()
    for v in vnames:
        loc[v] = sp.Symbol(v, real=True) if real else sp.Symbol(v)
    e = sp.sympify(src, locals=loc)
    if isinstance(e, sp.Basic) and e.has(sp.Integral):
        # интегрируем при вещественном x: иначе ln|eˣ| → re(x); потом возвращаем исходный символ
        swap = {loc[v]: sp.Symbol(v, real=True) for v in vnames} if vnames and not real else {}
        e = e.xreplace(swap).doit().replace(
            lambda z: isinstance(z, sp.log) and not isinstance(z.args[0], sp.Abs),
            lambda z: sp.log(sp.Abs(z.args[0])))
        e = e.xreplace({v: k for k, v in swap.items()})
    return e


def _domain(dom: tuple, params: dict[str, int]) -> tuple[float, float]:
    lo, hi = (float(e) if isinstance(e, float) else float(_ev(e, params)) for e in dom)
    return lo, hi


def _main_domain(tpl: Template, params) -> tuple[float, float]:
    """Domain по переменной шаблона: из точки antiderivative, иначе по умолчанию."""
    for cp in tpl.checkpoints:
        if cp.type == "antiderivative":
            return _domain(cp.domain, params)
    return DEFAULT_DOMAIN


# --- параметры --------------------------------------------------------------

def _constraints_ok(tpl: Template, params: dict[str, int]) -> bool:
    for c in tpl.constraints:
        try:
            if not bool(_ev(c, params)):
                return False
        except TypeError:
            raise GenerationError(f"{tpl.id}: constraint «{c}» не вычисляется в bool при {params}") from None
    return True


def sample_params(tpl: Template, rng: random.Random) -> dict[str, int]:
    """Случайные параметры, удовлетворяющие constraints. После MAX_TRIES → GenerationError."""
    for _ in range(MAX_TRIES):
        params = {name: int(rng.choice(spec.candidates())) for name, spec in tpl.params.items()}
        if _constraints_ok(tpl, params):
            return params
    raise GenerationError(f"{tpl.id}: constraints не выполнились за {MAX_TRIES} попыток")


# --- самопроверка -----------------------------------------------------------

def _expect_equal(a, b, var, domain, tpl, params, what):
    res = numeric_compare(a, b, var, domain)
    if res is not Cmp.EQUAL:
        raise GenerationError(f"{tpl.id} {params}: {what} — {res.value}")


def self_check(tpl: Template, params: dict[str, int]) -> None:
    """reference' == integrand; h(g(x))·g'(x) == integrand; expected == same_as (integrand или формула).
    Нарушение → GenerationError с описанием. Предел — core.limit_build."""
    if tpl.limit:
        from core.limit_build import self_check_limit
        self_check_limit(tpl, params)
        return
    if tpl.analysis:
        from core.analysis_build import self_check_analysis
        self_check_analysis(tpl, params)
        return
    if not tpl.integrand:
        for i, cp in enumerate(tpl.checkpoints):
            dom = _domain(cp.domain, params)
            if not dom[0] < dom[1]:
                raise GenerationError(f"{tpl.id} {params}: пустой domain {dom}")
            if cp.type == "value":
                _ev(cp.expected, params)
            elif cp.type == "expr":
                v = cp.var or tpl.var
                e = _ev(cp.expected, params, v, real=True)
                if cp.same_as:
                    target = _ev(cp.same_as, params, v, real=True)
                    _expect_equal(e, target, v, dom, tpl, params, f"точка {i}: expected ≠ same_as")
        return
    x = tpl.var
    xs = sp.Symbol(x, real=True)
    f = _ev(tpl.integrand, params, x, real=True)
    dom = _main_domain(tpl, params)
    if not dom[0] < dom[1]:
        raise GenerationError(f"{tpl.id} {params}: пустой domain {dom}")
    for i, cp in enumerate(tpl.checkpoints):
        if cp.type == "antiderivative":
            F = _ev(cp.reference, params, x, real=True)
            _expect_equal(sp.diff(F, xs), f, x, _domain(cp.domain, params), tpl, params,
                          f"точка {i}: reference' ≠ integrand")
        elif cp.type == "transformed_integrand":
            g = _ev(cp.substitution, params, x, real=True)
            h = _ev(cp.expected, params, cp.var, real=True)
            back = h.subs(sp.Symbol(cp.var, real=True), g) * sp.diff(g, xs)
            _expect_equal(back, f, x, dom, tpl, params, f"точка {i}: h(g(x))·g'(x) ≠ integrand")
        elif cp.type == "expr" and cp.same_as:
            v = cp.var or x
            e = _ev(cp.expected, params, v, real=True)
            target = f if cp.same_as == "integrand" else _ev(cp.same_as, params, v, real=True)
            _expect_equal(e, target, v, dom, tpl, params, f"точка {i}: expected ≠ same_as")


# --- дистракторы ------------------------------------------------------------

def check_example(tpl: Template, ex) -> None:
    """Номер из книги: шаблон при ex.params проходит самопроверку, а ответ книги — первообразная integrand.
    Расхождение → GenerationError (значит, опечатка в шаблоне или в переносе ответа)."""
    self_check(tpl, ex.params)
    if tpl.limit:
        from core.limit_build import check_limit_example
        check_limit_example(tpl, ex)
        return
    if tpl.analysis:
        from core.analysis_build import check_analysis_example
        check_analysis_example(tpl, ex)
        return
    if not tpl.integrand:
        inst = build(tpl, ex.params)
        cp = inst.checkpoints[-1]
        if cp.type == "choice":
            if ex.answer not in cp.correct:
                raise GenerationError(f"{tpl.id} № {ex.number}: ответ книги «{ex.answer}» не в correct {cp.correct}")
        elif cp.type == "value":
            v = check_value(ex.answer, cp.expected, tol=cp.tol)
            if v.status != OK:
                raise GenerationError(f"{tpl.id} № {ex.number}: ответ книги «{ex.answer}» ≠ «{cp.expected}» ({v.status})")
        elif cp.type == "expr":
            v = check_expr(ex.answer, cp.expected, var=cp.var, domain=cp.domain)
            if v.status != OK:
                raise GenerationError(f"{tpl.id} № {ex.number}: ответ книги «{ex.answer}» ≠ «{cp.expected}» ({v.status})")
        elif cp.type in ("points", "intervals"):
            from core.checker import _CHECKS
            v = _CHECKS[cp.type](ex.answer, cp.expected, cp.var, cp.domain)
            if v.status != OK:
                raise GenerationError(f"{tpl.id} № {ex.number}: ответ книги «{ex.answer}» ≠ «{cp.expected}» ({v.status})")
        return
    x = tpl.var
    xs = sp.Symbol(x, real=True)
    f = _ev(tpl.integrand, ex.params, x, real=True)
    F = sp.sympify(ex.answer, locals={x: xs})
    res = numeric_compare(sp.diff(F, xs), f, x, _main_domain(tpl, ex.params))
    if res is not Cmp.EQUAL:
        raise GenerationError(f"{tpl.id} № {ex.number}: ответ книги не первообразная integrand ({res.value})")


def make_distractors(expected: str, var: str, domain: tuple[float, float],
                     manual: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Сначала ручные, потом −e, 2e, e/2; эквивалентные эталону или друг другу отбрасываются.
    Возвращает N_DISTRACTORS штук или GenerationError."""
    e = parse_trusted(expected, var)
    candidates = [parse_trusted(m, var) for m in manual] + [-e, 2 * e, e / 2]
    chosen: list[sp.Expr] = []
    for c in candidates:
        if numeric_compare(c, e, var, domain) in (Cmp.EQUAL, Cmp.INSUFFICIENT):
            continue
        if any(numeric_compare(c, d, var, domain) is Cmp.EQUAL for d in chosen):
            continue
        chosen.append(c)
        if len(chosen) == N_DISTRACTORS:
            return tuple(str(d) for d in chosen)
    raise GenerationError(f"не набралось {N_DISTRACTORS} различимых дистракторов для «{expected}»")


# --- сборка -----------------------------------------------------------------

def _fill(statement: str, params: dict[str, int]) -> str:
    """{{p}} → значение параметра (для ручного LaTeX условия, как в задачнике)."""
    return re.sub(r"\{\{(\w+)\}\}", lambda m: str(params[m.group(1)]), statement)


def build(tpl: Template, params: dict[str, int]) -> Instance:
    """Детерминированная сборка экземпляра по параметрам (для восстановления из БД)."""
    if tpl.limit:
        from core.limit_build import build_limit
        return build_limit(tpl, params)
    if tpl.analysis:
        from core.analysis_build import build_analysis
        return build_analysis(tpl, params)
    x = tpl.var
    f = _ev(tpl.integrand, params, x) if tpl.integrand else None
    is_generic = not tpl.integrand
    cps = []
    for cp in tpl.checkpoints:
        var = cp.var or x
        dom = _domain(cp.domain, params)
        if cp.type == "value":
            expected = str(_ev(cp.expected, params))
        elif cp.type in ("points", "intervals"):
            expected = _fill(cp.expected, params)
        else:
            expected = str(_ev(cp.expected, params, var)) if cp.expected else None
        distractors = ()
        need_distractors = cp.type == "transformed_integrand" or (
            cp.type == "expr" and not cp.input_only and not (is_generic and len(tpl.checkpoints) == 1)
        )
        if need_distractors:
            manual = tuple(str(_ev(d, params, var)) for d in cp.distractors)
            try:
                distractors = make_distractors(expected, var, dom, manual)
            except GenerationError as exc:
                raise GenerationError(f"{tpl.id} {params}: {exc}") from None
        traps = {str(_ev(k, params)): v for k, v in cp.traps.items()} if cp.traps else None
        context = polish(_fill(cp.context, params)) if cp.context else None
        labels = None
        if cp.labels:
            if cp.type in ("expr", "transformed_integrand"):
                labels = {str(_ev(k, params, var)): polish(_fill(v, params)) for k, v in cp.labels.items()}
            else:
                labels = {k: polish(_fill(v, params)) for k, v in cp.labels.items()}
        cps.append(CheckpointInstance(
            type=cp.type, prompt=cp.prompt, hint=cp.hint, var=var, domain=dom,
            options=cp.options, correct=cp.correct, expected=expected,
            reference=str(_ev(cp.reference, params, x)) if cp.reference else None,
            distractors=distractors, skippable=cp.skippable,
            substitution=str(_ev(cp.substitution, params, x)) if cp.substitution else None,
            labels=labels, traps=traps, tol=cp.tol, context=context,
            id=cp.id, next=cp.next, branches=dict(cp.branches) if cp.branches else None,
            jev={
                k: ({bk: _fill(bv, params) for bk, bv in v.items()} if isinstance(v, dict) else _fill(v, params))
                for k, v in cp.jev.items()
            } if cp.jev else None,
        ))
    if is_generic:
        has_final = any(
            c.type in ("antiderivative", "value", "points", "intervals")
            or (c.type == "expr" and (c.input_only or len(tpl.checkpoints) == 1))
            for c in tpl.checkpoints
        )
        steps = tpl.steps if tpl.steps is not None else (len(tpl.checkpoints) > 1 or not has_final)
        direct = tpl.direct if tpl.direct is not None else has_final
        return Instance(
            template_id=tpl.id, params=dict(params), integrand="",
            statement_latex=polish(_fill(tpl.statement, params)),
            checkpoints=tuple(cps), steps=steps,
            task_text=_fill(tpl.task_text, params) if tpl.task_text else None, direct=direct,
        )
    return Instance(
        template_id=tpl.id, params=dict(params), integrand=str(f),
        statement_latex=polish(_fill(tpl.statement, params)) if tpl.statement else integral_latex(f, x),
        checkpoints=tuple(cps),
    )


def generate(tpl: Template, seed: int) -> Instance:
    """sample_params → self_check → build."""
    params = sample_params(tpl, random.Random(seed))
    self_check(tpl, params)
    return build(tpl, params)
