from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .coords import cells_for_config, load_booth_cells, split_booth, to_half_width, valid_booth_number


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


def parse_location(value: str, fallback_hall: str = "") -> BoothLocation | None:
    draft = split_booth(value, fallback_hall)
    hall, block, number = draft["hall"], draft["block"], draft["number"]
    if not re.fullmatch(r"[東西南][0-9]", hall) or not valid_booth_number(number, not block):
        return None
    if not block and hall not in ("西3", "西4"):
        return None
    return BoothLocation(hall, block, number.lstrip("0").zfill(2) if block else number, draft["seat"])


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
    if hall and "".join(to_half_width(hall).split()) != location.hall:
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
    cells = cells_for_config(config)
    cell = cells.get(key)
    if group["map_id"] == "s12" and not cell:
        raise ValueError("南馆官方格表未找到此摊号")
    if cell and cell["hall"] != location.hall:
        raise BoothHallError(f"官方格表显示该格在{cell['hall']}，请核对展馆或摊号")
    if "booth_cells" in config:
        blocks = {cell["block"] for cell in cells.values() if cell["hall"] == location.hall and cell["map_id"] == group["map_id"]}
    else:
        blocks = _hall_blocks(event_code).get(location.hall)
    blocks = blocks or group.get("fallback_blocks", {}).get(location.hall)
    alphabet = {"katakana": "[ア-ン]", "hiragana": "[あ-ん]", "latin": "[A-Z]", "south": "[a-t]"}
    if not re.fullmatch(alphabet[group["keyboard"]], location.block) or (blocks and location.block not in blocks):
        raise BoothHallError(f"{location.hall} 不含区块 {location.block}，请重新选择")
    return location
