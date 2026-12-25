"""Файл покрытия Демидовича согласован с банком шаблонов."""
import re
from pathlib import Path

import yaml

from core.templates import load_templates

ROOT = Path(__file__).resolve().parent.parent
BANK = load_templates(ROOT / "data" / "templates")
COV = yaml.safe_load((ROOT / "data" / "demidovich.yaml").read_text(encoding="utf-8"))


def key(num):
    """1628 и 1628.0 — один номер; 2043.1 — float; «1455в» (подпункт с буквой) — строка."""
    s = str(num)
    return s if re.fullmatch(r"\d+[а-я]", s) else float(s)


def test_format():
    for num, e in COV.items():
        n = float(re.match(r"\d+(\.\d+)?", str(num))[0])
        assert isinstance(num, (int, float, str)) and 1266 <= n <= 2180, num       # отдел II (§ 7 — Лопиталь) и III
        if isinstance(num, str):
            assert re.fullmatch(r"\d+[а-я]", num), num
        assert e["status"] in ("covered", "skip"), num
        if e["status"] == "covered":
            assert e.get("template") in BANK, f"{num}: нет шаблона {e.get('template')}"
        else:
            assert e.get("reason"), f"{num}: у пропуска нужна причина"


def test_every_example_is_marked_covered():
    for tid, tpl in BANK.items():
        if "Демидович" not in tpl.source:
            continue
        for ex in tpl.examples:
            e = {key(k): v for k, v in COV.items()}.get(key(ex.number))
            assert e and e["status"] == "covered" and e["template"] == tid, f"{tid}: № {ex.number} не отмечен"
