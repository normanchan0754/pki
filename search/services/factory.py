from django.db.models import Sum

from pki.models import DialyFob, Plan_erp


def get_factory_overview(date=None):
    """
    Factory Overview

    日期邏輯：

    1. Actual：
       找查詢日期以前，最後一個真正存在的生產日期。

    2. Actual 對應 Plan：
       找 Actual Date 當天的排程，用來計算當日 Achievement。

    3. Latest Plan：
       找查詢日期以前，最後一個存在的排程日期。
       用來表示目前最新的排程負荷。

    注意：
       Actual Date 與 Latest Plan Date 不同不是異常。
       例如：
           Actual = 8/14
           Latest Plan = 8/15
       代表 8/15 的生產資料尚未回來。
    """

    if not date:
        from datetime import date as dt_date
        date = dt_date.today()

    # =========================================================
    # 1. 找出最近有實際生產資料的日期
    # =========================================================

    latest_actual = (
        DialyFob.objects
        .filter(prod_date__lte=date)
        .order_by("-prod_date")
        .first()
    )

    if not latest_actual:
        return {
            "success": True,
            "query_date": date,
            "latest_production_date": None,
            "production_output": 0,
            "production_plan": 0,
            "production_achievement": None,
            "line_count": 0,
            "latest_plan_date": None,
            "latest_plan": 0,
            "lines": [],
            "summary": {},
        }

    actual_date = latest_actual.prod_date

    # =========================================================
    # 2. 找出最新 Actual 的生產線
    # =========================================================

    line_names = (
        DialyFob.objects
        .filter(
            prod_date=actual_date,
        )
        .values_list(
            "group_text",
            flat=True,
        )
        .distinct()
    )

    lines = []

    # =========================================================
    # 3. 每條 LINE
    # =========================================================

    for line in line_names:

        if not line:
            continue

        line = str(line).strip()

        if not line:
            continue

        # -----------------------------------------------------
        # Actual
        # -----------------------------------------------------

        actual = (
            DialyFob.objects
            .filter(
                group_text=line,
                prod_date=actual_date,
            )
            .aggregate(
                total=Sum("qty_int")
            )
            .get("total")
            or 0
        )

        actual = float(actual)

        # -----------------------------------------------------
        # Actual Date 對應的 Plan
        #
        # 用來計算當日 Achievement
        # -----------------------------------------------------

        actual_plan = (
            Plan_erp.objects
            .filter(
                group_text=line,
                plandate_date=actual_date,
            )
            .aggregate(
                total=Sum("planqty_int")
            )
            .get("total")
            or 0
        )

        actual_plan = float(actual_plan)

        # -----------------------------------------------------
        # Achievement
        # -----------------------------------------------------

        achievement = None

        if actual_plan > 0:
            achievement = (
                actual / actual_plan
            ) * 100

        # -----------------------------------------------------
        # 最新 Plan
        #
        # 不一定等於 Actual Date
        # -----------------------------------------------------

        latest_plan_record = (
            Plan_erp.objects
            .filter(
                group_text=line,
                plandate_date__lte=date,
            )
            .order_by("-plandate_date")
            .first()
        )

        if latest_plan_record:

            latest_plan_date = (
                latest_plan_record.plandate_date
            )

            latest_plan = (
                Plan_erp.objects
                .filter(
                    group_text=line,
                    plandate_date=latest_plan_date,
                )
                .aggregate(
                    total=Sum("planqty_int")
                )
                .get("total")
                or 0
            )

            latest_plan = float(latest_plan)

        else:

            latest_plan_date = None
            latest_plan = 0

        # -----------------------------------------------------
        # Status
        # -----------------------------------------------------

        if achievement is None:

            status = "NO_ACTUAL_PLAN"

        elif achievement < 80:

            status = "LOW_ACHIEVEMENT"

        elif achievement < 100:

            status = "BELOW_PLAN"

        else:

            status = "ON_TARGET"

        lines.append({
            "line": line,

            "production_date": actual_date,

            "output": round(
                actual,
                2,
            ),

            "production_plan": round(
                actual_plan,
                2,
            ),

            "achievement": (
                round(
                    achievement,
                    2,
                )
                if achievement is not None
                else None
            ),

            "latest_plan_date": latest_plan_date,

            "latest_plan": round(
                latest_plan,
                2,
            ),

            "status": status,
        })

    # =========================================================
    # 4. 工廠最新 Actual
    # =========================================================

    production_output = sum(
        item["output"]
        for item in lines
    )

    production_plan = sum(
        item["production_plan"]
        for item in lines
    )

    # =========================================================
    # 5. 工廠 Actual Achievement
    #
    # Actual Date 對應 Actual Date Plan
    # =========================================================

    if production_plan > 0:

        production_achievement = (
            production_output /
            production_plan
        ) * 100

    else:

        production_achievement = None

    # =========================================================
    # 6. 找工廠最新 Plan Date
    #
    # 不一定跟 Actual Date 一樣
    # =========================================================

    latest_plan_record = (
        Plan_erp.objects
        .filter(
            plandate_date__lte=date,
        )
        .order_by("-plandate_date")
        .first()
    )

    if latest_plan_record:

        latest_plan_date = (
            latest_plan_record.plandate_date
        )

        latest_plan = (
            Plan_erp.objects
            .filter(
                plandate_date=latest_plan_date,
            )
            .aggregate(
                total=Sum("planqty_int")
            )
            .get("total")
            or 0
        )

        latest_plan = float(latest_plan)

    else:

        latest_plan_date = None
        latest_plan = 0

    # =========================================================
    # 7. Summary
    # =========================================================

    low_achievement_lines = [
        item
        for item in lines
        if item["status"] == "LOW_ACHIEVEMENT"
    ]

    below_plan_lines = [
        item
        for item in lines
        if item["status"] == "BELOW_PLAN"
    ]

    no_plan_lines = [
        item
        for item in lines
        if item["status"] == "NO_ACTUAL_PLAN"
    ]

    # =========================================================
    # 8. Factory Overview
    # =========================================================

    return {
        "success": True,

        "query_date": date,

        # -----------------------------------------------------
        # 最新實際生產
        # -----------------------------------------------------

        "latest_production_date": actual_date,

        "production_output": round(
            production_output,
            2,
        ),

        # -----------------------------------------------------
        # 最新實際日期對應的 Plan
        # -----------------------------------------------------

        "production_plan": round(
            production_plan,
            2,
        ),

        "production_achievement": (
            round(
                production_achievement,
                2,
            )
            if production_achievement is not None
            else None
        ),

        # -----------------------------------------------------
        # 生產線
        # -----------------------------------------------------

        "line_count": len(lines),

        # -----------------------------------------------------
        # 最新排程
        # -----------------------------------------------------

        "latest_plan_date": latest_plan_date,

        "latest_plan": round(
            latest_plan,
            2,
        ),

        # -----------------------------------------------------
        # Summary
        # -----------------------------------------------------

        "summary": {
            "low_achievement_lines": len(
                low_achievement_lines
            ),

            "below_plan_lines": len(
                below_plan_lines
            ),

            "no_plan_lines": len(
                no_plan_lines
            ),
        },

        # -----------------------------------------------------
        # LINE 詳細資料
        # -----------------------------------------------------

        "lines": lines,
    }