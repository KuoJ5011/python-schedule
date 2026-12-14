"""選手能力評估：依各辯位的權重計算分數，再用匈牙利演算法分配上場辯位與順位。

辯位分數（a 申論、b 質詢、c 答辯、d 攻防、e 損益）：
    正一 = a + 2b + 3c + 2d          反一 = a + 2b + 2c + 2e
    正二 = a + 2b + c + 2d + 2e      反二 = a + 3b + 2c + 2d
    正三 = a + b + 2c + 2d + 3e      反三 = a + 2b + c + 2d + 3e
總計 = a + b + c + d + e；總計同分時以 f（貢獻）− g（出包）決定先後。

每個辯位有 K 個順位，順位 1 為上場、之後為該辯位的遞補。每位選手只會被分到一格，
分配時先讓順位 1 的總分最大，再考慮順位 2、3……（以底數 B 加權達成）。

網頁（main.py）對每個時段的可出席選手呼叫 assign_positions()。
直接執行此檔則讀取 Ability.csv（所有選手）並輸出 上場順位表.csv。
"""
from typing import Dict

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

POSITION_WEIGHTS: Dict[str, Dict[str, int]] = {
    "正一": {"a": 1, "b": 2, "c": 3, "d": 2},
    "正二": {"a": 1, "b": 2, "c": 1, "d": 2, "e": 2},
    "正三": {"a": 1, "b": 1, "c": 2, "d": 2, "e": 3},
    "反一": {"a": 1, "b": 2, "c": 2, "e": 2},
    "反二": {"a": 1, "b": 3, "c": 2, "d": 2},
    "反三": {"a": 1, "b": 2, "c": 1, "d": 2, "e": 3},
}
POSITIONS = list(POSITION_WEIGHTS)
K = 3       # 每個辯位排幾個順位
B = 10000   # 順位權重底數：順位越前面權重越大


def add_scores(table: pd.DataFrame) -> pd.DataFrame:
    """在能力表（player、a~g）加上 總計 與 六個辯位分數。"""
    table = table.copy()
    table["總計"] = table[["a", "b", "c", "d", "e"]].sum(axis=1)
    for position, weights in POSITION_WEIGHTS.items():
        table[position] = sum(table[col] * w for col, w in weights.items())
    return table


def assign_positions(table: pd.DataFrame, k: int = K, base: int = B) -> pd.DataFrame:
    """分配辯位與順位。table 需有 player 與 a~g。

    回傳每位被分配到的選手一列：辯位、順位、player、分數（該辯位的分數），
    依順位、辯位排序。選手數超過 6 × k 時，多出的選手不會被分配。
    """
    columns = ["辯位", "順位", "player", "分數"]
    if table.empty:
        return pd.DataFrame(columns=columns)
    scored = add_scores(table).reset_index(drop=True)
    matrix = scored[POSITIONS].to_numpy(dtype=float)

    # 總計同分時的修正：總計（含 0.01 ×（f − g））的名次
    tie_break = (scored["總計"] + 0.01 * (scored["f"] - scored["g"])).rank(method="first")
    tie_break = tie_break.to_numpy().reshape(-1, 1)

    # 每個順位一張表（× 該順位的權重），接成一張大表後跑匈牙利演算法
    blocks = [matrix * base ** (k + 1 - i) + tie_break * (k + 1 - i) for i in range(1, k + 1)]
    rows, cols = linear_sum_assignment(np.hstack(blocks), maximize=True)

    result = pd.DataFrame(
        [
            {
                "辯位": POSITIONS[j % len(POSITIONS)],
                "順位": j // len(POSITIONS) + 1,
                "player": scored.at[i, "player"],
                "分數": matrix[i, j % len(POSITIONS)],
            }
            for i, j in zip(rows, cols)
        ],
        columns=columns,
    )
    result["_pos"] = result["辯位"].map(POSITIONS.index)
    return result.sort_values(["順位", "_pos"]).drop(columns="_pos").reset_index(drop=True)


def lineup_table(assignment: pd.DataFrame) -> pd.DataFrame:
    """分配結果 → 順位 × 辯位 的表格，每格為「選手 (分數)」。"""
    if assignment.empty:
        return pd.DataFrame(columns=POSITIONS)
    shown = assignment.assign(
        顯示=assignment["player"] + " (" + assignment["分數"].map(lambda s: f"{s:g}") + ")"
    )
    table = shown.pivot(index="順位", columns="辯位", values="顯示")
    table = table.reindex(columns=POSITIONS).fillna("-")
    table.index = [f"順位{i}" for i in table.index]
    return table


if __name__ == "__main__":
    import sys
    from pathlib import Path

    from 檢驗模組 import parse_ability_csv, read_raw_csv

    default = Path(__file__).resolve().parent.parent / "test_data" / "Ability.csv"
    path = sys.argv[1] if len(sys.argv) > 1 else default
    parsed = parse_ability_csv(read_raw_csv(path))
    if not parsed.is_valid:
        sys.exit("\n".join(parsed.errors))
    table = lineup_table(assign_positions(parsed.data))
    print(table)
    table.to_csv("上場順位表.csv", encoding="utf-8-sig")
