from .efficiency import get_efficiency


def get_line_exceptions(lines, production_date=None, limit=10):
    """
    找出效率最低的生產線。

    規則：
    - 使用最新實際生產日
    - 取得每條線效率
    - efficiency 由低到高排序
    - 取最低 Top N
    """

    result = []

    for line in lines:

        if not line:
            continue

        efficiency_data = get_efficiency(
            line=line,
            date=production_date,
        )

        if not efficiency_data:
            continue

        efficiency = efficiency_data.get("efficiency")

        if efficiency is None:
            continue

        result.append({
            "line": line,
            "efficiency": efficiency,
        })

    # 效率最低 → 由小到大
    result.sort(
        key=lambda x: x["efficiency"]
    )

    return result[:limit]