from .intents import is_valid_intent

from .services.line import get_line_info
from .services.production import get_production
from .services.efficiency import get_efficiency
from .services.attendance import get_attendance
from .services.delivery import get_delivery_risk
from .services.style import (
    get_style_info,
    get_style_production,
)
from .services.factory import get_factory_overview
from .services.line_exception import get_line_exceptions


def execute_line_exception(data):
    """
    找出最新生產日效率最低的生產線。
    """

    from datetime import date as dt_date

    query_date = resolve_date(data)

    # ---------------------------------------------------------
    # 找最新實際生產日
    # ---------------------------------------------------------

    from pki.models import DialyFob

    latest_actual = (
        DialyFob.objects
        .filter(
            prod_date__lte=query_date,
        )
        .order_by("-prod_date")
        .first()
    )

    if not latest_actual:
        return {
            "success": True,
            "intent": "LINE_EXCEPTION",
            "data": {
                "production_date": None,
                "limit": 10,
                "lines": [],
            },
        }

    production_date = latest_actual.prod_date

    # ---------------------------------------------------------
    # 找當天所有生產線
    # ---------------------------------------------------------

    lines = (
        DialyFob.objects
        .filter(
            prod_date=production_date,
        )
        .values_list(
            "group_text",
            flat=True,
        )
        .distinct()
    )

    lines = [
        line
        for line in lines
        if line
    ]

    # ---------------------------------------------------------
    # limit
    # ---------------------------------------------------------

    options = data.get("options") or {}

    limit = options.get("limit") or 10

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 10

    if limit <= 0:
        limit = 10

    # ---------------------------------------------------------
    # 效率最低 Top N
    # ---------------------------------------------------------

    result = get_line_exceptions(
        lines=lines,
        production_date=production_date,
        limit=limit,
    )

    return {
        "success": True,
        "intent": "LINE_EXCEPTION",
        "data": {
            "production_date": production_date,
            "limit": limit,
            "lines": result,
        },
    }
def execute_factory_overview(data):
    return {
        "success": True,
        "intent": "FACTORY_OVERVIEW",
        "data": get_factory_overview(
            date=resolve_date(data),
        ),
    }
def execute_search(intent_data):
    intent = intent_data.get("intent")

    if not is_valid_intent(intent):
        return {
            "success": False,
            "error": f"Unknown intent: {intent}",
        }

    handler = INTENT_HANDLERS.get(intent)

    if handler is None:
        return {
            "success": False,
            "error": f"Intent not implemented: {intent}",
        }

    try:
        return handler(intent_data)

    except Exception as e:
        return {
            "success": False,
            "intent": intent,
            "error": str(e),
        }



def execute_style_search(data):
    entities = data.get("entities", {})
    style = entities.get("style")

    if not style:
        return {
            "success": False,
            "intent": "STYLE_SEARCH",
            "error": "Style is required",
        }

    return {
        "success": True,
        "intent": "STYLE_SEARCH",
        "data": get_style_info(style),
    }


def execute_style_production(data):
    entities = data.get("entities", {})
    style = entities.get("style")

    if not style:
        return {
            "success": False,
            "intent": "STYLE_PRODUCTION",
            "error": "Style is required",
        }

    return {
        "success": True,
        "intent": "STYLE_PRODUCTION",
        "data": get_style_production(
            style=style,
            # date=resolve_date(data),
        ),
    }


def get_target_lines(data):
    entities = data.get("entities", {})

    lines = entities.get("lines")

    if lines:
        return lines

    line = entities.get("line")

    if line:
        return [line]

    return []

# ============================================================
# LINE DAILY STATUS
# ============================================================
def execute_line_daily_status(data):
    entities = data.get("entities", {})

    lines = entities.get("lines") or []

    date = resolve_date(data)

    metrics = (
        data.get("options", {})
        .get("metrics", [])
    )

    # 沒指定 metric
    # → 完整 Daily Status
    if not metrics:
        metrics = [
            "production",
            "efficiency",
            # "attendance",
            # "delivery",
        ]

    # =========================================================
    # 多條生產線
    # =========================================================

    if len(lines) > 1:

        result = {}

        for line in lines:

            line_result = {
                "line": line,
                "production": None,
                "efficiency": None,
            }

            if "production" in metrics:
                line_result["production"] = get_production(
                    line=line,
                    date=date,
                )

            if "efficiency" in metrics:
                line_result["efficiency"] = get_efficiency(
                    line=line,
                    date=date,
                )

            if "attendance" in metrics:
                line_result["attendance"] = get_attendance(
                    line=line,
                    date=date,
                )

            if "delivery" in metrics:
                line_result["delivery"] = get_delivery_risk(
                    line=line,
                    date=date,
                )

            result[line] = line_result

        return {
            "success": True,
            "intent": "LINE_DAILY_STATUS",
            "query_date": date,
            "data": result,
        }

    # =========================================================
    # 單條生產線
    # =========================================================

    line = entities.get("line")

    if not line:

        return {
            "success": False,
            "intent": "LINE_DAILY_STATUS",
            "error": "Line is required",
        }

    result = {
        "line": line,
        "query_date": date,
    }

    # =========================================================
    # Production
    # =========================================================

    if "production" in metrics:

        result["production"] = get_production(
            line=line,
            date=date,
        )

    # =========================================================
    # Efficiency
    # =========================================================

    if "efficiency" in metrics:

        result["efficiency"] = get_efficiency(
            line=line,
            date=date,
        )

    # =========================================================
    # Attendance
    # =========================================================

    if "attendance" in metrics:

        result["attendance"] = get_attendance(
            line=line,
            date=date,
        )

    # =========================================================
    # Delivery
    # =========================================================

    if "delivery" in metrics:

        result["delivery"] = get_delivery_risk(
            line=line,
            date=date,
        )

    return {
        "success": True,
        "intent": "LINE_DAILY_STATUS",
        "query_date": date,
        "data": result,
    }


# ============================================================
# LINE EFFICIENCY
# ============================================================

def execute_line_efficiency(data):
    entities = data.get("entities", {})

    lines = entities.get("lines") or []

    # ============================================
    # 多條生產線
    # ============================================

    if len(lines) > 1:
        result = {}

        for line in lines:
            result[line] = get_efficiency(
                line=line,
                date=resolve_date(data),
            )

        return {
            "success": True,
            "intent": "LINE_EFFICIENCY",
            "data": result,
        }

    # ============================================
    # 單條生產線
    # ============================================

    line = entities.get("line")

    if not line:
        return {
            "success": False,
            "error": "Line is required",
        }

    return {
        "success": True,
        "intent": "LINE_EFFICIENCY",
        "data": get_efficiency(
            line=line,
            date=resolve_date(data),
        ),
    }


# ============================================================
# LINE OUTPUT
# ============================================================

def execute_line_output(data):
    entities = data.get("entities", {})
    line = entities.get("line")

    if not line:
        return {
            "success": False,
            "intent": "LINE_OUTPUT",
            "error": "Line is required",
        }

    return {
        "success": True,
        "intent": "LINE_OUTPUT",
        "data": get_production(
            line=line,
            date=resolve_date(data),
        ),
    }


# ============================================================
# LINE ATTENDANCE
# ============================================================

def execute_line_attendance(data):
    entities = data.get("entities", {})
    line = entities.get("line")

    if not line:
        return {
            "success": False,
            "intent": "LINE_ATTENDANCE",
            "error": "Line is required",
        }

    return {
        "success": True,
        "intent": "LINE_ATTENDANCE",
        "data": get_attendance(
            line=line,
            date=resolve_date(data),
        ),
    }


# ============================================================
# DELIVERY RISK
# ============================================================

def execute_delivery_risk(data):

    print("========== DELIVERY RISK START ==========")
    print("DATA =", data)

    entities = data.get("entities", {})
    line = entities.get("line")
    style = entities.get("style")

    options = data.get("options", {})

    print("LINE =", line)
    print("STYLE =", style)
    print("OPTIONS =", options)
    print("BEFORE get_delivery_risk")

    result = get_delivery_risk(
        line=line,
        style=style,
        date=resolve_date(data),
        limit=options.get("limit") or 20,
    )

    print("AFTER get_delivery_risk")
    print("RESULT =", result)

    return {
        "success": True,
        "intent": "DELIVERY_RISK",
        "data": result,
    }


# ============================================================
# ORDER PROGRESS
# ============================================================

def execute_order_progress(data):
    return {
        "success": True,
        "intent": "ORDER_PROGRESS",
        "data": {},
    }


# ============================================================
# DATE
# ============================================================

def resolve_date(data):
    from datetime import date, timedelta

    time_data = data.get("time") or {}
    time_type = time_data.get("type", "today")

    if time_type == "today":
        return date.today()

    if time_type == "yesterday":
        return date.today() - timedelta(days=1)

    return date.today()

# ============================================================
# Intent Router
# ============================================================

INTENT_HANDLERS = {
    "LINE_DAILY_STATUS": execute_line_daily_status,
    "LINE_EFFICIENCY": execute_line_efficiency,
    "LINE_OUTPUT": execute_line_output,
    "LINE_ATTENDANCE": execute_line_attendance,

    "DELIVERY_RISK": execute_delivery_risk,
    "ORDER_PROGRESS": execute_order_progress,

    "STYLE_SEARCH": execute_style_search,
    "STYLE_PRODUCTION": execute_style_production,

    "FACTORY_OVERVIEW": execute_factory_overview,
    "LINE_EXCEPTION": execute_line_exception,
    # "CAPACITY_STATUS": execute_capacity_status,
    # "SCHEDULE_STATUS": execute_schedule_status,
    # "STYLE_PERFORMANCE": execute_style_performance,
}