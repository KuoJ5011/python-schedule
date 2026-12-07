from dataclasses import dataclass, field
from typing import Dict, List, Optional
import pandas as pd

STATUS_AVAILABLE = "available"
STATUS_UNAVAILABLE = "unavailable"
STATUS_LEAVE = "leave"

VALID_PERIODS = ("8:00-10:00", "10:00-12:00", "12:00-14:00", "14:00-16:00", "16:00-18:00")
METRIC_COLUMNS = ("a", "b", "c", "d", "e", "f", "g")

@dataclass
class ValidationResult:
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    data: Optional[pd.DataFrame] = None

@dataclass
class PlayerMetrics:
    player_id: str
    scores: Dict[str, float]

@dataclass
class SystemDataset:
    schedule_long: pd.DataFrame
    metrics_df: pd.DataFrame
    warnings: List[str] = field(default_factory=list)
