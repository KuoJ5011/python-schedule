import re 
from typing import Iterable, Tuple, Union, Dict, List, Optional
import pandas as pd
from 資料定義 import ( METRIC_COLUMNS, STATUS_AVAILABLE, STATUS_UNAVAILABLE, SystemDataset, VALID_PERIODS, ValidationResult,)

TRUE_VALUES = {"true", "TRUE"}
FALSE_VALUES = {"false", "FALSE","none"}
SLOT_PATTERN = re.compile(rf"^([^_]+)_([{''.join(VALID_PERIODS)}])$", re.IGNORECASE)

def _read_csv_safe(source: Union[str, object]) -> pd.DataFrame:
    try:
        return pd.read_csv(source, dtype=str, encoding="utf-8-sig")
    except UnicodeDecodeError:
        if hasattr(source, "seek"):
            source.seek(0)
        return pd.read_csv(source, dtype=str, encoding="utf-8")

def _parse_checkbox(raw_val: object) -> Tuple[bool, Optional[str]]:
    if pd.isna(raw_val):
        return True, STATUS_UNAVAILABLE
    text = str(raw_val).strip().lower()
    if text in TRUE_VALUES:
        return True, STATUS_AVAILABLE
    if text in FALSE_VALUES:
        return True, STATUS_UNAVAILABLE
    return False, f"無法辨識的勾選值 '{raw_val}'（請使用 TRUE/FALSE或勾選框）"

def validate_schedule_csv(
    source: Union[str, object],
    id_col: str = "player_id",
) -> ValidationResult:
    errors = []
    warnings = []
    try:
        df = _read_csv_safe(source)
    except Exception as e:
        return ValidationResult(is_valid=False, errors=[f"時間表讀取失敗：{e}"])

    if df.empty:
        return ValidationResult(is_valid=False, errors=["時間表內容為空。"])

    df.columns = [str(c).strip() for c in df.columns]

    if id_col not in df.columns:
        return ValidationResult(
            is_valid=False,
            errors=[f"時間表缺少選手識別欄位 '{id_col}'，目前欄位為：{list(df.columns)}"],)

    slot_cols = [c for c in df.columns if c != id_col]
    if not slot_cols:
        return ValidationResult(is_valid=False, errors=["時間表未包含任何時段欄位。"])

    parsed_slots = {}
    for col in slot_cols:
        match = SLOT_PATTERN.match(col)
        if not match:
            errors.append(
                f"時段欄位 '{col}' 格式錯誤，應為 '<日期或天別>_{'/'.join(VALID_PERIODS)}'（例如 12/06_a）。")
        else:
            day_label, period = match.group(1), match.group(2).lower()
            parsed_slots[col] = (day_label, period)

    df[id_col] = df[id_col].fillna("").astype(str).str.strip()
    empty_rows = df[df[id_col] == ""].index.tolist()
    if empty_rows:
        row_nums = [r + 2 for r in empty_rows]
        errors.append(f"時間表第 {row_nums} 列的選手識別欄位為空白。")

    duplicated_ids = df[df[id_col] != ""][id_col]
    dup_list = duplicated_ids[duplicated_ids.duplicated()].unique().tolist()
    if dup_list:
        errors.append(f"時間表有重複的選手識別碼：{dup_list}")

    if errors:
        return ValidationResult(is_valid=False, errors=errors, warnings=warnings)

    long_records = []
    for idx, row in df.iterrows():
        pid = row[id_col]
        available_count = 0

        for col in slot_cols:
            ok, result = _parse_checkbox(row[col])
            if not ok:
                errors.append(f"第 {idx + 2} 列（選手 {pid}）欄位 '{col}'：{result}")
            else:
                if result == STATUS_AVAILABLE:
                    available_count += 1
                day_label, period = parsed_slots[col]
                long_records.append(
                    {
                        "player_id": pid,
                        "slot_id": f"{day_label}_{period}",
                        "day": day_label,
                        "period": period,
                        "status": result,})

        if available_count == 0:
            warnings.append(f"選手 '{pid}' 目前未勾選任何可出席時段。")

    if errors:
        return ValidationResult(is_valid=False, errors=errors, warnings=warnings)

    schedule_long = pd.DataFrame(long_records)
    return ValidationResult(is_valid=True, warnings=warnings, data=schedule_long)

def validate_metrics_csv(
    source: Union[str, object],
    id_col: str = "player_id",
) -> ValidationResult:
    errors = []
    warnings = []
    try:
        df = _read_csv_safe(source)
    except Exception as e:
        return ValidationResult(is_valid=False, errors=[f"能力指標表讀取失敗：{e}"])

    if df.empty:
        return ValidationResult(is_valid=False, errors=["能力指標表內容為空。"])

    df.columns = [str(c).strip() for c in df.columns]

    required_cols = [id_col, *METRIC_COLUMNS]
    missing_cols = [c for c in required_cols if c not in df.columns]
    if missing_cols:
        return ValidationResult(
            is_valid=False,
            errors=[f"能力指標表缺少必要欄位：{missing_cols}"],)

    df[id_col] = df[id_col].fillna("").astype(str).str.strip()
    empty_rows = df[df[id_col] == ""].index.tolist()
    if empty_rows:
        row_nums = [r + 2 for r in empty_rows]
        errors.append(f"能力指標表第 {row_nums} 列的選手識別欄位為空白。")

    dup_list = df[df[id_col] != ""][id_col]
    dup_list = dup_list[dup_list.duplicated()].unique().tolist()
    if dup_list:
        errors.append(f"能力指標表有重複的選手識別碼：{dup_list}")

    if errors:
        return ValidationResult(is_valid=False, errors=errors, warnings=warnings)

    cleaned_df = df[[id_col, *METRIC_COLUMNS]].reset_index(drop=True)
    numeric_cols: Dict[str, List[float]] = {}
    for col in METRIC_COLUMNS:
        values: List[float] = []
        for idx, val in enumerate(cleaned_df[col]):
            pid = cleaned_df.loc[idx, id_col]
            if pd.isna(val) or str(val).strip() == "":
                values.append(0.0)
                warnings.append(
                    f"第 {idx + 2} 列（選手 {pid}）指標 '{col}' 為空白，已預設補 0。"
                )
            else:
                try:
                    values.append(float(str(val).strip()))
                except ValueError:
                    values.append(float("nan"))
                    errors.append(
                        f"第 {idx + 2} 列（選手 {pid}）指標 '{col}' 數值錯誤：'{val}' 不是有效數字。"
                    )
        numeric_cols[col] = values

    if errors:
        return ValidationResult(is_valid=False, errors=errors, warnings=warnings)

    # 以新的 float 欄位取代原本的字串欄位（pandas 3 不允許把 float 寫進字串欄位）
    cleaned_df = cleaned_df[[id_col]].assign(**numeric_cols)

    return ValidationResult(is_valid=True, warnings=warnings, data=cleaned_df)


def load_and_validate_all(
    schedule_source: Union[str, object],
    metrics_source: Union[str, object],
    id_col: str = "player_id",
) -> Tuple[Optional[SystemDataset], List[str], List[str]]:
    sched_res = validate_schedule_csv(schedule_source, id_col=id_col)
    metric_res = validate_metrics_csv(metrics_source, id_col=id_col)

    all_errors = sched_res.errors + metric_res.errors
    all_warnings = sched_res.warnings + metric_res.warnings

    if not sched_res.is_valid or not metric_res.is_valid:
        return None, all_errors, all_warnings

    sched_players = set(sched_res.data["player_id"].unique())
    metric_players = set(metric_res.data[id_col].unique())

    only_in_sched = sorted(sched_players - metric_players)
    only_in_metric = sorted(metric_players - sched_players)

    if only_in_sched:
        all_errors.append(
            f"以下選手有填時間表，但缺少能力指標資料：{only_in_sched}")
    if only_in_metric:
        all_warnings.append(
            f"以下選手有能力指標資料，但未出現在時間表中：{only_in_metric}")

    if all_errors:
        return None, all_errors, all_warnings

    dataset = SystemDataset(
        schedule_long=sched_res.data,
        metrics_df=metric_res.data,
        warnings=all_warnings,)
    return dataset, [], all_warnings


def generate_template_csvs(days: Iterable[str] = ("Day1", "Day2")) -> Tuple[str, str]:
    days = list(days)
    slot_headers = [f"{day}_{p}" for day in days for p in VALID_PERIODS]
    sched_cols = ["player_id", *slot_headers]
    sample_row = ["P01", *(("TRUE" if i % 2 == 0 else "FALSE") for i in range(len(slot_headers)))]
    sched_df = pd.DataFrame([sample_row], columns=sched_cols)

    metric_cols = ["player_id", *METRIC_COLUMNS]
    metric_df = pd.DataFrame(
        [["P01", 80, 0.9, 10, 5, 0, 12, 3]],
        columns=metric_cols,)

    return (
        sched_df.to_csv(index=False, encoding="utf-8-sig"),
        metric_df.to_csv(index=False, encoding="utf-8-sig"),)
