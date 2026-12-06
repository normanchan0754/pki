# search/services/production.py

from django.db.models import Sum

from pki.models import DialyFob, Plan_erp


def get_production(line=None, date=None):
    """
    Production data service.

    Actual:
        找查詢日期以前最後一個有 DialyFob 資料的日期。

    Plan:
        找查詢日期以前最後一個有 Plan_erp 資料的日期。

    Achievement:
        Actual Date == Plan Date 時才計算。
    """

    if not line:
        return {
            "output": 0,
            "plan": 0,
            "achievement": None,
            "production_date": None,
            "plan_date": None,
            "data_status": "NO_LINE",
        }

    # ========================================================
    # 1. 找最後有效的 Actual Date
    # ========================================================

    actual_record = (
        DialyFob.objects
        .filter(
            group_text=line,
            prod_date__lte=date,
        )
        .order_by("-prod_date")
        .first()
    )

    if actual_record:

        production_date = actual_record.prod_date

        output = (
            DialyFob.objects
            .filter(
                group_text=line,
                prod_date=production_date,
            )
            .aggregate(
                total=Sum("qty_int")
            )["total"] or 0
        )

        output = float(output)

    else:

        production_date = None
        output = 0

    # ========================================================
    # 2. 找最後有效的 Plan Date
    # ========================================================

    plan_record = (
        Plan_erp.objects
        .filter(
            group_text=line,
            plandate_date__lte=date,
        )
        .order_by("-plandate_date")
        .first()
    )

    if plan_record:

        plan_date = plan_record.plandate_date

        plan = (
            Plan_erp.objects
            .filter(
                group_text=line,
                plandate_date=plan_date,
            )
            .aggregate(
                total=Sum("planqty_int")
            )["total"] or 0
        )

        plan = float(plan)

    else:

        plan_date = None
        plan = 0

    # ========================================================
    # 3. Achievement
    #
    # 必須是同一天的 Actual / Plan
    # ========================================================

    achievement = None

    if (
        production_date
        and plan_date
        and production_date == plan_date
        and plan > 0
    ):
        achievement = (
            output / plan
        ) * 100

    # ========================================================
    # 4. Data Status
    # ========================================================

    if not production_date:
        data_status = "NO_PRODUCTION"

    elif production_date == date:
        data_status = "CURRENT"

    else:
        data_status = "LATEST_AVAILABLE"

    # ========================================================
    # 5. Result
    # ========================================================

    return {
        "output": round(output, 2),
        "plan": round(plan, 2),

        "achievement": (
            round(achievement, 2)
            if achievement is not None
            else None
        ),

        "production_date": production_date,
        "plan_date": plan_date,

        "data_status": data_status,
    }