"""各模組共用的常數與資料結構。"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pandas as pd

STATUS_AVAILABLE = "available"
STATUS_LEAVE = "leave"

# Time.csv：第一欄日期、第二欄時間，之後每欄一位選手
DATE_COLUMN, TIME_COLUMN = "日期", "時間"

# 每日固定五個時段（時段排序.py 的規則）
TIME_SLOTS = (
    "08:00-10:00",
    "10:00-12:00",
    "12:00-14:00",
    "14:00-16:00",
    "16:00-18:00",
)

# 勾選值（小寫比對）
TRUE_VALUES = {"true", "1", "v", "是", "yes", "出席"}
FALSE_VALUES = {"false", "0", "x", "否", "no", "缺席", ""}

# Ability.csv 的能力指標代號 a~g → 中文名稱
METRIC_LABELS: Dict[str, str] = {
    "a": "申論",
    "b": "質詢",
    "c": "答辯",
    "d": "攻防",
    "e": "損益",
    "f": "貢獻（加分）",
    "g": "出包（扣分）",
}
METRIC_COLUMNS = tuple(METRIC_LABELS)


@dataclass
class ValidationResult:
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    data: Optional[pd.DataFrame] = None
