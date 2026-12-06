# 訂單按貨期排序
# 找出訂單款號可生產的生產線
# 按生產線的最早可上線期、材料期和貨期計算產能（天數）
# 列出每條線可用的件數（天數 * 日產能）
# 匯總所有生產線的總件數，檢查是否滿足訂單數
# 分配訂單到優先線和其他線，更新未安排餘數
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
orders.rename(
    columns={'同款': 'style', '最新交期': 'due_date', '標准到廠期': 'material_date', '未排件数': 'quantity', '訂單號': 'order_id'},
    inplace=True)
lines.rename(columns={'產能': 'capacity_per_hour'}, inplace=True)

# 檢查必要欄位
required_order_cols = ['order_id', 'style', 'due_date', 'material_date', 'quantity']
required_line_cols = ['line_id', 'capacity_per_hour', 'style']
for col in required_order_cols:
    if col not in orders.columns:
        raise ValueError(f"訂單數據缺少必要欄位：{col}")
for col in required_line_cols:
    if col not in lines.columns:
        raise ValueError(f"生產線數據缺少必要欄位：{col}")

# 設置初始參數
lines['start_date'] = pd.to_datetime('2025-03-01')  # 若無此欄位，設為默認值
holidays = pd.to_datetime(["2025-03-08", "2025-03-09"])
N_LINES = lines['line_id'].nunique()
PRIORITY_LINE = 1
MIN_LOAD_LINE = 2
HOURS_PER_DAY = 8

# 轉換日期格式
orders['due_date'] = pd.to_datetime(orders['due_date'])
orders['material_date'] = pd.to_datetime(orders['material_date'])

# 按交期排序
orders = orders.sort_values('due_date')


# 向量化的工作日計算
def calculate_workdays(start_dates, end_dates, holidays):
    min_start = min(start_dates.min(), end_dates.min())
    max_end = end_dates.max()
    all_dates = pd.date_range(start=min_start, end=max_end)
    workdays_mask = ~all_dates.isin(holidays)
    workdays = all_dates[workdays_mask]

    def count_days(start, end):
        return len(workdays[(workdays >= start) & (workdays <= end)])

    workday_counts = [count_days(start, end) for start, end in zip(start_dates, end_dates - timedelta(days=1))]
    return np.array(workday_counts)


# 分配訂單到生產線（向量化解法）
def allocate_orders_vectorized(orders, lines, holidays, priority_line, min_load_line, hours_per_day):
    # 將訂單和生產線數據關聯
    order_line_combinations = orders.assign(key=1).merge(lines.assign(key=1), on='key').drop('key', axis=1)
    order_line_combinations = order_line_combinations[
        order_line_combinations['style_x'] == order_line_combinations['style_y']
        ].rename(columns={'style_x': 'style', 'style_y': 'line_style'})

    # 計算每條線的最早開始日期
    order_line_combinations['earliest_start'] = order_line_combinations[['start_date', 'material_date']].max(axis=1)
    order_line_combinations = order_line_combinations[
        order_line_combinations['earliest_start'] < order_line_combinations['due_date']
        ]

    # 向量化計算工作日數和產能
    order_line_combinations['workdays'] = calculate_workdays(
        order_line_combinations['earliest_start'],
        order_line_combinations['due_date'],
        holidays
    )
    order_line_combinations['daily_capacity'] = order_line_combinations['capacity_per_hour'] * hours_per_day
    order_line_combinations['total_capacity'] = order_line_combinations['workdays'] * order_line_combinations[
        'daily_capacity']

    # 按訂單聚合總產能
    capacity_by_order = order_line_combinations.groupby(['order_id', 'style', 'due_date', 'material_date', 'quantity'])[
        'total_capacity'].sum().reset_index()
    capacity_by_order['capacity_sufficient'] = capacity_by_order['total_capacity'] >= capacity_by_order['quantity']

    # 未滿足訂單
    insufficient_orders = capacity_by_order[~capacity_by_order['capacity_sufficient']]
    if not insufficient_orders.empty:
        print(f"警告：以下訂單總產能不足：\n{insufficient_orders[['order_id', 'style', 'quantity', 'total_capacity']]}")

    unallocated_orders = insufficient_orders[['order_id', 'style', 'due_date', 'material_date', 'quantity']].assign(
        line_id='unplan', total_quantity=lambda x: x['quantity'], quantity=0
    )

    # 分配邏輯
    sufficient_orders = capacity_by_order[capacity_by_order['capacity_sufficient']]
    allocation_list = []

    for _, order in sufficient_orders.iterrows():
        order_id = order['order_id']
        style = order['style']
        qty = order['quantity']
        due_date = order['due_date']
        material_date = order['material_date']

        # 篩選可用生產線
        available_lines = order_line_combinations[
            (order_line_combinations['order_id'] == order_id) &
            (order_line_combinations['style'] == style)
            ]

        # 優先分配到 priority_line
        remaining_qty = qty
        priority_lines = available_lines[available_lines['line_id'] == priority_line]
        if not priority_lines.empty:
            line_capacity = priority_lines['total_capacity'].iloc[0]
            alloc_qty = min(line_capacity, remaining_qty)
            allocation_list.append({
                'order_id': order_id, 'line_id': priority_line, 'style': style,
                'due_date': due_date, 'material_date': material_date, 'total_quantity': qty, 'quantity': alloc_qty
            })
            remaining_qty -= alloc_qty

        # 分配剩餘數量到其他線
        if remaining_qty > 0:
            other_lines = available_lines[available_lines['line_id'] != priority_line]
            for _, line in other_lines.iterrows():
                line_id = line['line_id']
                if remaining_qty <= 0:
                    break
                line_capacity = line['total_capacity']
                alloc_qty = min(line_capacity * 0.5 if line_id == min_load_line else line_capacity, remaining_qty)
                allocation_list.append({
                    'order_id': order_id, 'line_id': line_id, 'style': style,
                    'due_date': due_date, 'material_date': material_date, 'total_quantity': qty, 'quantity': alloc_qty
                })
                remaining_qty -= alloc_qty

        if remaining_qty > 0:
            print(f"警告：訂單 {style} (order_id: {order_id}) 未完全分配，剩餘 {remaining_qty}！")

    # 修正：使用 pd.concat 替代 append
    allocation_df = pd.concat([pd.DataFrame(allocation_list), unallocated_orders], ignore_index=True)
    return allocation_df


# 執行分配
result_df = allocate_orders_vectorized(orders, lines, holidays, PRIORITY_LINE, MIN_LOAD_LINE, HOURS_PER_DAY)

# 填充缺失值
result_df.fillna({'due_date': TODAY, 'material_date': TODAY}, inplace=True)
result_df['quantity'] = result_df['quantity'].fillna(0)

# 生成匯總表
pivot_df = pd.pivot_table(result_df,
                          index=['line_id', 'order_id', 'style', 'due_date', 'material_date', 'total_quantity'],
                          values=['quantity'],
                          aggfunc={'quantity': np.sum},
                          fill_value=0)
pivot_df.reset_index(inplace=True)

# 顯示結果
print("\n分配結果：")
print(pivot_df)

# 保存到 Excel
with pd.ExcelWriter('output.xlsx', engine='openpyxl', date_format='yyyy/m/d') as writer:
    pivot_df.to_excel(writer, sheet_name='BYIA', index=False)