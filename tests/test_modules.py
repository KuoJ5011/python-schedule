"""streamlit/ 底下各模組的測試，使用 test_data/ 的範例資料。"""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import 出席異動重算 as changes
from 時段排序 import parse_date, rank_slots
from 檢驗模組 import (
    ability_csv,
    clean_ability,
    match_players,
    normalize_time,
    parse_ability_csv,
    parse_time_csv,
    read_raw_csv,
    time_csv,
    time_players,
    time_to_attendance,
)
from 資料定義 import METRIC_COLUMNS, TIME_SLOTS
from 選手能力評估 import POSITIONS, assign_positions, lineup_table

TEST_DATA = Path(__file__).resolve().parent.parent / "test_data"


@pytest.fixture
def time_wide():
    res = parse_time_csv(read_raw_csv(TEST_DATA / "Time.csv"))
    assert res.is_valid, res.errors
    return res.data


@pytest.fixture
def ability():
    res = parse_ability_csv(read_raw_csv(TEST_DATA / "Ability.csv"))
    assert res.is_valid, res.errors
    return res.data


# ── 檢驗模組 ────────────────────────────────────────────────────
def test_parse_sample_time(time_wide):
    assert len(time_players(time_wide)) == 10
    assert set(time_wide["時間"]) == set(TIME_SLOTS)  # 8:00-10:00 統一成 08:00-10:00
    assert time_wide.loc[0, "日期"] == "1月1日"
    assert time_wide.loc[1, "日期"] == "1月1日"  # 同一天只寫一次的日期會往下補
    assert bool(time_wide.loc[0, "陳婷琳"]) is True
    assert bool(time_wide.loc[0, "許翔凱"]) is False


def test_parse_sample_ability(ability):
    assert list(ability.columns) == ["player", *METRIC_COLUMNS]
    assert len(ability) == 12
    assert ability.set_index("player").loc["廖萱晴"].tolist() == [5, 5, 8, 1, 1, 2, 5]


def test_rejects_bad_values():
    raw = pd.DataFrame([["", "", "A"], ["1月1日", "8:00-10:00", "maybe"]])
    res = parse_time_csv(raw)
    assert not res.is_valid and any("maybe" in e for e in res.errors)

    raw = pd.DataFrame([["", "", "A"], ["1月1日", "07:00-08:00", "TRUE"]])
    res = parse_time_csv(raw)
    assert not res.is_valid and any("07:00-08:00" in e for e in res.errors)

    raw = pd.DataFrame([["代號", *METRIC_COLUMNS], ["A", "x", *["1"] * 6]])
    res = parse_ability_csv(raw)
    assert not res.is_valid and any("'x'" in e for e in res.errors)


def test_blank_scores_become_zero_with_warning():
    raw = pd.DataFrame([["代號", *METRIC_COLUMNS], ["A", "", *["1"] * 6]])
    res = parse_ability_csv(raw)
    assert res.is_valid
    assert res.data.loc[0, "a"] == 0
    assert res.warnings


def test_normalize_time():
    assert normalize_time("8:00-10:00") == "08:00-10:00"
    assert normalize_time(" 16:00 – 18:00 ") == "16:00-18:00"


def test_csv_round_trip(time_wide, ability):
    again = parse_time_csv(read_raw_csv(__import__("io").BytesIO(time_csv(time_wide))))
    assert again.is_valid and again.data.equals(time_wide)
    again = parse_ability_csv(read_raw_csv(__import__("io").BytesIO(ability_csv(ability))))
    assert again.is_valid
    pd.testing.assert_frame_equal(again.data, ability, check_dtype=False)


def test_time_to_attendance_and_matching(time_wide, ability):
    attendance, slots, errors = time_to_attendance(time_wide)
    assert errors == []
    assert len(slots) == len(time_wide) == 155
    assert {"slot", "player"} == set(attendance.columns)
    assert ("1月1日 08:00-10:00", "陳婷琳") in set(attendance.itertuples(index=False, name=None))
    matched, no_score = match_players(time_players(time_wide), ability["player"].tolist())
    assert len(matched) == 10 and no_score == []
    assert clean_ability(ability).is_valid


# ── 時段排序 ────────────────────────────────────────────────────
def test_parse_date():
    assert parse_date("1月2日", 2027) == date(2027, 1, 2)
    assert parse_date("1/2", 2027) == date(2027, 1, 2)
    assert parse_date("2027-01-02", 1999) == date(2027, 1, 2)
    assert parse_date("abc", 2027) is None


def test_rank_slots_rules():
    slots = pd.DataFrame({
        "slot": ["s1", "s2", "s3"],
        "日期": ["1月1日", "1月2日", "1月2日"],  # 2027-01-02 是星期六
        "時間": ["08:00-10:00", "10:00-12:00", "08:00-10:00"],
    })
    attendance = pd.DataFrame({
        "slot": ["s1"] * 4 + ["s2"] * 3 + ["s3"] * 2,
        "player": list("ABCD") + list("ABC") + list("AB"),
    })
    ranked = rank_slots(slots, attendance, min_attendees=3, holiday_weight=2, year=2027)
    # s2：3 人 + 假日 2 = 5 > s1：4 人；s3 只有 2 人，人數不足排最後
    assert ranked["slot"].tolist() == ["s2", "s1", "s3"]
    assert ranked["可安排"].tolist() == [True, True, False]
    assert ranked.loc[0, "星期"] == "星期六" and ranked.loc[0, "總分"] == 5

    no_weight = rank_slots(slots, attendance, min_attendees=3, holiday_weight=0, year=2027)
    assert no_weight["slot"].tolist() == ["s1", "s2", "s3"]


# ── 選手能力評估 ────────────────────────────────────────────────
def test_assign_positions_matches_original_script(ability):
    # 與原本 選手能力評估.py 跑 test_data/Ability.csv 的輸出相同
    table = lineup_table(assign_positions(ability))
    assert table.loc["順位1"].tolist() == [
        "黃佑哲 (45)", "劉承婷 (43)", "林哲承 (42)", "許翔凱 (48)", "陳婷琳 (66)", "王恩安 (46)",
    ]
    assert table.loc["順位2", "正一"] == "鄭恩凱 (33)"


def test_assign_positions_small_roster(ability):
    result = assign_positions(ability.head(4))
    assert len(result) == 4 and set(result["順位"]) == {1}
    assert result["player"].is_unique
    assert set(result["辯位"]) <= set(POSITIONS)


# ── 出席異動重算 ────────────────────────────────────────────────
def test_leave_and_additions_persist(tmp_path, ability):
    db = tmp_path / "attendance.sqlite3"
    changes.initialize_attendance_database(db)
    changes.set_attendance_status(db, "s1", "陳婷琳", "leave")
    assert changes.load_absences(db) == {"s1": ["陳婷琳"]}
    changes.set_attendance_status(db, "s1", "陳婷琳", "available")
    assert changes.load_absences(db) == {}

    assert changes.add_attendance(db, "s1", "王恩安") is True
    assert changes.add_attendance(db, "s1", "王恩安") is False
    additions = changes.load_additions(db)
    attendance = pd.DataFrame({"slot": ["s1"], "player": ["陳婷琳"]})
    merged = changes.merge_additions(attendance, additions, ["s1"], ["陳婷琳", "王恩安"])
    assert set(merged["player"]) == {"陳婷琳", "王恩安"}


def test_recalculate_slot_and_message(ability):
    availability = ability.assign(slot="s1")
    before = changes.recalculate_slot(availability, "s1", [], required_players=3)
    assert len(before["starting"]) == 6 and before["eligible"]
    leaving = before["starting"]["player"].iloc[0]
    after = changes.recalculate_slot(availability, "s1", [leaving], required_players=3)
    assert leaving not in set(after["assignment"]["player"])
    message = changes.build_change_message("s1", leaving, "請假", before, after, 3)
    assert "遞補上場" in message
