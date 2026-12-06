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


#選手能力評估(未完成，目前考慮當同一個選手在多個位置都是最高分時的情況，還未考慮多個選手在同一位置獲得相同最高分的情況)
df2 = pd.read_csv("時間表 - 能力評估.csv",header = 2, encoding = "utf-8-sig")
cols_position = ["正一","正二","正三","反一","反二","反三"]

#檢查一個maxpoint底下是否有多個選手
def check_dup_same_maxpoint(df,col):
  #col單一欄位
  max_mixpoint = df[col].max()
  player = df.loc[df[col] == max_mixpoint, "代號"].tolist()
  return player,max_mixpoint

#決定位置
def decide_position(df,col,playerlist,checklist):
  #col多欄位 col_position
  dict_decision = {}
  for i in range(len(checklist)):
    gap_list = []
    for j in checklist[i]:
      max_mixpoint = df[col[int(j)]].max()
      second_mixpoint = sorted(df[col[int(j)]],reverse = True)[1]
      gap = max_mixpoint-second_mixpoint
      gap_list.append(gap)
    
    best_local_idx = gap_list.index(max(gap_list))
    best_col_idx = checklist[i][best_local_idx]
    
    best_col = col[best_col_idx]
    best_player = playerlist[i]
    dict_decision[best_player] = best_col
  return dict_decision


dup_list = []
for i in range(6):
 print(check_dup_same_maxpoint(df2, cols_position[i]))
 dup_list.append(check_dup_same_maxpoint(df2,cols_position[i])[0][0])
#counts = Counter(dup_list)印出Counter({'P43': 4, 'P22': 1, 'P30': 1})
pos = defaultdict(list)
for i ,x in enumerate(dup_list):
  pos[x].append(i)
print(decide_position(df2,cols_position,list(dict(pos).keys()),list(dict(pos).values())))
