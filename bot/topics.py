"""Темы и уровни для меню /train."""
import random

from core.templates import Template

# раздел — первая часть темы («limits.lhopital» → limits); порядок — как в меню
SEQ_LIMITS, LIMITS, DIFF, INTEGRALS, TAYLOR, ANALYSIS, DEF_INTEGRAL = (
    "seq_limits", "limits", "diff", "indef_integral", "taylor", "analysis", "def_integral",
)
SECTION_NAMES = {
    SEQ_LIMITS: "Пределы последовательностей",
    LIMITS: "Пределы функций",
    DIFF: "Дифференцирование",
    INTEGRALS: "Неопределённые интегралы",
    TAYLOR: "Формула Тейлора",
    ANALYSIS: "Исследование функции",
    DEF_INTEGRAL: "Определённые интегралы",
}

TOPIC_NAMES = {
    "seq_limits.basic": "Пределы последовательностей",
    "limits.func": "Пределы функций",
    "limits.lhopital": "Правило Лопиталя",
    "limits.continuity": "Непрерывность и разрывы",
    "diff.basic": "Производные",
    "diff.implicit": "Неявные и параметрические",
    "diff.higher": "Высшие производные",
    "diff.point": "Дифференцируемость в точке",
    "indef_integral.basic": "Простейшие",
    "indef_integral.subst": "Подстановки",
    "indef_integral.parts": "По частям",
    "indef_integral.quadratic": "Квадратный трёхчлен",
    "indef_integral.rational": "Рациональные",
    "indef_integral.irrational": "Иррациональные",
    "indef_integral.trig": "Тригонометрические",
    "indef_integral.mixed": "Разные",     # Демидович § 6: метод темой не подсказан
    "taylor.zero": "Разложения в нуле",
    "taylor.shift": "Разложения в точке x₀",
    "taylor.apps": "Пределы и приближения",
    "analysis.mono": "Монотонность",
    "analysis.extr": "Экстремумы",
    "analysis.global": "Наибольшее и наименьшее",
    "analysis.convex": "Выпуклость и перегиб",
    "analysis.asymptotes": "Асимптоты",
    "analysis.ineq": "Неравенства",
    "def_integral.basic": "Вычисление интегралов",
    "def_integral.apps": "Приложения интеграла",
    "def_integral.riemann": "Задачи на интегральные суммы",
    "def_integral.arc_length": "Длина кривой",
}


MIX = "mix"            # «Вразнобой» без раздела — старые кнопки в чатах: интегралы; новые — «mix.<раздел>»
ANY_LEVEL = "any"      # любой уровень
MIX_TITLE = "🎲 Вразнобой"


def section_of(topic: str) -> str:
    """Раздел темы или «Вразнобой»."""
    if topic == MIX:
        return INTEGRALS
    return topic.removeprefix(f"{MIX}.").split(".")[0]


def is_mix(topic: str) -> bool:
    return topic == MIX or topic.startswith(f"{MIX}.")


def mix_key(section: str) -> str:
    return f"{MIX}.{section}"


def all_topics(t: Template) -> tuple[str, ...]:
    """Основная тема и все дополнительные (extra_topics) без дублей."""
    return (t.topic, *t.extra_topics)


def sections(bank: dict[str, Template]) -> list[str]:
    """Разделы, в которых есть шаблоны, в порядке меню."""
    have = {section_of(tp) for t in bank.values() for tp in all_topics(t)}
    return [s for s in SECTION_NAMES if s in have]


def _in(section: str | None, t: Template) -> bool:
    return section is None or any(section_of(tp) == section for tp in all_topics(t))


def mix_levels(bank: dict[str, Template], section: str | None = None) -> list[str]:
    """Уровни для «Вразнобой»: все уровни раздела (отсортированы) + ANY_LEVEL в конце."""
    return sorted({t.difficulty for t in bank.values() if _in(section, t)}) + [ANY_LEVEL]


def method_options(bank: dict[str, Template], section: str | None = None) -> tuple[str, ...]:
    """Все методы (blitz_method) раздела, без section — всего банка; без повторов, в фиксированном порядке:
    по группам тем как в TOPIC_NAMES (Демидович), внутри группы — по id шаблона."""
    order = {t: i for i, t in enumerate(TOPIC_NAMES)}
    group: dict[str, tuple[int, str]] = {}
    for t in bank.values():
        if t.blitz_method and _in(section, t):
            key = (order.get(t.topic, len(order)), t.id)
            group[t.blitz_method] = min(group.get(t.blitz_method, key), key)
    return tuple(sorted(group, key=group.get))


def build_method_step(bank: dict[str, Template], tpl: Template):
    """Шаг «Каким методом будешь решать?» для «Вразнобой» → bot.flow.MethodStep."""
    from bot.flow import MethodStep
    extra = {"prompt": "Какая здесь неопределённость?"} if tpl.limit else {}
    return MethodStep(options=method_options(bank, section_of(tpl.topic)), correct=tpl.blitz_method, **extra,
                      alternatives=tpl.method_alternatives,
                      hint=tpl.checkpoints[0].hint if tpl.checkpoints else None)   # у предела точки строит генератор


def available(bank: dict[str, Template], section: str | None = None) -> dict[str, list[str]]:
    """{topic: [уровни, по которым есть шаблоны]} в порядке TOPIC_NAMES, уровни отсортированы.
    section — только темы раздела."""
    levels: dict[str, set[str]] = {}
    for t in bank.values():
        for tp in all_topics(t):
            if section is not None and section_of(tp) != section:
                continue
            levels.setdefault(tp, set()).add(t.difficulty)
    order = [t for t in TOPIC_NAMES if t in levels] + sorted(set(levels) - set(TOPIC_NAMES))
    return {t: sorted(levels[t]) for t in order}


def _fits_topic(t: Template, topic: str) -> bool:
    tps = all_topics(t)
    if is_mix(topic):
        sec = section_of(topic)
        return any(section_of(tp) == sec for tp in tps)
    return topic in tps


def pick_template(bank: dict[str, Template], topic: str, level: str, rng: random.Random,
                  exclude: str | None = None, solved: dict[str, str] | None = None) -> Template | None:
    """Случайный шаблон темы и уровня; None, если таких нет.
    «Вразнобой» — любая тема своего раздела, level = ANY_LEVEL — любой уровень.
    exclude — id прошлого шаблона: не повторяем подряд, если есть из чего выбрать.
    solved — {id: когда решён сам (ISO)}: сначала нерешённые; решено всё — самый давний (темы идут по кругу).
    Близнецы прошлого (тот же group) — только если иначе выбирать не из чего."""
    cands = sorted((t for t in bank.values() if _fits_topic(t, topic) and level in (ANY_LEVEL, t.difficulty)),
                   key=lambda t: t.id)
    fresh = [t for t in cands if t.id != exclude]
    pool = fresh or cands                      # единственный шаблон — повтор лучше, чем «задач нет»
    if not pool:
        return None
    last = bank.get(exclude) if exclude else None
    twin = (lambda t: t.group == last.group) if last is not None and last.group else (lambda t: False)

    def no_twins(ts: list[Template]) -> list[Template]:
        return [t for t in ts if not twin(t)] or ts

    solved = solved or {}
    unsolved = [t for t in pool if t.id not in solved]
    if unsolved:                               # нерешённый важнее, чем «не близнец»
        return rng.choice(no_twins(unsolved))
    pool = no_twins(pool)
    oldest = min(solved[t.id] for t in pool)
    return rng.choice([t for t in pool if solved[t.id] == oldest])


def pool_ids(bank: dict[str, Template], topic: str, level: str = ANY_LEVEL) -> frozenset[str]:
    """id шаблонов темы и уровня; поддерживает «Вразнобой» (mix.<раздел>) и ANY_LEVEL."""
    return frozenset(t.id for t in bank.values() if _fits_topic(t, topic) and level in (ANY_LEVEL, t.difficulty))


def next_level(bank: dict[str, Template], topic: str, level: str) -> str | None:
    """Следующий уровень после level в теме (или разделе для mix); None для ANY_LEVEL и последнего."""
    if level == ANY_LEVEL:
        return None
    levels = mix_levels(bank, section_of(topic)) if is_mix(topic) else available(bank).get(topic, [])
    ordered = [lv for lv in levels if lv != ANY_LEVEL]
    if level not in ordered:
        return None
    idx = ordered.index(level)
    return ordered[idx + 1] if idx + 1 < len(ordered) else None


def topic_title(topic: str) -> str:
    """Русское название; для неизвестной темы — сам ключ."""
    return MIX_TITLE if is_mix(topic) else TOPIC_NAMES.get(topic, topic)
