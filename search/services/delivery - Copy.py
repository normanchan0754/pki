# search/services/delivery.py

from datetime import timedelta, date as date_class

from pki.models import PO_prog_cal, Plan_erp, Holiday

from .production import get_production
from functools import lru_cache
WORK_HOURS_PER_DAY = 9
DELIVERY_WINDOW_DAYS = 21
# ============================================================
# WORKDAY
# ============================================================
PLAN_CACHE = {}
def build_plan_cache(date):
    """
    一次讀取指定日期之後的 Plan_erp，
    建立記憶體索引。
    """

    print("[DELIVERY] BUILD PLAN CACHE")

    plans = (Plan_erp.objects.filter(plandate_date__gte=date, ).order_by("plandate_date", "id", ))

    cache = {"ftystyle_mpo": {}, "ftystyle": {}, "style_mpo": {}, "style": {}, }

    for plan in plans.iterator():
        ftystyle = (getattr(plan, "ftystyle_text", None) or "").strip()

        style = (getattr(plan, "style_text", None) or "").strip()

        mpo = (getattr(plan, "mpo_text", None) or "").strip()

        if ftystyle and mpo:
            key = (ftystyle, mpo)

            cache["ftystyle_mpo"].setdefault(key, []).append(plan)

        if ftystyle:
            cache["ftystyle"].setdefault(ftystyle, []).append(plan)

        if style and mpo:
            key = (style, mpo)

            cache["style_mpo"].setdefault(key, []).append(plan)

        if style:
            cache["style"].setdefault(style, []).append(plan)

    print("[DELIVERY] PLAN CACHE READY:", len(cache["ftystyle_mpo"]), len(cache["ftystyle"]), len(cache["style_mpo"]),
        len(cache["style"]), )

    return cache
ACTUAL_CAPACITY_CACHE = {}


def build_actual_capacity_cache(lines, date):
    """
    一次建立所有 LINE 的 Actual Capacity Cache。
    """

    cache = {}

    for line in set(
        str(x).strip()
        for x in lines
        if x
    ):
        cache[line] = get_actual_capacity(
            line=line,
            date=date,
        )

    print(
        "[DELIVERY] ACTUAL CAPACITY CACHE READY:",
        len(cache),
    )

    return cache
@lru_cache(maxsize=512)
def is_workday(day):
    if day.weekday() == 6:
        return False

    return not Holiday.objects.filter(hdate_date=day).exists()
def next_workday(day):
    """
    往後找下一個工作日。
    """

    day += timedelta(days=1)

    while not is_workday(day):
        day += timedelta(days=1)

    return day
# ============================================================
# PLAN FORECAST
# ============================================================
PLAN_FORECAST_CACHE = {}

_PLAN_FORECAST_CACHE = {}
def build_plan_forecast_cache(start_date, lines):
    """
    建立 Plan Forecast Cache。

    相同 start_date + lines：
    只建立一次。
    """

    if not lines:
        return {}

    # ========================================================
    # 建立穩定 CACHE KEY
    # ========================================================
    line_key = tuple(sorted(str(x).strip() for x in lines if x))

    cache_key = (start_date, line_key,)

    # ========================================================
    # 已存在 → 直接返回
    # ========================================================
    if cache_key in _PLAN_FORECAST_CACHE:
        print("[DELIVERY] PLAN CACHE HIT")

        return _PLAN_FORECAST_CACHE[cache_key]

    # ========================================================
    # 第一次 → BUILD
    # ========================================================
    print("[DELIVERY] BUILD PLAN CACHE")

    plans = (
        Plan_erp.objects.filter(group_text__in=line_key, plandate_date__gt=start_date, planqty_int__gt=0, ).order_by(
            "group_text", "plandate_date", "id", ))

    cache = {}

    for plan in plans.iterator():
        group = (getattr(plan, "group_text", None, ) or "").strip()

        if not group:
            continue

        if not is_workday(plan.plandate_date):
            continue

        cache.setdefault(group, [], ).append(plan)

    _PLAN_FORECAST_CACHE[cache_key] = cache

    print("[DELIVERY] BUILD PLAN FORECAST CACHE")
    print("[DELIVERY] PLAN FORECAST CACHE READY:", len(cache), "LINES", sum(len(x) for x in cache.values()), "PLANS", )
    return cache
def forecast_by_plan(
        remaining_qty,
        line,
        style,
        start_date,
        plan_cache=None,
):
    """
    按 LINE + STYLE 的 Plan_erp 排程數量推算完成日期。

    PLAN 完全不考慮：
        PO
        MPO
        FTYSTYLE

    匹配規則：

        Plan_erp.group_text = LINE
        Plan_erp.style_text = STYLE

    計算：

        1. 取得 LINE + STYLE 的未來 Plan
        2. 只使用工作日
        3. 逐日消耗 planqty_int
        4. Plan 不足時，使用平均 Plan 日產量繼續推算
    """

    if remaining_qty <= 0:
        return {
            "daily_qty": 0,
            "required_days": 0,
            "production_end": start_date,
            "planned_qty": 0,
            "status": "COMPLETED",
        }

    if not line:
        return {
            "daily_qty": 0,
            "required_days": None,
            "production_end": None,
            "planned_qty": 0,
            "status": "NO_LINE",
        }

    if not style:
        return {
            "daily_qty": 0,
            "required_days": None,
            "production_end": None,
            "planned_qty": 0,
            "status": "NO_PLAN",
        }

    if plan_cache is None:
        raise ValueError(
            "forecast_by_plan() requires plan_cache"
        )

    # ========================================================
    # LINE
    # ========================================================

    line = str(line).strip()

    style = str(style).strip()

    line_plans = plan_cache.get(
        line,
        [],
    )

    if not line_plans:
        return {
            "daily_qty": 0,
            "required_days": None,
            "production_end": None,
            "planned_qty": 0,
            "status": "NO_PLAN",
        }

    # ========================================================
    # LINE + STYLE
    # ========================================================

    valid_plans = [
        p for p in line_plans
        if (
            getattr(
                p,
                "style_text",
                None,
            )
            or ""
        ).strip() == style
    ]

    if not valid_plans:
        return {
            "daily_qty": 0,
            "required_days": None,
            "production_end": None,
            "planned_qty": 0,
            "status": "NO_PLAN",
        }

    # ========================================================
    # CONSUME PLAN
    # ========================================================

    remaining = float(remaining_qty)

    planned_qty = 0
    required_days = 0
    production_end = None

    for plan in valid_plans:

        qty = float(
            plan.planqty_int or 0
        )

        if qty <= 0:
            continue

        planned_qty += qty
        required_days += 1
        remaining -= qty

        if remaining <= 0:

            production_end = (
                plan.plandate_date
            )

            break

    # ========================================================
    # PLAN 不足
    #
    # 使用 LINE + STYLE 的平均 PLAN 日產量
    # ========================================================

    daily_qty = (
        sum(
            float(p.planqty_int or 0)
            for p in valid_plans
        )
        / len(valid_plans)
    )

    if production_end is None and daily_qty > 0:

        last_date = (
            valid_plans[-1].plandate_date
        )

        while remaining > 0:

            last_date = next_workday(
                last_date
            )

            remaining -= daily_qty
            planned_qty += daily_qty
            required_days += 1

        production_end = last_date

    if production_end is None:
        return {
            "daily_qty": round(
                daily_qty,
                2,
            ),
            "required_days": None,
            "production_end": None,
            "planned_qty": round(
                planned_qty,
                2,
            ),
            "status": "NO_PLAN",
        }

    if required_days > 0:
        average_daily_qty = (
            planned_qty / required_days
        )
    else:
        average_daily_qty = 0

    return {
        "daily_qty": round(
            average_daily_qty,
            2,
        ),
        "required_days": required_days,
        "production_end": production_end,
        "planned_qty": round(
            planned_qty,
            2,
        ),
        "status": "OK",
    }
# ============================================================
# ACTUAL CAPACITY
# ============================================================

@lru_cache(maxsize=512)
def get_actual_capacity(line, date, ):
    if not line:
        return {"daily_qty": 0, "hourly_qty": 0, "production_date": None, "status": "NO_LINE", }

    production = get_production(line=line, date=date, )

    if not production:
        return {"daily_qty": 0, "hourly_qty": 0, "production_date": None, "status": "NO_CAPACITY", }

    daily_qty = float(production.get("output") or 0)

    production_date = production.get("production_date")

    if daily_qty <= 0:
        return {"daily_qty": 0, "hourly_qty": 0, "production_date": production_date, "status": "NO_CAPACITY", }

    hourly_qty = (daily_qty / WORK_HOURS_PER_DAY)

    return {"daily_qty": round(daily_qty, 2), "hourly_qty": round(hourly_qty, 2), "production_date": production_date,
        "status": "OK", }
# ============================================================
# ACTUAL FORECAST
# ============================================================

def forecast_by_actual(
        remaining_qty,
        line,
        date,
        actual_cache=None,
):
    """
    按最新實際日產量推算完成日期。

    每日 9 小時。

    例如：

        最新產量 = 170

        hourly_qty = 170 / 9

        remaining / hourly_qty
        = 所需小時

    再依工作日計算預計完成日期。
    """

    if remaining_qty <= 0:
        return {"daily_qty": 0, "hourly_qty": 0, "hours_required": 0, "required_days": 0, "production_end": date,
                "production_date": None, "status": "COMPLETED", }

    if not line:
        return {"daily_qty": 0, "hourly_qty": 0, "hours_required": None, "required_days": None, "production_end": None,
                "production_date": None, "status": "NO_LINE", }

    if actual_cache is not None:
        capacity = actual_cache.get(str(line).strip())
    else:
        capacity = get_actual_capacity(line=line, date=date, )

    daily_qty = capacity["daily_qty"]
    hourly_qty = capacity["hourly_qty"]
    production_date = capacity["production_date"]

    if daily_qty <= 0:
        return {"daily_qty": 0, "hourly_qty": 0, "hours_required": None, "required_days": None, "production_end": None,
                "production_date": production_date, "status": "NO_CAPACITY", }

    # --------------------------------------------------------
    # HOURS
    # --------------------------------------------------------
    hours_required = (float(remaining_qty) / hourly_qty)

    # --------------------------------------------------------
    # WORK DAYS
    # --------------------------------------------------------
    remaining = float(remaining_qty)

    required_days = 0
    current = date

    while remaining > 0:
        current = next_workday(current)

        remaining -= daily_qty
        required_days += 1

    return {"daily_qty": round(daily_qty, 2, ), "hourly_qty": round(hourly_qty, 2, ),
            "hours_required": round(hours_required, 2, ), "required_days": required_days, "production_end": current,
            "production_date": production_date, "status": "OK", }
# ============================================================
# BUFFER
# ============================================================

def calculate_buffer(production_end, delivery_date, ):
    """
    工作日 Buffer。

    > 0  提前
    = 0  剛好
    < 0  延誤
    """

    if not production_end:
        return None

    if not delivery_date:
        return None

    if production_end == delivery_date:
        return 0

    # --------------------------------------------------------
    # 提前
    # --------------------------------------------------------
    if production_end < delivery_date:
        current = production_end
        count = 0

        while current < delivery_date:
            current += timedelta(days=1)

            if is_workday(current):
                count += 1

        return count

    # --------------------------------------------------------
    # 延誤
    # --------------------------------------------------------
    current = delivery_date
    count = 0

    while current < production_end:
        current += timedelta(days=1)

        if is_workday(current):
            count += 1

    return -count
# ============================================================
# RISK
# ============================================================

def get_risk(production_end, delivery_date, status=None, ):
    """
    根據預計完成日與交期判斷風險。

    NO_LINE / NO_PLAN / NO_CAPACITY
    不直接當成 HIGH。

    HIGH：
        預計完成日晚於交期

    MEDIUM：
        剛好壓線

    LOW：
        可以提前完成
    """

    if status in ("NO_LINE", "NO_PLAN", "NO_CAPACITY",):
        return "UNKNOWN"

    if not production_end:
        return "UNKNOWN"

    if not delivery_date:
        return "UNKNOWN"

    if production_end > delivery_date:
        return "HIGH"

    if production_end == delivery_date:
        return "MEDIUM"

    return "LOW"
# ============================================================
# RISK REASON
# ============================================================

def get_risk_reason(plan_result, actual_result, plan_risk, actual_risk, ):
    """
    判斷風險原因。
    """

    if plan_result["status"] == "NO_LINE":
        return "NO_LINE"

    if (plan_result["status"] == "NO_PLAN" and actual_result["status"] == "NO_CAPACITY"):
        return "NO_PLAN_AND_NO_CAPACITY"

    if plan_result["status"] == "NO_PLAN":
        return "NO_PLAN"

    if actual_result["status"] == "NO_CAPACITY":
        return "ACTUAL_CAPACITY_UNAVAILABLE"

    if (actual_risk == "HIGH" and plan_risk == "HIGH"):
        return "PLAN_AND_ACTUAL_DELAY"

    if actual_risk == "HIGH":
        return "ACTUAL_CAPACITY_BELOW_REQUIRED"

    if plan_risk == "HIGH":
        return "PLAN_DELAY"

    if (actual_risk == "MEDIUM" or plan_risk == "MEDIUM"):
        return "TIGHT_DELIVERY"

    return "ON_TRACK"
# ============================================================
# PLAN VS ACTUAL
# ============================================================

def get_plan_vs_actual(plan_risk, actual_risk, ):
    """
    比較 Plan 與 Actual 預測。
    """

    if (plan_risk == "HIGH" and actual_risk == "HIGH"):
        return "PLAN_DELAY_ACTUAL_DELAY"

    if (plan_risk == "HIGH" and actual_risk in ("LOW", "MEDIUM")):
        return "PLAN_DELAY_ACTUAL_OK"

    if (actual_risk == "HIGH" and plan_risk in ("LOW", "MEDIUM")):
        return "PLAN_OK_ACTUAL_DELAY"

    if (plan_risk == "MEDIUM" and actual_risk == "MEDIUM"):
        return "PLAN_TIGHT_ACTUAL_TIGHT"

    if (plan_risk == "UNKNOWN" or actual_risk == "UNKNOWN"):
        return "UNKNOWN"

    return "PLAN_OK_ACTUAL_OK"
# ============================================================
# DELIVERY STATUS
# ============================================================

def get_delivery_status(risk, ):
    if risk == "HIGH":
        return "AT_RISK"

    if risk == "MEDIUM":
        return "TIGHT"

    if risk == "LOW":
        return "ON_TRACK"

    return "UNKNOWN"
# ============================================================
# EXPECTED DELAY
# ============================================================

def get_expected_delay_days(production_end, delivery_date, ):
    """
    計算預計延誤工作日。

    提前 / 準時 = 0
    延誤 = 正數
    """

    if not production_end:
        return None

    if not delivery_date:
        return None

    if production_end <= delivery_date:
        return 0

    buffer = calculate_buffer(production_end, delivery_date, )

    if buffer is None:
        return None

    return abs(buffer)
# ============================================================
# FIND PLAN LINE
# ============================================================
@lru_cache(maxsize=5000)
def find_plan_cached(ftystyle, style, mpo, date):
    if ftystyle and mpo:
        plan = (Plan_erp.objects.filter(ftystyle_text=ftystyle, mpo_text=mpo, plandate_date__gte=date, ).order_by(
            "plandate_date", "id", ).first())

        if plan:
            return plan

    if ftystyle:
        plan = (Plan_erp.objects.filter(ftystyle_text=ftystyle, plandate_date__gte=date, ).order_by("plandate_date",
            "id", ).first())

        if plan:
            return plan

    if style and mpo:
        plan = (
            Plan_erp.objects.filter(style_text=style, mpo_text=mpo, plandate_date__gte=date, ).order_by("plandate_date",
                "id", ).first())

        if plan:
            return plan

    if style:
        plan = (Plan_erp.objects.filter(style_text=style, plandate_date__gte=date, ).order_by("plandate_date",
            "id", ).first())

        if plan:
            return plan

    return None

def find_line_for_style(style, plan_cache):
    if not style:
        return None

    style = str(style).strip()

    plans = plan_cache["style"].get(
        style,
        [],
    )

    if not plans:
        return None

    return (
        getattr(
            plans[0],
            "group_text",
            None,
        )
        or ""
    ).strip() or None

def find_plan_for_po(po, date, plan_cache=None, ):
    ftystyle = (getattr(po, "ftystyle_text", None) or "").strip()

    style = (getattr(po, "style_text", None) or "").strip()

    mpo = (getattr(po, "mpo_text", None) or "").strip()

    if plan_cache is None:
        plan_cache = build_plan_cache(date)

    # ==================================================
    # 1. FTYSTYLE + MPO
    # ==================================================
    if ftystyle and mpo:
        plans = plan_cache["ftystyle_mpo"].get((ftystyle, mpo))

        if plans:
            return plans[0]

    # ==================================================
    # 2. FTYSTYLE
    # ==================================================
    if ftystyle:
        plans = plan_cache["ftystyle"].get(ftystyle)

        if plans:
            return plans[0]

    # ==================================================
    # 3. STYLE + MPO
    # ==================================================
    if style and mpo:
        plans = plan_cache["style_mpo"].get((style, mpo))

        if plans:
            return plans[0]

    # ==================================================
    # 4. STYLE
    # ==================================================
    if style:
        plans = plan_cache["style"].get(style)

        if plans:
            return plans[0]

    return None
# ============================================================
# DELIVERY RISK
# ============================================================
# ============================================================
# STYLE COMPLETED QTY BY DELIVERY DATE
# ============================================================

def get_plan_completed_qty(
        line,
        style,
        start_date,
        delivery_date,
        plan_cache=None,
):
    """
    計算 LINE + STYLE 從 start_date
    到 delivery_date 為止的累計 PLAN 數量。

    不考慮：
        PO
        MPO
        FTYSTYLE
    """

    if not line or not style or not delivery_date:
        return 0

    if plan_cache is None:
        raise ValueError(
            "get_plan_completed_qty() requires plan_cache"
        )

    line = str(line).strip()
    style = str(style).strip()

    line_plans = plan_cache.get(
        line,
        [],
    )

    completed_qty = 0

    for plan in line_plans:

        plan_date = getattr(
            plan,
            "plandate_date",
            None,
        )

        if not plan_date:
            continue

        if plan_date > delivery_date:
            break

        plan_style = (
            getattr(
                plan,
                "style_text",
                None,
            )
            or ""
        ).strip()

        if plan_style != style:
            continue

        qty = float(
            getattr(
                plan,
                "planqty_int",
                0,
            )
            or 0
        )

        if qty > 0:
            completed_qty += qty

    return round(
        completed_qty,
        2,
    )


def get_actual_completed_qty(
        line,
        start_date,
        delivery_date,
        actual_cache=None,
):
    """
    計算 LINE 從 start_date 到 delivery_date
    的累計 Actual Capacity。
    """

    if not line or not delivery_date:
        return 0

    line = str(line).strip()

    if actual_cache is not None:
        capacity = actual_cache.get(line)
    else:
        capacity = get_actual_capacity(
            line=line,
            date=start_date,
        )

    if not capacity:
        return 0

    daily_qty = float(
        capacity.get(
            "daily_qty",
            0,
        )
        or 0
    )

    if daily_qty <= 0:
        return 0

    completed_days = 0
    current = start_date

    while current <= delivery_date:

        if is_workday(current):
            completed_days += 1

        current += timedelta(days=1)

    return round(
        daily_qty * completed_days,
        2,
    )
def get_delivery_risk(line=None, style=None, date=None, limit=20, ):
    """
    查詢 STYLE 級別交期風險。

    核心規則：

        PO 只負責提供 STYLE 的需求數量。

        DELIVERY RISK 完全不以 PO 為判斷單位。

        判斷：

            STYLE 總需求數量
                    ↓
            到 CRD 時可完成數量
                    ↓
            Completion Rate
                    ↓
            DELIVERY RISK

    Plan：
        只看 LINE + STYLE

    Actual：
        只看 LINE 的 Actual Capacity

    不考慮：
        PO
        MPO
        FTYSTYLE
    """

    print("========== DELIVERY RISK START ==========")

    # ========================================================
    # DATE
    # ========================================================

    if date is None:
        date = date_class.today()

    print("DATE =", date)

    # ========================================================
    # DELIVERY WINDOW
    # ========================================================

    end_date = (
        date + timedelta(days=DELIVERY_WINDOW_DAYS)
    )

    print(
        "DELIVERY WINDOW =",
        date,
        "~",
        end_date,
    )

    # ========================================================
    # PO FILTER
    #
    # PO 只作為 STYLE 數量來源
    # ========================================================

    qs = (
        PO_prog_cal.objects.filter(section_text='E1M',
            unqc_int__gt=0,
            crd_date__isnull=False,
            crd_date__gte=date,
            crd_date__lte=end_date,
        )
        .exclude(
            shipmode_text='SB'
        )
    )

    if line:
        qs = qs.filter(
            ftyname_text=line
        )

    if style:
        qs = qs.filter(
            ftystyle_text__iexact=style
        )

    print(
        "PO COUNT =",
        qs.count(),
    )

    # ========================================================
    # STYLE GROUP
    #
    # 一個 STYLE 可能有多個 PO
    # 全部合併成一個 STYLE
    # ========================================================

    style_data = {}

    for po in qs.iterator():

        style_text = (
            getattr(
                po,
                "style_text",
                None,
            )
            or ""
        ).strip()

        if not style_text:
            continue

        qty = float(
            getattr(
                po,
                "unqc_int",
                0,
            )
            or 0
        )

        if qty <= 0:
            continue

        delivery_date = getattr(
            po,
            "crd_date",
            None,
        )

        if not delivery_date:
            continue

        key = (
            style_text,
            delivery_date,
        )

        if key not in style_data:
            style_data[key] = {
                "style": style_text,
                "delivery_date": delivery_date,
                "required_qty": 0,
            }

        style_data[key]["required_qty"] += qty

    print(
        "STYLE COUNT =",
        len(style_data),
    )
    # ========================================================
    # FIND PLAN CACHE
    #
    # 只建立一次
    # ========================================================

    plan_cache = build_plan_cache(date)

    # ========================================================
    # 找出 STYLE 對應的 LINE
    #
    # 完全不透過 PO / MPO / FTYSTYLE
    #
    # Plan：
    #     STYLE → 第一個 LINE
    # ========================================================
    style_lines = {}

    for style_key, data in style_data.items():
        style_text = data["style"]

        plan_line = find_line_for_style(style_text, plan_cache, )

        if line:
            plan_line = line

        if plan_line:
            style_lines[style_text] = plan_line

    # ========================================================
    # PLAN / ACTUAL CACHE
    # ========================================================

    plan_lines = set(
        style_lines.values()
    )

    plan_forecast_cache = (
        build_plan_forecast_cache(
            start_date=date,
            lines=plan_lines,
        )
    )

    actual_cache = (
        build_actual_capacity_cache(
            lines=plan_lines,
            date=date,
        )
    )

    # ========================================================
    # STYLE RISK
    # ========================================================

    result = []

    for data in style_data.values():
        print("[STYLE]", data["style"], "CRD =", data["delivery_date"], "CRD_QTY =", data["required_qty"], )


        style_text = data["style"]
        delivery_date = data["delivery_date"]
        required_qty = float(data["required_qty"])

        if required_qty <= 0:
            continue

        style_plans = plan_cache["style"].get(style_text, [], )

        style_lines_for_style = sorted({(getattr(p, "group_text", None) or "").strip() for p in style_plans if
            (getattr(p, "group_text", None) or "").strip()})

        print("[PLAN CHECK]", style_text, "CRD =", delivery_date, )

        for check_line in style_lines_for_style:
            line_plans = plan_forecast_cache.get(check_line, [], )

            style_plans = [p for p in line_plans if
                (str(getattr(p, "style_text", "") or "").strip() == style_text) and getattr(p, "plandate_date",
                    None) and getattr(p, "plandate_date", None) <= delivery_date]

            qty = sum(float(getattr(p, "planqty_int", 0) or 0) for p in style_plans)

            print("   ", check_line, "PLAN_COUNT =", len(style_plans), "PLAN_QTY =", qty, )


        if line:
            style_lines_for_style = [line]
        print("[STYLE LINE]", style_text, "CRD =", delivery_date, "LINES =", style_lines_for_style, )

        # ====================================================
        # PLAN
        # ====================================================

        if not plan_line:

            plan_completed_qty = 0

            plan_result = {
                "completed_qty": 0,
                "required_qty": round(
                    required_qty,
                    2,
                ),
                "completion_rate": 0,
                "status": "NO_LINE",
            }

            plan_risk = "UNKNOWN"

        else:
            plan_completed_qty = get_plan_completed_qty(line=plan_line, style=style_text, start_date=date,
                delivery_date=delivery_date, plan_cache=plan_forecast_cache, )

            if plan_completed_qty > required_qty:
                plan_completed_qty = required_qty

            plan_rate = (plan_completed_qty / required_qty if required_qty > 0 else 1)

            plan_result = {"completed_qty": round(plan_completed_qty, 2, ),
                "required_qty": round(cumulative_required_qty, 2, ), "crd_qty": round(required_qty, 2, ),
                "completion_rate": round(plan_rate * 100, 2, ), "status": "OK", }

            if plan_completed_qty < cumulative_required_qty:
                plan_risk = "HIGH"
            else:
                plan_risk = "LOW"

        # ====================================================
        # ACTUAL
        # ====================================================

        if not plan_line:

            actual_completed_qty = 0

            actual_result = {
                "completed_qty": 0,
                "required_qty": round(
                    required_qty,
                    2,
                ),
                "completion_rate": 0,
                "status": "NO_LINE",
            }

            actual_risk = "UNKNOWN"

        else:

            capacity = actual_cache.get(
                plan_line
            )

            if not capacity or (
                float(
                    capacity.get(
                        "daily_qty",
                        0,
                    )
                    or 0
                ) <= 0
            ):

                actual_completed_qty = 0

                actual_result = {
                    "completed_qty": 0,
                    "required_qty": round(
                        required_qty,
                        2,
                    ),
                    "completion_rate": 0,
                    "status": "NO_CAPACITY",
                }

                actual_risk = "UNKNOWN"

            else:
                actual_completed_qty = get_actual_completed_qty(line=plan_line, start_date=date,
                    delivery_date=delivery_date, actual_cache=actual_cache, )
                if actual_completed_qty > required_qty:
                    actual_completed_qty = required_qty

                actual_rate = (actual_completed_qty / required_qty if required_qty > 0 else 1)
                actual_result = {"completed_qty": round(actual_completed_qty, 2, ),
                    "required_qty": round(required_qty, 2, ), "crd_qty": round(required_qty, 2, ),
                    "completion_rate": round(actual_rate * 100, 2, ),
                    "daily_qty": (actual_cache.get(plan_line, {}).get("daily_qty", 0)), "status": "OK", }

                if actual_completed_qty < cumulative_required_qty:
                    actual_risk = "HIGH"
                else:
                    actual_risk = "LOW"

        # ====================================================
        # FINAL RISK
        #
        # Actual 優先
        # ====================================================

        if actual_risk == "HIGH":
            risk = "HIGH"

        elif plan_risk == "HIGH":
            risk = "HIGH"

        elif (
            actual_risk == "MEDIUM"
            or plan_risk == "MEDIUM"
        ):
            risk = "MEDIUM"

        elif (
            actual_risk == "LOW"
            or plan_risk == "LOW"
        ):
            risk = "LOW"

        else:
            risk = "UNKNOWN"

        # ====================================================
        # REASON
        # ====================================================

        if not plan_line:

            risk_reason = "NO_LINE"

        elif actual_result["status"] == "NO_CAPACITY":

            risk_reason = (
                "ACTUAL_CAPACITY_UNAVAILABLE"
            )

        elif (
            actual_risk == "HIGH"
            and plan_risk == "HIGH"
        ):

            risk_reason = (
                "PLAN_AND_ACTUAL_QTY_SHORT"
            )

        elif actual_risk == "HIGH":

            risk_reason = (
                "ACTUAL_QTY_BELOW_REQUIRED"
            )

        elif plan_risk == "HIGH":

            risk_reason = (
                "PLAN_QTY_BELOW_REQUIRED"
            )

        elif (
            actual_risk == "MEDIUM"
            or plan_risk == "MEDIUM"
        ):

            risk_reason = "TIGHT_DELIVERY"

        else:

            risk_reason = "ON_TRACK"

        # ====================================================
        # PLAN VS ACTUAL
        # ====================================================

        plan_vs_actual = (
            get_plan_vs_actual(
                plan_risk=plan_risk,
                actual_risk=actual_risk,
            )
        )

        # ====================================================
        # DELIVERY STATUS
        # ====================================================

        delivery_status = (
            get_delivery_status(
                risk
            )
        )

        # ====================================================
        # RESULT
        #
        # 現在一筆就是一個 STYLE + CRD
        # ====================================================
        print("[RISK]", style_text, "CRD =", delivery_date, "REQ =", required_qty, "PLAN =", plan_completed_qty,
            "ACTUAL =", actual_completed_qty, "PLAN_RISK =", plan_risk, "ACTUAL_RISK =", actual_risk, "RISK =", risk, )

        result.append({

            "style": style_text,

            "line": plan_line,

            "delivery_date": delivery_date,

            "required_qty": round(
                required_qty,
                2,
            ),

            "plan": {

                "completed_qty":
                    plan_result[
                        "completed_qty"
                    ],

                "required_qty":
                    plan_result[
                        "required_qty"
                    ],

                "completion_rate":
                    plan_result[
                        "completion_rate"
                    ],

                "risk": plan_risk,

                "status":
                    plan_result[
                        "status"
                    ],
            },

            "actual": {

                "completed_qty":
                    actual_result[
                        "completed_qty"
                    ],

                "required_qty":
                    actual_result[
                        "required_qty"
                    ],

                "completion_rate":
                    actual_result[
                        "completion_rate"
                    ],

                "daily_qty":
                    (
                        actual_cache
                        .get(plan_line, {})
                        .get("daily_qty", 0)
                        if plan_line
                        else 0
                    ),

                "risk": actual_risk,

                "status":
                    actual_result[
                        "status"
                    ],
            },

            "risk": risk,

            "risk_reason": risk_reason,

            "plan_vs_actual":
                plan_vs_actual,

            "delivery_status":
                delivery_status,
        })

    # ========================================================
    # SORT
    # ========================================================

    risk_order = {
        "HIGH": 0,
        "MEDIUM": 1,
        "UNKNOWN": 2,
        "LOW": 3,
    }

    result.sort(
        key=lambda x: (
            risk_order.get(
                x["risk"],
                9,
            ),
            x["delivery_date"]
            or date,
        )
    )

    # ========================================================
    # SUMMARY
    # ========================================================

    summary = {

        "high": sum(
            1
            for x in result
            if x["risk"] == "HIGH"
        ),

        "medium": sum(
            1
            for x in result
            if x["risk"] == "MEDIUM"
        ),

        "low": sum(
            1
            for x in result
            if x["risk"] == "LOW"
        ),

        "unknown": sum(
            1
            for x in result
            if x["risk"] == "UNKNOWN"
        ),

        "no_line": sum(
            1
            for x in result
            if x["risk_reason"]
            == "NO_LINE"
        ),

        "no_capacity": sum(
            1
            for x in result
            if x["risk_reason"]
            == "ACTUAL_CAPACITY_UNAVAILABLE"
        ),
    }

    # ========================================================
    # RETURN
    # ========================================================

    return {

        "query_date": date,

        "delivery_window": {
            "start": date,
            "end": end_date,
            "days": DELIVERY_WINDOW_DAYS,
        },

        "risk_count": len(result),

        "summary": summary,

        "orders": result[:limit],
    }
