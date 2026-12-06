import pandas as pd
import numpy as np
from datetime import datetime, timedelta
print(pd.__version__)


# 讀取數據並驗證
try:
    orders = pd.read_excel('APS.xlsx', sheet_name='PO PLAN', header=0, na_values=['NA'])
    lines = pd.read_excel('APS.xlsx', sheet_name='capacities', header=0, na_values=['NA'])
except FileNotFoundError:
    raise Exception("找不到 APS.xlsx 文件！")
orders.rename(columns={'同款': 'style', '最新交期': 'due_date', '標准到廠期': 'material_date', '未排件数': 'quantity', '訂單號': 'order_id'}, inplace=True)
lines.rename(columns={'產能': 'capacity_per_hour'}, inplace=True)
# 檢查必要欄位
required_order_cols = [ 'style', 'due_date', 'material_date', 'quantity']
required_line_cols = ['line_name', 'capacity_per_hour', 'style', 'switch_time', 'priority','style_available_date']

for col in required_order_cols:
    if col not in orders.columns:
        raise ValueError(f"訂單數據缺少必要欄位：{col}")
for col in required_line_cols:
    if col not in lines.columns:
        raise ValueError(f"生產線數據缺少必要欄位：{col}")

# 轉換日期格式
orders['due_date'] = pd.to_datetime(orders['due_date'])
orders['material_date'] = pd.to_datetime(orders['material_date'])
# 1. 轉成數字並保存映射關係
lines['line_id'], unique_values = pd.factorize(lines['line_name'])
# # 2. 轉回原值
# lines['group1'] = unique_values[lines['line_id1']]
# print(lines)




#從幾月開始
lines['start_date'] = pd.to_datetime('2025-03-01')

N_LINES = lines["line_id"].nunique()
holidays = ["2025-03-08", "2025-03-09"]
MIN_LOAD_LINE = 2
HOURS_PER_DAY = 9.5
MAX_HOURS_PER_DAY = 9.5
MIN_BATCH_SIZE = 1000
GRACE_PERIOD = 3  #可以遲期的天數
PRE_LEADTIME = 7 #料到廠最早上線天數

# 當前日期
TODAY = datetime.today().replace(hour=0, minute=0, second=0, microsecond=0)

# 按交期排序訂單
orders = orders.sort_values("due_date")


def count_workdays(start_date, end_date, holidays):
    date_range = pd.date_range(start=start_date, end=end_date)
    workdays = [d for d in date_range if d.strftime('%Y-%m-%d') not in holidays and d.weekday() < 6]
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

def allocate_orders(orders, lines, holidays, min_load_line, hours_per_day):
    orders['order_id'] = orders.index
    allocation_list = []
    unallocated_orders = []
    line_schedules = {i: {} for i in range(N_LINES)}  # 存放排程
    line_current_style = {i: None for i in range(N_LINES)}  # 跟踪當前款式
    line_style_switched = {i: set() for i in range(N_LINES)}  # 記錄每條線已切換過的款式

    for _, order in orders.iterrows():
        order_id = order["order_id"]
        style = order["style"]
        original_qty = order["quantity"]
        material_date = order["material_date"]
        due_date = order["due_date"]
        # 篩選可生產該款式的生產線，並按 priority 排序
        available_lines = lines[lines["style"] == style].sort_values('priority')
        if available_lines.empty:
            print(f"錯誤：訂單 {style} (order_id: {order_id}) 無可用的生產線！")
            unallocated_orders.append({
                "order_id": order_id, "line_id": 'unplan', "style": style, "due_date": due_date,
                "material_date": material_date, "total_quantity": original_qty, "date": pd.NaT,
                "hours_used": 0, "quantity": original_qty, "switch_time": 0, "delay_days": 0
            })
            continue

        # 計算總產能
        total_capacity = 0
        line_hours = {}
        for _, line in available_lines.iterrows():
            line_id = line["line_id"]
            earliest_start = max(line["start_date"], material_date+timedelta(PRE_LEADTIME),line["style_available_date"])
            if earliest_start >= due_date:
                continue

            date_range = pd.date_range(start=earliest_start, end=due_date)
            workdays = [d for d in date_range if d.strftime('%Y-%m-%d') not in holidays and d.weekday() < 6]
            hours_needed = original_qty / line["capacity_per_hour"]
            hours_available = 0
            for workday in workdays:
                hours_used = line_schedules[line_id].get(workday, 0)
                hours_available += max(0, hours_per_day - hours_used)
            if hours_available > 0:
                line_hours[line_id] = {"hours_needed": hours_needed, "capacity_per_hour": line["capacity_per_hour"]}
                total_capacity += hours_available * line["capacity_per_hour"]

        # 如果總產能不足，拆分訂單
        if total_capacity < original_qty:
            print(f"警告：訂單 {style} (order_id: {order_id}) 總產能不足（需求 {original_qty}，產能 {total_capacity}），將拆分訂單")
            qty_to_allocate = total_capacity
            remaining_qty_after_split = original_qty - total_capacity
        else:
            qty_to_allocate = original_qty
            remaining_qty_after_split = 0

        # 分配當前訂單數量
        remaining_qty = qty_to_allocate
        for _, line in available_lines.iterrows():
            line_id = line["line_id"]
            if remaining_qty <= 0 or line_id not in line_hours:
                break
            capacity_per_hour = line["capacity_per_hour"]
            switch_time = line["switch_time"]
            adjusted_capacity = capacity_per_hour

            current_date = max(line["start_date"], material_date+timedelta(PRE_LEADTIME),line["style_available_date"])
            effective_due_date = due_date + timedelta(days=GRACE_PERIOD)
            date_range = pd.date_range(start=current_date, end=effective_due_date)
            workdays = [d for d in date_range if d.strftime('%Y-%m-%d') not in holidays and d.weekday() < 6]
            for workday in workdays:
                if remaining_qty <= 0:
                    break
                hours_used = line_schedules[line_id].get(workday, 0)
                switch_penalty = switch_time if (style not in line_style_switched[line_id] and line_current_style[line_id] != style) else 0
                hours_available = max(0, hours_per_day - hours_used)
                if hours_available > 0:
                    qty_per_hour = min(adjusted_capacity * hours_available, remaining_qty)
                    delay_days = max(0, (workday - due_date).days)
                    allocation_list.append({
                        "order_id": order_id, "line_id": line_id, "style": style, "due_date": due_date,
                        "material_date": material_date, "total_quantity": original_qty, "date": workday,
                        "hours_used": qty_per_hour / capacity_per_hour + switch_penalty,
                        "quantity": qty_per_hour, "switch_time": switch_penalty, "delay_days": delay_days
                    })
                    line_schedules[line_id][workday] = hours_used + qty_per_hour / capacity_per_hour + switch_penalty
                    if switch_penalty > 0:
                        line_style_switched[line_id].add(style)
                    line_current_style[line_id] = style
                    remaining_qty -= qty_per_hour

        # 處理拆分後的剩餘數量（作為新訂單）
        if remaining_qty_after_split > 0:
            print(f"訂單 {style} (order_id: {order_id}) 拆分後剩餘 {remaining_qty_after_split}/{original_qty}，將作為新訂單處理")
            unallocated_orders.append({
                "order_id": f"{order_id}_split", "line_id": 'unplan', "style": style, "due_date": due_date,
                "material_date": material_date, "total_quantity": original_qty, "date": pd.NaT,
                "hours_used": 0, "quantity": remaining_qty_after_split, "switch_time": 0, "delay_days": 0
            })

        # 如果當前分配仍有剩餘，記錄未分配
        if remaining_qty > 0:
            print(f"警告：訂單 {style} (order_id: {order_id}) 未完全分配，剩餘 {remaining_qty}/{qty_to_allocate}")
            unallocated_orders.append({
                "order_id": order_id, "line_id": 'unplan', "style": style, "due_date": due_date,
                "material_date": material_date, "total_quantity": qty_to_allocate, "date": pd.NaT,
                "hours_used": 0, "quantity": remaining_qty, "switch_time": 0, "delay_days": 0
            })

    # 填充空檔日期並加入未排訂單
    final_allocation_list = allocation_list + unallocated_orders
    for line_id in range(N_LINES):
        line_start = lines[lines["line_id"] == line_id]["start_date"].min()
        # 改為排程的最大日期
        #line_end = orders["due_date"].max()
        #line_end   = allocation_list[allocation_list["line_id"] == line_id]["date"].max()
        # 使用列表推導式篩選出 order_id = 2 的 qty 值
        line_temp = [item["date"] for item in allocation_list if item["line_id"] == line_id]

        # 計算最大值
        line_end = max(line_temp)

        print(line_start,line_end)
        date_range = pd.date_range(start=line_start, end=line_end)
        workdays = [d for d in date_range if d.strftime('%Y-%m-%d') not in holidays and d.weekday() < 6]
        allocated_dates = set(pd.DataFrame(allocation_list)[pd.DataFrame(allocation_list)["line_id"] == line_id]["date"].dt.date.unique())
        for workday in workdays:
            if workday.date() not in allocated_dates:
                final_allocation_list.append({
                    "order_id": None, "line_id": line_id, "style": "BLANK", "due_date": None,
                    "material_date": None, "total_quantity": 1, "date": workday,
                    "hours_used": 0, "quantity": 1, "switch_time": 0, "delay_days": 0
                })

    return pd.DataFrame(final_allocation_list)


# 執行分配
result_df = allocate_orders(orders, lines, holidays, MIN_LOAD_LINE, HOURS_PER_DAY)

# 後處理
writer = pd.ExcelWriter('output.xlsx', engine='openpyxl', date_format='yyyy/m/d')

result_df['due_date'].fillna(datetime.today(), inplace=True)
result_df['material_date'].fillna(datetime.today(), inplace=True)
result_df['date'].fillna(datetime.today(), inplace=True)
result_df['line_id'].fillna('待排', inplace=True)
result_df.fillna(0, inplace=True)

# 2. 轉回原值
#result_df['line_id']=result_df['line_id'].apply(lambda s:99 if s=='unplan' else s)
#result_df['line_name'] = unique_values[result_df['line_id']]
result_df['line_name'] = result_df['line_id'].apply(lambda s:unique_values[s] if s!='unplan' else s)


# 按 STYLE 分組，並按 DATE 排序
result_df = result_df.sort_values(["line_name","date",])
result_df.to_excel(writer, sheet_name='DAILY', index=False)

# 計算日期差異和 STYLE 變化
#result_df['date_diff'] = result_df['date'].diff().dt.days.fillna(0)
# 只看工作天的變化，COUNT DAY 要減一
# 計算不含星期日的日期差異
result_df['date_diff'] = 0
for i in range(1, len(result_df)):
    prev_date = result_df.iloc[i-1]['date']
    curr_date = result_df.iloc[i]['date']
    result_df.loc[i, 'date_diff'] = count_workdays(prev_date, curr_date,holidays)-1   #減當天

#計算STYLE的變化，要改LINE + STYLE
result_df['style_change'] = (result_df['style'] != result_df['style'].shift()).fillna(False)
result_df['group'] = (result_df['style_change'] | (result_df['date_diff'] > 1)).cumsum()

# 按 STYLE 和 group 分組，計算 DATE_BEGIN, DATE_END 和 QTY 總和
result_df = (result_df.groupby(['line_name', 'order_id', 'style', 'due_date', 'material_date', 'total_quantity','group'])
             .agg(DATE_BEGIN=("date", "min"),
                  DATE_END=("date", "max"),
                  QTY=("quantity", "sum"),
                  SWITCH=("switch_time", "sum"),
                  DELAY=("delay_days", "max")
                  )
             .reset_index())



# result_df = pd.pivot_table(result_df,
#                            index=['line_name', 'order_id', 'style', 'due_date', 'material_date', 'total_quantity'],
#                            values=['date', 'quantity', 'switch_time', 'delay_days'],
#                            aggfunc={'quantity': np.sum, 'date': [np.min, np.max], 'switch_time': np.sum, 'delay_days': np.max},
#                            fill_value=0)
# result_df.columns = [''.join(col).strip().replace('sum', '').replace('date', '') for col in result_df.columns.values]
# result_df.reset_index(inplace=True)
# result_df.sort_values(['line_name', 'amin', 'style'], inplace=True)
#
# date_columns = ['due_date', 'material_date', 'amin', 'amax']
# for col in date_columns:
#     result_df[col] = pd.to_datetime(result_df[col]).dt.date


result_df.to_excel(writer, sheet_name='Sewing', index=False)
writer.close()
