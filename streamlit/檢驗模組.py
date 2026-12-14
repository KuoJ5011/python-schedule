"""讀取並檢查 Time.csv 與 Ability.csv（格式與 test_data/ 範例相同）。

Time.csv     第一列前兩格空白，之後每格一位選手；之後每列一個時段：
             第一欄日期（同一天只寫一次），第二欄時間，選手欄填 TRUE / FALSE。
Ability.csv  第一格為「代號」的那一列是欄位代號 a~g，其下每列一位選手。
"""
import re
from typing import List, Optional, Tuple, Union

import pandas as pd

from 資料定義 import (
    DATE_COLUMN,
    FALSE_VALUES,
    METRIC_COLUMNS,
    METRIC_LABELS,
    TIME_COLUMN,
    TIME_SLOTS,
    TRUE_VALUES,
    ValidationResult,
)

_TIME_PATTERN = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*[-–~～]\s*(\d{1,2}):(\d{2})\s*$")


def read_raw_csv(source: Union[str, object]) -> pd.DataFrame:
    """不指定表頭讀入整張表，每格都是去掉前後空白的字串。source 可為路徑或上傳的檔案。"""
    for encoding in ("utf-8-sig", "cp950"):
        if hasattr(source, "seek"):
            source.seek(0)
        try:
            raw = pd.read_csv(source, header=None, dtype=str, encoding=encoding,
                              keep_default_na=False)
        except UnicodeDecodeError:
            continue
        return raw.apply(lambda col: col.str.strip())
    raise ValueError("無法辨識檔案編碼，請另存成「CSV UTF-8」。")


def normalize_time(text: str) -> str:
    """'8:00-10:00'、'08:00–10:00' 等寫法統一成 '08:00-10:00'；無法辨識則原樣回傳。"""
    match = _TIME_PATTERN.match(str(text))
    if not match:
        return str(text).strip()
    h1, m1, h2, m2 = match.groups()
    return f"{int(h1):02d}:{m1}-{int(h2):02d}:{m2}"


def _time_errors(times: pd.Series, row_offset: int) -> List[str]:
    return [
        f"時間表第 {i + row_offset} 列的時段 '{t}' 不在規定的五個時段內：{'、'.join(TIME_SLOTS)}"
        for i, t in enumerate(times)
        if t not in TIME_SLOTS
    ]


def parse_time_csv(raw: pd.DataFrame) -> ValidationResult:
    """Time.csv 原始表 → 寬表（日期、時間、每位選手一欄 True/False）。"""
    if len(raw) < 2 or raw.shape[1] < 3:
        return ValidationResult(False, ["Time.csv 至少要有表頭列、一個時段列，以及日期、時間、一位選手三欄。"])

    players = raw.iloc[0, 2:]
    errors = []
    if players.eq("").any():
        errors.append("Time.csv 第一列有空白的選手名稱。")
    duplicated = players[players.duplicated() & players.ne("")].unique().tolist()
    if duplicated:
        errors.append(f"Time.csv 有重複的選手：{duplicated}")
    reserved = [p for p in players if p in (DATE_COLUMN, TIME_COLUMN)]
    if reserved:
        errors.append(f"選手名稱不能是「{'、'.join(reserved)}」。")
    if errors:
        return ValidationResult(False, errors)

    body = raw.iloc[1:]
    dates = body[0].replace("", pd.NA).ffill()
    if dates.isna().any():
        errors.append("Time.csv 第 2 列沒有填日期。")
    times = body[1].map(normalize_time)
    errors += _time_errors(times, row_offset=2)
    wide = pd.DataFrame({DATE_COLUMN: dates.fillna("").values, TIME_COLUMN: times.values})
    for col, player in players.items():
        text = body[col].str.lower()
        for row in body.index[~text.isin(TRUE_VALUES | FALSE_VALUES)]:
            errors.append(
                f"Time.csv 第 {row + 1} 列（{player}）無法辨識的值 '{body.at[row, col]}'，"
                "請用 TRUE / FALSE。"
            )
        wide[player] = text.isin(TRUE_VALUES).values
    if errors:
        return ValidationResult(False, errors)
    return ValidationResult(True, data=wide)


def parse_ability_csv(raw: pd.DataFrame) -> ValidationResult:
    """Ability.csv 原始表 → player 與 a~g 分數欄（空白補 0）。"""
    header_rows = raw.index[raw[0].eq("代號")]
    if header_rows.empty:
        return ValidationResult(False, ["Ability.csv 找不到第一格為「代號」的欄位代號列。"])
    header = header_rows[0]
    codes = raw.iloc[header].tolist()
    missing = [f"{c}（{METRIC_LABELS[c]}）" for c in METRIC_COLUMNS if c not in codes]
    if missing:
        return ValidationResult(False, [f"Ability.csv 缺少欄位代號：{'、'.join(missing)}"])

    table = raw.iloc[header + 1:].copy()
    table.columns = ["player", *codes[1:]]
    table = table.loc[table["player"].ne(""), ["player", *METRIC_COLUMNS]]

    errors, warnings = [], []
    duplicated = table.loc[table["player"].duplicated(), "player"].unique().tolist()
    if duplicated:
        errors.append(f"Ability.csv 有重複的選手：{duplicated}")
    for col in METRIC_COLUMNS:
        blank = table[col].eq("")
        for row in table.index[blank]:
            warnings.append(
                f"Ability.csv 第 {row + 1} 列（{table.at[row, 'player']}）"
                f"{METRIC_LABELS[col]}空白，已補 0。"
            )
        values = pd.to_numeric(table[col].mask(blank, "0"), errors="coerce")
        for row in table.index[values.isna()]:
            errors.append(
                f"Ability.csv 第 {row + 1} 列（{table.at[row, 'player']}）"
                f"{METRIC_LABELS[col]}不是數字：'{table.at[row, col]}'"
            )
        table[col] = values
    if errors:
        return ValidationResult(False, errors, warnings)
    return ValidationResult(True, warnings=warnings, data=table.reset_index(drop=True))


def time_players(wide: pd.DataFrame) -> List[str]:
    return [c for c in wide.columns if c not in (DATE_COLUMN, TIME_COLUMN)]


def time_to_attendance(wide: pd.DataFrame) -> Tuple[Optional[pd.DataFrame], Optional[pd.DataFrame], List[str]]:
    """網頁上修改後的寬表 → (可出席名單 slot/player, 時段表 slot/日期/時間, 錯誤)。"""
    wide = wide.copy()
    for col in (DATE_COLUMN, TIME_COLUMN):
        wide[col] = wide[col].fillna("").astype(str).str.strip()
    wide = wide.loc[wide[DATE_COLUMN].ne("") | wide[TIME_COLUMN].ne("")].reset_index(drop=True)
    wide[TIME_COLUMN] = wide[TIME_COLUMN].map(normalize_time)

    errors = [
        f"時間表第 {i + 1} 列的日期或時間是空白。"
        for i, (date, time) in enumerate(zip(wide[DATE_COLUMN], wide[TIME_COLUMN]))
        if date == "" or time == ""
    ]
    errors += _time_errors(wide[TIME_COLUMN].where(wide[TIME_COLUMN].ne(""), TIME_SLOTS[0]),
                           row_offset=1)
    wide["slot"] = wide[DATE_COLUMN] + " " + wide[TIME_COLUMN]
    repeated = wide.loc[wide["slot"].duplicated(), "slot"].unique().tolist()
    if repeated:
        errors.append(f"時間表的時段重複出現：{repeated}")
    if errors:
        return None, None, errors

    long = wide.melt(id_vars="slot", value_vars=time_players(wide), var_name="player",
                     value_name="ok")
    attendance = long.loc[long["ok"].fillna(False).astype(bool), ["slot", "player"]]
    slots = wide[["slot", DATE_COLUMN, TIME_COLUMN]]
    return attendance.reset_index(drop=True), slots, []


def clean_ability(table: pd.DataFrame) -> ValidationResult:
    """網頁上修改後的能力表：去掉空白名稱的列，檢查重複名稱，空白分數補 0。"""
    table = table.copy()
    table["player"] = table["player"].fillna("").astype(str).str.strip()
    table = table.loc[table["player"].ne("")]
    duplicated = table.loc[table["player"].duplicated(), "player"].unique().tolist()
    if duplicated:
        return ValidationResult(False, [f"能力表有重複的選手：{duplicated}"])
    cols = list(METRIC_COLUMNS)
    table[cols] = table[cols].apply(pd.to_numeric, errors="coerce").fillna(0)
    return ValidationResult(True, data=table.reset_index(drop=True))


def match_players(time_names: List[str], ability_names: List[str]) -> Tuple[List[str], List[str]]:
    """以完全相同的名稱對應兩份表 → (兩邊都有的選手, 只在時間表、沒有分數的選手)。"""
    ability_set = set(ability_names)
    matched = [p for p in time_names if p in ability_set]
    no_score = [p for p in time_names if p not in ability_set]
    return matched, no_score


# ── 輸出成與原檔相同格式的 CSV（網頁下載用） ────────────────────
def time_csv(wide: pd.DataFrame) -> bytes:
    players = time_players(wide)
    out = wide[[DATE_COLUMN, TIME_COLUMN]].fillna("").astype(str)
    for p in players:
        out[p] = wide[p].fillna(False).astype(bool).map({True: "TRUE", False: "FALSE"})
    rows = [["", "", *players], *out.values.tolist()]
    return pd.DataFrame(rows).to_csv(header=False, index=False).encode("utf-8-sig")


def ability_csv(table: pd.DataFrame) -> bytes:
    rows = [["名稱", *METRIC_LABELS.values()], ["代號", *METRIC_COLUMNS]]
    rows += table[["player", *METRIC_COLUMNS]].astype(object).values.tolist()
    return pd.DataFrame(rows).to_csv(header=False, index=False).encode("utf-8-sig")
