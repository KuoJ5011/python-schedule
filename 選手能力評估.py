#上場順序(未完成，目前只排出綜合分數高低)
import pandas as pd
from collections import Counter
from collections import defaultdict

df = pd.read_csv("sample_availability.csv", encoding="utf-8-sig").drop(columns = ["slot","preference"])
df = df.drop_duplicates()
col_match_points = list(df["match_points"])
col_attendance_rate = list(df["attendance_rate"])
col_contribution_points = list(df["contribution_points"])
col_penalty_points = list(df["penalty_points"])
mix_points = []

for i in range(0,len(list(df["player"]))):
  mixpoint = col_match_points[i] + 0.1*col_attendance_rate[i] + col_contribution_points[i] - col_penalty_points[i]
  mix_points.append({"姓名":list(df["player"])[i],"綜合分數":mixpoint})
mix_points.sort(key=lambda x:x["綜合分數"],reverse=True)
for i in range(5):
 print(*mix_points[i].values())


#選手能力評估
from numpy._core.numerictypes import int64
import numpy as np
from scipy.optimize import linear_sum_assignment
df = pd.read_csv("時間表 - 能力評估.csv",header = 2, encoding = "utf-8-sig")
df2 = df.rename(columns={"Unnamed: 8":"總計"})
cols = ["正一","正二","正三","反一","反二","反三"]
matrix = df2[cols].to_numpy(dtype = int64)
names = df2["代號"].tolist()
K,B = 3,10**4

total = df2.iloc[:,8]
order = np.lexsort((df2["代號"].to_numpy(),total.to_numpy()))
tb = np.empty(len(df2),dtype = int64)
tb[order] = np.arange(len(df2))

big_matrix = np.hstack([matrix*B**(K+1-k)+tb[:,None]*(K+1-k) for k in range(1,K+1)])
r,c = linear_sum_assignment(big_matrix,maximize = True)
table = {p:{}for p in cols}

rows = []
for i,j in zip(r,c):
  pos = j%6
  rank = j//6+1
  rows.append({
      "順位":rank,
      "欄位":cols[pos],
      "選手":names[i],
      "分數":matrix[i,pos],
  })
result = pd.DataFrame(rows)

bitable = result.pivot(index = "順位", columns = "欄位", values = "選手")
bitable = bitable[cols]
bitable.index = [f"順位{k}" for k in bitable.index]
bitable = bitable.fillna("-")
bitable
