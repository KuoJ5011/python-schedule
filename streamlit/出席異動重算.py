"""出席異動（新增出席、請假）的資料庫存取與重算。

異動都存在 SQLite：
    added_attendance    在時間表之外新增的出席（slot, player）
    attendance_changes  請假紀錄（slot, player, status='leave'）
重新整理網頁或重新上傳檔案後，異動仍會保留；以「日期 時間」與選手名稱對應。
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Dict, Iterable, Mapping

import pandas as pd

from 資料定義 import STATUS_AVAILABLE, STATUS_LEAVE
from 選手能力評估 import assign_positions


def initialize_attendance_database(database_file: Path) -> None:
    with closing(sqlite3.connect(database_file)) as db, db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS attendance_changes (
                slot TEXT NOT NULL,
                player TEXT NOT NULL,
                status TEXT NOT NULL,
                PRIMARY KEY (slot, player)
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS added_attendance (
                slot TEXT NOT NULL,
                player TEXT NOT NULL,
                PRIMARY KEY (slot, player)
            )
            """
        )


def set_attendance_status(database_file: Path, slot: str, player: str, status: str) -> None:
    """status 為 'leave' 記錄請假；'available' 取消請假。"""
    if status not in {STATUS_AVAILABLE, STATUS_LEAVE}:
        raise ValueError("status must be 'available' or 'leave'")
    with closing(sqlite3.connect(database_file)) as db, db:
        if status == STATUS_AVAILABLE:
            db.execute(
                "DELETE FROM attendance_changes WHERE slot = ? AND player = ?",
                (slot, player),
            )
        else:
            db.execute(
                """
                INSERT INTO attendance_changes (slot, player, status)
                VALUES (?, ?, ?)
                ON CONFLICT(slot, player) DO UPDATE SET status = excluded.status
                """,
                (slot, player, status),
            )


def load_absences(database_file: Path) -> Dict[str, list[str]]:
    with closing(sqlite3.connect(database_file)) as db:
        rows = db.execute(
            "SELECT slot, player FROM attendance_changes WHERE status = ? ORDER BY slot, player",
            (STATUS_LEAVE,),
        ).fetchall()
    absences: Dict[str, list[str]] = {}
    for slot, player in rows:
        absences.setdefault(slot, []).append(player)
    return absences


def add_attendance(database_file: Path, slot: str, player: str) -> bool:
    """新增出席；回傳 False 表示原本就已新增過。"""
    with closing(sqlite3.connect(database_file)) as db, db:
        result = db.execute(
            "INSERT INTO added_attendance VALUES (?, ?) ON CONFLICT(slot, player) DO NOTHING",
            (slot, player),
        )
        return result.rowcount == 1


def load_additions(database_file: Path) -> pd.DataFrame:
    with closing(sqlite3.connect(database_file)) as db:
        return pd.read_sql_query(
            "SELECT slot, player FROM added_attendance ORDER BY slot, player", db
        )


def merge_additions(attendance: pd.DataFrame, additions: pd.DataFrame,
                    slots: Iterable[str], players: Iterable[str]) -> pd.DataFrame:
    """時間表的可出席名單加上資料庫中的新增出席；只保留現有的時段與選手。"""
    slots, players = set(slots), set(players)
    combined = pd.concat([attendance[["slot", "player"]], additions[["slot", "player"]]],
                         ignore_index=True)
    keep = combined["slot"].isin(slots) & combined["player"].isin(players)
    return combined.loc[keep].drop_duplicates().reset_index(drop=True)


def apply_attendance_changes(
    attendance: pd.DataFrame,
    absences: Mapping[str, Iterable[str]],
) -> pd.DataFrame:
    """扣掉請假的選手。"""
    if attendance.empty:
        return attendance.copy()
    absent_mask = pd.Series(False, index=attendance.index)
    for slot, players in absences.items():
        absent_mask |= attendance["slot"].eq(slot) & attendance["player"].isin(set(players))
    return attendance.loc[~absent_mask].copy()


def recalculate_slot(
    availability: pd.DataFrame,
    slot: str,
    absences: Iterable[str],
    required_players: int = 6,
) -> dict:
    """重算某個時段：扣掉請假後的名單，以選手能力評估分配辯位。

    availability 需有 slot、player 與 a~g。
    starting 為各辯位順位 1（上場），reserves 為順位 2 以後（遞補），
    unassigned 為人數超過 6 × K 而沒有分到辯位的選手。
    """
    absent_players = set(absences)
    roster = (
        availability.loc[
            availability["slot"].eq(slot) & ~availability["player"].isin(absent_players)
        ]
        .drop_duplicates("player")
        .reset_index(drop=True)
    )
    assignment = assign_positions(roster.drop(columns="slot"))
    starting = assignment.loc[assignment["順位"].eq(1)].reset_index(drop=True)
    reserves = assignment.loc[assignment["順位"].gt(1)].reset_index(drop=True)
    unassigned = roster.loc[~roster["player"].isin(assignment["player"]), "player"].tolist()
    return {
        "slot": slot,
        "roster": roster,
        "assignment": assignment,
        "starting": starting,
        "reserves": reserves,
        "unassigned": unassigned,
        "eligible": len(roster) >= required_players,
        "count": len(roster),
    }


def build_change_message(
    slot: str,
    player: str,
    action: str,
    old_result: dict,
    new_result: dict,
    required_players: int = 6,
) -> str:
    message = f"{slot}｜{player}已{action}。"

    old_ids = set(old_result["starting"]["player"])
    new_starters = [
        name for name in new_result["starting"]["player"].tolist() if name not in old_ids
    ]
    if new_starters:
        label = "遞補上場" if action == "請假" else "新進上場"
        message += f"{label}：{'、'.join(new_starters)}。"

    if old_result["eligible"] and not new_result["eligible"]:
        message += f"此時段由足額降為不足額（目前 {new_result['count']} 人，門檻 {required_players} 人）。"
    elif not old_result["eligible"] and new_result["eligible"]:
        message += f"此時段已達最低門檻（目前 {new_result['count']} 人）。"
    else:
        status = "可安排" if new_result["eligible"] else "人數不足"
        message += f"目前可出席 {new_result['count']} 人，門檻 {required_players} 人；{status}。"
    return message
