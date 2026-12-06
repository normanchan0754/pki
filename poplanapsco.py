from ortools.sat.python import cp_model
import pandas as pd
import numpy as np
from datetime import timedelta

def get_valid_production_days(reference_date, max_days=400, holidays=None):
    """
    生成可生產的日期集合（排除周日 + 假期）
    holidays: list of date objects 或 'YYYY-MM-DD' 字串列表
    """
    if holidays is None:
        holidays = []

    # 轉成 date 物件集合
    holiday_set = set()
    for h in holidays:
        if isinstance(h, str):
            holiday_set.add(pd.to_datetime(h).date())
        elif isinstance(h, (pd.Timestamp, date)):
            holiday_set.add(h.date() if hasattr(h, 'date') else h)

    valid_days = set()
    current = reference_date.date()

    for _ in range(max_days):
        weekday = current.weekday()  # 0=星期一 ... 6=星期日
        if weekday != 6 and current not in holiday_set:  # 排除周日
            valid_days.add(current)
        current += timedelta(days=1)

    return valid_days

def Optimize_co(df,PENALTY_PER_DAY = 4,PREFERRED_MAX_DIST = 12,mins=180,holidays=None ):
    #PENALTY_PER_DAY
    # PENALTY_PER_DAY = 4          # 每超過一天的懲罰權重,越大越強迫同款靠近（建議 2~8）
    # PREFERRED_MAX_DIST = 12      # 希望同款之間距離不超過的天數,建議從 8~20 之間調整（越大越寬鬆）
    print("正在進行生產排程優化...".center(80, "="))

    # # 1. 讀取資料
    # df = pd.read_excel("dataaps.xlsx")
    # 去重，第一天只取一筆


    # 確保所有日期欄位為 datetime
    df.loc[:, 'date']= pd.to_datetime(df['date'], errors='coerce')
    df.loc[:, '標准到廠期'] = pd.to_datetime(df['標准到廠期'], errors='coerce')
    df.loc[:, '最新交期'] = pd.to_datetime(df['最新交期'], errors='coerce')
    # df['date'] = pd.to_datetime(df['date'], errors='coerce')
    # df['標准到廠期'] = pd.to_datetime(df['標准到廠期'], errors='coerce')
    # df['最新交期'] = pd.to_datetime(df['最新交期'], errors='coerce')

    df = df.drop_duplicates(subset=["date",], keep='last').copy()  # 同一天只保留一個款,改成减1天,立即加上 .copy()。這會告訴 Pandas：「這是一個獨立的新物件」，後續的 .loc 操作就不會再觸發警告。
    #df = df.copy()

    # 動態設定基準日期：最早生產日期往前推30天
    earliest_prod_date = df['date'].min()
    if pd.isna(earliest_prod_date):
        reference_date = pd.to_datetime('2025-11-01')
        print("警告：生產日期欄位無有效日期，使用固定基準日 2025-11-01")
    else:
        reference_date = earliest_prod_date - timedelta(days=30)
        print(f"基準日期設定為：{reference_date.date()} "
              f"(最早生產日期 {earliest_prod_date.date()} 前 30 天)")

    # 1. 定義強制的最早開工日期（絕對日期）
    # 因為原一天有兩款，而結果是一天一款，所以會變成排出的日期超出原有的日期范圍，所以要擴大
    min_start_date = pd.to_datetime('2026-05-01').normalize()

    # 2. 將這個日期轉換為相對於 reference_date 的天數
    min_start_day_limit = (min_start_date - reference_date).dt.days if isinstance(min_start_date, pd.Series) else (
                min_start_date - reference_date).days

    # 計算相對天數
    df.loc[:, 'ready_day'] = (df['標准到廠期'] - reference_date).dt.days
    df.loc[:, 'due_day'] = (df['最新交期'] - reference_date).dt.days
    df.loc[:, 'earliest_start'] = df['ready_day'] + 7

    # temp_start = df['ready_day'] + 7
    # df.loc[:, 'earliest_start'] = np.maximum(temp_start, min_start_day_limit)

    # df['ready_day'] = (df['標准到廠期'] - reference_date).dt.days
    # df['due_day'] = (df['最新交期'] - reference_date).dt.days
    # df['earliest_start'] = df['ready_day'] + 7

    # 基本資料提取
    df=df.reset_index()
    orders = df.index.tolist()
    styles = df['同款'].tolist()
    earliest = df['earliest_start'].astype('Int64').tolist()
    deadline = df['due_day'].astype('Int64').tolist()
    orig_dates = df['date'].tolist()
    material_dates = df['標准到廠期'].tolist()      # 新增：材料到廠期
    keys = df['KEY'].tolist()

    print(f'deadline:{deadline}')

    # 生成可生產日期集合（相對天數）
    valid_real_dates = get_valid_production_days(
        reference_date,
        max_days=400,  #最多200天
        holidays=holidays
    )
    # 轉成相對天數（整數）
    valid_rel_days = {(d - reference_date.date()).days for d in valid_real_dates}
    # 2. 時間窗診斷（略，可保留原診斷部分）
    print(f"\n訂單總數：{len(orders)} 筆")
    print(f"\n可生產日期總數（排除周日與假期）：{len(valid_rel_days)} 天")

    # 3. 建立模型
    model = cp_model.CpModel()

    start = {}
    for o in orders:
        min_d = earliest[o]
        max_d = deadline[o]
        if pd.isna(min_d) or pd.isna(max_d) or min_d > max_d:
            print(f"跳過無效訂單 {o}：時間窗 {min_d} ~ {max_d}")
            continue
        min_d, max_d = int(min_d), int(max_d)

        # 只允許落在可生產日期內
        possible_days = [d for d in range(min_d, max_d + 1) if d in valid_rel_days]
        if not possible_days:
            print(f"訂單 {o} 沒有任何可生產日期可用！（已排除周日/假期）")
            continue

        start[o] = model.NewIntVarFromDomain(
            cp_model.Domain.FromValues(possible_days),
            f"start_{o}"
        )

    if not start:
        print("沒有任何訂單可排程！")
        return []

    model.AddAllDifferent(start.values())
    for o in orders:
        if o in start:
            # 強制要求：排程天數 必須小於等於 交期天數
            model.Add(start[o] <= int(deadline[o]))
    # for o, var in start.items():
    #     model.Add(var <= int(deadline[o]))  # 強制要求排程日必須小於等於交期天數


    # 基本目標：整體盡量靠前
    total_start = sum(start[o] for o in start)

    # 4. 同款盡量靠近的軟約束
    # 4. 增加「同款盡量靠近」的軟約束


    extra_cost = []
    for i in range(len(orders)):
        for j in range(i + 1, len(orders)):
            if styles[i] != styles[j]:
                continue

            dist = model.NewIntVar(0, 2000, f"dist_{i}_{j}")
            model.Add(start[i] - start[j] <= dist)
            model.Add(start[j] - start[i] <= dist)

            excess = model.NewIntVar(0, 2000, f"excess_{i}_{j}")
            model.Add(excess >= dist - PREFERRED_MAX_DIST)
            extra_cost.append(excess * PENALTY_PER_DAY)

    if extra_cost:
        model.Minimize(total_start + sum(extra_cost))
    else:
        model.Minimize(total_start)

    # 5. 求解
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = mins    # 3分鐘求解時間，可調整
    solver.parameters.log_search_progress = False   #顯示求講過程
    solver.parameters.num_search_workers = 6   #多執行緒加速

    print(f"\n開始求解（時間限制：{mins}）...")
    status = solver.Solve(model)

    # 6. 結果輸出 - 加入「材料到廠期」
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        print("\n" + "="*90)
        print(f"找到可行解！  總目標值：{solver.ObjectiveValue()}")
        print("="*90 + "\n")

        schedule = []
        for o in orders:
            if o not in start:
                continue
            rel_day = solver.Value(start[o])
            real_date = reference_date + timedelta(days=rel_day)
            orig_date_str = orig_dates[o].strftime('%Y-%m-%d') if pd.notna(orig_dates[o]) else "無資料"
            material_date_str = material_dates[o].strftime('%Y-%m-%d') if pd.notna(material_dates[o]) else "無資料"
            key_id= keys[o]

            schedule.append({
                '相對日期': rel_day,
                '排程日期': real_date.strftime('%Y-%m-%d'),
                '材料到廠期': material_date_str,
                'KEY':key_id,
                '原生產日期': orig_date_str,
                '訂單編號': o,
                '同款': styles[o],
                '交期': df['最新交期'].iloc[o].strftime('%Y-%m-%d') if pd.notna(df['最新交期'].iloc[o]) else "無資料"
            })
        #print('优化后schedule',schedule)
        #按相對日期排序
        schedule.sort(key=lambda x: x['相對日期'])

        print("相對日 | 排程日期   | 材料到廠期  | 原生產日期  | 訂單 | 同款         | 交期       | 換款")
        #print(schedule)
        print("-"*100)

        prev_style = None
        change_count = 0

        for item in schedule:
            ch = "換款" if prev_style is not None and prev_style != item['同款'] else ""
            if ch:
                change_count += 1

            # print(f"{item['相對日期']:7} | {item['排程日期']} | {item['材料到廠期']} | "
            #       f"{item['原生產日期']:11} | {item['訂單編號']:4} | {item['同款']:12} | "
            #       f"{item['交期']} | {ch}")

            prev_style = item['同款']

        print("\n" + "-"*100)
        print(f"實際換款次數：{change_count} 次")
        print(f"基準日期：{reference_date.strftime('%Y-%m-%d')} (相對日期 0)")
        print(f"求解狀態：{'最優解' if status == cp_model.OPTIMAL else '可行解'}")
        print(f"結果長度{len(schedule)}".center(80, "="))
        return schedule
    else:
        print("\n求解失敗")
        if status == cp_model.INFEASIBLE:
            print("→ 模型無解，很可能是時間窗衝突或約束過嚴")
        elif status == cp_model.TIMEOUT:
            print("→ 時間限制內未找到解，可嘗試增加求解時間")
        else:
            print(f"→ 其他狀態：{status}")
        return []


if __name__ == "__main__":
    # 範例假期列表（請自行替換成真實假期）
    HOLIDAY = [
        '2025-12-25',  # 聖誕節
        '2026-01-01',  # 元旦
        '2025-10-10',  # 國慶日（範例）
        # ... 加入你所有的國定假日
    ]
    # 1. 讀取資料
    df = pd.read_excel("dataaps.xlsx")
    schedule = Optimize_co(df, 2, 8,holidays=HOLIDAY)
    change_count=0
    for item in schedule:
        ch = "換款" if prev_style is not None and prev_style != item['同款'] else ""
        if ch:
            change_count += 1

        print(f"{item['相對日期']:7} | {item['排程日期']} | {item['材料到廠期']} | "
              f"{item['原生產日期']:11} | {item['訂單編號']:4} | {item['同款']:12} | "
              f"{item['交期']} | {ch}")

        prev_style = item['同款']