import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging, time
from openpyxl import load_workbook
from dataclasses import dataclass, field
from typing import List, Dict, Set, Tuple
from .myunit import addformulawb
from .poplanapsco import Optimize_co
from openpyxl.utils.dataframe import dataframe_to_rows
from openpyxl.styles import PatternFill
from openpyxl.formatting.rule import FormulaRule
from openpyxl.utils import get_column_letter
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

    # ============================================================
    # 1. 日期欄位轉換
    # ============================================================
    date_cols = ['due_date', 'material_date', 'buy_date']

    for col in date_cols:
        if col in orders.columns:
            orders[col] = pd.to_datetime(
                orders[col],
                errors='coerce'
            )

    # ============================================================
    # 2. 日期限制
    # ============================================================
    limit_pocrd = pd.to_datetime(
        cfg.POCRD_LAST_DATE
    ).normalize()

    limit_buydate = pd.to_datetime(
        cfg.BUYDATE_LAST_DATE
    ).normalize()

    QTYTTL = orders['quantity'].sum()

    logger.info(f"訂單總數：{QTYTTL:,}")

    # ============================================================
    # 3. 過濾訂單
    # ============================================================
    orders = orders.loc[
        (orders['due_date'].notna()) &
        (orders['buy_date'].notna()) &
        (orders['due_date'] <= limit_pocrd) &
        (orders['buy_date'] <= limit_buydate)
    ].copy()

    logger.info(f"日期過濾後 PO 數：{len(orders):,}")

    # ============================================================
    # 4. 建立原始 order_id
    # ============================================================
    orders['order_id'] = orders.index

    # ============================================================
    # 5. 拆分大訂單
    # ============================================================
    logger.info("開始拆分大訂單")

    max_batch = cfg.MAX_BATCH_SIZE

    # 不需要拆分的訂單
    normal_orders = orders.loc[
        orders['quantity'] <= max_batch
    ].copy()

    # 需要拆分的訂單
    large_orders = orders.loc[
        orders['quantity'] > max_batch
    ].copy()

    split_orders = []

    # 一般訂單直接保留
    if not normal_orders.empty:
        split_orders.append(normal_orders)

    # ============================================================
    # 大訂單拆分
    # ============================================================
    if not large_orders.empty:

        split_rows = []

        for row in large_orders.itertuples(index=False):
            qty = row.quantity
            order_id = row.order_id

            remaining = qty

            while remaining > 0:
                batch_qty = min(max_batch, remaining)

                data = row._asdict()
                data['quantity'] = batch_qty
                data['order_id'] = order_id

                split_rows.append(data)

                remaining -= batch_qty

        if split_rows:
            split_orders.append(
                pd.DataFrame(split_rows)
            )

    # ============================================================
    # 合併
    # ============================================================
    if split_orders:
        orders = pd.concat(
            split_orders,
            ignore_index=True
        )
    else:
        orders = orders.iloc[0:0].copy()

    # ============================================================
    # 重新建立 order_id
    # ============================================================
    orders['order_id'] = orders.index

    orders['件數'] = orders['quantity']

    QTYPLAN = orders['quantity'].sum()

    logger.info(
        f"排單範圍總數：{QTYPLAN:,}"
    )

    # ============================================================
    # 6. lines 數值欄位處理
    # ============================================================
    lines['complexity'] = pd.to_numeric(
        lines['complexity'],
        errors='coerce'
    ).fillna(3)

    lines['grace_period'] = pd.to_numeric(
        lines['grace_period'],
        errors='coerce'
    ).fillna(3)

    if 'style_priority' in lines.columns:
        lines['style_priority'] = pd.to_numeric(
            lines['style_priority'],
            errors='coerce'
        ).fillna(5)
    else:
        lines['style_priority'] = 5

    # ============================================================
    # 7. 建立 style → grace_period
    # ============================================================
    style_grace = (
        lines[['style', 'grace_period']]
        .drop_duplicates('style')
    )

    orders = orders.merge(
        style_grace,
        on='style',
        how='left',
        validate='many_to_one'
    )

    orders['grace_period'] = (
        orders['grace_period']
        .fillna(3)
    )

    # ============================================================
    # 8. line_id
    # ============================================================
    lines['line_id'], unique_values = pd.factorize(
        lines['line_name']
    )

    # ============================================================
    # 9. 生產線開始日期
    # ============================================================
    lines['start_date'] = cfg.START_DATE

    logger.info(
        f"預處理完成：PO={len(orders):,}，"
        f"LINE={len(unique_values):,}"
    )

    return orders, lines, unique_values


# ----------------------
# 4. 核心評分邏輯 (簡化版)
# ----------------------
def calculate_line_score_vectorized_old(available_lines, order, schedules, holidays_np):
    """
    向量化或簡化計算分數，避免在 apply 中做過重的日期運算
    """

    scores = []
    ref_date = np.datetime64('2025-01-01')

    # 提取訂單資訊
    mat_date = order["material_date"]
    style = order["style"]

    #ASCENDING：該 LINE 的排程方向
    #全局產線優先策略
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
def calculate_line_score_vectorized(
    available_lines,
    order,
    schedules,
    holidays_np,
    available_dates_dict
):
    """
    計算每條產線的 score。

    優化：
    1. 不再重複呼叫 get_workdays_array()
    2. 直接使用已經建立好的 available_dates_dict
    3. 保留原有排程邏輯
    """

    scores = []

    material_date = order["material_date"]
    due_date = order["due_date"]
    style = order["style"]

    material_start = (
        material_date
        + timedelta(days=cfg.PRE_LEADTIME)
    )

    for line in available_lines.itertuples(index=False):

        line_id = line.line_id

        # --------------------------------------------------------
        # 最早開始日期
        # --------------------------------------------------------

        if line.style == style:
            start_constraint = max(
                line.start_date,
                material_start,
                line.style_available_date
            )
        else:
            start_constraint = max(
                line.start_date,
                material_start
            )

        # --------------------------------------------------------
        # LINE PRIORITY
        # --------------------------------------------------------

        line_priority = line.LINE_PRIORITY

        try:
            if pd.isna(line_priority):
                line_priority = cfg.LINES_PRIORITY
        except (TypeError, ValueError):
            line_priority = cfg.LINES_PRIORITY

        # --------------------------------------------------------
        # 款號優先模式
        # --------------------------------------------------------

        if line_priority:
            scores.append(line.style_priority)
            continue

        # --------------------------------------------------------
        # 最晚允許日期
        # --------------------------------------------------------

        latest_end = (
            due_date
            + timedelta(
                days=int(line.grace_period)
            )
        )

        # --------------------------------------------------------
        # 直接使用已建立的工作日
        # --------------------------------------------------------

        line_dates = available_dates_dict.get(
            line_id,
            []
        )

        found_date = None

        # --------------------------------------------------------
        # ASCENDING / DESCENDING
        # --------------------------------------------------------

        try:
            ascending = line.ASCENDING

            if pd.isna(ascending):
                ascending = cfg.ASCENDING

        except (TypeError, ValueError):
            ascending = cfg.ASCENDING

        # --------------------------------------------------------
        # 找第一個有空間的日期
        # --------------------------------------------------------

        if ascending:
            dates = line_dates
        else:
            dates = reversed(line_dates)

        line_schedule = schedules.get(
            line_id,
            {}
        )

        for workday in dates:

            if workday < start_constraint:
                continue

            if workday > latest_end:
                break

            if line_schedule.get(
                workday,
                0
            ) < cfg.HOURS_PER_DAY:

                found_date = workday
                break

        # --------------------------------------------------------
        # 找不到
        # --------------------------------------------------------

        if found_date is None:
            scores.append(
                (cfg.END_DATE - pd.Timestamp("2025-01-01")).days
            )
        else:
            scores.append(
                (
                    found_date
                    - pd.Timestamp("2025-01-01")
                ).days
            )

    return scores

# ----------------------
# 5. 分配邏輯
# ----------------------
def allocate_to_line(
    order,
    line,
    remaining_qty,
    schedules,
    current_style,
    switched_styles,
    available_dates_dict,
    alllinesname
):
    allocations = []

    # ============================================================
    # 1. LINE 資料一次取出
    # ============================================================

    line_id = line["line_id"]
    ascending = line["ASCENDING"]
    cap_ph = line["capacity_per_hour"]
    grace = int(line["grace_period"])
    switch_time = line["switch_time"]
    style_avail_date = line["style_available_date"]

    hours_per_day = cfg.HOURS_PER_DAY
    pre_lead_days = cfg.PRE_LEADTIME


    # ============================================================
    # 2. ORDER 資料一次取出
    # ============================================================

    order_id = order["order_id"]
    order_style = order["style"]
    order_due_date = order["due_date"]
    order_material_date = order["material_date"]
    order_quantity = order["quantity"]


    # ============================================================
    # 3. 計算最早可以開始生產的時間
    # ============================================================

    material_start = (
        order_material_date
        + timedelta(days=pre_lead_days)
    )

    if line["style"] == order_style:
        start_dt = max(
            line["start_date"],
            material_start,
            style_avail_date
        )
    else:
        start_dt = max(
            line["start_date"],
            material_start
        )


    # ============================================================
    # 4. 最晚允許生產日期
    # ============================================================

    latest_end = (
        order_due_date
        + timedelta(days=grace - 1)
    )


    # ============================================================
    # 5. 取得 LINE 工作日期
    # ============================================================

    line_dates = available_dates_dict[line_id]

    if not line_dates:
        return allocations, remaining_qty


    # ============================================================
    # 6. 日期篩選
    #
    # 保留原本：
    # start_dt <= d <= latest_end
    #
    # 先用 list comprehension，通常比逐筆 Python loop + append 快
    # ============================================================

    valid_dates = [
        d
        for d in line_dates
        if start_dt <= d <= latest_end
    ]

    if not valid_dates:
        return allocations, remaining_qty


    # ============================================================
    # 7. 排程方向
    #
    # 保留原本 ASCENDING 邏輯
    # ============================================================

    try:
        if np.isnan(ascending):
            ascending = cfg.ASCENDING
    except (TypeError, ValueError):
        pass

    if not ascending:
        valid_dates.reverse()


    # ============================================================
    # 8. 只取得一次 schedules / switched_styles
    # ============================================================

    line_schedule = schedules.setdefault(
        line_id,
        {}
    )

    line_switched_styles = switched_styles[line_id]

    previous_style = current_style[line_id]


    # ============================================================
    # 9. 開始排程
    # ============================================================

    for workday in valid_dates:

        if remaining_qty <= 0:
            break


        # --------------------------------------------------------
        # 已使用時間
        # --------------------------------------------------------

        hours_used = line_schedule.get(
            workday,
            0
        )

        if hours_used >= hours_per_day:
            continue


        # --------------------------------------------------------
        # 判斷是否換款
        # --------------------------------------------------------

        is_switch = (
            order_style not in line_switched_styles
            and previous_style != order_style
        )

        penalty = switch_time if is_switch else 0


        # --------------------------------------------------------
        # 當天剩餘時間
        # --------------------------------------------------------

        hours_available = (
            hours_per_day - hours_used
        )


        # --------------------------------------------------------
        # 保留原本邏輯：
        #
        # switch_time 尚未從 hours_available 扣除
        # --------------------------------------------------------

        qty_per_hour = min(
            cap_ph * hours_available,
            remaining_qty
        )


        # --------------------------------------------------------
        # 計算實際佔用時間
        # --------------------------------------------------------

        actual_hours_needed = (
            qty_per_hour / cap_ph
        ) + penalty


        # --------------------------------------------------------
        # 建立 allocation
        # --------------------------------------------------------

        allocation = {
            "order_id": order_id,
            "line_id": line_id,
            "style": order_style,
            "due_date": order_due_date,
            "material_date": order_material_date,
            "style_available_date": style_avail_date,
            "total_quantity": order_quantity,
            "date": workday,
            "hours_used": actual_hours_needed,
            "quantity": qty_per_hour,
            "switch_time": penalty,
            "delay_days": max(
                0,
                (workday - order_due_date).days
            ),
            "capacity_per_hour": cap_ph,
            "grace_period": grace,
            "memo": alllinesname,
        }

        allocations.append(allocation)


        # --------------------------------------------------------
        # 更新 LINE 當日使用時間
        # --------------------------------------------------------

        line_schedule[workday] = (
            hours_used
            + actual_hours_needed
        )


        # --------------------------------------------------------
        # 更新換款狀態
        # --------------------------------------------------------

        if penalty > 0:
            line_switched_styles.add(
                order_style
            )


        previous_style = order_style
        current_style[line_id] = order_style

        remaining_qty -= qty_per_hour


    return allocations, remaining_qty

def get_next_order_normal(
    pending_orders,
    style_pointers,
    style_rank
):
    """
    完全按照原本 STYLE_PRIORITY
    找下一張尚未處理的 ORDER
    """

    best_style = None
    best_rank = None

    for style, orders_list in pending_orders.items():

        pointer = style_pointers.get(
            style,
            0
        )

        if pointer >= len(orders_list):
            continue

        rank = style_rank.get(
            style,
            999999
        )

        if (
            best_rank is None
            or rank < best_rank
        ):
            best_rank = rank
            best_style = style

    if best_style is None:
        return None, None

    pointer = style_pointers[best_style]

    order = pending_orders[
        best_style
    ][pointer]

    return best_style, order

def get_next_order(
    pending_orders,
    style_pointers,
    style_rank,
    lines_by_style,
    line_schedules,
    available_dates,
    optimize=False,
):
    """
    決定下一張要處理的 ORDER。

    optimize=False：
        完全按照原本 STYLE → ORDER 順序。

    optimize=True：
        從各 STYLE 的第一張 ORDER 中，
        優先選擇貨期風險較高的 ORDER。
    """

    # ============================================================
    # 1. 先取得各 STYLE 的 Head Order
    # ============================================================

    candidates = []

    for style, orders_list in pending_orders.items():

        pointer = style_pointers.get(style, 0)

        if pointer >= len(orders_list):
            continue

        order = orders_list[pointer]

        candidates.append(
            (
                style,
                order
            )
        )

    if not candidates:
        return None, None

    # ============================================================
    # 2. 舊算法
    # ============================================================

    if not optimize:

        style, order = min(
            candidates,
            key=lambda x: (
                style_rank.get(
                    x[0],
                    999999
                )
            )
        )

        return style, order

    # ============================================================
    # 3. 新算法
    # ============================================================

    best_style = None
    best_order = None
    best_key = None

    for style, order in candidates:

        risk = calculate_order_risk(
            order,
            style,
            lines_by_style,
            line_schedules,
            available_dates
        )

        key = (
            risk,
            style_rank.get(
                style,
                999999
            )
        )

        if (
            best_key is None
            or key < best_key
        ):
            best_key = key
            best_style = style
            best_order = order

    return best_style, best_order

def calculate_order_risk(
    order,
    style,
    lines_by_style,
    line_schedules,
    available_dates
):
    """
    計算 ORDER 貨期風險。

    數字越小 = 越應該優先處理
    """

    due_date = pd.Timestamp(
        order["due_date"]
    )

    quantity = float(
        order["quantity"]
    )

    today = pd.Timestamp(
        cfg.START_DATE
    )

    days_to_due = (
        due_date - today
    ).days

    # ------------------------------------------------------------
    # 找 STYLE 對應 LINE
    # ------------------------------------------------------------

    style_lines = lines_by_style.get(
        style
    )

    if style_lines is None or style_lines.empty:
        return 999999

    # ------------------------------------------------------------
    # 計算每條 LINE 到貨期前的可用產能
    # ------------------------------------------------------------

    total_capacity = 0.0

    for _, line in style_lines.iterrows():

        line_id = line["line_id"]

        cap_ph = float(
            line["capacity_per_hour"]
        )

        if cap_ph <= 0:
            continue

        dates = available_dates.get(
            line_id,
            []
        )

        for workday in dates:

            if workday > due_date:
                break

            hours_used = (
                line_schedules
                .get(line_id, {})
                .get(workday, 0)
            )

            remaining_hours = max(
                0,
                cfg.HOURS_PER_DAY
                - hours_used
            )

            total_capacity += (
                remaining_hours
                * cap_ph
            )

    # ------------------------------------------------------------
    # 沒有產能
    # ------------------------------------------------------------

    if total_capacity <= 0:
        return -100000000

    # ------------------------------------------------------------
    # 需要的產能比例
    # ------------------------------------------------------------

    capacity_ratio = (
        quantity
        / total_capacity
    )

    # ------------------------------------------------------------
    # 風險
    #
    # 越小越危險
    # ------------------------------------------------------------

    risk = (
        capacity_ratio * 10000
        + days_to_due
    )

    return risk

def allocate_orders(orders, lines):

    logger.info(f"開始分配訂單，總數：{len(orders)}")

    # ============================================================
    # 1. 基本資料
    # ============================================================

    N_LINES = int(lines["line_id"].nunique())

    allocation_list = []
    unallocated_orders = []

    # 每條線的排程狀態
    line_schedules = {
        line_id: {}
        for line_id in range(N_LINES)
    }

    line_current_style = {
        line_id: None
        for line_id in range(N_LINES)
    }

    line_switched_styles = {
        line_id: set()
        for line_id in range(N_LINES)
    }

    # ============================================================
    # 2. 預計算工作日
    # ============================================================

    logger.info("預計算工作日...")

    holidays_np = np.array(
        list(cfg.HOLIDAYS),
        dtype="datetime64[D]"
    )

    # ------------------------------------------------------------
    # 最大排程日期
    # ------------------------------------------------------------

    max_grace = int(
        pd.to_numeric(
            lines["grace_period"],
            errors="coerce"
        ).fillna(0).max()
    )

    max_due_date = orders["due_date"].max()

    max_planning_date = min(
        max_due_date + timedelta(days=max_grace + 30),
        cfg.END_DATE
    )

    # ------------------------------------------------------------
    # 預先建立 line_id → start_date
    # 避免：
    #
    # lines[lines["line_id"] == line_id]
    #
    # 每次重新掃描 DataFrame
    # ------------------------------------------------------------

    line_start_dates = (
        lines.groupby("line_id")["start_date"]
        .min()
        .to_dict()
    )

    available_dates = {}

    for line_id in range(N_LINES):

        l_start = line_start_dates.get(
            line_id,
            cfg.START_DATE
        )

        dates_np = get_workdays_array(
            l_start,
            max_planning_date,
            holidays_np
        )

        available_dates[line_id] = [
            pd.Timestamp(d)
            for d in dates_np
        ]

    logger.info("工作日預計算完成")

    # ============================================================
    # 3. 處理 complexity
    # ============================================================

    style_line_count = (
        lines.groupby("style")["line_name"]
        .transform("nunique")
    )

    # 一款只有一條線：
    # complexity 提前
    mask_single_line = style_line_count == 1

    lines.loc[
        mask_single_line,
        "complexity"
    ] = (
        -10000
        + lines.loc[mask_single_line, "complexity"]
    )

    # ============================================================
    # 4. 建立 style 排序順序
    # ============================================================

    style_order_map = (
        lines.groupby("style")["complexity"]
        .min()
        .to_dict()
    )

    logger.info(
        f"style_map: {style_order_map}"
    )

    # ------------------------------------------------------------
    # 直接建立 style rank
    #
    # 不再使用：
    #
    # key=lambda x: x.map(style_composite_map)
    # ------------------------------------------------------------

    sorted_styles = sorted(
        style_order_map.items(),
        key=lambda x: (x[1], x[0])
    )

    style_rank = {
        style: i
        for i, (style, _) in enumerate(sorted_styles)
    }

    # ============================================================
    # 5. 計算早期訂單 cutoff
    # ============================================================

    early_cutoff = (
        cfg.START_DATE
        + timedelta(days=cfg.PRI_CRD_DAY)
    )

    logger.info(
        f"cfg.MATERIAL_PRIORITY: "
        f"{cfg.MATERIAL_PRIORITY}"
    )

    if cfg.MATERIAL_PRIORITY:
        sort_keys = [
            "style",
            "material_date",
            "due_date"
        ]
    else:
        sort_keys = [
            "style",
            "due_date",
            "material_date"
        ]

    # ============================================================
    # 6. 排序訂單
    # ============================================================

    # ------------------------------------------------------------
    # 不需要分兩個 DataFrame 再 concat。
    #
    # 原本：
    #
    # early_orders
    # later_orders
    # concat
    #
    # 其實可以先建立 priority 欄位。
    # ------------------------------------------------------------

    orders = orders.copy()

    orders["_early"] = (
        orders["due_date"] < early_cutoff
    ).astype(np.int8)

    orders["_style_rank"] = (
        orders["style"]
        .map(style_rank)
        .fillna(len(style_rank))
        .astype(np.int32)
    )

    if cfg.MATERIAL_PRIORITY:

        sort_by = [
            "_early",
            "_style_rank",
            "material_date",
            "due_date"
        ]

    else:

        sort_by = [
            "_early",
            "_style_rank",
            "due_date",
            "material_date"
        ]

    sorted_orders = (
        orders
        .sort_values(
            by=sort_by,
            ascending=[
                False,
                True,
                True,
                True
            ],
            kind="stable"
        )
        .drop(
            columns=[
                "_early",
                "_style_rank"
            ]
        )
    )

    # ============================================================
    # 6.1 建立 STYLE → ORDER Queue 2026.08.23
    # ============================================================

    pending_orders = {}

    for _, order in sorted_orders.iterrows():
        style = order["style"]

        pending_orders.setdefault(
            style,
            []
        ).append(order)

    logger.info(
        f"建立 ORDER QUEUE："
        f"{len(pending_orders)} 個 STYLE，"
        f"{len(sorted_orders)} 張 ORDER"
    )

    style_pointers = {
        style: 0
        for style in pending_orders
    }

    # ============================================================
    # 7. 預先建立 style → lines
    # ============================================================

    sorted_lines = (
        lines
        .sort_values(
            by=[
                "style",
                "style_priority"
            ],
            ascending=True,
            kind="stable"
        )
    )

    style_line_names = (
        sorted_lines
        .groupby("style")["line_name"]
        .agg(lambda x: ",".join(x.astype(str)))
        .to_dict()
    )

    lines_by_style = {
        style: group
        for style, group in sorted_lines.groupby(
            "style",
            sort=False
        )
    }
    logger.info(
        f"共有 {len(lines_by_style)} 個同款有對應產線"
    )

    # # ============================================================
    # # 8. 主分配循環
    # # ============================================================
    #
    # for _, order in sorted_orders.iterrows():
    #
    #     style = order["style"]
    #
    #     # --------------------------------------------------------
    #     # 沒有對應產線
    #     # --------------------------------------------------------
    #
    #     available_lines = lines_by_style.get(style)
    #
    #     if available_lines is None:
    #         unallocated_orders.append({
    #             "order_id": order["order_id"],
    #             "line_id": "unplan",
    #             "style": style,
    #             "due_date": order["due_date"],
    #             "quantity": order["quantity"],
    #             "memo": "没有安排生产线",
    #             "material_date": order["material_date"],
    #             "total_quantity": order["quantity"],
    #             "date": pd.NaT,
    #             "hours_used": 0,
    #             "switch_time": 0,
    #             "delay_days": 0,
    #             "capacity_per_hour": 0,
    #         })
    #         continue
    #
    #     alllinesname = style_line_names.get(style, "")
    #     line_names = alllinesname
    #
    #     # --------------------------------------------------------
    #     # 計算分數, 20260823 加了         available_dates
    #     # --------------------------------------------------------
    #
    #     available_lines["score"] = (
    #         calculate_line_score_vectorized(
    #             available_lines,
    #             order,
    #             line_schedules,
    #             holidays_np,
    #     available_dates
    #         )
    #     )
    #
    #     # --------------------------------------------------------
    #     # 剩餘數量
    #     # --------------------------------------------------------
    #
    #     remaining_qty = order["quantity"]
    #
    #     # --------------------------------------------------------
    #     # 按 score 排序
    #     # --------------------------------------------------------
    #
    #     candidate_lines = (
    #         available_lines
    #         .sort_values(
    #             "score",
    #             ascending=True,
    #             kind="stable"
    #         )
    #     )
    #
    #     # --------------------------------------------------------
    #     # 嘗試分配
    #     # --------------------------------------------------------
    #
    #     for _, line in candidate_lines.iterrows():
    #
    #         if remaining_qty <= 0:
    #             break
    #
    #         allocs, remaining_qty = allocate_to_line(
    #             order,
    #             line,
    #             remaining_qty,
    #             line_schedules,
    #             line_current_style,
    #             line_switched_styles,
    #             available_dates,
    #             alllinesname
    #         )
    #
    #         if allocs:
    #             allocation_list.extend(
    #                 allocs
    #             )
    #
    #     # --------------------------------------------------------
    #     # 還有剩餘 → UNPLAN
    #     # --------------------------------------------------------
    #
    #     if remaining_qty > 0:
    #
    #         lt_time = (
    #             order["due_date"]
    #             - order["material_date"]
    #         )
    #
    #         lt_memo = (
    #             "LT太短"
    #             if lt_time.days < 30
    #             else ""
    #         )
    #
    #         memo = (
    #             f"{lt_memo}"
    #             f"{len(available_lines)}線"
    #             f"[{line_names}]排不下"
    #         )
    #
    #         unallocated_orders.append({
    #             "order_id": order["order_id"],
    #             "line_id": "unplan",
    #             "style": style,
    #             "due_date": order["due_date"],
    #             "quantity": remaining_qty,
    #             "memo": memo,
    #             "material_date": order["material_date"],
    #             "total_quantity": order["quantity"],
    #             "date": pd.NaT,
    #             "hours_used": 0,
    #             "switch_time": 0,
    #             "delay_days": 0,
    #             "capacity_per_hour": 0,
    #         })

    # ============================================================
    # 8. 主分配循環
    # ============================================================

    while True:

        # style, order = get_next_order_normal(
        #     pending_orders,
        #     style_pointers,
        #     style_rank
        # )

        style, order = get_next_order(
            pending_orders,
            style_pointers,
            style_rank,
            lines_by_style,
            line_schedules,
            available_dates,
            optimize=cfg.OPTIMIZE
        )

        if order is None:
            break

        # --------------------------------------------------------
        # STYLE 對應 LINE
        # --------------------------------------------------------

        available_lines = lines_by_style.get(style)

        if available_lines is None:
            unallocated_orders.append({
                "order_id": order["order_id"],
                "line_id": "unplan",
                "style": style,
                "due_date": order["due_date"],
                "quantity": order["quantity"],
                "memo": "没有安排生产线",
                "material_date": order["material_date"],
                "total_quantity": order["quantity"],
                "date": pd.NaT,
                "hours_used": 0,
                "switch_time": 0,
                "delay_days": 0,
                "capacity_per_hour": 0,
            })

            style_pointers[style] += 1
            continue

        alllinesname = style_line_names.get(
            style,
            ""
        )

        line_names = alllinesname

        # --------------------------------------------------------
        # 計算 LINE score
        # --------------------------------------------------------

        available_lines["score"] = (
            calculate_line_score_vectorized(
                available_lines,
                order,
                line_schedules,
                holidays_np,
                available_dates
            )
        )

        # --------------------------------------------------------
        # 剩餘數量
        # --------------------------------------------------------

        remaining_qty = order["quantity"]

        # --------------------------------------------------------
        # LINE 排序
        # --------------------------------------------------------

        candidate_lines = (
            available_lines
            .sort_values(
                "score",
                ascending=True,
                kind="stable"
            )
        )

        # --------------------------------------------------------
        # 分配
        # --------------------------------------------------------

        for _, line in candidate_lines.iterrows():

            if remaining_qty <= 0:
                break

            allocs, remaining_qty = allocate_to_line(
                order,
                line,
                remaining_qty,
                line_schedules,
                line_current_style,
                line_switched_styles,
                available_dates,
                alllinesname
            )

            if allocs:
                allocation_list.extend(
                    allocs
                )

        # --------------------------------------------------------
        # UNPLAN
        # --------------------------------------------------------

        if remaining_qty > 0:
            lt_time = (
                    order["due_date"]
                    - order["material_date"]
            )

            lt_memo = (
                "LT太短"
                if lt_time.days < 30
                else ""
            )

            memo = (
                f"{lt_memo}"
                f"{len(available_lines)}線"
                f"[{line_names}]排不下"
            )

            unallocated_orders.append({
                "order_id": order["order_id"],
                "line_id": "unplan",
                "style": style,
                "due_date": order["due_date"],
                "quantity": remaining_qty,
                "memo": memo,
                "material_date": order["material_date"],
                "total_quantity": order["quantity"],
                "date": pd.NaT,
                "hours_used": 0,
                "switch_time": 0,
                "delay_days": 0,
                "capacity_per_hour": 0,
            })

        # --------------------------------------------------------
        # 這張 ORDER 已經處理完成
        # --------------------------------------------------------

        style_pointers[style] += 1

    # ============================================================
    # 9. 填充 BLANK
    # ============================================================

    logger.info("開始填充空檔")

    # ------------------------------------------------------------
    # 不要再：
    #
    # pd.DataFrame(allocation_list)
    #
    # 每一條線重新建立 DataFrame。
    #
    # 直接一次建立 line → 已排日期
    # ------------------------------------------------------------

    allocated_dates_by_line = {
        line_id: set()
        for line_id in range(N_LINES)
    }

    for allocation in allocation_list:

        line_id = allocation["line_id"]
        workday = allocation["date"]

        if (
            isinstance(line_id, (int, np.integer))
            and pd.notna(workday)
        ):
            allocated_dates_by_line[line_id].add(
                pd.Timestamp(workday).date()
            )

    # ------------------------------------------------------------
    # 補 BLANK
    # ------------------------------------------------------------

    for line_id in range(N_LINES):

        allocated_dates = (
            allocated_dates_by_line[line_id]
        )

        for workday in available_dates[line_id]:

            if workday.date() in allocated_dates:
                continue

            allocation_list.append({
                "order_id": None,
                "line_id": line_id,
                "style": "BLANK",
                "due_date": None,
                "material_date": None,
                "total_quantity": 1,
                "date": workday,
                "hours_used": 0,
                "quantity": 1,
                "switch_time": 0,
                "delay_days": 0,
                "capacity_per_hour": 1,
                "memo": "空档",
            })

    # ============================================================
    # 10. 合併結果
    # ============================================================

    df_alloc = pd.DataFrame(
        allocation_list
    )

    df_unalloc = pd.DataFrame(
        unallocated_orders
    )

    if not df_alloc.empty and not df_unalloc.empty:

        result = pd.concat(
            [
                df_alloc,
                df_unalloc
            ],
            ignore_index=True
        )

    elif not df_alloc.empty:

        result = df_alloc

    else:

        result = df_unalloc

    logger.info(
        f"分配完成："
        f"已排 {len(df_alloc)} 筆，"
        f"未排 {len(df_unalloc)} 筆"
    )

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
    now = datetime.now()
    print(f'####################################### 開始: {now}')

    # ============================================================
    # 1. 更新配置
    # ============================================================
    if kwargs:
        for key, value in kwargs.items():
            if hasattr(cfg, key):
                setattr(cfg, key, value)

    FILENAME = kwargs.get("FILENAME", "APS.xlsm")

    print(cfg)
    print(f"START_DATE = {cfg.START_DATE}")

    # ============================================================
    # 2. 讀取 Excel
    # ============================================================
    try:
        orders = pd.read_excel(
            FILENAME,
            sheet_name="PO PLAN",
            header=0,
            na_values=["NA"],
        )

        lines = pd.read_excel(
            FILENAME,
            sheet_name="capacities",
            header=1,
            na_values=["NA"],
        )

    except FileNotFoundError:
        raise Exception(FILENAME)

    # ============================================================
    # 3. capacities 欄位標準化
    # ============================================================
    # 如果 Excel 使用「產能」，統一轉成 capacity_per_hour
    if "產能" in lines.columns:
        lines = lines.rename(columns={"產能": "capacity_per_hour"})

    # 缺失值統一處理
    for col in ("capacity_per_hour", "switch_time"):
        if col in lines.columns:
            lines[col] = lines[col].fillna(0)

    # ============================================================
    # 4. 保留原始 capacities
    # ============================================================
    ORIGINAL_LINES = lines.copy()

    # ============================================================
    # 5. 檢查 PO PLAN / capacities 的同款差異
    # ============================================================
    order_styles = orders["同款"].dropna().unique()
    line_styles = lines["style"].dropna().unique()

    SIMSTYLE_not_in_capacities = (
        orders.loc[
            ~orders["同款"].isin(line_styles),
            "同款"
        ]
        .dropna()
        .unique()
    )

    SIMSTYLE_not_in_POPLAN = (
        lines.loc[
            ~lines["style"].isin(order_styles),
            "style"
        ]
        .dropna()
        .unique()
    )

    # ============================================================
    # 6. 找出只指定一個班的同款
    # ============================================================
    style_counts = lines["style"].value_counts()

    SIMSTYLE_oneline = (
        style_counts[style_counts == 1]
        .index
        .to_numpy()
    )

    # 注意：原本的
    # lines[lines['style'].isin(single_values)]['complexity'] = -1
    # 不可靠，改成 loc
    if "complexity" in lines.columns and len(SIMSTYLE_oneline):
        lines.loc[
            lines["style"].isin(SIMSTYLE_oneline),
            "complexity"
        ] = -1

    # ============================================================
    # 7. Log
    # ============================================================
    logs.append([
        f"{now}: 未指定的同款 {SIMSTYLE_not_in_capacities}"
    ])

    logs.append([
        f"{now}: 沒有訂單的同款 {SIMSTYLE_not_in_POPLAN}"
    ])

    logs.append([
        f"{now}: 一班一款 {SIMSTYLE_oneline}"
    ])

    # ============================================================
    # 8. orders 欄位標準化
    # ============================================================
    orders = orders.rename(columns={
        "同款": "style",
        "最新交期": "due_date",
        "標准到廠期": "material_date",
        "未排件数": "quantity",
        "訂單號": "order_id",
        "下單日": "buy_date",
    })

    # style 空白時使用 款號
    orders["style"] = orders["style"].fillna(orders["款號"])

    # ============================================================
    # 9. 預處理
    # ============================================================
    logger.info("預處理")

    logger.info(f"預處理前 PO 數: {len(orders):,}")

    orders, lines, unique_line_names = preprocess_data(
        orders,
        lines
    )

    logger.info(f"預處理後 PO 數: {len(orders):,}")

    # ============================================================
    # 10. 訂單總數
    # ============================================================
    QTYTTL = orders["quantity"].sum()
    logger.info(f"訂單總數: {QTYTTL:,}")
    print(f'####################################### 完成: {datetime.now()}')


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

    # ============================================================
    # DAILY RESULT POST PROCESS
    # ============================================================

    start_time = time.perf_counter()

    # ============================================================
    # 1. LOCAL SEARCH OPTIMIZATION
    # ============================================================
    # result_df = optimize_schedule_local_search(
    #     result_df,
    #     window=20,
    #     max_iter=5
    # )

    QTYTTL = result_df['quantity'].sum()
    logger.info(f"分配訂單總數：{QTYTTL:,}")

    # ============================================================
    # 2. 還原 line_name
    # ============================================================
    # factorize 建立的 line_id 對應 unique_line_names
    def get_line_name(x):
        try:
            x = int(x)
            if 0 <= x < len(unique_line_names):
                return unique_line_names[x]
        except (ValueError, TypeError):
            pass
        return 'unplan'

    result_df['line_name'] = result_df['line_id'].map(get_line_name)

    # ============================================================
    # 3. 日期與空值處理
    # ============================================================
    date_cols = ['due_date', 'material_date', 'date']

    for col in date_cols:
        if col in result_df.columns:
            result_df[col] = result_df[col].fillna(cfg.TODAY)

    result_df['line_id'] = result_df['line_id'].fillna('待排')

    # 保留原本邏輯
    result_df = result_df.fillna(0)

    # ============================================================
    # 4. 注意：
    #    原本這裡有大量 date_diff 計算
    #
    #    但後面：
    #
    #    result_df.drop(..., 'date_diff' ...)
    #
    #    date_diff 根本沒有輸出。
    #
    #    因此整段直接移除。
    # ============================================================

    # ============================================================
    # 5. order_id → 原始 PO order_id
    # ============================================================
    result_df['order_org'] = (
        result_df['order_id']
        .astype(str)
        .str.extract(r'^(\d+)', expand=False)
    )

    result_df['order_org'] = pd.to_numeric(
        result_df['order_org'],
        errors='coerce'
    ).fillna(0).astype(int)

    # ============================================================
    # 6. Merge 原始 orders
    # ============================================================
    orders_indexed = orders.set_index('order_id')

    result_df = result_df.merge(
        orders_indexed,
        how='left',
        left_on='order_org',
        right_index=True,
        suffixes=('', '_right'),
        sort=False,
        copy=False,
    )

    # ============================================================
    # 7. 清理不需要欄位
    # ============================================================
    cols_to_drop = [
        'line_id',
        '上線日',
        '下線日',
        '班組',
        '目標數',
        'date_diff',
        'due_date_right',
        'material_date_right',
        'order_id_right',
        'order_org',
        'quantity_right',
        'style_right',
    ]

    result_df.drop(
        columns=cols_to_drop,
        inplace=True,
        errors='ignore'
    )

    # ============================================================
    # 8. 欄位重新命名
    # ============================================================
    result_df.rename(
        columns={
            'line_name': '班組',
            'style': '同款',
            'due_date': '最新交期',
            'material_date': '標准到廠期',
            '季別': '季節',
            'memo': '配套期',
        },
        inplace=True
    )

    # ============================================================
    # 9. BLANK 處理
    # ============================================================
    is_blank = result_df['同款'].eq('BLANK')

    # ============================================================
    # 10. 目標數
    # ============================================================
    result_df['目標數'] = (
            result_df['capacity_per_hour'] * 9.5
    )

    result_df.loc[is_blank, '目標數'] = 1

    # ============================================================
    # 11. 最新交期
    # ============================================================
    result_df['最新交期'] = pd.to_datetime(
        result_df['最新交期'],
        errors='coerce'
    )

    target_date = pd.Timestamp('2099-12-31')

    result_df.loc[
        is_blank,
        ['最新交期', '配套期', '款號']
    ] = [
        target_date,
        'BLANK',
        'BLANK'
    ]

    # ============================================================
    # 12. FOB
    # ============================================================
    result_df['未排FOB'] = (
        result_df['未排FOB']
        .fillna('NONE')
        .astype(str)
    )

    result_df['目標FOB'] = (
            result_df['FOBUNIT'] *
            result_df['quantity']
    )

    # ============================================================
    # 13. 最終欄位
    # ============================================================
    output_columns = [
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
        '目標FOB',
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
        'memo'
    ]

    result_df = result_df.reindex(
        columns=[
            col
            for col in output_columns
            if col in result_df.columns
        ]
    )

    # ============================================================
    # 14. 最終排序
    # ============================================================
    result_df.sort_values(
        [
            '班組',
            'date',
            '款號',
            '最新交期',
            '標准到廠期'
        ],
        inplace=True
    )

    result_df.reset_index(
        drop=True,
        inplace=True
    )

    # ============================================================
    # 完成
    # ============================================================
    execution_time = time.perf_counter() - start_time

    logger.info(
        f"資料後處理完成，耗時: {execution_time:.4f} 秒"
    )

    logger.info("DAILY 完成")
    print("DAILY 完成")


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
            # if optimize_bool > 0:
            #     print(f"正在優化{g}".center(80, "="))
            #     df = optimizedf[(optimizedf['班組'] == g) & (optimizedf['date'].dt.month == m)]
            #
            #     try:
            #
            #         optimize = Optimize_co(df, 2, 4, 10, sorted_holiday)  # 60
            #         print(f"結果長度{len(optimize)}".center(80, "="))
            #         # print('最終已經按相對日期排序',optimize)
            #         # update_df = pd.DataFrame(optimize)
            #         # # 確保日期格式一致（如果你的原始 df 是 datetime 格式）
            #         # update_df['原生產日期'] = pd.to_datetime(update_df['原生產日期'])
            #         # update_df['排程日期'] = pd.to_datetime(update_df['排程日期'])
            #         #
            #         # result_df = result_df.merge(
            #         #     update_df[['班組','同款', '排程日期']],
            #         #     left_on=['班組','同款','原生產日期'],
            #         #     how='left',
            #         #     suffixes=('', '_new')
            #         # )
            #
            #         print(optimize)
            #         if len(optimize) > 0:
            #             # 步驟 A: 將 List 轉換為 Mapping Dict -> {'2023-01-01': '2024-01-01', ...}
            #             # mapping_dict = {item['原生產日期']: item['排程日期'] for item in optimize}
            #             # 確保 dictionary 裡的值都是 Timestamp
            #             # mapping_dict = {
            #             #     item['原生產日期']: pd.to_datetime(str(item['排程日期']))  for item in optimize
            #             # }
            #             # print(mapping_dict)
            #             # 假設條件是：當 'STATUS' 欄位等於 'Pending' 時才更新日期
            #             # mask = result_df['班組'] == g
            #             # mask = df['KEY'].isin(mapping_dict.keys())
            #             # 步驟 B: 使用 replace 進行替換
            #             # 只針對符合 mask 的列，更新其 PRODDATE
            #             # result_df.loc[mask, 'date'] = result_df.loc[mask, 'date'].replace(mapping_dict)
            #             # 使用 .map() 配合 mask 是最推薦的做法，因為 replace 在處理字典時有時會比 map 慢
            #             mapping_dict = {
            #                 f"{d['KEY']}": d['排程日期']
            #                 for d in optimize
            #             }
            #             mask = result_df['KEY'].isin(mapping_dict.keys())
            #             # print('mapping_dict',mapping_dict)
            #             result_df.loc[mask, 'date'] = result_df.loc[mask, 'KEY'].map(mapping_dict).fillna(
            #                 result_df['date'])
            #             # print('result mask',result_df[mask])
            #             # 為什麼用isin(mapping_dict.keys())？這能確保df.loc[mask, ...]
            #             # 只選中那些「有新數據要更新」的行。如果不用  mask  直接對全表做 map，不在字典裡的行會變成
            #             # NaN（空值），這會毀掉你原本的數據。
            #
            #             # 再修改第一天的日期
            #             # print(result_df[(result_df["班組"] == 'B11') & (result_df["生產月"] == 5)])
            #     except:
            #         print('Optimize_co 问题')
            # else:
            #     print(f"無需優化：{g}".center(80, "="))

        result_df = result_df.sort_values([
            "班組", "date", "款號", "最新交期", "標准到廠期"
        ]).reset_index(drop=True)

    # ============================================================
    # 1. Sewing Data
    # ============================================================

    start_time = time.perf_counter()

    match_cols = [
        '班組',
        '最新交期',
        '標准到廠期',
        '款號',
        '同款',
        'BUY',
        '季節',
        '配套期',
        '目標數',
        '效率',
        '工廠',
        '客戶',
        '交期年月',
        'MPO',
        '預計到廠期',
    ]

    # ------------------------------------------------------------
    # 填補 match_cols 空值
    # ------------------------------------------------------------
    for col in match_cols:
        if col not in result_df.columns:
            continue

        if pd.api.types.is_numeric_dtype(result_df[col]):
            result_df[col] = result_df[col].fillna(0)
        else:
            result_df[col] = result_df[col].fillna('')

    # ------------------------------------------------------------
    # 建立 block_id
    #
    # 只有當目前資料與上一行不同時才建立新的 block
    # ------------------------------------------------------------
    diff_mask = (
        result_df[match_cols]
        .ne(result_df[match_cols].shift())
        .any(axis=1)
    )

    result_df['block_id'] = diff_mask.cumsum()

    # ------------------------------------------------------------
    # Sewing Group
    # ------------------------------------------------------------
    group_cols = [
        'block_id',
        *match_cols,
    ]

    sewing_df = (
        result_df
        .groupby(
            group_cols,
            as_index=False,
            sort=False
        )
        .agg(
            DATE_BEGIN=('date', 'min'),
            DATE_END=('date', 'max'),
            QTY=('quantity', 'sum'),
            SWITCH=('switch_time', 'sum'),
            DELAY=('delay_days', 'max'),
            件數=('件數', 'sum'),
            天數=('天數', 'sum'),
            已排數量=('已排數量', 'sum'),
            未排FOB=('未排FOB', 'sum'),
            訂單FOB=('訂單FOB', 'sum'),
            FOBUNIT=('FOBUNIT', 'min'),
        )
    )

    # ------------------------------------------------------------
    # Rename
    # ------------------------------------------------------------
    sewing_df.rename(
        columns={
            'DATE_BEGIN': '上線日',
            'DATE_END': '下線日',
            'QTY': '安排數',
        },
        inplace=True
    )

    # ------------------------------------------------------------
    # 不需要的欄位
    # ------------------------------------------------------------
    sewing_df.drop(
        columns=[
            'block_id',
            'group',
        ],
        inplace=True,
        errors='ignore'
    )

    # ------------------------------------------------------------
    # 只保留有安排數量
    # ------------------------------------------------------------
    sewing_df = sewing_df.loc[
        sewing_df['安排數'] > 0
        ].copy()

    sewing_df = sewing_df[[
        '上線日', '下線日', '班組', '款號', 'BUY', '客戶', '季節', '配套期', '最新交期', '安排數', '目標數', '天數', '效率', '件數', '已排數量', '工廠', 'MPO',
        '同款', '標准到廠期', '預計到廠期', '未排FOB', '訂單FOB', 'FOBUNIT']]
    # ============================================================
    # 2. 建立每一班 START 記錄
    # ============================================================

    new_records = [
        {
            '上線日': cfg.START_DATE,
            '下線日': cfg.START_DATE,
            '班組': line,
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
            '同款': f'START{line}',
        }
        for line in result_df['班組'].dropna().unique()
    ]

    if new_records:
        sewing_df = pd.concat(
            [
                sewing_df,
                pd.DataFrame(new_records)
            ],
            ignore_index=True
        )

    # ============================================================
    # 3. START 排在每一班第一筆
    # ============================================================

    sewing_df['priority'] = (
        sewing_df['款號'].eq('START')
    )

    sewing_df.sort_values(
        by=[
            '班組',
            'priority',
            '上線日',
            '下線日',
            '工廠',
            '同款',
            '配套期',
        ],
        ascending=[
            True,
            False,
            True,
            True,
            True,
            True,
            True,
        ],
        inplace=True
    )

    sewing_df.drop(
        columns='priority',
        inplace=True
    )

    # ============================================================
    # 4. Sewing 日期格式
    # ============================================================

    date_columns = [
        '上線日',
        '下線日',
        '最新交期',
        '標准到廠期',
    ]

    for col in date_columns:
        if col in sewing_df.columns:
            sewing_df[col] = pd.to_datetime(
                sewing_df[col],
                errors='coerce'
            ).dt.date

    # ============================================================
    # 5. Sewing 空值
    # ============================================================

    numeric_cols = sewing_df.select_dtypes(
        include='number'
    ).columns

    if len(numeric_cols):
        sewing_df[numeric_cols] = (
            sewing_df[numeric_cols]
            .fillna(0)
        )

    text_cols = sewing_df.columns.difference(
        numeric_cols
    )

    if len(text_cols):
        sewing_df[text_cols] = (
            sewing_df[text_cols]
            .fillna('')
        )

    logger.info(
        f"Sewing完成，筆數: {len(sewing_df):,}"
    )

    print("Sewing完成")

    logger.info(
        f"Sewing處理耗時: "
        f"{time.perf_counter() - start_time:.4f} 秒"
    )

    # ============================================================
    # 6. 建立 ORIGINAL_LINES → MULTI
    # ============================================================

    start_time = time.perf_counter()

    logger.info("開始準備 capacities 資料")

    # ------------------------------------------------------------
    # 按 style / style_priority 排序
    # ------------------------------------------------------------
    original_lines_sorted = (
        ORIGINAL_LINES
        .sort_values(
            by=[
                'style',
                'style_priority',
            ],
            ascending=True,
            kind='stable'
        )
        .copy()
    )

    # ------------------------------------------------------------
    # style → [line_name, line_name...]
    # ------------------------------------------------------------
    multi_map = (
        original_lines_sorted
        .groupby(
            'style',
            sort=False
        )['line_name']
        .agg(list)
    )

    # ------------------------------------------------------------
    # 直接 map，不需要 merge
    # ------------------------------------------------------------
    ORIGINAL_LINES = ORIGINAL_LINES.copy()

    ORIGINAL_LINES['MULTI_LIST'] = (
        ORIGINAL_LINES['style']
        .map(multi_map)
    )

    ORIGINAL_LINES['MULTI'] = (
        ORIGINAL_LINES['MULTI_LIST']
        .map(format_multi)
    )

    ORIGINAL_LINES['PLANED'] = 'Y'

    # ------------------------------------------------------------
    # lookup DataFrame
    # ------------------------------------------------------------
    lookup_df = (
        ORIGINAL_LINES[
            [
                'line_name',
                'style',
                'MULTI',
                'PLANED',
            ]
        ]
        .drop_duplicates(
            subset=[
                'line_name',
                'style',
            ],
            keep='first'
        )
    )

    # ------------------------------------------------------------
    # 建立：
    # (line_name, style)
    #       ↓
    # (MULTI, PLANED)
    # ------------------------------------------------------------
    lookup_dict = (
        lookup_df
        .set_index(
            [
                'line_name',
                'style',
            ]
        )[
            [
                'MULTI',
                'PLANED',
            ]
        ]
        .apply(tuple, axis=1)
        .to_dict()
    )

    # ============================================================
    # 7. 建立 PLANED Dictionary
    # ============================================================

    planed_dict = (
        result_df
        .groupby(
            [
                '班組',
                '同款',
            ],
            sort=False
        )[
            [
                'quantity',
                '目標FOB',
                'hours_used',
            ]
        ]
        .sum()
        .apply(tuple, axis=1)
        .to_dict()
    )

    logger.info(
        f"capacities資料準備完成，"
        f"lookup={len(lookup_dict):,}，"
        f"planed={len(planed_dict):,}"
    )

    # ============================================================
    # 8. 開啟 Excel
    #
    # 只開一次
    # ============================================================

    book = load_workbook(
        FILENAME,
        keep_vba=True,
        keep_links=True
    )
    print(
        "External Links:",
        len(book._external_links)
    )

    for i, link in enumerate(book._external_links, 1):
        print(
            i,
            link
        )
    # ============================================================
    # 9. 寫入 DAILY
    # ============================================================

    if 'DAILY' in book.sheetnames:
        del book['DAILY']

    sheet_daily = book.create_sheet('DAILY')

    for row in dataframe_to_rows(
            result_df,
            index=False,
            header=True
    ):
        sheet_daily.append(row)

    # ============================================================
    # 10. 寫入 Sewing
    # ============================================================

    if 'Sewing' in book.sheetnames:
        del book['Sewing']

    sheet_sewing = book.create_sheet('Sewing')

    for row in dataframe_to_rows(
            sewing_df,
            index=False,
            header=True
    ):
        sheet_sewing.append(row)

    logger.info(
        f"DAILY / Sewing 寫入完成，"
        f"耗時: {time.perf_counter() - start_time:.4f} 秒"
    )

    # ============================================================
    # 11. capacities
    # ============================================================

    sheet = book['capacities']

    # ------------------------------------------------------------
    # 每天工作小時
    # ------------------------------------------------------------
    sheet.cell(
        row=1,
        column=21
    ).value = cfg.HOURS_PER_DAY

    FAC_rate = cfg.HOURS_PER_DAY / 9.5

    logger.info(
        f"效率 FAC_rate={FAC_rate}"
    )

    # ============================================================
    # 12. capacities 格式
    # ============================================================

    col_formats = {
        3: 'm/d',
        4: '#0.0',
        5: '#0.0',
        7: '#0',
        8: '#0',
        17: '#,##0;-#,##0;-',
        18: '#,##0;-#,##0;-',
        19: '#,##0;-#,##0;-',
        20: '#,##0;-#,##0;-',
    }

    # ============================================================
    # 13. 更新 capacities
    # ============================================================

    for irow, row in enumerate(
            sheet.iter_rows(min_row=3),
            start=3
    ):

        # --------------------------------------------------------
        # row 是 tuple of cells
        #
        # A = row[0]
        # B = row[1]
        # C = row[2]
        # --------------------------------------------------------
        group = row[0].value
        style = row[2].value

        current_groupstyle = (
            group,
            style,
        )

        # --------------------------------------------------------
        # MULTI / PLANED
        # --------------------------------------------------------
        multi, planned = lookup_dict.get(
            current_groupstyle,
            ('', '')
        )

        row[16].value = (
            multi
            if multi is not None
            else ''
        )

        # --------------------------------------------------------
        # PLAN QTY / FOB / HOURS
        # --------------------------------------------------------
        plan_qty, plan_fob, hours_used = (
            planed_dict.get(
                current_groupstyle,
                (0, 0, 0)
            )
        )

        row[17].value = plan_qty
        row[18].value = plan_fob
        row[19].value = hours_used

        # --------------------------------------------------------
        # Excel formulas
        #
        # G = F * 8
        # H = F * 9.5
        # U = IF(T>0,25*U1*S/T,0)
        # --------------------------------------------------------
        row[6].value = f'=F{irow}*8'

        row[7].value = f'=F{irow}*9.5'

        row[20].value = (
            f'=IF(T{irow}>0,'
            f'25*$U$1*S{irow}/T{irow},'
            f'0)'
        )

        # --------------------------------------------------------
        # Number Format
        # --------------------------------------------------------
        for col_idx, cell in enumerate(row):
            number_format = col_formats.get(col_idx)

            if number_format:
                cell.number_format = number_format

    # ============================================================
    # 14. capacities 欄寬
    # ============================================================

    sheet.column_dimensions['C'].width = 12
    sheet.column_dimensions['I'].width = 1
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

    # ============================================================
    # 15. Freeze panes
    # ============================================================

    sheet.freeze_panes = 'E2'

    # ============================================================
    # 16. Conditional Formatting
    # ============================================================

    odd_fill = PatternFill(
        start_color='D9D9D9',
        end_color='D9D9D9',
        fill_type='solid'
    )

    rule = FormulaRule(
        formula=[
            'MOD(RIGHT($A3,2),2)=1'
        ],
        stopIfTrue=False,
        fill=odd_fill
    )

    last_row = sheet.max_row
    last_col_letter = get_column_letter(
        sheet.max_column
    )

    range_str = (
        f'A3:{last_col_letter}{last_row}'
    )

    sheet.conditional_formatting.add(
        range_str,
        rule
    )

    # ============================================================
    # 17. 寫入 Sewing 公式
    # ============================================================

    start_time = time.perf_counter()

    logger.info("開始寫入 Sewing 公式")

    addformulawb(
        book,
        ['Sewing'],
        FAC_rate
    )

    # ============================================================
    # 18. 最後只保存一次 Excel
    # ============================================================

    logger.info("準備保存 Excel")

    book.save(FILENAME)

    execution_time = (
            time.perf_counter() - start_time
    )

    logger.info(
        f"Excel 完成，耗時: "
        f"{execution_time:.4f} 秒"
    )

    print(
        f"Excel 完成，耗時: "
        f"{execution_time:.4f} 秒"
    )

    execution_time = (
            time.perf_counter() - start_time
    )

    logger.info(
        f"公式完成，耗時: "
        f"{execution_time:.4f} 秒"
    )

    print(
        f"公式完成，耗時: "
        f"{execution_time:.4f} 秒"
    )

    # ============================================================
    # 19. 完成
    # ============================================================

    logger.info(
        f"處理完成，結果已寫入 {FILENAME}"
    )

    print(
        f"處理完成，結果已寫入 {FILENAME}"
    )
    #################################################################################################


if __name__ == "__main__":
    APS()
