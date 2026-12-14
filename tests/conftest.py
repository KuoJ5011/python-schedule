import sys
from pathlib import Path

# 讓測試可以直接 import 專案根目錄的模組（檢驗模組、資料定義）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
