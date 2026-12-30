"""Шаблоны задач: загрузка YAML и валидация формата."""
import re
from dataclasses import dataclass, field
from pathlib import Path

import sympy as sp
import yaml

from core.parser import ALIASES, CONSTS, FUNCS, parse_vars

CHECKPOINT_TYPES = {"choice", "expr", "transformed_integrand", "antiderivative", "value", "points", "intervals"}
DIFFICULTIES = {"A", "B", "C"}
DEFAULT_DOMAIN = (-3.0, 3.0)

TOP_KEYS = {"id", "topic", "extra_topics", "topic_entry", "source", "difficulty", "var", "params", "constraints",
            "integrand", "statement", "checkpoints", "blitz_method", "method_alternatives", "examples",
            "limit", "ratio", "product", "diff", "power", "reduce", "reduce_other", "steps", "value", "group",
            "analysis", "task_text", "direct"}
TOP_REQUIRED = {"id", "topic", "difficulty", "var", "integrand", "checkpoints"}
GENERIC_REQUIRED = {"id", "topic", "difficulty", "var", "statement", "checkpoints"}
LIMIT_KINDS = ("ratio", "product", "diff", "power")
LIMIT_KEYS = {"limit", *LIMIT_KINDS, "reduce", "reduce_other", "value"}
LIMIT_REQUIRED = {"id", "topic", "difficulty", "var", "limit"}
ANALYSIS_TASKS = ("mono", "extr", "segment", "sup", "sequence", "proof")
ANALYSIS_REQUIRED = {"id", "topic", "difficulty", "var", "analysis"}
CP_KEYS = {"type", "prompt", "hint", "var", "options", "correct", "expected", "substitution",
           "same_as", "distractors", "skippable", "reference", "domain", "tol", "traps", "input_only",
           "id", "next", "branches", "context", "labels", "jev"}
CP_REQUIRED = {
    "choice": {"options", "correct"},
    "expr": {"expected"},
    "transformed_integrand": {"expected", "var", "substitution"},
    "antiderivative": {"reference"},
    "value": {"expected"},
    "points": {"expected"},
    "intervals": {"expected"},
}
CONSTRAINT_NAMES = {"gcd", "Abs", "Mod", "and", "or", "not"}

_NAME_RE = re.compile(r"^[a-z][a-z0-9]*$")
_CP_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_RESERVED = set(FUNCS) | set(CONSTS) | set(ALIASES) | {"cancel", "expand", "together", "I"}


class TemplateError(ValueError):
    """Ошибка в шаблоне. Сообщение содержит файл и id шаблона."""


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: str                         # int | choice
    lo: int | None = None             # для int: [lo, hi] включительно
    hi: int | None = None
    exclude: tuple = ()
    values: tuple = ()                # для choice

    def candidates(self) -> list[int]:
        if self.kind == "choice":
            return list(self.values)
        return [v for v in range(self.lo, self.hi + 1) if v not in self.exclude]


@dataclass(frozen=True)
class Checkpoint:
    type: str                          # choice | expr | transformed_integrand | antiderivative
    prompt: str = ""
    hint: str | None = None
    var: str | None = None             # переменная точки (t для transformed_integrand); None → var шаблона
    options: tuple[str, ...] = ()      # choice
    correct: tuple[str, ...] = ()      # choice
    expected: str | None = None        # expr, transformed_integrand
    substitution: str | None = None    # transformed_integrand: t = g(x), для самопроверки
    same_as: str | None = None         # expr: "integrand" или формула — expected обязан с ней совпасть
    distractors: tuple[str, ...] = ()  # ручные дистракторы
    skippable: bool = False
    reference: str | None = None       # antiderivative
    domain: tuple = DEFAULT_DOMAIN     # числа или строки-выражения от параметров
    tol: float | None = None           # value: абсолютный допуск для приближённых вычислений
    traps: dict[str, str] | None = None  # value: типичное неверное значение → диагноз
    input_only: bool = False           # expr: ввод текстом, без генерации кнопок-дистракторов
    id: str | None = None              # DAG: имя шага для переходов next / branches
    next: str | None = None            # DAG: следующий шаг по умолчанию (None → idx + 1)
    branches: dict[str, str] | None = None  # DAG: вариант choice → имя следующего шага
    context: str | None = None         # LaTeX промежуточного результата (картинка над вопросом)
    labels: dict[str, str] | None = None    # вариант → LaTeX (если надо показать без упрощения sympy)
    jev: dict | None = None  # choice: свободный текстовый ввод приёма через Jev API (fallback → кнопки)


@dataclass(frozen=True)
class Example:
    """Номер из задачника: при этих параметрах шаблон даёт ровно его; answer — ответ из книги (синтаксис sympy).
    У исследования функции answer — словарь: {max: [...], min: [...]}, {min: "2", max: "…"} и т. п."""
    number: str
    params: dict
    answer: str | dict


@dataclass(frozen=True)
class AnalysisSpec:
    """Исследование функции: шаги строит генератор (core.analysis_build); у proof — точки шаблона."""
    task: str                          # mono | extr | segment | sup | sequence | proof
    f: str
    on: tuple[str, str]                # промежуток; у периодической — окно, где спрашиваем точки
    period: str | None = None
    curves: tuple[str, ...] = ()       # proof: кривые неравенства для графика (x − x³/6, sin x, x)


@dataclass(frozen=True)
class LimitSpec:
    """Предел: kind и две части (u/v, u·v, u − v, u^v); точки задачи строит генератор (core.limit_build)."""
    to: str                            # точка: формула от параметров, "oo", "-oo"
    side: str                          # "+", "-", "both"
    kind: str                          # ratio | product | diff | power
    u: str
    v: str
    reduce: tuple[str, str] | None = None            # приведение автора (num, den); для power — дробь для ln y
    reduce_other: tuple[tuple[str, str], ...] = ()   # другие верные приведения: длиннее или тупиковые
    steps: bool = True                 # False — только «Сразу ответ»
    value: str | None = None           # ответ автора, если sympy не справляется


@dataclass(frozen=True)
class Template:
    id: str
    topic: str
    source: str
    difficulty: str
    var: str
    params: dict[str, ParamSpec]
    integrand: str
    checkpoints: tuple[Checkpoint, ...]
    constraints: tuple[str, ...] = ()
    statement: str | None = None       # LaTeX с {{параметрами}}; None → sympy.latex(Integral(integrand))
    blitz_method: str | None = None
    method_alternatives: tuple[str, ...] = ()   # тоже рабочие методы: «Сработает, но можно короче»
    examples: tuple[Example, ...] = ()           # сверка с задачником (tests/test_bank.py)
    file: str = field(default="", compare=False)
    limit: LimitSpec | None = None               # не None — задача на предел: integrand и checkpoints пустые
    group: str | None = None                     # близнецы (та же задача в другой обёртке) не идут подряд
    analysis: AnalysisSpec | None = None         # не None — исследование функции
    task_text: str | None = None                 # текст задания («Вычисли предел последовательности»)
    steps: bool | None = None                    # явный флаг режима «По шагам» (для общих шаблонов)
    direct: bool | None = None                   # явный флаг режима «Сразу ответ» (для общих шаблонов)
    extra_topics: tuple[str, ...] = ()           # доп. темы, в которых показывается этот же шаблон
    topic_entry: dict[str, str] = field(default_factory=dict)  # тема → id чекпоинта входа в «По шагам»


# --- валидация --------------------------------------------------------------

def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _parse_param(name: str, raw, fail) -> ParamSpec:
    if not _NAME_RE.match(name) or name in _RESERVED:
        fail(f"недопустимое имя параметра «{name}»")
    if not isinstance(raw, dict):
        fail(f"параметр {name}: ожидался словарь")
    keys = set(raw)
    if keys == {"choice"}:
        vals = raw["choice"]
        if not isinstance(vals, list) or not vals or not all(_is_int(v) for v in vals):
            fail(f"параметр {name}: choice — непустой список целых")
        return ParamSpec(name, "choice", values=tuple(vals))
    if "int" in keys and keys <= {"int", "exclude"}:
        rng, exclude = raw["int"], raw.get("exclude", [])
        if not (isinstance(rng, list) and len(rng) == 2 and all(_is_int(v) for v in rng)):
            fail(f"параметр {name}: int — [lo, hi] из целых")
        if rng[0] > rng[1]:
            fail(f"параметр {name}: lo > hi")
        if not isinstance(exclude, list) or not all(_is_int(v) for v in exclude):
            fail(f"параметр {name}: exclude — список целых")
        spec = ParamSpec(name, "int", lo=rng[0], hi=rng[1], exclude=tuple(exclude))
        if not spec.candidates():
            fail(f"параметр {name}: пустой диапазон")
        return spec
    fail(f"параметр {name}: неизвестный тип {sorted(keys)} (нужно int или choice)")


def _check_formula(src, allowed: set[str], what: str, fail) -> None:
    if not isinstance(src, str) or not src.strip():
        fail(f"{what}: ожидалась строка-формула")
    try:
        e = sp.sympify(src, locals={n: sp.Symbol(n) for n in allowed})
    except Exception as exc:
        fail(f"{what}: не разбирается «{src}» ({type(exc).__name__})")
    extra = {s.name for s in getattr(e, "free_symbols", set())} - allowed
    if extra:
        fail(f"{what}: неизвестные имена {sorted(extra)} в «{src}»")


def _parse_checkpoint(i: int, raw, tpl_var: str, params: set[str], fail) -> Checkpoint:
    where = f"точка {i}"
    if not isinstance(raw, dict):
        fail(f"{where}: ожидался словарь")
    ctype = raw.get("type")
    if ctype not in CHECKPOINT_TYPES:
        fail(f"{where}: неизвестный тип «{ctype}»")
    where = f"точка {i} ({ctype})"
    unknown = set(raw) - CP_KEYS
    if unknown:
        fail(f"{where}: неизвестные ключи {sorted(unknown)}")
    missing = CP_REQUIRED[ctype] - set(raw)
    if missing:
        fail(f"{where}: нет полей {sorted(missing)}")

    var = raw.get("var")
    if var is not None:
        vnames = parse_vars(var) if isinstance(var, str) else ()
        if not vnames or any(not _NAME_RE.match(v) or v in params for v in vnames):
            fail(f"{where}: недопустимая переменная «{var}»")
    cp_var = var or tpl_var
    cp_vnames = set(parse_vars(cp_var))
    formula_names = params | cp_vnames

    options = tuple(raw.get("options", ()))
    correct = tuple(raw.get("correct", ()))
    if ctype == "choice":
        if len(options) < 2 or not correct:
            fail(f"{where}: нужны ≥ 2 options и хотя бы один correct")
        if not set(correct) <= set(options):
            fail(f"{where}: correct {sorted(set(correct) - set(options))} нет в options")

    if ctype == "value":
        _check_formula(str(raw["expected"]), params, f"{where}.expected", fail)
    elif ctype in ("points", "intervals"):
        if not isinstance(raw["expected"], str):
            fail(f"{where}.expected: ожидалась строка")
    else:
        for key in ("expected", "reference"):
            if key in raw:
                _check_formula(raw[key], formula_names, f"{where}.{key}", fail)
    if "substitution" in raw:
        _check_formula(raw["substitution"], params | set(parse_vars(tpl_var)), f"{where}.substitution", fail)
    distractors = tuple(raw.get("distractors", ()))
    for d in distractors:
        _check_formula(d, formula_names, f"{where}.distractors", fail)

    tol = raw.get("tol")
    if tol is not None:
        if ctype != "value" or not isinstance(tol, (int, float)) or isinstance(tol, bool) or tol <= 0:
            fail(f"{where}: tol — положительное число, допустим только у value")
        tol = float(tol)

    traps = raw.get("traps")
    if traps is not None:
        if ctype != "value" or not isinstance(traps, dict):
            fail(f"{where}: traps — словарь {{значение: пояснение}}, допустим только у value")
        traps = {str(k): str(v) for k, v in traps.items()}
        for k in traps:
            _check_formula(k, params, f"{where}.traps", fail)

    same_as = raw.get("same_as")
    if same_as is not None:
        if ctype != "expr":
            fail(f"{where}: same_as допустим только у expr")
        if same_as != "integrand":
            _check_formula(same_as, formula_names, f"{where}.same_as", fail)

    domain = raw.get("domain", DEFAULT_DOMAIN)
    if not isinstance(domain, (list, tuple)) or len(domain) != 2:
        fail(f"{where}: domain — два конца [lo, hi]")
    dom = []
    for end in domain:
        if isinstance(end, (int, float)) and not isinstance(end, bool):
            dom.append(float(end))
        else:
            _check_formula(end, params, f"{where}.domain", fail)
            dom.append(end)

    cp_id = raw.get("id")
    if cp_id is not None and (not isinstance(cp_id, str) or not _CP_ID_RE.match(cp_id)):
        fail(f"{where}: недопустимый id «{cp_id}»")
    cp_next = raw.get("next")
    if cp_next is not None and (not isinstance(cp_next, str) or not _CP_ID_RE.match(cp_next)):
        fail(f"{where}: недопустимый next «{cp_next}»")
    branches = raw.get("branches")
    if branches is not None:
        if ctype != "choice" or not isinstance(branches, dict) or not branches:
            fail(f"{where}: branches — непустой словарь {{вариант: id_шага}}, допустим только у choice")
        branches = {str(k): str(v) for k, v in branches.items()}
        bad_keys = [k for k in branches if k not in correct]
        if bad_keys:
            fail(f"{where}: ключи branches {bad_keys} должны быть в correct")
        bad_vals = [v for v in branches.values() if not _CP_ID_RE.match(v)]
        if bad_vals:
            fail(f"{where}: недопустимые цели branches {bad_vals}")
    context = raw.get("context")
    if context is not None:
        if not isinstance(context, str) or not context.strip():
            fail(f"{where}: context — непустая строка LaTeX")
        unknown_ctx = set(re.findall(r"\{\{(\w+)\}\}", context)) - params
        if unknown_ctx:
            fail(f"{where}: context: неизвестные параметры {sorted(unknown_ctx)}")
    labels = raw.get("labels")
    if labels is not None:
        if not isinstance(labels, dict):
            fail(f"{where}: labels — словарь {{вариант: LaTeX}}")
        labels = {str(k): str(v) for k, v in labels.items()}
        for v in labels.values():
            unknown_lbl = set(re.findall(r"\{\{(\w+)\}\}", v)) - params
            if unknown_lbl:
                fail(f"{where}: labels: неизвестные параметры {sorted(unknown_lbl)}")

    jev = raw.get("jev")
    if jev is not None:
        if ctype != "choice" or not isinstance(jev, dict):
            fail(f"{where}: jev — словарь, допустим только у choice")
        jev_keys = {"reference", "branch_refs", "out_of_scope", "out_of_scope_reply"}
        extra_jev = set(jev) - jev_keys
        if extra_jev:
            fail(f"{where}: jev: неизвестные ключи {sorted(extra_jev)}")
        ref = jev.get("reference")
        branch_refs = jev.get("branch_refs")
        if ref is None and branch_refs is None:
            fail(f"{where}: jev: нужно указать reference или branch_refs")
        out_jev: dict = {}
        if ref is not None:
            if not isinstance(ref, str) or not ref.strip():
                fail(f"{where}: jev.reference — непустая строка")
            out_jev["reference"] = ref.strip()
        if branch_refs is not None:
            if not isinstance(branch_refs, dict) or not branch_refs:
                fail(f"{where}: jev.branch_refs — непустой словарь {{вариант: описание}}")
            if not branches:
                fail(f"{where}: jev.branch_refs допустим только вместе с branches")
            norm_br: dict[str, str] = {}
            for k, v in branch_refs.items():
                sk = str(k)
                if sk not in branches:
                    fail(f"{where}: jev.branch_refs: ключ «{sk}» отсутствует в branches")
                if not isinstance(v, str) or not v.strip():
                    fail(f"{where}: jev.branch_refs[«{sk}»] — непустая строка")
                unknown_bv = set(re.findall(r"\{\{(\w+)\}\}", v)) - params
                if unknown_bv:
                    fail(f"{where}: jev.branch_refs: неизвестные параметры {sorted(unknown_bv)}")
                norm_br[sk] = v.strip()
            out_jev["branch_refs"] = norm_br
        for k in ("out_of_scope", "out_of_scope_reply"):
            if k in jev:
                out_jev[k] = str(jev[k]).strip()
        for k, v in out_jev.items():
            if isinstance(v, str):
                unknown_jev = set(re.findall(r"\{\{(\w+)\}\}", v)) - params
                if unknown_jev:
                    fail(f"{where}: jev: неизвестные параметры {sorted(unknown_jev)}")
        jev = out_jev

    expected = str(raw["expected"]) if "expected" in raw else None
    return Checkpoint(
        type=ctype, prompt=str(raw.get("prompt", "")), hint=raw.get("hint"), var=var,
        options=options, correct=correct, expected=expected,
        substitution=raw.get("substitution"), same_as=same_as, distractors=distractors,
        skippable=bool(raw.get("skippable", False)), reference=raw.get("reference"),
        domain=tuple(dom), tol=tol, traps=traps, input_only=bool(raw.get("input_only", False)),
        id=cp_id, next=cp_next, branches=branches, context=context, labels=labels, jev=jev,
    )


def _parse_limit(raw: dict, var: str, params: set[str], fail) -> LimitSpec:
    lim = raw["limit"]
    if not isinstance(lim, dict) or set(lim) != {"to", "side"}:
        fail("limit: нужны ровно to и side")
    if lim["side"] not in ("+", "-", "both"):
        fail("limit.side — «+», «-» или both")
    _check_formula(lim["to"], params, "limit.to", fail)
    kinds = [k for k in LIMIT_KINDS if k in raw]
    if len(kinds) != 1:
        fail(f"предел: нужно ровно одно из {list(LIMIT_KINDS)}")
    kind = kinds[0]

    def pair(value, what: str) -> tuple[str, str]:
        if not isinstance(value, list) or len(value) != 2:
            fail(f"{what}: ожидались две формулы")
        for f in value:
            _check_formula(f, params | {var}, what, fail)
        return value[0], value[1]

    u, v = pair(raw[kind], kind)
    steps = raw.get("steps", True)
    if not isinstance(steps, bool):
        fail("steps — true или false")
    if kind == "ratio" and ("reduce" in raw or "reduce_other" in raw):
        fail("reduce для отношения не нужен")
    if kind != "ratio" and steps and "reduce" not in raw:
        fail(f"{kind}: нужно reduce (приведение к дроби) или steps: false")
    other = raw.get("reduce_other", [])
    if not isinstance(other, list):
        fail("reduce_other: ожидался список пар")
    value = raw.get("value")
    if value is not None:
        _check_formula(value, params, "value", fail)
    return LimitSpec(to=lim["to"], side=lim["side"], kind=kind, u=u, v=v,
                     reduce=pair(raw["reduce"], "reduce") if "reduce" in raw else None,
                     reduce_other=tuple(pair(o, "reduce_other") for o in other), steps=steps, value=value)


def _parse_analysis(raw: dict, var: str, params: set[str], fail) -> AnalysisSpec:
    a = raw["analysis"]
    if isinstance(a, dict) and True in a and "on" not in a:     # YAML 1.1: голое `on:` читается как True
        a = {("on" if k is True else k): v for k, v in a.items()}
    if not isinstance(a, dict) or not {"task", "f", "on"} <= set(a) or set(a) - {"task", "f", "on", "period", "curves"}:
        fail("analysis: нужны task, f, on (и необязательно period, curves)")
    task = a["task"]
    if task not in ANALYSIS_TASKS:
        fail(f"analysis.task — одно из {list(ANALYSIS_TASKS)}")
    _check_formula(a["f"], params | {var}, "analysis.f", fail)
    on = a["on"]
    if not isinstance(on, list) or len(on) != 2:
        fail("analysis.on — два конца [a, b]")
    on = tuple(str(e) for e in on)
    for e in on:
        _check_formula(e, params, "analysis.on", fail)
    lo, hi = (sp.sympify(e) for e in on)
    if not (lo.free_symbols or hi.free_symbols) and not bool(lo < hi):
        fail("analysis.on: левый конец должен быть меньше правого")
    if task == "segment" and any(e.has(sp.oo, -sp.oo, sp.zoo) for e in (lo, hi)):
        fail("analysis.on: у отрезка оба конца конечны")
    period = a.get("period")
    if period is not None:
        period = str(period)
        _check_formula(period, params, "analysis.period", fail)
    curves = a.get("curves", [])
    if curves and task != "proof":
        fail("analysis.curves — только у proof")
    if not isinstance(curves, list) or any(not isinstance(c, str) for c in curves):
        fail("analysis.curves — список формул")
    for c in curves:
        _check_formula(c, params | {var}, "analysis.curves", fail)
    return AnalysisSpec(task=task, f=str(a["f"]), on=on, period=period, curves=tuple(curves))


def parse_template(raw: dict, source: str = "<dict>") -> Template:
    """dict из YAML → Template. Любая ошибка формата → TemplateError."""
    tid = raw.get("id", "?") if isinstance(raw, dict) else "?"

    def fail(msg: str):
        raise TemplateError(f"{source}: шаблон {tid}: {msg}")

    if not isinstance(raw, dict):
        fail("ожидался словарь")
    unknown = set(raw) - TOP_KEYS
    if unknown:
        fail(f"неизвестные ключи {sorted(unknown)}")
    is_limit = "limit" in raw
    is_analysis = "analysis" in raw
    is_integral = "integrand" in raw
    is_generic = not (is_limit or is_analysis or is_integral)
    if is_limit and is_analysis:
        fail("limit и analysis вместе")
    is_proof = is_analysis and isinstance(raw["analysis"], dict) and raw["analysis"].get("task") == "proof"
    req = LIMIT_REQUIRED if is_limit else ANALYSIS_REQUIRED if is_analysis else GENERIC_REQUIRED if is_generic else TOP_REQUIRED
    missing = req - set(raw)
    if missing:
        fail(f"нет полей {sorted(missing)}")
    if is_limit:
        foreign = {"integrand", "checkpoints"}
    elif is_analysis:
        foreign = {"integrand"} | LIMIT_KEYS | (set() if is_proof else {"checkpoints"})
    else:
        foreign = LIMIT_KEYS
    mixed = set(raw) & foreign
    if mixed:
        fail(f"поля {sorted(mixed)} не для этого вида задачи")
    if raw["difficulty"] not in DIFFICULTIES:
        fail(f"difficulty должен быть из {sorted(DIFFICULTIES)}")
    var = raw["var"]
    vnames = parse_vars(var) if isinstance(var, str) else ()
    if not vnames or any(not _NAME_RE.match(v) for v in vnames):
        fail(f"недопустимая переменная «{var}»")
    if not is_generic and len(vnames) != 1:
        fail(f"недопустимая переменная «{var}»")

    raw_params = raw.get("params") or {}
    if not isinstance(raw_params, dict):
        fail("params: ожидался словарь")
    if set(vnames) & set(raw_params):
        fail(f"параметр совпадает с переменной «{var}»")
    params = {name: _parse_param(name, spec, fail) for name, spec in raw_params.items()}
    names = set(params)

    limit = _parse_limit(raw, var, names, fail) if is_limit else None
    analysis = _parse_analysis(raw, var, names, fail) if is_analysis else None
    if is_integral:
        _check_formula(raw["integrand"], names | {var}, "integrand", fail)

    constraints = tuple(raw.get("constraints") or ())
    for c in constraints:
        if not isinstance(c, str):
            fail("constraints: ожидались строки")
        extra = set(_IDENT_RE.findall(c)) - names - CONSTRAINT_NAMES
        if extra:
            fail(f"constraints: неизвестные имена {sorted(extra)} в «{c}»")

    no_cps = is_limit or (is_analysis and not is_proof)
    cps_raw = [] if no_cps else raw["checkpoints"]
    if not isinstance(cps_raw, list) or not (cps_raw or no_cps):
        fail("checkpoints: нужен непустой список")
    if is_proof and any(isinstance(c, dict) and c.get("type") != "choice" for c in cps_raw):
        fail("proof: только точки choice")
    if is_generic and any(isinstance(c, dict) and c.get("type") in ("antiderivative", "transformed_integrand") for c in cps_raw):
        fail("для antiderivative / transformed_integrand требуется integrand")
    cps = tuple(_parse_checkpoint(i, cp, var, names, fail) for i, cp in enumerate(cps_raw))
    _validate_dag(cps, fail)

    statement = raw.get("statement")
    if statement is not None:
        unknown = set(re.findall(r"\{\{(\w+)\}\}", str(statement))) - names
        if unknown:
            fail(f"statement: неизвестные параметры {sorted(unknown)}")

    alts = raw.get("method_alternatives", [])
    if not isinstance(alts, list) or not all(isinstance(a, str) and a.strip() for a in alts):
        fail("method_alternatives: ожидался список названий методов")
    if alts and not raw.get("blitz_method"):
        fail("method_alternatives без blitz_method")
    if raw.get("blitz_method") in alts:
        fail("method_alternatives дублирует blitz_method")

    group = raw.get("group")
    if group is not None and not (isinstance(group, str) and group.strip()):
        fail("group: ожидалось имя группы (строка)")

    primary_topic = str(raw["topic"])
    raw_extra = raw.get("extra_topics") or []
    if not isinstance(raw_extra, list) or not all(isinstance(t, str) and t.strip() for t in raw_extra):
        fail("extra_topics: ожидался список непустых строк")
    extra_topics = tuple(t.strip() for t in raw_extra)
    if len(set(extra_topics)) != len(extra_topics):
        fail("extra_topics: есть дубликаты")
    if primary_topic in extra_topics:
        fail(f"extra_topics: дублирует основную тему «{primary_topic}»")
    allowed_topics = {primary_topic, *extra_topics}

    raw_entry = raw.get("topic_entry") or {}
    if not isinstance(raw_entry, dict):
        fail("topic_entry: ожидался словарь {тема: id_шага}")
    cp_ids = {cp.id for cp in cps if cp.id}
    topic_entry: dict[str, str] = {}
    for k, v in raw_entry.items():
        sk = str(k).strip()
        if sk not in allowed_topics:
            fail(f"topic_entry: тема «{sk}» отсутствует в topic/extra_topics")
        if not isinstance(v, str) or not v.strip():
            fail(f"topic_entry[«{sk}»]: ожидалась непустая строка id шага")
        sv = v.strip()
        if sv not in cp_ids:
            fail(f"topic_entry[«{sk}»]: шаг с id «{sv}» не найден в checkpoints")
        topic_entry[sk] = sv

    examples = []
    raw_ex = raw.get("examples", [])
    if not isinstance(raw_ex, list):
        fail("examples: ожидался список")
    for k, ex in enumerate(raw_ex):
        where = f"examples[{k}]"
        if not isinstance(ex, dict) or set(ex) != {"number", "params", "answer"}:
            fail(f"{where}: нужны ровно ключи number, params, answer")
        p = ex["params"]
        if not isinstance(p, dict) or set(p) != names:
            fail(f"{where}: params должны задавать ровно {sorted(names)}")
        if not all(_is_int(v) for v in p.values()):
            fail(f"{where}: значения параметров — целые числа")
        if is_analysis:
            if not isinstance(ex["answer"], dict):
                fail(f"{where}.answer: у исследования функции — словарь")
        elif is_generic:
            last_cp = cps[-1]
            ans = str(ex["answer"])
            if last_cp.type == "choice":
                if ans not in last_cp.options:
                    fail(f"{where}.answer: «{ans}» нет среди options")
            elif last_cp.type in ("points", "intervals"):
                if not isinstance(ex["answer"], str):
                    fail(f"{where}.answer: ожидалась строка")
            elif last_cp.type == "value":
                _check_formula(ans, set(), f"{where}.answer", fail)
            else:
                _check_formula(ans, set(parse_vars(last_cp.var or var)), f"{where}.answer", fail)
        else:
            _check_formula(ex["answer"], {var}, f"{where}.answer", fail)
        examples.append(Example(str(ex["number"]), dict(p), ex["answer"] if is_analysis else str(ex["answer"])))

    return Template(
        id=str(raw["id"]), topic=str(raw["topic"]), source=str(raw.get("source", "")),
        difficulty=raw["difficulty"], var=var, params=params, integrand=raw.get("integrand", ""),
        checkpoints=cps, constraints=constraints, statement=statement,
        blitz_method=raw.get("blitz_method"), method_alternatives=tuple(alts), examples=tuple(examples),
        file=source, limit=limit, group=group, analysis=analysis,
        task_text=raw.get("task_text"),
        steps=raw.get("steps") if is_generic else None,
        direct=raw.get("direct") if is_generic else None,
        extra_topics=extra_topics,
        topic_entry=topic_entry,
    )


def _validate_dag(cps: tuple[Checkpoint, ...], fail) -> None:
    """Проверка графа переходов: уникальность id, существование целей next/branches, отсутствие циклов."""
    id_to_idx: dict[str, int] = {}
    for i, cp in enumerate(cps):
        if cp.id is not None:
            if cp.id in id_to_idx:
                fail(f"дубль id точки «{cp.id}»")
            id_to_idx[cp.id] = i
    adj: list[list[int]] = [[] for _ in cps]
    for i, cp in enumerate(cps):
        targets: list[str] = []
        if cp.branches:
            targets.extend(cp.branches.values())
            if any(opt not in cp.branches for opt in cp.correct):
                if cp.next is not None:
                    targets.append(cp.next)
                elif i + 1 < len(cps):
                    adj[i].append(i + 1)
        elif cp.next is not None:
            targets.append(cp.next)
        elif i + 1 < len(cps):
            adj[i].append(i + 1)
        for t in targets:
            if t not in id_to_idx:
                fail(f"точка {i}: неизвестная цель перехода «{t}»")
            adj[i].append(id_to_idx[t])
    color = [0] * len(cps)

    def dfs(u: int) -> None:
        color[u] = 1
        for v in adj[u]:
            if color[v] == 1:
                fail(f"обнаружен цикл в переходах (точка {cps[v].id or v})")
            if color[v] == 0:
                dfs(v)
        color[u] = 2

    for i in range(len(cps)):
        if color[i] == 0:
            dfs(i)


def load_templates(path: str | Path) -> dict[str, Template]:
    """Файл .yaml (список шаблонов) или папка с *.yaml → {id: Template}."""
    path = Path(path)
    files = sorted(path.glob("*.yaml")) if path.is_dir() else [path]
    bank: dict[str, Template] = {}
    for f in files:
        try:
            items = yaml.safe_load(f.read_text(encoding="utf-8")) or []
        except yaml.YAMLError as exc:
            raise TemplateError(f"{f}: невалидный YAML: {exc}") from None
        if not isinstance(items, list):
            raise TemplateError(f"{f}: ожидался список шаблонов")
        for raw in items:
            t = parse_template(raw, source=str(f))
            if t.id in bank:
                raise TemplateError(f"{f}: дубль id {t.id} (уже есть в {bank[t.id].file})")
            bank[t.id] = t
    methods = {t.blitz_method for t in bank.values() if t.blitz_method}
    for t in bank.values():
        unknown = [a for a in t.method_alternatives if a not in methods]
        if unknown:
            raise TemplateError(f"{t.file}: шаблон {t.id}: method_alternatives {unknown} — "
                                f"нет среди blitz_method банка")
    return bank
