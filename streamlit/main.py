"""選手排班的 Streamlit 介面。

在網頁上傳兩個 CSV（兩個都上傳後才會顯示資料）：
    Time.csv     選手可出席時段：第一列為選手名稱（人數不限），之後每列一個時段
    Ability.csv  選手分數：「代號」列下方每列一位選手
兩份表以「完全相同的選手名稱」對應；只出現在 Ability.csv 的選手不會顯示在網頁上。
上傳後可在網頁上直接修改資料，計算會立即更新，也可以下載修改後的 CSV。

計算都在同目錄的模組：
    檢驗模組.py / 資料定義.py   讀取與檢查 CSV
    時段排序.py                 候選時段排序（最低出席人數、假日加權）
    選手能力評估.py             辯位分數與上場順位分配
    出席異動重算.py             新增出席、請假（存在 SQLite）與重算

啟動：streamlit run main.py
"""
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

import 出席異動重算 as changes
from 時段排序 import rank_slots
from 檢驗模組 import (
    ability_csv,
    clean_ability,
    match_players,
    parse_ability_csv,
    parse_time_csv,
    read_raw_csv,
    time_csv,
    time_players,
    time_to_attendance,
)
from 資料定義 import METRIC_LABELS, STATUS_AVAILABLE, STATUS_LEAVE
from 選手能力評估 import POSITIONS, lineup_table

APP_DIR = Path(__file__).parent
DATABASE_FILE = APP_DIR / "attendance.sqlite3"


def show_errors(errors):
    st.error("資料格式有誤，請修正後再試：\n\n" + "\n".join(f"- {e}" for e in errors))
    st.stop()


st.set_page_config(page_title="選手排班", layout="wide")

# ── 側邊欄：上傳檔案與排班條件 ───────────────────────────────────
with st.sidebar:
    time_upload = st.file_uploader("Time.csv（選手可出席時段）", type="csv")
    ability_upload = st.file_uploader("Ability.csv（選手分數）", type="csv")
    st.header("排班條件")
    min_attendees = st.number_input("最低出席人數", min_value=1, value=6, step=1)
    holiday_weight = st.number_input(
        "假日加權分數", min_value=0.0, value=0.0, step=0.5,
        help="星期六、日的時段總分加上此分數；不想優先安排假日請填 0。",
    )
    year = st.number_input(
        "時間表的年份", min_value=2000, max_value=2100, value=date.today().year, step=1,
        help="Time.csv 的日期（例如 1月1日）沒有年份，用來判斷星期幾與是否為假日。",
    )

missing = [name for name, upload in (("Time.csv", time_upload), ("Ability.csv", ability_upload))
           if upload is None]
if missing:
    st.info(f"請在左側上傳 {'、'.join(missing)}。")
    st.stop()

try:
    parsed_time = parse_time_csv(read_raw_csv(time_upload))
    parsed_ability = parse_ability_csv(read_raw_csv(ability_upload))
except Exception as e:
    show_errors([f"檔案讀取失敗：{e}"])
if parsed_time.errors + parsed_ability.errors:
    show_errors(parsed_time.errors + parsed_ability.errors)

result_tab, time_tab, ability_tab = st.tabs(["排班結果", "編輯時間表", "編輯能力表"])

# ── 在網頁上修改資料 ─────────────────────────────────────────────
# 換了上傳檔案時 key 會改變，編輯內容隨之重設
with time_tab:
    time_wide = st.data_editor(
        parsed_time.data, num_rows="dynamic", hide_index=True,
        key=f"time-editor:{time_upload.file_id}",
    )
    st.download_button("下載修改後的 Time.csv", time_csv(time_wide), "Time.csv", "text/csv")
with ability_tab:
    for warning in parsed_ability.warnings:
        st.caption(warning)
    ability_table = st.data_editor(
        parsed_ability.data,
        num_rows="dynamic",
        hide_index=True,
        key=f"ability-editor:{ability_upload.file_id}",
        column_config={
            "player": st.column_config.TextColumn("代號"),
            **{c: st.column_config.NumberColumn(label) for c, label in METRIC_LABELS.items()},
        },
    )
    st.download_button("下載修改後的 Ability.csv", ability_csv(ability_table),
                       "Ability.csv", "text/csv")

time_attendance, slot_table, time_errors = time_to_attendance(time_wide)
cleaned = clean_ability(ability_table)
if time_errors + cleaned.errors:
    with result_tab:
        show_errors(time_errors + cleaned.errors)

# ── 以相同名稱對應兩份表 ─────────────────────────────────────────
# 只出現在 Ability 的選手不顯示；只出現在 Time 的選手沒有分數，提醒後排除。
matched, no_score = match_players(time_players(time_wide), cleaned.data["player"].tolist())
players = cleaned.data.loc[cleaned.data["player"].isin(matched)]

with result_tab:
    if no_score:
        st.warning(f"以下選手在 Ability 沒有分數，暫不列入排班：{'、'.join(no_score)}")
    if not matched:
        st.info("兩份檔案沒有名稱相同的選手，請確認 Time 第一列的選手名稱與 Ability 的代號一致。")
        st.stop()

# ── 出席異動（資料庫）與重算 ─────────────────────────────────────
changes.initialize_attendance_database(DATABASE_FILE)
slots = slot_table["slot"].tolist()
attendance = changes.merge_additions(
    time_attendance, changes.load_additions(DATABASE_FILE), slots, matched
)
absences = changes.load_absences(DATABASE_FILE)
availability = attendance.merge(players, on="player", validate="many_to_one")
available = changes.apply_attendance_changes(attendance, absences)

ranked = rank_slots(slot_table, available, int(min_attendees), holiday_weight, int(year))

with result_tab:
    st.header("候選時段")
    st.caption(
        f"出席人數達 {int(min_attendees)} 人才可安排。總分 ＝ 出席人數 ＋ 假日加權"
        f"（星期六、日加 {holiday_weight:g} 分），同分時日期、時段早的在前。已扣除請假的選手。"
    )
    st.dataframe(
        ranked.assign(
            狀態=ranked["可安排"].map({True: "可安排", False: "人數不足"}),
            可出席選手=ranked["可出席選手"].map(lambda p: "、".join(p) or "無"),
        )[["狀態", "日期", "星期", "時間", "出席人數", "是否假日", "假日加權", "總分", "可出席選手"]],
        hide_index=True,
    )

    slot = st.selectbox("選擇時段", ranked["slot"].tolist(), key="selected_slot")
    slot_absences = absences.get(slot, [])
    result = changes.recalculate_slot(availability, slot, slot_absences, int(min_attendees))

    st.header("上場與遞補")
    st.caption(
        "依各辯位權重計算分數，用匈牙利演算法分配：每個辯位的順位 1 上場，順位 2、3 為該辯位的遞補。"
        "每位選手只排一個位置。"
    )
    if not result["eligible"]:
        st.warning(f"目前 {result['count']} 人，低於 {int(min_attendees)} 人門檻，請改選其他時段。")
    if result["count"] < len(POSITIONS):
        st.info(f"目前 {result['count']} 人，不足 {len(POSITIONS)} 個辯位，部分辯位空缺。")

    change = st.session_state.get("last_change")
    if change and change["slot"] == slot:
        st.info(change["message"])

    st.subheader("上場順位表")
    st.dataframe(lineup_table(result["assignment"]))
    if result["unassigned"]:
        st.caption("人數超過可排的位置，未排入：" + "、".join(result["unassigned"]))

    with st.expander("此時段選手的能力分數"):
        roster_columns = {"player": "選手", **METRIC_LABELS}
        st.dataframe(
            result["roster"][list(roster_columns)].rename(columns=roster_columns),
            hide_index=True,
        )

    st.header("出席異動")
    st.caption("新增出席與請假都會存進資料庫，重新整理網頁後仍會保留。")
    st.subheader("新增出席者")
    original = availability.loc[availability["slot"].eq(slot)]
    candidates = [p for p in matched if p not in set(original["player"])]
    if candidates:
        new_player = st.selectbox(
            "從選手名冊選擇", candidates, index=None, key=f"add-player:{slot}"
        )
        if st.button("新增出席", disabled=new_player is None):
            changes.add_attendance(DATABASE_FILE, slot, new_player)
            new_rows = players.loc[players["player"].eq(new_player)].assign(slot=slot)
            new_result = changes.recalculate_slot(
                pd.concat([availability, new_rows], ignore_index=True),
                slot, slot_absences, int(min_attendees),
            )
            st.session_state.last_change = {
                "slot": slot,
                "message": changes.build_change_message(
                    slot, new_player, "新增出席", result, new_result, int(min_attendees)
                ),
            }
            st.rerun()
    else:
        st.caption("名冊上的選手都已登記在此時段。")

    st.subheader("請假管理")
    if slot_absences:
        st.write("已請假：" + "、".join(slot_absences))

    player = st.selectbox("選擇要更新的選手", original["player"].tolist(), key=f"player:{slot}")
    is_absent = player in slot_absences
    if st.button("取消請假" if is_absent else "標記請假", type="primary", disabled=player is None):
        status = STATUS_AVAILABLE if is_absent else STATUS_LEAVE
        changes.set_attendance_status(DATABASE_FILE, slot, player, status)
        new_absences = [p for p in slot_absences if p != player] if is_absent \
            else [*slot_absences, player]
        new_result = changes.recalculate_slot(availability, slot, new_absences, int(min_attendees))
        st.session_state.last_change = {
            "slot": slot,
            "message": changes.build_change_message(
                slot, player, "取消請假" if is_absent else "請假",
                result, new_result, int(min_attendees),
            ),
        }
        st.rerun()
