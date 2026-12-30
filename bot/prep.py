"""Ядро подготовки к экзамену (/prep): банк вопросов, нарезка по темпу, сборщик квизов."""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable

import yaml

MAX_BTN = 30
VALID_STATUSES = ("new", "ok", "weak", "repeat")
VALID_MISS_POLICIES = ("shift", "compress")
STATUS_ICON = {"new": "⚪️", "ok": "✅", "weak": "🤔", "repeat": "❌"}


class PrepError(ValueError):
    """Ошибка формата файлов data/prep/*.yaml."""


@dataclass(frozen=True)
class QuizCard:
    id: str
    section_id: str
    question_id: str | None          # None для extra_quiz раздела
    ctype: str                       # "tf" | "choice"
    prompt: str
    options: tuple[str, ...]         # для tf: ("Верно", "Неверно")
    correct: int                     # индекс верного варианта (для tf: 0=Верно, 1=Неверно)
    explain: str
    in_test: bool = False
    extra: bool = False
    explain_visual: str | None = None


@dataclass(frozen=True)
class PrepQuestion:
    id: str
    no: int
    section_id: str
    title: str
    weight: int = 1
    in_test: bool = False
    summary: str = ""
    proof_idea: tuple[str, ...] = ()
    visual: str | None = None
    quiz: tuple[QuizCard, ...] = ()

    @property
    def ready(self) -> bool:
        return bool(self.summary.strip())


@dataclass(frozen=True)
class PrepSection:
    id: str
    title: str
    short: str
    train_section: str | None
    overview_visual: str | None
    questions: tuple[PrepQuestion, ...]
    extra_quiz: tuple[QuizCard, ...] = ()


@dataclass(frozen=True)
class PrepBank:
    sections: tuple[PrepSection, ...]
    questions: tuple[PrepQuestion, ...]
    _by_id: dict[str, PrepQuestion]
    _sec_by_id: dict[str, PrepSection]
    _card_by_id: dict[str, QuizCard]

    def question(self, q_id: str) -> PrepQuestion:
        return self._by_id[q_id]

    def section(self, sec_id: str) -> PrepSection:
        return self._sec_by_id[sec_id]

    def card(self, card_id: str) -> QuizCard | None:
        return self._card_by_id.get(card_id)

    def cards_for_section(self, sec_id: str) -> list[QuizCard]:
        sec = self._sec_by_id[sec_id]
        out: list[QuizCard] = []
        for q in sec.questions:
            out.extend(q.quiz)
        out.extend(sec.extra_quiz)
        return out

    def test_cards(self) -> list[QuizCard]:
        return [c for c in self._card_by_id.values() if c.in_test]

    def all_cards(self) -> list[QuizCard]:
        return list(self._card_by_id.values())


@dataclass(frozen=True)
class PrepPlan:
    student_id: int
    pace_days: int                              # целевое число дней (напр. 5, 7, 14)
    exam_date: date | None                      # дата экзамена (опционально)
    skip_sections: tuple[str, ...]              # id разделов, которые студент пропускает
    morning_hour: int                           # час утреннего пуша (Europe/Minsk)
    evening_hour: int                           # час вечернего пуша
    push_enabled: bool                          # включены ли пуши
    miss_policy: str                            # "shift" | "compress"
    started_at: date
    last_morning_date: str | None = None
    last_evening_date: str | None = None
    missed_streak: int = 0
    paused: bool = False


@dataclass(frozen=True)
class GeneralQuizItem:
    id: str
    block: str
    title: str
    prompt: str
    reference: str
    key_condition: str
    explain: str
    formula_input: bool = False


@dataclass(frozen=True)
class DailyPlan:
    questions: tuple[PrepQuestion, ...]
    done_count: int
    total_count: int
    remaining_count: int
    days_left: int
    primary_section: PrepSection | None


def prep_dir_of(settings) -> Path:
    return settings.templates_dir.parent / "prep"


def _parse_card(raw: dict, *, section_id: str, question_id: str | None,
                default_in_test: bool, extra: bool, seen_ids: set[str]) -> QuizCard:
    cid = str(raw.get("id") or "").strip()
    if not cid:
        raise PrepError(f"У карточки в разделе {section_id} нет id")
    if cid in seen_ids:
        raise PrepError(f"Дублирующийся id карточки: {cid}")
    seen_ids.add(cid)

    ctype = raw.get("type")
    prompt = str(raw.get("prompt") or "").strip()
    explain = str(raw.get("explain") or "").strip()
    if not prompt or not explain:
        raise PrepError(f"Карточка {cid}: нужны prompt и explain")

    if ctype == "tf":
        corr = raw.get("correct")
        if not isinstance(corr, bool):
            raise PrepError(f"Карточка {cid}: для type=tf поле correct должно быть bool")
        options = ("Верно", "Неверно")
        correct_idx = 0 if corr else 1
    elif ctype == "choice":
        opts = raw.get("options")
        if not isinstance(opts, list) or not (2 <= len(opts) <= 4):
            raise PrepError(f"Карточка {cid}: для type=choice нужно 2–4 варианта options")
        options = tuple(str(o).strip() for o in opts)
        for o in options:
            if not o or len(o) > MAX_BTN:
                raise PrepError(f"Карточка {cid}: вариант кнопки «{o}» пуст или длиннее {MAX_BTN} символов")
        corr = raw.get("correct")
        if not isinstance(corr, int) or isinstance(corr, bool) or not (0 <= corr < len(options)):
            raise PrepError(f"Карточка {cid}: некорректный индекс correct={corr!r}")
        correct_idx = corr
    else:
        raise PrepError(f"Карточка {cid}: неизвестный type={ctype!r}")

    in_test = bool(raw.get("in_test", default_in_test))
    return QuizCard(
        id=cid,
        section_id=section_id,
        question_id=question_id,
        ctype=ctype,
        prompt=prompt,
        options=options,
        correct=correct_idx,
        explain=explain,
        in_test=in_test,
        extra=extra,
        explain_visual=raw.get("explain_visual") or None,
    )


def load_prep_bank(prep_dir: Path) -> PrepBank:
    """Загрузить data/prep/sections.yaml и все файлы контента разделов."""
    sec_file = prep_dir / "sections.yaml"
    if not sec_file.exists():
        raise PrepError(f"Не найден {sec_file}")
    raw = yaml.safe_load(sec_file.read_text(encoding="utf-8")) or {}
    raw_sections = raw.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        raise PrepError("sections.yaml: нужен непустой список sections")

    # Читаем файлы контента (все *.yaml кроме sections.yaml и general_quiz.yaml)
    content_by_sec: dict[str, dict] = {}
    for p in sorted(prep_dir.glob("*.yaml")):
        if p.name in ("sections.yaml", "general_quiz.yaml"):
            continue
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        sid = doc.get("section")
        if not sid:
            raise PrepError(f"{p.name}: не указано поле section")
        if sid in content_by_sec:
            raise PrepError(f"{p.name}: дублирующийся контент для раздела {sid}")
        content_by_sec[str(sid)] = doc

    seen_sec: set[str] = set()
    seen_q: set[str] = set()
    seen_no: set[int] = set()
    seen_cards: set[str] = set()

    sections: list[PrepSection] = []
    all_questions: list[PrepQuestion] = []
    by_id: dict[str, PrepQuestion] = {}
    sec_by_id: dict[str, PrepSection] = {}
    card_by_id: dict[str, QuizCard] = {}

    valid_sec_ids = {str(s.get("id") or "") for s in raw_sections}
    for sid in content_by_sec:
        if sid not in valid_sec_ids:
            raise PrepError(f"Контент для неизвестного раздела: {sid}")

    for s in raw_sections:
        sid = str(s.get("id") or "").strip()
        if not sid or sid in seen_sec:
            raise PrepError(f"Некорректный или дублирующийся id раздела: {sid!r}")
        seen_sec.add(sid)
        title = str(s.get("title") or "").strip()
        short = str(s.get("short") or title).strip()
        if not title:
            raise PrepError(f"Раздел {sid}: пустой title")
        if len(short) > MAX_BTN:
            raise PrepError(f"Раздел {sid}: short длиннее {MAX_BTN} символов")

        doc = content_by_sec.get(sid, {})
        q_content = doc.get("questions") or {}
        if not isinstance(q_content, dict):
            raise PrepError(f"Раздел {sid}: поле questions должно быть словарём")

        sec_q_ids: set[str] = set()
        sec_questions: list[PrepQuestion] = []
        for rq in s.get("questions") or []:
            qid = str(rq.get("id") or "").strip()
            # Ловушка YAML 1.1: голый ключ no: парсится как False
            no = rq.get("no") if "no" in rq else rq.get(False)
            qtitle = str(rq.get("title") or "").strip()
            weight = int(rq.get("weight", 1))
            in_test = bool(rq.get("in_test", False))
            if not qid or qid in seen_q:
                raise PrepError(f"Некорректный или дублирующийся id вопроса: {qid!r}")
            if not isinstance(no, int) or no in seen_no:
                raise PrepError(f"Некорректный или дублирующийся номер вопроса: {no!r}")
            if not qtitle or weight not in (1, 2, 3):
                raise PrepError(f"Вопрос {qid}: проверь title и weight (1..3)")
            seen_q.add(qid)
            seen_no.add(no)
            sec_q_ids.add(qid)

            qc = q_content.get(qid) or {}
            summary = str(qc.get("summary") or "").strip()
            proof_raw = qc.get("proof_idea") or []
            proof_idea = tuple(str(x).strip() for x in proof_raw if str(x).strip())
            visual = qc.get("visual") or None
            cards = tuple(
                _parse_card(c, section_id=sid, question_id=qid,
                            default_in_test=in_test, extra=False, seen_ids=seen_cards)
                for c in (qc.get("quiz") or [])
            )
            for c in cards:
                card_by_id[c.id] = c

            q_obj = PrepQuestion(
                id=qid, no=no, section_id=sid, title=qtitle, weight=weight,
                in_test=in_test, summary=summary, proof_idea=proof_idea,
                visual=visual, quiz=cards,
            )
            sec_questions.append(q_obj)
            all_questions.append(q_obj)
            by_id[qid] = q_obj

        unknown_q = set(q_content) - sec_q_ids
        if unknown_q:
            raise PrepError(f"Раздел {sid}: неизвестные вопросы в контенте: {sorted(unknown_q)}")

        extra_cards = tuple(
            _parse_card(c, section_id=sid, question_id=None,
                        default_in_test=True, extra=True, seen_ids=seen_cards)
            for c in (doc.get("extra_quiz") or [])
        )
        for c in extra_cards:
            card_by_id[c.id] = c

        sec_obj = PrepSection(
            id=sid,
            title=title,
            short=short,
            train_section=s.get("train_section") or None,
            overview_visual=s.get("overview_visual") or None,
            questions=tuple(sec_questions),
            extra_quiz=extra_cards,
        )
        sections.append(sec_obj)
        sec_by_id[sid] = sec_obj

    return PrepBank(
        sections=tuple(sections),
        questions=tuple(all_questions),
        _by_id=by_id,
        _sec_by_id=sec_by_id,
        _card_by_id=card_by_id,
    )


_CACHE: dict[str, tuple[tuple[tuple[str, float], ...], PrepBank]] = {}


def load_prep_cached(prep_dir: Path) -> PrepBank:
    """Загрузка банка с кэшем по списку и mtime файлов в data/prep/."""
    sig = tuple((p.name, p.stat().st_mtime) for p in sorted(prep_dir.glob("*.yaml")))
    key = str(prep_dir)
    hit = _CACHE.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    bank = load_prep_bank(prep_dir)
    _CACHE[key] = (sig, bank)
    return bank


def build_daily_plan(bank: PrepBank, plan: PrepPlan, states: dict[str, str], today: date) -> DailyPlan:
    """Собрать сегодняшнюю порцию вопросов по темпу, фильтру разделов и политике пропусков."""
    skip = set(plan.skip_sections)
    active = [q for q in bank.questions if q.section_id not in skip]
    done = [q for q in active if states.get(q.id) == "ok"]
    remaining = [q for q in active if states.get(q.id) != "ok"]

    if plan.exam_date is not None:
        days_left = max(1, (plan.exam_date - today).days)
    else:
        elapsed = max(0, (today - plan.started_at).days)
        days_left = max(1, plan.pace_days - elapsed) if plan.miss_policy == "compress" else max(1, plan.pace_days)

    if not remaining:
        return DailyPlan((), len(done), len(active), 0, days_left, None)

    if plan.miss_policy == "compress" and days_left == 1:
        chosen = remaining
    else:
        if plan.miss_policy == "compress":
            target_weight = sum(q.weight for q in remaining) / days_left
        else:
            target_weight = sum(q.weight for q in active) / max(1, plan.pace_days)

        chosen = []
        acc = 0
        for q in remaining:
            if not chosen:
                chosen.append(q)
                acc += q.weight
                continue
            if acc >= target_weight:
                break
            # Берём следующий, если он приближает к target_weight (не хуже, чем остановиться)
            if abs((acc + q.weight) - target_weight) <= abs(acc - target_weight):
                chosen.append(q)
                acc += q.weight
            else:
                break

    sec = bank.section(chosen[0].section_id)
    return DailyPlan(
        questions=tuple(chosen),
        done_count=len(done),
        total_count=len(active),
        remaining_count=len(remaining),
        days_left=days_left,
        primary_section=sec,
    )


_STATUS_PRIO = {"repeat": 0, "weak": 1, "new": 2, None: 2, "ok": 3}


def build_quiz(
    bank: PrepBank,
    mode: str,
    *,
    question_ids: Iterable[str] | None = None,
    section_id: str | None = None,
    states: dict[str, str] | None = None,
    limit: int = 8,
    exclude: set[str] | None = None,
    rng: random.Random | None = None,
) -> list[QuizCard]:
    """Собрать квиз: daily (по вопросам дня), topic (по разделу), test (вопросы к тесту + extra)."""
    st = states or {}
    excl = exclude or set()
    r = rng or random.Random()

    if mode == "daily":
        pool: list[QuizCard] = []
        for qid in (question_ids or ()):
            if qid in bank._by_id:
                pool.extend(bank.question(qid).quiz)
    elif mode == "topic":
        if not section_id or section_id not in bank._sec_by_id:
            return []
        pool = bank.cards_for_section(section_id)
    elif mode == "test":
        pool = bank.test_cards()
    else:
        raise ValueError(f"Неизвестный режим квиза: {mode}")

    pool = [c for c in pool if c.id not in excl]
    # Приоритет: repeat → weak → new → ok; внутри — in_test выше; дальше случайно
    pool.sort(key=lambda c: (
        _STATUS_PRIO.get(st.get(c.question_id) if c.question_id else None, 2),
        0 if c.in_test else 1,
        r.random(),
    ))
    return pool[:limit]


_GENERAL_CACHE: dict[str, tuple[float, tuple[GeneralQuizItem, ...]]] = {}


def load_general_quiz(prep_dir: Path) -> tuple[GeneralQuizItem, ...]:
    """Загрузить сквозной блиц data/prep/general_quiz.yaml."""
    path = prep_dir / "general_quiz.yaml"
    if not path.exists():
        return ()
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw_items = doc.get("items")
    if not isinstance(raw_items, list):
        raise PrepError("general_quiz.yaml: нужен список items")
    seen: set[str] = set()
    out: list[GeneralQuizItem] = []
    for raw in raw_items:
        iid = str(raw.get("id") or "").strip()
        if not iid or iid in seen:
            raise PrepError(f"general_quiz.yaml: некорректный или дублирующийся id={iid!r}")
        seen.add(iid)
        block = str(raw.get("block") or "").strip()
        title = str(raw.get("title") or "").strip()
        prompt = str(raw.get("prompt") or "").strip()
        reference = str(raw.get("reference") or "").strip()
        key_condition = str(raw.get("key_condition") or "").strip()
        explain = str(raw.get("explain") or "").strip()
        if not all((block, title, prompt, reference, key_condition, explain)):
            raise PrepError(f"general_quiz.yaml: у {iid} не заполнены обязательные поля")
        out.append(GeneralQuizItem(
            id=iid,
            block=block,
            title=title,
            prompt=prompt,
            reference=reference,
            key_condition=key_condition,
            explain=explain,
            formula_input=bool(raw.get("formula_input", False)),
        ))
    return tuple(out)


def load_general_quiz_cached(prep_dir: Path) -> tuple[GeneralQuizItem, ...]:
    path = prep_dir / "general_quiz.yaml"
    if not path.exists():
        return ()
    mtime = path.stat().st_mtime
    key = str(path)
    hit = _GENERAL_CACHE.get(key)
    if hit and hit[0] == mtime:
        return hit[1]
    items = load_general_quiz(prep_dir)
    _GENERAL_CACHE[key] = (mtime, items)
    return items


def build_general_blitz(
    items: Iterable[GeneralQuizItem],
    *,
    limit: int = 8,
    exclude: set[str] | None = None,
    block: str | None = None,
    rng: random.Random | None = None,
) -> list[GeneralQuizItem]:
    """Отобрать случайную порцию вопросов сквозного блица без повторов."""
    excl = exclude or set()
    pool = [it for it in items if it.id not in excl and (block is None or it.block == block)]
    r = rng or random.Random()
    r.shuffle(pool)
    return pool[:limit]
