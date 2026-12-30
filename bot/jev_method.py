"""Проверка свободного ответа на шаг «Какой приём применим?» через Jev API (TypeSafe AI)."""
from __future__ import annotations

import logging
from dataclasses import dataclass

import aiohttp

from bot.prep_grader import JEV_MODEL, JEV_URL, _extract_choice

DEFAULT_OUT_OF_SCOPE_REPLY = (
    "Идея рабочая, но этот метод проходим позже. Попробуй приём из текущей темы."
)

_OUT_OF_SCOPE_CRITERION = (
    "Студент назвал математически верный способ решить именно эту задачу, но этот метод "
    "относится к более поздним темам / не по текущей программе (out_of_scope_methods, "
    "например формула Тейлора, Маклорена, правило Лопиталя при решении предела последовательности)."
)
_WRONG_CRITERION = (
    "Студент назвал неподходящий или неверный приём, ответил не по существу, написал "
    "случайный текст или «не знаю»."
)


def build_method_spec(branch_refs: dict[str, str] | None = None) -> tuple[dict, dict[str, str]]:
    """Построить спецификацию вопроса Jev и отображение ключа ответа → название ветки."""
    if not branch_refs:
        spec = {
            "verdict": {
                "type": "choice",
                "instructions": (
                    "Классифицируй свободный ответ студента (student_answer) о выборе математического приёма "
                    "для решения задачи (statement) на вопрос (question) с учётом эталонного приёма "
                    "(reference_method) и списка методов не по текущей программе (out_of_scope_methods). "
                    "Допускаются разговорные формулировки, опечатки и короткие записи своими словами."
                ),
                "criteria": {
                    "correct": (
                        "Студент назвал нужный приём (reference_method) или его эквивалентную формулировку "
                        "своими словами (даже кратко, например «на сопряжённое», «выделю единицу»)."
                    ),
                    "out_of_scope": _OUT_OF_SCOPE_CRITERION,
                    "wrong": _WRONG_CRITERION,
                },
            },
        }
        return spec, {}

    criteria: dict[str, str] = {}
    key_to_branch: dict[str, str] = {}
    for i, (branch_name, desc) in enumerate(branch_refs.items()):
        key = f"branch_{i}"
        criteria[key] = f"Студент выбрал способ «{branch_name}»: {desc}"
        key_to_branch[key] = branch_name
    criteria["out_of_scope"] = _OUT_OF_SCOPE_CRITERION
    criteria["wrong"] = _WRONG_CRITERION
    spec = {
        "verdict": {
            "type": "choice",
            "instructions": (
                "Классифицируй свободный ответ студента (student_answer) о выборе математического приёма "
                "для решения задачи (statement) на вопрос (question). Выбери наиболее точно соответствующую "
                "допустимую ветку решения (branch_*), либо out_of_scope, либо wrong. "
                "Допускаются разговорные формулировки, опечатки и короткие записи своими словами."
            ),
            "criteria": criteria,
        },
    }
    return spec, key_to_branch


@dataclass(frozen=True)
class JevMethodResult:
    status: str                  # "correct" | "out_of_scope" | "wrong" | "fallback"
    reply: str | None = None     # пояснение для out_of_scope
    branch: str | None = None    # имя ветки choice, если использовался branch_refs
    error: str | None = None


class JevMethodGrader:
    """Асинхронный классификатор выбора приёма через Jev System One API с безопасным fallback."""

    def __init__(self, api_key: str | None, *, url: str = JEV_URL, model: str = JEV_MODEL, timeout: float = 6.0):
        self.api_key = (api_key or "").strip() or None
        self.url = url
        self.model = model
        self.timeout = timeout

    async def grade(
        self,
        *,
        statement_latex: str,
        question: str,
        reference: str = "",
        branch_refs: dict[str, str] | None = None,
        student_answer: str,
        out_of_scope: str = "",
        out_of_scope_reply: str | None = None,
    ) -> JevMethodResult:
        if not self.api_key:
            return JevMethodResult(status="fallback", error="no_api_key")
        ans = student_answer.strip()
        if not ans:
            return JevMethodResult(status="wrong")

        questions_spec, key_to_branch = build_method_spec(branch_refs)
        state = {
            "statement": statement_latex,
            "question": question,
            "out_of_scope_methods": out_of_scope or "нет",
            "student_answer": ans,
        }
        if not branch_refs:
            state["reference_method"] = reference

        payload = {
            "model": self.model,
            "state": state,
            "questions": questions_spec,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            client_timeout = aiohttp.ClientTimeout(total=self.timeout)
            async with aiohttp.ClientSession(timeout=client_timeout) as session:
                async with session.post(self.url, json=payload, headers=headers) as resp:
                    if resp.status != 200:
                        body = (await resp.text())[:200]
                        logging.warning("jev method HTTP %s: %s", resp.status, body)
                        return JevMethodResult(status="fallback", error=f"http_{resp.status}")
                    data = await resp.json()
        except Exception as exc:
            logging.warning("jev method error: %r", exc)
            return JevMethodResult(status="fallback", error=type(exc).__name__)

        answers = data.get("answers") if isinstance(data, dict) else None
        if not isinstance(answers, dict):
            return JevMethodResult(status="fallback", error="bad_response")

        choice = _extract_choice(answers, "verdict")
        if choice in key_to_branch:
            return JevMethodResult(status="correct", branch=key_to_branch[choice])
        if choice == "correct" and not key_to_branch:
            return JevMethodResult(status="correct")
        if choice == "out_of_scope":
            return JevMethodResult(status="out_of_scope", reply=out_of_scope_reply or DEFAULT_OUT_OF_SCOPE_REPLY)
        if choice == "wrong":
            return JevMethodResult(status="wrong")
        return JevMethodResult(status="fallback", error="bad_verdict")
