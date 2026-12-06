# search/services/efficiency.py

from django.db.models import F, Sum, DecimalField, ExpressionWrapper

from pki.models import DialyFob


def get_efficiency(line, date):
    """
    查詢生產線效率。

    規則：
    1. 找出查詢日期以前最後一個有生產資料的日期
    2. 假日沒有資料時，自動使用上一個有資料的生產日
    3. 效率：
           Σ(qty_int × wkie_float)
           ---------------------- × 100
              Σ(wkhour_float)

    回傳：
        efficiency
        production_date
        data_status
    """

    if not line:
        return {
            "efficiency": 0.0,
            "found": False,
            "production_date": None,
            "data_status": "NO_LINE",
        }

    # =========================================================
    # 找查詢日期以前，最後一個有生產資料的日期
    # =========================================================

    last_record = (
        DialyFob.objects
        .filter(
            group_text=line,
            prod_date__lte=date,
        )
        .order_by("-prod_date")
        .first()
    )

    if not last_record:
        return {
            "efficiency": 0.0,
            "found": False,
            "production_date": None,
            "data_status": "NO_PRODUCTION",
        }

    # 最後一個實際有生產資料的日期
    production_date = last_record.prod_date

    # =========================================================
    # 查詢該生產日的全部資料
    # =========================================================

    qs = DialyFob.objects.filter(
        group_text=line,
        prod_date=production_date,
    )

    # =========================================================
    # 標準人工
    #
    # qty × IE車工
    # =========================================================

    standard_hours = qs.aggregate(
        total=Sum(
            ExpressionWrapper(
                F("qty_int") * F("wkie_float"),
                output_field=DecimalField(
                    max_digits=20,
                    decimal_places=4,
                ),
            )
        )
    )["total"]

    # =========================================================
    # 實際人工時
    # =========================================================

    actual_hours = qs.aggregate(
        total=Sum("wkhour_float")
    )["total"]

    # =========================================================
    # 沒有人工時
    # =========================================================

    if not actual_hours or actual_hours == 0:

        return {
            "efficiency": 0.0,
            "found": True,
            "production_date": production_date,
            "data_status": (
                "CURRENT"
                if production_date == date
                else "LATEST_AVAILABLE"
            ),
        }

    # =========================================================
    # 效率 %
    # =========================================================

    efficiency = (
        float(standard_hours or 0)
        / float(actual_hours)
        * 100
    )

    # =========================================================
    # 資料狀態
    # =========================================================

    if production_date == date:
        data_status = "CURRENT"
    else:
        data_status = "LATEST_AVAILABLE"

    # =========================================================
    # Result
    # =========================================================

    return {
        "efficiency": round(efficiency, 2),
        "found": True,

        # 真正的實際生產日期
        "production_date": production_date,

        # CURRENT / LATEST_AVAILABLE
        "data_status": data_status,
    }