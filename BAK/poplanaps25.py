import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from functools import lru_cache
import logging
from openpyxl import load_workbook
from .myunit import addformula  # 在網頁中才能執行，否則要在__init__中加入

# 創建日誌器
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)  # 設置日誌級別

# 定義日誌格式
formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')

# 檔案處理器
file_handler = logging.FileHandler('app.log', mode='a')
file_handler.setLevel(logging.INFO)
file_handler.setFormatter(formatter)

# 控制台處理器
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(formatter)

# 添加處理器到日誌器
logger.addHandler(file_handler)
logger.addHandler(console_handler)


# 配置類
class Config:
    START_DATE = pd.to_datetime('2025-04-01')
    HOLIDAYS = frozenset(["2025-03-08", "2025-03-09"])  # 使用frozenset提高查找效率
    PRE_LEADTIME = 7
    ASCENDING = True  # 新增參數：True表示正序，False表示倒序
    HOURS_PER_DAY = 9
    MATERIAL_PRIORITY = 1
    TODAY = datetime.today().replace(hour=0, minute=0, second=0, microsecond=0)
    # MAX_HOURS_PER_DAY = 9 #沒有用到
    # MIN_BATCH_SIZE = 1000 #沒有用到
    # GRACE_PERIOD = 3 #沒有用到
    # MIN_LOAD_LINE = 2  #沒有用到
    MAX_BATCH_SIZE = 10000  # 新增：每個小訂單的最大數量

# 緩存工作日計算
@lru_cache(maxsize=128)
def count_workdays(start_date, end_date, holidays):
    date_range = pd.date_range(start=start_date, end=end_date)
    return len([d for d in date_range if d.strftime('%Y-%m-%d') not in holidays and d.weekday() < 6])


# 定義計算工作日差異的函數，新增 date_col 參數
def calc_business_day_diff(group, holidays, date_col='date'):
    # print(f"Processing group: {group['line_name'].iloc[0]}, rows: {len(group)}")
    group = group.sort_values(date_col)  # 按日期排序
    diffs = [0]  # 第一行差異為 0
    for i in range(1, len(group)):
        start_date = group[date_col].iloc[i - 1]
        end_date = group[date_col].iloc[i]
        if start_date == end_date:  # 如果日期相同，差異為 0
            business_days = 0
        else:
            date_range = pd.date_range(start=start_date, end=end_date)
            business_days = len(
                [d for d in date_range if d.strftime('%Y-%m-%d') not in holidays and d.weekday() < 6]) - 1
        diffs.append(max(business_days, 0))  # 確保差異 >= 0
    result_series = pd.Series(diffs, index=group.index)
    # print(f"Group result: {result_series}")
    return result_series


def preprocess_data(orders, lines):
    logger.info("開始數據預處理")
    # 批量日期轉換
    date_cols = ['due_date', 'material_date']
    orders[date_cols] = orders[date_cols].apply(pd.to_datetime)

    # 驗證必要欄位
    required_cols = {
        'orders': ['style', 'due_date', 'material_date', 'quantity', 'grace_period'],
        'lines': ['line_name', 'capacity_per_hour', 'style', 'switch_time', 'style_available_date', 'grace_period']
        # 新增 grace_period
    }
    for data, cols in required_cols.items():
        df = orders if data == 'orders' else lines
        missing = set(cols) - set(df.columns)
        if missing:
            raise ValueError(f"{data}缺少必要欄位：{missing}")

    # # 拆分大訂單，最後在合並訂單如有問題，先去除FORMULA
    # logger.info("開始拆分大訂單")
    # split_orders = []
    # for idx, order in orders.iterrows():
    #     qty = order['quantity']
    #     if qty > Config.MAX_BATCH_SIZE:
    #         num_splits = int(np.ceil(qty / Config.MAX_BATCH_SIZE))  # 向上取整，計算拆分數量
    #         for i in range(num_splits):
    #             new_order = order.copy()
    #             new_order['quantity'] = min(Config.MAX_BATCH_SIZE, qty - i * Config.MAX_BATCH_SIZE)
    #             #還是用舊的ID
    #             new_order['order_id'] = f"{order['order_id']}_{i}"  # 生成唯一 order_id
    #             # new_order['order_id'] = order['order_id']
    #             split_orders.append(new_order)
    #     else:
    #         split_orders.append(order)
    # orders = pd.DataFrame(split_orders)


    # 處理 style_priority，若無此欄則設為預設值
    if 'style_priority' not in orders.columns:
        orders['style_priority'] = 5  # 預設優先級為 5（中間值，範圍假設為 1-10）
    else:
        orders['style_priority'] = pd.to_numeric(orders['style_priority'], errors='coerce').fillna(5)

    # 處理 complexity 和 grace_period
    if 'complexity' not in lines.columns:
        lines['complexity'] = 3
    else:
        lines['complexity'] = pd.to_numeric(lines['complexity'], errors='coerce').fillna(3)

    if 'grace_period' not in lines.columns:
        lines['grace_period'] = 0  # 預設值
    else:
        lines['grace_period'] = pd.to_numeric(lines['grace_period'], errors='coerce').fillna(3)

    # 編碼 line_id
    lines['line_id'], unique_values = pd.factorize(lines['line_name'])
    lines['start_date'] = Config.START_DATE
    return orders, lines, unique_values


def calculate_line_score(line, order, schedules, current_style, workload, max_capacity=None):
    line_id = line["line_id"]
    capacity = line["capacity_per_hour"]
    switch_time = line["switch_time"] if current_style[line_id] != order["style"] else 0
    earliest_start = max(line["start_date"],
                         order["material_date"] + timedelta(days=Config.PRE_LEADTIME),
                         line["style_available_date"] if line['style'] == order['style'] else order[
                                                                                                  "material_date"] + timedelta(
                             days=Config.PRE_LEADTIME))
    # 使用 line 中的 grace_period
    grace_period = line["grace_period"]
    workdays = count_workdays(earliest_start, order["due_date"] + timedelta(days=grace_period), Config.HOLIDAYS)
    remaining_capacity = workdays * Config.HOURS_PER_DAY * capacity - workload.get(line_id, 0)

    # 基礎分數
    switch_penalty = switch_time * capacity * 2  # 放大 switch_time 懲罰，係數從 1 改為 2
    base_score = remaining_capacity - switch_penalty

    # capacity_per_hour 加權因子,因為是PO, 數量小，所有效果不會明顯，而且還考慮到貨期
    if max_capacity is None:
        max_capacity = 10000  # 預設最大值，應根據實際數據調整
    capacity_weight = capacity / max_capacity  # 標準化到 0-1

    # complexity 懲罰因子，從 line 獲取
    complexity_penalty = line["complexity"] / 5  # 標準化到 0-1，範圍 1-5
    complexity_weight = 1 - (complexity_penalty * 0.5)  # 難度越高，權重越低（範圍 0.5-1）
    priority_weight = (11 - order.get("style_priority", 5)) / 10  # 從 order 獲取 style_priority，預設 5
    # 最終分數
    final_score = base_score * (1 + capacity_weight * 2) * complexity_weight * priority_weight
    # logger.info(f"分數：{final_score} ")
    return final_score


# 分配到單條生產線
def allocate_to_line(order, line, remaining_qty, schedules, current_style, switched_styles, available_dates):
    allocations = []
    line_id = line["line_id"]
    capacity_per_hour = line["capacity_per_hour"]
    grace_period = line["grace_period"]  # Use line-specific grace_period
    switch_time = line["switch_time"]
    # 計算最早開始日期  #怎麼回事？
    earliest_start = max(line["start_date"],
                         order["material_date"] + timedelta(days=Config.PRE_LEADTIME),
                         line["style_available_date"] if line['style'] == order['style'] else order[
                                                                                                  "material_date"] + timedelta(
                             days=Config.PRE_LEADTIME))


    # 從 due_date + grace_period 開始，向前分配
    latest_end = order["due_date"] + timedelta(days=grace_period)
    #logger.info(f"latest_end:{line_id} {latest_end}") #對的 在available_dates中尋找產能
    workdays = [d for d in available_dates[line_id] if d >= earliest_start and d <= latest_end]

    # 如果 ASCENDING=False，從後向前排序工作日
    if not Config.ASCENDING:
        workdays = sorted(workdays, reverse=True)
    else:
        workdays = sorted(workdays)

    for workday in workdays:
        if remaining_qty <= 0:
            break
        hours_used = schedules[line_id].get(workday, 0)
        if hours_used >= Config.HOURS_PER_DAY:
            continue

        switch_penalty = switch_time if (order["style"] not in switched_styles[line_id] and
                                         current_style[line_id] != order["style"]) else 0
        hours_available = Config.HOURS_PER_DAY - hours_used
        #剩余多少小時
        qty_per_hour = min(capacity_per_hour * hours_available, remaining_qty)
        #先排了早的貨期，當回來算早的貨期，雖然的產能，但會有問題，要先將訂單拆小
        logger.info(
            f"allocate_to_line:{line_id} {order['style']} {order['due_date']} {order['quantity']} {earliest_start} {latest_end}")  # 對的

        delay_days = max(0, (workday - order["due_date"]).days)

        allocation = {
            "order_id": order["order_id"],
            "line_id": line_id,
            "style": order["style"],
            "due_date": order["due_date"],
            "material_date": order["material_date"],
            "total_quantity": order["quantity"],
            "date": workday,
            "hours_used": qty_per_hour / capacity_per_hour + switch_penalty,
            "quantity": qty_per_hour,
            "switch_time": switch_penalty,
            "delay_days": delay_days,
            "capacity_per_hour": capacity_per_hour,
            "grace_period": grace_period
        }
        allocations.append(allocation)
        schedules[line_id][workday] = hours_used + qty_per_hour / capacity_per_hour + switch_penalty
        if switch_penalty > 0:
            switched_styles[line_id].add(order["style"])
        current_style[line_id] = order["style"]
        remaining_qty -= qty_per_hour

    return allocations, remaining_qty


# 若 base_score = 1000，capacity = 5000（capacity_weight = 0.5），complexity = 1（complexity_weight = 1），則 final_score = 1000 * (1 + 0.5 * 2) * 1 = 2000。
# 若 complexity = 5（complexity_weight = 0.5），則 final_score = 1000 * (1 + 0.5 * 2) * 0.5 = 1000。


def allocate_orders(orders, lines, material_priority):
    logger.info(f"開始分配訂單，總數：{len(orders)}")
    N_LINES = lines["line_id"].nunique()
    allocation_list = []
    unallocated_orders = []
    line_schedules = {i: {} for i in range(N_LINES)}
    line_current_style = {i: None for i in range(N_LINES)}
    line_switched_styles = {i: set() for i in range(N_LINES)}

    max_capacity = lines["capacity_per_hour"].max()  # 動態獲取最大產能

    # Pre-calculate available dates using max grace_period from lines
    available_dates = {}
    max_grace_period = lines["grace_period"].max().item()
    max_due_date = orders["due_date"].max() + timedelta(days=max_grace_period)  # Updated here

    for line_id in range(N_LINES):
        start_date = lines[lines["line_id"] == line_id]["start_date"].min()
        line_grace_period = lines[lines["line_id"] == line_id]["grace_period"].iloc[0]
        available_dates[line_id] = [d for d in pd.date_range(start=start_date, end=max_due_date)
                                    if d.strftime('%Y-%m-%d') not in Config.HOLIDAYS and d.weekday() < 6]

    # 按優先級排序
    # orders = orders.sort_values(["style", "material_date"] if material_priority else ["style", "due_date"])

    # 根據 ASCENDING 排序訂單
    if material_priority:
        orders = orders.sort_values(["style", "material_date"], ascending=Config.ASCENDING)
    else:
        orders = orders.sort_values(["style", "due_date"], ascending=Config.ASCENDING)

    for _, order in orders.iterrows():
        available_lines = lines[lines["style"] == order["style"]].copy()
        if available_lines.empty:
            unallocated_orders.append({"order_id": order["order_id"], "line_id": 'unplan', "style": order["style"],
                                       "due_date": order["due_date"], "material_date": order["material_date"],
                                       "total_quantity": order["quantity"], "date": pd.NaT, "hours_used": 0,
                                       "quantity": order["quantity"], "switch_time": 0, "delay_days": 0,
                                       "capacity_per_hour": 0})
            continue

        line_workload = {i: sum(sched.values()) for i, sched in line_schedules.items()}
        available_lines["score"] = available_lines.apply(
            lambda l: calculate_line_score(l, order, line_schedules, line_current_style, line_workload, max_capacity),
            axis=1)

        remaining_qty = order["quantity"]
        # logger.info(f"remaining_qty總數：{remaining_qty}")
        for _, line in available_lines.sort_values("score", ascending=False).iterrows():
            if remaining_qty <= 0:
                break
            allocs, new_remaining = allocate_to_line(order, line, remaining_qty, line_schedules,
                                                     line_current_style, line_switched_styles, available_dates)
            allocation_list.extend(allocs)
            remaining_qty = new_remaining
            # logger.info(f"年看這裏:{remaining_qty}")

        # logger.info(f"remaining_qty:{remaining_qty}")
        if remaining_qty > 0:
            unallocated_orders.append({"order_id": order["order_id"], "line_id": 'unplan', "style": order["style"],
                                       "due_date": order["due_date"], "material_date": order["material_date"],
                                       "total_quantity": order["quantity"], "date": pd.NaT, "hours_used": 0,
                                       "quantity": remaining_qty, "switch_time": 0, "delay_days": 0,
                                       "capacity_per_hour": 0})

    # 顯式的第二次分配
    def second_allocation(unallocated_orders, lines, schedules, current_style, switched_styles, available_dates):
        final_allocations = []
        remaining_unallocated = []

        for unalloc in unallocated_orders[:]:
            style = unalloc["style"]
            remaining_qty = unalloc["quantity"]
            available_lines = lines[lines["style"] == style].copy()
            if available_lines.empty:
                remaining_unallocated.append(unalloc)
                continue

            line_workload = {i: sum(sched.values()) for i, sched in schedules.items()}
            available_lines["score"] = available_lines.apply(
                lambda l: calculate_line_score(l, unalloc, schedules, current_style, line_workload), axis=1)

            for _, line in available_lines.sort_values("score", ascending=False).iterrows():
                if remaining_qty <= 0:
                    break
                allocs, new_remaining = allocate_to_line(unalloc, line, remaining_qty, schedules,
                                                         current_style, switched_styles, available_dates)
                final_allocations.extend(allocs)
                remaining_qty = new_remaining

            if remaining_qty > 0:
                unalloc["quantity"] = remaining_qty
                remaining_unallocated.append(unalloc)

        return final_allocations, remaining_unallocated

    # 填充空檔
    for line_id in range(N_LINES):
        allocated_dates = set(
            pd.DataFrame(allocation_list)[lambda df: df["line_id"] == line_id]["date"].dt.date.unique())
        for workday in available_dates[line_id]:
            if workday.date() not in allocated_dates:
                allocation_list.append({
                    "order_id": None, "line_id": line_id, "style": "BLANK", "due_date": None,
                    "material_date": None, "total_quantity": 1, "date": workday, "hours_used": 0,
                    "quantity": 1, "switch_time": 0, "delay_days": 0, "capacity_per_hour": 1
                })

    # 在allocate_orders末尾添加第二次分配，效果不明顯
    # extra_allocations, final_unallocated = second_allocation(unallocated_orders, lines, line_schedules,
    #                                                          line_current_style, line_switched_styles, available_dates)
    # allocation_list.extend(extra_allocations)
    # unallocated_orders = final_unallocated
    return pd.DataFrame(allocation_list + unallocated_orders)


def reoptimize_to_minimize_switch(result_df, lines):  # 這個不再使用
    logger.info("開始後處理以減少換款")
    optimized_df = pd.DataFrame()

    for line_name in result_df['line_name'].unique():
        if line_name == 'unplan':  # 不需要處理未排計劃
            continue

        line_df = result_df[result_df['line_name'] == line_name].copy()
        line_df = line_df.sort_values(['date', 'style'])
        valid_orders = line_df[line_df['style'] != 'BLANK'].copy()
        blank_entries_base = line_df[line_df['style'] == 'BLANK'].copy()

        style_groups = valid_orders.groupby('style')
        reallocated = []
        current_date = Config.START_DATE
        used_hours = {}
        previous_style = None  # 用於追蹤前一個款號以計算 switch_time

        for style, group in style_groups:
            # 根據 line_name 和 style 動態獲取 capacity_per_hour, grace_period 和 switch_time
            style_line_match = lines[(lines['line_name'] == line_name) & (lines['style'] == style)]
            if style_line_match.empty:
                logger.warning(f"未找到 {line_name} 對應 {style} 的數據，使用預設值或平均值")
                capacity_per_hour = lines[lines['line_name'] == line_name]['capacity_per_hour'].mean()  # 平均值
                grace_period = lines[lines['line_name'] == line_name]['grace_period'].mean().item() or 3  # 平均值或預設
                switch_time = lines[lines['line_name'] == line_name]['switch_time'].mean() or 0  # 平均值或預設
            else:
                capacity_per_hour = style_line_match['capacity_per_hour'].iloc[0]
                grace_period = style_line_match['grace_period'].iloc[0].item() if pd.notna(
                    style_line_match['grace_period'].iloc[0]) else 3
                switch_time = style_line_match['switch_time'].iloc[0] if pd.notna(
                    style_line_match['switch_time'].iloc[0]) else 0

            group = group.sort_values('material_date')
            total_qty = group['quantity'].sum()
            remaining_qty = total_qty

            while remaining_qty > 0:
                while current_date.strftime('%Y-%m-%d') in Config.HOLIDAYS or current_date.weekday() >= 6:
                    current_date += timedelta(days=1)

                earliest_start = max(current_date, group['material_date'].min() + timedelta(days=Config.PRE_LEADTIME))
                latest_end = group['due_date'].max() + timedelta(days=grace_period)

                if current_date < earliest_start:
                    current_date = earliest_start
                if current_date > latest_end:
                    break

                hours_used = used_hours.get(current_date, 0)
                if hours_used >= Config.HOURS_PER_DAY:
                    current_date += timedelta(days=1)
                    continue

                hours_available = Config.HOURS_PER_DAY - hours_used
                qty_per_hour = min(capacity_per_hour * hours_available, remaining_qty)

                # 動態計算 switch_time：如果前一個款號不同，應用 switch_time
                current_switch_time = switch_time if (not reallocated or previous_style != style) else 0

                allocation = {
                    'order_id': group['order_id'].iloc[0],
                    'line_id': line_df['line_id'].iloc[0],
                    'line_name': line_df['line_name'].iloc[0],
                    'style': style,
                    'due_date': group['due_date'].max(),
                    'material_date': group['material_date'].min(),
                    'total_quantity': total_qty,
                    'date': current_date,
                    'hours_used': qty_per_hour / capacity_per_hour + (
                        current_switch_time if current_switch_time > 0 else 0),
                    'quantity': qty_per_hour,
                    'switch_time': current_switch_time,
                    'delay_days': max(0, (current_date - group['due_date'].max()).days),
                    'capacity_per_hour': capacity_per_hour,
                    'grace_period': grace_period
                }
                reallocated.append(allocation)
                used_hours[current_date] = hours_used + qty_per_hour / capacity_per_hour + (
                    current_switch_time if current_switch_time > 0 else 0)
                remaining_qty -= qty_per_hour
                previous_style = style  # 更新前一個款號
                current_date += timedelta(days=1)

        reallocated_df = pd.DataFrame(reallocated)
        # 收集空白記錄到列表
        blank_records = []
        all_dates = pd.date_range(start=Config.START_DATE, end=reallocated_df['date'].max())
        allocated_dates = set(reallocated_df['date'].dt.date)
        # 使用該生產線的最後一次 capacity_per_hour 或平均值作為 BLANK 的預設值
        # blank_capacity_per_hour = capacity_per_hour if reallocated else lines[lines['line_name'] == line_name]['capacity_per_hour'].mean()
        blank_capacity_per_hour = 1
        for workday in all_dates:
            if workday.strftime('%Y-%m-%d') not in Config.HOLIDAYS and workday.weekday() < 6:
                if workday.date() not in allocated_dates:
                    blank_records.append({
                        'order_id': None,
                        'line_id': line_df['line_id'].iloc[0],
                        'line_name': line_df['line_name'].iloc[0],
                        'style': 'BLANK',
                        'due_date': None,
                        'material_date': None,
                        'total_quantity': 1,
                        'date': workday,
                        'hours_used': 0,
                        'quantity': 1,
                        'switch_time': 0,
                        'delay_days': 0,
                        'capacity_per_hour': blank_capacity_per_hour,
                        'grace_period': 0  # BLANK 使用預設值
                    })

        blank_entries = pd.DataFrame(blank_records)
        line_optimized = pd.concat([reallocated_df, blank_entries], ignore_index=True)
        optimized_df = pd.concat([optimized_df, line_optimized], ignore_index=True)

    unplan_orders = result_df[result_df['line_name'] == 'unplan'].copy()
    optimized_df = pd.concat([optimized_df, unplan_orders], ignore_index=True)

    return optimized_df


# 主程序
def APS(**kwargs):
    # FILENAME='APS.xlsx'
    #logger.info(f"參數: {kwargs}")
    #MATERIAL_PRIORITY = Config.MATERIAL_PRIORITY  # 物料優先
    if kwargs:
        Config.START_DATE = kwargs.get("START_DATE",pd.to_datetime('2025-04-01'))
        Config.HOLIDAYS = kwargs.get("HOLIDAYS", [])
        Config.PRE_LEADTIME = kwargs.get("PRE_LEADTIME", 7)
        Config.ASCENDING = kwargs.get("ASCENDING", True)
        Config.HOURS_PER_DAY = kwargs.get("HOURS_PER_DAY", 9)
        FILENAME = kwargs.get("FILENAME", 'APS.xlsx')
        MATERIAL_PRIORITY = kwargs.get("MATERIAL_PRIORITY", 0)

    print(Config)
    try:
        orders = pd.read_excel(FILENAME, sheet_name='PO PLAN', header=0, na_values=['NA'])
        lines = pd.read_excel(FILENAME, sheet_name='capacities', header=1, na_values=['NA'])
    except FileNotFoundError:
        raise Exception(FILENAME)

    print(Config.START_DATE)
    # 重命名列
    orders = orders.rename(columns={'同款': 'style', '最新交期': 'due_date', '標准到廠期': 'material_date',
                                    '未排件数': 'quantity', '訂單號': 'order_id',})
    orders['style'].fillna(orders['款號'],inplace=True)
                                    #'款式優先級': 'style_priority'})  # 新增 style_priority,沒有的事
    lines = lines.rename(columns={'產能': 'capacity_per_hour'})

    # 為ORDERS 創建ID
    orders['order_id'] = orders.index
    # 拆分大訂單，最後在合並訂單如有問題，先去除FORMULA
    logger.info("開始拆分大訂單")
    split_orders = []
    for idx, order in orders.iterrows():
        qty = order['quantity']
        if qty > Config.MAX_BATCH_SIZE:
            num_splits = int(np.ceil(qty / Config.MAX_BATCH_SIZE))  # 向上取整，計算拆分數量
            for i in range(num_splits):
                new_order = order.copy()
                new_order['quantity'] = min(Config.MAX_BATCH_SIZE, qty - i * Config.MAX_BATCH_SIZE)
                #還是用舊的ID
                #new_order['order_id'] = order['order_id']
                # new_order['order_id'] = order['order_id']
                split_orders.append(new_order)
        else:
            split_orders.append(order)
    orders = pd.DataFrame(split_orders)
    orders.reset_index(inplace=True)
    orders['order_id'] = orders.index
    orders['件數'] = orders['quantity']


    Config.START_DATE = pd.to_datetime(lines['style_available_date'].min())
    # 從 lines 中提取 style 和 grace_period 的映射
    style_grace = lines[['style', 'grace_period']].drop_duplicates()
    orders = pd.merge(orders, style_grace, on='style', how='left')
    orders['grace_period'] = orders['grace_period'].fillna(3)  # 預設值為 3

    # 預處理
    orders, lines, unique_values = preprocess_data(orders, lines)
    # 執行分配

    result_df = allocate_orders(orders, lines, MATERIAL_PRIORITY)

    # 修復line_id到line_name的映射
    result_df['line_id_numeric'] = pd.to_numeric(result_df['line_id'], errors='coerce')
    result_df['line_name'] = np.where(result_df['line_id'] == 'unplan',
                                      'unplan',
                                      result_df['line_id_numeric'].map(
                                          lambda x: unique_values[int(x)] if pd.notna(x) else 'unplan'))
    result_df = result_df.drop(columns=['line_id_numeric'])
    # 後處理
    # writer = pd.ExcelWriter(FILENAME, engine='openpyxl', date_format='mm-dd')
    # writer.book = book
    sheets_to_replace = ["Sewing", "DAILY"]  # 要替換的工作表列表
    # 載入工作簿
    book = load_workbook(FILENAME)
    # 刪除指定工作表
    for sheet in sheets_to_replace:
        if sheet in book.sheetnames:
            book.remove(book[sheet])
            logger.info(f"已刪除工作表: {sheet}")

    book.save(FILENAME)

    # 後處理以減少換款,很多訂單不見了
    # result_df = reoptimize_to_minimize_switch(result_df, lines)

    # 批量填充空值
    date_cols = ['due_date', 'material_date', 'date']
    result_df[date_cols] = result_df[date_cols].fillna(Config.TODAY)
    result_df['line_id'] = result_df['line_id'].fillna('待排')
    result_df = result_df.fillna(0)

    # 計算style_change和group
    result_df = result_df.sort_values(["line_name", "date"])
    result_df['date_diff'] = result_df.groupby('line_name')['date'].diff().dt.days.fillna(0)

    # 逐組計算並賦值
    for line_name, group in result_df.groupby('line_name'):
        group = group.sort_values('date')
        for i in range(1, len(group)):
            start_date = group['date'].iloc[i - 1]
            end_date = group['date'].iloc[i]
            if start_date == end_date:
                business_days = 0
            else:
                date_range = pd.date_range(start=start_date, end=end_date)
                business_days = len(
                    [d for d in date_range if d.strftime('%Y-%m-%d') not in Config.HOLIDAYS and d.weekday() < 6]) - 1
            result_df.loc[group.index[i], 'date_diff'] = float(business_days) if business_days <= 1 else 0.0

    result_df['style_change'] = result_df.groupby('line_name')['style'].transform(lambda x: x != x.shift())
    # result_df['group'] = (result_df['style_change'] | (result_df['date_diff'] > 1)).cumsum()

    result_df['due_date_change'] = result_df.groupby('line_name')['due_date'].transform(lambda x: x != x.shift())
    result_df['group'] = (
                result_df['style_change'] | (result_df['date_diff'] > 1) | result_df['due_date_change']).cumsum()

    result_df['order_org'] = result_df['order_id'].apply(
        lambda s: s if isinstance(s, (int, float)) else int(s.split("_")[0]))
    result_df = pd.merge(result_df, orders, how='left', left_on=['order_org'],
                         right_on=['order_id'], suffixes=('', '_right'))

    result_df = result_df.drop(
        ['line_id', '上線日', '下線日', '班組', '目標數', 'date_diff', 'due_date_right',
         'material_date_right', 'order_id_right', 'order_org', 'quantity_right', 'style_right'],
        axis=1, errors='ignore')

    result_df.rename(
        columns={'line_name': '班組', 'style': '同款', 'due_date': '最新交期', 'material_date': '標准到廠期',
                 '季別': '季節'},
        inplace=True)

    # result_df['目標數'] = result_df['capacity_per_hour'] * Config.HOURS_PER_DAY
    #這裏是按9小時算，所以不應該
    # result_df['目標數'] = result_df.apply(
    #     lambda s: s['capacity_per_hour'] * Config.HOURS_PER_DAY if s['同款'] != 'BLANK' else 1, axis=1)
    #excel 是按9.5小時計算
    result_df['目標數'] = result_df.apply(
        lambda s: s['capacity_per_hour'] * 9.5 if s['同款'] != 'BLANK' else 1, axis=1)

    result_df['款號'] = result_df.apply(lambda s: 'BLANK' if s['同款'] == 'BLANK' else s['款號'], axis=1)
    result_df['配套期'] = result_df['最新交期'].apply(lambda s: '{:%Y%m}'.format(s))

    result_df['未排FOB'].fillna('NONE', inplace=True)
    result_df = result_df[[
        'group',
        'date',
        '班組',
        '款號',
        'BUY',
        '客戶',
        '季節',
        '配套期',
        '最新交期',
        'quantity',
        'capacity_per_hour',
        '目標數',
        '天數',
        '效率',
        '件數',
        '已排數量',
        '工廠',
        'MPO',
        '同款',
        '標准到廠期',
        '預計到廠期',
        '未排FOB',
        '訂單FOB',
        'FOBUNIT',
        '交期年月',
        'order_id',
        'hours_used',
        'switch_time',
        'delay_days',
        'total_quantity',
        'grace_period',
        'style_change',
        'grace_period_right',
        'style_priority',
    ]]

    # 輸出處理
    # result_df.to_excel(writer, sheet_name='DAILY', index=False)
    # writer = pd.ExcelWriter(FILENAME, engine='openpyxl')
    # writer.book = book

    # Sewing sheet處理
    index_columns = ['班組', 'group', '最新交期', '標准到廠期', '款號', '同款', 'BUY', '季節', '配套期', '目標數', '天數', '效率', '工廠', '件數',
                     '客戶',
                     '交期年月', '已排數量', 'MPO', '預計到廠期', '未排FOB',
                     '訂單FOB', 'FOBUNIT']
    for col in index_columns:
        if pd.api.types.is_numeric_dtype(result_df[col]):  # 判斷是否為數值型
            result_df[col] = result_df[col].fillna(0)
        else:  # 否則視為字串型或其他類型
            result_df[col] = result_df[col].fillna('')

    sewing_df = (
        result_df.groupby(index_columns)
            .agg(DATE_BEGIN=("date", "min"),
                 DATE_END=("date", "max"),
                 QTY=("quantity", "sum"),
                 SWITCH=("switch_time", "sum"),
                 DELAY=("delay_days", "max"))
            .reset_index())
    # 周日被切成兩段
    # 最新日期錯
    sewing_df.rename(
        columns={'DATE_BEGIN': '上線日', 'DATE_END': '下線日', 'QTY': '安排數'}, inplace=True)
    sewing_df = sewing_df.drop(
        ['group'], axis=1, errors='ignore')

    sewing_df = sewing_df[[
        '上線日', '下線日', '班組', '款號', 'BUY', '客戶', '季節', '配套期', '最新交期', '安排數', '目標數', '天數', '效率', '件數', '已排數量', '工廠', 'MPO',
        '同款', '標准到廠期', '預計到廠期', '未排FOB', '訂單FOB', 'FOBUNIT']]

    # 創建一個空的字典列表來存放記錄

    new_records = []
    S_LINES = result_df["班組"].unique()

    for item in S_LINES:
        record = {
            '上線日': Config.START_DATE,
            '下線日': Config.START_DATE,
            '班組': item,
            '款號': 'START',
            '配套期': '200000',
            'BUY': 'UNP',
            '客戶': 'TNF',
            '季節': 'NONE',
            '最新交期': Config.START_DATE,
            '安排數': 1,
            '目標數': 99,
            'MPO': 'NONE',
            '同款': 'START' + item,
        }
        new_records.append(record)

    sewing_df = pd.concat([sewing_df, pd.DataFrame(new_records)], ignore_index=True)
    sewing_df = sewing_df.sort_values(["班組", "上線日", "下線日", "配套期"])
    date_columns = ['上線日', '下線日', '最新交期', '標准到廠期']
    for col in date_columns:
        sewing_df[col] = pd.to_datetime(sewing_df[col]).dt.date

    for col in sewing_df.columns.values:
        if pd.api.types.is_numeric_dtype(sewing_df[col]):  # 判斷是否為數值型
            sewing_df[col] = sewing_df[col].fillna(0)
        else:  # 否則視為字串型或其他類型
            sewing_df[col] = sewing_df[col].fillna('')

    with pd.ExcelWriter(FILENAME, engine="openpyxl", mode="a") as writer:
        # writer.book = book
        result_df.to_excel(writer, sheet_name='DAILY', index=False)
        sewing_df.to_excel(writer, sheet_name='Sewing', index=False)



    addformula(FILENAME, 'Sewing')
    # 寫入新數據

    # writer.close()
    logger.info(f"處理完成，結果已寫入{FILENAME}")


if __name__ == "__main__":
    APS()
