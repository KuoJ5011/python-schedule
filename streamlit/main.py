"""選手排班的 Streamlit 介面。

在網頁上傳兩個 CSV（兩個都上傳後才會顯示資料）：
    Time.csv     選手可出席時段：第一列為選手名稱（人數不限），之後每列一個時段
    Ability.csv  選手分數：「代號」列下方每列一位選手（P1、P2…）
兩份表以「完全相同的選手名稱」對應；只出現在 Ability.csv 的選手不會顯示在網頁上。
上傳後可在網頁上直接修改資料，計算會立即更新，也可以下載修改後的 CSV。

啟動：streamlit run main.py
"""
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
import streamlit as st


REQUIRED_PLAYERS = 3
APP_DIR = Path(__file__).parent
DATABASE_FILE = APP_DIR / "attendance.sqlite3"
DEFAULT_PREFERENCE = 1
DATE_COLUMN, TIME_COLUMN = "日期", "時間"

# Ability.csv 的欄位代號 → 顯示名稱
SCORE_LABELS = {
    "a": "申論",
    "b": "質詢",
    "c": "答辯",
    "d": "攻防",
    "e": "損益",
    "f": "貢獻（加分）",
    "g": "出包（扣分）",
}
SCORE_COLUMNS = list(SCORE_LABELS)
# 綜合分數 ＝ Σ 分數 × 權重
SCORE_WEIGHTS = {col: 1 for col in SCORE_COLUMNS} | {"g": -1}
TRUE_VALUES = {"true", "1", "v", "是"}
FALSE_VALUES = {"false", "0", "x", "否", ""}


# ── 讀取 CSV ────────────────────────────────────────────────────
def read_raw_csv(source):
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


def parse_time(raw):
    """Time.csv → 寬表（日期、時間、每位選手一欄 True/False）與錯誤。

    第一列前兩格空白，之後每格一位選手；第一欄日期（同一天只寫一次），第二欄時間。
    """
    if len(raw) < 2 or raw.shape[1] < 3:
        return None, ["Time.csv 至少要有表頭列、一個時段列，以及日期、時間、一位選手三欄。"]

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
        return None, errors

    body = raw.iloc[1:]
    dates = body[0].replace("", pd.NA).ffill()
    if dates.isna().any():
        errors.append("Time.csv 第 2 列沒有填日期。")
    wide = pd.DataFrame({DATE_COLUMN: dates.fillna("").values, TIME_COLUMN: body[1].values})
    for col, player in players.items():
        text = body[col].str.lower()
        for row in body.index[~text.isin(TRUE_VALUES | FALSE_VALUES)]:
            errors.append(
                f"Time.csv 第 {row + 1} 列（{player}）無法辨識的值 '{body.at[row, col]}'，"
                "請用 TRUE / FALSE。"
            )
        wide[player] = text.isin(TRUE_VALUES).values
    return (None, errors) if errors else (wide, [])


def parse_ability(raw):
    """Ability.csv → player 與 a–g 分數欄，以及錯誤。第一格為「代號」的那一列是欄位代號。"""
    header_rows = raw.index[raw[0].eq("代號")]
    if header_rows.empty:
        return None, ["Ability.csv 找不到第一格為「代號」的欄位代號列。"]
    header = header_rows[0]
    codes = raw.iloc[header].tolist()
    missing = [f"{c}（{SCORE_LABELS[c]}）" for c in SCORE_COLUMNS if c not in codes]
    if missing:
        return None, [f"Ability.csv 缺少欄位代號：{'、'.join(missing)}"]

    table = raw.iloc[header + 1:].copy()
    table.columns = ["player", *codes[1:]]
    table = table.loc[table["player"].ne(""), ["player", *SCORE_COLUMNS]]

    errors = []
    for col in SCORE_COLUMNS:
        values = pd.to_numeric(table[col].replace("", "0"), errors="coerce")
        for row in table.index[values.isna()]:
            errors.append(
                f"Ability.csv 第 {row + 1} 列（{table.at[row, 'player']}）"
                f"{SCORE_LABELS[col]}不是數字：'{table.at[row, col]}'"
            )
        table[col] = values
    return (None, errors) if errors else (table.reset_index(drop=True), [])


# ── 網頁上修改後的資料 → 計算用資料 ─────────────────────────────
def time_to_attendance(wide):
    """寬表 → 可出席名單（slot, player, preference）、時段清單、錯誤。"""
    wide = wide.copy()
    for col in (DATE_COLUMN, TIME_COLUMN):
        wide[col] = wide[col].fillna("").astype(str).str.strip()
    wide = wide.loc[wide[DATE_COLUMN].ne("") | wide[TIME_COLUMN].ne("")]

    errors = [
        f"時間表第 {i + 1} 列的日期或時間是空白。"
        for i, (date, time) in enumerate(zip(wide[DATE_COLUMN], wide[TIME_COLUMN]))
        if date == "" or time == ""
    ]
    wide["slot"] = wide[DATE_COLUMN] + " " + wide[TIME_COLUMN]
    repeated = wide.loc[wide["slot"].duplicated(), "slot"].unique().tolist()
    if repeated:
        errors.append(f"時間表的時段重複出現：{repeated}")
    if errors:
        return None, [], errors

    players = [c for c in wide.columns if c not in (DATE_COLUMN, TIME_COLUMN, "slot")]
    long = wide.melt(id_vars="slot", value_vars=players, var_name="player", value_name="ok")
    attendance = long.loc[long["ok"].fillna(False).astype(bool), ["slot", "player"]]
    return attendance.assign(preference=DEFAULT_PREFERENCE), wide["slot"].tolist(), []


def clean_ability(table):
    """去掉空白代號的列，檢查重複代號，空白分數補 0。"""
    table = table.copy()
    table["player"] = table["player"].fillna("").astype(str).str.strip()
    table = table.loc[table["player"].ne("")]
    duplicated = table.loc[table["player"].duplicated(), "player"].unique().tolist()
    if duplicated:
        return None, [f"能力表有重複的選手代號：{duplicated}"]
    table[SCORE_COLUMNS] = table[SCORE_COLUMNS].apply(pd.to_numeric, errors="coerce").fillna(0)
    return table.reset_index(drop=True), []


# ── 下載修改後的 CSV（與原檔格式相同） ──────────────────────────
def time_csv(wide):
    players = [c for c in wide.columns if c not in (DATE_COLUMN, TIME_COLUMN)]
    out = wide[[DATE_COLUMN, TIME_COLUMN]].fillna("").astype(str)
    for p in players:
        out[p] = wide[p].fillna(False).astype(bool).map({True: "TRUE", False: "FALSE"})
    rows = [["", "", *players], *out.values.tolist()]
    return pd.DataFrame(rows).to_csv(header=False, index=False).encode("utf-8-sig")


def ability_csv(table):
    rows = [["名稱", *SCORE_LABELS.values()], ["代號", *SCORE_COLUMNS]]
    rows += table[["player", *SCORE_COLUMNS]].astype(object).values.tolist()
    return pd.DataFrame(rows).to_csv(header=False, index=False).encode("utf-8-sig")


# ── 新增出席的資料庫 ────────────────────────────────────────────
def initialize_database():
    with closing(sqlite3.connect(DATABASE_FILE)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS added_attendance (
                slot TEXT NOT NULL,
                player TEXT NOT NULL,
                PRIMARY KEY (slot, player)
            )
        """)
        additions = pd.read_sql_query(
            "SELECT slot, player FROM added_attendance ORDER BY slot, player", db
        )
    return additions


def add_attendance(slot, player):
    with closing(sqlite3.connect(DATABASE_FILE)) as db, db:
        result = db.execute(
            "INSERT INTO added_attendance VALUES (?, ?) ON CONFLICT(slot, player) DO NOTHING",
            (slot, player),
        )
        return result.rowcount == 1


def show_errors(errors):
    st.error("資料格式有誤，請修正後再試：\n\n" + "\n".join(f"- {e}" for e in errors))
    st.stop()


st.set_page_config(page_title="選手排班", layout="wide")
st.title("選手排班")

# ── 側邊欄：上傳檔案 ─────────────────────────────────────────────
with st.sidebar:
    st.header("資料來源")
    time_upload = st.file_uploader("Time.csv（選手可出席時段）", type="csv")
    ability_upload = st.file_uploader("Ability.csv（選手分數）", type="csv")

missing = [name for name, upload in (("Time.csv", time_upload), ("Ability.csv", ability_upload))
           if upload is None]
if missing:
    st.info(f"請在左側上傳 {'、'.join(missing)}。")
    st.stop()

try:
    time_wide, time_errors = parse_time(read_raw_csv(time_upload))
    ability_table, ability_errors = parse_ability(read_raw_csv(ability_upload))
except Exception as e:
    show_errors([f"檔案讀取失敗：{e}"])
if time_errors + ability_errors:
    show_errors(time_errors + ability_errors)

result_tab, time_tab, ability_tab = st.tabs(["排班結果", "編輯時間表", "編輯能力表"])

# ── 在網頁上修改資料 ─────────────────────────────────────────────
# 換了上傳檔案時 key 會改變，編輯內容隨之重設
time_key = time_upload.file_id
ability_key = ability_upload.file_id
with time_tab:
    st.caption("勾選代表該選手可出席這個時段。可在最下方新增時段列；修改會立即反映在排班結果。")
    time_wide = st.data_editor(
        time_wide, num_rows="dynamic", hide_index=True, key=f"time-editor:{time_key}"
    )
    st.download_button("下載修改後的 Time.csv", time_csv(time_wide), "Time.csv", "text/csv")
with ability_tab:
    st.caption("每列一位選手。可在最下方新增選手；修改會立即反映在排班結果。")
    ability_table = st.data_editor(
        ability_table,
        num_rows="dynamic",
        hide_index=True,
        key=f"ability-editor:{ability_key}",
        column_config={
            "player": st.column_config.TextColumn("代號"),
            **{c: st.column_config.NumberColumn(label) for c, label in SCORE_LABELS.items()},
        },
    )
    st.download_button("下載修改後的 Ability.csv", ability_csv(ability_table),
                       "Ability.csv", "text/csv")

time_attendance, slots, time_errors = time_to_attendance(time_wide)
players, ability_errors = clean_ability(ability_table)
if time_errors + ability_errors:
    with result_tab:
        show_errors(time_errors + ability_errors)

# ── 以相同名稱對應兩份表 ─────────────────────────────────────────
# 只出現在 Ability 的選手不顯示；只出現在 Time 的選手沒有分數，提醒後排除。
time_players = [c for c in time_wide.columns if c not in (DATE_COLUMN, TIME_COLUMN)]
ability_players = set(players["player"])
matched = [p for p in time_players if p in ability_players]
no_score = [p for p in time_players if p not in ability_players]
players = players.loc[players["player"].isin(matched)].copy()

with result_tab:
    if no_score:
        st.warning(f"以下選手在 Ability 沒有分數，暫不列入排班：{'、'.join(no_score)}")
    if not matched:
        st.info("兩份檔案沒有名稱相同的選手，請確認 Time 第一列的選手名稱與 Ability 的代號一致。")
        st.stop()

players["score"] = sum(players[col] * w for col, w in SCORE_WEIGHTS.items()).round(1)
additions = initialize_database()
attendance = pd.concat(
    [
        time_attendance.loc[time_attendance["player"].isin(matched)],
        additions.loc[additions["slot"].isin(slots) & additions["player"].isin(matched)]
        .assign(preference=DEFAULT_PREFERENCE),
    ],
    ignore_index=True,
).drop_duplicates(["slot", "player"])
availability = attendance.merge(players, on="player", validate="many_to_one")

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

with result_tab:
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
    st.caption("綜合分數 ＝ 申論 ＋ 質詢 ＋ 答辯 ＋ 攻防 ＋ 損益 ＋ 貢獻 − 出包。")
    if len(roster) < REQUIRED_PLAYERS:
        st.warning(f"目前 {len(roster)} 人，低於 {REQUIRED_PLAYERS} 人門檻，請改選其他時段。")

    change = st.session_state.get("last_change")
    if change and change["slot"] == slot:
        st.info(change["message"])

    columns = {"player": "選手", "score": "綜合分數", **SCORE_LABELS}
    st.subheader("上場推薦")
    st.dataframe(starting[list(columns)].rename(columns=columns), hide_index=True)
    st.subheader("遞補順序")
    if reserves.empty:
        st.caption("目前沒有遞補選手。")
    else:
        st.dataframe(reserves[list(columns)].rename(columns=columns), hide_index=True)

    st.header("出席異動")
    st.subheader("新增出席者")
    candidates = [p for p in matched if p not in set(original["player"])]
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
    if st.button(button_label, type="primary", disabled=player is None):
        if is_absent:
            absent_players.remove(player)
        else:
            absent_players.append(player)
        absences[slot] = absent_players
        updated_starting = original.loc[~original["player"].isin(absent_players)].sort_values(
            ["score", "player"], ascending=[False, True]
        ).head(REQUIRED_PLAYERS)
        new_starters = updated_starting.loc[
            ~updated_starting["player"].isin(starting["player"]), "player"
        ]
        action = "取消請假" if is_absent else "請假"
        absent_summary = "、".join(absent_players) if absent_players else "無"
        message = f"{slot}｜{player}已{action}。目前已請假：{absent_summary}。"
        if not new_starters.empty:
            label = "新進上場推薦" if is_absent else "遞補上場"
            message += f"{label}：{'、'.join(new_starters)}。"
        st.session_state.last_change = {"slot": slot, "message": message}
        st.rerun()
