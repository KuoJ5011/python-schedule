"""候選時段排序。

規則：
- 出席人數達最低出席人數的時段才是候選時段（可安排）。
- 總分 ＝ 出席人數 ＋ 假日加權（星期六、日才加；不想優先安排假日就把加權設 0）。
- 依總分、出席人數由高到低排序，同分時日期早、時段早的在前。

網頁（main.py）由使用者填入最低出席人數、假日加權與年份後呼叫 rank_slots()。
直接執行此檔則以 input() 詢問條件並讀取 Time.csv 印出結果。
"""
import re
from datetime import date, datetime
from typing import Optional

import pandas as pd

from 資料定義 import DATE_COLUMN, TIME_COLUMN, TIME_SLOTS

WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

_MONTH_DAY = re.compile(r"^\s*(\d{1,2})\s*(?:月|/|-)\s*(\d{1,2})\s*日?\s*$")


def parse_date(label: str, year: int) -> Optional[date]:
    """'1月1日'、'1/1'（補上 year）或 '2027-01-01' → date；無法辨識回傳 None。"""
    text = str(label).strip()
    match = _MONTH_DAY.match(text)
    try:
        if match:
            return date(year, int(match.group(1)), int(match.group(2)))
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def is_holiday(day: date) -> bool:
    """星期六、星期日視為假日。"""
    return day.weekday() >= 5


def rank_slots(
    slots: pd.DataFrame,
    attendance: pd.DataFrame,
    min_attendees: int,
    holiday_weight: float = 0,
    year: Optional[int] = None,
) -> pd.DataFrame:
    """所有時段的排序結果，可安排的時段排在前面。

    slots       每個時段一列：slot、日期、時間（日期如 '1月1日'，沒有年份時用 year 補上）
    attendance  實際可出席名單：slot、player（已扣掉請假、加上新增出席）
    回傳欄位：slot、日期、星期、時間、出席人數、是否假日、假日加權、總分、可安排、可出席選手
    """
    year = year or date.today().year
    players = attendance.groupby("slot", sort=False)["player"].agg(list)
    result = slots[["slot", DATE_COLUMN, TIME_COLUMN]].copy()
    parsed = result[DATE_COLUMN].map(lambda d: parse_date(d, year))
    result["星期"] = parsed.map(lambda d: WEEKDAYS[d.weekday()] if d else "")
    result["可出席選手"] = result["slot"].map(players).map(
        lambda p: p if isinstance(p, list) else []
    )
    result["出席人數"] = result["可出席選手"].map(len)
    holiday = parsed.map(lambda d: bool(d) and is_holiday(d))
    result["是否假日"] = holiday.map({True: "是", False: "否"})
    result["假日加權"] = holiday.astype(float) * holiday_weight
    result["總分"] = result["出席人數"] + result["假日加權"]
    result["可安排"] = result["出席人數"] >= min_attendees

    time_order = {slot: i for i, slot in enumerate(TIME_SLOTS)}
    result["_date"] = parsed.map(lambda d: d or date.max)
    result["_time"] = result[TIME_COLUMN].map(lambda t: time_order.get(t, len(TIME_SLOTS)))
    result = result.sort_values(
        ["可安排", "總分", "出席人數", "_date", "_time"],
        ascending=[False, False, False, True, True],
        kind="stable",
    )
    result = result.drop(columns=["_date", "_time"]).reset_index(drop=True)
    return result[["slot", DATE_COLUMN, "星期", TIME_COLUMN, "出席人數", "是否假日",
                   "假日加權", "總分", "可安排", "可出席選手"]]


if __name__ == "__main__":
    import sys

    from 檢驗模組 import parse_time_csv, read_raw_csv, time_to_attendance

    path = sys.argv[1] if len(sys.argv) > 1 else input("請輸入 Time.csv 路徑：").strip()
    min_attendees = int(input("請輸入最低出席人數（例如3人）："))
    holiday_weight = float(input("請輸入假日加權分數（不優先安排假日請填 0）：") or 0)
    year = int(input(f"請輸入年份（直接按 Enter 為 {date.today().year}）：") or date.today().year)

    parsed_time = parse_time_csv(read_raw_csv(path))
    if not parsed_time.is_valid:
        sys.exit("\n".join(parsed_time.errors))
    attendance, slot_table, errors = time_to_attendance(parsed_time.data)
    if errors:
        sys.exit("\n".join(errors))

    ranked = rank_slots(slot_table, attendance, min_attendees, holiday_weight, year)
    candidates = ranked.loc[ranked["可安排"]]
    if candidates.empty:
        print("\n沒有符合最低出席人數的候選時段！")
    for rank, row in enumerate(candidates.itertuples(index=False), start=1):
        print(f"\n第 {rank} 名：{row.日期}（{row.星期}）{row.時間}"
              f"｜出席 {row.出席人數} 人｜假日加權 {row.假日加權}｜總分 {row.總分}")
        print("可出席選手：" + "、".join(row.可出席選手))
