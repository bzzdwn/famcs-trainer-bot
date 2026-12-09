"""/broadcast: рассылка сообщения преподавателя всем студентам — текст, фото или файл (PDF и любые документы)."""
import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from bot.db import Student

MAX_LEN = 4096          # лимит Telegram на текст сообщения
CAPTION_MAX = 1024      # лимит подписи к фото / файлу
DELAY = 0.05            # пауза между сообщениями — в пределах лимитов Telegram

SendFn = Callable[[int, str], Awaitable[object]]   # (tg_id, text)


class BroadcastError(ValueError):
    """Текст нельзя разослать. str(e) — сообщение преподавателю."""


@dataclass(frozen=True)
class Report:
    delivered: int
    failed: list[str] = field(default_factory=list)   # имена тех, кому не дошло


@dataclass(frozen=True)
class Attachment:
    kind: str                # photo | document
    file_id: str             # уже загружено в Telegram — рассылаем по id, без повторной загрузки


Part = tuple[str, str | None, str]     # (photo | document | text, file_id, текст / подпись)


def plan(text: str, attachment: Attachment | None) -> list[Part]:
    """Сообщения рассылки: вложение с подписью; длинный текст (> CAPTION_MAX) — отдельным сообщением следом."""
    if attachment is None:
        return [("text", None, text)]
    if len(text) <= CAPTION_MAX:
        return [(attachment.kind, attachment.file_id, text)]
    return [(attachment.kind, attachment.file_id, ""), ("text", None, text)]


def validate_text(text: str, attachment: bool = False) -> str:
    """Обрезает пробелы по краям; пустой (без вложения) или длиннее MAX_LEN → BroadcastError."""
    text = (text or "").strip()
    if not text and attachment:
        return text
    if not text:
        raise BroadcastError("Пустое сообщение. Формат: /broadcast текст (можно в несколько строк); "
                             "фото или файл — с подписью /broadcast текст")
    if len(text) > MAX_LEN:
        raise BroadcastError(f"Слишком длинно: {len(text)} символов, Telegram пропускает до {MAX_LEN}")
    return text


def recipients(students: list[Student], admin_tg_id: int) -> list[Student]:
    """Все студенты, кроме самого преподавателя."""
    return [s for s in students if s.tg_id != admin_tg_id]


async def broadcast(students: list[Student], text: str, send: SendFn, delay: float = DELAY) -> Report:
    """Отправить text каждому; ошибка одному не обрывает рассылку остальным."""
    delivered, failed = 0, []
    for i, st in enumerate(students):
        if i and delay:
            await asyncio.sleep(delay)
        try:
            await send(st.tg_id, text)
            delivered += 1
        except Exception as exc:                     # заблокировал бота, удалил аккаунт, сеть
            logging.warning("broadcast: не доставлено %s: %s", st.full_name, exc)
            failed.append(st.full_name)
    return Report(delivered, failed)
