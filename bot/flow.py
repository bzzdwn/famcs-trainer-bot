"""Логика одной задачи в режиме «Тренировка» — без Telegram, чтобы тестировать pytest'ом.

Хендлеры только переводят нажатия/текст в вызовы TrainSession и показывают результат.
"""
import random
from dataclasses import dataclass, field
from typing import Callable

import sympy as sp

from core.checker import OK, PARSE_ERROR, WRONG, Verdict
from core.generator import Instance
from core.hints import Hint, answer_hints
from core.latex import ru_latex
from core.parser import ParseError, parse_answer, parse_value, split_constant

MAX_ATTEMPTS = 3
DIRECT_VALUE_ATTEMPTS = 2          # «Сразу ответ» в пределах: 0, 1, ∞, ½ легко угадать
FINAL = ("antiderivative", "value", "points", "intervals")      # типы итоговой точки (ввод ответа)
OUT_OF_SCOPE = "out_of_scope"
NOT_SPENT = {"parse_error", "timeout", "approx", OUT_OF_SCOPE}   # опечатка / не смогли проверить / не по программе — попытка не тратится
REVEALED = "revealed"

# check(kind, user, expected, var, domain) -> Verdict; в боте — check_with_timeout, в тестах — прямой вызов
CheckFn = Callable[[str, str, str, str, tuple[float, float]], Verdict]


HIDE_TEXT = "Убрал часть неверных вариантов."
NOTE_METHOD_ALT = "Сработает, но можно короче"
METHOD_IDX = -1                    # номер шага «метод» в логе: номера шагов шаблона не сдвигаются


def _value_latex(v) -> str:
    """Значение предела: число, +∞ или −∞."""
    e = sp.sympify(v)
    return {sp.oo: r"+\infty", -sp.oo: r"-\infty"}.get(e) or ru_latex(e)


def _list_latex(kind: str, raw: str) -> str:
    """Точки «1/3; 1» или промежутки «(-oo; -1), (1; +oo)» → LaTeX для превью и показа ответа."""
    from core.analysis import parse_intervals, parse_points
    if not raw.strip():                        # эталон «нет» хранится пустой строкой
        return r"\varnothing"
    if kind == "points":
        pts = parse_points(raw)
        return r",\ ".join(_value_latex(p) for p in pts) if pts else r"\varnothing"
    ivs = parse_intervals(raw)
    return r",\ ".join(rf"({_value_latex(a)};\ {_value_latex(b)})" for a, b in ivs) if ivs else r"\varnothing"

NOTE_MULTI_EXTRA = "Есть лишняя точка"
NOTE_MULTI_MISSING = "Отмечены не все точки"


@dataclass(frozen=True)
class MethodStep:
    """Первый шаг во «Вразнобой»: выбрать метод из всех методов банка."""
    options: tuple[str, ...]
    correct: str
    alternatives: tuple[str, ...] = ()   # тоже засчитываются, с пометкой NOTE_METHOD_ALT
    hint: str | None = None
    prompt: str = "Каким методом будешь решать?"


@dataclass(frozen=True)
class Prompt:
    kind: str                      # buttons | input | done
    idx: int                       # номер контрольной точки
    cp_type: str
    text: str                      # вопрос точки
    options: tuple[str, ...] = ()  # buttons: подписи (choice) или LaTeX формул (expr / transformed_integrand)
    formulas: bool = False         # True → options — формулы, рисуем карточкой
    context: str | None = None     # предел: LaTeX текущей дроби, о которой вопрос
    hidden: tuple[int, ...] = ()   # варианты, убранные подсказкой (номера остальных не меняются)
    selected: tuple[int, ...] = () # multi: отмеченные галочки
    jev: bool = False              # True → свободный текстовый ввод приёма через Jev API (без превью SymPy)


@dataclass(frozen=True)
class Outcome:
    verdict: Verdict
    spent: bool                    # потрачена ли попытка
    attempt_no: int                # номер попытки на этой точке (для лога)
    moved_on: bool                 # перешли к следующей точке
    forced_reveal: bool = False    # исчерпаны попытки → показали ответ
    answer: str | None = None      # правильный ответ (LaTeX или подпись), если показан
    log: dict = field(default_factory=dict)  # поля для attempts


@dataclass(frozen=True)
class Preview:
    ok: bool
    latex: str | None = None       # ok → что распознали (с «+ C», если было)
    error: str | None = None       # не ok → сообщение парсера


@dataclass(frozen=True)
class Summary:
    total: int                     # точек в задаче (без пропущенных «своим путём»)
    first_try: int                 # взято с первой попытки
    revealed: int                  # показан ответ
    hints: int                     # точек, где брали подсказку
    status: str                    # solved | revealed
    skipped: int = 0               # skippable-точки, пропущенные «своим путём» (уровень C)


class TrainSession:
    def __init__(self, instance: Instance, seed: int, check: CheckFn, free_input: bool = False,
                 direct: bool = False, method_step: MethodStep | None = None, jev_enabled: bool = False,
                 start_node: str | None = None):
        """seed — для перемешивания вариантов (в боте = id экземпляра в БД).
        free_input — уровень C: промежуточные выражения вводом, skippable-точки «свой путь».
        direct — «Сразу ответ»: только первообразная, после ❌ можно switch_to_steps()."""
        self.inst = instance
        self._check = check
        self._free = free_input
        self._idx = 0
        self._attempts = 0
        self._seed = seed
        self._answer_hints: tuple[bool, tuple[Hint, ...]] | None = None   # (direct, уровни) — считаем один раз
        self._level = 0                        # сколько уровней подсказок взято на текущем шаге
        self._hidden: tuple[int, ...] = ()     # неверные варианты, убранные подсказкой
        self._sel: set[int] = set()            # multi: отмеченные галочки текущего шага
        self._hints: set[int] = set()
        self._jev_enabled = jev_enabled
        self._jev_fallback: set[int] = set()
        self._results: list[str] = []          # first_try | later | revealed | skipped
        self._dropped = False
        self._start_direct = self._direct = direct
        finals = [i for i, cp in enumerate(instance.checkpoints)
                  if cp.type in FINAL or (cp.type == "expr" and not cp.distractors)]
        # исследование функции: финалы «Сразу ответ» (direct_only) — несколько вводов подряд, по шагам их нет
        self._direct_idx = [i for i, cp in enumerate(instance.checkpoints) if cp.direct_only]
        self._final = self._direct_idx[0] if self._direct_idx else finals[-1] if finals else None
        self._id_to_idx = {cp.id: i for i, cp in enumerate(instance.checkpoints) if cp.id}
        self._has_dag = any(cp.next is not None or cp.branches for cp in instance.checkpoints)
        if direct and self._final is None:
            raise ValueError("«Сразу ответ» возможен только в задаче с итоговым ответом")
        self._final_attempts = 0               # попытки на финальной точке, потраченные в «Сразу ответ»
        if direct:
            self._idx = self._final
        elif start_node is not None and start_node in self._id_to_idx:
            self._idx = self._id_to_idx[start_node]
        self._method = method_step
        self._in_method = self._method_asked = method_step is not None and not direct
        # варианты кнопок: (подписи для показа, исходники для лога, индексы верных)
        self._buttons: dict[int, tuple[tuple[str, ...], tuple[str, ...], set[int]]] = {}
        for i, cp in enumerate(instance.checkpoints):
            rng = random.Random(f"{seed}:{i}")
            if cp.type == "choice":
                opts = list(cp.options)
                if cp.role != "type":          # типы неопределённости — всегда в одном порядке
                    rng.shuffle(opts)
                shown = tuple(cp.labels[o] for o in opts) if cp.labels else tuple(opts)   # варианты-формулы
                self._buttons[i] = (shown, tuple(opts), {k for k, o in enumerate(opts) if o in cp.correct})
            elif cp.type in ("expr", "transformed_integrand") and cp.distractors and (not free_input or cp.role == "reduce"):
                # приведение вводом не спрашиваем: исходное выражение равно своей дроби
                srcs = [cp.expected, *cp.distractors]
                rng.shuffle(srcs)
                self._buttons[i] = (tuple((cp.labels or {}).get(s) or ru_latex(s, cp.var) for s in srcs), tuple(srcs),
                                    {k for k, s in enumerate(srcs) if s == cp.expected or s in cp.alternatives})

    # --- состояние --------------------------------------------------------

    @property
    def finished(self) -> bool:
        return self._dropped or self._idx >= len(self.inst.checkpoints)

    @property
    def _cp(self):
        return self.inst.checkpoints[self._idx]

    def current(self) -> Prompt:
        if self.finished:
            return Prompt("done", self._idx, "", "")
        if self._in_method:
            m = self._method
            return Prompt("buttons", METHOD_IDX, "method", m.prompt, m.options, hidden=self._hidden)
        cp = self._cp
        if cp.type == "multi":
            return Prompt("multi", self._idx, "multi", cp.prompt, tuple(cp.labels[o] for o in cp.options),
                          context=self._context(), selected=tuple(sorted(self._sel)))
        if cp.jev and self._jev_enabled and self._idx not in self._jev_fallback:
            return Prompt("input", self._idx, cp.type, cp.prompt, context=self._context(), jev=True)
        if self._idx in self._buttons:
            labels = self._buttons[self._idx][0]
            return Prompt("buttons", self._idx, cp.type, cp.prompt, labels, formulas=cp.type != "choice" or bool(cp.labels),
                          context=self._context(), hidden=self._hidden)
        return Prompt("input", self._idx, cp.type, cp.prompt, context=self._context())

    def _context(self) -> str | None:
        """Картинка промежуточного выражения над вопросом. В «Сразу ответ» её нет."""
        if self._direct:
            return None
        if self._cp.context:                   # явный context (исследование или общий шаблон)
            return self._cp.context
        if not self._cp.role:
            return None
        for c in reversed(self.inst.checkpoints[:self._idx]):
            if c.labels and c.expected in c.labels:
                return c.labels[c.expected]
        return None

    @property
    def _max_attempts(self) -> int:
        return DIRECT_VALUE_ATTEMPTS if self._cp.type in ("value", "points", "intervals") and (
            self._direct or not self.inst.steps) else MAX_ATTEMPTS

    def _ensure(self, kind: str) -> None:
        if self.finished:
            raise RuntimeError("задача уже решена")
        if self.current().kind != kind:
            raise ValueError(f"сейчас ожидается {self.current().kind}, а не {kind}")

    def _answer(self) -> str:
        if self._in_method:
            return self._method.correct
        cp = self._cp
        if cp.type == "choice":
            return cp.labels[cp.correct[0]] if cp.labels else cp.correct[0]
        if cp.type == "multi":
            return ", ".join(cp.labels[o] for o in cp.options if o in cp.correct)
        if cp.type in ("points", "intervals"):
            return _list_latex(cp.type, cp.expected or "нет")
        if cp.type == "antiderivative":
            return ru_latex(cp.reference, cp.var) + " + C"
        if cp.type == "value":
            return _value_latex(cp.expected)
        return (cp.labels or {}).get(cp.expected) or ru_latex(cp.expected, cp.var)

    def _advance(self, result: str, chosen: str | None = None) -> None:
        if self._in_method:                    # после метода — первая точка шаблона (idx уже 0)
            self._results.append(result)
            self._in_method = False
            self._attempts = self._final_attempts if self._idx == self._final else 0
            self._reset_hints()
            return
        self._results.append(result)
        self._idx = self._next_idx(chosen)
        self._attempts = self._final_attempts if self._idx == self._final else 0
        self._reset_hints()

    def _next_idx(self, chosen: str | None = None) -> int:
        """«Сразу ответ» — следующий финал direct_only (или конец);
        по шагам — ветка DAG (branches[chosen] / next), иначе следующая точка, кроме direct_only."""
        n = len(self.inst.checkpoints)
        if self._direct:
            return next((i for i in self._direct_idx if i > self._idx), n)
        cp = self._cp
        if chosen is not None and cp.branches and chosen in cp.branches:
            return self._id_to_idx[cp.branches[chosen]]
        if cp.next is not None:
            return self._id_to_idx[cp.next]
        return next((i for i in range(self._idx + 1, n) if not self.inst.checkpoints[i].direct_only), n)

    def _reset_hints(self) -> None:
        self._level, self._hidden = 0, ()
        self._sel = set()

    def _where(self) -> tuple[int, str]:
        """(номер для лога, тип) текущего шага; у предела — роль шага (type, reduce, lhopital, value)."""
        return (METHOD_IDX, "method") if self._in_method else (self._idx, self._cp.role or self._cp.type)

    def _register(self, verdict: Verdict, raw: str, method: str, *, chosen: str | None = None) -> Outcome:
        idx, ctype = self._where()
        spent = verdict.status not in NOT_SPENT
        attempt_no = self._attempts + 1
        log = {"checkpoint_idx": idx, "checkpoint_type": ctype, "raw_input": raw,
               "verdict": verdict.status, "input_method": method,
               "hint_used": self._level, "attempt_no": attempt_no}
        if not self._in_method and self._cp.role == "type":
            log["expected"] = self._cp.correct[0]          # для листа «Типы неопределённостей»
        if verdict.status == OK:
            self._attempts += 1
            branch_choice = chosen if chosen is not None else (raw if method == "button" else None)
            self._advance("first_try" if self._attempts == 1 else "later", chosen=branch_choice)
            return Outcome(verdict, True, attempt_no, True, log=log)
        if not spent:
            return Outcome(verdict, False, attempt_no, False, log=log)
        if not self._in_method and self._free and self._cp.skippable and ctype not in FINAL:
            self._advance("skipped")                       # «свой путь» — дальше без штрафа
            return Outcome(verdict, False, attempt_no, True, log=log)
        self._attempts += 1
        if self._attempts >= (MAX_ATTEMPTS if self._in_method else self._max_attempts):
            answer = self._answer()
            default_chosen = self._default_branch()
            self._advance(REVEALED, chosen=default_chosen)
            return Outcome(verdict, True, attempt_no, True, forced_reveal=True, answer=answer, log=log)
        return Outcome(verdict, True, attempt_no, False, log=log)

    def _default_branch(self) -> str | None:
        if self._in_method or not self._cp.branches:
            return None
        for opt in self._cp.correct:
            if opt in self._cp.branches:
                return opt
        return next(iter(self._cp.branches))

    # --- действия студента -------------------------------------------------

    def answer_button(self, i: int) -> Outcome:
        """Нажата кнопка i (0-based) на текущей точке."""
        self._ensure("buttons")
        if i in self._hidden:
            raise ValueError(f"вариант {i} убран подсказкой")
        if self._in_method:
            m = self._method
            if not 0 <= i < len(m.options):
                raise ValueError(f"нет кнопки {i}")
            chosen = m.options[i]
            if chosen == m.correct:
                verdict = Verdict(OK)
            elif chosen in m.alternatives:
                verdict = Verdict(OK, NOTE_METHOD_ALT)
            else:
                verdict = Verdict(WRONG)
            return self._register(verdict, chosen, "button")
        labels, srcs, correct = self._buttons[self._idx]
        if not 0 <= i < len(labels):
            raise ValueError(f"нет кнопки {i}")
        cp = self._cp
        note = NOTE_METHOD_ALT if srcs[i] in cp.alternatives else None if i in correct else (cp.notes or {}).get(srcs[i])
        return self._register(Verdict(OK if i in correct else WRONG, note), srcs[i], "button")

    def fallback_to_buttons(self) -> Prompt:
        """Переключить текущий Jev-шаг на обычные кнопки choice (fallback при ошибке API или по кнопке)."""
        if self.finished or not self._cp.jev:
            raise ValueError("текущий шаг не использует Jev")
        self._jev_fallback.add(self._idx)
        return self.current()

    def answer_jev(self, raw: str, status: str, note: str | None = None, branch: str | None = None) -> Outcome:
        """Принять внешний вердикт Jev API (correct | out_of_scope | wrong) на шаге с jev."""
        self._ensure("input")
        if not self._cp.jev:
            raise ValueError("текущий шаг не использует Jev")
        if status == "correct":
            if branch and self._cp.branches and branch in self._cp.branches:
                chosen = branch
            else:
                chosen = self._cp.correct[0] if self._cp.correct else None
            return self._register(Verdict(OK, note), raw, "jev", chosen=chosen)
        if status == OUT_OF_SCOPE:
            return self._register(Verdict(OUT_OF_SCOPE, note), raw, "jev")
        return self._register(Verdict(WRONG, note), raw, "jev")

    def toggle(self, i: int) -> Prompt:
        """Галочка i на шаге multi: поставить / снять. Попытку не тратит."""
        self._ensure("multi")
        if not 0 <= i < len(self._cp.options):
            raise ValueError(f"нет галочки {i}")
        self._sel ^= {i}
        return self.current()

    def submit(self) -> Outcome:
        """«Ответить» на шаге multi: верно — только точный набор. Галочки после ошибки не сбрасываем."""
        self._ensure("multi")
        cp = self._cp
        if not self._sel:
            return self._register(Verdict(PARSE_ERROR, "Отметь хотя бы одну точку"), "", "button")
        chosen = {cp.options[i] for i in self._sel}
        right = set(cp.correct)
        raw = "; ".join(cp.labels[o] for o in cp.options if o in chosen)
        if chosen == right:
            verdict = Verdict(OK)
        elif chosen - right:
            verdict = Verdict(WRONG, NOTE_MULTI_EXTRA)
        else:
            verdict = Verdict(WRONG, NOTE_MULTI_MISSING)
        return self._register(verdict, raw, "button")

    def preview(self, raw: str) -> Preview:
        """Разбор ввода для «Ты имел в виду это?» — до проверки."""
        cp = self._cp
        if cp.type == "value":
            try:
                return Preview(True, latex=_value_latex(parse_value(raw, cp.var)))
            except ParseError as exc:
                return Preview(False, error=str(exc))
        if cp.type in ("points", "intervals"):
            try:
                return Preview(True, latex=_list_latex(cp.type, raw))
            except ParseError as exc:
                return Preview(False, error=str(exc))
        body, has_c = split_constant(raw) if cp.type == "antiderivative" else (raw, False)
        try:
            e = parse_answer(body, cp.var)
        except ParseError as exc:
            return Preview(False, error=str(exc))
        return Preview(True, latex=ru_latex(e) + (" + C" if has_c else ""))

    def answer_text(self, raw: str, input_method: str = "text") -> Outcome:
        """Текстовый ответ на текущей точке (после подтверждения превью)."""
        self._ensure("input")
        cp = self._cp
        expected = self.inst.integrand if cp.type == "antiderivative" else cp.expected
        extra = {}
        if cp.type == "value":
            if cp.traps is not None:
                extra["traps"] = cp.traps
            if cp.tol is not None:
                extra["tol"] = cp.tol
        verdict = self._check(cp.type, raw, expected, cp.var, cp.domain, **extra)
        return self._register(verdict, raw, input_method)

    def take_hint(self) -> Hint | None:
        """Следующий уровень подсказки текущего шага; None — больше нет. Номер уровня идёт в лог попыток.
        Варианты кнопками: подсказка шаблона → убрать часть неверных. Финал (и «Сразу ответ») — core.hints."""
        if self.finished:
            return None
        ladder = self._ladder()
        if self._level >= len(ladder):
            return None
        hint = ladder[self._level]
        self._level += 1
        self._hints.add(self._where()[0])
        if hint.text == HIDE_TEXT:
            self._hidden = self._to_hide()
        return hint

    @property
    def direct(self) -> bool:
        return self._direct

    @property
    def needs_answer_hints(self) -> bool:
        """Для следующей подсказки нужна лестница финала, а её ещё нет: бот считает её в процессе-генераторе."""
        return not self.finished and self._on_final() and (
            self._answer_hints is None or self._answer_hints[0] != self._direct)

    def set_answer_hints(self, direct: bool, hints: tuple[Hint, ...]) -> None:
        self._answer_hints = (direct, hints)

    def _on_final(self) -> bool:
        return not self._in_method and (
            self._direct or self._cp.type in FINAL or (self._cp.type == "expr" and not self._cp.distractors))

    def _ladder(self) -> tuple[Hint, ...]:
        if self._on_final():
            if self.needs_answer_hints:
                self.set_answer_hints(self._direct, answer_hints(self.inst, self._direct))
            return self._answer_hints[1]
        steps = [(t, None) for t in [self._method.hint if self._in_method else self._cp.hint] if t]
        if not self._in_method:
            steps += list(self._cp.extra_hints)        # предел: факты этой задачи, f′ и g′
        if self.current().kind == "buttons" and self._to_hide():
            steps.append((HIDE_TEXT, None))
        return tuple(Hint(i, t, lx, last=i == len(steps)) for i, (t, lx) in enumerate(steps, 1))

    def _to_hide(self) -> tuple[int, ...]:
        """Какие неверные варианты убрать: остаётся треть (не меньше одного). Рабочие альтернативы не трогаем."""
        if self._in_method:
            m = self._method
            wrong = [i for i, o in enumerate(m.options) if o != m.correct and o not in m.alternatives]
        else:
            labels, _, correct = self._buttons[self._idx]
            wrong = [i for i in range(len(labels)) if i not in correct]
        keep = max(1, len(wrong) // 3)
        random.Random(f"{self._seed}:{self._where()[0]}:hide").shuffle(wrong)
        return tuple(sorted(wrong[keep:]))

    def reveal(self) -> Outcome:
        """«Показать ответ и идти дальше»."""
        if self.finished:
            raise RuntimeError("задача уже решена")
        (idx, ctype), answer, attempt_no = self._where(), self._answer(), self._attempts + 1
        log = {"checkpoint_idx": idx, "checkpoint_type": ctype, "raw_input": "",
               "verdict": REVEALED, "input_method": "button",
               "hint_used": self._level, "attempt_no": attempt_no}
        self._advance(REVEALED, chosen=self._default_branch())
        return Outcome(Verdict(REVEALED), False, attempt_no, True, answer=answer, log=log)

    @property
    def mode(self) -> str:
        """train | train_direct — как задача начата (для sessions.mode)."""
        return "train_direct" if self._start_direct else "train"

    @property
    def direct(self) -> bool:
        """Сейчас идёт ход «Сразу ответ»."""
        return self._direct

    @property
    def dropped(self) -> bool:
        return self._dropped

    def drop(self) -> None:
        """Выход из задачи: дальше ответы не принимаются."""
        self._dropped = True

    def switch_to_steps(self) -> None:
        """Из «Сразу ответ» — на шаги с первой точки. Попытки финальной точки сохраняются."""
        if self.finished:
            raise RuntimeError("задача уже закрыта")
        if not self._direct:
            raise ValueError("уже идём по шагам")
        if not self.inst.steps:
            raise ValueError("у задачи нет шагов")
        self._final_attempts = self._attempts
        self._direct = False
        self._idx = 0
        self._in_method = self._method_asked = self._method is not None
        self._attempts = self._final_attempts if self._final == 0 and not self._in_method else 0
        self._reset_hints()

    def summary(self) -> Summary:
        r = self._results
        revealed = r.count(REVEALED)
        total = (
            (len(self._direct_idx) or 1) if self._direct
            else (len(r) - r.count("skipped")) if self._has_dag
            else sum(not c.direct_only for c in self.inst.checkpoints) - r.count("skipped") + int(self._method_asked)
        )
        return Summary(
            total=total,
            first_try=r.count("first_try"), revealed=revealed, hints=len(self._hints),
            status=REVEALED if revealed else "solved", skipped=r.count("skipped"),
        )
