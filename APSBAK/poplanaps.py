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
lines.rename(columns={'產能': 'capacity_per_hour'}, inplace=True)

# 新增：檢查 lines 中是否包含 'switch_time' 和 'priority' 欄位
if 'switch_time' not in lines.columns:
    raise ValueError("生產線數據缺少 'switch_time' 欄位！")
if 'priority' not in lines.columns:
    raise ValueError("生產線數據缺少 'priority' 欄位！")

# 檢查必要欄位
required_order_cols = ['order_id', 'style', 'due_date', 'material_date', 'quantity']
required_line_cols = ['line_id', 'capacity_per_hour', 'style', 'switch_time', 'priority']
for col in required_order_cols:
    if col not in orders.columns:
        raise ValueError(f"訂單數據缺少必要欄位：{col}")
for col in required_line_cols:
    if col not in lines.columns:
        raise ValueError(f"生產線數據缺少必要欄位：{col}")

lines['start_date'] = pd.to_datetime('2025-03-01')
N_LINES = lines["line_id"].nunique()
holidays = ["2025-03-08", "2025-03-09"]
MIN_LOAD_LINE = 2
HOURS_PER_DAY = 8
MIN_BATCH_SIZE = 1000
MAX_HOURS_PER_DAY = 10
GRACE_PERIOD = 3

# 轉換日期格式
orders['due_date'] = pd.to_datetime(orders['due_date'])
orders['material_date'] = pd.to_datetime(orders['material_date'])

def count_workdays(start_date, end_date, holidays):
    workdays = pd.bdate_range(start=start_date, end=end_date, holidays=holidays, weekmask="Mon Tue Wed Thu Fri Sat")
    return len(workdays)
    # date_range = pd.date_range(start_date, end_date)
    # # 排除周日（weekday() == 6）或周末（weekday() >= 5）
    # workdays = [
    #     d for d in date_range
    #     if d.strftime('%Y-%m-%d') not in holidays  # 排除節假日
    #     and d.weekday() < 6  # 僅保留星期一到星期六（周日為6）
    #     # 如果要排除整個周末，改為 d.weekday() < 5（星期一到星期五）
    # ]
    # return len(workdays)

# 按交期排序訂單
orders = orders.sort_values("due_date")

def allocate_orders(orders, lines, holidays, min_load_line, hours_per_day):
    allocation_list = []
    unallocated_orders = []
    line_schedules = {i: {} for i in range(N_LINES)} # 存放排程
    line_current_style = {i: None for i in range(N_LINES)}  # 跟踪當前款式
    line_style_switched = {i: set() for i in range(N_LINES)}  # 記錄每條線已切換過的款式

    for _, order in orders.iterrows():  #排好順序進行LOOP
        order_id = order["order_id"]
        style = order["style"]
        original_qty = order["quantity"]
        material_date = order["material_date"]
        due_date = order["due_date"]

        # 篩選可生產該款式的生產線，並按 priority 排序
        available_lines = lines[lines["style"] == style].sort_values('priority')
        if available_lines.empty:
            print(f"錯誤：訂單 {style} (order_id: {order_id}) 無可用的生產線！")
            #是否轉換到其它生產線，即加入到available_lines中
            unallocated_orders.append({
                "order_id": order_id, "line_id": 'unplan', "style": style, "due_date": due_date,
                "material_date": material_date, "total_quantity": original_qty, "date": pd.NaT,
                "hours_used": 0, "quantity": original_qty, "switch_time": 0, "delay_days": 0
            })
            continue

        # 計算總產能
        total_capacity = 0
        line_hours = {}
        for _, line in available_lines.iterrows():  #在生產線中進行找找
            line_id = line["line_id"]
            earliest_start = max(line["start_date"], material_date)
            if earliest_start >= due_date:  #這裏還什麼都沒做
                continue

            current_date = earliest_start
            hours_needed = original_qty / line["capacity_per_hour"]
            hours_available = 0

            # workdays = pd.bdate_range(start=start_date, end=end_date, holidays=holidays,
            #                           weekmask="Mon Tue Wed Thu Fri Sat")
            # for workday in workdays:
            # 使用 pd.bdate_range 生成工作日範圍（星期一到星期六）
            # workdays = pd.bdate_range(start=earliest_start, end=due_date, holidays=holidays,
            #                           weekmask="Mon Tue Wed Thu Fri Sat")
            # hours_needed = original_qty / line["capacity_per_hour"]
            # hours_available = 0
            # for workday in workdays:
            #     hours_used = line_schedules[line_id].get(workday, 0)
            #     hours_available += max(0, hours_per_day - hours_used)
            # if hours_available > 0:
            #     line_hours[line_id] = {"hours_needed": hours_needed, "capacity_per_hour": line["capacity_per_hour"]}
            #     total_capacity += hours_available * line["capacity_per_hour"]
            while current_date < due_date:  #從開始日期到due_date
                if current_date.strftime('%Y-%m-%d') not in holidays and (current_date.weekday() < 6):  # 排除周日
                    hours_used = line_schedules[line_id].get(current_date, 0)
                    hours_available += max(0, hours_per_day - hours_used)  #可用的工時
                current_date += timedelta(days=1)
            if hours_available > 0:
                line_hours[line_id] = {"hours_needed": hours_needed, "capacity_per_hour": line["capacity_per_hour"]}
                total_capacity += hours_available * line["capacity_per_hour"]  #產能

        # 如果總產能不足，拆分訂單
        if total_capacity < original_qty:
            print(f"警告：訂單 {style} (order_id: {order_id}) 總產能不足（需求 {original_qty}，產能 {total_capacity}），將拆分訂單")
            # 拆分為當前產能部分和剩餘部分
            qty_to_allocate = total_capacity  # 當前可分配數量
            remaining_qty_after_split = original_qty - total_capacity  # 剩餘部分作為新訂單
        else:
            qty_to_allocate = original_qty  # 直接分配原始數量
            remaining_qty_after_split = 0

        # 分配當前訂單數量
        remaining_qty = qty_to_allocate
        for _, line in available_lines.iterrows():  #再一次按生產線進行分配，這裏要先排序
            line_id = line["line_id"]
            if remaining_qty <= 0 or line_id not in line_hours:
                break
            capacity_per_hour = line["capacity_per_hour"]
            switch_time = line["switch_time"]
            #這一行應該要去掉
            #adjusted_capacity = capacity_per_hour * 0.5 if line_id == min_load_line else capacity_per_hour
            adjusted_capacity = capacity_per_hour

            current_date = max(line["start_date"], material_date)
            effective_due_date = due_date + timedelta(days=GRACE_PERIOD)  #可以延期的天數
            while remaining_qty > 0 and current_date < effective_due_date:
                if current_date.strftime('%Y-%m-%d') not in holidays and (current_date.weekday() < 6):
                    hours_used = line_schedules[line_id].get(current_date, 0)
                    #轉款的時間，第一次需要
                    switch_penalty = switch_time if (style not in line_style_switched[line_id] and line_current_style[line_id] != style) else 0
                    hours_available = max(0, hours_per_day - hours_used)
                    if hours_available > 0:
                        qty_per_hour = min(adjusted_capacity * hours_available, remaining_qty)
                        delay_days = max(0, (current_date - due_date).days)
                        allocation_list.append({
                            "order_id": order_id, "line_id": line_id, "style": style, "due_date": due_date,
                            "material_date": material_date, "total_quantity": original_qty, "date": current_date,
                            "hours_used": qty_per_hour / capacity_per_hour + switch_penalty,
                            "quantity": qty_per_hour, "switch_time": switch_penalty, "delay_days": delay_days
                        })
                        line_schedules[line_id][current_date] = hours_used + qty_per_hour / capacity_per_hour + switch_penalty
                        if switch_penalty > 0:
                            line_style_switched[line_id].add(style)
                        line_current_style[line_id] = style
                        remaining_qty -= qty_per_hour
                current_date += timedelta(days=1)

        # 處理拆分後的剩餘數量（作為新訂單）
        if remaining_qty_after_split > 0:
            print(f"訂單 {style} (order_id: {order_id}) 拆分後剩餘 {remaining_qty_after_split}/{original_qty}，將作為新訂單處理")
            # 將剩餘數量作為未分配訂單，等待後續處理，已經在前面分配了，total_quantity要記回原來的數量
            unallocated_orders.append({
                "order_id": f"{order_id}_split", "line_id": 'unplan', "style": style, "due_date": due_date,
                "material_date": material_date, "total_quantity": original_qty, "date": pd.NaT,
                "hours_used": 0, "quantity": remaining_qty_after_split, "switch_time": 0, "delay_days": 0
            })

        # 如果當前分配仍有剩餘，記錄未分配
        if remaining_qty > 0:
            print(f"警告：訂單 {style} (order_id: {order_id}) 未完全分配，剩餘 {remaining_qty}/{remaining_qty}")
            unallocated_orders.append({
                "order_id": order_id, "line_id": 'unplan', "style": style, "due_date": due_date,
                "material_date": material_date, "total_quantity": qty_to_allocate, "date": pd.NaT,
                "hours_used": 0, "quantity": remaining_qty, "switch_time": 0, "delay_days": 0
            })

    # 填充空檔日期並加入未排訂單
    final_allocation_list = allocation_list + unallocated_orders
    for line_id in range(N_LINES):
        line_start = lines[lines["line_id"] == line_id]["start_date"].min()
        line_end = orders["due_date"].max()
        date_range = pd.date_range(line_start, line_end)
        allocated_dates = set(pd.DataFrame(allocation_list)[pd.DataFrame(allocation_list)["line_id"] == line_id]["date"].dt.date.unique())
        for current_date in date_range:
            if current_date.strftime('%Y-%m-%d') not in holidays and (current_date.weekday() < 6) and current_date.date() not in allocated_dates:
                final_allocation_list.append({
                    "order_id": None, "line_id": line_id, "style": "BLANK", "due_date": None,
                    "material_date": None, "total_quantity": 0, "date": current_date,
                    "hours_used": 0, "quantity": 0, "switch_time": 0, "delay_days": 0
                })

    return pd.DataFrame(final_allocation_list)

# 執行分配
result_df = allocate_orders(orders, lines, holidays, MIN_LOAD_LINE, HOURS_PER_DAY)

# 執行分配
result_df = allocate_orders(orders, lines, holidays, MIN_LOAD_LINE, HOURS_PER_DAY)

# 後處理
result_df['due_date'].fillna(datetime.today(), inplace=True)
result_df['material_date'].fillna(datetime.today(), inplace=True)
result_df['date'].fillna(datetime.today(), inplace=True)
result_df['line_id'].fillna('待排', inplace=True)
result_df.fillna(0, inplace=True)

result_df = pd.pivot_table(result_df,
                           index=['line_id', 'order_id', 'style', 'due_date', 'material_date', 'total_quantity'],
                           values=['date', 'quantity', 'switch_time', 'delay_days'],
                           aggfunc={'quantity': np.sum, 'date': [np.min, np.max], 'switch_time': np.sum, 'delay_days': np.max},
                           fill_value=0)
result_df.columns = [''.join(col).strip().replace('sum', '').replace('date', '') for col in result_df.columns.values]
result_df.reset_index(inplace=True)
result_df.sort_values(['line_id', 'amin', 'style'], inplace=True)

date_columns = ['due_date', 'material_date', 'amin', 'amax']
for col in date_columns:
    result_df[col] = pd.to_datetime(result_df[col]).dt.date

writer = pd.ExcelWriter('output.xlsx', engine='openpyxl', date_format='yyyy/m/d')
result_df.to_excel(writer, sheet_name='BYIA', index=False)
writer.close()