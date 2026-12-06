"""Задания («пара через бота»): data/assignments.yaml — разминка и задачи по порядку. Здесь только данные и логика,
без Telegram (обработчики — bot/handlers/assign.py)."""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml

from bot.db import TZ
from core.templates import Template

OK, HINTS, REVEALED = "ok", "hints", "revealed"
ICON = {OK: "✅", HINTS: "🟡", REVEALED: "❌"}
RANK = {REVEALED: 0, HINTS: 1, OK: 2}           # лучшая попытка номера идёт в зачёт
LATE = "⏰"


class AssignmentError(ValueError):
    """Файл заданий не годится. str(e) — что именно."""


@dataclass(frozen=True)
class Question:
    prompt: str
    options: tuple[str, ...]
    correct: str
    explain: str


@dataclass(frozen=True)
class Item:
    number: str                     # номер задачника («1455в») — в подписи, итоге и выгрузке
    template: str
    topic: str = ""                 # тема шаблона — для «что повторить» в итоге


@dataclass(frozen=True)
class Assignment:
    id: str
    title: str
    deadline: datetime              # с часовым поясом (Минск)
    intro: str
    warmup: tuple[Question, ...]
    items: tuple[Item, ...]

    @property
    def order(self) -> list[str]:
        return [i.number for i in self.items]

    def item(self, number: str) -> Item | None:
        return next((i for i in self.items if i.number == number), None)


def _parse_one(raw, bank: dict[str, Template]) -> Assignment:
    if not isinstance(raw, dict):
        raise AssignmentError("задание — словарь")
    aid = str(raw.get("id") or "")

    def fail(msg):
        raise AssignmentError(f"задание {aid or '?'}: {msg}")

    if not aid or not aid.replace("_", "").isalnum() or ":" in aid:
        fail("нужен id из латиницы/цифр")
    title = str(raw.get("title") or "").strip()
    if not title:
        fail("нужен title")
    try:
        deadline = datetime.strptime(str(raw.get("deadline")), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    except ValueError:
        fail("deadline — «ГГГГ-ММ-ДД ЧЧ:ММ»")
    warmup = []
    for k, q in enumerate(raw.get("warmup") or []):
        if not isinstance(q, dict) or set(q) != {"prompt", "options", "correct", "explain"}:
            fail(f"warmup[{k}]: нужны prompt, options, correct, explain")
        opts = tuple(str(o) for o in q["options"])
        if len(opts) < 2 or len(set(opts)) != len(opts) or str(q["correct"]) not in opts:
            fail(f"warmup[{k}]: ≥ 2 разных вариантов, correct — один из них")
        warmup.append(Question(str(q["prompt"]), opts, str(q["correct"]), str(q["explain"])))
    items = []
    for k, it in enumerate(raw.get("items") or []):
        if not isinstance(it, dict) or set(it) != {"number", "template"}:
            fail(f"items[{k}]: нужны number, template")
        if it["template"] not in bank:
            fail(f"items[{k}]: нет шаблона {it['template']}")
        items.append(Item(str(it["number"]), str(it["template"]), bank[it["template"]].topic))
    if not items:
        fail("нет задач (items)")
    if len({i.number for i in items}) != len(items):
        fail("номера в items повторяются")
    return Assignment(aid, title, deadline, str(raw.get("intro") or "").strip(), tuple(warmup), tuple(items))


def parse_assignments(raw, bank: dict[str, Template]) -> dict[str, Assignment]:
    if not isinstance(raw, list):
        raise AssignmentError("ожидался список заданий")
    out: dict[str, Assignment] = {}
    for r in raw:
        a = _parse_one(r, bank)
        if a.id in out:
            raise AssignmentError(f"задание {a.id} повторяется")
        out[a.id] = a
    return out


_CACHE: dict[Path, tuple[float, int, dict[str, Assignment]]] = {}


def load_assignments(path: str | Path, bank: dict[str, Template]) -> dict[str, Assignment]:
    """Читает файл; кэш по времени изменения (и по банку — после /reload шаблоны могли смениться). Нет файла — {}."""
    path = Path(path)
    if not path.exists():
        return {}
    key = (path.stat().st_mtime, id(bank) ^ len(bank))
    hit = _CACHE.get(path)
    if hit and hit[:2] == key:
        return hit[2]
    got = parse_assignments(yaml.safe_load(path.read_text(encoding="utf-8")) or [], bank)
    _CACHE[path] = (*key, got)
    return got


def assignments_path(settings) -> Path:
    return Path(settings.templates_dir).parent / "assignments.yaml"


# --- логика ----------------------------------------------------------------------------------

def next_item(order: list[str], done: set[str]) -> str | None:
    return next((n for n in order if n not in done), None)


def skip(order: list[str], number: str) -> list[str]:
    """Пропущенная задача — в конец очереди."""
    return [n for n in order if n != number] + [number] if number in order else list(order)


def grade(status: str, first_try: int, total: int, hints: int) -> str:
    if status == REVEALED:
        return REVEALED
    return OK if first_try == total and not hints else HINTS


def is_late(finished_at: str, deadline: datetime) -> bool:
    return datetime.fromisoformat(finished_at) > deadline
