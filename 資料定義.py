from dataclasses import dataclass, field
from typing import Dict, List, Optional
import pandas as pd

STATUS_AVAILABLE = "available"
STATUS_UNAVAILABLE = "unavailable"
STATUS_LEAVE = "leave"

# 每日時段代號（時間表欄位格式為 '<日期或天別>_<時段代號>'，例如 12/06_a）
VALID_PERIODS = ("a", "b", "c", "d")

# 能力量化指標欄位（對應能力評估表代號 a~g）
METRIC_COLUMNS = ("a", "b", "c", "d", "e", "f", "g")

# 能力指標中文名稱對照（供報表與介面顯示）
METRIC_LABELS: Dict[str, str] = {
    "a": "申論",
    "b": "質詢",
    "c": "答辯",
    "d": "攻防",
    "e": "損益",
    "f": "貢獻（加分）",
    "g": "出包（扣分）",
}

@dataclass
class ValidationResult:
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    data: Optional[pd.DataFrame] = None

@dataclass
class SystemDataset:
    schedule_long: pd.DataFrame
    metrics_df: pd.DataFrame
    extra_metrics_df: Optional[pd.DataFrame] = None
    player_mapping: Dict[str, str] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
