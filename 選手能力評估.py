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
import pandas as pd
import numpy as np
from scipy.optimize import linear_sum_assignment
#資料準備
df = pd.read_csv("Ability.csv", header = 1, encoding="utf-8-sig")
df.insert(8,"總計",df["a"]+df["b"]+df["c"]+df["d"]+df["e"])
df.insert(9,"正一",df["a"]+2*df["b"]+3*df["c"]+2*df["d"])
df.insert(10,"正二",df["a"]+2*df["b"]+df["c"]+2*df["d"]+2*df["e"])
df.insert(11,"正三",df["a"]+df["b"]+2*df["c"]+2*df["d"]+3*df["e"])
df.insert(12,"反一",df["a"]+2*df["b"]+2*df["c"]+2*df["e"])
df.insert(13,"反二",df["a"]+3*df["b"]+2*df["c"]+2*df["d"])
df.insert(14,"反三",df["a"]+2*df["b"]+df["c"]+2*df["d"]+3*df["e"])

#排順位、決定順位權重底數
K = 3
B = 10000

#取得選手在個欄位的分數表(人數*6)和名字
names = df["代號"].to_numpy()
cols = ["正一","正二","正三","反一","反二","反三"]
matrix = df[cols].to_numpy(dtype = np.int64)

#加上一項修正處理總分同分狀況
tb = (df["總計"]+0.01*(df["f"]-df["g"])).rank(method = "first").to_numpy().astype(int)
tb_col = tb.reshape(-1,1)

#每個順位都做一張表(*該順位的權重)
blocks = []
for i in range(1,K+1):
  W = B**(K+1-i)
  d_matrix = matrix*W+tb_col*(K+1-i)
  blocks.append(d_matrix)
  
#把表結合成一張大表
big_matrix = np.hstack(blocks)

#跑module分配
r,c = linear_sum_assignment(big_matrix,maximize = True)

#轉換回欄位和順位
final_list = []
for i,j in zip(r,c):
 final_list.append({"欄位":cols[j%6],"順位":j//6+1,"選手":names[i],"分數":matrix[i,j%6]})
result = pd.DataFrame(final_list)

#輸出成表格
result["顯示"] = result["選手"] + " (" + result["分數"].astype(str)+")"
table = result.pivot(index = "順位",columns = "欄位", values = "顯示")
table = table[cols]
table.index = [f"順位{i}" for i in range(1, len(table) + 1)]
table = table.fillna("-")

#匯出
table.to_csv("上場順位表.csv",encoding = "utf-8-sig")
