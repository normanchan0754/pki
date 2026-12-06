#基於多條生產線、訂單貨期和材料到廠期的生產排程系統
# 訂單按貨期排列
# 找出訂單款號可生產的生產線
# 按生產線的最早可上線期和材料期,DUE DATE找產能（天數）
# 列出每條線可用的件數（天數*日產能）
# 匯總所有生產線的總件數，看是否可滿足定單數（這裏還沒有看到交期）
#
# 開始分配：
# 找到優先分配的生產線，還可以設哪些最後安排
# 計算可生產的數量（未安排余數和最大生產線）
# 排入生產線，並更新未安排余數
#
# 如果還有余數，再找其它生產線（最小負載）
# 未安排余數不要全部安排，可以加入比例，如0.5
#
# 判斷是否為最後一條線
# 最後一條數承擔所有的余數
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# 當前日期
TODAY = datetime.today().replace(hour=0, minute=0, second=0, microsecond=0)

# 讀取數據並驗證
try:
    orders = pd.read_excel('APS.xlsx', sheet_name='PO PLAN', header=0, na_values=['NA'])
    lines = pd.read_excel('APS.xlsx', sheet_name='capacities', header=0, na_values=['NA'])
except FileNotFoundError:
    raise Exception("找不到 APS.xlsx 文件！")
# 統一欄位名稱
orders.rename(columns={'同款': 'style', '最新交期': 'due_date', '標准到廠期': 'material_date', '未排件数': 'quantity', '訂單號': 'order_id'}, inplace=True)
lines.rename(columns={'產能': 'capacity_per_hour'}, inplace=True)  # 假設產能單位是每小時

# 檢查必要欄位
required_order_cols = ['order_id', 'style', 'due_date', 'material_date', 'quantity']
required_line_cols = ['line_id', 'capacity_per_hour', 'style']
for col in required_order_cols:
    if col not in orders.columns:
        raise ValueError(f"訂單數據缺少必要欄位：{col}")
for col in required_line_cols:
    if col not in lines.columns:
        raise ValueError(f"生產線數據缺少必要欄位：{col}")
    
# orders = pd.read_excel('APS.xlsx', sheet_name='PO PLAN', header=0, index_col=None, na_values=['NA'])
# orders.rename(columns={'同款': 'style','最新交期': 'due_date','標准到廠期': 'material_date','未排件数': 'quantity',}, inplace=True)
# # 假設數據
# # orders = [
# #     {"style": "S1", "due_date": "2025-03-15", "material_date": "2025-03-01", "quantity": 1000},
# #     {"style": "S2", "due_date": "2025-03-20", "material_date": "2025-03-05", "quantity": 1500},
# #     {"style": "S3", "due_date": "2025-03-10", "material_date": "2025-02-28", "quantity": 800}
# # ]
# lines = pd.read_excel('APS.xlsx', sheet_name='capacities', header=0, index_col=None, na_values=['NA'])
# lines["start_date"] = pd.to_datetime('2025-03-01')
# # lines = {
# #     0: {"capacity": 50, "start_date": "2025-03-01"},
# #     1: {"capacity": 60, "start_date": "2025-03-03"},
# #     2: {"capacity": 40, "start_date": "2025-03-02"}
# # }

lines['start_date'] = pd.to_datetime('2025-03-01')  # 若 Excel 中無此欄位，設為默認值
N_LINES = lines["line_id"].nunique()
holidays = ["2025-03-08", "2025-03-09"]
PRIORITY_LINE = 1  # 優先線
MIN_LOAD_LINE = 2  # 最小化負載線
HOURS_PER_DAY = 8  # 每天工作小時數
MIN_BATCH_SIZE = 1000  # 最小生产批次数量
SWITCH_TIME = 4  # 款号切换所需小时数
MAX_HOURS_PER_DAY = 10  # 每天最大工作小时数（8小时正常 + 2小时加班）
GRACE_PERIOD = 3  # 交期宽限天数


# 轉換日期格式
orders['due_date'] = pd.to_datetime(orders['due_date'])
orders['material_date'] = pd.to_datetime(orders['material_date'])

# 計算工作日數（排除假期）
def count_workdays(start_date, end_date, holidays):
    date_range = pd.date_range(start_date, end_date)
    workdays = [d for d in date_range if d.strftime('%Y-%m-%d') not in holidays]
    return len(workdays)


# 按交期排序訂單
orders = orders.sort_values("due_date")



# 分配訂單到生產線，返回按小時的 Pandas DataFrame，包含訂單詳細資訊並填充空檔
def allocate_orders(orders, lines, holidays, priority_line, min_load_line, hours_per_day):
    allocation_list = []  # 用於收集按小時分配結果
    unallocated_orders = []  # 用於收集未分配的訂單
    line_schedules = {i: {} for i in range(N_LINES)}  # 每條線的日期-小時使用表
    line_current_style = {i: None for i in range(N_LINES)}  # 跟踪每条线的当前款号
    print(line_schedules)
    # 分配訂單
    for _, order in orders.iterrows():
        order_id = order["order_id"]
        style = order["style"]
        qty = order["quantity"]
        material_date = order["material_date"]
        due_date = order["due_date"]

        # 找到可生產該款號的生產線
        available_lines = lines[lines["style"] == style]
        # 沒有找到可生產的生產線，修改：按大類來找
        if available_lines.empty:
            print(f"錯誤：訂單 {style} (order_id: {order_id}) 無可用的生產線！")
            unallocated_orders.append({
                "order_id": order_id,
                "line_id": 'unplan',
                "style": style,
                "due_date": due_date,
                "material_date": material_date,
                "total_quantity": qty,
                "date": pd.NaT,
                # "date": datetime.date(2099,12,31),
                #"date": None,
                "hours_used": 0,
                "quantity": 0
            })
            continue

        # 計算每條線的可用產能
        total_capacity = 0
        line_hours = {}
        for _, line in available_lines.iterrows():
            line_id = line["line_id"]
            earliest_start = max(line["start_date"], material_date)
            if earliest_start >= due_date:
                continue

            current_date = earliest_start
            # 訂單在此生產線需要多少小時可以完成
            hours_needed = qty / line["capacity_per_hour"]
            # 滿足條線（上線和貨期），生產線有多少小時可以生產
            hours_available = 0
            # 從最早上線期，每一天有多少小時可以生產

            while current_date < due_date:
                if current_date.strftime('%Y-%m-%d') not in holidays:
                    #get 找出當前生產線，該日期已經使用的小時
                    hours_used = line_schedules[line_id].get(current_date, 0)
                    hours_available += max(0, hours_per_day - hours_used)
                current_date += timedelta(days=1)
            # 此生產線是否可以滿足此PO QTY, 如果可以，排入訂單
            if hours_available * line["capacity_per_hour"] >= qty:
                line_hours[line_id] = {"hours_needed": hours_needed, "capacity_per_hour": line["capacity_per_hour"]}
                total_capacity += hours_available * line["capacity_per_hour"]

        # 此生產線不可以滿足此PO QTY, 記入UNPLAN,修改：滿足一些數量
        if total_capacity < qty:
            print(f"警告：訂單 {style} (order_id: {order_id}) 的總產能不足（需求 {qty}，產能 {total_capacity}）！")
            unallocated_orders.append({
                "order_id": order_id,
                "line_id": 'unplan',
                "style": style,
                "due_date": due_date,
                "material_date": material_date,
                "total_quantity": qty,
                "date": pd.NaT,
                # "date": datetime.date(2099,12,31),
                #"date": None,
                "hours_used": 0,
                "quantity": 0
            })
            continue

        # 優先分配給 priority_line
        remaining_qty = qty
        priority_lines = available_lines[available_lines["line_id"] == priority_line]
        if not priority_lines.empty and priority_line in line_hours:
            line = priority_lines.iloc[0]
            line_id = line["line_id"]
            capacity_per_hour = line["capacity_per_hour"]

            current_date = max(line["start_date"], material_date)
            effective_due_date = due_date + timedelta(days=GRACE_PERIOD)  # 有效截止日期
            while remaining_qty > 0 and current_date < effective_due_date:
            #while remaining_qty > 0 and current_date < due_date:
                if current_date.strftime('%Y-%m-%d') not in holidays:
                    hours_used = line_schedules[line_id].get(current_date, 0)
                    switch_penalty = SWITCH_TIME if line_current_style[line_id] != style and line_current_style[
                        line_id] is not None else 0
                    hours_available = max(0, hours_per_day - hours_used)
                    if hours_available > 0:
                        qty_per_hour = min(capacity_per_hour * hours_available, remaining_qty)
                        delay_days = max(0, (current_date - due_date).days)  # 计算延迟天数
                        allocation_list.append({
                            "order_id": order_id,
                            "line_id": line_id,
                            "style": style,
                            "due_date": due_date,
                            "material_date": material_date,
                            "total_quantity": qty,
                            "date": current_date,
                            "hours_used": qty_per_hour / capacity_per_hour + switch_penalty,
                            "quantity": qty_per_hour,
                            "switch_time": switch_penalty, # 新增字段记录切换时间，轉款
                            "delay_days": delay_days  # 新增字段记录延迟天数
                        })
                        line_schedules[line_id][
                            current_date] = hours_used + qty_per_hour / capacity_per_hour + switch_penalty
                        line_current_style[line_id] = style  # 更新当前款号
                        remaining_qty -= qty_per_hour
                current_date += timedelta(days=1)

        # 若優先線分配後仍有剩餘，分配給其他線
        if remaining_qty > 0:
            other_lines = available_lines[available_lines["line_id"] != priority_line]
            total_other_capacity = other_lines["capacity_per_hour"].sum() * hours_per_day
            min_load_factor = 0.5  # 減少 min_load_line 的負載比例

            for _, line in other_lines.iterrows():
                line_id = line["line_id"]
                if remaining_qty <= 0 or line_id not in line_hours:
                    break
                capacity_per_hour = line["capacity_per_hour"]

                if line_id == min_load_line:
                    adjusted_capacity = capacity_per_hour * min_load_factor
                else:
                    adjusted_capacity = capacity_per_hour

                current_date = max(line["start_date"], material_date)
                while remaining_qty > 0 and current_date < due_date:
                    if current_date.strftime('%Y-%m-%d') not in holidays:
                        hours_used = line_schedules[line_id].get(current_date, 0)
                        hours_available = max(0, hours_per_day - hours_used)
                        if hours_available > 0:
                            qty_per_hour = min(capacity_per_hour * hours_available, remaining_qty)
                            allocation_list.append({
                                "order_id": order_id,
                                "line_id": line_id,
                                "style": style,
                                "due_date": due_date,
                                "material_date": material_date,
                                "total_quantity": qty,
                                "date": current_date,
                                "hours_used": qty_per_hour / capacity_per_hour,
                                "quantity": qty_per_hour
                            })
                            line_schedules[line_id][current_date] = hours_used + qty_per_hour / capacity_per_hour
                            remaining_qty -= qty_per_hour
                    current_date += timedelta(days=1)

        if remaining_qty > 0:
            print(f"警告：訂單 {style} (order_id: {order_id}) 未完全分配，剩餘 {remaining_qty}！")

    # 將分配結果轉為 DataFrame
    allocation_df = pd.DataFrame(allocation_list)

    # 填充空檔日期並加入未排訂單
    final_allocation_list = allocation_list + unallocated_orders
    for line_id in range(N_LINES):
        line_start = lines[lines["line_id"] == line_id]["start_date"].min()
        line_end = orders["due_date"].max()
        date_range = pd.date_range(line_start, line_end)

        allocated_dates = set(allocation_df[allocation_df["line_id"] == line_id]["date"].dt.date.unique())
        for current_date in date_range:
            if current_date.strftime('%Y-%m-%d') not in holidays:
                if current_date.date() not in allocated_dates:
                    final_allocation_list.append({
                        "order_id": None,
                        "line_id": line_id,
                        "style": "BLANK",
                        "due_date": None,
                        "material_date": None,
                        "total_quantity": 0,
                        "date": current_date,
                        "hours_used": 0,
                        "quantity": 0
                    })

    # 最終結果 DataFrame
    final_allocation_df = pd.DataFrame(final_allocation_list)
    return final_allocation_df


# 執行分配
result_df = allocate_orders(orders, lines, holidays, PRIORITY_LINE, MIN_LOAD_LINE, HOURS_PER_DAY)

# 顯示結果
print("\n分配結果 (Pandas DataFrame):")
# print(result_df)
result_df['due_date'].fillna(datetime.today(), inplace=True)
result_df['material_date'].fillna(datetime.today(), inplace=True)
result_df['date'].fillna(datetime.today(), inplace=True)
result_df['line_id'].fillna('待排', inplace=True)
result_df.fillna(0, inplace=True)

# result_df = pd.pivot_table(result_df,
#                            index=['line_id', 'order_id', 'style', 'due_date', 'material_date', 'total_quantity', ],
#                            values=['date', 'quantity'],
#                            aggfunc={'quantity': [np.sum], 'date': [np.min, np.max]}, fill_value='0')
result_df = pd.pivot_table(result_df,
                           index=['line_id', 'order_id', 'style', 'due_date', 'material_date', 'total_quantity'],
                           values=['date', 'quantity', 'switch_time', 'delay_days'],
                           aggfunc={'quantity': np.sum, 'date': [np.min, np.max], 'switch_time': np.sum, 'delay_days': np.max},
                           fill_value=0)
result_df.columns = [''.join(col).strip().replace('sum', '').replace('date', '') for col in
                     result_df.columns.values]
result_df.reset_index(inplace=True)
result_df.sort_values(['line_id','amin', 'style',], inplace=True)

writer = pd.ExcelWriter('output.xlsx', engine='openpyxl', date_format='yyyy/m/d')  # 结果文件
result_df.to_excel(writer, sheet_name='BYIA', index=False)
writer.close()