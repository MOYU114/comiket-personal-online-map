from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .coords import load_booth_cells, to_half_width


class BoothHallError(ValueError):
    pass


@dataclass(frozen=True)
class BoothLocation:
    hall: str
    block: str
    number: str
    seat: str

    @property
    def code(self) -> str:
        if not self.block:
            return f"{self.hall} No.{self.number}"
        return f"{self.hall} {self.block}-{self.number}{self.seat}"

    def overlaps(self, other: BoothLocation) -> bool:
        if (self.hall, self.block, int(self.number)) != (other.hall, other.block, int(other.number)):
            return False
        return {self.seat, other.seat} != {"a", "b"}


def _compact(value: str) -> str:
    text = to_half_width(unicodedata.normalize("NFKC", value))
    return re.sub(r"\s+|ホ-ル|館", "", text)


def parse_location(value: str, fallback_hall: str = "") -> BoothLocation | None:
    text = _compact(value)
    corporate = re.fullmatch(r"(西[34])?(?:企業(?:ブ-ス)?)?No\.?([0-9]{3,4})", text, re.I)
    if corporate and int(corporate[2]):
        hall = corporate[1] or _compact(fallback_hall)
        if hall in ("西3", "西4"):
            return BoothLocation(hall, "", corporate[2], "")
    match = re.fullmatch(r"([東西][0-9])?-?([ア-ンあ-んA-Z])-?0*([1-9][0-9]?)(ab|a|b)?", text, re.I)
    if not match:
        return None
    hall = match[1] or _compact(fallback_hall)
    if not hall:
        return None
    return BoothLocation(hall, match[2].upper(), match[3].zfill(2), (match[4] or "").lower())


@lru_cache(maxsize=8)
def _hall_blocks(event_code: str) -> dict[str, set[str]]:
    blocks: dict[str, set[str]] = {}
    for cell in load_booth_cells(event_code).values():
        blocks.setdefault(cell["hall"], set()).add(cell["block"])
    return blocks


def validate_location(value: str, hall: str, config: dict[str, Any]) -> BoothLocation:
    location = parse_location(value, hall)
    if location is None:
        raise ValueError("请核对展馆、区块、摊号和席位")
    if hall and _compact(hall) != location.hall:
        raise BoothHallError("展馆与展位号不一致，请核对展馆")
    group = next((group for group in config["booth_halls"] if location.hall in group["halls"]), None)
    if not group:
        raise BoothHallError("请选择本届展馆")
    if group["keyboard"] == "corporate":
        if location.block:
            raise ValueError("企业摊仅填写 3–4 位非零企业编号")
        return location
    event_code = config["event_code"]
    key = f"{group['map_id']}:{location.block}:{int(location.number)}"
    cell = load_booth_cells(event_code).get(key)
    if cell and cell["hall"] != location.hall:
        raise BoothHallError(f"官方格表显示该格在{cell['hall']}，请核对展馆或摊号")
    blocks = _hall_blocks(event_code).get(location.hall)
    alphabet = {"katakana": "[ア-ン]", "hiragana": "[あ-ん]", "latin": "[A-Z]"}
    if not re.fullmatch(alphabet[group["keyboard"]], location.block) or (blocks and location.block not in blocks):
        raise BoothHallError(f"{location.hall} 不含区块 {location.block}，请重新选择")
    return location
