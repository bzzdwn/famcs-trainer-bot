"""Проверка свободных текстовых и формульных ответов в блице /prep через Jev API (TypeSafe AI)."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import aiohttp

from bot.prep import GeneralQuizItem

JEV_URL = "https://api.typesafe.ai/v1/systemone"
JEV_MODEL = "jev-latest"
MAX_WEBAPP_BYTES = 4096

_QUESTIONS_SPEC = {
    "is_correct": {
        "type": "noul",
        "instructions": (
            "Является ли ответ студента (student_answer) математически верным и достаточно полным "
            "ответом на question с учётом reference_answer и key_condition? Допускаются формулировки "
            "своими словами, ASCII или LaTeX, если суть и ключевое условие переданы верно."
        ),
        "criteria": {
            "true": "Ответ математически верен, содержит ключевое условие (key_condition) и не содержит ложных утверждений.",
            "false": "Ответ неверен, содержит математическую ошибку/ловушку, уходит от ответа или пропускает ключевое условие (key_condition).",
        },
    },
    "has_key_condition": {
        "type": "noul",
        "instructions": (
            "Присутствует ли в ответе студента (student_answer) ключевое условие из key_condition "
            "(явно или в эквивалентной формулировке своими словами / в LaTeX)?"
        ),
        "criteria": {
            "true": "Ключевое условие из key_condition корректно передано в ответе студента.",
            "false": "Ключевое условие отсутствует, подменено другим условием или искажено.",
        },
    },
    "verdict": {
        "type": "choice",
        "instructions": (
            "Классифицируй ответ студента (student_answer) на question относительно "
            "reference_answer и key_condition."
        ),
        "criteria": {
            "correct": "Математически верный и достаточно полный ответ (своими словами или формулой), ключевое условие передано.",
            "partial": "Верная идея или часть ответа без грубых ошибок, но пропущено ключевое условие (key_condition) или часть вопроса.",
            "wrong": "Математическая ошибка, перепутанные кванторы/теоремы, неверный контрпример, ответ мимо или «не знаю».",
        },
    },
}


@dataclass(frozen=True)
class GradeResult:
    status: str                                 # "correct" | "partial" | "wrong" | "fallback"
    is_correct: float | None = None
    has_key_condition: float | None = None
    verdict: str | None = None
    error: str | None = None


def decide_grade(is_correct: float, has_key_condition: float, verdict: str | None) -> str:
    """Перевести вероятности Jev в вердикт по порогам, подобранным на бенчмарке (96+24 кейсов)."""
    if is_correct >= 0.50 and has_key_condition >= 0.75:
        return "correct"
    if verdict == "partial" or is_correct >= 0.30:
        return "partial"
    return "wrong"


def extract_theory_latex(raw_data: str) -> str:
    """Достать сырой LaTeX из web_app_data мини-аппа (?mode=theory) без парсинга через SymPy."""
    if not raw_data or len(raw_data.encode("utf-8")) > MAX_WEBAPP_BYTES:
        raise ValueError("Формула пустая или слишком длинная.")
    try:
        obj = json.loads(raw_data)
    except json.JSONDecodeError as exc:
        raise ValueError("Не получилось прочитать формулу из редактора.") from exc
    if not isinstance(obj, dict) or obj.get("v") != 1 or not isinstance(obj.get("latex"), str):
        raise ValueError("Некорректный формат данных редактора.")
    latex = obj["latex"].strip()
    if not latex:
        raise ValueError("Пустая формула: набери ответ и отправь ещё раз.")
    if r"\placeholder" in latex:
        raise ValueError("В формуле осталась пустая клетка — заполни её или удали.")
    return latex


def _extract_noul(answers: dict, key: str) -> float | None:
    val = answers.get(key)
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, dict):
        for k in ("noul", "probability", "value"):
            if isinstance(val.get(k), (int, float)):
                return float(val[k])
    return None


def _extract_choice(answers: dict, key: str) -> str | None:
    val = answers.get(key)
    if isinstance(val, str):
        return val
    if isinstance(val, dict):
        ch = val.get("choice") or val.get("value")
        if isinstance(ch, str):
            return ch
    return None


class JevGrader:
    """Асинхронный клиент Jev System One API с безопасным fallback."""

    def __init__(self, api_key: str | None, *, url: str = JEV_URL, model: str = JEV_MODEL, timeout: float = 6.0):
        self.api_key = (api_key or "").strip() or None
        self.url = url
        self.model = model
        self.timeout = timeout

    async def grade(self, item: GeneralQuizItem, student_answer: str) -> GradeResult:
        if not self.api_key:
            return GradeResult(status="fallback", error="no_api_key")
        ans = student_answer.strip()
        if not ans:
            return GradeResult(status="wrong", is_correct=0.0, has_key_condition=0.0, verdict="wrong")

        payload = {
            "model": self.model,
            "state": {
                "question": item.prompt,
                "reference_answer": item.reference,
                "key_condition": item.key_condition,
                "student_answer": ans,
            },
            "questions": _QUESTIONS_SPEC,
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
                        logging.warning("jev grader HTTP %s: %s", resp.status, body)
                        return GradeResult(status="fallback", error=f"http_{resp.status}")
                    data = await resp.json()
        except Exception as exc:
            logging.warning("jev grader error: %r", exc)
            return GradeResult(status="fallback", error=type(exc).__name__)

        answers = data.get("answers") if isinstance(data, dict) else None
        if not isinstance(answers, dict):
            return GradeResult(status="fallback", error="bad_response")

        p_corr = _extract_noul(answers, "is_correct")
        p_key = _extract_noul(answers, "has_key_condition")
        verdict = _extract_choice(answers, "verdict")
        if p_corr is None or p_key is None:
            return GradeResult(status="fallback", error="missing_fields")

        status = decide_grade(p_corr, p_key, verdict)
        return GradeResult(
            status=status,
            is_correct=p_corr,
            has_key_condition=p_key,
            verdict=verdict,
        )
