"""Пробник итоговой контрольной работы: данные из data/exams.yaml и картинки условий/ответов.
Сценарий и таймеры — bot/handlers/exam.py; ввод бот не принимает — студенты сверяются сами."""
from dataclasses import dataclass
from pathlib import Path

import yaml

from bot.render import render_lines

PAGE = 5                                     # задач/ответов на одной картинке


@dataclass(frozen=True)
class Exam:
    title: str
    intro: str
    solve_min: float
    check_min: float
    tasks: tuple[str, ...]
    answers: tuple[str, ...]


class ExamError(ValueError):
    """data/exams.yaml не годится. str(e) — что именно."""


def _minutes(raw: dict, name: str) -> float:
    v = raw.get(name)
    if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
        raise ExamError(f"{name} — положительное число минут")
    return float(v)


def load_exam(path: str | Path) -> Exam:
    path = Path(path)
    if not path.exists():
        raise ExamError(f"{path}: файла нет")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ExamError("ожидался словарь")
    title = str(raw.get("title") or "").strip()
    intro = str(raw.get("intro") or "").strip()
    if not title or not intro:
        raise ExamError("нужны title и intro")
    tasks = tuple(str(t) for t in raw.get("tasks") or [])
    answers = tuple(str(a) for a in raw.get("answers") or [])
    if not tasks or len(tasks) != len(answers) or any(not t.strip() for t in tasks) \
            or any(not a.strip() for a in answers):
        raise ExamError("tasks и answers — непустые списки одинаковой длины")
    return Exam(title, intro, _minutes(raw, "solve_min"), _minutes(raw, "check_min"), tasks, answers)


def exam_path(settings) -> Path:
    return Path(settings.templates_dir).parent / "exams.yaml"


def _pages(items: list[str]) -> tuple[bytes, ...]:
    out = []
    for k in range(0, len(items), PAGE):
        lines = [ln for it in items[k:k + PAGE] for ln in it.split("\n")]
        out.append(render_lines(lines))
    return tuple(out)


def render_tasks(e: Exam) -> tuple[bytes, ...]:
    return _pages([f"{i}.   {t}" for i, t in enumerate(e.tasks, 1)])


def render_answers(e: Exam) -> tuple[bytes, ...]:
    return _pages([f"{i}.   {a}" for i, a in enumerate(e.answers, 1)])
