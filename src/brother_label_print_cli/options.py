from dataclasses import dataclass
from enum import StrEnum


class CutMode(StrEnum):
    AUTO_CUT = "auto_cut"
    HALF_CUT = "half_cut"
    CHAIN_PRINT = "chain_print"
    SPECIAL_TAPE_NO_CUT = "special_tape_no_cut"


@dataclass(slots=True)
class PrintOptions:
    cut_mode: CutMode = CutMode.AUTO_CUT
    mirror: bool = False
