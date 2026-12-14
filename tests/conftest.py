import sys
from pathlib import Path

# 讓測試可以直接 import streamlit/ 底下的模組
ROOT = Path(__file__).resolve().parent.parent / "streamlit"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
