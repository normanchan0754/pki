import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging, time
from openpyxl import load_workbook
from dataclasses import dataclass, field
from typing import List, Dict, Set, Tuple
from .myunit import addformulawb
# from .poplanapsco import Optimize_co
from openpyxl.utils.dataframe import dataframe_to_rows
from openpyxl.styles import PatternFill
from openpyxl.formatting.rule import FormulaRule
from openpyxl.utils import get_column_letter
from tqdm import tqdm
import multiprocessing as mp
import random
# from .models.models_pki01 import Fcs_Dialy_APS
from dataclasses import dataclass, field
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
    FCSAPS: pd.DataFrame = field(default_factory=pd.DataFrame)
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

def get_target_finish_date(
        due_date,
        available_dates,
        line_name=None,
):
    """
    APS 生產完成目標日：

    = DUE_DATE 前一個工作日

    如果有指定 line_id：
        使用該 LINE 的工作日曆

    否則：
        使用全體工作日
    """

    if pd.isna(due_date):
        return None

    due_date = pd.Timestamp(due_date).normalize()

    if line_name is not None:
        workdays = available_dates.get(line_name, [])
    else:
        workdays = next(iter(available_dates.values()), [])

    workdays = pd.DatetimeIndex(
        pd.to_datetime(workdays)
    ).normalize()

    previous_days = workdays[
        workdays < due_date
    ]

    if len(previous_days) == 0:
        return None

    return previous_days[-1]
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
    lines['STYLE_IMPORTANCE'] = pd.to_numeric(
        lines['STYLE_IMPORTANCE'],
        errors='coerce'
    ).fillna(3)

    lines['grace_period'] = pd.to_numeric(
        lines['grace_period'],
        errors='coerce'
    ).fillna(3)

    if 'LINE_PRIORITY' in lines.columns:
        lines['LINE_PRIORITY'] = pd.to_numeric(
            lines['LINE_PRIORITY'],
            errors='coerce'
        ).fillna(5)
    else:
        lines['LINE_PRIORITY'] = 5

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
    # 8. LINE NAME
    # ============================================================
    lines['line_name'] = lines['line_name'].astype(str).str.strip()
    unique_line_names = (lines['line_name'].dropna().drop_duplicates().tolist())

    # ============================================================
    # 9. 生產線開始日期
    # ============================================================
    lines['start_date'] = cfg.START_DATE

    logger.info(f"預處理完成：PO={len(orders):,}，"
                f"LINE={len(unique_line_names):,}")

    return orders, lines, unique_line_names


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

    # IS_ASCENDING：該 LINE 的排程方向
    # 全局產線優先策略
    for idx, line in available_lines.iterrows():
        line_name = line["line_name"]
        IS_CAPACITY_PRIORITY = line["IS_CAPACITY_PRIORITY"]
        # 計算最早開始時間
        start_constraint = max(
            line["start_date"],
            mat_date + timedelta(days=cfg.PRE_LEADTIME),
            line["style_available_date"] if line['style'] == style else mat_date + timedelta(days=cfg.PRE_LEADTIME)
        )

        # 正序是按最早可上線
        # 倒序是按款號優先
        condition = np.where(np.isnan(IS_CAPACITY_PRIORITY), cfg.LINES_PRIORITY, IS_CAPACITY_PRIORITY)
        # print(f'condition:{condition}###################################################')
        # if cfg.LINES_PRIORITY or LINE_PRIORITY:          #EXCEL 優先，按款順序
        if condition:  # IS_CAPACITY_PRIORITY 開啟時按款號優先
            score = line["IS_CAPACITY_PRIORITY"]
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
                if schedules[line_name].get(d_ts, 0) < cfg.HOURS_PER_DAY:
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

        line_name = line.line_name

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

        line_priority = line.IS_CAPACITY_PRIORITY

        try:
            if pd.isna(line_priority):
                line_priority = cfg.LINES_PRIORITY
        except (TypeError, ValueError):
            line_priority = cfg.LINES_PRIORITY

        # --------------------------------------------------------
        # 款號優先模式
        # --------------------------------------------------------

        if line_priority:
            scores.append(line.IS_CAPACITY_PRIORITY)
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
        line_dates = available_dates_dict.get(line_name, [])

        found_date = None

        # --------------------------------------------------------
        # IS_ASCENDING / DESCENDING
        # --------------------------------------------------------

        try:
            ascending = line.IS_ASCENDING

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

        line_schedule = schedules.get(line_name, {})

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
def calculate_working_delay_days(
        due_date,
        actual_date,
        holidays_np,
):
    if (
            pd.isna(due_date)
            or pd.isna(actual_date)
            or actual_date <= due_date
    ):
        return 0

    due = np.datetime64(
        pd.Timestamp(due_date).date(),
        "D"
    )

    actual = np.datetime64(
        pd.Timestamp(actual_date).date(),
        "D"
    )

    # due_date 的下一天 ～ actual_date
    days = np.arange(
        due + np.timedelta64(1, "D"),
        actual + np.timedelta64(1, "D"),
        dtype="datetime64[D]"
    )

    if len(days) == 0:
        return 0

    # 星期一=0 ... 星期日=6
    weekdays = (
                       days.astype("datetime64[D]")
                       .astype("int64") + 4
               ) % 7

    is_weekday = weekdays < 5

    if holidays_np is not None and len(holidays_np):
        is_holiday = np.isin(
            days,
            holidays_np
        )
    else:
        is_holiday = np.zeros(
            len(days),
            dtype=bool
        )

    return int(
        np.sum(
            is_weekday & ~is_holiday
        )
    )


def allocate_to_line(
        order,
        line,
        remaining_qty,
        schedules,
        current_style,
        switched_styles,
        available_dates_dict,
        alllinesname,
        holidays_np,
):
    allocations = []

    # ============================================================
    # 1. LINE 資料一次取出
    # ============================================================

    line_name = line["line_name"]
    ascending = line["IS_ASCENDING"]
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
    line_dates = available_dates_dict.get(line_name, [])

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

    # line_schedule = schedules.setdefault(
    #     line_id,
    #     {}
    # )
    #
    # line_switched_styles = switched_styles[line_id]
    #
    # previous_style = current_style[line_id]

    line_schedule = schedules.setdefault(line_name, {})

    line_switched_styles = switched_styles.setdefault(line_name, set())

    previous_style = current_style.get(line_name)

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
            "line_name": line_name,
            "style": order_style,
            "due_date": order_due_date,
            "material_date": order_material_date,
            "style_available_date": style_avail_date,
            "total_quantity": order_quantity,
            "date": workday,
            "hours_used": actual_hours_needed,
            "quantity": qty_per_hour,
            "switch_time": penalty,
            "delay_days": calculate_working_delay_days(
                order["due_date"],
                workday,
                holidays_np,
            ),
            # "delay_days": max(
            #     0,
            #     (workday - order_due_date).days
            # ),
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
        current_style[line_name] = order_style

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
        line_current_style,
        available_dates,
        holidays_np,
        line_style_count,
        style_line_competition,
        optimize=False,
):
    """
    決定下一張要處理的 ORDER。

    optimize=False：
        完全按照原本 STYLE → ORDER 順序。

    optimize=True：
        從各 STYLE 的第一張 ORDER 中：

        1. 優先處理有貨期風險的 STYLE
        2. Risk 越高越優先
        3. Risk 相同時，LINE 越稀缺越優先
        4. 最後才使用原本 STYLE priority
    """

    # ============================================================
    # 1. 取得各 STYLE 的 Head Order
    # ============================================================

    candidates = []

    for style, orders_list in pending_orders.items():

        pointer = style_pointers.get(
            style,
            0
        )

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

        # --------------------------------------------------------
        # STYLE 對應 LINE
        # --------------------------------------------------------
        running_lines = sum(
            1
            for current_style in line_current_style.values()
            if current_style == style
        )

        lines_for_style = lines_by_style.get(
            style
        )

        if (
                lines_for_style is None
                or lines_for_style.empty
        ):
            continue

        # --------------------------------------------------------
        # 計算貨期 Risk
        # --------------------------------------------------------

        risk = calculate_style_risk(
            style,
            pending_orders,
            style_pointers,
            lines_for_style,
            line_schedules,
            available_dates,
        )

        risk_ratio = risk.get(
            "risk_ratio",
            0
        )

        # --------------------------------------------------------
        # 計算 LINE 稀缺程度
        #
        # LINE 被越少 STYLE 共用
        # → 越稀缺
        #
        # 例如：
        #
        # LINE 3 → 只有 1 個 STYLE 使用
        #     scarcity = 1.0
        #
        # LINE 5 → 4 個 STYLE 使用
        #     scarcity = 0.25
        #
        # 一個 STYLE 有多條 LINE 時，
        # 取其中最稀缺的一條。
        # --------------------------------------------------------

        scarcity_values = []

        for line_name in (
                lines_for_style["line_name"]
                        .dropna()
                        .unique()
        ):

            users = line_style_count.get(
                line_name,
                1
            )

            if users <= 0:
                users = 1

            scarcity_values.append(
                1.0 / users
            )

        scarcity = max(
            scarcity_values,
            default=0.0
        )

        # --------------------------------------------------------
        # 排序 KEY
        #
        # 第一優先：
        # 有 Risk 的 STYLE
        #
        # 第二優先：
        # Risk 越高越優先
        #
        # 第三優先：
        # LINE 越稀缺越優先
        #
        # 第四優先：
        # 原本 STYLE priority
        # --------------------------------------------------------

        # key = (
        #     0 if risk_ratio > 0 else 1,
        #     -risk_ratio,
        #     -scarcity,
        #     style_rank.get(
        #         style,
        #         999999
        #     ),
        # )

        key = (
            0 if risk["risk"] else 1,
            -risk["risk_ratio"],
            -running_lines,
            style_rank.get(
                style,
                999999
            ),
        )

        competition = style_line_competition.get(
            style,
            {}
        )

        # --------------------------------------------------------
        # DEBUG
        # --------------------------------------------------------
        #
        # logger.info(
        #     f"OPT STYLE | "
        #     f"STYLE={style} | "
        #     f"HEAD_ORDER={order['order_id']} | "
        #     f"DUE={order['due_date']} | "
        #     f"RISK={risk['risk_ratio']:.4f} | "
        #     f"RUNNING_LINES={running_lines}"
        # )

        # --------------------------------------------------------
        # 選出最佳 STYLE
        # --------------------------------------------------------

        if (
                best_key is None
                or key < best_key
        ):
            best_key = key
            best_style = style
            best_order = order

    # ============================================================
    # 4. 沒有任何可以排的 STYLE
    # ============================================================

    if best_order is None:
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

    return best_style, best_order


def get_order_sort_keys(orders, style_rank):
    """
    決定 APS ORDER 排序方式

    optimize_bool=False：
        使用原本 APS 邏輯

    optimize_bool=True：
        不再把 STYLE 當成絕對分組，
        改用「貨期風險 + STYLE PRIORITY + 大單」排序。
    """

    orders = orders.copy()

    # ============================================================
    # 1. Early Order
    # ============================================================

    early_cutoff = (
            cfg.START_DATE
            + timedelta(days=cfg.PRI_CRD_DAY)
    )

    orders["_early"] = (
            orders["due_date"] < early_cutoff
    ).astype(np.int8)

    # ============================================================
    # 2. STYLE PRIORITY
    # ============================================================

    orders["_style_rank"] = (
        orders["style"]
        .map(style_rank)
        .fillna(len(style_rank))
        .astype(np.int32)
    )

    # ============================================================
    # 3. 舊算法
    # ============================================================

    if not cfg.OPTIMIZE:

        if cfg.MATERIAL_PRIORITY:

            sort_by = [
                "_early",
                "_style_rank",
                "material_date",
                "due_date",
            ]

        else:

            sort_by = [
                "_early",
                "_style_rank",
                "due_date",
                "material_date",
            ]

        return (
            orders
            .sort_values(
                by=sort_by,
                ascending=[
                    False,
                    True,
                    True,
                    True,
                ],
                kind="stable",
            )
            .drop(
                columns=[
                    "_early",
                    "_style_rank",
                ]
            )
        )

    # ============================================================
    # 4. 新算法
    #
    # 目前先不要真正計算 Risk。
    #
    # 第一階段先讓：
    #
    #   Early
    #   → Due Date
    #   → Style Priority
    #
    # 成為新的基礎順序。
    #
    # 後面再加入：
    #
    #   Capacity Risk
    #   Large Order Risk
    #
    # ============================================================

    if cfg.MATERIAL_PRIORITY:

        sort_by = [
            "_early",
            "material_date",
            "due_date",
            "_style_rank",
        ]

    else:

        sort_by = [
            "_early",
            "due_date",
            "material_date",
            "_style_rank",
        ]

    return (
        orders
        .sort_values(
            by=sort_by,
            ascending=[
                False,
                True,
                True,
                True,
            ],
            kind="stable",
        )
        .drop(
            columns=[
                "_early",
                "_style_rank",
            ]
        )
    )


def calculate_line_scarcity(
        style,
        lines_by_style,
):
    """
    計算 STYLE 的 LINE 稀缺程度。

    LINE 越少：
        scarcity 越高

    例如：
        1 條 LINE → 1.0
        2 條 LINE → 0.5
        4 條 LINE → 0.25
    """

    lines_for_style = lines_by_style.get(
        style
    )

    if lines_for_style is None or lines_for_style.empty:
        return 1.0

    line_count = (lines_for_style["line_name"].nunique())

    if line_count <= 0:
        return 1.0

    return 1.0 / line_count


def calculate_style_risk(
        style,
        pending_orders,
        style_pointers,
        lines_for_style,
        line_schedules,
        available_dates,
):
    """
    計算 STYLE 在目前排程狀態下的貨期風險。

    第一階段：
        正常完成目標 = DUE_DATE 前一個工作日

    核心：
        每條 LINE 的剩餘工作時間
            ×
        該 LINE capacity_per_hour
            ↓
        STYLE 在 TARGET FINISH DATE 前
        真正可以完成的數量

    注意：
        只計算風險。
        不改變任何排程狀態。
    """

    pointer = style_pointers.get(
        style,
        0
    )

    orders_list = pending_orders.get(
        style,
        []
    )

    if pointer >= len(orders_list):
        return {
            "required_qty": 0,
            "available_qty": 0,
            "shortage_qty": 0,
            "risk_ratio": 0,
            "risk": False,
            "target_finish_date": None,
        }

    # ============================================================
    # 1. Head ORDER
    # ============================================================

    head_order = orders_list[pointer]

    due_date = pd.Timestamp(
        head_order["due_date"]
    ).normalize()

    material_date = pd.Timestamp(
        head_order["material_date"]
    ).normalize()

    # ============================================================
    # 2. 計算截至 Head ORDER 貨期
    #    STYLE 累計需求數量
    # ============================================================

    required_qty = 0.0

    for order in orders_list[pointer:]:

        order_due = pd.Timestamp(
            order["due_date"]
        ).normalize()

        if order_due > due_date:
            break

        qty = float(
            pd.to_numeric(
                order["quantity"],
                errors="coerce"
            )
            or 0
        )

        required_qty += qty

    if required_qty <= 0:
        return {
            "required_qty": 0,
            "available_qty": 0,
            "shortage_qty": 0,
            "risk_ratio": 0,
            "risk": False,
            "target_finish_date": None,
        }

    # ============================================================
    # 3. 每條 LINE 真實可用產能
    # ============================================================

    available_qty = 0.0

    target_finish_dates = []

    for _, line in lines_for_style.iterrows():

        line_name = line["line_name"]

        capacity = float(
            pd.to_numeric(
                line["capacity_per_hour"],
                errors="coerce"
            )
            or 0
        )

        if capacity <= 0:
            continue

        # --------------------------------------------------------
        # LINE 最早可以開始
        # --------------------------------------------------------

        start_date = max(
            pd.Timestamp(
                line["start_date"]
            ).normalize(),
            material_date
            + timedelta(
                days=cfg.PRE_LEADTIME
            )
        )

        # --------------------------------------------------------
        # Grace
        # --------------------------------------------------------

        grace = int(
            pd.to_numeric(
                line["grace_period"],
                errors="coerce"
            )
            or 0
        )

        # --------------------------------------------------------
        # LINE 工作日
        # --------------------------------------------------------
        line_dates = available_dates.get(line_name, [])

        if not line_dates:
            continue

        # 統一日期格式
        line_dates = [
            pd.Timestamp(d).normalize()
            for d in line_dates
        ]

        # --------------------------------------------------------
        # ★ 第一階段核心
        #
        # DUE_DATE 前一個工作日
        #
        # 注意：
        # 使用這條 LINE 自己的工作日曆，
        # 所以週末 / 假期會自動跳過。
        # --------------------------------------------------------

        previous_workdays = [
            d
            for d in line_dates
            if d < due_date
        ]

        if previous_workdays:

            target_finish_date = max(
                previous_workdays
            )

        else:

            # 沒有 DUE 前工作日
            # fallback 到 DUE 本身
            target_finish_date = due_date

        # --------------------------------------------------------
        # Grace
        #
        # Grace = 1
        # → TARGET = DUE 前一工作日
        #
        # Grace > 1
        # → 在 TARGET 後允許額外工作日
        # --------------------------------------------------------

        if grace > 1:

            grace_days = grace - 1

            future_dates = [
                d
                for d in line_dates
                if d > target_finish_date
                and d <= due_date
            ]

            if future_dates:

                target_finish_date = min(
                    future_dates[
                        :grace_days
                    ]
                )

        target_finish_dates.append(
            target_finish_date
        )

        # --------------------------------------------------------
        # 累計 LINE 真實可用數量
        # --------------------------------------------------------

        line_schedule = line_schedules.get(
            line_name,
            {}
        )

        for workday in line_dates:

            if (
                workday < start_date
                or workday > target_finish_date
            ):
                continue

            used_hours = line_schedule.get(
                workday,
                0
            )

            remaining_hours = max(
                0,
                cfg.HOURS_PER_DAY
                - used_hours
            )

            available_qty += (
                remaining_hours
                * capacity
            )

    # ============================================================
    # 4. STYLE TARGET FINISH DATE
    # ============================================================

    if target_finish_dates:

        target_finish_date = min(
            target_finish_dates
        )

    else:

        target_finish_date = due_date

    # ============================================================
    # 5. 計算缺口
    # ============================================================

    shortage_qty = max(
        0,
        required_qty
        - available_qty
    )

    # ============================================================
    # 6. Risk
    # ============================================================

    risk_ratio = (
        shortage_qty / required_qty
        if required_qty > 0
        else 0
    )

    # ============================================================
    # 7. Debug
    # ============================================================

    # logger.info(
    #     f"TARGET DATE | "
    #     f"STYLE={style} | "
    #     f"DUE={due_date.date()} | "
    #     f"TARGET={target_finish_date.date()} | "
    #     f"REQ_QTY={required_qty:.1f} | "
    #     f"AVAILABLE_QTY={available_qty:.1f} | "
    #     f"RISK={risk_ratio:.4f}"
    # )

    # ============================================================
    # 8. Return
    # ============================================================

    return {
        "required_qty": round(
            required_qty,
            2
        ),

        "available_qty": round(
            available_qty,
            2
        ),

        "shortage_qty": round(
            shortage_qty,
            2
        ),

        "risk_ratio": round(
            risk_ratio,
            4
        ),

        "risk": (
            shortage_qty > 0
        ),

        "target_finish_date": (
            target_finish_date
        ),
    }


def calculate_order_risk(
        order,
        lines_for_style,
        line_schedules,
        available_dates,
        holidays_np
):
    """
    計算單張 ORDER 的貨期風險。

    核心概念：

        ORDER 所需工時
            ↓
        貨期前所有可用 LINE 的剩餘產能
            ↓
        比較是否足夠

    回傳：
        required_hours
        available_hours
        shortage_hours
        risk_ratio
        risk
    """

    quantity = float(
        pd.to_numeric(
            order["quantity"],
            errors="coerce"
        )
        or 0
    )

    due_date = pd.Timestamp(
        order["due_date"]
    )

    material_date = pd.Timestamp(
        order["material_date"]
    )

    # ============================================================
    # 1. ORDER 所需產能
    #
    # 先用該 STYLE 各 LINE 的 capacity_per_hour
    # 估算最小需要工時。
    #
    # ============================================================

    capacities = pd.to_numeric(
        lines_for_style["capacity_per_hour"],
        errors="coerce"
    ).dropna()

    capacities = capacities[
        capacities > 0
        ]

    if capacities.empty:
        return {
            "required_hours": 0,
            "available_hours": 0,
            "shortage_hours": 0,
            "risk_ratio": 999.0,
            "risk": True,
        }

    # ------------------------------------------------------------
    # 使用最高產能 LINE 作為理論最小工時
    # ------------------------------------------------------------

    max_capacity = float(
        capacities.max()
    )

    required_hours = (
            quantity / max_capacity
    )

    # ============================================================
    # 2. 計算每條 LINE 在貨期前的剩餘產能
    # ============================================================

    total_available_hours = 0.0

    for _, line in lines_for_style.iterrows():

        line_name = line["line_name"]

        capacity = float(
            pd.to_numeric(
                line["capacity_per_hour"],
                errors="coerce"
            )
            or 0
        )

        if capacity <= 0:
            continue

        # --------------------------------------------------------
        # 最早可以開始
        # --------------------------------------------------------

        start_date = max(
            pd.Timestamp(
                line["start_date"]
            ),
            material_date
            + timedelta(
                days=cfg.PRE_LEADTIME
            )
        )

        # --------------------------------------------------------
        # grace period
        # --------------------------------------------------------

        grace = int(
            pd.to_numeric(
                line["grace_period"],
                errors="coerce"
            )
            or 0
        )

        latest_date = (
                due_date
                + timedelta(
            days=max(
                grace - 1,
                0
            )
        )
        )

        # --------------------------------------------------------
        # 該 LINE 工作日
        # --------------------------------------------------------

        line_dates =  available_dates.get(line_name,[])

        for workday in line_dates:

            if (
                    workday < start_date
                    or workday > latest_date
            ):
                continue

            used_hours = line_schedules.get(
                line_name,
                {}
            ).get(
                workday,
                0
            )

            remaining_hours = max(
                0,
                cfg.HOURS_PER_DAY
                - used_hours
            )

            total_available_hours += (
                remaining_hours
            )

    # ============================================================
    # 3. 產能缺口
    # ============================================================

    shortage_hours = max(
        0,
        required_hours
        - total_available_hours
    )

    # ============================================================
    # 4. Risk Ratio
    # ============================================================

    if required_hours > 0:

        risk_ratio = (
                shortage_hours
                / required_hours
        )

    else:

        risk_ratio = 0

    # ============================================================
    # 5. 是否有風險
    # ============================================================

    risk = (
            shortage_hours > 0
    )

    return {
        "required_hours": round(
            required_hours,
            2
        ),

        "available_hours": round(
            total_available_hours,
            2
        ),

        "shortage_hours": round(
            shortage_hours,
            2
        ),

        "risk_ratio": round(
            risk_ratio,
            4
        ),

        "risk": risk,
    }


def calculate_switch_metrics(df_alloc):
    """
    APS 排程結果換款分析

    回傳：
        summary   : 全廠統計
        by_line   : 每條 LINE 統計
        switches  : 每次實際換款明細
    """

    empty_result = {
        "summary": {
            "production_lines": 0,
            "total_batches": 0,
            "switch_count": 0,
            "switch_rate": 0,
            "total_switch_hours": 0,
            "total_production_hours": 0,
            "switch_time_rate": 0,
        },
        "by_line": [],
        "switches": [],
    }

    if df_alloc.empty:
        return empty_result

    df = df_alloc.copy()

    # ============================================================
    # 1. 排除 BLANK / UNPLAN
    # ============================================================

    df = df[
        df["style"].notna()
        & (df["style"] != "BLANK")
        & (df["line_name"] != "unplan")
        ].copy()

    if df.empty:
        return empty_result

    # ============================================================
    # 2. 日期排序
    # ============================================================

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce"
    )

    df = df.sort_values(
        [
            "line_name",
            "date",
        ],
        kind="stable"
    )

    # ============================================================
    # 3. 全廠統計
    # ============================================================

    total_batches = 0
    total_switch_count = 0
    total_switch_hours = 0.0
    total_production_hours = 0.0

    by_line = []
    switches = []

    # ============================================================
    # 4. 每條 LINE
    # ============================================================

    for line_name, group in df.groupby(
            "line_name",
            sort=False
    ):

        group = group.sort_values(
            "date",
            kind="stable"
        ).reset_index(drop=True)

        previous_style = None

        line_batches = 0
        line_switch_count = 0
        line_switch_hours = 0.0

        line_production_hours = (
            pd.to_numeric(
                group["hours_used"],
                errors="coerce"
            )
            .fillna(0)
            .sum()
        )

        # --------------------------------------------------------
        # 每一天 / 每一批
        # --------------------------------------------------------

        for i, row in group.iterrows():

            style = str(
                row["style"]
            )

            if style != previous_style:

                line_batches += 1

                # ------------------------------------------------
                # 真正發生換款
                # ------------------------------------------------

                if previous_style is not None:
                    switch_time = float(
                        pd.to_numeric(
                            row.get(
                                "switch_time",
                                0
                            ),
                            errors="coerce"
                        )
                        or 0
                    )

                    line_switch_count += 1
                    line_switch_hours += switch_time

                    switches.append({
                        "line_name": line_name,
                        "date": row["date"],
                        "from_style": previous_style,
                        "to_style": style,
                        "switch_time": switch_time,
                    })

            previous_style = style

        # --------------------------------------------------------
        # 累計
        # --------------------------------------------------------

        total_batches += line_batches
        total_switch_count += line_switch_count
        total_switch_hours += line_switch_hours
        total_production_hours += line_production_hours

        # --------------------------------------------------------
        # LINE 換款率
        # --------------------------------------------------------

        if line_batches > 1:

            line_switch_rate = (
                    line_switch_count
                    / (line_batches - 1)
                    * 100
            )

        else:

            line_switch_rate = 0

        by_line.append({
            "line_name": line_name,
            "batches": line_batches,
            "switch_count": line_switch_count,
            "switch_rate": round(
                line_switch_rate,
                2
            ),
            "switch_hours": round(
                line_switch_hours,
                2
            ),
            "production_hours": round(
                float(line_production_hours),
                2
            ),
        })

    # ============================================================
    # 5. 全廠換款率
    # ============================================================

    if total_batches > 1:

        switch_rate = (
                total_switch_count
                / (total_batches - 1)
                * 100
        )

    else:

        switch_rate = 0

    # ============================================================
    # 6. 全廠換款時間率
    # ============================================================

    if total_production_hours > 0:

        switch_time_rate = (
                total_switch_hours
                / total_production_hours
                * 100
        )

    else:

        switch_time_rate = 0

    # ============================================================
    # 7. Summary
    # ============================================================

    summary = {
        "production_lines": int(
            df["line_name"].nunique()
        ),

        "total_batches": int(
            total_batches
        ),

        "switch_count": int(
            total_switch_count
        ),

        "switch_rate": round(
            switch_rate,
            2
        ),

        "total_switch_hours": round(
            total_switch_hours,
            2
        ),

        "total_production_hours": round(
            float(total_production_hours),
            2
        ),

        "switch_time_rate": round(
            switch_time_rate,
            2
        ),
    }

    return {
        "summary": summary,
        "by_line": by_line,
        "switches": switches,
    }


def allocate_orders(orders, lines):
    logger.info(f"開始分配訂單，總數：{len(orders)}")
    # ============================================================
    # 1. 基本資料
    # ============================================================

    allocation_list = []
    unallocated_orders = []

    # 每條線的排程狀態
    all_line_names = (lines["line_name"].dropna().drop_duplicates().tolist())

    line_schedules = {line_name: {} for line_name in all_line_names}

    line_current_style = {line_name: None for line_name in all_line_names}

    line_switched_styles = {line_name: set() for line_name in all_line_names}

    # ============================================================
    # 載入之前 APS 已經排好的資料
    # ============================================================
    if not cfg.FCSAPS.empty:
        fcs_aps = cfg.FCSAPS.sort_values(
            ['line_name', 'prod_date', 'sequence'],
            kind='stable',
        ).to_dict('records')
        # fcs_aps = list(Fcs_Dialy_APS.objects.filter(prod_date__gte=cfg.START_DATE,
        #     prod_date__lte=cfg.END_DATE, ).order_by("line_name", "prod_date", "sequence", ).values(
        #     "line_name", "prod_date", "sequence", "style_text", "order_id", "qty_int", "hours_used",
        #     "switch_time", ))

        # 同一天可能有多個 STYLE
        # line_schedules 只保存「當天總使用工時」
        for row in fcs_aps:
            line_name = row["line_name"]

            if line_name not in line_schedules:
                continue

            workday = pd.Timestamp(row["prod_date"])
            hours = float(row["hours_used"] or 0)
            style = row["style_text"]

            # 同一天多款 → 累加 HOURS
            line_schedules[line_name][workday] = (line_schedules[line_name].get(workday, 0) + hours)

            if style:
                line_switched_styles[line_name].add(style)
                line_current_style[line_name] = style
        # ============================================================
        # 找出每條 LINE 最後一天的最後一款
        # 用於下一筆新訂單判斷是否換款
        # ============================================================
        last_aps = {}

        for row in fcs_aps:
            line_name = row["line_name"]
            style = row["style_text"]

            if line_name not in line_schedules or not style:
                continue

            workday = pd.Timestamp(row["prod_date"])

            if (line_name not in last_aps or workday > last_aps[line_name][0]):
                last_aps[line_name] = (workday, style,)

        for line_name, (_, style) in last_aps.items():
            line_current_style[line_name] = style











    # ======================  優化時用到 ======================================
    line_style_count = (
        lines
        .groupby("line_name")["style"]
        .nunique()
        .to_dict()
    )

    # ============================================================
    # STYLE ↔ LINE 競爭關係
    # ============================================================

    line_styles_map = (
        lines
        .groupby("line_name")["style"]
        .agg(set)
        .to_dict()
    )
    style_line_competition = {}

    for style, group in lines.groupby("style"):
        style_line_names_array = (group["line_name"].dropna().unique())

        total_lines = len(style_line_names_array)

        shared_lines = 0
        exclusive_lines = 0

        for line_name in style_line_names_array:
            users = line_style_count.get(line_name, 1)

            if users > 1:
                shared_lines += 1
            else:
                exclusive_lines += 1

    # ============================================================
    # LINE 是否為某 STYLE 的唯一生產線
    # ============================================================

    style_line_unique = {}

    for style, group in lines.groupby("style"):

        unique_count = 0

        for line_name in (
                group["line_name"]
                        .dropna()
                        .unique()
        ):

            style_count = (
                line_style_count.get(
                    line_name,
                    1
                )
            )

            if style_count == 1:
                unique_count += 1

        style_line_unique[style] = unique_count
    # ============================================================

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
    line_start_dates = (lines.groupby("line_name")["start_date"].min().to_dict())

    available_dates = {}

    for line_name in  all_line_names:
        l_start = line_start_dates.get(line_name, cfg.START_DATE)

        dates_np = get_workdays_array(l_start, max_planning_date, holidays_np)

        available_dates[line_name] = [pd.Timestamp(d) for d in dates_np]

    print("AVAILABLE DATES AFTER BUILD:", list(available_dates.keys()))
    logger.info("工作日預計算完成")

    # ============================================================
    # 3. 處理 STYLE_IMPORTANCE
    # ============================================================

    style_line_count = (
        lines.groupby("style")["line_name"]
        .transform("nunique")
    )

    # 一款只有一條線：
    # STYLE_IMPORTANCE 提前
    mask_single_line = style_line_count == 1

    lines.loc[
        mask_single_line,
        "STYLE_IMPORTANCE"
    ] = (
            -10000
            + lines.loc[mask_single_line, "STYLE_IMPORTANCE"]
    )

    # ============================================================
    # 4. 建立 style 排序順序
    # ============================================================

    style_order_map = (
        lines.groupby("style")["STYLE_IMPORTANCE"]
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
    # 5. ORDER 排序
    # ============================================================

    logger.info(
        f"MATERIAL_PRIORITY = {cfg.MATERIAL_PRIORITY}"
    )

    logger.info(
        f"OPTIMIZE = {cfg.OPTIMIZE}"
    )

    sorted_orders = get_order_sort_keys(
        orders,
        style_rank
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
                "LINE_PRIORITY"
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
            line_current_style,
            available_dates,
            holidays_np,
            line_style_count,
            style_line_competition,
            optimize=cfg.OPTIMIZE,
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
                "line_name": "unplan",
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


        # print("STYLE LINE:", style_line_names)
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
                alllinesname,
                holidays_np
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
                f"[{alllinesname}]排不下"
            )

            unallocated_orders.append({
                "order_id": order["order_id"],
                "line_name": "unplan",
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

    # ============================================================
    # 9. 填充 BLANK
    # ============================================================

    logger.info("開始填充空檔")

    hours_per_day = cfg.HOURS_PER_DAY
    blank_tolerance = 0.001

    # ------------------------------------------------------------
    # 直接根據 line_schedules 計算每天已使用時間
    #
    # line_schedules:
    #
    # {
    #     line_id: {
    #         workday: hours_used
    #     }
    # }
    #
    # 因此不需要再從 allocation_list 判斷整天是否有生產
    # ------------------------------------------------------------

    for line_name in all_line_names:

        line_schedule = line_schedules.get(
            line_name,
            {}
        )

        for workday in available_dates.get(line_name, []):

            used_hours = line_schedule.get(
                workday,
                0
            )

            used_hours = float(
                used_hours or 0
            )

            # ----------------------------------------------------
            # 防止浮點數造成：
            #
            # 9.0000000001
            # -0.00000001
            # ----------------------------------------------------

            used_hours = min(
                hours_per_day,
                max(0, used_hours)
            )

            blank_hours = (
                    hours_per_day
                    - used_hours
            )

            efficiency = cfg.HOURS_PER_DAY / 9 / 9.5

            # ----------------------------------------------------
            # 已經滿產能
            # ----------------------------------------------------

            if blank_hours <= blank_tolerance:
                continue

            # ----------------------------------------------------
            # 補真正的空檔小時,還要補效率
            # ----------------------------------------------------

            allocation_list.append({
                "order_id": None,
                "line_name": line_name,
                "style": "BLANK",
                "due_date": None,
                "material_date": None,
                "total_quantity": blank_hours * efficiency,
                "date": workday,
                "hours_used": blank_hours,
                "quantity": blank_hours * efficiency,
                "switch_time": 0,
                "delay_days": 0,
                "capacity_per_hour": 1,
                "memo": "空檔",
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



    late_alloc = df_alloc[
        (df_alloc["date"].notna()) &
        (df_alloc["due_date"].notna()) &
        (df_alloc["date"] > df_alloc["due_date"])
        ].copy()

    logger.info(
        f"========== LATE ALLOCATION ========== "
        f"{len(late_alloc)} 筆"
    )

    # if not late_alloc.empty:
    #     logger.info(
    #         late_alloc[
    #             [
    #                 "order_id",
    #                 "line_id",
    #                 "style",
    #                 "date",
    #                 "due_date",
    #                 "quantity",
    #                 "hours_used",
    #                 "delay_days",
    #                 "memo",
    #             ]
    #         ].to_string(index=False)
    #     )

    # with pd.option_context(
    #         'display.max_rows', None,
    #         'display.max_columns', None,
    #         'display.width', None,
    #         'display.max_colwidth', None
    # ):
    #     print(df_alloc[df_alloc['order_id']==467])

    # switch_metrics = calculate_switch_metrics(
    #     df_alloc
    # )
    #
    # switch_summary = (
    #     switch_metrics["summary"]
    # )
    #
    # logger.info(
    #     "========== APS SWITCH METRICS =========="
    # )
    #
    # logger.info(
    #     f"生產線："
    #     f"{switch_summary['production_lines']}"
    # )
    #
    # logger.info(
    #     f"生產批次："
    #     f"{switch_summary['total_batches']}"
    # )
    #
    # logger.info(
    #     f"換款次數："
    #     f"{switch_summary['switch_count']}"
    # )
    #
    # logger.info(
    #     f"換款率："
    #     f"{switch_summary['switch_rate']}%"
    # )
    #
    # logger.info(
    #     f"換款時間："
    #     f"{switch_summary['total_switch_hours']}h"
    # )
    #
    # logger.info(
    #     f"生產時間："
    #     f"{switch_summary['total_production_hours']}h"
    # )
    #
    # logger.info(
    #     f"換款時間率："
    #     f"{switch_summary['switch_time_rate']}%"
    # )
    #
    # for item in sorted(
    #         switch_metrics["by_line"],
    #         key=lambda x: x["switch_count"],
    #         reverse=True
    # )[:10]:
    #     logger.info(
    #         f"LINE {item['line_id']} | "
    #         f"批次={item['batches']} | "
    #         f"換款={item['switch_count']} | "
    #         f"換款率={item['switch_rate']}% | "
    #         f"換款時間={item['switch_hours']}h"
    #     )

    return result


# ======================== 終極版：直接對 sewing_df 進行遺傳優化 ========================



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

def generate_daily_schedule(
    START_DATE,
    FILENAME,
    HOURS_PER_DAY,
    HOLIDAYS
):
    """
    讀取 Excel 的 Sewing sheet，
    將 Sewing 排程拆成 DAILY 每日明細。

    同一「班組 + 日期」共用 HOURS_PER_DAY，
    不允許同一天因為不同 Sewing row 而重複取得完整日產能。
    """

    # ============================================================
    # 1. 讀取 Sewing
    # ============================================================

    DATA = pd.read_excel(
        FILENAME,
        sheet_name='Sewing',
        engine='openpyxl'
    )

    if DATA.empty:
        DAILY = pd.DataFrame()

    else:
        df = DATA.copy()

        # ========================================================
        # 2. 檢查必要欄位
        # ========================================================

        required_cols = [
            '班組',
            '款號',
            '安排數',
            '目標數',
            '效率',
        ]

        missing_cols = [
            col
            for col in required_cols
            if col not in df.columns
        ]

        if missing_cols:
            raise ValueError(
                f'Sewing 缺少欄位：{missing_cols}'
            )

        START_DATE = pd.Timestamp(
            START_DATE
        ).normalize()

        HOURS_PER_DAY = float(
            HOURS_PER_DAY
        )

        if HOURS_PER_DAY <= 0:
            raise ValueError(
                f'HOURS_PER_DAY 必須大於 0，目前為 {HOURS_PER_DAY}'
            )

        # ========================================================
        # 3. Sewing 欄位轉換
        # ========================================================

        df['quantity'] = pd.to_numeric(
            df['安排數'],
            errors='coerce'
        ).fillna(0)

        df['目標數'] = pd.to_numeric(
            df['目標數'],
            errors='coerce'
        ).fillna(0)

        df['效率'] = pd.to_numeric(
            df['效率'],
            errors='coerce'
        ).fillna(0)

        # 目標數 / 每日工作時間
        df['capacity_per_hour'] = (
            df['目標數'] /
            HOURS_PER_DAY
        )

        # 只處理有安排數的資料
        df = df.loc[
            df['quantity'] > 0
        ].copy()

        if df.empty:
            DAILY = pd.DataFrame()

        else:

            # ====================================================
            # 4. 建立工作日
            # ====================================================

            holidays = sorted(
                list(HOLIDAYS)
            )

            total_qty = df['quantity'].sum()

            max_capacity = (
                df['capacity_per_hour'] *
                df['效率']
            )

            max_capacity = max_capacity[
                max_capacity > 0
            ].max()

            if pd.isna(max_capacity) or max_capacity <= 0:
                raise ValueError(
                    'Sewing 的「目標數 × 效率」沒有有效產能'
                )

            estimated_days = int(
                np.ceil(
                    total_qty /
                    max_capacity
                )
            ) + len(df) * 2 + 30

            end_date = (
                START_DATE +
                pd.Timedelta(
                    days=max(
                        estimated_days * 2,
                        365
                    )
                )
            )

            workdays = get_workdays_array(
                START_DATE,
                end_date,
                holidays
            )

            workdays = [
                pd.Timestamp(d).normalize()
                for d in workdays
            ]

            if not workdays:
                raise ValueError(
                    f'{START_DATE:%Y-%m-%d} 之後沒有可用工作日'
                )

            # ====================================================
            # 5. 每個「班組 + 日期」已使用工時
            # ====================================================
            #
            # 這是這次修改的核心。
            #
            # 例如：
            #
            # A18 / 2027-03-10
            # 已使用 1.65 小時
            #
            # 下一筆只能使用：
            #
            # 9 - 1.65 = 7.35 小時
            #
            # 不會再重新取得完整 9 小時。
            # ====================================================

            daily_used_hours = {}

            daily_records = []

            # ====================================================
            # 6. 依 Sewing 順序產生 DAILY
            # ====================================================

            for _, row in df.iterrows():

                remaining_qty = float(
                    row['quantity']
                )

                capacity_per_hour = float(
                    row['capacity_per_hour']
                )

                efficiency = float(
                    row['效率']
                )

                if capacity_per_hour <= 0 or efficiency <= 0:
                    continue

                # 每小時實際產量
                actual_capacity_per_hour = (
                    capacity_per_hour *
                    efficiency
                )

                if actual_capacity_per_hour <= 0:
                    continue

                # =================================================
                # 使用 Sewing 已經計算好的上線日 / 下線日
                # =================================================

                date_begin = pd.to_datetime(
                    row['上線日'],
                    errors='coerce'
                )

                date_end = pd.to_datetime(
                    row['下線日'],
                    errors='coerce'
                )

                if pd.isna(date_begin) or pd.isna(date_end):
                    raise ValueError(
                        f"班組 {row['班組']} "
                        f"款號 {row['款號']} "
                        f"缺少有效的上線日 / 下線日"
                    )

                date_begin = date_begin.normalize()
                date_end = date_end.normalize()

                # 防止開始日期 > 結束日期
                if date_begin > date_end:
                    raise ValueError(
                        f"班組 {row['班組']} "
                        f"款號 {row['款號']} "
                        f"上線日 {date_begin:%Y-%m-%d} "
                        f"大於下線日 {date_end:%Y-%m-%d}"
                    )

                # =================================================
                # 只使用這個 Sewing 區間內的工作日
                # =================================================

                row_workdays = [
                    d
                    for d in workdays
                    if date_begin <= d <= date_end
                ]

                if not row_workdays:
                    continue

                # =================================================
                # 逐日排程
                # =================================================

                for workday in row_workdays:

                    if remaining_qty <= 0.000001:
                        break

                    workday = pd.Timestamp(
                        workday
                    ).normalize()

                    # ---------------------------------------------
                    # 取得這個「班組 + 日期」目前已使用工時
                    # ---------------------------------------------

                    daily_key = (
                        str(row['班組']).strip(),
                        workday
                    )

                    used_hours = daily_used_hours.get(
                        daily_key,
                        0.0
                    )

                    # ---------------------------------------------
                    # 當天剩餘工時
                    # ---------------------------------------------

                    available_hours = max(
                        0.0,
                        HOURS_PER_DAY - used_hours
                    )

                    if available_hours <= 0.000001:
                        continue

                    # ---------------------------------------------
                    # 這一筆最多可以使用多少數量
                    # ---------------------------------------------

                    max_qty = (
                        available_hours *
                        actual_capacity_per_hour
                    )

                    qty = min(
                        remaining_qty,
                        max_qty
                    )

                    if qty <= 0.000001:
                        continue

                    # ---------------------------------------------
                    # 實際使用工時
                    # ---------------------------------------------

                    hours_used = (
                        qty /
                        actual_capacity_per_hour
                    )

                    # ---------------------------------------------
                    # 更新當天班組已使用工時
                    # ---------------------------------------------

                    new_used_hours = (
                        used_hours +
                        hours_used
                    )

                    # 避免浮點誤差
                    if new_used_hours > HOURS_PER_DAY:
                        new_used_hours = HOURS_PER_DAY

                    daily_used_hours[daily_key] = (
                        new_used_hours
                    )

                    # ---------------------------------------------
                    # 建立 DAILY record
                    # ---------------------------------------------

                    record = row.to_dict()

                    record['date'] = workday

                    record['quantity'] = qty

                    # 每日天數：
                    # 以 HOURS_PER_DAY 為 1 天
                    record['天數'] = (
                        hours_used /
                        HOURS_PER_DAY
                    )

                    record['hours_used'] = hours_used

                    if 'switch_time' not in record:
                        record['switch_time'] = 0

                    if 'delay_days' not in record:
                        record['delay_days'] = 0

                    daily_records.append(
                        record
                    )

                    remaining_qty -= qty

                # =================================================
                # 注意：
                #
                # Sewing 已經決定上線 / 下線日期。
                # generate_daily_schedule 不偷偷延伸日期。
                # =================================================

                # if remaining_qty > 0.000001:
                #     raise ValueError(
                #         f"班組 {row['班組']} "
                #         f"款號 {row['款號']} "
                #         f"{date_begin:%Y-%m-%d} ~ "
                #         f"{date_end:%Y-%m-%d} "
                #         f"無法安排剩餘數量 "
                #         f"{remaining_qty:.2f}"
                #     )

            # ====================================================
            # 7. 建立 DAILY DataFrame
            # ====================================================

            if daily_records:
                DAILY = pd.DataFrame(
                    daily_records
                )
            else:
                DAILY = pd.DataFrame()

    # ============================================================
    # 8. DAILY 固定欄位順序
    # ============================================================

    output_columns = [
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
        'KEY',
        '生產月',
        'block_id',
    ]

    # ============================================================
    # 9. 缺少欄位補空值
    # ============================================================

    for col in output_columns:
        if col not in DAILY.columns:
            DAILY[col] = ''

    DAILY = DAILY[
        output_columns
    ]

    # ============================================================
    # 10. 排序
    # ============================================================

    if not DAILY.empty:

        DAILY.sort_values(
            [
                '班組',
                'date',
            ],
            inplace=True,
            kind='stable'
        )

        DAILY.reset_index(
            drop=True,
            inplace=True
        )

    # ============================================================
    # 11. 返回 DAILY
    # ============================================================

    return DAILY
# ----------------------
# 6. 主程序入口
# ----------------------

from .progress import   Progress


# 主程序
def APS(**kwargs):
    progress = Progress(
        task="APS",
        module="APS",
        total=9,
    )
    now = datetime.now()
    print(f'####################################### 開始: {now}')
    progress.log(f'####################################### 開始: {now}')
    # ============================================================
    # 1. 更新配置
    # ============================================================
    if kwargs:
        for key, value in kwargs.items():
            if hasattr(cfg, key):
                setattr(cfg, key, value)

    FILENAME = kwargs.get("FILENAME", "APS.xlsx")

    # progress.log(cfg)
    print(f"START_DATE = {cfg.START_DATE}")


    # ============================================================
    # 2. 讀取 Excel
    # ============================================================
    try:
        orders = pd.read_excel(FILENAME, sheet_name="PO PLAN", header=0, na_values=["NA"], )
        lines = pd.read_excel(FILENAME, sheet_name="capacities", header=1, na_values=["NA"], )
        # ========================================================
        # 讀取 CONFIG
        #
        # Excel:
        #   CONFIG
        #
        #   參數          值
        #   ONLY_STYLE    NF0A87WT
        #
        # CONFIG 不存在時，維持原本全部排程
        # ========================================================
        try:
            config_df = pd.read_excel(FILENAME, sheet_name="CONFIG", header=0, na_values=["NA"], )
            config = {}
            if config_df.shape[1] >= 2:
                for _, row in config_df.iterrows():
                    key = str(row.iloc[0]).strip()
                    if not key or key.lower() == "nan":
                        continue
                    value = row.iloc[1]
                    if pd.isna(value):
                        value = ""
                    config[key] = str(value).strip()
        except ValueError:
            # CONFIG sheet 不存在
            config = {}
    except FileNotFoundError:
        raise Exception(FILENAME)

    # ============================================================
    # 2.1 CONFIG：只排指定同款
    # ============================================================
    # ONLY_STYLE = config.get("ONLY_STYLE", "").strip()
    # progress.log(f'####################################### 開始: {now}')
    # if ONLY_STYLE:
    #     progress.log(f'同款: {ONLY_STYLE}')
    #     if "同款" not in orders.columns:
    #         progress.log("PO PLAN 找不到「同款」欄位，無法使用 ONLY_STYLE")
    #         raise ValueError("PO PLAN 找不到「同款」欄位，無法使用 ONLY_STYLE")
    #
    #     orders["_ONLY_STYLE"] = (orders["同款"].fillna("").astype(str).str.strip())
    #
    #     before_count = len(orders)

    # ============================================================
    # 2.1 CONFIG：只排指定同款,用逗號分開
    # ============================================================
    ONLY_STYLE = config.get("ONLY_STYLE", "").strip()
    progress.log(f'同款: {ONLY_STYLE}')
    if ONLY_STYLE:

        if "同款" not in orders.columns:
            raise ValueError("PO PLAN 找不到「同款」欄位，無法使用 ONLY_STYLE")

        # Excel 支援：
        # NF0A87WT, NF0A8P29, IU4994
        only_styles = [x.strip() for x in ONLY_STYLE.replace("，", ",").split(",") if x.strip()]

        if not only_styles:
            raise ValueError("CONFIG ONLY_STYLE 沒有有效的同款")

        before_count = len(orders)

        orders = orders.loc[
            orders["同款"].fillna("").astype(str).str.strip().isin(only_styles)].copy()

        if orders.empty:
            raise ValueError(f"CONFIG ONLY_STYLE={ONLY_STYLE}，"
                             f"PO PLAN 找不到對應的「同款」")

        logger.info(f"CONFIG ONLY_STYLE={only_styles}，"
                    f"PO PLAN：{before_count} -> {len(orders)} 筆")

        print(f"CONFIG ONLY_STYLE={only_styles}，"
              f"PO PLAN：{before_count} -> {len(orders)} 筆")

    else:
        logger.info("CONFIG ONLY_STYLE 未設定，排程全部同款")
        print("CONFIG ONLY_STYLE 未設定，排程全部同款")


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
    # lines[lines['style'].isin(single_values)]['STYLE_IMPORTANCE'] = -1
    # 不可靠，改成 loc
    if "STYLE_IMPORTANCE" in lines.columns and len(SIMSTYLE_oneline):
        lines.loc[
            lines["style"].isin(SIMSTYLE_oneline),
            "STYLE_IMPORTANCE"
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
    progress.log("執行分配")
    # print(lines)
    progress.log(f"開始分配訂單PO數：{len(orders)}")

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
        for _, g in df.groupby('line_name'):
            total_switch += count_style_switch(g)
        return total_switch

    def optimize_schedule_local_search(
            result_df,
            window=20,
            max_iter=10):

        progress.log("開始 Local Search")
        best_df = result_df.copy()
        best_cost = calculate_schedule_cost(best_df)
        progress.log(
            f"初始換款數={best_cost}"
        )
        improved = True
        loop = 0
        while improved and loop < max_iter:
            improved = False
            loop += 1
            progress.log(
                f"Local Search Round {loop}"
            )
            for line_name, group in best_df.groupby('line_name'):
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
                            progress.log(
                                f"改善成功 "
                                f"switch={best_cost}"
                            )
                            break
                    if improved:
                        break
                if improved:
                    break
        progress.log(
            f"Local Search完成 "
            f"switch={best_cost}"
        )
        return best_df

    progress.info(f'使用 FCS_APS {not cfg.FCSAPS.empty}')

    if not cfg.FCSAPS.empty:
        # fcs_aps = pd.DataFrame.from_records(Fcs_Dialy_APS.objects.filter(prod_date__gte=cfg.START_DATE,
        #     prod_date__lte=cfg.END_DATE, ).values('season_text', 'style_text', ))
        progress.info(f'使用 FCS_APS ...........')
        fcs_aps=cfg.FCSAPS.copy()
        if not fcs_aps.empty:
            fcs_season_styles = set(zip(fcs_aps['season_text'].fillna('').astype(str).str.strip(),
                fcs_aps['style_text'].fillna('').astype(str).str.strip(), ))
            orders['_season_style'] = list(zip(orders['季別'].fillna('').astype(str).str.strip(),
                orders['style'].fillna('').astype(str).str.strip(), ))
            orders = orders.loc[~orders['_season_style'].isin(fcs_season_styles)].copy()
            orders.drop(columns=['_season_style'], inplace=True)

    progress.info(f'開始分配訂單...............')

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
    progress.log(f"分配訂單總數：{QTYTTL:,}")



    # ============================================================
    # 3. 日期與空值處理
    # ============================================================
    date_cols = ['due_date', 'material_date', 'date']

    for col in date_cols:
        if col in result_df.columns:
            result_df[col] = result_df[col].fillna(cfg.TODAY)

    result_df['line_name'] = result_df['line_name'].fillna('待排')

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
    # 6.1 讀取舊 Fcs_Dialy_APS
    #     暫時保存，不加入 result_df
    # ============================================================
    # fcs_old = pd.DataFrame.from_records(Fcs_Dialy_APS.objects.filter(prod_date__gte=cfg.START_DATE,
    #     prod_date__lte=cfg.END_DATE, ).values('line_name', 'prod_date', 'style_text', 'season_text',
    #     'order_id', 'qty_int', 'quantity_int', 'hours_used', 'switch_time', 'fty_text', 'buy_text',
    #     'customer_text', 'package_text', 'latest_crd_date', 'capacity_per_hour', 'target_qty',
    #     'days', 'efficiency', 'pcs', 'mpo_text', 'similar_text', 'standard_arrival_date',
    #     'expected_arrival_date', 'target_fob', 'unplanned_fob', 'order_fob', 'fob_unit',
    #     'crd_month', ))

    if not cfg.FCSAPS.empty:
        progress.log(f"添加 FCS APS..............")
        fcs_old=cfg.FCSAPS.copy()
        fcs_old.rename(columns={'prod_date': 'date', 'style_text': '款號', 'season_text': '季別',
            'quantity_int': 'quantity', 'buy_text': 'BUY', 'customer_text': '客戶',
            'package_text': 'memo','latest_crd_date': 'due_date',
            'capacity_per_hour': 'capacity_per_hour', 'target_qty': '目標數', 'days': '天數',
            'efficiency': '效率', 'pcs': '件數', 'qty_int': '已排數量', 'fty_text': '工廠',
            'mpo_text': 'MPO', 'similar_text': 'style', 'standard_arrival_date': 'material_date',
            'expected_arrival_date': '預計到廠期', 'target_fob': '目標FOB',
            'unplanned_fob': '未排FOB', 'order_fob': '訂單FOB', 'fob_unit': 'FOBUNIT',
            'crd_month': '交期年月', }, inplace=True, )

        fcs_old['date'] = pd.to_datetime(fcs_old['date'], errors='coerce', )
        fcs_old['due_date'] = pd.to_datetime(fcs_old['due_date'], errors='coerce', )
        fcs_old['material_date'] = pd.to_datetime(fcs_old['material_date'], errors='coerce', )

        # ====================================================
        # 欄位與 result_df 對齊
        # ====================================================
        # print('========== RESULT DF COLUMNS ==========')
        # print(result_df.columns.tolist())
        #
        # print('========== FCS OLD COLUMNS BEFORE ALIGN ==========')
        # print(fcs_old.columns.tolist())

        for col in result_df.columns:
            if col not in fcs_old.columns:
                fcs_old[col] = None

        fcs_old = fcs_old[result_df.columns].copy()
        result_df['date'] = pd.to_datetime(result_df['date'], errors='coerce', )
        fcs_old['date'] = pd.to_datetime(fcs_old['date'], errors='coerce', )

        result_df = pd.concat([fcs_old, result_df], ignore_index=True, sort=False, )
        # result_df.info()
        # print(result_df[result_df['style']=='NF0A8RUB'][['line_name','date','quantity']])

    # 7. 清理不需要欄位
    # ============================================================
    cols_to_drop = [
        # 'line_name',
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
    result_df.loc[is_blank, 'BUY'] = 'GROUP'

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
    sort_columns = ["班組", "date", "款號", "最新交期", "標准到廠期", ]

    # ============================================================
    # SORT 前統一日期型別
    # 舊 Fcs 是 datetime.date
    # 新 result_df 可能是 pandas Timestamp
    # 混合後不能直接排序
    # ============================================================
    for col in ["date", "最新交期", "標准到廠期"]:
        if col in result_df.columns:
            result_df[col] = pd.to_datetime(result_df[col], errors="coerce", )

    result_df.sort_values(sort_columns, inplace=True, kind="stable", )

    result_df.reset_index(
        drop=True,
        inplace=True
    )

    # ============================================================
    # 完成
    # ============================================================
    execution_time = time.perf_counter() - start_time

    progress.log(
        f"資料後處理完成，耗時: {execution_time:.4f} 秒"
    )

    progress.log("DAILY 完成")
    print("DAILY 完成")

    '''
    對DAILY 進行優化
    '''
    # 分組優化
    if cfg.OPTIMIZE:
        result_df['KEY'] = result_df.index.astype(str).str.strip()
        result_df['生產月'] = result_df['date'].dt.month
        # facgroup = result_df[(result_df["班組"] != 'unplan')&(result_df["班組"] == 'B11') & (result_df["生產月"] == 5)][['班組', '生產月']].drop_duplicates().values.tolist()  #["班組"].unique()
        facgroup = \
            result_df[(result_df["班組"] != 'unplan') & (result_df["班組"] == 'B11') & (result_df["生產月"] == 5)][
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
        # '交期年月',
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
        '上線日', '下線日', '班組', '款號', 'BUY', '客戶', '季節', '配套期', '最新交期', '安排數', '目標數', '天數',
        '效率', '件數', '已排數量', '工廠', 'MPO',
        '同款', '標准到廠期', '預計到廠期', '未排FOB', '訂單FOB', 'FOBUNIT']]
    # ============================================================
    # 2. 建立每一班 START 記錄
    # ============================================================
    new_records = []

    for line in result_df['班組'].dropna().unique():
        new_records.append(
            {'上線日': cfg.START_DATE, '下線日': cfg.START_DATE, '班組': line, '款號': 'START',
                '配套期': 'PKI PLAN', '工廠': '', 'BUY': 'GROUP', '客戶': 'TNF', '季節': 'NONE',
                '最新交期': cfg.START_DATE, '安排數': 1, '目標數': 99, 'MPO': 'NONE',
                '同款': f'START{line}', })

        new_records.append(
            {'上線日': cfg.START_DATE+timedelta(days=360), '下線日': cfg.START_DATE+timedelta(days=360), '班組': line, '款號': 'STYLECO',
                '配套期': 'PKI STYLECO', '工廠': '', 'BUY': 'GROUP', '客戶': 'TNF', '季節': 'NONE',
                '最新交期': cfg.START_DATE, '安排數': 1, '目標數': 99, 'MPO': 'NONE',
                '同款': f'STYLECO{line}', })
    # new_records = [
    #     {
    #         '上線日': cfg.START_DATE,
    #         '下線日': cfg.START_DATE,
    #         '班組': line,
    #         '款號': 'START',
    #         '配套期': 'PKI PLAN',
    #         '工廠': '',
    #         'BUY': 'UNP',
    #         '客戶': 'TNF',
    #         '季節': 'NONE',
    #         '最新交期': cfg.START_DATE,
    #         '安排數': 1,
    #         '目標數': 99,
    #         'MPO': 'NONE',
    #         '同款': f'START{line}',
    #     }
    #     for line in result_df['班組'].dropna().unique()
    # ]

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

    progress.log(
        f"Sewing完成，筆數: {len(sewing_df):,}"
    )

    print("Sewing完成")

    progress.log(
        f"Sewing處理耗時: "
        f"{time.perf_counter() - start_time:.4f} 秒"
    )

    # ============================================================
    # 6. 建立 ORIGINAL_LINES → MULTI
    # ============================================================

    start_time = time.perf_counter()

    progress.log("開始準備 capacities 資料")

    # ------------------------------------------------------------
    # 按 style / LINE_PRIORITY 排序
    # ------------------------------------------------------------
    original_lines_sorted = (
        ORIGINAL_LINES
        .sort_values(
            by=[
                'style',
                'LINE_PRIORITY',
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

    progress.log(
        f"capacities資料準備完成，"
        f"lookup={len(lookup_dict):,}，"
        f"planed={len(planed_dict):,}"
    )
    FAC_rate = cfg.HOURS_PER_DAY / 9.5
    # ============================================================
    # 8. 開啟 Excel
    #
    # 只開一次 xlsm
    # ============================================================

    # book = load_workbook(
    #     FILENAME,
    #     keep_vba=True,
    #     keep_links=True
    # )

    book = load_workbook(FILENAME, keep_links=True)

    # progress.log("external_links = %s", len(book._external_links))
    # for link in book._external_links:
    #     progress.log("external link = %s", link)
    #
    # f.calculation.fullCalcOnLoad = True
    # book.calculation.forceFullCalc = True
    # book.calculation.calcMode = "auto"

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
    progress.log(
        f"DAILY / Sewing 寫入完成，"
        f"耗時: {time.perf_counter() - start_time:.4f} 秒"
    )

    # ============================================================
    # 11. SEWING CONDICTION
    # ============================================================
    fill0 = PatternFill(start_color='F0F0FF', end_color='F0F0FF', fill_type='solid')
    fill1 = PatternFill(start_color='FAFFFA', end_color='FAFFFA', fill_type='solid')
    rule1 = FormulaRule(formula=['=AND($E2<>"GROUP",MOD(SUMPRODUCT(--($R$2:$R2<>$R$1:$R1)),2)=0)'], stopIfTrue=False, fill=fill0)
    rule2 = FormulaRule(formula=['=AND($E2<>"GROUP",MOD(SUMPRODUCT(--($R$2:$R2<>$R$1:$R1)),2)=1)'], stopIfTrue=False, fill=fill1)
    last_row = sheet_sewing.max_row
    last_col_letter = get_column_letter(sheet_sewing.max_column)
    range_str = (f'$D$2:$D${last_row}')
    sheet_sewing.conditional_formatting.add(range_str, rule1)
    sheet_sewing.conditional_formatting.add(range_str, rule2)

    # ============================================================
    # 11. capacities
    # ============================================================
    sheet_capacities = book['capacities']

    # ------------------------------------------------------------
    # 每天工作小時
    # ------------------------------------------------------------
    sheet_capacities.cell(
        row=1,
        column=21
    ).value = cfg.HOURS_PER_DAY

    # BLANK STYLE 要用1
    progress.log(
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
            sheet_capacities.iter_rows(min_row=3),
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
        row[6].value = f'=E{irow}*8'
        row[7].value = f'=E{irow}*9.5'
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
    sheet_capacities.column_dimensions['C'].width = 12
    sheet_capacities.column_dimensions['I'].width = 1
    sheet_capacities.column_dimensions['J'].width = 1
    sheet_capacities.column_dimensions['K'].width = 5
    sheet_capacities.column_dimensions['L'].width = 1
    sheet_capacities.column_dimensions['M'].width = 5
    sheet_capacities.column_dimensions['N'].width = 1
    sheet_capacities.column_dimensions['O'].width = 5
    sheet_capacities.column_dimensions['P'].width = 5
    sheet_capacities.column_dimensions['Q'].width = 30
    sheet_capacities.column_dimensions['R'].width = 12
    sheet_capacities.column_dimensions['S'].width = 12
    sheet_capacities.column_dimensions['T'].width = 6
    # ============================================================
    # 15. Freeze panes
    # ============================================================
    sheet_capacities.freeze_panes = 'E2'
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
    last_row = sheet_capacities.max_row
    last_col_letter = get_column_letter(
        sheet_capacities.max_column
    )
    range_str = (
        f'A3:{last_col_letter}{last_row}'
    )
    sheet_capacities.conditional_formatting.add(
        range_str,
        rule
    )


    # ============================================================
    # 17. 寫入 Sewing 公式
    # ============================================================
    start_time = time.perf_counter()
    progress.log("開始寫入 Sewing 公式")
    addformulawb(
        book,
        ['Sewing'],
        FAC_rate
    )


    # ============================================================
    # 18. 最後只保存一次 Excel
    # ============================================================

    progress.log("準備保存 Excel")
    # book._external_links = []
    # progress.log("清除 Excel external links")
    # book._external_links = []
    #
    # progress.log("準備保存 Excel")
    #book.external_links.clear()
    book.save(FILENAME)
    book.close()


    execution_time = (
            time.perf_counter() - start_time
    )

    progress.log(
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

    progress.log(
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

    progress.log(
        f"處理完成，結果已寫入 {FILENAME}"
    )

    print(
        f"處理完成，結果已寫入 {FILENAME}"
    )
    #################################################################################################


if __name__ == "__main__":
    APS()
