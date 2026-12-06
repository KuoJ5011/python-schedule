import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
import streamlit as st


REQUIRED_PLAYERS = 3
SAMPLE_FILE = Path(__file__).with_name("sample_availability.csv")
DATABASE_FILE = SAMPLE_FILE.with_name("attendance.sqlite3")
SCORE_COLUMNS = ["match_points", "attendance_rate", "contribution_points", "penalty_points"]
DEFAULT_PREFERENCE = 1


def initialize_database(sample):
    with closing(sqlite3.connect(DATABASE_FILE)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS players (
                player TEXT PRIMARY KEY NOT NULL,
                match_points INTEGER NOT NULL,
                attendance_rate INTEGER NOT NULL,
                contribution_points INTEGER NOT NULL,
                penalty_points INTEGER NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS added_attendance (
                slot TEXT NOT NULL,
                player TEXT NOT NULL REFERENCES players(player),
                PRIMARY KEY (slot, player)
            )
        """)
        db.executemany(
            "INSERT INTO players VALUES (?, ?, ?, ?, ?) ON CONFLICT(player) DO NOTHING",
            sample[["player", *SCORE_COLUMNS]].drop_duplicates("player")
            .itertuples(index=False, name=None),
        )
        players = pd.read_sql_query("SELECT * FROM players ORDER BY player", db)
        additions = pd.read_sql_query(
            "SELECT slot, player FROM added_attendance ORDER BY slot, player", db
        )
    return players, additions


def add_attendance(slot, player):
    with closing(sqlite3.connect(DATABASE_FILE)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        result = db.execute(
            "INSERT INTO added_attendance VALUES (?, ?) ON CONFLICT(slot, player) DO NOTHING",
            (slot, player),
        )
        return result.rowcount == 1


st.set_page_config(page_title="選手排班", layout="wide")
st.title("選手排班")

sample = pd.read_csv(SAMPLE_FILE)
players, additions = initialize_database(sample)
slots = sample["slot"].unique().tolist()
attendance = pd.concat(
    [
        sample[["slot", "player", "preference"]],
        additions.loc[additions["slot"].isin(slots)].assign(preference=DEFAULT_PREFERENCE),
    ],
    ignore_index=True,
).drop_duplicates(["slot", "player"])
availability = attendance.merge(players, on="player", validate="many_to_one")
availability["score"] = (
    availability["match_points"]
    + availability["attendance_rate"] * 0.1
    + availability["contribution_points"]
    - availability["penalty_points"]
).round(1)

absences = st.session_state.setdefault("absences", {})
absent_rows = [
    player in absences.get(slot, [])
    for slot, player in availability[["slot", "player"]].itertuples(index=False, name=None)
]
available = availability.loc[[not absent for absent in absent_rows]]

summary = (
    available.groupby("slot", sort=False)
    .agg(count=("player", "size"), preference=("preference", "sum"),
         players=("player", "、".join))
    .reindex(slots)
    .fillna({"count": 0, "preference": 0, "players": "無"})
)
summary[["count", "preference"]] = summary[["count", "preference"]].astype(int)
summary["ranking_score"] = summary["count"] * 2 + summary["preference"]
summary["eligible"] = summary["count"] >= REQUIRED_PLAYERS
summary = summary.sort_values(
    ["eligible", "ranking_score", "count"], ascending=False, kind="stable"
)

st.header("候選時段")
st.caption("最低 3 人。排序分數為出席人數 × 2 ＋ 偏好總分（可出席 1 分、優先 2 分）。")
st.dataframe(
    summary.assign(status=summary["eligible"].map({True: "可安排", False: "人數不足"}))
    [["status", "count", "preference", "ranking_score", "players"]]
    .rename_axis("時段")
    .reset_index()
    .rename(columns={"status": "狀態", "count": "出席人數", "preference": "偏好總分",
                     "ranking_score": "排序分數", "players": "可出席選手"}),
    hide_index=True,
)

slot = st.selectbox("選擇時段", slots, key="selected_slot")
original = availability.loc[availability["slot"].eq(slot)]
roster = available.loc[available["slot"].eq(slot)].sort_values(
    ["score", "player"], ascending=[False, True]
)
starting = roster.head(REQUIRED_PLAYERS)
reserves = roster.iloc[REQUIRED_PLAYERS:]

st.header("上場與遞補")
st.caption("綜合分數 ＝ 正式賽積分 ＋ 出席率（0–100）× 0.1 ＋ 貢獻分 − 扣分。")
if len(roster) < REQUIRED_PLAYERS:
    st.warning(f"目前 {len(roster)} 人，低於 {REQUIRED_PLAYERS} 人門檻，請改選其他時段。")

change = st.session_state.get("last_change")
if change and change["slot"] == slot:
    st.info(change["message"])

columns = {
    "player": "選手",
    "score": "綜合分數",
    "match_points": "正式賽積分",
    "attendance_rate": "出席率 (%)",
    "contribution_points": "貢獻分",
    "penalty_points": "扣分",
}
st.subheader("上場推薦")
st.dataframe(
    starting[list(columns)].rename(columns=columns),
    hide_index=True,
)
st.subheader("遞補順序")
if reserves.empty:
    st.caption("目前沒有遞補選手。")
else:
    st.dataframe(reserves[list(columns)].rename(columns=columns), hide_index=True)

st.header("出席異動")
st.subheader("新增出席者")
candidates = players.loc[~players["player"].isin(original["player"]), "player"].tolist()
if candidates:
    new_player = st.selectbox(
        "從選手名冊選擇", candidates, index=None, key=f"add-player:{slot}"
    )
    if st.button("新增出席", disabled=new_player is None):
        added = add_attendance(slot, new_player)
        action = "已加入可出席名單" if added else "已在此時段的名單內"
        st.session_state.last_change = {
            "slot": slot,
            "message": f"{slot}｜{new_player}{action}。",
        }
        st.rerun()
else:
    st.caption("名冊上的選手都已登記在此時段。")

st.subheader("請假管理")
absent_players = absences.get(slot, [])
if absent_players:
    st.write("已請假：" + "、".join(absent_players))

player = st.selectbox("選擇要更新的選手", original["player"].tolist(), key=f"player:{slot}")
is_absent = player in absent_players
button_label = "取消請假" if is_absent else "標記請假"
if st.button(button_label, type="primary"):
    if is_absent:
        absent_players.remove(player)
    else:
        absent_players.append(player)
    absences[slot] = absent_players
    updated_starting = original.loc[~original["player"].isin(absent_players)].sort_values(
        ["score", "player"], ascending=[False, True]
    ).head(REQUIRED_PLAYERS)
    new_starters = updated_starting.loc[~updated_starting["player"].isin(starting["player"]), "player"]
    action = "取消請假" if is_absent else "請假"
    message = f"{slot}｜{player}已{action}。"
    if not new_starters.empty:
        label = "新進上場推薦" if is_absent else "遞補上場"
        message += f"{label}：{'、'.join(new_starters)}。"
    st.session_state.last_change = {"slot": slot, "message": message}
    st.rerun()
