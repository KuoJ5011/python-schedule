"""檢驗模組的基本測試，使用 test_data/ 內的範例資料。

test_data/ 的 CSV 是人工填寫的格式（時間表一列一個時段、能力表多一列「代號」），
與檢驗模組要求的格式不同，因此先轉成 player_id + 時段欄位 / 指標欄位的格式再檢驗。
"""
import io
from pathlib import Path

import pandas as pd
import pytest

import 檢驗模組
from 資料定義 import METRIC_COLUMNS, VALID_PERIODS, SystemDataset

TEST_DATA = Path(__file__).resolve().parent.parent / "test_data"


def _to_buffer(df: pd.DataFrame) -> io.StringIO:
    return io.StringIO(df.to_csv(index=False))


def sample_schedule_csv() -> io.StringIO:
    """把 Time.csv（列：日期 × 時段，欄：選手）轉成 player_id × '<日期>_<時段代號>'。

    範例每天有 5 個時段，但 VALID_PERIODS 只有 4 個，所以只取每天前 4 個時段。
    """
    raw = pd.read_csv(TEST_DATA / "Time.csv", dtype=str, encoding="utf-8-sig")
    day_col, time_col = raw.columns[0], raw.columns[1]
    raw[day_col] = raw[day_col].ffill()
    raw["period_idx"] = raw.groupby(day_col).cumcount()
    raw = raw[raw["period_idx"] < len(VALID_PERIODS)]
    raw["slot"] = raw[day_col] + "_" + raw["period_idx"].map(lambda i: VALID_PERIODS[i])

    players = [c for c in raw.columns if c not in (day_col, time_col, "period_idx", "slot")]
    wide = raw.set_index("slot")[players].T
    wide.index.name = "player_id"
    return _to_buffer(wide.reset_index())


def sample_metrics_csv() -> io.StringIO:
    """把 Ability.csv（第二列為代號 a~g）轉成 player_id + a~g。"""
    raw = pd.read_csv(TEST_DATA / "Ability.csv", dtype=str, encoding="utf-8-sig")
    codes = raw.iloc[0].tolist()  # ['代號', 'a', ..., 'g']
    df = raw.iloc[1:].copy()
    df.columns = ["player_id", *codes[1:]]
    return _to_buffer(df)


def test_module_imports_and_exposes_api():
    assert callable(檢驗模組.validate_schedule_csv)
    assert callable(檢驗模組.validate_metrics_csv)
    assert callable(檢驗模組.load_and_validate_all)


def test_validate_sample_schedule():
    res = 檢驗模組.validate_schedule_csv(sample_schedule_csv())
    assert res.is_valid, res.errors
    assert set(res.data.columns) == {"player_id", "slot_id", "day", "period", "status"}
    assert res.data["player_id"].nunique() == 10
    assert set(res.data["period"]) == set(VALID_PERIODS)
    # 1月1日 8:00-10:00 陳婷琳 為 TRUE、許翔凱 為 FALSE
    first = res.data[res.data["slot_id"] == "1月1日_a"].set_index("player_id")["status"]
    assert first["陳婷琳"] == "available"
    assert first["許翔凱"] == "unavailable"


def test_validate_sample_metrics():
    res = 檢驗模組.validate_metrics_csv(sample_metrics_csv())
    assert res.is_valid, res.errors
    assert list(res.data.columns) == ["player_id", *METRIC_COLUMNS]
    assert len(res.data) == 12
    row = res.data.set_index("player_id").loc["廖萱晴"]
    assert row.tolist() == [5.0, 5.0, 8.0, 1.0, 1.0, 2.0, 5.0]


def test_load_and_validate_all_samples():
    dataset, errors, warnings = 檢驗模組.load_and_validate_all(
        sample_schedule_csv(), sample_metrics_csv()
    )
    assert errors == []
    assert isinstance(dataset, SystemDataset)
    # 黃琳琳、鄭恩凱 只出現在能力表，應產生警告而非錯誤
    assert any("黃琳琳" in w and "鄭恩凱" in w for w in warnings)


def test_rejects_unknown_period_and_bad_checkbox():
    bad_period = io.StringIO("player_id,Day1_a,Day1_z\nP01,TRUE,FALSE\n")
    res = 檢驗模組.validate_schedule_csv(bad_period)
    assert not res.is_valid
    assert any("Day1_z" in e for e in res.errors)

    bad_value = io.StringIO("player_id,Day1_a\nP01,maybe\n")
    res = 檢驗模組.validate_schedule_csv(bad_value)
    assert not res.is_valid
    assert any("maybe" in e for e in res.errors)


def test_template_round_trips():
    sched_csv, metric_csv = 檢驗模組.generate_template_csvs(d for d in ("Day1", "Day2"))
    sched = 檢驗模組.validate_schedule_csv(io.StringIO(sched_csv))
    metrics = 檢驗模組.validate_metrics_csv(io.StringIO(metric_csv))
    assert sched.is_valid, sched.errors
    assert metrics.is_valid, metrics.errors
    assert len(sched.data) == 2 * len(VALID_PERIODS)
