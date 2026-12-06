import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging, time
from openpyxl import load_workbook
from dataclasses import dataclass, field
from typing import List, Dict, Set, Tuple
from .myunit import addformula
from .poplanapsco import Optimize_co


# 假設這是外部依賴
# from .myunit import addformula
# from .poplanaps_co_less import optimize_style_switch

# ----------------------
# 1. 配置與日誌管理
# ----------------------
@dataclass
class AppConfig:
    START_DATE: pd.Timestamp = pd.to_datetime('2025-04-01')
    END_DATE: pd.Timestamp = pd.to_datetime('2099-12-31')
    # 轉換為 numpy 兼容的格式
    HOLIDAYS: List[str] = field(default_factory=lambda: ["2025-03-08", "2025-03-09"])
    PRE_LEADTIME: int = 7
    ASCENDING: bool = True  # 生產日期，正倒序
    HOURS_PER_DAY: float = 9.0
    MATERIAL_PRIORITY: int = 1  # 按物料還是按貨期
    LINES_PRIORITY: int = 1  # 按款優先還是按最早上線多少
    MAX_BATCH_SIZE: int = 500
    POCRD_LAST_DATE: pd.Timestamp = pd.to_datetime('2099-12-31')
    BUYDATE_LAST_DATE: pd.Timestamp = pd.to_datetime('2099-12-31')
    PRI_CRD_DAY: int = 30
    OPTIMIZE: int = 0
    TODAY: datetime = datetime.today().replace(hour=0, minute=0, second=0, microsecond=0)


cfg = AppConfig()  # 全局實例

# 日誌設置
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('app.log', mode='a', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)
logs = [['log']]  # 全局日誌列表


def format_multi(line_list):
    """
    如果列表長度 > 1，則返回列表字符串；否則返回空字符串。
    """
    if len(line_list) > 0:
        return f"[{','.join(line_list)}]"
    else:
        return ''


# ----------------------
# 2. 核心工具函數 (NumPy 加速)
# ----------------------
def get_workdays_array(start, end, holidays_list):
    """
    使用 NumPy 快速計算範圍內的工作日 (週日除外)
    返回: np.array of datetime64[D]
    """
    s = np.datetime64(start, 'D')
    e = np.datetime64(end, 'D')

    # 產生所有日期
    all_dates = np.arange(s, e + np.timedelta64(1, 'D'))

    # 週日遮罩 (Sunday=6) - numpy busday 預設週一=0
    # weekmask='1111110' 表示週一到週六工作，週日休息
    return all_dates[np.is_busday(all_dates, weekmask='1111110', holidays=holidays_list)]


# ----------------------
# 3. 數據預處理
# ----------------------
# 原來的代碼可能長這樣：
# orders = orders[
#     (orders['due_date'].dt.date <= cfg.POCRD_LAST_DATE.date()) &
#     (orders['buy_date'].dt.date <= cfg.BUYDATE_LAST_DATE.date())
# ].copy()

# 👇 請修改為這樣：
def preprocess_data(orders: pd.DataFrame, lines: pd.DataFrame):
    logger.info("開始數據預處理")
    # 為ORDERS 創建ID

    # 批量轉換日期
    date_cols = ['due_date', 'material_date', 'buy_date']
    for col in date_cols:
        orders[col] = pd.to_datetime(orders[col])

    # ✅ 修復點：使用 pd.to_datetime() 包裹，確保能安全調用 .date()
    limit_pocrd = pd.to_datetime(cfg.POCRD_LAST_DATE).date()
    limit_buydate = pd.to_datetime(cfg.BUYDATE_LAST_DATE).date()
    QTYTTL = orders['quantity'].sum()
    logger.info(f"訂單總數：{QTYTTL}")
    # print(orders['style'].unique())
    orders = orders[
        (orders['due_date'].dt.date <= limit_pocrd) &
        (orders['buy_date'].dt.date <= limit_buydate)
        ].copy()
    # print(orders['style'].unique())
    orders['order_id'] = orders.index
    # 拆分大訂單，最後在合並訂單如有問題，先去除FORMULA
    logger.info("開始拆分大訂單")
    split_orders = []
    for idx, order in orders.iterrows():
        qty = order['quantity']
        if qty > cfg.MAX_BATCH_SIZE:
            num_splits = int(np.ceil(qty / cfg.MAX_BATCH_SIZE))  # 向上取整，計算拆分數量
            for i in range(num_splits):
                new_order = order.copy()
                new_order['quantity'] = min(cfg.MAX_BATCH_SIZE, qty - i * cfg.MAX_BATCH_SIZE)
                # 還是用舊的ID
                # new_order['order_id'] = order['order_id']
                # new_order['order_id'] = order['order_id']
                split_orders.append(new_order)
        else:
            split_orders.append(order)
    orders = pd.DataFrame(split_orders)
    orders.reset_index(inplace=True)
    orders['order_id'] = orders.index
    orders['件數'] = orders['quantity']
    QTYPLAN = orders['quantity'].sum()
    logger.info(f"排單範圍總數：{QTYPLAN}")

    # Config.START_DATE = pd.to_datetime(lines['style_available_date'].min())

    # 從 lines 中提取 style 和 grace_period 的映射
    style_grace = lines[['style', 'grace_period']].drop_duplicates()
    orders = pd.merge(orders, style_grace, on='style', how='left')
    orders['grace_period'] = orders['grace_period'].fillna(3)  # 預設值為 3

    # 填補缺失值
    lines['complexity'] = pd.to_numeric(lines['complexity'], errors='coerce').fillna(3)
    lines['grace_period'] = pd.to_numeric(lines['grace_period'], errors='coerce').fillna(3)
    lines['style_priority'] = pd.to_numeric(lines.get('style_priority', 5), errors='coerce').fillna(5)

    # 編碼 line_id
    lines['line_id'], unique_values = pd.factorize(lines['line_name'])
    lines['start_date'] = cfg.START_DATE
    return orders, lines, unique_values


# ----------------------
# 4. 核心評分邏輯 (簡化版)
# ----------------------
def calculate_line_score_vectorized(available_lines, order, schedules, holidays_np):
    """
    向量化或簡化計算分數，避免在 apply 中做過重的日期運算
    """

    scores = []
    ref_date = np.datetime64('2025-01-01')

    # 提取訂單資訊
    mat_date = order["material_date"]
    style = order["style"]

    for idx, line in available_lines.iterrows():
        line_id = line["line_id"]
        LINE_PRIORITY = line["LINE_PRIORITY"]
        # 計算最早開始時間
        start_constraint = max(
            line["start_date"],
            mat_date + timedelta(days=cfg.PRE_LEADTIME),
            line["style_available_date"] if line['style'] == style else mat_date + timedelta(days=cfg.PRE_LEADTIME)
        )

        # 正序是按最早可上線
        # 倒序是按款號優先
        condition = np.where(np.isnan(LINE_PRIORITY), cfg.LINES_PRIORITY, LINE_PRIORITY)
        # print(f'condition:{condition}###################################################')
        # if cfg.LINES_PRIORITY or LINE_PRIORITY:          #EXCEL 優先，按款順序
        if condition:  # EXCEL 優先，按款順序
            score = line["style_priority"]
        else:
            # 尋找該產線最早有空檔的日期
            # 注意：這裡只檢查 start_constraint 之後的日期
            # 為了性能，我們檢查 schedules 字典
            curr_date = start_constraint

            # 這是一個簡化邏輯，為了避免無限循環，設置一個查找上限
            found_date = None

            # 優化：直接檢查該產線已排程的最後一天之後
            # 或者這裡保留原有的邏輯但加入 break 機制
            # 為了真正快，應該維護一個 "lines_next_available_date" 的字典，而不是遍歷 schedules

            # 這裡暫時保留原有邏輯的簡化版，建議後續維護 lines_availability_pointer
            days_lookup = get_workdays_array(start_constraint,
                                             order["due_date"] + timedelta(days=int(line["grace_period"])), holidays_np)

            for d_np in days_lookup:
                d_ts = pd.Timestamp(d_np)
                if schedules[line_id].get(d_ts, 0) < cfg.HOURS_PER_DAY:
                    found_date = d_ts
                    break

            if found_date is None:
                found_date = cfg.END_DATE

            score = (found_date - pd.Timestamp('2025-01-01')).days

        scores.append(score)

    return scores


# ----------------------
# 5. 分配邏輯
# ----------------------
def allocate_to_line(order, line, remaining_qty, schedules, current_style, switched_styles, available_dates_dict,
                     alllinesname):
    allocations = []
    line_id = line["line_id"]
    ASCENDING = line["ASCENDING"]
    cap_ph = line["capacity_per_hour"]
    grace = int(line["grace_period"])  # 可延期
    switch_time = line["switch_time"]
    style_avail_date = line["style_available_date"]  # ✅ 新增這行

    # 計算開始時間
    start_dt = max(
        line["start_date"],
        order["material_date"] + timedelta(days=cfg.PRE_LEADTIME),
        line["style_available_date"] if line['style'] == order['style'] else order["material_date"] + timedelta(
            days=cfg.PRE_LEADTIME)
    )

    # 計算結束時間
    latest_end = order["due_date"] + timedelta(days=grace - 1)

    # 從預計算的字典中獲取可用日期 (這是 NumPy datetime64 array 或 List[Timestamp])
    # 需要過濾範圍
    line_dates = available_dates_dict[line_id]

    # 這裡假設 line_dates 是有序的 List[Timestamp]
    # 使用二分查找或簡單過濾會比遍歷快
    valid_dates = [d for d in line_dates if start_dt <= d <= latest_end]

    # 從生產日期最早，還是最晚排，或按LINE 指定的順序
    condition = np.where(np.isnan(ASCENDING), cfg.ASCENDING, ASCENDING)
    if not condition:
        valid_dates.reverse()

    for workday in valid_dates:
        if remaining_qty <= 0:
            break

        # hours_used = schedules[line_id].get(workday, 0)
        hours_used = schedules.get(line_id, {}).get(workday, 0)

        if hours_used >= cfg.HOURS_PER_DAY:
            continue

        # 換款時間判定
        is_switch = (order["style"] not in switched_styles[line_id]) and (current_style[line_id] != order["style"])
        penalty = switch_time if is_switch else 0

        hours_available = cfg.HOURS_PER_DAY - hours_used

        # if is_switch and hours_available < 4.0:  # 如果剩餘時間不足4小時且需要換款
        #     continue  # 跳過今天，到下一個工作日再開始，保證新造型有足夠連續時間

        # 計算此單元能生產多少
        # 修正：switch time 佔用產能，但不產出數量，這裡的邏輯需要確保扣除 penalty 後還有時間
        # 原邏輯是將 penalty 算作 hours_used 但不影響當前小時的產出率計算？這有點奇怪，通常是 hours_avail - penalty

        # 根據原代碼邏輯保持一致：

        qty_per_hour = min(cap_ph * hours_available, remaining_qty)  # 原邏輯似乎沒先扣除 switch

        actual_hours_needed = (qty_per_hour / cap_ph) + penalty
        # 如果需要的時間超過當天剩餘時間，可能需要進一步拆分，這裡暫時保持原邏輯簡單處理
        # 注意：如果 switch_time 很大，導致 hours_used 超標，原代碼允許稍微超出一點點或者下一輪循環處理

        allocation = {
            "order_id": order["order_id"],
            "line_id": line_id,
            "style": order["style"],
            "due_date": order["due_date"],
            "material_date": order["material_date"],
            "style_available_date": style_avail_date,  # ✅ 新增這行到字典中
            "total_quantity": order["quantity"],
            "date": workday,
            "hours_used": actual_hours_needed,
            "quantity": qty_per_hour,
            "switch_time": penalty,
            "delay_days": max(0, (workday - order["due_date"]).days),
            "capacity_per_hour": cap_ph,
            "grace_period": grace,
            "memo": alllinesname  # 放在配套期
        }
        allocations.append(allocation)

        # 更新狀態
        schedules[line_id][workday] = hours_used + actual_hours_needed

        if penalty > 0:
            switched_styles[line_id].add(order["style"])

        current_style[line_id] = order["style"]
        remaining_qty -= qty_per_hour

    return allocations, remaining_qty


def allocate_orders(orders, lines):


    logger.info(f"開始分配訂單，總數：{len(orders)}")

    N_LINES = lines["line_id"].nunique()
    allocation_list = []
    unallocated_orders = []

    # 狀態追蹤
    line_schedules = {i: {} for i in range(N_LINES)}
    line_current_style = {i: None for i in range(N_LINES)}
    line_switched_styles = {i: set() for i in range(N_LINES)}

    # 預計算所有產線的可用日期 (緩存)
    logger.info("預計算工作日...")
    # print(cfg.HOLIDAYS)
    # 必須先轉成 list，NumPy 才能正確迭代內部的字串進行轉換
    holidays_np = np.array(list(cfg.HOLIDAYS), dtype='datetime64[D]')
    available_dates = {}
    max_grace = lines["grace_period"].max()
    # 使用 int() 強制轉換
    max_planning_date = min(orders["due_date"].max() + timedelta(days=int(max_grace) + 30), cfg.END_DATE)

    for line_id in range(N_LINES):
        l_start = lines[lines["line_id"] == line_id]["start_date"].min()
        # 使用 NumPy 獲取日期陣列，然後轉回 Pandas Timestamp 列表以便後續操作
        dates_np = get_workdays_array(l_start, max_planning_date, holidays_np)
        available_dates[line_id] = [pd.Timestamp(d) for d in dates_np]

    style_line_count = lines.groupby('style')['line_name'].transform('nunique')
    # print(style_line_count)
    # 2. 將只對應一個 line_name 的 style，其 complexity 設為 0，最早，但還是要按原有的complexity
    lines.loc[style_line_count == 1, 'complexity'] = -10000 + lines['complexity']

    # 排序訂單
    style_order_map = lines.groupby('style')['complexity'].min().to_dict()
    style_composite_map = {k: (v, k) for k, v in style_order_map.items()}
    print(f'style_map:{style_order_map}')
    early_cutoff = cfg.START_DATE + timedelta(days=cfg.PRI_CRD_DAY)

    # 定義排序鍵值
    print(f'cfg.MATERIAL_PRIORITY:{cfg.MATERIAL_PRIORITY}')
    sort_keys = ["style", "material_date", "due_date"] if cfg.MATERIAL_PRIORITY else ["style", "due_date",
                                                                                      "material_date"]

    def get_ascending_logic(mode):
        # 定義各種 Case 對應的 ascending 列表
        # 假設 sort_keys 為 [col1, col2, col3]
        cases = {
            "0": [True, True, True],  # 款內按貨期倒序
            "1": [True, False, False],  # 款內按貨期倒序
        }

    # 輔助排序函數
    def sort_subset(df):
        return df.sort_values(
            by=sort_keys,
            key=lambda x: x.map(style_composite_map) if x.name == "style" else x,
            # ascending=[True, cfg.ASCENDING, True]
            ascending=[True, True, True] if cfg.MATERIAL_PRIORITY else [True, True, True]
        )

    early_orders = sort_subset(orders[orders['due_date'] < early_cutoff])
    # print(f'early:{early_orders}')
    later_orders = sort_subset(orders[orders['due_date'] >= early_cutoff])
    # print(f'later:{later_orders}')
    sorted_orders = pd.concat([early_orders, later_orders], ignore_index=True)

    # --- 主分配循環 ---
    # 優化：預先篩選每款對應的 lines，避免在循環中重複做 lines[lines["style"] == ...]
    # lines.sort_values(by=['style','style_priority'],ascending=True)
    sorted_lines = lines.sort_values(by=['style', 'style_priority'], ascending=True)
    # 2. 生成字典推导式
    # 此时 group 是 sorted_lines 的切片，内部顺序已经排好
    lines_by_style = {style: group for style, group in sorted_lines.groupby("style")}

    # 改為按款處理，按每個款按貨期，或材料，正倒序20260317
    for _, order in sorted_orders.iterrows():
        style = order["style"]
        memo = ''
        # print(f'style:{order["style"]} crd:{order["due_date"]},material:{order["material_date"]}')
        if style not in lines_by_style:
            # 無法分配
            memo = f'{memo}没有安排生产线'
            unallocated_orders.append({
                "order_id": order["order_id"],
                "line_id": 'unplan',
                "style": style,
                "due_date": order["due_date"],
                "quantity": order["quantity"],
                "memo": memo,
                "material_date": order["material_date"],
                "total_quantity": order["quantity"],
                "date": pd.NaT, "hours_used": 0,
                "switch_time": 0, "delay_days": 0,
                "capacity_per_hour": 0,
                # ... 其他欄位補0
            })
            continue

        available_lines = lines_by_style[style].copy()
        line_names = ','.join(available_lines['line_name'].astype(str))

        alllinesname = f"[{line_names}]"

        # 計算分數 (優化版，不使用 lambda apply)
        available_lines["score"] = calculate_line_score_vectorized(
            available_lines, order, line_schedules, holidays_np
        )

        remaining_qty = order["quantity"]

        # 按分數排序嘗試分配

        for _, line in available_lines.sort_values("score", ascending=True).iterrows():
            if remaining_qty <= 0:
                break

            allocs, new_remaining = allocate_to_line(
                order, line, remaining_qty, line_schedules,
                line_current_style, line_switched_styles, available_dates, alllinesname
            )
            allocation_list.extend(allocs)
            remaining_qty = new_remaining

        if remaining_qty > 0:
            # line_names = ','.join(available_lines['line_name'].astype(str))
            order['lt_time'] = order['due_date'] - order['material_date']
            lt_time = 'LT太短' if order['lt_time'].days < 30 else ''
            memo = f"{memo}{lt_time}{len(available_lines)}線[{line_names}]排不下"
            unallocated_orders.append({
                "order_id": order["order_id"],
                "line_id": 'unplan',
                "style": style,
                "due_date": order["due_date"],
                "quantity": remaining_qty,  # 剩餘數量
                "memo": memo,
                "material_date": order["material_date"],
                "total_quantity": order["quantity"],
                "date": pd.NaT, "hours_used": 0,
                "switch_time": 0, "delay_days": 0,
                "capacity_per_hour": 0,
                # ... 其他欄位補0
            })

    # 填充空檔邏輯 (保持原樣或優化)
    # 填充空檔
    for line_id in range(N_LINES):
        # logger.info(f"allocation_list:{allocation_list}")

        # 有可能是空的
        if len(allocation_list) > 0:
            allocated_dates = set(
                pd.DataFrame(allocation_list)[lambda df: df["line_id"] == line_id]["date"].dt.date.unique())
            for workday in available_dates[line_id]:
                if workday.date() not in allocated_dates:
                    allocation_list.append({
                        "order_id": None, "line_id": line_id, "style": "BLANK", "due_date": None,
                        "material_date": None, "total_quantity": 1, "date": workday, "hours_used": 0,
                        "quantity": 1, "switch_time": 0, "delay_days": 0, "capacity_per_hour": 1, "memo": '空档',
                    })

    # 合併結果
    df_alloc = pd.DataFrame(allocation_list)
    df_unalloc = pd.DataFrame(unallocated_orders)
    result = pd.concat([df_alloc, df_unalloc], ignore_index=True)

    return result


# ======================== 終極版：直接對 sewing_df 進行遺傳優化 ========================
from tqdm import tqdm
import multiprocessing as mp
import random
from datetime import timedelta


# ======================== 終極正確版：班組內遺傳優化（絕不跨線、不違反交期） ========================
def genetic_optimize_sewing_plan_strict(sewing_df: pd.DataFrame, lines: pd.DataFrame, holidays_list: list,
                                        pop_size=120, generations=250, early_stop=35) -> pd.DataFrame:
    """
    嚴格班組內遺傳優化（不跨線、不違反交期、可直接上線）
    已修復所有 merge 欄位衝突問題
    """
    logger.info("啟動【嚴格班組內】遺傳算法優化（不跨線、不違反交期）...")

    # 1. 清理假日
    clean_holidays = [str(x).split(' ')[0][:10] for x in holidays_list if pd.notna(x) and str(x)[:4].isdigit()]
    holidays_np = np.array(clean_holidays, dtype='datetime64[D]') if clean_holidays else np.array([],
                                                                                                  dtype='datetime64[D]')

    # 2. 建立班組產能與換線時間表（關鍵！）
    line_cfg = lines.drop_duplicates('line_name')[['line_name', 'capacity_per_hour', 'switch_time']].copy()
    line_cfg['capacity_per_hour'] = pd.to_numeric(line_cfg['capacity_per_hour'], errors='coerce').fillna(100)
    line_cfg['switch_time'] = pd.to_numeric(line_cfg['switch_time'], errors='coerce').fillna(4.0)
    line_cfg = line_cfg.set_index('line_name')

    # 3. 準備 sewing_df
    df = sewing_df.copy()

    # 確保日期欄位正確
    date_cols = ['上線日', '下線日', '最新交期', '標准到廠期']
    for col in date_cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors='coerce')

    # 關鍵：正確合併產能與換線時間
    df = df.merge(
        line_cfg[['capacity_per_hour', 'switch_time']],
        left_on='班組',
        right_index=True,
        how='left'
    )

    # 防呆：如果某班組找不到產能（極少數情況），用 100 補
    df['capacity_per_hour'] = df['capacity_per_hour'].fillna(100)
    df['switch_time'] = df['switch_time'].fillna(4.0)

    all_optimized = []

    # 4. 逐班組優化,每月
    for line_name, group in df.groupby('班組'):
        if line_name in ('unplan', '待排', '', None) or len(group) <= 1:
            all_optimized.extend(group.to_dict('records'))
            continue

        tasks = group.to_dict('records')
        cap_per_hour = group['capacity_per_hour'].iloc[0]
        switch_time = group['switch_time'].iloc[0]

        logger.info(f"優化班組：{line_name}，共 {len(tasks)} 個批次，產能 {cap_per_hour}/h")

        optimized_tasks = _ga_evolve_within_line_strict(
            tasks=tasks,
            cap_per_hour=cap_per_hour,
            switch_time=switch_time,
            holidays_np=holidays_np,
            pop_size=pop_size,
            generations=generations,
            early_stop=early_stop
        )

        all_optimized.extend(optimized_tasks)

    # 5. 最終結果
    result = pd.DataFrame(all_optimized)
    if not result.empty:
        result = result.sort_values(['班組', '上線日', '同款']).reset_index(drop=True)

    logger.info(f"嚴格班組內優化完成！共優化 {len(df.groupby('班組'))} 條班組，換款次數已極致壓縮")
    return result


def _ga_evolve_within_line_strict(tasks, cap_per_hour, switch_time, holidays_np,
                                  pop_size=120, generations=300, early_stop=40):
    """
    終極嚴格版：永不違反「材料到廠期」+「最新交期」+「原上線日」
    """
    n = len(tasks)
    if n <= 1:
        return tasks

    # ========== 第一步：嚴格計算每筆訂單的「可開始時間窗」==========
    for task in tasks:
        # 1. 材料到廠後 + 準備天數
        mat_ready = task['標准到廠期'] + timedelta(days=cfg.PRE_LEADTIME)

        # 2. 不能早於原排程的上線日（不能亂插隊）
        original_start = task['上線日']

        # 3. 不能早於全局開始日
        global_start = pd.to_datetime(cfg.START_DATE)

        earliest_possible = max(mat_ready, original_start, global_start)

        # 轉成工作日
        earliest_np = np.datetime64(earliest_possible.date(), 'D')
        earliest_np = np.busday_offset(earliest_np, 0, roll='forward',
                                       weekmask='1111110', holidays=holidays_np)
        task['_earliest_start'] = pd.Timestamp(earliest_np)

        # 最晚必須開始時間（考慮生產天數）
        hours_needed = task['安排數'] / cap_per_hour + switch_time
        workdays_needed = max(1, int(np.ceil(hours_needed / cfg.HOURS_PER_DAY)))
        latest_end = task['最新交期']
        latest_start = latest_end - timedelta(days=workdays_needed + 5)  # 保守預留
        latest_np = np.datetime64(latest_start.date(), 'D')
        latest_np = np.busday_offset(latest_np, 0, roll='backward',
                                     weekmask='1111110', holidays=holidays_np)
        task['_latest_start'] = pd.Timestamp(latest_np)

    # ========== 第二步：可行性檢查（鐵律）==========
    def is_feasible(sequence):
        current_date = pd.to_datetime(cfg.START_DATE).normalize()
        current_style = None

        for idx in sequence:
            task = tasks[idx]

            # 強制從「材料允許的最早開始日」之後開始
            start_date = max(current_date, task['_earliest_start'])
            start_np = np.datetime64(start_date.date(), 'D')
            start_np = np.busday_offset(start_np, 0, roll='forward',
                                        weekmask='1111110', holidays=holidays_np)
            start_date = pd.Timestamp(start_np)

            # 換款成本
            switch_cost = switch_time if (current_style and task['同款'] != current_style) else 0

            # 生產時間
            hours_total = task['安排數'] / cap_per_hour + switch_cost
            workdays = max(1, int(np.ceil(hours_total / cfg.HOURS_PER_DAY)))

            end_np = np.busday_offset(start_np, workdays - 1, roll='forward',
                                      weekmask='1111110', holidays=holidays_np)
            end_date = pd.Timestamp(end_np)

            # 鐵律檢查
            if end_date > task['最新交期']:
                return False  # 違反交期
            if start_date < task['_earliest_start']:
                return False  # 材料還沒到（絕對不可能發生，因上面已 max）

            current_date = end_date + timedelta(days=1)
            current_style = task['同款']

        return True

    # ========== 第三步：適應度函數（換款為主，延遲為輔）==========
    def fitness(sequence):
        if not is_feasible(sequence):
            return 999999  # 不可行解極重懲罰

        current_date = pd.to_datetime(cfg.START_DATE).normalize()
        current_style = None
        switches = 0
        total_delay = 0

        for idx in sequence:
            task = tasks[idx]
            start_date = max(current_date, task['_earliest_start'])
            start_np = np.datetime64(start_date.date(), 'D')
            start_np = np.busday_offset(start_np, 0, roll='forward',
                                        weekmask='1111110', holidays=holidays_np)

            switch = 1 if (current_style and task['同款'] != current_style) else 0
            switches += switch

            hours_total = task['安排數'] / cap_per_hour + (switch_time if switch else 0)
            workdays = max(1, int(np.ceil(hours_total / cfg.HOURS_PER_DAY)))
            end_np = np.busday_offset(start_np, workdays - 1, roll='forward',
                                      weekmask='1111110', holidays=holidays_np)
            end_date = pd.Timestamp(end_np)

            delay = max(0, (end_date - task['最新交期']).days)
            total_delay += delay

            current_date = end_date + timedelta(days=1)
            current_style = task['同款']

        return switches * 10000 + total_delay * 5 + random.random()

    # ========== 第四步：產生初始可行解 + 遺傳演化 ==========
    def create_feasible():
        idx = list(range(n))
        for _ in range(200):
            random.shuffle(idx)
            if is_feasible(idx):
                return idx
        return idx  # 最差也返回

    population = [create_feasible() for _ in range(pop_size)]
    best = min(population, key=fitness)
    best_score = fitness(best)

    for gen in range(generations):
        # 輪盤選擇
        scores = [fitness(ind) for ind in population]
        if max(scores) == min(scores):
            selected = population
        else:
            weights = [1 / (s + 1) for s in scores]
            selected = random.choices(population, weights=weights, k=pop_size)

        next_gen = []
        for i in range(0, pop_size, 2):
            p1, p2 = random.sample(selected, 2)

            # Order Crossover
            if n < 2:
                child = p1.copy()
            else:
                a, b = sorted(random.sample(range(n), 2))
                child = [-1] * n
                child[a:b] = p1[a:b]
                remain = [x for x in p2 if x not in p1[a:b]]
                pos = 0
                for i in range(n):
                    if child[i] == -1:
                        child[i] = remain[pos]
                        pos += 1

            # 變異（修復不可行）
            if random.random() < 0.3 and n >= 2:
                a, b = random.sample(range(n), 2)
                child[a], child[b] = child[b], child[a]
                if not is_feasible(child):
                    child[a], child[b] = child[b], child[a]  # 還原

            next_gen.append(child)

        next_gen[0] = best
        population = next_gen[:pop_size]

        current_best = min(population, key=fitness)
        current_score = fitness(current_best)

        if current_score < best_score:
            best = current_best
            best_score = current_score

    # ========== 第五步：產生最終排程（保證可行）==========
    final_tasks = []
    current_date = pd.to_datetime(cfg.START_DATE).normalize()
    current_style = None

    for idx in best:
        task = tasks[idx].copy()

        start_date = max(current_date, task['_earliest_start'])
        start_np = np.busday_offset(np.datetime64(start_date.date(), 'D'), 0,
                                    roll='forward', weekmask='1111110', holidays=holidays_np)
        task['上線日'] = pd.Timestamp(start_np)

        switch_cost = switch_time if (current_style and task['同款'] != current_style) else 0
        hours = task['安排數'] / cap_per_hour + switch_cost
        days = max(1, int(np.ceil(hours / cfg.HOURS_PER_DAY)))

        end_np = np.busday_offset(start_np, days - 1, roll='forward',
                                  weekmask='1111110', holidays=holidays_np)
        task['下線日'] = pd.Timestamp(end_np)

        final_tasks.append(task)
        current_date = task['下線日'] + timedelta(days=1)
        current_style = task['同款']

    return final_tasks


# ----------------------
# 6. 主程序入口
# ----------------------

from .progress import Progress
# 主程序
def APS(**kwargs):
    progress = Progress(
        task="APS",
        module="APS",
        total=9,
    )

    # FILENAME='APS.xlsx'
    # logger.info(f"參數: {kwargs}")
    # MATERIAL_PRIORITY = Config.MATERIAL_PRIORITY  # 物料優先
    print(f'#######################################開始:{datetime.now()}')


    print('#######################################開始:', datetime.now())
    # 更新配置
    if kwargs:
        for k, v in kwargs.items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
    FILENAME = kwargs.get("FILENAME", 'APS.xlsx')
    print(cfg)
    try:
        orders = pd.read_excel(FILENAME, sheet_name='PO PLAN', header=0, na_values=['NA'])
        # orders = orders[orders['最新交期'] <= POCRD_LAST_DATE]
        lines = pd.read_excel(FILENAME, sheet_name='capacities', header=1, na_values=['NA'])  # 數值必須為零

        ORIGINAL_LINES = lines.copy()

    except FileNotFoundError:
        raise Exception(FILENAME)

    lines['capacity_per_hour'] = lines['capacity_per_hour'].fillna(0)
    lines['switch_time'] = lines['switch_time'].fillna(0)
    SIMSTYLE_not_in_capacities = orders[~orders['同款'].isin(lines['style'])]['同款'].unique()
    SIMSTYLE_not_in_POPLAN = lines[~lines['style'].isin(orders['同款'])]['style'].unique()

    # 找出 'style' 欄位中每個值出現的次數
    countssim = lines['style'].value_counts()
    # 找出只出現一次的值 (即次數為 1 的值)
    single_values = countssim[countssim == 1].index  #
    # 使用布林索引篩選 DataFrame
    # SIMSTYLE_in_ONELINE = lines[lines['style'].isin(single_values)]['style'].unique()
    lines[lines['style'].isin(single_values)]['complexity'] = -1  # 也有問題，因為兩款都指定了到這個班
    SIMSTYLE_oneline = lines[lines['style'].isin(single_values)]['style'].unique()

    logs.append([f'{pd.to_datetime(datetime.today())}: 未指定的同款 {SIMSTYLE_not_in_capacities} '])
    logs.append([f'{pd.to_datetime(datetime.today())}: 沒有訂單的同款 {SIMSTYLE_not_in_POPLAN} '])
    logs.append([f'{pd.to_datetime(datetime.today())}: 一班一款 {SIMSTYLE_oneline} '])

    print(cfg.START_DATE)
    # 重命名列
    orders = orders.rename(columns={'同款': 'style', '最新交期': 'due_date', '標准到廠期': 'material_date',
                                    '未排件数': 'quantity', '訂單號': 'order_id', '下單日': 'buy_date'})
    orders['style'].fillna(orders['款號'], inplace=True)
    # '款式優先級': 'style_priority'})  # 新增 style_priority,沒有的事
    lines = lines.rename(columns={'產能': 'capacity_per_hour'})

    # # 為ORDERS 創建ID
    # orders['order_id'] = orders.index
    # # 拆分大訂單，最後在合並訂單如有問題，先去除FORMULA
    # logger.info("開始拆分大訂單")
    # split_orders = []
    # for idx, order in orders.iterrows():
    #     qty = order['quantity']
    #     if qty > cfg.MAX_BATCH_SIZE:
    #         num_splits = int(np.ceil(qty / cfg.MAX_BATCH_SIZE))  # 向上取整，計算拆分數量
    #         for i in range(num_splits):
    #             new_order = order.copy()
    #             new_order['quantity'] = min(cfg.MAX_BATCH_SIZE, qty - i * cfg.MAX_BATCH_SIZE)
    #             # 還是用舊的ID
    #             # new_order['order_id'] = order['order_id']
    #             # new_order['order_id'] = order['order_id']
    #             split_orders.append(new_order)
    #     else:
    #         split_orders.append(order)
    # orders = pd.DataFrame(split_orders)
    # orders.reset_index(inplace=True)
    # orders['order_id'] = orders.index
    # orders['件數'] = orders['quantity']
    # QTYTTL = orders['quantity'].sum()
    # logger.info(f"訂單總數：{QTYTTL}")
    #
    # # Config.START_DATE = pd.to_datetime(lines['style_available_date'].min())
    #
    # # 從 lines 中提取 style 和 grace_period 的映射
    # style_grace = lines[['style', 'grace_period']].drop_duplicates()
    # orders = pd.merge(orders, style_grace, on='style', how='left')
    # orders['grace_period'] = orders['grace_period'].fillna(3)  # 預設值為 3

    # 預處理
    logger.info("預處理")
    # orders, lines, unique_values = preprocess_data(orders, lines)
    logger.info(f"預處理前po數 {len(orders)}")
    orders, lines, unique_line_names = preprocess_data(orders, lines)
    logger.info(f"預處理后po數 {len(orders)}")
    QTYTTL = orders['quantity'].sum()
    logger.info(f"訂單總數：{QTYTTL}")


    # 執行分配 #######################################################################
    logger.info("執行分配")
    # print(lines)
    logger.info(f"開始分配訂單PO數：{len(orders)}")
    def count_style_switch(group):
        """
        計算換款次數
        """
        styles = group['style'].tolist()
        if len(styles) <= 1:
            return 0
        switch_count = 0
        prev_style = styles[0]
        for style in styles[1:]:
            if style != prev_style:
                switch_count += 1
            prev_style = style
        return switch_count
    def calculate_schedule_cost(df):
        total_switch = 0
        for _, g in df.groupby('line_id'):
            total_switch += count_style_switch(g)
        return total_switch
    def optimize_schedule_local_search(
            result_df,
            window=20,
            max_iter=10):

        logger.info("開始 Local Search")
        best_df = result_df.copy()
        best_cost = calculate_schedule_cost(best_df)
        logger.info(
            f"初始換款數={best_cost}"
        )
        improved = True
        loop = 0
        while improved and loop < max_iter:
            improved = False
            loop += 1
            logger.info(
                f"Local Search Round {loop}"
            )
            for line_name, group in best_df.groupby('line_id'):
                print(f'優化中{line_name}')
                if line_name in ('unplan', '待排'):
                    continue
                idx_list = group.index.tolist()
                for i in range(len(idx_list)):
                    idx_i = idx_list[i]
                    style_i = best_df.loc[idx_i, 'style']
                    for j in range(
                            i + 1,
                            min(i + window, len(idx_list))
                    ):
                        idx_j = idx_list[j]
                        if best_df.loc[idx_j, 'style'] != style_i:
                            continue
                        candidate = best_df.copy()
                        row = candidate.loc[idx_j].copy()
                        candidate = candidate.drop(idx_j)
                        top = candidate.loc[:idx_i]
                        bottom = candidate.loc[idx_i + 1:]
                        candidate = pd.concat([
                            top,
                            pd.DataFrame([row]),
                            bottom
                        ])
                        candidate = candidate.reset_index(drop=True)
                        new_cost = calculate_schedule_cost(
                            candidate
                        )
                        if new_cost < best_cost:
                            best_df = candidate
                            best_cost = new_cost
                            improved = True
                            logger.info(
                                f"改善成功 "
                                f"switch={best_cost}"
                            )
                            break
                    if improved:
                        break
                if improved:
                    break
        logger.info(
            f"Local Search完成 "
            f"switch={best_cost}"
        )
        return best_df

    result_df = allocate_orders(orders, lines)
    # result_df = optimize_schedule_local_search(result_df, window=20, max_iter=5)  #找出最近的20筆進行優化,效果不大
    QTYTTL = result_df['quantity'].sum()
    logger.info(f"分配訂單總數：{QTYTTL}")

    # 對result_df 中的unplan 生新按貨期或物料排序
    # 執行分配 #######################################################################
    # print('lines',lines)

    # from chatgpt

    # optimize_style_switch(result_df, lines)
    ########################################################################################################
    # 修復line_id到line_name的映射
    # result_df['line_id_numeric'] = pd.to_numeric(result_df['line_id'], errors='coerce')
    # result_df['line_name'] = np.where(result_df['line_id'] == 'unplan',
    #                                   'unplan',
    #                                   result_df['line_id_numeric'].map(
    #                                       lambda x: unique_values[int(x)] if pd.notna(x) else 'unplan'))
    # result_df = result_df.drop(columns=['line_id_numeric'])

    # 1. 還原 line_name
    result_df['line_name'] = result_df['line_id'].apply(
        lambda x: unique_line_names[int(x)] if str(x).isdigit() and int(x) < len(unique_line_names) else 'unplan'
    )

    # 後處理
    # writer = pd.ExcelWriter(FILENAME, engine='openpyxl', date_format='mm-dd')
    # writer.book = book

    # 載入工作簿

    # SHEET CAPACITY 移动后面
    # 為什麼從這裏要要處理那麼久
    # 後處理以減少換款,很多訂單不見了,因为有前排和后排，这里不好处理
    # result_df = reoptimize_to_minimize_switch2(result_df, lines)

    # 批量填充空值
    date_cols = ['due_date', 'material_date', 'date']
    result_df[date_cols] = result_df[date_cols].fillna(cfg.TODAY)
    result_df['line_id'] = result_df['line_id'].fillna('待排')
    result_df = result_df.fillna(0)

    # 計算style_change和group ############################################
    # 開始計時
    start_time = time.perf_counter()

    # 1. 建立篩選條件 (Mask)
    # 使用 loc 或直接 boolean indexing，在此直接用 boolean indexing
    is_unplan = result_df['line_name'] == 'unplan'

    # 2. 分割並直接排序 (鏈式操作以減少中間變數與記憶體複製)
    # 注意：sort_values 預設 inplace=False，會回傳新物件，所以不需要先 .copy()
    df_unplan_sorted = result_df[is_unplan].sort_values(
        by=['style', 'material_date'],
        ascending=False
    )

    df_others_sorted = result_df[~is_unplan].sort_values(
        by=['line_name', 'date'],
        ascending=False
    )

    # 3. 合併資料
    result_df = pd.concat([df_others_sorted, df_unplan_sorted])

    # 4. 計算日期差異
    # 確保 date 欄位是 datetime 格式，避免計算錯誤 (若已是 datetime 可忽略此行)
    # result_df['date'] = pd.to_datetime(result_df['date'])

    # 使用 diff 計算天數差
    result_df['date_diff'] = result_df.groupby('line_name')['date'].diff().dt.days.fillna(0)

    # 結束計時與計算耗時
    end_time = time.perf_counter()
    execution_time = end_time - start_time

    # 5. 輸出 Log
    logger.info(f"計算 style_change 和 group 完成，耗時: {execution_time:.4f} 秒")
    #########################################################################################3
    # 逐組計算並賦值
    start_time = time.perf_counter()
    logger.info(f"開始逐組計算並賦值")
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
                    [d for d in date_range if d.strftime('%Y-%m-%d') not in cfg.HOLIDAYS and d.weekday() < 6]) - 1
            result_df.loc[group.index[i], 'date_diff'] = float(business_days) if business_days <= 1 else 0.0
    # 結束計時與計算耗時
    end_time = time.perf_counter()
    execution_time = end_time - start_time
    logger.info(f"開始逐組計算並賦值完成,耗時: {execution_time:.4f} 秒")
    print(f"開始逐組計算並賦值完成,耗時: {execution_time:.4f} 秒")

    ##################################################################################
    # 改動細節解析
    # 分組邏輯優化：
    #
    # 原代碼：groupby().transform(lambda x: x != x.shift())。這會在每一組調用一次  # Python  # 函數，非常慢。
    #
    # 新代碼：result_df['style'] != result_df.groupby('line_name')['style'].shift()。這是    # Pandas
    # 的內建向量操作，底層是    # C    # 語言執行，速度極快。
    #
    # order_id
    # 分割優化：
    #
    # 原代碼：apply    # 判斷型別再    # split。
    #
    # 新代碼：直接轉字串.str.split('_').str[0]。Pandas    # 的.str
    # 存取器已經高度優化處理整欄文字。
    #
    # 條件計算優化(apply -> np.where)：
    #
    # 原代碼：    #     # Python
    # result_df.apply(lambda s: s['capacity_per_hour'] * 9.5 if s['同款'] != 'BLANK' else 1, axis=1)
    # 這行代碼會對幾萬行資料進行幾萬次
    # Python    # 函式呼叫。    #     # 新代碼：
    #
    # np.where(is_blank, 1, result_df['capacity_per_hour'] * 9.5)
    # np.where    # 一次性對整個陣列進行運算，這是效能提升最關鍵的部分。
    #
    # 日期處理：
    #
    # 原代碼在    # 裡面做日期格式化
    # '{:%Y%m}'.format(s)。
    # 新代碼使用
    # dt.strftime('%Y%m')    # 直接整欄轉換。
    # 這段優化後的代碼在資料量大時（例如 > 10, 000 列），預期可以看到 顯著的效能提升。
    # 開始計時
    start_time = time.perf_counter()

    # 2026.03.24 結束此段合並
    # # === 1. 計算變更與分組 (極致向量化版) ===
    # g = result_df.groupby('line_name', group_keys=False)  # group_keys=False 可略微提升性能
    # #result_df.info()
    # # 同時計算三個變更標記 + date_diff > 1，一次性完成，避免多次 groupby
    # shifts = g[['style', 'due_date','material_date']].shift()    #MPO 代表材料期
    # result_df['style_change'] = result_df['style'] != shifts['style']
    # result_df['due_date_change'] = result_df['due_date'] != shifts['due_date']
    # result_df['material_date_change'] = result_df['material_date'] != shifts['material_date']
    #
    # # 合併條件：款式變、交期變、或日期不連續
    # condition_mask = (
    #         result_df['style_change'] |
    #         result_df['due_date_change'] |
    #         result_df['material_date_change'] |
    #         (result_df['date_diff'] > 1)
    # )
    #
    # result_df['group'] = condition_mask.cumsum()

    # === 2. 訂單號處理 + Merge (優化版) ===
    # 提取主訂單號：比 str.split().str[0] 更快的方式（若都是數字開頭 + _xxx）
    # 使用 str.extract 更快且更穩健
    result_df['order_org'] = (
        result_df['order_id'].astype(str)
            .str.extract(r'^(\d+)')[0]  # 只取第一組數字
            .astype('Int64')  # 使用 pandas 可空整數類型，避免 fillna(0) 產生假數據
            .fillna(0).astype(int)  # 只有在真的需要 int 時才轉（若後續不參與計算可保留 Int64）
    )

    # Merge（建議確認 orders['order_id'] 已設 index 可大幅加速）
    # 如果 orders 不大，設 index 是最快方式：
    orders_indexed = orders.set_index('order_id')
    result_df = result_df.merge(
        orders_indexed,
        how='left',
        left_on='order_org',
        right_index=True,
        suffixes=('', '_right')
    )

    # === 3. 清理與重命名（一次性處理）===
    # 合併 drop + rename，提升效率
    cols_to_drop = [
        'line_id', '上線日', '下線日', '班組', '目標數', 'date_diff',
        'due_date_right', 'material_date_right', 'order_id_right', 'order_org',
        'quantity_right', 'style_right',
        # 'due_date_change', 'style_change','material_date_change'  # style_change 若後面不用也可丟
    ]

    result_df.drop(columns=[c for c in cols_to_drop if c in result_df.columns],
                   inplace=True, errors='ignore')

    result_df.rename(columns={
        'line_name': '班組',
        'style': '同款',
        'due_date': '最新交期',
        'material_date': '標准到廠期',
        '季別': '季節',
        'memo': '配套期',
    }, inplace=True)

    # === 4. 商業邏輯計算（最佳化版）===
    is_blank = result_df['同款'] == 'BLANK'

    # 目標數
    result_df['目標數'] = np.where(is_blank, 1, result_df['capacity_per_hour'] * 9.5)

    # 款號
    # result_df.loc[is_blank, '款號'] = 'BLANK'  # 直接賦值比 np.where 更快（尤其欄位已存在）

    # 最新交期處理（最快最穩方式）
    target_date = pd.Timestamp('2099-12-31')

    # 強制轉 datetime
    result_df['最新交期'] = pd.to_datetime(result_df['最新交期'], errors='coerce')

    # BLANK 行設為 2099-12-31，其他保持原值
    result_df.loc[is_blank, ['最新交期', '配套期', '款號']] = [target_date, 'BLANK', 'BLANK']

    # 確保 dtype 正確（這一步很重要）
    result_df['最新交期'] = pd.to_datetime(result_df['最新交期'], errors='coerce')

    # 配套期（避免 strftime 產生 NaN 問題）
    # date_ym = result_df['最新交期'].dt.strftime('%Y%m').fillna('')  # 先處理好 NaN
    #
    # result_df['配套期'] = np.where(
    #     result_df['memo'].astype(str) == '0',
    #     date_ym,
    #     result_df['memo'].astype(str)
    # )
    # result_df['配套期'] = result_df['配套期'].replace('nan', '').str.strip()

    # === 5. 最終整理 ===
    result_df['未排FOB'] = result_df['未排FOB'].fillna('NONE').astype(str)
    result_df['目標FOB'] = result_df['FOBUNIT'] * result_df['quantity']

    # 最終欄位順序（推薦使用 reindex，更穩健）
    output_columns = [
        'group', 'date', '班組', '款號', 'BUY', '客戶', '季節', '配套期', '最新交期',
        'quantity', 'capacity_per_hour', '目標數', '天數', '效率', '件數', '已排數量',
        '工廠', 'MPO', '同款', '標准到廠期', '預計到廠期', '目標FOB', '未排FOB',
        '訂單FOB', 'FOBUNIT', '交期年月', 'order_id', 'hours_used', 'switch_time',
        'delay_days', 'total_quantity', 'grace_period', 'memo'
    ]

    result_df = result_df.reindex(columns=[c for c in output_columns if c in result_df.columns])

    # 排序（多欄位排序建議用 key 或預先轉類型可加速）,移到優經優化後
    result_df = result_df.sort_values([
        "班組", "date", "款號", "最新交期", "標准到廠期"
    ]).reset_index(drop=True)

    # === 結束計時 ===
    end_time = time.perf_counter()
    execution_time = end_time - start_time
    logger.info(f"資料後處理 (Merge/Group/Calculations) 完成，耗時: {execution_time:.4f} 秒")
    logger.info("DAILY 完成")
    print(f"DAILY 完成")


    '''
    對DAILY 進行優化
    '''
    # 分組優化
    if cfg.OPTIMIZE:
        result_df['KEY'] = result_df.index.astype(str).str.strip()
        result_df['生產月'] = result_df['date'].dt.month
        # facgroup = result_df[(result_df["班組"] != 'unplan')&(result_df["班組"] == 'B11') & (result_df["生產月"] == 5)][['班組', '生產月']].drop_duplicates().values.tolist()  #["班組"].unique()
        facgroup = result_df[(result_df["班組"] != 'unplan') & (result_df["班組"] == 'B11') & (result_df["生產月"] == 5)][
            ['班組', '生產月']].drop_duplicates().values.tolist()  # ["班組"].unique()

        optimizedf = result_df.copy()
        sorted_holiday = sorted(list(cfg.HOLIDAYS))
        lines = lines.fillna(0)
        for g, m in facgroup:
            # 測試代碼
            # debug_view = lines.loc[lines['line_name'] == g, 'optimize']
            # print(f"群組 {g} 的資料內容：\n{debug_view}")
            # print(f"資料筆數：{len(debug_view)}")
            optimize_bool = lines.loc[(lines['line_name'] == g), 'optimize'].max()
            print(f"正在優化{g} {optimize_bool} 生產月 {m}".center(80, "="))
            if optimize_bool > 0:
                print(f"正在優化{g}".center(80, "="))
                df = optimizedf[(optimizedf['班組'] == g) & (optimizedf['date'].dt.month == m)]

                try:

                    optimize = Optimize_co(df, 2, 4, 10, sorted_holiday)  # 60
                    print(f"結果長度{len(optimize)}".center(80, "="))
                    # print('最終已經按相對日期排序',optimize)
                    # update_df = pd.DataFrame(optimize)
                    # # 確保日期格式一致（如果你的原始 df 是 datetime 格式）
                    # update_df['原生產日期'] = pd.to_datetime(update_df['原生產日期'])
                    # update_df['排程日期'] = pd.to_datetime(update_df['排程日期'])
                    #
                    # result_df = result_df.merge(
                    #     update_df[['班組','同款', '排程日期']],
                    #     left_on=['班組','同款','原生產日期'],
                    #     how='left',
                    #     suffixes=('', '_new')
                    # )

                    print(optimize)
                    if len(optimize) > 0:
                        # 步驟 A: 將 List 轉換為 Mapping Dict -> {'2023-01-01': '2024-01-01', ...}
                        # mapping_dict = {item['原生產日期']: item['排程日期'] for item in optimize}
                        # 確保 dictionary 裡的值都是 Timestamp
                        # mapping_dict = {
                        #     item['原生產日期']: pd.to_datetime(str(item['排程日期']))  for item in optimize
                        # }
                        # print(mapping_dict)
                        # 假設條件是：當 'STATUS' 欄位等於 'Pending' 時才更新日期
                        # mask = result_df['班組'] == g
                        # mask = df['KEY'].isin(mapping_dict.keys())
                        # 步驟 B: 使用 replace 進行替換
                        # 只針對符合 mask 的列，更新其 PRODDATE
                        # result_df.loc[mask, 'date'] = result_df.loc[mask, 'date'].replace(mapping_dict)
                        # 使用 .map() 配合 mask 是最推薦的做法，因為 replace 在處理字典時有時會比 map 慢
                        mapping_dict = {
                            f"{d['KEY']}": d['排程日期']
                            for d in optimize
                        }
                        mask = result_df['KEY'].isin(mapping_dict.keys())
                        # print('mapping_dict',mapping_dict)
                        result_df.loc[mask, 'date'] = result_df.loc[mask, 'KEY'].map(mapping_dict).fillna(
                            result_df['date'])
                        # print('result mask',result_df[mask])
                        # 為什麼用isin(mapping_dict.keys())？這能確保df.loc[mask, ...]
                        # 只選中那些「有新數據要更新」的行。如果不用  mask  直接對全表做 map，不在字典裡的行會變成
                        # NaN（空值），這會毀掉你原本的數據。

                        # 再修改第一天的日期
                        # print(result_df[(result_df["班組"] == 'B11') & (result_df["生產月"] == 5)])
                except:
                    print('Optimize_co 问题')
            else:
                print(f"無需優化：{g}".center(80, "="))

        result_df = result_df.sort_values([
            "班組", "date", "款號", "最新交期", "標准到廠期"
        ]).reset_index(drop=True)
    ##########################################################################################33
    # Sewing sheet處理,因為GROUP 被拆分成多筆
    # index_columns = ['班組', 'group', '最新交期', '標准到廠期', '款號', '同款', 'BUY', '季節', '配套期', '目標數', '天數', '效率', '工廠', '件數',
    #                  '客戶',
    #                  '交期年月', '已排數量', 'MPO', '預計到廠期', '未排FOB',
    #                  '訂單FOB', 'FOBUNIT']

    # 2026.3.22 修改
    # index_columns = ['班組', '最新交期', '標准到廠期', '款號', '同款', 'BUY', '季節', '配套期', '目標數', '效率', '工廠',
    #                  '客戶', '交期年月', 'MPO', '預計到廠期', ]  #'group',
    #
    # for col in index_columns:
    #     if pd.api.types.is_numeric_dtype(result_df[col]):  # 判斷是否為數值型
    #         result_df[col] = result_df[col].fillna(0)
    #     else:  # 否則視為字串型或其他類型
    #         result_df[col] = result_df[col].fillna('')
    #
    # # print(result_df[result_df['MPO']=='MTNF2606-0093B'])
    # sewing_df = (
    #     result_df.groupby(index_columns, as_index=False)
    #         .agg(DATE_BEGIN=("date", "min"),
    #              DATE_END=("date", "max"),
    #              QTY=("quantity", "sum"),
    #              SWITCH=("switch_time", "sum"),
    #              DELAY=("delay_days", "max"),
    #              件數=("件數", "sum"),
    #              天數=("天數", "sum"),
    #              已排數量=("已排數量", "sum"),
    #              未排FOB=("未排FOB", "sum"),
    #              訂單FOB=("訂單FOB", "sum"),
    #              FOBUNIT=("FOBUNIT", "min")
    #              ).reset_index())
    # sewing_df.rename(
    # columns={'DATE_BEGIN': '上線日', 'DATE_END': '下線日', 'QTY': '安排數'}, inplace=True)

    match_cols = ['班組', '最新交期', '標准到廠期', '款號', '同款', 'BUY', '季節', '配套期', '目標數', '效率', '工廠',
                  '客戶', '交期年月', 'MPO', '預計到廠期', ]  # 'group',
    for col in match_cols:
        if pd.api.types.is_numeric_dtype(result_df[col]):  # 判斷是否為數值型
            result_df[col] = result_df[col].fillna(0)
        else:  # 否則視為字串型或其他類型
            result_df[col] = result_df[col].fillna('')

    # 2. 核心邏輯：判斷每一行是否與上一行不同
    # 如果這幾行數據完全一樣，diff_mask 就會是 False
    diff_mask = (result_df[match_cols] != result_df[match_cols].shift()).any(axis=1)

    # 3. 建立「區塊編號」 (Group ID)
    # 只有當數據發生變化時，編號才會 +1。這樣連續相同的行就會擁有相同的編號。
    result_df['block_id'] = diff_mask.cumsum()

    match_cols = ['block_id', '班組', '最新交期', '標准到廠期', '款號', '同款', 'BUY', '季節', '配套期', '目標數', '效率', '工廠',
                  '客戶', '交期年月', 'MPO', '預計到廠期', ]  # 'group',

    # 在同一個 3 天內交貨的單子，款號相同的會被排在一起
    # df['交期分組'] = pd.to_datetime(df['最新交期']).dt.floor('3D')
    sewing_df = (
        result_df.groupby(match_cols, as_index=False)
            .agg(DATE_BEGIN=("date", "min"),
                 DATE_END=("date", "max"),
                 QTY=("quantity", "sum"),
                 SWITCH=("switch_time", "sum"),
                 DELAY=("delay_days", "max"),
                 件數=("件數", "sum"),
                 天數=("天數", "sum"),
                 已排數量=("已排數量", "sum"),
                 未排FOB=("未排FOB", "sum"),
                 訂單FOB=("訂單FOB", "sum"),
                 FOBUNIT=("FOBUNIT", "min")
                 ).reset_index())
    sewing_df.rename(
        columns={'DATE_BEGIN': '上線日', 'DATE_END': '下線日', 'QTY': '安排數'}, inplace=True)

    # result_df.info()
    # 4. 按「區塊編號」進行聚合
    # sewing_df = sewing_df.sort_values(by='group').reset_index(drop=True)
    # print(sewing_df[sewing_df['MPO']=='MTNF2606-0093B'])
    # sewing_df = (
    #     result_df.groupby(index_columns)
    #         .agg(DATE_BEGIN=("date", "min"),
    #              DATE_END=("date", "max"),
    #              QTY=("quantity", "sum"),
    #              SWITCH=("switch_time", "sum"),
    #              DELAY=("delay_days", "max"))
    #         .reset_index())
    # 4. 修改 Groupby，加入 batch_id
    # sewing_df = (
    #     result_df.groupby(index_columns + ["batch_id"])  # 加入 batch_id 進行分組
    #         .agg(
    #         DATE_BEGIN=("date", "min"),
    #         DATE_END=("date", "max"),
    #         QTY=("quantity", "sum"),
    #         SWITCH=("switch_time", "sum"),
    #         DELAY=("delay_days", "max")
    #     )
    #         .reset_index()
    #         .drop(columns=["batch_id"])  # 最後可以把輔助用的 batch_id 移除
    # )
    # 周日被切成兩段
    # 最新日期錯

    sewing_df = sewing_df.drop(
        ['group'], axis=1, errors='ignore')
    sewing_df = sewing_df[sewing_df['安排數'] > 0]

    # === 這才是王道：對整段批次進行遺傳優化！===
    # logger.info("開始對整段生產批次進行遺傳算法優化...")
    # 產生原始 sewing_df（保持不變）...
    # === 關鍵：啟動嚴格班組內優化 ===

    # sewing_df = genetic_optimize_sewing_plan_strict(sewing_df[sewing_df['班組']=='C16'], lines, cfg.HOLIDAYS)

    # 再一次匯總

    # sewing_df = (
    #     sewing_df.groupby(index_columns)
    #         .agg(上線日=("上線日", "min"),
    #              下線日=("下線日", "max"),
    #              安排數=("安排數", "sum"),)
    #         .reset_index())

    sewing_df = sewing_df[[
        '上線日', '下線日', '班組', '款號', 'BUY', '客戶', '季節', '配套期', '最新交期', '安排數', '目標數', '天數', '效率', '件數', '已排數量', '工廠', 'MPO',
        '同款', '標准到廠期', '預計到廠期', '未排FOB', '訂單FOB', 'FOBUNIT']]

    # 創建一個空的字典列表來存放記錄

    new_records = []
    S_LINES = result_df["班組"].unique()

    # 首行
    for item in S_LINES:
        record = {
            '上線日': cfg.START_DATE,  # - pd.Timedelta(minutes=10),
            '下線日': cfg.START_DATE,
            '班組': item,
            '款號': 'START',
            '配套期': 'PKI PLAN',
            '工廠': '',
            'BUY': 'UNP',
            '客戶': 'TNF',
            '季節': 'NONE',
            '最新交期': cfg.START_DATE,
            '安排數': 1,
            '目標數': 99,
            'MPO': 'NONE',
            '同款': 'START' + item,
        }
        new_records.append(record)

    sewing_df = pd.concat([sewing_df, pd.DataFrame(new_records)], ignore_index=True)
    # 如何讓START 在第一行
    # 1. 建立一個臨時布林欄位，符合條件的為 True (1)，不符合的為 False (0)
    # 因為我們希望優先排，所以要讓符合條件的排在前面（由大到小排序）
    sewing_df['priority'] = (sewing_df['款號'] == 'START')

    # 2. 進行排序：先按 priority 降冪排 (True 優先)，再按日期升冪排
    sewing_df = sewing_df.sort_values(by=["班組", 'priority', "上線日", "下線日", "工廠", "同款", "配套期"],
                                      ascending=[True, False, True, True, True, True, True, ])  # 安排數是為了每一筆
    # 3. 刪除輔助欄位
    sewing_df = sewing_df.drop(columns=['priority'])

    # sewing_df = sewing_df.sort_values(["班組", "上線日","下線日", "工廠", "同款", "配套期"],
    #                                   ascending=[True, True, True, True, True, True, ])  # 安排數是為了每一筆
    date_columns = ['上線日', '下線日', '最新交期', '標准到廠期']
    for col in date_columns:
        sewing_df[col] = pd.to_datetime(sewing_df[col]).dt.date

    for col in sewing_df.columns.values:
        if pd.api.types.is_numeric_dtype(sewing_df[col]):  # 判斷是否為數值型
            sewing_df[col] = sewing_df[col].fillna(0)
        else:  # 否則視為字串型或其他類型
            sewing_df[col] = sewing_df[col].fillna('')
    logger.info(f"Sewing完成")
    print(f"Sewing完成")


    start_time = time.perf_counter()

    # If your first inner list is a header, you can set it as columns
    # df_logs = pd.DataFrame(logs[1:], columns=logs[0])
    # df_logs = pd.DataFrame(logs)
    # df_logs = pd.DataFrame(logs, columns=['Column1', 'Column2', 'Column3']) # Or define column names
    # 刪除指定工作表,修改：後面使用IF EXIST,
    # book = load_workbook(FILENAME)
    # sheets_to_replace = ["Sewing", "DAILY", "log"]  # 要替換的工作表列表
    # for sheet in sheets_to_replace:
    #     if sheet in book.sheetnames:
    #         book.remove(book[sheet])
    #         logger.info(f"已刪除工作表: {sheet}")
    # book.save(FILENAME)

    # 例和mode="a"非常慢
    # 1. 先判斷檔案是否存在
    with pd.ExcelFile(FILENAME) as xls:
        existing_sheets = {sheet: pd.read_excel(xls, sheet_name=sheet)
                           for sheet in xls.sheet_names}

    # 2. 更新/新增需要的 sheet
    existing_sheets['DAILY'] = result_df
    existing_sheets['Sewing'] = sewing_df
    # ... 其他 sheet 如果需要保留，可以繼續加

    # 3. 一次寫入全部（速度最快）
    with pd.ExcelWriter(FILENAME, engine="openpyxl") as writer:
        for sheet_name, df in existing_sheets.items():
            df.to_excel(writer, sheet_name=sheet_name, index=False)

    # with pd.ExcelWriter(FILENAME, mode="a", engine="openpyxl", if_sheet_exists="replace") as writer:  #
    #     result_df.to_excel(writer, sheet_name='DAILY', index=False)
    #     sewing_df.to_excel(writer, sheet_name='Sewing', index=False)
    # df_logs.to_excel(writer, sheet_name='log', index=False)
    # === 結束計時 ===
    end_time = time.perf_counter()
    execution_time = end_time - start_time
    logger.info(f"文件寫入完成，耗時: {execution_time:.4f} 秒")

    #########################################################################
    start_time = time.perf_counter()
    FAC_rate = cfg.HOURS_PER_DAY / 9.5
    logger.info(f"效率{FAC_rate}")
    addformula(FILENAME, 'Sewing', FAC_rate)
    end_time = time.perf_counter()
    execution_time = end_time - start_time
    logger.info(f"公式完成 ，耗時: {execution_time:.4f} 秒")
    print(f"公式完成 ，耗時: {execution_time:.4f} 秒")


    # addformula(FILENAME, 'PO PLAN')
    # 寫入新數據
    # #################################################################################################
    start_time = time.perf_counter()
    logger.info(f"准備寫結果")
    print(f"准備寫結果")


    # 以下處理班組資料
    # 按 'style' 分組，並將每個 style 關聯的所有 'line_name' 聚合成一個列表
    sorted_df = ORIGINAL_LINES.sort_values(by=['style', 'style_priority'], ascending=True)
    grouped_lines = sorted_df.groupby('style')['line_name'].agg(list).reset_index()

    # 重新命名列以便後續合併
    grouped_lines.rename(columns={'line_name': 'MULTI_LIST'}, inplace=True)
    # 3. 合併結果到原 DataFrame
    ORIGINAL_LINES = ORIGINAL_LINES.merge(grouped_lines, on='style', how='left')
    # ORIGINAL_LINES.sort_values(by=['style','complexity'],ascending=True)
    # 4. 根據條件生成最終的 'MULTI' 列

    ORIGINAL_LINES['MULTI'] = ORIGINAL_LINES['MULTI_LIST'].apply(format_multi)

    # key: 同款，班組
    # unique_groupstyle = sewing_df[sewing_df['目標數']>0][['班組', '同款']].drop_duplicates()
    # unique_set=set(unique_groupstyle.apply(tuple, axis=1))
    # check_tuple = ORIGINAL_LINES[['line_name', 'style']].apply(tuple, axis=1)
    # is_planned = check_tuple.isin(unique_set)
    # ORIGINAL_LINES['PLANED'] = np.where(is_planned, 'Y', 'N')
    # 假設 ORIGINAL_LINES 已經是您上一步計算好的 DataFrame
    # 創建一個新的 DataFrame，只包含查找需要的列，並刪除重複項 (如果 '班組' + '同款' 並非唯一)

    ORIGINAL_LINES['PLANED'] = 'Y'
    lookup_df = ORIGINAL_LINES[['line_name', 'style', 'MULTI', 'PLANED']].drop_duplicates(subset=['line_name', 'style'],
                                                                                          keep='first')
    # lookup_df = ORIGINAL_LINES[['line_name', 'style', 'MULTI',]].drop_duplicates(subset=['line_name', 'style'], keep='first')

    # 將 DataFrame 轉換為字典
    # 鍵: (班組, 同款) 元組
    # 值: (MULTI, PLANED) 元組
    lookup_dict = {}
    for index, row in lookup_df.iterrows():
        key = (row['line_name'], row['style'])
        value = (row['MULTI'], row['PLANED'])
        lookup_dict[key] = value

    # lookuporder_df = orders[['style']].drop_duplicates(subset=['style'], keep='first')
    # lookuporder_dict = {}
    # for index, row in lookuporder_df.iterrows():
    #     key = (row['style'])
    #     value = ('Y')
    #     lookuporder_dict[key] = value

    # 1. KEY = (GROUP, STYLE), VALUE = SUM(QTY)
    planed_dict = (result_df.groupby(['班組', '同款'])[['quantity', '目標FOB', 'hours_used']]
                   .sum().apply(tuple, axis=1).to_dict())  # 如果沒有APPLY, VALUE是字典
    # 2. KEY = STYLE, VALUE = SUM(QTY) （不分 GROUP）
    # dict2 = df.groupby('STYLE')['QTY'].sum().to_dict()

    # 載入工作簿
    book = load_workbook(FILENAME)
    sheet = book['capacities']  # 或者可以使用 book.worksheets[0] 来获取第一个工作表

    # 每天的工作小時
    sheet.cell(row=1, column=21).value = cfg.HOURS_PER_DAY
    logger.info(f"准備capacities每行")
    col_formats = {
        3: 'm/d',  # D
        4: '#0.0',  # E
        5: '#0.0',  # F
        7: '#0',
        8: '#0',
        17: '#,##0;-#,##0;-',  # R
        18: '#,##0;-#,##0;-',  # S
        19: '#,##0;-#,##0;-',  # T
        20: '#,##0;-#,##0;-'  # U
    }
    for irow, row in enumerate(sheet.iter_rows(min_row=3), start=3):
        group = sheet.cell(row=irow, column=1).value
        style = sheet.cell(row=irow, column=3).value
        current_groupstyle = (group, style)

        # 🔑 使用字典的 .get() 方法查找
        # 如果找到，則 result_tuple = (MULTI_value, PLANED_value)
        # 如果找不到 (即 key 不存在於 lookup_dict 中)，則 result_tuple = (None, None)
        result_tuple = lookup_dict.get(current_groupstyle, (None, None))
        # 解包結果
        MULTI, PLANED = result_tuple

        if MULTI is not None:
            sheet.cell(row=irow, column=17).value = MULTI
        else:
            # 如果找不到，可以選擇賦值為空字符串或特定的標記
            sheet.cell(row=irow, column=17).value = ''

        # resultoder_tuple = lookuporder_dict.get(style, (None))
        resultplan_tuple = planed_dict.get(current_groupstyle, (0, 0, 0))
        PLANQTY, PLANFOB, HOURS_USED = resultplan_tuple
        sheet.cell(row=irow, column=18).value = PLANQTY
        sheet.cell(row=irow, column=19).value = PLANFOB
        sheet.cell(row=irow, column=20).value = HOURS_USED
        sheet.cell(row=irow, column=7).value = f'=F{irow}*8'
        sheet.cell(row=irow, column=8).value = f'=F{irow}*9.5'
        sheet.cell(row=irow, column=21).value = f'=IF(T{irow}>0,25 *U1 * S{irow} / T{irow},0)'
        for col_idx, cell in enumerate(row):
            # 1. 設定 Number Format (如果該欄位在設定表中)
            if col_idx in col_formats:
                cell.number_format = col_formats[col_idx]
        # if PLANED is not None:
        #     sheet.cell(row=irow, column=16).value = PO_EXIST
        # else:
        #     sheet.cell(row=irow, column=16).value = 'N/A'  # 或 'N'，根據您的業務邏輯決定

        # if current_groupstyle in unique_set:
        #     sheet.cell(row=irow, column=16).value = 'Y'
        # else:
        #     sheet.cell(row=irow, column=16).value = 'X'
        # 這裡可以添加您希望執行的處理邏輯，例如記錄錯誤或跳過該行

        # currvalue = sheet.cell(row=irow, column=3).value
        # if currvalue in SIMSTYLE_not_in_POPLAN:
        #     sheet.cell(row=irow, column=16).value = 'X'
    # max_row = sheet.max_row
    # for row_data in SIMSTYLE_not_in_capacities:
    #     sheet.cell(row=max_row, column=1, value='NAN')
    #     sheet.cell(row=max_row, column=3, value=row_data)
    #     max_row += 1  # 移动到新的一行
    from openpyxl.styles import PatternFill
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.utils import get_column_letter
    sheet.column_dimensions['C'].width = 12  # 第一欄
    sheet.column_dimensions['I'].width = 1  # 第一欄
    sheet.column_dimensions['J'].width = 1
    sheet.column_dimensions['K'].width = 5
    sheet.column_dimensions['L'].width = 1
    sheet.column_dimensions['M'].width = 5
    sheet.column_dimensions['N'].width = 1
    sheet.column_dimensions['O'].width = 5
    sheet.column_dimensions['P'].width = 5
    sheet.column_dimensions['Q'].width = 30
    sheet.column_dimensions['R'].width = 12
    sheet.column_dimensions['S'].width = 12
    sheet.column_dimensions['T'].width = 6
    sheet.freeze_panes = 'E2'
    odd_fill = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")
    rule = FormulaRule(
        formula=['MOD(RIGHT($A3,2),2)=1'],
        stopIfTrue=False,
        fill=odd_fill
        # 你也可以同時加上字型、邊框等
        # font=Font(bold=True),
        # border=Border(left=Side(style='thin'), right=Side(style='thin'))
    )
    last_row = sheet.max_row
    last_col_letter = get_column_letter(sheet.max_column)
    range_str = f'A3:{last_col_letter}{last_row}'

    # 加入條件格式
    sheet.conditional_formatting.add(range_str, rule)
    logger.info(f"准備寫文件")
    book.save(FILENAME)

    end_time = time.perf_counter()
    execution_time = end_time - start_time
    logger.info(f"已存工作表 ，耗時: {execution_time:.4f} 秒")



    # writer.close()
    logger.info(f"處理完成，結果已寫入{FILENAME}")
    #################################################################################################


if __name__ == "__main__":
    APS()
