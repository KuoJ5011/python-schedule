from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Dict, Iterable, Mapping

import pandas as pd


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


def set_attendance_status(
    database_file: Path,
    slot: str,
    player: str,
    status: str,
) -> None:
    if status not in {"available", "leave"}:
        raise ValueError("status must be 'available' or 'leave'")

    with closing(sqlite3.connect(database_file)) as db, db:
        if status == "available":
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
            """
            SELECT slot, player
            FROM attendance_changes
            WHERE status = 'leave'
            ORDER BY slot, player
            """
        ).fetchall()

    absences: Dict[str, list[str]] = {}
    for slot, player in rows:
        absences.setdefault(slot, []).append(player)
    return absences


def apply_attendance_changes(
    attendance: pd.DataFrame,
    absences: Mapping[str, Iterable[str]],
) -> pd.DataFrame:
    if attendance.empty:
        return attendance.copy()

    available = attendance.copy()
    absent_mask = pd.Series(False, index=available.index)
    for slot, players in absences.items():
        absent_players = set(players)
        absent_mask |= (
            available["slot"].eq(slot)
            & available["player"].isin(absent_players)
        )
    return available.loc[~absent_mask].copy()


def recalculate_slot(
    availability: pd.DataFrame,
    slot: str,
    absences: Iterable[str],
    required_players: int = 3,
) -> dict:
    absent_players = set(absences)
    roster = (
        availability.loc[
            availability["slot"].eq(slot)
            & ~availability["player"].isin(absent_players)
        ]
        .drop_duplicates("player")
        .sort_values(["score", "player"], ascending=[False, True])
        .reset_index(drop=True)
    )

    starting = roster.head(required_players).copy()
    reserves = roster.iloc[required_players:].copy()
    return {
        "slot": slot,
        "roster": roster,
        "starting": starting,
        "reserves": reserves,
        "eligible": len(roster) >= required_players,
        "count": len(roster),
    }


def recalculate_summary(
    availability: pd.DataFrame,
    slots: Iterable[str],
    absences: Mapping[str, Iterable[str]],
    required_players: int = 3,
) -> pd.DataFrame:
    available = apply_attendance_changes(availability, absences)
    summary = (
        available.groupby("slot", sort=False)
        .agg(
            count=("player", "size"),
            preference=("preference", "sum"),
            players=("player", "、".join),
        )
        .reindex(list(slots))
        .fillna({"count": 0, "preference": 0, "players": "無"})
    )
    summary[["count", "preference"]] = summary[["count", "preference"]].astype(int)
    summary["ranking_score"] = summary["count"] * 2 + summary["preference"]
    summary["eligible"] = summary["count"] >= required_players
    return summary.sort_values(
        ["eligible", "ranking_score", "count"],
        ascending=False,
        kind="stable",
    )


def build_change_message(
    slot: str,
    player: str,
    action: str,
    old_result: dict,
    new_result: dict,
    required_players: int = 3,
) -> str:
    message = f"{slot}｜{player}已{action}。"

    old_ids = set(old_result["starting"]["player"])
    new_ids = set(new_result["starting"]["player"])
    new_starters = [
        name
        for name in new_result["starting"]["player"].tolist()
        if name not in old_ids
    ]
    if new_starters:
        message += f"遞補上場：{'、'.join(new_starters)}。"

    if old_result["eligible"] and not new_result["eligible"]:
        message += f"此時段由足額降為不足額（目前 {new_result['count']} 人，門檻 {required_players} 人）。"
    elif not old_result["eligible"] and new_result["eligible"]:
        message += f"此時段已達最低門檻（目前 {new_result['count']} 人）。"
    else:
        message += f"目前可出席 {new_result['count']} 人，門檻 {required_players} 人；{'可安排' if new_result['eligible'] else '人數不足'}。"
    return message