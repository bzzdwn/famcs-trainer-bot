"""Случайный вариант ИКР: пул из 8 слотов → 6 задач, генерация и рендер.

Поддерживает два вида элементов в data/ikr_pool.yaml:
- ref: ссылка на существующий шаблон в data/templates/*.yaml (интегралы, пределы, экстремумы);
- собственный параметризованный шаблон (params, constraints, derived, task, answer).
"""
import itertools
import random
import re
from dataclasses import dataclass
from pathlib import Path

import sympy as sp
import yaml

from bot.render import render_lines
from core.generator import generate
from core.latex import polish, ru_latex
from core.parser import parse_trusted
from core.templates import Template

PAGE = 3                                     # 6 задач → 2 читаемые картинки
MAX_TRIES = 100


class IkrError(ValueError):
    """data/ikr_pool.yaml не годится. str(e) — что именно."""


@dataclass(frozen=True)
class IkrItem:
    id: str
    ref: str | None = None
    params: dict | None = None
    constraints: tuple[str, ...] = ()
    derived: dict[str, str] | None = None
    task: str = ""
    answer: str = ""
    check: dict | None = None                # метаданные для автотеста банка (test_ikr_bank.py)


@dataclass(frozen=True)
class IkrSlot:
    name: str
    title: str
    items: tuple[IkrItem, ...]


@dataclass(frozen=True)
class IkrPool:
    title: str
    intro: str
    solve_min: float
    pick: int
    slots: tuple[IkrSlot, ...]
    required_groups: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class IkrVariant:
    tasks: tuple[str, ...]
    answers: tuple[str, ...]
    item_ids: tuple[str, ...]
    slot_names: tuple[str, ...]


def ikr_pool_path(settings) -> Path:
    return Path(settings.templates_dir).parent / "ikr_pool.yaml"


def _parse_item(raw: dict) -> IkrItem:
    if not isinstance(raw, dict):
        raise IkrError("элемент слота должен быть словарём")
    ref = raw.get("ref")
    if ref is not None:
        ref = str(ref).strip()
        if not ref:
            raise IkrError("пустой ref")
        item_id = str(raw.get("id") or f"ref:{ref}").strip()
        return IkrItem(id=item_id, ref=ref)
    item_id = str(raw.get("id") or "").strip()
    task = str(raw.get("task") or "").strip()
    answer = str(raw.get("answer") or "").strip()
    if not item_id or not task or not answer:
        raise IkrError(f"элемент {item_id or '?'}: нужны id, task и answer")
    params = raw.get("params") or {}
    if not isinstance(params, dict):
        raise IkrError(f"{item_id}: params должен быть словарём")
    constraints = tuple(str(c) for c in (raw.get("constraints") or []))
    derived = raw.get("derived")
    if derived is not None and not isinstance(derived, dict):
        raise IkrError(f"{item_id}: derived должен быть словарём")
    check = raw.get("check")
    if check is not None and not isinstance(check, dict):
        raise IkrError(f"{item_id}: check должен быть словарём")
    return IkrItem(
        id=item_id, params=dict(params), constraints=constraints,
        derived={str(k): str(v) for k, v in derived.items()} if derived else None,
        task=task, answer=answer, check=dict(check) if check else None,
    )


def load_ikr_pool(path: str | Path) -> IkrPool:
    path = Path(path)
    if not path.exists():
        raise IkrError(f"{path}: файла нет")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise IkrError("ожидался словарь")
    title = str(raw.get("title") or "").strip()
    intro = str(raw.get("intro") or "").strip()
    if not title or not intro:
        raise IkrError("нужны title и intro")
    solve_min = raw.get("solve_min")
    if not isinstance(solve_min, (int, float)) or isinstance(solve_min, bool) or solve_min <= 0:
        raise IkrError("solve_min — положительное число минут")
    raw_slots = raw.get("slots") or []
    if not isinstance(raw_slots, list) or not raw_slots:
        raise IkrError("slots — непустой список")
    slots: list[IkrSlot] = []
    seen_slots: set[str] = set()
    seen_ids: set[str] = set()
    for s in raw_slots:
        if not isinstance(s, dict):
            raise IkrError("слот должен быть словарём")
        name = str(s.get("name") or "").strip()
        stitle = str(s.get("title") or name).strip()
        if not name or name in seen_slots:
            raise IkrError(f"некорректное или повторяющееся имя слота: {name!r}")
        seen_slots.add(name)
        raw_items = s.get("items") or []
        if not isinstance(raw_items, list) or not raw_items:
            raise IkrError(f"слот {name}: пустой список items")
        items = tuple(_parse_item(it) for it in raw_items)
        for it in items:
            if it.ref is None:
                if it.id in seen_ids:
                    raise IkrError(f"повторяющийся id элемента: {it.id}")
                seen_ids.add(it.id)
        slots.append(IkrSlot(name=name, title=stitle, items=items))
    pick = raw.get("pick")
    if not isinstance(pick, int) or isinstance(pick, bool) or not (1 <= pick <= len(slots)):
        raise IkrError(f"pick должно быть целым от 1 до {len(slots)}")
    req_raw = raw.get("required_groups") or []
    req_groups: list[tuple[str, ...]] = []
    for g in req_raw:
        if not isinstance(g, list) or not g:
            raise IkrError("required_groups: каждая группа — непустой список имён слотов")
        gt = tuple(str(x) for x in g)
        bad = [x for x in gt if x not in seen_slots]
        if bad:
            raise IkrError(f"required_groups: неизвестные слоты {bad}")
        req_groups.append(gt)
    return IkrPool(title=title, intro=intro, solve_min=float(solve_min), pick=pick,
                   slots=tuple(slots), required_groups=tuple(req_groups))


# --- генерация параметров и форматирование --------------------------------------------------------

def _sample_item_params(item: IkrItem, rng: random.Random) -> dict:
    specs = item.params or {}
    for _ in range(MAX_TRIES):
        vals = {}
        for k, spec in specs.items():
            if isinstance(spec, dict) and "int" in spec:
                lo, hi = spec["int"]
                vals[k] = rng.randint(int(lo), int(hi))
            elif isinstance(spec, dict) and "choice" in spec:
                vals[k] = rng.choice(spec["choice"])
            else:
                raise IkrError(f"{item.id}: неизвестная спецификация параметра {k}: {spec!r}")
        loc = {k: sp.sympify(v) if isinstance(v, (int, float)) else v for k, v in vals.items()}
        ok = True
        for c in item.constraints:
            if not bool(sp.sympify(c, locals=loc)):
                ok = False
                break
        if ok:
            if item.derived:
                for dk, expr in item.derived.items():
                    ev = sp.sympify(expr, locals=loc)
                    loc[dk] = ev
                    vals[dk] = int(ev) if ev.is_Integer else ru_latex(ev)
            return vals
    raise IkrError(f"{item.id}: не удалось подобрать параметры за {MAX_TRIES} попыток")


def _format_ref(tpl: Template, rng: random.Random) -> tuple[str, str]:
    seed = rng.randrange(1, 2 ** 31)
    inst = generate(tpl, seed)
    if tpl.limit:
        val_cp = next(cp for cp in inst.checkpoints if cp.type == "value")
        ans = ru_latex(parse_trusted(val_cp.expected, tpl.var), tpl.var)
        return f"Вычислить предел:\n${inst.statement_latex}$", f"${ans}$"
    if tpl.analysis:
        task_text = inst.task_text or "Исследовать функцию"
        directs = {cp.role: cp.expected for cp in inst.checkpoints if cp.direct_only}
        parts = []
        if "max" in directs or "min" in directs:
            def _fmt_pts(raw: str | None) -> str:
                if not raw:
                    return "нет"
                items = [ru_latex(parse_trusted(s.strip(), tpl.var), tpl.var) for s in raw.split(";") if s.strip()]
                return ", ".join(f"${p}$" for p in items) if items else "нет"
            parts.append(f"max: {_fmt_pts(directs.get('max'))};   min: {_fmt_pts(directs.get('min'))}")
        else:
            for role, val in directs.items():
                parts.append(f"{role}: {val or 'нет'}")
        return f"{task_text}:\n${inst.statement_latex}$", "; ".join(parts) or "см. решение"
    if tpl.integrand:
        # неопределённый интеграл
        anti_cp = next(cp for cp in inst.checkpoints if cp.type == "antiderivative")
        ans = ru_latex(parse_trusted(anti_cp.reference, tpl.var), tpl.var)
        return f"Вычислить интеграл:\n${inst.statement_latex}$", f"${ans} + C$"
    # общий шаблон (Волны 1–5)
    task_text = inst.task_text or "Решить задачу"
    cp = inst.checkpoints[-1]
    if cp.type == "choice":
        ans = cp.correct[0]
    elif cp.type in ("value", "expr"):
        ans = f"${ru_latex(parse_trusted(cp.expected, cp.var), cp.var)}$"
    else:
        ans = cp.expected or "нет"
    return f"{task_text}:\n${inst.statement_latex}$", ans


def _pick_slots(pool: IkrPool, rng: random.Random) -> list[IkrSlot]:
    """Выбрать pool.pick слотов с сохранением порядка и соблюдением required_groups."""
    idxs = list(range(len(pool.slots)))
    valid = [
        combo for combo in itertools.combinations(idxs, pool.pick)
        if all(any(pool.slots[i].name in g for i in combo) for g in pool.required_groups)
    ]
    if not valid:
        raise IkrError("нет ни одной допустимой комбинации слотов для required_groups")
    chosen = rng.choice(valid)
    return [pool.slots[i] for i in chosen]


_ONE_COEFF = re.compile(
    r"(?<![0-9.])1(?:\\,|\s)*(?=[xn](?![a-zA-Z])|e\^|\\(?:ln|sin|cos|sqrt|mathrm|left\()|\()"
)
_POW_ONE = re.compile(r"\^\{1\}(?![0-9])")


def _clean_math(text: str) -> str:
    """Убрать лишние единичные коэффициенты (1x, 1\\ln x, x^{1}) внутри формул $...$."""
    def _fix(m: re.Match) -> str:
        inner = _ONE_COEFF.sub("", m.group(1))
        inner = _POW_ONE.sub("", inner)
        return f"${inner}$"
    return re.sub(r"\$([^$]+)\$", _fix, text)


def _render_item(item: IkrItem, bank: dict[str, Template], rng: random.Random) -> tuple[str, str]:
    if item.ref is not None:
        if item.ref not in bank:
            raise IkrError(f"шаблон {item.ref!r} не найден в банке")
        return _format_ref(bank[item.ref], rng)
    vals = _sample_item_params(item, rng)
    return _clean_math(polish(item.task.format(**vals))), _clean_math(polish(item.answer.format(**vals)))


def generate_variant(
    pool: IkrPool,
    bank: dict[str, Template],
    rng: random.Random,
    recent_ids: set[str] | None = None,
) -> IkrVariant:
    """Сгенерировать вариант из pool.pick задач, избегая recent_ids где возможно."""
    recent = recent_ids or set()
    chosen_slots = _pick_slots(pool, rng)
    tasks: list[str] = []
    answers: list[str] = []
    item_ids: list[str] = []
    slot_names: list[str] = []
    used_refs: set[str] = set()

    for slot in chosen_slots:
        # исключаем уже использованные в этом варианте ref, затем предпочитаем не из recent
        avail = [it for it in slot.items if it.ref is None or it.ref not in used_refs] or list(slot.items)
        fresh = [it for it in avail if it.id not in recent]
        item = rng.choice(fresh or avail)
        if item.ref is not None:
            used_refs.add(item.ref)
        t_str, a_str = _render_item(item, bank, rng)
        tasks.append(t_str)
        answers.append(a_str)
        item_ids.append(item.id)
        slot_names.append(slot.name)

    return IkrVariant(
        tasks=tuple(tasks),
        answers=tuple(answers),
        item_ids=tuple(item_ids),
        slot_names=tuple(slot_names),
    )


def _pages(items: list[str]) -> tuple[bytes, ...]:
    out = []
    for k in range(0, len(items), PAGE):
        lines = [ln for it in items[k:k + PAGE] for ln in it.split("\n")]
        out.append(render_lines(lines))
    return tuple(out)


def render_ikr_tasks(v: IkrVariant) -> tuple[bytes, ...]:
    return _pages([f"{i}.   {t}" for i, t in enumerate(v.tasks, 1)])


def render_ikr_answers(v: IkrVariant) -> tuple[bytes, ...]:
    return _pages([f"{i}.   {a}" for i, a in enumerate(v.answers, 1)])
