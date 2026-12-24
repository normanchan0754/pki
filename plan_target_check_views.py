from django.apps import apps
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count, Max, Sum
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from .models import FactoryCalendar, Plan_erp, Layout
from .models.models_base import Factory
from .models.models_base import Customer
from .views_lean import calc_layout_list_summary


@staff_member_required
def plan_target_check_page(request):
    factories = list(
        Factory.objects.filter(belong_text="PKI")
        .values_list("name", flat=True).order_by("name")
    )
    months = list(
        Plan_erp.objects.exclude(planmon_text="")
        .values_list("planmon_text", flat=True).distinct().order_by("-planmon_text")[:4]
    )
    customers = list(
        Customer.objects.filter(used_bool=True)
        .values_list("name", flat=True).order_by("name")
    )
    return render(request, "plan/plan_target_check.html", {
        "factories": factories, "months": months, "customers": customers,
    })


@staff_member_required
@require_GET
def plan_target_check_api(request):
    factory = request.GET.get("factory", "").strip()
    months = [x.strip() for x in request.GET.getlist("month") if x.strip()]
    customer = request.GET.get("customer", "").strip()
    style_search = request.GET.get("style", "").strip()
    try:
        min_days = max(1, min(365, int(request.GET.get("min_days", "5"))))
    except (TypeError, ValueError):
        min_days = 5
    try:
        threshold = max(0.0, min(1000.0, float(request.GET.get("threshold", "10"))))
    except (TypeError, ValueError):
        threshold = 10.0

    eligible_factories = list(
        Factory.objects.filter(belong_text="PKI").values_list("name", flat=True)
    )
    qs = Plan_erp.objects.filter(planqty_int__gt=0, ftyname_text__in=eligible_factories)
    if factory:
        qs = qs.filter(ftyname_text=factory)
    if months:
        qs = qs.filter(planmon_text__in=months)
    if customer:
        qs = qs.filter(customer_text=customer)
    if style_search:
        from django.db.models import Q
        qs = qs.filter(Q(ftystyle_text__icontains=style_search) | Q(Similar_text__icontains=style_search))

    # 同款同一天按 FACTORY + GROUP 分開加總，不因不同 FTYSTYLE 而拆行。
    grouped = list(
        qs.values("ftyname_text", "group_text", "Similar_text", "plandate_date")
        .annotate(
            plan_qty=Sum("planqty_int"),
            similar_count=Count("Similar_text", distinct=True),
            customer_text=Max("customer_text"),
            planmon_text=Max("planmon_text"),
        )
        .order_by("ftyname_text", "group_text", "Similar_text", "plandate_date")
    )

    # 每個 FACTORY + GROUP + 同款，取最新計劃日期所使用的 FTYSTYLE 作代表。
    latest_style_rows = (
        Plan_erp.objects.filter(planqty_int__gt=0)
        .exclude(ftystyle_text="")
        .order_by("ftyname_text", "group_text", "Similar_text", "-plandate_date", "-ftystyle_text")
        .values("ftyname_text", "group_text", "Similar_text", "ftystyle_text", "plandate_date")
    )
    latest_ftystyle = {}
    for item in latest_style_rows.iterator():
        key = (item["ftyname_text"], item["group_text"], item["Similar_text"])
        if key not in latest_ftystyle:
            latest_ftystyle[key] = item["ftystyle_text"]

    line_model = apps.get_model("ai_production", "ProductionLineStyle")
    line_rows = line_model.objects.filter(
        fty_text__in={r["ftyname_text"] for r in grouped},
        Similar_text__in={r["Similar_text"] for r in grouped if r["Similar_text"]},
    ).values(
        "fty_text", "Similar_text", "line_name", "workers",
        "capacity_per_hour", "capacity_per_day", "capacity_per_dayOT", "ie_rate",
    )
    lines = {
        (x["fty_text"], x["Similar_text"], x["line_name"]): x for x in line_rows
    }

    setting_model = apps.get_model("ai_production", "StyleSchedulingSetting")
    ie_totals = {
        (x["fty_text"], x["Similar_text"]): x["IE"]
        for x in setting_model.objects.filter(
            fty_text__in={r["ftyname_text"] for r in grouped},
            Similar_text__in={r["Similar_text"] for r in grouped if r["Similar_text"]},
        ).values("fty_text", "Similar_text", "IE")
    }

    layout_cache = {}
    calendar_cache = {}
    rows = []
    for r in grouped:
        # 同一工廠、GROUP、日期若出現多個不同同款，整天排除。
        if r["similar_count"] > 1:
            continue
        fac, similar, group = r["ftyname_text"], r["Similar_text"], r["group_text"]
        line = lines.get((fac, similar, group))
        if not line or not r["plandate_date"]:
            continue
        day = r["plandate_date"]
        cal_key = (fac, day)
        if cal_key not in calendar_cache:
            cal = FactoryCalendar.objects.filter(factory_text=fac, work_date=day).first()
            if cal:
                calendar_cache[cal_key] = float(cal.total_hours)
            else:
                defaults = FactoryCalendar.default_for_date(day)
                calendar_cache[cal_key] = float(defaults["work_hours"] + defaults["ot_hours"]) if defaults["is_workday"] else 0.0
        hours = calendar_cache[cal_key]
        hourly = float(line["capacity_per_hour"] or 0)
        expected = hourly * hours
        qty = int(r["plan_qty"] or 0)
        diff = qty - expected
        ratio = diff / expected * 100 if expected else (100.0 if qty > 0 else 0.0)

        style = latest_ftystyle.get((fac, group, similar), "")
        if style not in layout_cache:
            layout = Layout.objects.filter(style_no=style).order_by("-update_date").first() if style else None
            if layout:
                summary = calc_layout_list_summary(layout)
                layout_cache[style] = {
                    "pcs_hour": summary["chinh_pcs_hour"],
                    "ie_pcs_hour": (
                        summary["ws_count"] / (summary["total_ie"] / 3600)
                        if summary["total_ie"] > 0 else 0
                    ),
                }
            else:
                layout_cache[style] = {"pcs_hour": 0, "ie_pcs_hour": 0}
        rows.append({
            "fac": fac, "group": group, "workers": line["workers"],
            "similar": similar, "ftystyle": style,
            "capacity_per_hour": hourly, "capacity_per_day": line["capacity_per_day"],
            "capacity_per_day_ot": line["capacity_per_dayOT"],
            "ie": float(ie_totals.get((fac, similar)) or 0),
            "ie_rate": float(line["ie_rate"] or 0),
            "efficiency_hour_qty": round(hourly * float(line["ie_rate"] or 0) / 100, 1),
            "layout_hour_capacity": layout_cache[style]["pcs_hour"],
            "plan_date": day.isoformat(), "work_hours": hours,
            "plan_qty": qty, "diff_qty": int(round(diff)), "diff_ratio": int(round(ratio)),
        })
    # 依 FILTER 設定的最少生產日期數，排除出現天數不足的同款（FACTORY + GROUP + 同款）。
    style_day_counts = {}
    for item in rows:
        style_key = (item["fac"], item["group"], item["similar"])
        style_day_counts.setdefault(style_key, set()).add(item["plan_date"])
    rows = [
        item for item in rows
        if len(style_day_counts[(item["fac"], item["group"], item["similar"])]) >= min_days
    ]

    # 同一 FACTORY + GROUP + 同款 + 計劃工作小時，取計劃目標數量的眾數。
    # 若眾數有並列，採用最早出現的數量；日期顯示該數量首次出現日期。
    buckets = {}
    for item in rows:
        key = (item["fac"], item["group"], item["similar"], item["work_hours"])
        buckets.setdefault(key, []).append(item)

    mode_rows = []
    for items in buckets.values():
        qty_counts = {}
        for item in items:
            qty_counts[item["plan_qty"]] = qty_counts.get(item["plan_qty"], 0) + 1
        max_count = max(qty_counts.values())
        mode_qtys = {qty for qty, count in qty_counts.items() if count == max_count}
        selected = min(
            (item for item in items if item["plan_qty"] in mode_qtys),
            key=lambda item: (item["plan_date"], item["plan_qty"]),
        )
        selected = dict(selected)
        selected["appearance_days"] = len(items)
        mode_rows.append(selected)

    rows = [x for x in mode_rows if abs(x["diff_ratio"]) > threshold]
    rows.sort(key=lambda x: (x["fac"], x["plan_date"], x["group"], x["similar"]))
    return JsonResponse({"rows": rows, "threshold": threshold}, json_dumps_params={"ensure_ascii": False})
