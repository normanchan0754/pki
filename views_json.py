from django.http import JsonResponse
# from .models.models_pki01 import Polist, Fcs_Dialy, UNPlAN, Plan_erp, PO_prog_cal, DialyFob,
# Notes_trace,PlAN_FOB,PROC_prog
from .models.models_pki01 import *
from .models.models_base import Events, Holiday, Factory
from django.db.models.functions import Round, Rank
from .myunit import *
from datetime import datetime, date
from dateutil.relativedelta import relativedelta
from django.core import serializers
from django.db.models import Q, F, Sum, Count, Avg, IntegerField, FloatField, ExpressionWrapper, \
    Window
from .genrpt_planfilldown import dygen_planfilldown  # 產生充絨機計劃
from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from collections import defaultdict
import json

from django.db.models import Sum, F, ExpressionWrapper, FloatField, Min, Max, Avg, Count
from collections import defaultdict
from django.http import JsonResponse
from .CAPACITY_Evaluate import *

import re
from urllib.parse import urlencode
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
# 不让前端任意指定 Django view；只开放允许显示的 JSON API
TABLE_APIS = {"hanging_qty": "pkiapp:hanging_qty_json", "progress": "pkiapp:json_poprog_cal2",
    "podone": "pkiapp:json_podone", "worst": "pkiapp:json_ftykpi_factory_trend", }
def jsondashboard(request):
    print("========== JSON DASHBOARD ==========")
    print("GET =", request.GET)
    report = request.GET.get("report")
    print("REPORT =", report)

    name = request.GET.get("name", "hanging_qty")
    # 应该取一样的名称，就不用DICT了
    api_name = TABLE_APIS.get(name)
    if not api_name:
        raise Http404("未知的表格类型")

    table_id = request.GET.get("table_id", "dynamic-table")
    # 防止 table id 被注入到 HTML
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", table_id):
        raise Http404("不合法的 table_id")

    # 只把 JSON API 真正需要的参数传给该 API
    api_params = request.GET.copy()
    for key in ["name", "table_id", "factory", "title"]:
        api_params.pop(key, None)

    if name == "hanging_qty":
        api_params.setdefault("fac", "A")

    elif name == "progress":
        api_params.setdefault("fac", "A")
        api_params.setdefault("lt", 15)
        api_params.setdefault("hide_zero", 1)

    elif name == "podone":
        api_params.setdefault("key", "")

    api_url = reverse(api_name)

    if api_params:
        api_url = f"{api_url}?{urlencode(api_params, doseq=True)}"

    table = {"id": table_id, "factory": request.GET.get("factory", ""),
        "title": request.GET.get("title", "DATA LIST"), "url": api_url, }
    print(api_url, '#' * 50)  # table,
    return render(request, "jsondashboard.html", {"table": table, })
def jsondashboard3f(request):
    base_name = request.GET.get("name", "hanging_qty")
    base_table_id = request.GET.get("table_id", "hanging")
    base_factory = request.GET.get("factory", "")
    title = request.GET.get("title", "DATA LIST")
    filtertype = request.GET.get("filtertype", "HANGING")

    # 应该取一样的名称，就不用DICT了
    api_name = TABLE_APIS.get(base_name)
    if not api_name:
        raise Http404("未知的表格类型")

    tables = []

    for suffix in ("A", "B", "C"):
        tables.append({# 前端识别名称：hanging_qtya / hanging_qtyb / hanging_qtyc
            "name": f"{base_name}{suffix}", # 实际 table id：hanginga / hangingb / hangingc
            "id": f"{base_table_id}{suffix}", # 显示文字：faca / facb / facc
            "factory": f"{base_factory}{suffix}", "title": title, # 实际 JSON 数据来源
            # 如果 hanging_qty_json 使用 fac=A/B/C：
            "url": (f"{reverse(api_name)}?"
                    f"{urlencode({'fac': suffix.upper(), 'filtertype': filtertype})}"), })

    return render(request, "jsondashboard3f.html", {"tables": tables, })
def json_ftykpi(request):
    # flat=True 保持原樣
    fty_list = list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))
    # 核心查詢：過去 7 天的數據
    weekly_active_qs = DialyFob.objects.filter(fty_text__in=fty_list).past_active_days(7)

    # 🚀 優化 1：用一次聚合同時拿到最大日期，減少一次資料庫查詢
    date_info = weekly_active_qs.aggregate(max_date=Max('prod_date'))
    today = date_info['max_date']

    data = {"Efficiency": {}}

    if today:
        today_qs = weekly_active_qs.filter(prod_date=today)

        # ==========================================================================
        # 1 & 2. 當天基礎數據 (各廠與全廠)
        # ==========================================================================
        fty_raw_list = today_qs.values('fty_text').annotate(
            efficiency=ExpressionWrapper(Sum(F('wkie_float') * F('qty_int')) / Sum('wkhour_float'),
                                         output_field=FloatField()),
            hourly_fob=ExpressionWrapper(Sum(F('fob_float')) / Sum('hour_int'),
                                         output_field=FloatField()),
            hourly_cmt=ExpressionWrapper(Sum(F('cmt_float')) / Sum('hour_int'),
                                         output_field=FloatField()),
            total_qty=Sum('qty_int')).order_by()

        all_raw = today_qs.aggregate(
            efficiency=ExpressionWrapper(Sum(F('wkie_float') * F('qty_int')) / Sum('wkhour_float'),
                                         output_field=FloatField()),
            hourly_fob=ExpressionWrapper(Sum(F('fob_float')) / Sum('hour_int'),
                                         output_field=FloatField()),
            hourly_cmt=ExpressionWrapper(Sum(F('cmt_float')) / Sum('hour_int'),
                                         output_field=FloatField()), total_qty=Sum('qty_int'))

        # 當天各線效率排名
        group_efficiency_list = list(
            today_qs.filter(qty_int__gt=0).values('fty_text', 'group_text').annotate(
                eff=ExpressionWrapper(Sum(F('wkie_float') * F('qty_int')) / Sum('wkhour_float'),
                                      output_field=FloatField()),
                style_display=Min('ftystyle_text')).order_by('eff'))
        def format_last_place_dict(group_list, index, show_fty=False):
            if len(group_list) > index:
                item = group_list[index]
                group_name = item['group_text']
                if show_fty:
                    group_name = f"{item['fty_text']}-{group_name}"
                return {"group": group_name, "style": item['style_display'] or "-",
                    "eff": f"{round((item['eff'] or 0) * 100)}%"}
            return {"group": "-", "style": "-", "eff": "-"}
        alldg_qs = (work_order.objects.filter(ftyname_text__in=fty_list,
                                              created_date__gt=datetime.now() - timedelta(
                                                  days=60)).aggregate(
            dg_qty=Sum(F('qcqty_int') - F('goodqty_int'))))
        total_dg_qty = alldg_qs['dg_qty']

        # 建立 ALL 資料
        data["Efficiency"]["ALL"] = {"Efficiency": round((all_raw["efficiency"] or 0) * 100),
            "FOB": round(all_raw["hourly_fob"] or 0, 2),
            "CMT": round(all_raw["hourly_cmt"] or 0, 2), "QTY": all_raw["total_qty"] or 0,
            "DG": total_dg_qty or 0,
            "LAST 1": format_last_place_dict(group_efficiency_list, 0, show_fty=True),
            "LAST 2": format_last_place_dict(group_efficiency_list, 1, show_fty=True),
            "LAST 3": format_last_place_dict(group_efficiency_list, 2, show_fty=True), }

        dg_qs = (work_order.objects.filter(ftyname_text__in=fty_list,
                                           created_date__gt=datetime.now() - timedelta(
                                               days=60)).values('ftyname_text').annotate(
            dg_qty=Sum(F('qcqty_int') - F('goodqty_int'))))
        dg_dict = {row['ftyname_text']: row['dg_qty'] or 0 for row in dg_qs}
        # 各分廠資料歸類
        groups_by_fty = defaultdict(list)
        for g in group_efficiency_list:
            groups_by_fty[g['fty_text']].append(g)

        # 🚀 優化 2：利用 Python dict comprehension 直接建立排序好的字典，代替原本大段的 Key 排序重組
        sorted_efficiency = {"ALL": data["Efficiency"]["ALL"]}
        for fty in sorted(fty_raw_list, key=lambda x: x['fty_text']):
            fty_name = fty['fty_text']
            fty_groups = groups_by_fty[fty_name]
            sorted_efficiency[fty_name] = {"Efficiency": round((fty["efficiency"] or 0) * 100),
                "FOB": round(fty["hourly_fob"] or 0, 2), "CMT": round(fty["hourly_cmt"] or 0, 2),
                "QTY": fty["total_qty"] or 0, "DG": dg_dict.get(fty_name, 0),  # 新增
                "LAST 1": format_last_place_dict(fty_groups, 0),
                "LAST 2": format_last_place_dict(fty_groups, 1),
                "LAST 3": format_last_place_dict(fty_groups, 2), }
        data["Efficiency"] = sorted_efficiency

    # ==============================================================================
    # 📅 核心基礎日期配置 (確保 B 與 C 報表都能共用此定義)
    # ==============================================================================
    dates_list = list(
        weekly_active_qs.values_list('prod_date', flat=True).distinct().order_by('prod_date'))
    dates_str_list = [d.strftime('%m/%d') for d in dates_list]
    num_days = len(dates_str_list) or 1

    # ==============================================================================
    # B. 全廠與各客戶過去 7 天趨勢統計 (含 7 天平均值) -> 補回並優化
    # ==============================================================================
    trend_final = {"dates": dates_str_list,
        "efficiency": defaultdict(lambda: {"num": 0, "den": 0, "daily": {}}),
        "quantity": defaultdict(lambda: {"total": 0, "daily": {}}),
        "line_count": defaultdict(lambda: {"total": 0, "daily": {}})}

    # 1. 處理客戶每日數據
    cst_daily_raw = weekly_active_qs.values('CSTNAME', 'prod_date').annotate(
        num=Sum(F('wkie_float') * F('qty_int')), den=Sum('wkhour_float'), qty=Sum('qty_int'),
        lines=Count('group_text', distinct=True))

    for row in cst_daily_raw:
        cst = row['CSTNAME'] or "未知客戶"
        d_str = row['prod_date'].strftime('%m/%d')

        trend_final["efficiency"][cst]["num"] += (row['num'] or 0)
        trend_final["efficiency"][cst]["den"] += (row['den'] or 0)
        trend_final["quantity"][cst]["total"] += (row['qty'] or 0)
        trend_final["line_count"][cst]["total"] += (row['lines'] or 0)

        eff_val = round(((row['num'] or 0) / (row['den'] or 1)) * 100)
        trend_final["efficiency"][cst]["daily"][d_str] = f"{eff_val}%"
        trend_final["quantity"][cst]["daily"][d_str] = row['qty'] or 0
        trend_final["line_count"][cst]["daily"][d_str] = row['lines'] or 0

    # 2. 處理全廠 (ALL) 每日數據
    all_daily_raw = weekly_active_qs.values('prod_date').annotate(
        num=Sum(F('wkie_float') * F('qty_int')), den=Sum('wkhour_float'), qty=Sum('qty_int'),
        lines=Count('group_text', distinct=True))

    for row in all_daily_raw:
        d_str = row['prod_date'].strftime('%m/%d')
        trend_final["efficiency"]["ALL"]["num"] += (row['num'] or 0)
        trend_final["efficiency"]["ALL"]["den"] += (row['den'] or 0)
        trend_final["quantity"]["ALL"]["total"] += (row['qty'] or 0)
        trend_final["line_count"]["ALL"]["total"] += (row['lines'] or 0)

        eff_val = round(((row['num'] or 0) / (row['den'] or 1)) * 100)
        trend_final["efficiency"]["ALL"]["daily"][d_str] = f"{eff_val}%"
        trend_final["quantity"]["ALL"]["daily"][d_str] = row['qty'] or 0
        trend_final["line_count"]["ALL"]["daily"][d_str] = row['lines'] or 0

    # 3. 格式化 B 報表最終回傳 JSON
    report_data = {"dates": dates_str_list, "efficiency": {}, "quantity": {}, "line_count": {}}
    for metric in ["efficiency", "quantity", "line_count"]:
        for cst, v in trend_final[metric].items():
            if metric == "efficiency":
                avg_val = f"{round((v['num'] / (v['den'] or 1)) * 100)}%" if v['num'] > 0 else "-"
            elif metric == "quantity":
                avg_val = f"{round(v['total'] / num_days):,}"
            else:  # line_count
                avg_val = f"{round(v['total'] / num_days, 1)}"

            report_data[metric][cst] = {"avg": avg_val,
                "daily": {d: v["daily"].get(d, "-" if metric == "efficiency" else 0) for d in
                          dates_str_list}}

    # 💡 補回丟失的賦值！
    data["TrendReport"] = report_data

    # ==============================================================================
    # C. 全廠與各廠過去 7 天每日指標趨勢 (🚀 重大效能優化版)
    # ==============================================================================
    # 1. 撈出「工廠、每日」的聚合數據
    fty_daily_summary = weekly_active_qs.values('fty_text', 'prod_date').annotate(
        num=Sum(F('wkie_float') * F('qty_int')), den=Sum('wkhour_float'), fob_sum=Sum('fob_float'))

    # 2. 撈出「全廠、每日」的聚合數據
    all_daily_summary = weekly_active_qs.values('prod_date').annotate(
        num=Sum(F('wkie_float') * F('qty_int')), den=Sum('wkhour_float'), fob_sum=Sum('fob_float'))

    # 3. 利用 DB 直接篩選符合加班條件的線，避免拉回 Python 算大循環
    overtime_qs = weekly_active_qs.values('fty_text', 'group_text', 'prod_date').annotate(
        wk_avg=Avg('sewingworker_int'), wkhrs_sum=Sum('wkhour_float')).filter(wk_avg__gt=0,
        wkhrs_sum__gt=F('wk_avg') * 8.5)

    ot_summary = defaultdict(lambda: defaultdict(int))
    for row in overtime_qs:
        d_str = row['prod_date'].strftime('%m/%d')
        ot_summary[row['fty_text']][d_str] += 1
        ot_summary["ALL"][d_str] += 1

    # 4. 初始化結構
    factory_trend_data = {"efficiency_num": defaultdict(lambda: defaultdict(float)),
        "efficiency_den": defaultdict(lambda: defaultdict(float)),
        "fob_total": defaultdict(lambda: defaultdict(float)), "efficiency_final": defaultdict(dict),
        "fob_final": defaultdict(dict), "overtime_final": defaultdict(dict)}

    for row in fty_daily_summary:
        fty = row['fty_text'] or "未知廠"
        d_str = row['prod_date'].strftime('%m/%d')
        factory_trend_data["efficiency_num"][fty][d_str] = row['num'] or 0
        factory_trend_data["efficiency_den"][fty][d_str] = row['den'] or 0
        factory_trend_data["fob_total"][fty][d_str] = row['fob_sum'] or 0

    for row in all_daily_summary:
        d_str = row['prod_date'].strftime('%m/%d')
        factory_trend_data["efficiency_num"]["ALL"][d_str] = row['num'] or 0
        factory_trend_data["efficiency_den"]["ALL"][d_str] = row['den'] or 0
        factory_trend_data["fob_total"]["ALL"][d_str] = row['fob_sum'] or 0

    # 5. 封裝最終 C 報表資料
    all_fty_keys = set(factory_trend_data["efficiency_num"].keys()) | {"ALL"}

    for fty in all_fty_keys:
        fty_total_num = sum(factory_trend_data["efficiency_num"][fty].values())
        fty_total_den = sum(factory_trend_data["efficiency_den"][fty].values()) or 1

        factory_trend_data["efficiency_final"][fty] = {
            "avg": f"{round((fty_total_num / fty_total_den) * 100)}%" if fty_total_num > 0 else "-",
            "daily": {
                d: f"{round((factory_trend_data['efficiency_num'][fty].get(d, 0) / (factory_trend_data['efficiency_den'][fty].get(d, 1) or 1)) * 100)}%" if
                factory_trend_data['efficiency_num'][fty].get(d, 0) > 0 else "-" for d in
                dates_str_list}}

        fty_total_fob = sum(factory_trend_data["fob_total"][fty].values())
        factory_trend_data["fob_final"][fty] = {
            "avg": f"${round(fty_total_fob / num_days):,}" if fty_total_fob > 0 else "$0",
            "daily": {d: f"${round(factory_trend_data['fob_total'][fty].get(d, 0)):,}" for d in
                      dates_str_list}}

        fty_total_ot = sum(ot_summary[fty].values())
        factory_trend_data["overtime_final"][fty] = {"avg": f"{round(fty_total_ot / num_days, 1)}",
            "daily": {d: ot_summary[fty].get(d, 0) for d in dates_str_list}}

    # ==============================================================================
    # 6. 落後 10 條線趨勢 (僅對這 10 條線獨立精確查詢，速度最快)
    # ==============================================================================
    worst_lines_trend = {}
    if 'group_efficiency_list' in locals() and group_efficiency_list:
        worst_10_lines_qs = group_efficiency_list[:10]
        worst_identifiers = [(item['fty_text'], item['group_text']) for item in worst_10_lines_qs]

        worst_daily_raw = weekly_active_qs.filter(
            fty_text__in=[x[0] for x in worst_identifiers]).values('fty_text', 'group_text',
                                                                   'prod_date').annotate(
            num=Sum(F('wkie_float') * F('qty_int')), den=Sum('wkhour_float'))

        worst_data_map = defaultdict(dict)
        for row in worst_daily_raw:
            k = f"{row['fty_text']}-{row['group_text']}"
            d_str = row['prod_date'].strftime('%m/%d')
            eff = round((row['num'] or 0) / (row['den'] or 1) * 100) if row['num'] else 0
            worst_data_map[k][d_str] = f"{eff}%"

        for item in worst_10_lines_qs:
            line_key = f"{item['fty_text']}-{item['group_text']}"
            worst_lines_trend[line_key] = {"avg": f"{round((item['eff'] or 0) * 100)}%",
                "daily": {d: worst_data_map[line_key].get(d, "-") for d in dates_str_list}}

    data["FactoryTrendReport"] = {"dates": dates_str_list,
        "efficiency": dict(factory_trend_data["efficiency_final"]),
        "fob": dict(factory_trend_data["fob_final"]),
        "overtime_lines": dict(factory_trend_data["overtime_final"]),
        "worst_10_lines": worst_lines_trend}
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False,
                                                             'ensure_ascii': False, })  # OK 9/25
    # 0:35
# 將上面拆開
def json_ftykpi_efficiency(request):
    # flat=True 保持原樣
    fty_list = list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))

    # 核心查詢：過去 7 天的數據
    weekly_active_qs = (DialyFob.objects.filter(fty_text__in=fty_list).past_active_days(7))

    # 用一次聚合同時拿到最大日期
    date_info = weekly_active_qs.aggregate(max_date=Max('prod_date'))
    today = date_info['max_date']

    data = {"Efficiency": {}}

    if today:
        today_qs = weekly_active_qs.filter(prod_date=today)

        # ==========================================================================
        # 1 & 2. 當天基礎數據 (各廠與全廠)
        # ==========================================================================
        fty_raw_list = (today_qs.values('fty_text').annotate(
            efficiency=ExpressionWrapper(Sum(F('wkie_float') * F('qty_int')) / Sum('wkhour_float'),
                output_field=FloatField()),
            hourly_fob=ExpressionWrapper(Sum(F('fob_float')) / Sum('hour_int'),
                output_field=FloatField()),
            hourly_cmt=ExpressionWrapper(Sum(F('cmt_float')) / Sum('hour_int'),
                output_field=FloatField()), total_qty=Sum('qty_int')).order_by())

        all_raw = today_qs.aggregate(
            efficiency=ExpressionWrapper(Sum(F('wkie_float') * F('qty_int')) / Sum('wkhour_float'),
                output_field=FloatField()),
            hourly_fob=ExpressionWrapper(Sum(F('fob_float')) / Sum('hour_int'),
                output_field=FloatField()),
            hourly_cmt=ExpressionWrapper(Sum(F('cmt_float')) / Sum('hour_int'),
                output_field=FloatField()), total_qty=Sum('qty_int'))

        # ==========================================================================
        # 3. 當天各線效率排名
        # ==========================================================================
        group_efficiency_list = list(
            today_qs.filter(qty_int__gt=0).values('fty_text', 'group_text').annotate(
                eff=ExpressionWrapper(Sum(F('wkie_float') * F('qty_int')) / Sum('wkhour_float'),
                    output_field=FloatField()), style_display=Min('ftystyle_text')).order_by('eff'))
        def format_last_place_dict(group_list, index, show_fty=False):
            if len(group_list) > index:
                item = group_list[index]

                group_name = item['group_text']

                if show_fty:
                    group_name = (f"{item['fty_text']}-"
                                  f"{group_name}")

                return {"group": group_name, "style": (item['style_display'] or "-"),
                    "eff": (f"{round((item['eff'] or 0) * 100)}%")}

            return {"group": "-", "style": "-", "eff": "-"}
        # ==========================================================================
        # 4. ALL DG
        # ==========================================================================
        alldg_qs = (work_order.objects.filter(ftyname_text__in=fty_list,
            created_date__gt=(datetime.now() - timedelta(days=60))).aggregate(
            dg_qty=Sum(F('qcqty_int') - F('goodqty_int'))))

        total_dg_qty = alldg_qs['dg_qty']

        # ==========================================================================
        # 5. ALL 資料
        # ==========================================================================
        data["Efficiency"]["ALL"] = {"Efficiency": round((all_raw["efficiency"] or 0) * 100),
            "FOB": round(all_raw["hourly_fob"] or 0, 2),
            "CMT": round(all_raw["hourly_cmt"] or 0, 2), "QTY": all_raw["total_qty"] or 0,
            "DG": total_dg_qty or 0,
            "LAST 1": format_last_place_dict(group_efficiency_list, 0, show_fty=True),
            "LAST 2": format_last_place_dict(group_efficiency_list, 1, show_fty=True),
            "LAST 3": format_last_place_dict(group_efficiency_list, 2, show_fty=True), }

        # ==========================================================================
        # 6. 各廠 DG
        # ==========================================================================
        dg_qs = (work_order.objects.filter(ftyname_text__in=fty_list,
            created_date__gt=(datetime.now() - timedelta(days=60))).values('ftyname_text').annotate(
            dg_qty=Sum(F('qcqty_int') - F('goodqty_int'))))

        dg_dict = {row['ftyname_text']: row['dg_qty'] or 0 for row in dg_qs}

        # ==========================================================================
        # 7. 各分廠資料歸類
        # ==========================================================================
        groups_by_fty = defaultdict(list)

        for g in group_efficiency_list:
            groups_by_fty[g['fty_text']].append(g)

        # ==========================================================================
        # 8. 建立排序好的 Efficiency
        # ==========================================================================
        sorted_efficiency = {"ALL": data["Efficiency"]["ALL"]}

        for fty in sorted(fty_raw_list, key=lambda x: x['fty_text']):
            fty_name = fty['fty_text']

            fty_groups = groups_by_fty[fty_name]

            sorted_efficiency[fty_name] = {"Efficiency": round((fty["efficiency"] or 0) * 100),
                "FOB": round(fty["hourly_fob"] or 0, 2), "CMT": round(fty["hourly_cmt"] or 0, 2),
                "QTY": fty["total_qty"] or 0, "DG": dg_dict.get(fty_name, 0),
                "LAST 1": format_last_place_dict(fty_groups, 0),
                "LAST 2": format_last_place_dict(fty_groups, 1),
                "LAST 3": format_last_place_dict(fty_groups, 2), }

        data["Efficiency"] = sorted_efficiency

    return JsonResponse(data, safe=False,
        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_ftykpi_trend(request):
    report = request.GET.get("report", "all")
    print("REPORT #####################################ftykpi_trend", report)
    fty_list = list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))

    # 核心查詢：過去 7 天的數據
    weekly_active_qs = (DialyFob.objects.filter(fty_text__in=fty_list).past_active_days(7))

    # ==========================================================================
    # 📅 核心基礎日期配置
    # ==========================================================================
    dates_list = list(
        weekly_active_qs.values_list('prod_date', flat=True).distinct().order_by('prod_date'))

    dates_str_list = [d.strftime('%m/%d') for d in dates_list]

    num_days = len(dates_str_list) or 1

    # ==========================================================================
    # B. 全廠與各客戶過去 7 天趨勢統計
    # ==========================================================================
    trend_final = {"dates": dates_str_list,
        "efficiency": defaultdict(lambda: {"num": 0, "den": 0, "daily": {}}),
        "quantity": defaultdict(lambda: {"total": 0, "daily": {}}),
        "line_count": defaultdict(lambda: {"total": 0, "daily": {}})}

    # ==========================================================================
    # 1. 處理客戶每日數據
    # ==========================================================================
    cst_daily_raw = (weekly_active_qs.values('CSTNAME', 'prod_date').annotate(
        num=Sum(F('wkie_float') * F('qty_int')), den=Sum('wkhour_float'), qty=Sum('qty_int'),
        lines=Count('group_text', distinct=True)))

    for row in cst_daily_raw:
        cst = (row['CSTNAME'] or "未知客戶")

        d_str = row['prod_date'].strftime('%m/%d')

        trend_final["efficiency"][cst]["num"] += (row['num'] or 0)

        trend_final["efficiency"][cst]["den"] += (row['den'] or 0)

        trend_final["quantity"][cst]["total"] += (row['qty'] or 0)

        trend_final["line_count"][cst]["total"] += (row['lines'] or 0)

        eff_val = round(((row['num'] or 0) / (row['den'] or 1)) * 100)

        trend_final["efficiency"][cst]["daily"][d_str] = f"{eff_val}%"

        trend_final["quantity"][cst]["daily"][d_str] = row['qty'] or 0

        trend_final["line_count"][cst]["daily"][d_str] = row['lines'] or 0

    # ==========================================================================
    # 2. 處理全廠 (ALL) 每日數據
    # ==========================================================================
    all_daily_raw = (
        weekly_active_qs.values('prod_date').annotate(num=Sum(F('wkie_float') * F('qty_int')),
            den=Sum('wkhour_float'), qty=Sum('qty_int'), lines=Count('group_text', distinct=True)))

    for row in all_daily_raw:
        d_str = row['prod_date'].strftime('%m/%d')

        trend_final["efficiency"]["ALL"]["num"] += (row['num'] or 0)

        trend_final["efficiency"]["ALL"]["den"] += (row['den'] or 0)

        trend_final["quantity"]["ALL"]["total"] += (row['qty'] or 0)

        trend_final["line_count"]["ALL"]["total"] += (row['lines'] or 0)

        eff_val = round(((row['num'] or 0) / (row['den'] or 1)) * 100)

        trend_final["efficiency"]["ALL"]["daily"][d_str] = f"{eff_val}%"

        trend_final["quantity"]["ALL"]["daily"][d_str] = row['qty'] or 0

        trend_final["line_count"]["ALL"]["daily"][d_str] = row['lines'] or 0

    # ==========================================================================
    # 3. 格式化 B 報表最終回傳 JSON
    # ==========================================================================
    report_data = {"dates": dates_str_list, "efficiency": {}, "quantity": {}, "line_count": {}}

    for metric in ["efficiency", "quantity", "line_count"]:
        for cst, v in trend_final[metric].items():
            if metric == "efficiency":
                avg_val = (f"{round((v['num'] / (v['den'] or 1)) * 100)}%" if v['num'] > 0 else "-")

            elif metric == "quantity":
                avg_val = (f"{round(v['total'] / num_days):,}")

            else:
                avg_val = (f"{round(v['total'] / num_days, 1)}")

            report_data[metric][cst] = {"avg": avg_val,
                "daily": {d: v["daily"].get(d, "-" if metric == "efficiency" else 0) for d in
                    dates_str_list}}

    # ==========================================================
    # report 參數
    #
    # ?report=all
    # ?report=efficiency
    # ?report=quantity
    # ?report=line_count
    # ==========================================================
    if report == "efficiency":
        report_data = {"dates": dates_str_list, "efficiency": report_data["efficiency"], }

    elif report == "quantity":
        report_data = {"dates": dates_str_list, "quantity": report_data["quantity"], }

    elif report == "line_count":
        report_data = {"dates": dates_str_list, "line_count": report_data["line_count"], }

    return JsonResponse(report_data, safe=False,
        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_ftykpi_factory_trend(request):
    print("PATH =", request.path)
    print("GET =", request.GET)
    print("URL =", request.get_full_path())

    report = request.GET.get("report", "all")
    top_n = int(request.GET.get('top_n', 9))
    print("REPORT =", report)
    print("TOP_N =", top_n)

    print("REPORT #####################################1", report)
    fty_list = list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))

    # 核心查詢：過去 7 天的數據
    weekly_active_qs = (DialyFob.objects.filter(fty_text__in=fty_list).past_active_days(7))

    # ==========================================================================
    # 📅 核心基礎日期配置
    # ==========================================================================
    date_info = weekly_active_qs.aggregate(max_date=Max('prod_date'))

    today = date_info['max_date']

    dates_list = list(
        weekly_active_qs.values_list('prod_date', flat=True).distinct().order_by('prod_date'))

    dates_str_list = [d.strftime('%m/%d') for d in dates_list]

    num_days = len(dates_str_list) or 1

    # ==========================================================================
    # 0. 取得當天各線效率排名
    #
    # 原本這個 group_efficiency_list 是 A 報表產生的。
    # 拆開 API 後，C 報表自己重新取得。
    # ==========================================================================
    group_efficiency_list = []

    if today:
        today_qs = weekly_active_qs.filter(prod_date=today)

        group_efficiency_list = list(
            weekly_active_qs.filter(qty_int__gt=0).values('fty_text', 'group_text').annotate(
                eff_num=Sum(F('wkie_float') * F('qty_int')), eff_den=Sum('wkhour_float'),
                style_display=Min('ftystyle_text')).annotate(
                eff=ExpressionWrapper(F('eff_num') / F('eff_den'),
                                      output_field=FloatField())).order_by('eff'))

    # ==========================================================================
    # C. 全廠與各廠過去 7 天每日指標趨勢
    # ==========================================================================
    # 1. 撈出「工廠、每日」的聚合數據
    fty_daily_summary = (weekly_active_qs.values('fty_text', 'prod_date').annotate(
        num=Sum(F('wkie_float') * F('qty_int')), den=Sum('wkhour_float'), fob_sum=Sum('fob_float')))

    # ==========================================================================
    # 2. 撈出「全廠、每日」的聚合數據
    # ==========================================================================
    all_daily_summary = (
        weekly_active_qs.values('prod_date').annotate(num=Sum(F('wkie_float') * F('qty_int')),
            den=Sum('wkhour_float'), fob_sum=Sum('fob_float')))

    # ==========================================================================
    # 3. 利用 DB 直接篩選符合加班條件的線
    # ==========================================================================
    overtime_qs = (weekly_active_qs.values('fty_text', 'group_text', 'prod_date').annotate(
        wk_avg=Avg('sewingworker_int'), wkhrs_sum=Sum('wkhour_float')).filter(wk_avg__gt=0,
        wkhrs_sum__gt=F('wk_avg') * 8.5))

    ot_summary = defaultdict(lambda: defaultdict(int))

    for row in overtime_qs:
        d_str = row['prod_date'].strftime('%m/%d')

        ot_summary[row['fty_text']][d_str] += 1

        ot_summary["ALL"][d_str] += 1

    # ==========================================================================
    # 4. 初始化結構
    # ==========================================================================
    factory_trend_data = {"efficiency_num": defaultdict(lambda: defaultdict(float)),
        "efficiency_den": defaultdict(lambda: defaultdict(float)),
        "fob_total": defaultdict(lambda: defaultdict(float)), "efficiency_final": defaultdict(dict),
        "fob_final": defaultdict(dict), "overtime_final": defaultdict(dict)}

    # ==========================================================================
    # 5. 工廠每日數據
    # ==========================================================================
    for row in fty_daily_summary:
        fty = (row['fty_text'] or "未知廠")

        d_str = row['prod_date'].strftime('%m/%d')

        factory_trend_data["efficiency_num"][fty][d_str] = (row['num'] or 0)

        factory_trend_data["efficiency_den"][fty][d_str] = (row['den'] or 0)

        factory_trend_data["fob_total"][fty][d_str] = (row['fob_sum'] or 0)

    # ==========================================================================
    # 6. ALL 每日數據
    # ==========================================================================
    for row in all_daily_summary:
        d_str = row['prod_date'].strftime('%m/%d')

        factory_trend_data["efficiency_num"]["ALL"][d_str] = (row['num'] or 0)

        factory_trend_data["efficiency_den"]["ALL"][d_str] = (row['den'] or 0)

        factory_trend_data["fob_total"]["ALL"][d_str] = (row['fob_sum'] or 0)

    # ==========================================================================
    # 7. 封裝最終 C 報表資料
    # ==========================================================================
    all_fty_keys = (set(factory_trend_data["efficiency_num"].keys()) | {"ALL"})

    for fty in all_fty_keys:
        fty_total_num = sum(factory_trend_data["efficiency_num"][fty].values())

        fty_total_den = (sum(factory_trend_data["efficiency_den"][fty].values()) or 1)

        factory_trend_data["efficiency_final"][fty] = {"avg": (
            f"{round((fty_total_num / fty_total_den) * 100)}%" if fty_total_num > 0 else "-"),
            "daily": {d: (
                f"{round((factory_trend_data['efficiency_num'][fty].get(d, 0) / (factory_trend_data['efficiency_den'][fty].get(d, 1) or 1)) * 100)}%" if
                factory_trend_data["efficiency_num"][fty].get(d, 0) > 0 else "-") for d in
                dates_str_list}}

        # ----------------------------------------------------------------------
        # FOB
        # ----------------------------------------------------------------------
        fty_total_fob = sum(factory_trend_data["fob_total"][fty].values())

        factory_trend_data["fob_final"][fty] = {
            "avg": (f"${round(fty_total_fob / num_days):,}" if fty_total_fob > 0 else "$0"),
            "daily": {d: f"${round(factory_trend_data['fob_total'][fty].get(d, 0)):,}" for d in
                dates_str_list}}

        # ----------------------------------------------------------------------
        # Overtime
        # ----------------------------------------------------------------------
        fty_total_ot = sum(ot_summary[fty].values())

        factory_trend_data["overtime_final"][fty] = {
            "avg": (f"{round(fty_total_ot / num_days, 1)}"),
            "daily": {d: ot_summary[fty].get(d, 0) for d in dates_str_list}}

    print(group_efficiency_list, '==============================')
    # ==========================================================================
    # 8. 落後 10 條線趨勢
    #
    # 原本使用 A 報表的 group_efficiency_list。
    # 現在這個變數已經在本 Function 前面重新取得。
    # ==========================================================================
    worst_lines_trend = {}
    if group_efficiency_list:
        if top_n > 0:
            worst_10_lines_qs = (group_efficiency_list[:top_n])
        elif top_n < 0:
            worst_10_lines_qs = (group_efficiency_list[top_n:])
        else:
            worst_10_lines_qs = []

        worst_identifiers = [(item['fty_text'], item['group_text']) for item in worst_10_lines_qs]

        worst_daily_raw = (
            weekly_active_qs.filter(fty_text__in=[x[0] for x in worst_identifiers]).values(
                'fty_text', 'group_text', 'prod_date').annotate(
                num=Sum(F('wkie_float') * F('qty_int')), den=Sum('wkhour_float')))

        worst_data_map = defaultdict(dict)

        for row in worst_daily_raw:
            k = (f"{row['fty_text']}-"
                 f"{row['group_text']}")

            d_str = row['prod_date'].strftime('%m/%d')

            eff = (round((row['num'] or 0) / (row['den'] or 1) * 100) if row['num'] else 0)

            worst_data_map[k][d_str] = (f"{eff}%")

        for item in worst_10_lines_qs:
            line_key = (f"{item['fty_text']}-"
                        f"{item['group_text']}")

            worst_lines_trend[line_key] = {"avg": (f"{round((item['eff'] or 0) * 100)}%"),
                "daily": {d: worst_data_map[line_key].get(d, "-") for d in dates_str_list}}

    # ==========================================================================
    # 9. 最終回傳
    # ==========================================================================
    data = {"dates": dates_str_list, "efficiency": dict(factory_trend_data["efficiency_final"]),
        "fob": dict(factory_trend_data["fob_final"]),
        "overtime_lines": dict(factory_trend_data["overtime_final"]),
        "worst_10_lines": worst_lines_trend, }

    print("REPORT #####################################2", report)
    if report == "efficiency":  # 效率
        data = {"dates": dates_str_list, "efficiency": data["efficiency"], }

    elif report == "fob":  # FOB
        data = {"dates": dates_str_list, "fob": data["fob"], }

    elif report == "overtime":  # 加班
        data = {"dates": dates_str_list, "overtime_lines": data["overtime_lines"], }

    elif report == "worst":  # 最后10名
        print('#' * 50)
        rows = []

        for group, value in data["worst_10_lines"].items():
            row = {"group": group, "avg": value["avg"], }

            for d in dates_str_list:
                row[d] = value["daily"].get(d, "-")

            rows.append(row)

        data = rows
        print('#' * 50, '#' * 50)  # data,

    return JsonResponse(data, safe=False,
        json_dumps_params={"sort_keys": False, "ensure_ascii": False, }, )
def json_po_sch(request, fac, halfyear, fobonly, showfac, showcst):  # 天表
    monlist = get_month_list_from_halfyear_tag(halfyear)
    # showfac = False
    # showcst = False
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠 FAC_ALL = ['A', 'B', 'C','LNN_A', 'TBA', 'PKI']
    # elif fac == 'ALL':
    #     faclist = FAC_VN
    #     # showfac = True
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)

    FOBQTY_FAC_FCS = Polist.objects.get_FOBQTY_FAC(monlist, faclist, fobonly, showfac,
                                                   showcst)  # 0: fob&qty, 1:fob, 2:qty
    FOBQTY_FAC_FCS.columns = ['#' + FOBQTY_FAC_FCS.columns[i] for i in
                              range(0, FOBQTY_FAC_FCS.columns.size)]  # 為了json的無序
    FOBQTY_FAC_FCS = build_formatters(FOBQTY_FAC_FCS)
    data = FOBQTY_FAC_FCS.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False,
                                                             'ensure_ascii': False, })  # OK 9/25
    # 0:35  # return HttpResponse(data)   #OK 9/23 17:17
def json_year_fob(request, halfyear):
    HALFYEARFOB = pd.DataFrame.from_records(
        PlAN_FOB.objects.filter(planyear_text=halfyear).values())
    HALFYEARFOB = pd.pivot_table(HALFYEARFOB, index=['planyear_text', 'planfty_text', ],
                                 columns=['planmon_text'], values=['planfob_int', 'planqty_int'],
                                 aggfunc=[np.sum], fill_value=0)
    HALFYEARFOB = HALFYEARFOB.stack(level=-2)  # trans fob
    HALFYEARFOB = HALFYEARFOB.stack(level=-1)  # trans po qty
    HALFYEARFOB = HALFYEARFOB.unstack(level=-1).fillna(0).reset_index()  # unstack crd mon
    HALFYEARFOB.rename(columns={"level_2": "項目", "planfty_text": "工廠", "planyear_text": "年", },
                       inplace=True)
    HALFYEARFOB.reset_index(inplace=True)
    HALFYEARFOB.columns = [''.join(col).strip().replace('sum', '').replace('sum', '') for col in
                           HALFYEARFOB.columns.values]
    HALFYEARFOB.columns = ['#' + HALFYEARFOB.columns[i] for i in
                           range(0, HALFYEARFOB.columns.size)]  # 為了json的無序

    data = HALFYEARFOB.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
@staff_member_required
def json_fac_sch(request, fac, halfyear, fobonly, showfac, showcst):  # 中排程產值
    monlist = get_month_list_from_halfyear_tag(halfyear)
    faclist = get_faclist(fac)
    print('json_fac_sch', monlist, faclist)
    FOBQTY_FAC_FCS = Fcs_Dialy.objects.get_Fcs_Dialy_FAC(monlist, faclist, fobonly, showfac,
                                                         showcst)  # 0: fob&qty, 1:fob, 2:qty

    FOBQTY_FAC_FCS.columns = ['#' + FOBQTY_FAC_FCS.columns[i] for i in
                              range(0, FOBQTY_FAC_FCS.columns.size)]  # 為了json的無序
    FOBQTY_FAC_FCS = build_formatters(FOBQTY_FAC_FCS)
    data = FOBQTY_FAC_FCS.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
# def json_fac_target(request, fac, halfyear, fobonly):  # 小排程目標數舊的
#     monlist = get_month_list_from_halfyear_tag(halfyear)
#     if fac == 'PKI':
#         faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
#     else:
#         faclist = [fac]
#
#     FOBQTY_FAC_target = Plan_erp.objects.get_Plan_Dialy_TARGET(monlist, faclist, fobonly)  # 0:
#     fob&qty, 1:fob, 2:qty
#
#     FOBQTY_FAC_target.columns = ['#' + FOBQTY_FAC_target.columns[i] for i in
#                                  range(0, FOBQTY_FAC_target.columns.size)]  # 為了json的無序
#     FOBQTY_FAC_target = build_formatters(FOBQTY_FAC_target)
#     data = FOBQTY_FAC_target.to_dict('records')
#     return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False,
#     'ensure_ascii': False, })

def json_fac_targetqty(request, fac, mon, fobqty):  # 小排程目標數NEW
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)
    FOBQTY_FAC_target = Plan_erp.objects.get_Plan_Dialy_TARGET(mon, faclist,
                                                               fobqty)  # 0: fob&qty, 1:fob, 2:qty

    FOBQTY_FAC_target.columns = ['#' + FOBQTY_FAC_target.columns[i] for i in
                                 range(0, FOBQTY_FAC_target.columns.size)]  # 為了json的無序
    FOBQTY_FAC_target = build_formatters(FOBQTY_FAC_target)
    data = FOBQTY_FAC_target.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_plancompare(request, fac, mon, fobqty):  # 小排程目標數NEW
    faclist = get_faclist(fac)
    erpplan, fcsplan = Fcs_Dialy.objects.compare_target(mon, faclist, )

    erpplan = pd.pivot_table(erpplan, index=['月份', '分廠', '組別', '目標日期', '工廠款號', ],
                             values=['FOB金額(HKD)', '目標數量'], aggfunc=np.sum,
                             fill_value=0, ).reset_index()
    fcsplan = pd.pivot_table(fcsplan, index=['班組', '目標日期', '款號', ],
                             values=['金額', '目標數'], aggfunc=np.sum,
                             fill_value=0, ).reset_index()
    if (len(erpplan) > 0) and (len(fcsplan) > 0):
        COMPARE_ERP = pd.pivot_table(erpplan, index=['組別', '工廠款號'], values=['目標數量'],
                                     aggfunc='sum', margins=False,
                                     margins_name='匯總').reset_index()
        COMPARE_FCS = pd.pivot_table(fcsplan, index=['班組', '款號'], values=['目標數'],
                                     aggfunc='sum', margins=False,
                                     margins_name='匯總').reset_index()
        COMPARE = pd.merge(COMPARE_ERP, COMPARE_FCS, how='outer', left_on=['組別', '工廠款號'],
                           right_on=['班組', '款號'], suffixes=('_erp',
                                                                '_fcs'))  # COMPARE = pd.merge(
        # erpplan[['月份', '分廠', '組別', '目標日期', '工廠款號', 'FOB金額(HKD)', '目標數量']],  #
        # fcsplan[['班組', '目標日期', '款號', '金額', '目標數']], how='left', left_on=['組別', '目標日期'],
        #                    right_on=['班組', '目標日期'], suffixes=('_erp', '_fcs'))  #  # mask =
        #                    COMPARE.duplicated(subset=['組別', '目標日期', '工廠款號', 'FOB金額(HKD)',
        #                    '目標數量'], keep='first')  # # 使用 where 語句，如果 duplicates_mask 為 True (
        #                    重複)，則將 'Quantity_A' 設為 NaN  # # 否則保持原值  # COMPARE['目標數量'] = COMPARE[
        #                    '目標數量'].where(~mask, np.nan)  # COMPARE['FOB金額(HKD)'] = COMPARE[
        #                    'FOB金額(HKD)'].where(~mask, np.nan)  # mask = COMPARE.duplicated(
        #                    subset=['班組', '目標日期', '款號', '金額', '目標數'], keep='first')  # COMPARE[
        #                    '目標數'] = COMPARE['目標數'].where(~mask, np.nan)  # COMPARE['金額'] =
        #                    COMPARE['金額'].where(~mask, np.nan)
    else:
        COMPARE = pd.DataFrame()

    # COMPARE['組別']=COMPARE['組別'].fillna(COMPARE['班組'])
    # COMPARE['班組']=COMPARE['班組'].fillna(COMPARE['組別'])
    COMPARE['組別'] = COMPARE['組別'].combine_first(COMPARE['班組'])
    COMPARE['班組'] = COMPARE['班組'].combine_first(COMPARE['組別'])
    COMPARE = COMPARE.fillna('')
    print(COMPARE, '######################################')

    COMPARE.sort_values(['組別', '班組', '工廠款號'], inplace=True)
    COMPARE.columns = ['#' + COMPARE.columns[i] for i in
                       range(0, COMPARE.columns.size)]  # 為了json的無序
    COMPARE = build_formatters(COMPARE)
    data = COMPARE.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_fac_Capacity(request, fac, mon, fobqty):  # 小排程Capacitys
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)
    FOBQTY_FAC_Capacity = Plan_erp.objects.get_Plan_Capacity(mon, faclist,
                                                             fobqty)  # 0: fob&qty, 1:fob, 2:qty

    FOBQTY_FAC_Capacity.columns = ['#' + FOBQTY_FAC_Capacity.columns[i] for i in
                                   range(0, FOBQTY_FAC_Capacity.columns.size)]  # 為了json的無序
    FOBQTY_FAC_Capacity = build_formatters(FOBQTY_FAC_Capacity)
    data = FOBQTY_FAC_Capacity.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_wip(request, fac, mon, fobqty):  # WIP
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)
    WIP = PROC_prog.objects.get_WIP(mon, faclist, fobqty)  # 0: fob&qty, 1:fob, 2:qty
    WIP.columns = [''.join(col).strip().replace('生產數量', '') for col in WIP.columns.values]

    # --- 【新增：防錯機制】檢查關鍵欄位是否存在，不存在則補 0 ---
    required_cols = ['A4M', 'B1M', 'D0M', 'E1M', 'E2M']
    for col in required_cols:
        if col not in WIP.columns:
            WIP[col] = 0  # 如果欄位不存在，直接建立並填入 0
    # ----------------------------------------------------
    # 如果有其他非計算必備、但最後輸出需要呈現的欄位，也可以順便防錯
    for col in ['CHUYEN', 'STYLE', 'MPO', '生產命令車縫組']:
        if col not in WIP.columns:
            if col == '生產命令車縫組':
                WIP[col] = ''  # 文字型欄位給空字串
            else:
                WIP[col] = ''

    WIP = WIP[(WIP['A4M'] - WIP['E2M']) > 0]

    # A4M 投產，B1M 裁剪，D0M 配套，E1M QC數,E2M倉入
    WIP['B1'] = WIP.apply(lambda s: s['A4M'] - s['B1M'], axis=1)  # B1裁剪欠
    WIP['E1'] = WIP.apply(lambda s: s['A4M'] - s['E1M'], axis=1)  # E1品檢欠
    WIP['D0'] = WIP.apply(lambda s: s['B1M'] - s['D0M'], axis=1)  # E0配套欠  已裁，未配套收到
    WIP['CHUYEN WIP'] = WIP.apply(lambda s: min(s['E1M'] - s['D0M'], s['E1']), axis=1)  # 車縫， 已配套未產出
    # WIP['WIP2'] = WIP.apply(lambda s: s['A4M'] - s['B1M'], axis=1)
    WIP['DG WIP'] = WIP.apply(lambda s: s['E1M'] - s['E2M'], axis=1)

    # ─── 修改此段：確保欄位更名與篩選時，不會有重複欄位打架 ───
    # 1. 如果本來就有 CHUYEN 欄位，先把它刪掉，避免等一下 rename 後變重複欄位
    if 'CHUYEN' in WIP.columns:
        WIP.drop(columns=['CHUYEN'], inplace=True)

    # 2. 進行更名（這時候「生產命令車縫組」轉成「CHUYEN」就很安全）
    WIP.rename(columns={'A4M': 'A4投產', 'B1': 'B1裁剪欠', 'D0': 'E0配套欠', 'E1': 'E1品檢欠',
        'E2M': 'E2M倉入', '生產命令車縫組': 'CHUYEN'}, inplace=True)

    # 3. 最終抽取需要的欄位
    final_cols = ['CHUYEN', 'STYLE', 'MPO', 'A4投產', 'B1裁剪欠', 'E0配套欠', 'CHUYEN WIP',
                  'E1品檢欠', 'DG WIP']

    # 再次安全檢查：確保最終要輸出的欄位在 WIP 裡面都存在（不存在就補空值）
    for col in final_cols:
        if col not in WIP.columns:
            WIP[col] = ''

    WIP = WIP[final_cols]

    # ─── 接下來再丟進 build_formatters 就不會因為同名雙欄位而崩潰了 ───
    WIP = build_formatters(WIP)
    data = WIP.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_Rap_Capacity(request, fac, mon, fobqty):  # Rap Capacitys
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)
    FOBQTY_FAC_Capacity = Plan_erp.objects.get_Plan_MayRap(mon, faclist,
                                                           fobqty)  # 0: fob&qty, 1:fob, 2:qty

    FOBQTY_FAC_Capacity.columns = ['#' + FOBQTY_FAC_Capacity.columns[i] for i in
                                   range(0, FOBQTY_FAC_Capacity.columns.size)]  # 為了json的無序
    FOBQTY_FAC_Capacity = build_formatters(FOBQTY_FAC_Capacity)
    data = FOBQTY_FAC_Capacity.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_Down_Capacity(request, fac, mon, fobqty):  # Down Capacitys
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)
    FOBQTY_FAC_Capacity = Plan_erp.objects.get_Plan_FillDown(mon, faclist,
                                                             fobqty)  # 0: fob&qty, 1:fob, 2:qty

    FOBQTY_FAC_Capacity.columns = ['#' + FOBQTY_FAC_Capacity.columns[i] for i in
                                   range(0, FOBQTY_FAC_Capacity.columns.size)]  # 為了json的無序
    FOBQTY_FAC_Capacity = build_formatters(FOBQTY_FAC_Capacity)
    data = FOBQTY_FAC_Capacity.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_DownFillplan(request, fac, mon, fobqty):  # Down Capacitys
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)
    FOBQTY_FAC_Capacity = Plan_erp.objects.get_Plan_DownFillplan(mon, faclist,
                                                                 fobqty)  # 0: fob&qty, 1:fob, 2:qty

    dtypes = np.dtype([('MACHINE', int), ('PORT', int), ])
    pandadata = np.empty(0, dtype=dtypes)
    df_machinedown = pd.DataFrame(pandadata)
    machinelist = Basedata.objects.filter(myname='DOWNMCHINE').values_list('mydesc')[0][0].split(
        ',')

    for i in range(0, len(machinelist)):
        df_machinedown = pd.concat(
            [df_machinedown, pd.DataFrame([{'MACHINE': int(machinelist[i])}, ])],
            ignore_index=True)  # df_machinedown = df_machinedown.append({'MACHINE': int(
        # machinelist[i])}, ignore_index=True)

    df_machinedown['PORT'] = df_machinedown.index + 1

    FOBQTY_FAC_Capacity = dygen_planfilldown(FOBQTY_FAC_Capacity, df_machinedown, fobqty)

    FOBQTY_FAC_Capacity.columns = ['#' + FOBQTY_FAC_Capacity.columns[i] for i in
                                   range(0, FOBQTY_FAC_Capacity.columns.size)]  # 為了json的無序
    FOBQTY_FAC_Capacity = build_formatters(FOBQTY_FAC_Capacity)

    data = FOBQTY_FAC_Capacity.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_fac_fobcmt(request, fac, mon, fobqty):  # 小排程時均cmt
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)
    FOBQTY_FAC_fobcmt = Plan_erp.objects.get_Plan_fobcmt(mon, faclist,
                                                         fobqty)  # 0: fob&qty, 1:fob, 2:qty

    FOBQTY_FAC_fobcmt.columns = ['#' + FOBQTY_FAC_fobcmt.columns[i] for i in
                                 range(0, FOBQTY_FAC_fobcmt.columns.size)]  # 為了json的無序
    FOBQTY_FAC_fobcmt = build_formatters(FOBQTY_FAC_fobcmt)
    data = FOBQTY_FAC_fobcmt.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_last_cmt(request, lt, sort='', countn=10):  # 最近7天日結落後的名次
    lastday = DialyFob.objects.get_lastday_lt(lt)
    # 選擇是最後/最高 N 名
    df = pd.DataFrame.from_records(
        DialyFob.objects.filter(Q(hour_int__gt=0), Q(prod_date__gte=lastday),
                                ~Q(fty_text='LNN_A')).values('group_text').annotate(
            IE=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()) / Sum(
                'wkhour_float'),
            CMT_H=Round(Sum("cmt_float") / Sum("hour_int"), precision=2), ).order_by('CMT_H')[
            :countn])

    df2 = pd.DataFrame.from_records(
        DialyFob.objects.filter(Q(hour_int__gt=0), Q(prod_date__gte=lastday),
                                ~Q(fty_text='LNN_A')).values('group_text', 'prod_date').annotate(
            WKRATEd=Sum(F('qty_int') * F('wkie_float') * 1,
                        output_field=models.IntegerField()) / Sum('wkhour_float'),
            CMT_Hd=Round(Sum("cmt_float") / Sum("hour_int"), precision=2), ))
    df = pd.merge(df, df2, on=['group_text'], how='left')

    df['prod_date'] = df['prod_date'].apply(lambda s: '{:%m%d}'.format(s))

    # 再連接 轉款檔
    all_events = pd.DataFrame.from_records(Events.objects.filter(start_date__gte=lastday,
                                                                 start_date__lt=datetime.today()).values().order_by(
        'start_date'))
    if len(all_events) > 0:
        df = pd.merge(df, all_events[['group_text', 'start_date', 'style_text']], on=['group_text'],
                      how='left')
    else:
        df['start_date'] = ''
        df['styleco_text'] = ''
        df['style_text'] = ''
    df = df.fillna('')
    df = pd.pivot_table(df, index=['IE', 'group_text', 'start_date', 'style_text'],
                        columns=['prod_date'], values=['WKRATEd', ], aggfunc=[np.sum], fill_value=0)

    # 僅格式化 'WKRATEd' 相關欄位,需要JINJA2
    # df = df.style.format({('sum', 'WKRATEd', col): "{:.0%}" for col in df.columns.levels[2]})
    # # 格式化為小數點後兩位
    # styled_df = df_pivot.style.format("{:.2f}")
    #
    # # 顯示格式化後的 pivot table
    # styled_df
    # 格式化為小數點後兩位
    df = df.applymap(lambda x: f"{x:.0%}" if isinstance(x, (int, float)) else x)

    df.reset_index(inplace=True)
    df['IE'] = df['IE'].apply(lambda x: format(x, '.0%'))
    df.columns = [
        ''.join(col).strip().replace('sum', '').replace('_date', '').replace('_text', '').replace(
            'WKRATEd', '') for col in df.columns.values]

    df.columns = ['#' + df.columns[i] for i in range(0, df.columns.size)]  # 為了json的無序

    df = build_formatters(df)
    data = df.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_cust_qty(request, lt, sort='', countn=10):  # 最近7天日結落後的名次
    lastday = DialyFob.objects.get_lastday_lt(lt)
    # 選擇是最後/最高 N 名
    df = pd.DataFrame.from_records(
        DialyFob.objects.filter(Q(hour_int__gt=0), Q(prod_date__gte=lastday),
                                ~Q(fty_text='LNN_A')).values('CSTNAME', 'prod_date').annotate(
            QTY=Sum(F('qty_int'))))
    print(df)
    df['prod_date'] = df['prod_date'].apply(lambda s: '{:%m%d}'.format(s))

    df = df.fillna('')
    df = pd.pivot_table(df, index=['CSTNAME', ], columns=['prod_date'], values=['QTY', ],
                        aggfunc=[np.sum], fill_value=0)

    # df = df.applymap(lambda x: f"{x:.0%}" if isinstance(x, (int, float)) else x)
    df.reset_index(inplace=True)

    df.columns = [''.join(col).strip().replace('sum', '').replace('_date', '').replace('_text', '')
        for col in df.columns.values]

    df.columns = ['#' + df.columns[i] for i in range(0, df.columns.size)]  # 為了json的無序

    df = build_formatters(df)
    data = df.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_cust_performance(request, lt, sort='', countn=10):  # 最近7天日結落後的名次
    lastday = DialyFob.objects.get_lastday_lt(lt)
    # 選擇是最後/最高 N 名
    df = pd.DataFrame.from_records(
        DialyFob.objects.filter(Q(hour_int__gt=0), Q(prod_date__gte=lastday),
                                ~Q(fty_text='LNN_A')).values('CSTNAME').annotate(
            IE=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()) / Sum(
                'wkhour_float'),
            CMT_H=Round(Sum("cmt_float") / Sum("hour_int"), precision=2), ).order_by('CMT_H')[
            :countn])

    df2 = pd.DataFrame.from_records(
        DialyFob.objects.filter(Q(hour_int__gt=0), Q(prod_date__gte=lastday),
                                ~Q(fty_text='LNN_A')).values('CSTNAME', 'prod_date').annotate(
            WKRATEd=Sum(F('qty_int') * F('wkie_float') * 1,
                        output_field=models.IntegerField()) / Sum('wkhour_float'),
            CMT_Hd=Round(Sum("cmt_float") / Sum("hour_int"), precision=2), ))
    df = pd.merge(df, df2, on=['CSTNAME'], how='left')

    df['prod_date'] = df['prod_date'].apply(lambda s: '{:%m%d}'.format(s))

    df = df.fillna('')
    df = pd.pivot_table(df, index=['CSTNAME', 'IE', ], columns=['prod_date'], values=['WKRATEd', ],
                        aggfunc=[np.sum], fill_value=0)

    # 僅格式化 'WKRATEd' 相關欄位,需要JINJA2
    # df = df.style.format({('sum', 'WKRATEd', col): "{:.0%}" for col in df.columns.levels[2]})
    # # 格式化為小數點後兩位
    # styled_df = df_pivot.style.format("{:.2f}")
    #
    # # 顯示格式化後的 pivot table
    # styled_df
    # 格式化為小數點後兩位
    df = df.applymap(lambda x: f"{x:.0%}" if isinstance(x, (int, float)) else x)

    df.reset_index(inplace=True)
    df['IE'] = df['IE'].apply(lambda x: format(x, '.0%'))
    df.columns = [
        ''.join(col).strip().replace('sum', '').replace('_date', '').replace('_text', '').replace(
            'WKRATEd', '') for col in df.columns.values]

    df.columns = ['#' + df.columns[i] for i in range(0, df.columns.size)]  # 為了json的無序

    df = build_formatters(df)
    data = df.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_cmtsort(request, lt, sort='LAST', countn=10):  # 最近7天日結落後的名次, 暫時不要LA
    lastday = DialyFob.objects.get_lastday_lt(lt)
    # 選擇是最後/最高 N 名
    df = pd.DataFrame.from_records(
        DialyFob.objects.filter(hour_int__gt=0, prod_date__gte=lastday).values(
            'group_text').annotate(
            CMT_H=Round(Sum("cmt_float") / Sum("hour_int"), precision=2), ).order_by(
            ('-' if sort == 'TOP' else '') + 'CMT_H')[:countn])

    df2 = pd.DataFrame.from_records(
        DialyFob.objects.filter(hour_int__gt=0, prod_date__gte=lastday).values('group_text',
                                                                               'prod_date').annotate(
            CMT_Hd=Round(Sum("cmt_float") / Sum("hour_int"), precision=2), ))
    df = pd.merge(df, df2, on=['group_text'], how='left')

    df['prod_date'] = df['prod_date'].apply(lambda s: '{:%m%d}'.format(s))

    # 再連接 轉款檔
    # all_events = pd.DataFrame.from_records(Events.objects.filter(start_date__gte=lastday,
    # start_date__lt=datetime.today()).values().order_by('start_date'))
    # if len(all_events) >0:
    #     df=pd.merge(df,all_events[['group_text','start_date','styleco_text','style_text']],
    #     on=['group_text'],how='left')
    # else:
    #     df['start_date']=''
    #     df['styleco_text']=''
    #     df['style_text']=''
    # df.fillna('',inplace=True)
    df = pd.pivot_table(df, index=['CMT_H', 'group_text', ], columns=['prod_date'],
                        values=['CMT_Hd', ], aggfunc=[np.sum], fill_value=0)

    df.reset_index(inplace=True)
    df.columns = [''.join(col).strip().replace('sum', '').replace('CMT_Hd', '') for col in
                  df.columns.values]

    df.columns = ['#' + df.columns[i] for i in range(0, df.columns.size)]  # 為了json的無序

    df = build_formatters(df)
    # df.info()
    data = df.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_schNcrd(request, fac):  # 排程和貨期
    now = datetime.now().date() + relativedelta(months=1)
    nextmon = '{:%Y%m}'.format(now)
    df = pd.DataFrame.from_records(Plan_erp.objects.filter(planmon_text=nextmon).values())
    # df['style_text'] = df['style_text'].apply(lambda s: style2cstyle(s))   # 23/5/8 刪除了此行
    df.rename(
        columns={'planqty_int': 'qty_int', 'plancrd_date': 'pocrd_date', 'ftytext_text': 'fty_text',
                 'planmon_text': 'pmon_str', 'amt_dec': 'fobamt_float', }, inplace=True)
    df['sch'] = 'ERP'
    faclist = get_faclist(fac)
    df = df[df['fty_text'].isin(faclist)]
    df['CRDMON'] = df['pocrd_date'].apply(lambda s: '{:%Y%m}'.format(s))
    df['fobamt_float'].astype('int64')
    df = pd.pivot_table(df, index=['sch', 'fty_text', 'pmon_str', ], columns=['CRDMON'],
                        values=['fobamt_float', ], aggfunc=[np.sum], margins=True, fill_value=0)

    df.reset_index(inplace=True)
    df.columns = [''.join(col).strip().replace('sum', '').replace('fobamt_float', '#') for col in
                  df.columns.values]

    df = build_formatters(df)
    data = df.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def get_planpics(data):
    if not data:
        return pd.DataFrame()

    df = pd.DataFrame(data)

    # 日期轉 pandas datetime
    df["prod_date"] = pd.to_datetime(df["prod_date"])

    # 取得該日期所在週的週一
    df["week_start"] = df["prod_date"] - pd.to_timedelta(df["prod_date"].dt.weekday, unit="D")

    # 表頭格式：260330
    df["week_label"] = df["week_start"].dt.strftime("%y%m%d")

    # 同一班組、同一週，如果有多個 Similar_text，取最後一筆
    df = df.sort_values(["group_text", "week_start", "prod_date", "id"])

    weekly_df = df.groupby(["group_text", "week_label"], as_index=False).last()

    # 橫向展開
    pivot_df = weekly_df.pivot(index="group_text", columns="week_label",
        values="style_text").reset_index()

    # 周欄位排序
    week_cols = sorted([c for c in pivot_df.columns if c != "group_text"])

    pivot_df = pivot_df[["group_text"] + week_cols]

    # 如果 Similar_text 與上一週相同，改成 "="
    for idx, row in pivot_df.iterrows():
        prev_value = None

        for col in week_cols:
            current_value = row[col]

            if pd.isna(current_value):
                continue

            if prev_value == current_value:
                pivot_df.at[idx, col] = "="
            else:
                prev_value = current_value

    # 欄位改名：group_text 顯示成 班組
    pivot_df.rename(columns={"group_text": "班組"}, inplace=True)
    # 补漏掉的星期
    # week_range = pd.date_range(
    #     start=start_date,
    #     end=end_date,
    #     freq="W-MON"
    # )
    #
    # week_cols = [d.strftime("%y%m%d") for d in week_range]
    #
    # for col in week_cols:
    #     if col not in pivot_df.columns:
    #         pivot_df[col] = ""
    #
    # pivot_df = pivot_df[["group_text"] + week_cols]
    # week_cols = [c for c in pivot_df.columns if c != '班組']
    return pivot_df
def json_planpic(request):
    halfyear = request.GET.get('halfyear', '')
    FACS = request.GET.get('FACS', '')
    TYPE = request.GET.get('TYPE', '')
    monlist = get_month_list_from_halfyear_tag(halfyear)

    if TYPE == '0':
        qs = Fcs_Dialy.objects.all()
        if monlist:
            qs = qs.filter(pmon_str__gte=monlist[0], pmon_str__lte=monlist[1])
        if FACS:
            qs = qs.filter(fty_text=FACS)
        qs = qs.exclude(prod_date__isnull=True).order_by("group_text", "prod_date", "id")
        data = list(qs.values("id", "group_text", "style_text", "prod_date"))
        pivot_df = get_planpics(data)
    else:
        qs = Plan_erp.objects.all()
        if monlist:
            qs = qs.filter(ftyarea_text='PKI', planmon_text__gte=monlist[0],
                           planmon_text__lte=monlist[1])
        if FACS:
            qs = qs.filter(ftytext_text=FACS)
        qs = qs.exclude(plandate_date__isnull=True).order_by("group_text", "plandate_date", "id")
        data = list(
            qs.annotate(_style_text=F("ftystyle_text"), _prod_date=F("plandate_date")).values("id",
                "group_text", "_style_text", "_prod_date"))

        for row in data:
            row["style_text"] = row.pop("_style_text")
            row["prod_date"] = row.pop("_prod_date")

        pivot_df = get_planpics(data)

    photo_dict = {s.style_text: s.photo.url if s.photo else "" for s in
        Style_fty.objects.only("style_text", "photo")}
    result = []
    week_cols = [c for c in pivot_df.columns if c != "班組"]
    for _, row in pivot_df.iterrows():
        item = {"班組": row["班組"]}
        for week in week_cols:
            style = row[week]
            if pd.isna(style):
                item[week] = None
            elif style == "=":
                item[week] = {"style": "=", "photo": ""}
            else:
                item[week] = {"style": style, "photo": photo_dict.get(style, "")}
        result.append(item)
    return JsonResponse(result, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_schCO(request, fac):  # 排程和貨期
    now = datetime.now().date() + relativedelta(months=1)
    nextmon = '{:%Y%m}'.format(now)
    df = pd.DataFrame.from_records(Plan_erp.objects.filter(planmon_text=nextmon).values())
    df.rename(
        columns={'planqty_int': 'QTY', 'plancrd_date': 'pocrd_date', 'ftytext_text': 'fty_text',
                 'planmon_text': 'pmon_str', 'amt_dec': 'fobamt_float', }, inplace=True)
    df['sch'] = 'ERP'

    # if fac == 'ALL':
    #     fac = FAC_ALL
    #     df['fty_text'] = 'ALL'
    # if type(fac).__name__ == 'str':
    #     fac = list(fac.split(','))
    #     df = df[df['fty_text'].isin(fac)]
    faclist = get_faclist(fac)
    df = df[df['fty_text'].isin(faclist)]
    df['CRDMON'] = df['pocrd_date'].apply(lambda s: '{:%Y%m}'.format(s))
    df['fobamt_float'].astype('int64')

    STYLE_CO = pd.DataFrame.from_records(
        Style_fty.objects.filter(season_text__in=(df['season_text'].unique())).values('season_text',
                                                                                      'style_text',
                                                                                      'isnewstyle_bool'))
    df = pd.merge(df, STYLE_CO, on=['season_text', 'style_text'], how='left')
    df['isnewstyle_bool'] = df['isnewstyle_bool'].apply(lambda s: 'NEW' if s == 1 else 'CO')
    df.rename(columns={'isnewstyle_bool': 'NEW/CO', }, inplace=True)

    df = pd.pivot_table(df, index=['fty_text', 'NEW/CO'], values=['QTY', 'fobamt_float', ],
                        aggfunc=[np.sum], margins=True, fill_value=0)

    # subtotal_rows = df.sum(level=0)
    # subtotal_rows.index = pd.MultiIndex.from_arrays([subtotal_rows.index,
    # len(subtotal_rows.index) * ['subtotal']])
    # subtotal_cols = df.sum(level=1, axis=1)
    # subtotal_cols.columns = pd.MultiIndex.from_arrays(
    #     [len(subtotal_cols.columns) * ["ID"], subtotal_cols.columns, len(subtotal_cols.columns)
    #     * ['subtotal']])
    # df = df.join(subtotal_cols).sort_index(axis=1)
    # df.loc[("Total", ""), :] = df.sum() / 2
    # df.loc[:, ("ID", "Total", "")] = df.sum(axis=1) / 2
    df.reset_index(inplace=True)

    # approw = df[['fty_text', 'NEW/CO']].sum().rename('Grand Total')
    # print(approw)
    # pd.concat([df, approw.to_frame().T]).fillna('')
    # pd.concat([
    #     y.append(y.sum().rename((x, 'Total')))
    #     for x, y in df.groupby(level=0)
    # ]).append(df.sum().rename(('Grand', 'Total')))
    df.columns = [''.join(col).strip().replace('sum', '').replace('fobamt_float', 'FOB') for col in
                  df.columns.values]

    df = build_formatters(df)
    data = df.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_fac_fob(request, fac, halfyear, fobonly, showfac, showcst):  # 地表
    # 2025.10.18 改為只取日結3
    monlist = get_month_list_from_halfyear_tag(halfyear)
    now = datetime.now()
    curmon = '{:%Y%m}'.format(now)
    monlists = pd.date_range(monlist[0] + '01', monlist[1] + '01', freq='MS').strftime(
        "%Y%m").tolist()

    monlist1 = []  # 實際產值
    monlist2 = []  # 小排程
    monlist3 = []  # 中排程
    faclist = get_faclist(fac)
    print('fac', fac, faclist)
    # 2025.1.2 先這樣處理
    fcsplan_firstmon = Fcs_Dialy.objects.get_firstmon(['A', 'B', 'C'])

    for mon in monlists:
        if mon < curmon:  # 已過的月份取實際
            monlist1.append(mon)
        elif mon >= fcsplan_firstmon:  # 有中排取中排
            monlist3.append(mon)
        else:
            monlist2.append(mon)

    # print(monlist1, monlist2, monlist3)
    # 有中排的月份取中排，沒有取小排
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠 FAC_ALL = ['A', 'B', 'C','LNN_A', 'TBA', 'PKI']
    # elif fac == 'ALL':
    #     faclist = FAC_VN
    #     showfac = True
    # else:
    #     faclist = [fac]
    # print(monlists, monlist1, monlist2, monlist3)
    FOBQTY_FAC = pd.DataFrame(columns=['工廠', '季節', '客戶', '項目'])
    if len(monlist1) > 0:
        FOBQTY_FAC1 = DialyFob.objects.get_Dialy_FAC([monlist1[0], monlist1[-1]], faclist, fobonly,
                                                     showfac,
                                                     showcst)  # 0: fob&qty, 1:fob, 2:qty 實際
        FOBQTY_FAC1.drop('匯總', axis=1, inplace=True)
        FOBQTY_FAC = pd.merge(FOBQTY_FAC, FOBQTY_FAC1, on=['工廠', '季節', '客戶', '項目', ],
                              how='outer', )

    # 2025.10.18 改為只取日結3
    # if len(monlist2) > 0:
    #     FOBQTY_FAC2 = Plan_erp.objects.get_Plan_Dialy_FAC([monlist2[0], monlist2[-1]], faclist,
    #     fobonly, showfac,
    #                                                       showcst)  # 0: fob&qty, 1:fob,
    #                                                       2:qty 小排程F
    #     FOBQTY_FAC2.drop('匯總', axis=1, inplace=True)
    #     FOBQTY_FAC = pd.merge(FOBQTY_FAC, FOBQTY_FAC2, on=['工廠', '季節', '客戶', '項目', ], how='outer')
    #
    # if len(monlist3) > 0:
    #     FOBQTY_FAC3 = Fcs_Dialy.objects.get_Fcs_Dialy_FAC([monlist3[0], monlist3[-1]], faclist,
    #     fobonly, showfac,
    #                                                       showcst)  # 0: fob&qty, 1:fob, 2:qty 中排程
    #     FOBQTY_FAC3.drop('匯總', axis=1, inplace=True)
    #     FOBQTY_FAC = pd.merge(FOBQTY_FAC, FOBQTY_FAC3, on=['工廠', '季節', '客戶', '項目', ], how='outer')
    FOBQTY_FAC = FOBQTY_FAC.fillna(0, inplace=True)
    FOBQTY_FAC.sort_values('工廠', inplace=True)

    list = [monlists[i - 4] for i in range(4, FOBQTY_FAC.columns.size)]
    # 已經是文本
    FOBQTY_FAC['匯總'] = FOBQTY_FAC[list].sum(axis=1)

    FOBQTY_FAC.columns = ['#' + FOBQTY_FAC.columns[i] for i in
                          range(0, FOBQTY_FAC.columns.size)]  # 為了json的無序
    FOBQTY_FAC = build_formatters(FOBQTY_FAC)
    data = FOBQTY_FAC.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_fac_act(request, fac, halfyear, fobonly, showfac, showcst):  # 小排程產值(實際）
    monlist = get_month_list_from_halfyear_tag(halfyear)
    faclist = get_faclist(fac)
    FOBQTY_FAC_ACT = Plan_erp.objects.get_Plan_Dialy_FAC(monlist, faclist, fobonly, showfac,
                                                         showcst)  # 0: fob&qty, 1:fob, 2:qty

    FOBQTY_FAC_ACT.columns = ['#' + FOBQTY_FAC_ACT.columns[i] for i in
                              range(0, FOBQTY_FAC_ACT.columns.size)]  # 為了json的無序
    FOBQTY_FAC_ACT = build_formatters(FOBQTY_FAC_ACT)
    data = FOBQTY_FAC_ACT.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_fac_output(request, fac, halfyear, fobonly, showfac, showcst):
    """
    月度產值：
    已過月份 → 實際產值 DialyFob
    當月及未來 → 小排程 Plan_erp
    """

    monlists = get_month_list_from_halfyear_tag(halfyear)
    faclist = get_faclist(fac)

    now = datetime.now()
    curmon = now.strftime('%Y%m')

    # # 半年度/月度範圍
    # monlists = (
    #     pd.date_range(
    #         monlist[0] + '01',
    #         monlist[1] + '01',
    #         freq='MS'
    #     )
    #     .strftime('%Y%m')
    #     .tolist()
    # )
    # --------------------------------------------------
    # 分成 Actual / Plan
    # --------------------------------------------------
    actual_months = [mon for mon in monlists if mon < curmon]

    plan_months = [mon for mon in monlists if mon >= curmon]

    frames = []
    print(
        f'monlists:{monlists},curmon:{curmon},actual_months: {actual_months},plan_months: '
        f'{plan_months}')
    # --------------------------------------------------
    # 過去月份 → 實際
    # --------------------------------------------------
    if actual_months:
        df_actual = DialyFob.objects.get_Dialy_FAC([actual_months[0], actual_months[-1]], faclist,
            fobonly, showfac, showcst, )

        if not df_actual.empty:
            if '匯總' in df_actual.columns:
                df_actual.drop(columns=['匯總'], inplace=True, )
            df_actual.info()
            frames.append(df_actual)

    # --------------------------------------------------
    # 當月 + 未來 → 排程
    # --------------------------------------------------
    if plan_months:
        df_plan = Plan_erp.objects.get_Plan_Dialy_FAC([plan_months[0], plan_months[-1]], faclist,
            fobonly, showfac, showcst, )

        if not df_plan.empty:
            if '匯總' in df_plan.columns:
                df_plan.drop(columns=['匯總'], inplace=True, )
            df_plan.info()
            frames.append(df_plan)

    # --------------------------------------------------
    # 沒有資料
    # --------------------------------------------------
    if not frames:
        return JsonResponse([], safe=False,
            json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })

    # --------------------------------------------------
    # 合併 Actual + Plan
    # --------------------------------------------------
    key_columns = ['工廠', '季節', '客戶', '項目', ]

    df = frames[0]

    for frame in frames[1:]:
        df = pd.merge(df, frame, on=key_columns, how='outer', )

    # --------------------------------------------------
    # 補 0
    # --------------------------------------------------
    df = df.fillna(0, inplace=True)

    # --------------------------------------------------
    # 工廠排序
    # --------------------------------------------------
    if '工廠' in df.columns:
        df.sort_values('工廠', inplace=True, )

    # --------------------------------------------------
    # 匯總
    # --------------------------------------------------
    month_columns = [mon for mon in monlists if mon in df.columns]

    df['匯總'] = df[month_columns].sum(axis=1)

    # --------------------------------------------------
    # JSON 欄位加 #
    # --------------------------------------------------
    df.columns = ['#' + str(col) for col in df.columns]

    # --------------------------------------------------
    # Formatter
    # --------------------------------------------------
    df = build_formatters(df)

    data = df.to_dict('records')

    return JsonResponse(data, safe=False,
        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, }, )
# def json_pounplan_sch(request, fac, halfyear, fobonly, showfac, showcst):  # 未排金額
#     monlist = get_month_list_from_halfyear_tag(halfyear)
#     if fac == 'PKI':
#         faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
#     else:
#         faclist = [fac]
#
#     FOBQTY_POUNPLAN_FCS = PO_prog_cal.objects.get_pounplan(monlist, faclist, fobonly, showfac,
#                                                            showcst)  # 0: fob&qty, 1:fob, 2:qty
#     FOBQTY_POUNPLAN_FCS.columns = ['#' + FOBQTY_POUNPLAN_FCS.columns[i] for i in
#                                    range(0, FOBQTY_POUNPLAN_FCS.columns.size)]  # 為了json的無序
#     FOBQTY_POUNPLAN_FCS = build_formatters(FOBQTY_POUNPLAN_FCS)
#     data = FOBQTY_POUNPLAN_FCS.to_dict('records')
#     return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False,
#     'ensure_ascii': False, })

# def json_planed_sch(request, fac, halfyear, fobonly, showfac, showcst):  # 已排金額
#     monlist = get_month_list_from_halfyear_tag(halfyear)
#     if fac == 'PKI':
#         faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
#     else:
#         faclist = [fac]
#
#     FOBQTY_PLANED_FCS = PO_prog_cal.objects.get_planed(monlist, faclist, fobonly, showfac,
#                                                        showcst)  # 0: fob&qty, 1:fob, 2:qty
#
#     FOBQTY_PLANED_FCS.columns = ['#' + FOBQTY_PLANED_FCS.columns[i] for i in
#                                  range(0, FOBQTY_PLANED_FCS.columns.size)]  # 為了json的無序
#     FOBQTY_PLANED_FCS = build_formatters(FOBQTY_PLANED_FCS)
#     data = FOBQTY_PLANED_FCS.to_dict('records')
#     return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False,
#     'ensure_ascii': False, })

# def json_poundone(request, fac, halfyear, fobonly, showfac, showcst):  # 未做金額
#     monlist = get_month_list_from_halfyear_tag(halfyear)
#     if fac == 'PKI':
#         faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
#     else:
#         faclist = [fac]
#
#     FOBQTY_POUNDONE = PO_prog_cal.objects.get_poundone(monlist, faclist, fobonly, showfac,
#                                                        showcst)  # 0: fob&qty, 1:fob, 2:qty
#     FOBQTY_POUNDONE.columns = ['#' + FOBQTY_POUNDONE.columns[i] for i in
#                                range(0, FOBQTY_POUNDONE.columns.size)]  # 為了json的無序
#     FOBQTY_POUNDONE = build_formatters(FOBQTY_POUNDONE)
#     data = FOBQTY_POUNDONE.to_dict('records')
#     return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False,
#     'ensure_ascii': False, })

def json_podone(request):  # 已完成的
    fac = request.GET.get('fac', 'PKI')
    fobonly = request.GET.get('fobonly', 1)
    showfac = request.GET.get('showfac', 1)
    showcst = request.GET.get('showcst', 0)
    key = request.GET.get('key', 'FOB')
    group_cus = request.GET.get('group_cus', '0') == '1'
    faclist = get_faclist(fac)
    FOBQTY_PODONE = PO_prog_cal.objects.get_podone(key, faclist, group_cus,fobonly, showfac, showcst,
                                                   'E1M')  # 0: fob&qty, 1:fob, 2:qty
    FOBQTY_PODONE.columns = ['#' + FOBQTY_PODONE.columns[i] for i in
                             range(0, FOBQTY_PODONE.columns.size)]  # 為了json的無序
    FOBQTY_PODONE = build_formatters(FOBQTY_PODONE)
    data = FOBQTY_PODONE.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
# def json_pobalance(request, fac, halfyear, fobonly, showfac, showcst):  # 欠數
#     if halfyear == 'top':
#         halfyear = gethalfyear('{:%Y%m}'.format(datetime.now()))
#
#     monlist = get_month_list_from_halfyear_tag(halfyear)
#     faclist = get_faclist(fac)
#     FOBQTY_PODONE = PO_prog_cal.objects.get_pobanlance(monlist, faclist, fobonly, showfac,
#                                                        showcst)  # 0: fob&qty, 1:fob, 2:qty
#     # print(FOBQTY_PODONE.head(),'aaaaaaaaaaaaaaaaaaaaaaaaaaaa')
#     FOBQTY_PODONE.columns = ['#' + FOBQTY_PODONE.columns[i] for i in
#                              range(0, FOBQTY_PODONE.columns.size)]  # 為了json的無序
#     FOBQTY_PODONE = build_formatters(FOBQTY_PODONE)
#     data = FOBQTY_PODONE.to_dict('records')
#     return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False,
#     'ensure_ascii': False, })


def json_pobuy(request, fac, halfyear, fobonly, showfac, showcst):  # 欠數
    if halfyear == 'top':
        halfyear = gethalfyear('{:%Y%m}'.format(datetime.now()))

    monlist = get_month_list_from_halfyear_tag(halfyear)
    # if fac == 'PKI':
    #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
    # else:
    #     faclist = [fac]
    faclist = get_faclist(fac)
    POBUY = Polist.objects.get_pobuy(monlist, faclist, fobonly, showfac,
                                     showcst)  # 0: fob&qty, 1:fob, 2:qty
    POBUY.columns = ['#' + POBUY.columns[i] for i in range(0, POBUY.columns.size)]  # 為了json的無序
    POBUY = build_formatters(POBUY)
    data = POBUY.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_poprog_cal2(request):
    def get_working_days(start_date, end_date, holidays):
        return np.busday_count(start_date, end_date + timedelta(days=1), weekmask='1111110',
            holidays=holidays)
    print('json_poprog_cal')
    fac_selected = request.GET.get('fac', 'A').strip()
    lt_raw = request.GET.get('lt', '30')
    hide_zero = request.GET.get('hide_zero', '1')  # 💡 接收隱藏零的參數，預設為 '1' (隱藏)

    fac = [fac_selected] if fac_selected else ['A']

    try:
        lt = int(lt_raw)
    except ValueError:
        lt = 15

    today = datetime.today()
    end_date = today + timedelta(days=int(lt))

    # 2. 讀取並處理出貨 PO 資料
    po_qs = PO_prog_cal.objects.filter(section_text='E1M', ftyname_text__in=fac,
                                       crd_date__gte=today, crd_date__lt=end_date).values()

    dfpo = pd.DataFrame.from_records(po_qs)

    if dfpo.empty:
        return JsonResponse([], safe=False)

    dfpo = dict_diangoChange(dfpo, 'po_prog_cal', False)
    dfpo['STYLE'] = dfpo['STYLE'].map(lambda s: style2cstyle(s))
    dfpo.rename(columns={"調控分廠": '工廠'}, inplace=True)
    dfpo['出貨方式'].fillna('TBA', inplace=True)

    # 篩選並建立樞紐表
    dfpo = dfpo[(dfpo['分配完成1'] == 'NG') & (dfpo['出貨方式'] != 'SB')]
    if dfpo.empty:
        return JsonResponse([], safe=False)

    dfpo = pd.pivot_table(dfpo, index=['客戶', '季別', 'BUY', 'STYLE', '最新交期', '工廠'],
        values=['加裁數', '欠數1'], aggfunc=np.sum, fill_value=0).reset_index()

    dfpo.rename(columns={'欠數1': '欠數'}, inplace=True)
    dfpo['最新交期'] = pd.to_datetime(dfpo['最新交期']).dt.date

    styles = dfpo['STYLE'].unique().tolist()
    # mpos = dfpo['MPO'].unique().tolist()
    # 3. 獲取並處理 DialyFob 產能數據
    # 歷史產能拉回 60 天
    history_start = today - timedelta(days=60)
    data_raw = DialyFob.objects.filter(fty_text__in=fac, hour_int__gt=0, style_text__in=styles,
        prod_date__gte=history_start).values('fty_text', 'group_text', 'prod_date').annotate(
        QTY=Sum("qty_int"), STY=Max("style_text"),
        HOURS=Sum("wkhour_float") / Avg("sewingworker_int"))

    data = pd.DataFrame.from_records(data_raw)
    ot_qty_dict = {}

    if not data.empty:
        data['prod_date'] = pd.to_datetime(data['prod_date']).dt.date
        data.sort_values(['fty_text', 'group_text', 'prod_date'], ascending=False, inplace=True)

        # 逐款、逐組計算標竿產能 (eva_ABC)
        for s in styles:
            df_style_all = data[data['STY'] == s]
            if df_style_all.empty or len(s) <= 2:
                continue

            unique_groups = df_style_all['group_text'].unique()
            for g in unique_groups:
                df = df_style_all[df_style_all['group_text'] == g].copy()
                df.rename(columns={"prod_date": "DATE", "group_text": "GROUP", "STY": "STYLE"},
                          inplace=True)

                # 呼叫您的產能評估函數
                A, B, C = eva_ABC(df, 5)
                # 🔑 修正：改以 (GROUP, 同款) 作為 Key，因為現場回饋產能是記錄在「同款」
                ot_qty_dict[(g, s)] = C * 9.5

    # 4. 🚀 效能優化核心：一次性撈出所有相關 ERP 排產計畫，避免在迴圈內反覆查詢資料庫 (解決 N+1 問題)
    # 取 dfpo 中最大的交期作為查詢上限
    max_ship_date = dfpo['最新交期'].max()
    erp_qs = Plan_erp.objects.filter(ftystyle_text__in=styles, plandate_date__gte=today,
        plandate_date__lte=max_ship_date).values('ftystyle_text', 'group_text', 'plandate_date',
                                                 'planqty_int')

    df_all_erp = pd.DataFrame(list(erp_qs))
    if not df_all_erp.empty:
        df_all_erp['plandate_date'] = pd.to_datetime(df_all_erp['plandate_date']).dt.date

    # 5. 遍歷 dfpo 計算推算與欠數
    result_records = []
    holidays_list = np.array(Holiday.objects.values_list('hdate_date', flat=True),
        dtype='datetime64[D]')

    for index, row in dfpo.iterrows():
        # mpo = row['MPO']
        style = row['STYLE']
        # same_style = row['同款']  # 取得同款欄位，用來對照產能
        factory = row['工廠']
        ship_date = row['最新交期']
        shortage_qty = row['欠數']

        # 從記憶體的 DataFrame 篩選，取代原先的資料庫查詢
        if not df_all_erp.empty:
            df_erp = df_all_erp[# (df_all_erp['mpo_text'] == mpo) &
                (df_all_erp['ftystyle_text'] == style) & (df_all_erp['plandate_date'] <= ship_date)]
        else:
            df_erp = pd.DataFrame()

        mpo_forecast_qty = 0

        if not df_erp.empty:
            # 1) 原始計劃數總和
            mpo_plan_qty = df_erp['planqty_int'].sum()

            # 計算交期剩餘工作天數
            # working_days = (ship_date - today.date()).days + 1
            # print(ship_date,today.date(),working_days)
            # working_days = max(working_days, 0)
            working_days = get_working_days(today.date(), ship_date, holidays_list)
            # 2) 逐個 GROUP 統計「推算」
            for group, group_df in df_erp.groupby('group_text'):
                min_plan_date_for_group = group_df['plandate_date'].min()

                # 如果該組最早生產日就是今天，採用推算產能
                if min_plan_date_for_group <= today.date():
                    daily_ot_qty = ot_qty_dict.get((group, style), 0)
                    mpo_forecast_qty += (
                                daily_ot_qty * working_days)  # print(f'working_days:{
                    # working_days} daily_ot_qty:{daily_ot_qty}')
                else:
                    # 否則維持原本的 ERP 計劃數
                    mpo_forecast_qty += group_df['planqty_int'].sum()

        else:
            mpo_plan_qty = 0
            mpo_forecast_qty = 0

        # 6. 🔑 修正縮排：確保不論 ERP 有無資料，都會正常執行欠數計算與紀錄寫入
        final_shortage = shortage_qty - mpo_plan_qty  # mpo_forecast_qty
        final_shortage = max(final_shortage, 0)
        mpo_forecast_qty = 0 if pd.isna(mpo_forecast_qty) else int(mpo_forecast_qty)
        result_records.append({# '客戶': row['客戶'],
            # '季別': row['季別'],
            # 'BUY': row['BUY'],
            'STYLE': style, # 'MPO': mpo,
            # '工廠': factory,
            'CRD': ship_date, 'BAL': shortage_qty, 'PLAN': int(mpo_plan_qty),
            'CAL': int(mpo_forecast_qty), 'S_PCS': int(final_shortage)})

    # 7. 轉換回最終結果 DataFrame
    df_final_report = pd.DataFrame(result_records)

    # 💡 新增過濾邏輯：如果前端要求隱藏零 (hide_zero == '1') 且 DataFrame 不為空
    if hide_zero == '1' and not df_final_report.empty:
        df_final_report = df_final_report[df_final_report['S_PCS'] > 0]

    if not df_final_report.empty:
        df_final_report.sort_values(by='CRD', ascending=True, inplace=True)  # 8. 輸出給前端
    # df_final_report['STYLE'] = df_final_report['STYLE'].map(lambda s: style2cstyle(s))
    data_out = df_final_report.to_dict('records') if not df_final_report.empty else []

    return JsonResponse(data_out, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False})
def json_poprog_cal(request, fac, lt, searchfield, showdetail):  # 欠數
    POPROG = PO_prog_cal.objects.get_poprog_cal(fac, lt, searchfield, showdetail)
    # POPROG.columns = ['#'+ POPROG.columns[i] for i in range(0, POPROG.columns.size)]  #為了json的無序
    POPROG = build_formatters(POPROG)
    data = POPROG[0:15].to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_notes_trace(request):  # 已排金額
    # notes= Notes_trace.objects.filter(used_bool=False,end_date__lt=datetime.datetime.today(),
    # trace_date__gte=datetime.datetime.today())
    data = []
    if request.user.is_authenticated:
        data = list(Notes_trace.objects.visible_to(request.user).active().order_by('trace_date').values(
            'trace_date', 'incharged_text', 'subject_text', 'desc_text', 'result_text'))
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_notes_group(request, fac):  # 已排金額
    data = pd.DataFrame.from_records(
        Group.objects.filter(catolog_text='WORKLINE', dept_text=fac).values())
    # data = data.to_dict('records')
    data = data[['name', 'memo_text']].to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_showkpi(request, catolog, dept, lt, showdetail):  # views.showkpi
    if dept == 'ALL':
        dept = ['A-DG', 'A-MR', 'C', 'TBA', 'PKI']
    if catolog == 'ALL':
        catolog = CATOLOG_ALL
    else:
        catolog = [catolog]

    grouplist = Group.objects.filter(catolog_text__in=catolog).values_list('name')

    kpidata = pd.DataFrame.from_records(Group_kpi.objects.filter(name__in=grouplist, mon_text__gte=(
            datetime.today() - relativedelta(months=lt)).strftime("%Y%m")).values())
    worktimedata = pd.DataFrame.from_records(Group_worktime.objects.filter(name__in=grouplist,
                                                                           mon_text__gte=(
                                                                                   datetime.today() - relativedelta(
                                                                               months=lt)).strftime(
                                                                               "%Y%m")).values())
    data = pd.merge(kpidata, worktimedata, on=['name', 'mon_text'], how='left')
    data['IE'] = data['kpi_float'] * 504
    data['RATE%'] = 100 * data['IE'] / data['monworkhours_float']
    data['Score/h'] = 3600 * data['kpi_float'] / data['monworkhours_float']
    data.rename(columns={"kpi_float": "Score", "monworkhours_float": "hours"}, inplace=True)
    data = pd.pivot_table(data, index=['name'], columns=['mon_text'],
                          values=['Score', 'hours', 'IE', 'RATE%', 'Score/h'],
                          aggfunc={'hours': 'sum', 'Score': 'sum', 'IE': 'sum', 'RATE%': 'mean',
                                   'Score/h': 'mean'}, fill_value=0, margins=True,
                          margins_name="匯總")

    data = data.stack(level=-2)  # trans fob
    data = data.stack(level=-1)  # trans po qty
    data = data.unstack(level=-1).fillna(0).reset_index()  # unstack crd mon
    data.rename(columns={"level_1": "項目", "name": "部門"}, inplace=True)

    data.reset_index(inplace=True)
    data.columns = [''.join(col).strip().replace('sum', '').replace('monworkhours_float', 'time')
                    for col in data.columns.values]
    data.columns = ['#' + data.columns[i] for i in range(0, data.columns.size)]  # 為了json的無序
    data = build_formatters(data, 1)

    if showdetail == 'False':
        data = data[data['#項目'] == 'RATE%']

    data = data.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_showkpiALL(request, lt=3):
    # 前端指定 KPI 類型
    kpi_type = request.GET.get('kpi', 'score_hour')
    catolog = CATOLOG_ALL
    group_catolog = pd.DataFrame.from_records(
        Group.objects.all().values('catolog_text', 'name', 'dept_text'))

    grouplist = Group.objects.filter(catolog_text__in=catolog).values_list('name', flat=True)

    start_month = (datetime.today() - relativedelta(months=lt)).strftime("%Y%m")

    # =====================================
    # KPI 計算區：依照前端指定類型切換
    # =====================================
    print(f'start month: {start_month}')
    if kpi_type == 'score_hour':
        kpidata = pd.DataFrame.from_records(
            Group_kpi.objects.filter(name__in=grouplist, mon_text__gte=start_month).values())

        worktimedata = pd.DataFrame.from_records(
            Group_worktime.objects.filter(name__in=grouplist, mon_text__gte=start_month).values())

        data = pd.merge(kpidata, worktimedata, on=['name', 'mon_text'], how='left')

        data = pd.merge(data, group_catolog, on=['name'], how='left')
        data.rename(columns={"kpi_float": "Score", "monworkhours_float": "hours"}, inplace=True)
        data = pd.pivot_table(data, index=['catolog_text', 'dept_text', 'mon_text'],
            values=['Score', 'hours'], aggfunc={'hours': 'sum', 'Score': 'sum'}, fill_value=0,
            margins=False)
        data['Score/h'] = (3600 * data['Score'] / data['hours'].replace(0, float('nan')))
        value_field = 'Score/h'


    elif kpi_type == 'cmt':
        # elif kpi_type == 'cmt':
        fobdata = pd.DataFrame.from_records(
            DialyFob.objects.filter(pmon_str__gte=start_month).annotate(mon_text=F('pmon_str'),
                CMT=ExpressionWrapper(1 * F('cmt_float'), output_field=IntegerField())).values(
                'fty_text', 'mon_text', 'CMT'))

        if fobdata.empty:
            data = pd.DataFrame(columns=['catolog_text', 'dept_text', 'mon_text', 'CMT'])
        else:
            # 按工廠及月份計算 CMT
            data = pd.pivot_table(fobdata, index=['fty_text', 'mon_text'], values=['CMT'],
                                  aggfunc={'CMT': 'sum'}, fill_value=0).reset_index()
            data['CMT'] = data["CMT"]/1000000 #*30.7
            data['catolog_text'] = data["fty_text"]
            data['dept_text'] = data["fty_text"]
        value_field = 'CMT'
    elif kpi_type == 'metric3':
        # 第三種 KPI 的計算公式放這裡
        return JsonResponse({'error': 'metric3 calculation not implemented'}, status=400)

    else:
        return JsonResponse({'error': 'Invalid KPI type'}, status=400)

    # =====================================
    # 共用輸出區：所有 KPI 使用相同格式
    # =====================================
    data = pd.pivot_table(data, index=['catolog_text', 'dept_text'], columns=['mon_text'],
        values=[value_field], aggfunc={value_field: 'mean'}, fill_value=0, margins=False)

    data.reset_index(inplace=True)

    data.columns = [''.join(col).strip().replace(value_field, '') for col in data.columns.values]

    data.rename(columns={"catolog_text": "項目", "dept_text": "部門"}, inplace=True)

    data.columns = ['#' + data.columns[i] for i in range(0, data.columns.size)]

    data = build_formatters(data, 1)

    data = data.to_dict('records')

    return JsonResponse(data, safe=False,
        json_dumps_params={'sort_keys': False, 'ensure_ascii': False})
def jons_event(request):  # 今天轉款
    event = Events.objects.filter(start_date=datetime.today()).values()
    # data = serializers.serialize('json', event)
    data = list(event)
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
class CJsonEncoder(json.JSONEncoder):
    """
    JSONEncoder subclass that knows how to encode date/time, decimal types and UUIDs.
    """
    def default(self, o):
        # See "Date Time String Format" in the ECMA-262 specification.
        if isinstance(o, datetime.datetime):
            r = o.isoformat()
            if o.microsecond:
                r = r[:23] + r[26:]
            if r.endswith('+00:00'):
                r = r[:-6] + 'Z'
            return r
        elif isinstance(o, datetime.date):
            return o.isoformat()
        elif isinstance(o, datetime.time):
            if is_aware(o):
                raise ValueError("JSON can't represent timezone-aware times.")
            r = o.isoformat()
            if o.microsecond:
                r = r[:12]
            return r
        elif isinstance(o, datetime.timedelta):
            return duration_iso_string(o)
        elif isinstance(o, decimal.Decimal):
            return str(o)
        elif isinstance(o, uuid.UUID):
            return str(o)
        elif isinstance(o, Promise):
            return six.text_type(o)
        elif isinstance(o, CallableBool):
            return bool(o)
        else:
            return super(DjangoJSONEncoder, self).default(o)
def json_project(request, catalog):
    # try:
    #     limit = int(request.GET.get("limit", 15))
    #     offset = int(request.GET.get("offset", 0))
    # except ValueError:
    #     limit = 15
    #     offset = 0
    # 获取前端送过来的额外查询条件
    search_buy = request.GET.get("buy", "").strip()
    # search_crd = request.GET.get("crd", "").strip()
    search_fct = request.GET.get("fct", "").strip()

    # Catalog remains required; USED ONLY controls whether unused rows are included.
    queryset = buyprojectdetail.objects.filter(buyproject__catolog_text=catalog)
    used_only = request.GET.get("used_only", "1").strip().lower() not in ("0", "false", "off", "no")
    if used_only:
        queryset = queryset.filter(used_bool=True)

    # 2. 动态串接过滤（注意：icontains 无法走索引，如果不需要模糊，推荐换成 exact）
    # 这里要改成等号
    if catalog == 'LEAN':
        if search_buy:
            try:
                month_year, month_number = (int(part) for part in search_buy.split('-', 1))
                if 1 <= month_number <= 12:
                    queryset = queryset.filter(prod_date__year=month_year, prod_date__month=month_number)
            except (TypeError, ValueError):
                pass
    elif search_buy:
        queryset = queryset.filter(buy_text__icontains=search_buy)

    # if search_crd:
    #     queryset = queryset.filter(crd_date__lt=search_crd)
    if search_fct:
        queryset = queryset.filter(ftytext_text__icontains=search_fct)

    # .values()
    # 破壞了
    # select_related（最致命）
    # 你在前面写了
    # select_related('buyproject')
    # 想进行联表缓存，但在最后取数据时用了
    # queryset.values()。在
    # Django
    # 中，.values()
    # 会让
    # select_related
    # 直接失效！ 它会丢弃已经联表的对象，重新生成一条极其复杂的原生
    # SQL
    # 去单独查询各个字段。如果你的
    # buyprojectdetail
    # 表字段很多（尤其是包含大文本或没有索引的字段），速度会断崖式下跌。
    # 3. 性能优化核心：不要盲目 values() 全表！只挑前端表格真正需要的字段！
    # 假设你的前端只需要 id, buy_text, crd_date 以及看板那几个字段 f1_plan_date, f2_plan_date...
    # 请在下方列表中【严格限制】只写用到的字段，这能减少 80% 的数据传输和内存消耗！
    needed_fields = ['id', 'used_bool', 'buy_text', 'crd_date', 'ftytext_text', 'f1_plan_date',
        'f2_plan_date', 'f3_plan_date', 'f4_plan_date', 'f5_plan_date', 'f6_plan_date',
        'f7_plan_date', 'f8_plan_date', 'f9_plan_date', 'f10_plan_date', 'f11_plan_date',
        'f12_plan_date', 'f13_plan_date', 'f14_plan_date', 'f15_plan_date', 'f16_plan_date',
        'f17_plan_date', 'f18_plan_date', 'f19_plan_date', 'f20_plan_date', 'f21_plan_date',
        'f22_plan_date', 'f23_plan_date', 'f24_plan_date', 'f25_plan_date', 'f26_plan_date',
        'f27_plan_date', 'f28_plan_date', 'f29_plan_date', 'f30_plan_date', ]

    # 4. 执行高效的 Count 和 切片查询
    total_count = queryset.count()  # 仅做条件计数

    # 使用 select_related 配合 values 没用，我们直接用 F() 表达式拉取关联表的字段（如有需要）
    # 比如如果需要关联表的某个字段，可以这样写：queryset = queryset.annotate(catalog_name=F('buyproject__catolog_text'))
    # 此时只向数据库索要指定列的数据，且完成了高效率的数据库分页
    # data = list(queryset.values(*needed_fields)[offset: offset + limit])
    data = list(queryset.values())

    return JsonResponse({"total": total_count, "rows": data}, safe=False,
        json_dumps_params={'sort_keys': False, 'ensure_ascii': False})
def jons_changeover(request, group, start, style):  # 轉款
    data = DialyFob.objects.filter(group_text=group, hour_int__gt=0, prod_date__gte=start,
                                   style_text=style).values('group_text', 'prod_date').annotate(
        FOB=Sum("fob_float"), CMT=Sum("cmt_float"), QTY=Sum("qty_int"), HRS=Sum("hour_int"),
        STY=Max("style_text"), CMT_H=Sum("cmt_float") / Sum("hour_int"), )
    data = pd.DataFrame(data)
    data['prod_date'] = data['prod_date'].map(lambda x: datetime.strftime(x, '%y%m%d'))
    data = pd.pivot_table(data, index=['group_text'], columns=['prod_date'], values=['CMT_H'],
                          aggfunc={np.sum}, fill_value=0)
    # data.sort_values(-'prod_date')
    chartlabels = data.columns.get_level_values(2).tolist()  # 取日期的栏位
    column_now = data.columns.values.tolist()[-1]
    column_pre = data.columns.values.tolist()[-2]

    data = data.fillna(0, inplace=True)

    data['CMT_P'] = (data[column_now] - data[column_pre]) / data[column_pre]
    data = data.fillna(0, inplace=True)
    data.reset_index(inplace=True)
    data.columns = [''.join(col).strip().replace('sum', '').replace('CMT_H', '') for col in
                    data.columns.values]
    data = data.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_showdailycustomer(request, fac, lt=7):  # views.showkpi
    fac = get_faclist(fac)
    data = pd.DataFrame.from_records(DialyFob.objects.get_customer(fac, lt))
    data.columns = ['#' + data.columns[i] for i in range(0, data.columns.size)]  # 為了json的無序

    data = data.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_showdailyot(request, fac, lt=7):  # views.showkpi
    fac = get_faclist(fac)
    data = pd.DataFrame.from_records(DialyFob.objects.get_groupot(fac, lt))
    data.columns = ['#' + data.columns[i] for i in range(0, data.columns.size)]  # 為了json的無序

    data = data.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_balance_excel(request, choised='DISPLAY'):  # 天地表
    newBALANCE = LOG_File.objects.get(memo_text='BALANCE CAPACITY')
    FILENAME = newBALANCE.F_file.path
    if choised == 'UPDATE':
        base_qs = Polist.objects.filter(poqty_int__gt=0).extra(
            select={'factoryname_text': 'factoryname_text',
                    'styletype': 'pki_style_fty.style_type_text',
                    'proctype_text': 'pki_style_fty.proctype_text',
                    'Similar_text': 'pki_style_fty.Similar_text',
                    'series_txt': 'pki_style_fty.series_text', }, tables=['pki_style_fty'],
            where=['pki_polist.sea_text=pki_style_fty.season_text',
                   'pki_polist.style_text=pki_style_fty.style_text']).annotate(
            AMT=Min(('amt_dec') * 1, output_field=IntegerField()),
            PRICE=Min(('fob_dec') * 1, output_field=IntegerField())).values('id', 'bulk_text',
                                                                            'series_txt',
                                                                            'customer_text',
                                                                            'sea_text',
                                                                            'style_text',
                                                                            'Similar_text',
                                                                            'buy_text', 'buy_date',
                                                                            'styletype',
                                                                            'planfty_text',
                                                                            'buy_text', 'mpo_text',
                                                                            'crd_date',
                                                                            'proctype_text',
                                                                            'crdmon_text', 'PRICE',
                                                                            'AMT',
                                                                            'poqty_int', ).order_by(
            'bulk_text')

        valuelist = ["bulk_text", "series_txt", "planfty_text", "customer_text", "sea_text",
                     "style_text", "Similar_text", "buy_text", "buy_date", "styletype",
                     "proctype_text", "crdmon_text", "poqty_int", "crd_date", "mpo_text", "PRICE",
                     "AMT"]

        UPDATE_BALANCE(FILENAME, base_qs, 'polist', valuelist)
        newBALANCE.save()  # 保存到数据库

    # wb = openpyxl.load_workbook(FILENAME)
    # ws = wb['update']
    # wb.save("xlsx-to-pdf.pdf", SaveFormat.PDF)
    data = pd.read_excel(FILENAME, sheet_name=0, header=0, index_col=None, na_values=[''],
                         engine='openpyxl')
    data = data.fillna('')
    # data = data.to_json(orient='records', indent=4)
    # data.columns = ['#' + data.columns[i] for i in range(0, data.columns.size)]  # 為了json的無序
    data = build_formatters(data)
    data = data.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_analysisFMS(request, halfyear, fieldlist):  # views.showkpi
    monlist = get_month_list_from_halfyear_tag(halfyear)
    SUNRISELIST = list(
        Group.objects.filter(~Q(sunriseline_text='X')).values_list('name', flat=True))
    # 這裏有多條記錄有會問題
    STYLETYPE = pd.DataFrame.from_records(
        Style_fty.objects.all().values('style_text', 'style_type_text_id').distinct())
    STYLETYPE = STYLETYPE.drop_duplicates(subset=['style_text', ], keep='last')

    data = pd.DataFrame.from_records(
        DialyFob.objects.filter(pmon_str__gte=monlist[0], pmon_str__lte=monlist[1]).values())
    data = data.drop(['Similar_text', 'style_text'], axis=1)

    data['BULKSMS'] = data['mpo_text'].apply(
        lambda s: 'SMS' if s.endswith("S") else 'BULK')  # B1裁剪欠
    # data['cSTYLE'] = data['style_text'].apply(lambda s: style2cstyle(s))  # B1裁剪欠
    data['FMS'] = data['group_text'].apply(
        lambda s: 'FMS' if (s in SUNRISELIST) else 'CLASS')  # B1裁剪欠
    data = pd.merge(data, STYLETYPE, left_on=['ftystyle_text'], right_on=['style_text'],
                    how='outer', )

    fieldlist = fieldlist.replace('FAC', 'fty_text').replace('TYPE', 'style_type_text_id')
    fieldlist = fieldlist.split(',')
    fieldlist.append('pmon_str')
    data = data[data['BULKSMS'] == 'BULK']
    data = pd.pivot_table(data, index=fieldlist, values=['cmt_float', 'hour_int'], aggfunc='sum',
                          fill_value=0, margins=False, margins_name='匯總')
    # data.info()
    data['CMT/H'] = data['cmt_float'] / data['hour_int']

    data.drop(columns=['cmt_float', 'hour_int'], inplace=True)
    # data['pmon_str'].fillna('abc',inplace=True)
    data = data.unstack('pmon_str').reset_index()
    data.fillna(0, inplace=True)
    data.rename(columns={"fty_text": "FAC", "style_type_text_id": "TYPE"}, inplace=True)
    data.columns = [''.join(col).strip().replace('sum', '').replace('CMT/H', '') for col in
                    data.columns.values]
    data.columns = ['#' + data.columns[i] for i in range(0, data.columns.size)]  # 為了json的無序
    data = build_formatters(data)
    data = data.to_dict('records')

    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
# ======================================================================
# 分析報表 prd/analysisview/  （大貨轉款 / 銷樣款數 / 產出分析）
#
# 結構：
#   json_analysis()            URL 入口：驗證參數、白名單派發、統一錯誤處理
#   json_qcocount() 等         只負責查詢資料庫
#   calc_qcocount() 等         純 pandas 計算（不碰資料庫，方便單獨測試）
# ======================================================================
import logging

logger = logging.getLogger(__name__)

# 前端維度名稱 → 欄位名稱（與 views.analysisView 共用）
ANALYSIS_DIMENSIONS = {
    '客戶': 'CSTNAME',
    '系列': 'series_text',
    '款式': 'style_type_text',
    '工廠': 'fty_text',
    '生產線': 'group_text',
    '同款': 'Similar_text',
}

# DialyFob 資料表本身有的欄位
_DIALYFOB_DIMS = ('CSTNAME', 'fty_text', 'group_text')
# DialyFob 沒有，必須從 Style_fty（款式主檔）帶入的欄位
_STYLE_DIMS = ('series_text', 'style_type_text', 'Similar_text')

# WK_HOURS = 車工出勤人工時 (wkhour_float)，同時也是 IE% 的分母
_FOB_MEASURES = ['FOB', 'HOURS', 'WK_HOURS', 'CMT', 'QTY', 'IE']


def _parse_dimensions(fieldlist):
    """'客戶,工廠' → {'客戶': 'CSTNAME', '工廠': 'fty_text'}；沒有有效維度時預設用客戶"""
    index_dict = {
        k: ANALYSIS_DIMENSIONS[k]
        for k in str(fieldlist).split(',')
        if k in ANALYSIS_DIMENSIONS
    }
    return index_dict or {'客戶': 'CSTNAME'}


def _month_range(halfyear):
    """回傳 (全部月份列表, 起始月, 結束月)。

    get_month_list_from_halfyear_tag 回傳半年內的全部 6 個月，
    起訖必須取 [0] 和 [-1]。原本用 [0] 和 [1] 只會查到前 2 個月。
    """
    months = get_month_list_from_halfyear_tag(halfyear)
    if not months:
        raise ValueError(f'無法解析半年標籤：{halfyear}')
    return months, months[0], months[-1]


def _pki_factories():
    return list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))


def _load_style_master():
    """款式主檔：每個款號只留一筆"""
    df = pd.DataFrame.from_records(
        Style_fty.objects.all().values('style_text', 'Similar_text', 'series_text', 'style_type_text')
    )
    if df.empty:
        return pd.DataFrame(columns=['style_text', 'Similar_text', 'series_text', 'style_type_text'])
    return df.drop_duplicates(subset=['style_text'], keep='last')


def _attach_style_dims(data, styletype):
    """從款式主檔帶入 系列 / 款式 / 同款；找不到時用工廠款號、客戶碼、TBA 補上"""
    data = data.merge(styletype, left_on='ftystyle_text', right_on='style_text', how='left')
    customer = data['mpo_text'].str[1:4].replace('', 'TBA')
    data['Similar_text'] = data['Similar_text'].fillna(data['ftystyle_text'])
    data['series_text'] = data['series_text'].fillna(customer)
    data['style_type_text'] = data['style_type_text'].fillna('TBA')
    return data


def _fmt(series, dec, suffix=''):
    """格式化成千分位字串（可加後綴，如 %）；空值顯示為空白（原本會顯示成 'nan'）"""
    return series.map(lambda x: '' if pd.isna(x) else format(x, f',.{dec}f') + suffix)


def _finalize(data, halfyear, index_dict, decimal_cols=None):  # noqa: index_dict 保留以便日後使用
    """統一輸出：維度改回中文、加 year 欄、千分位、欄名加 '#'（保持 JSON 欄位順序）"""
    # decimal_cols: {欄位: 小數位數} 或 {欄位: (小數位數, 後綴)}
    for col, spec in (decimal_cols or {}).items():
        if col in data.columns:
            dec, suffix = spec if isinstance(spec, tuple) else (spec, '')
            data[col] = _fmt(data[col], dec, suffix)

    # 欄位名稱改回中文（含「只選同款」時自動改用的工廠）
    data = data.rename(columns={v: k for k, v in ANALYSIS_DIMENSIONS.items()})
    data.columns = [str(c) for c in data.columns]
    data.insert(0, 'year', halfyear)
    data = build_formatters(data, 0)
    data.columns = ['#' + c for c in data.columns]

    # JSON 不允許 NaN
    data = data.astype(object).where(data.notna(), '')
    return data.to_dict('records')


# ----------------------------------------------------------------------
# 1. 大貨轉款
# ----------------------------------------------------------------------
def calc_qcocount(data, history, styletype, halfyear, vorh, index_dict, months=None):
    """
    data    : 本期大貨記錄 (mpo_text, ftystyle_text, group_text, pmon_str, prod_date, fty_text)
    history : 本期以前，每個 (group_text, ftystyle_text) 組合各一筆
    """
    if data.empty:
        return []

    data = data.merge(styletype, left_on='ftystyle_text', right_on='style_text', how='left')
    customer = data['mpo_text'].str[1:4].replace('', 'TBA')
    data['Similar_text'] = data['Similar_text'].fillna(data['ftystyle_text'])
    data['series_text'] = data['series_text'].fillna(customer)
    data['style_type_text'] = data['style_type_text'].fillna('TBA')
    data['CSTNAME'] = customer

    # 以前做過的款（pmon_str 設成 '2000' 排在最前面），用來判斷是不是「新款」
    if history is not None and not history.empty:
        history = history.merge(styletype[['style_text', 'Similar_text']],
                                left_on='ftystyle_text', right_on='style_text', how='left')
        history['Similar_text'] = history['Similar_text'].fillna(history['ftystyle_text'])
        history = history.drop_duplicates(subset=['group_text', 'Similar_text'], keep='last')
        history['pmon_str'] = '2000'
        data = pd.concat([data, history], axis=0, ignore_index=True)

    data = data.sort_values(['group_text', 'Similar_text', 'pmon_str', 'prod_date'])
    same_as_prev = (data['group_text'] == data['group_text'].shift(1)) & \
                   (data['Similar_text'] == data['Similar_text'].shift(1))
    data['newstyle'] = (~same_as_prev).astype(int)
    data = data[data['pmon_str'] > '2000'].copy()  # 移除輔助的歷史資料

    # 只選「同款」時沒有可分組的維度，改用工廠
    index = [v for v in index_dict.values() if v != 'Similar_text'] or ['fty_text']

    if vorh == 'h':
        pivot = data.groupby(index + ['pmon_str'])['Similar_text'].nunique() \
            .unstack(fill_value=0)
        if months:  # 沒有資料的月份也顯示（補 0），固定顯示完整 6 個月
            pivot = pivot.reindex(columns=months, fill_value=0)
        pivot = pivot.reset_index()
        pivot.columns.name = None
        pivot.columns = [c if i < len(index) else str(c) for i, c in enumerate(pivot.columns)]
    else:
        pivot = data.groupby(index + ['pmon_str']).agg(
            款數=('Similar_text', 'nunique'), 新款數=('newstyle', 'sum')).reset_index()

    # 每個維度在整個期間內的款數合計
    for k, v in index_dict.items():
        if v in index and v in pivot.columns:
            total = data.groupby(v)['Similar_text'].nunique().rename(f'{k}款數').reset_index()
            pivot = pivot.merge(total, on=v, how='left')

    pivot = pivot.fillna(0)
    return _finalize(pivot, halfyear, index_dict)


def json_qcocount(halfyear, vorh='h', index_dict=None):
    index_dict = index_dict or {'客戶': 'CSTNAME'}
    months, start, end = _month_range(halfyear)
    fty_list = _pki_factories()

    # 大貨 = MPO 不是以 S 結尾；篩選交給資料庫，少傳資料
    bulk = DialyFob.objects.filter(fty_text__in=fty_list).exclude(mpo_text='0').exclude(mpo_text__endswith='S')

    data = pd.DataFrame.from_records(
        bulk.filter(pmon_str__gte=start, pmon_str__lte=end).values(
            'mpo_text', 'ftystyle_text', 'group_text', 'pmon_str', 'prod_date', 'fty_text'))

    # 歷史資料只需要「哪個班做過哪個款」，用 distinct 在資料庫去重，
    # 不再把整個歷史明細載入記憶體
    history = pd.DataFrame.from_records(
        bulk.filter(pmon_str__lt=start).exclude(ftystyle_text='')
        .values('group_text', 'ftystyle_text').distinct())

    return calc_qcocount(data, history, _load_style_master(), halfyear, vorh, index_dict, months)


# ----------------------------------------------------------------------
# 2. 銷樣款數
# ----------------------------------------------------------------------
def calc_smsqcocount(data, styletype, halfyear, vorh, index_dict, months=None):
    if data.empty:
        return []

    dims = list(index_dict.values())
    if set(dims) & set(_STYLE_DIMS):
        data = _attach_style_dims(data, styletype)

    # 同一個款在期間內只算一次（保留最後出現的月份）
    # 先按月份排序，「保留最後一筆」才是確定的（否則取決於資料庫回傳順序）
    data = data.sort_values('pmon_str').drop_duplicates(subset=dims + ['ftystyle_text'], keep='last')
    counts = data.groupby(dims + ['pmon_str'])['ftystyle_text'].nunique()

    if vorh == 'h':
        result = counts.unstack(fill_value=0)
        if months:
            result = result.reindex(columns=months, fill_value=0)
        result = result.reset_index()
        result.columns.name = None
    else:
        result = counts.rename('款數').reset_index()

    return _finalize(result, halfyear, index_dict)


def json_smsqcocount(halfyear, vorh='h', index_dict=None):
    index_dict = index_dict or {'客戶': 'CSTNAME'}
    months, start, end = _month_range(halfyear)
    dims = list(index_dict.values())

    # 只查資料庫真正有的欄位；系列 / 款式 / 同款由款式主檔帶入
    # （原本直接 values('series_text') 會因 DialyFob 沒有該欄位而 500）
    native = [d for d in dict.fromkeys(dims) if d in _DIALYFOB_DIMS]
    fields = list(dict.fromkeys(native + ['mpo_text', 'ftystyle_text', 'pmon_str']))

    data = pd.DataFrame.from_records(
        DialyFob.objects.filter(fty_text__in=_pki_factories(), pmon_str__gte=start,
                                pmon_str__lte=end, mpo_text__endswith='S').values(*fields))

    return calc_smsqcocount(data, _load_style_master(), halfyear, vorh, index_dict, months)


# ----------------------------------------------------------------------
# 3. 產出分析
# ----------------------------------------------------------------------
def calc_analyoutput(data, styletype, halfyear, vorh, index_dict, months=None):
    if data.empty:
        return []

    dims = list(index_dict.values())
    if set(dims) & set(_STYLE_DIMS):
        data = _attach_style_dims(data, styletype)
    data[dims] = data[dims].fillna('TBA')

    # IE = 單件 IE（wkie_float）× 數量，先逐筆相乘再加總
    data['IE'] = data['wkie_float'].fillna(0) * data['qty_int'].fillna(0)

    data = data.rename(columns={'qty_int': 'QTY', 'hour_int': 'HOURS',
                                'fob_float': 'FOB', 'cmt_float': 'CMT',
                                'wkhour_float': 'WK_HOURS'})
    decimal_cols = {}

    if vorh == 'h':
        # 橫排：每個維度一列，合計整個期間
        result = data.groupby(dims)[_FOB_MEASURES].sum().reset_index()

        qty = result['QTY'].where(result['QTY'] != 0)  # 分母為 0 → 空值，不報錯
        hrs = result['HOURS'].where(result['HOURS'] != 0)
        result['FOB/PCS'] = result['FOB'] / qty
        result['FOB/H'] = result['FOB'] / hrs
        result['CMT/PCS'] = result['CMT'] / qty
        result['CMT/H'] = result['CMT'] / hrs
        # IE% = IE ÷ 車工出勤人工時(wkhour_float) × 100，顯示時加 % 符號
        result['IE%'] = 100 * result['IE'] / result['WK_HOURS'].where(result['WK_HOURS'] != 0)
        decimal_cols.update({'FOB/PCS': 2, 'FOB/H': 2, 'CMT/PCS': 2, 'CMT/H': 2, 'IE%': (1, '%')})

        # 生產線工時占比與排名（在同一工廠 / 生產線內）
        group_keys = [v for v in ('fty_text', 'group_text') if v in dims]
        if 'group_text' in group_keys:
            total = result.groupby(group_keys)['HOURS'].transform('sum')
            result['GROUPHRS'] = total
            result['GHRS%'] = 100 * result['HOURS'] / total.where(total != 0)
            result = result.sort_values(group_keys + ['HOURS'],
                                        ascending=[True] * len(group_keys) + [False])
            result['SN'] = result.groupby(group_keys).cumcount() + 1
            decimal_cols['GHRS%'] = 1
    else:
        # 直排：每個維度 × 項目（FOB/HOURS/CMT/QTY）一列，月份為欄
        monthly = data.groupby(dims + ['pmon_str'])[_FOB_MEASURES].sum().reset_index()
        qty = monthly['QTY'].where(monthly['QTY'] != 0)
        hrs = monthly['HOURS'].where(monthly['HOURS'] != 0)
        monthly['FOB/H'] = monthly['FOB'] / hrs
        monthly['CMT/PCS'] = monthly['CMT'] / qty
        monthly['CMT/H'] = monthly['CMT'] / hrs
        monthly['IE%'] = 100 * monthly['IE'] / monthly['WK_HOURS'].where(monthly['WK_HOURS'] != 0)

        # 項目顯示順序，以及每個項目的小數位數 / 後綴
        catalogs = _FOB_MEASURES + ['FOB/H', 'CMT/PCS', 'CMT/H', 'IE%']
        formats = {'FOB/H': (2, ''), 'CMT/PCS': (2, ''), 'CMT/H': (2, ''), 'IE%': (1, '%')}

        long = monthly.melt(id_vars=dims + ['pmon_str'], value_vars=catalogs,
                            var_name='catalog', value_name='value')
        result = long.pivot_table(index=dims + ['catalog'], columns='pmon_str',
                                  values='value', aggfunc='sum', fill_value=0)
        if months:
            result = result.reindex(columns=months, fill_value=0)
        result = result.reset_index()
        result.columns.name = None

        # 依指定順序排列項目（否則會按字母排序）
        result['_order'] = result['catalog'].map({c: i for i, c in enumerate(catalogs)})
        result = result.sort_values(dims + ['_order'], kind='stable').drop(columns='_order')

        # 同一欄不同列要用不同格式，所以逐列轉成字串
        month_cols = [c for c in result.columns if c not in dims + ['catalog']]
        specs = [formats.get(c, (0, '')) for c in result['catalog']]
        for c in month_cols:
            result[c] = [format(v, f',.{dec}f') + suffix for v, (dec, suffix) in zip(result[c], specs)]

    return _finalize(result, halfyear, index_dict, decimal_cols)


def json_analyoutput(halfyear, vorh='h', index_dict=None):
    index_dict = index_dict or {'客戶': 'CSTNAME'}
    months, start, end = _month_range(halfyear)
    dims = list(index_dict.values())

    native = [d for d in dict.fromkeys(dims) if d in _DIALYFOB_DIMS]
    fields = list(dict.fromkeys(native + [
        'mpo_text', 'ftystyle_text', 'qty_int', 'hour_int', 'fob_float', 'cmt_float',
        'wkie_float', 'wkhour_float', 'pmon_str']))

    data = pd.DataFrame.from_records(
        DialyFob.objects.filter(fty_text__in=_pki_factories(), pmon_str__gte=start,
                                pmon_str__lte=end).exclude(mpo_text__endswith='S')
        .values(*fields))

    return calc_analyoutput(data, _load_style_master(), halfyear, vorh, index_dict, months)


# ----------------------------------------------------------------------
# URL 入口
# ----------------------------------------------------------------------
def json_analysis(request, halfyear, jsonstr, vorh='h', fieldlist='客戶'):
    # 白名單：只允許這三個報表。原本用 globals()[jsonstr] 會讓任何人
    # 透過網址呼叫本模組內（含 import 進來）的任意函式。
    reports = {
        'json_qcocount': json_qcocount,
        'json_smsqcocount': json_smsqcocount,
        'json_analyoutput': json_analyoutput,
    }
    report = reports.get(jsonstr)
    if report is None:
        return JsonResponse({'error': f'未知的報表：{jsonstr}'}, status=404)

    if vorh not in ('h', 'v'):
        vorh = 'h'

    try:
        data = report(halfyear, vorh, _parse_dimensions(fieldlist))
    except Exception as exc:
        logger.exception('json_analysis failed: %s %s %s %s', halfyear, jsonstr, vorh, fieldlist)
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=500,
                            json_dumps_params={'ensure_ascii': False})

    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False})



# ======================================================================
# DASHBOARD（prd/analysisview/ 的 DASHBOARD 分頁）
# 今年半年 vs 去年同期（年份前四位 -1），逐月比較
# ======================================================================
import re

DASH_ITEMS = {'bulk': '大貨款數', 'sms': '銷樣款數', 'output': '產出分析'}   # 內部項目 → 款數報表名稱
# 訂單屬性：全部 = 大貨 + 銷樣；大貨 = MPO 不是以 S 結尾；銷樣 = MPO 以 S 結尾
DASH_ATTRS = {'all': '全部', 'bulk': '大貨', 'sms': '銷樣'}
# 「產生分析」清單的第一項：款數（依訂單屬性顯示 大貨款數 / 銷樣款數）
DASH_COUNT = '款數'
DASH_MEASURES = ['FOB', 'HOURS', 'WK_HOURS', 'CMT', 'QTY', 'IE', 'IE%',
                 'FOB/PCS', 'FOB/H', 'CMT/PCS', 'CMT/H']
# 各項目的顯示格式：(小數位數, 後綴)
DASH_FORMATS = {'IE%': (1, '%'), 'FOB/PCS': (2, ''), 'FOB/H': (2, ''),
                'CMT/PCS': (2, ''), 'CMT/H': (2, '')}
# 客戶篩選使用的欄位（DialyFob.CSTNAME）
_DASH_CUSTOMER_FIELD = 'CSTNAME'
_HALFYEAR_RE = re.compile(r'^\d{4}-(1st|2nd)$')


def _prev_halfyear(halfyear):
    """2026-1st → 2025-1st（只改前四位年份）"""
    year, rest = halfyear.split('-', 1)
    return f'{int(year) - 1}-{rest}'


def _split_csv(text):
    return [x for x in (text or '').split(',') if x.strip()]


def _dash_queryset(start, end, ftys, csts):
    """依工廠 / 客戶篩選；沒選 = 全部 PKI 工廠、全部客戶"""
    pki = _pki_factories()
    qs = DialyFob.objects.filter(
        fty_text__in=[f for f in ftys if f in pki] if ftys else pki,
        pmon_str__gte=start, pmon_str__lte=end)
    if csts:
        qs = qs.filter(**{f'{_DASH_CUSTOMER_FIELD}__in': csts})
    return qs


def calc_dash_series(item, data, styletype, months, measures):
    """
    回傳 {項目名稱: {'values': [每個月的數值], 'total': 半年匯總}}。
    沒有資料的月份：數量類為 0，比率類（分母為 0）為 None。

    匯總的算法：
      款數類   → 整個半年的不重複款數（不是各月相加，否則跨月出現的款會重複計算）
      數量類   → 各月加總
      比率類   → 用匯總後的分子 ÷ 分母（不是各月比率相加或平均）
    """
    if item in ('bulk', 'sms'):
        name = DASH_ITEMS[item]
        if data.empty:
            return {name: {'values': [0] * len(months), 'total': 0}}
        if item == 'bulk':
            data = data.merge(styletype[['style_text', 'Similar_text']],
                              left_on='ftystyle_text', right_on='style_text', how='left')
            data['Similar_text'] = data['Similar_text'].fillna(data['ftystyle_text'])
            counts = data.groupby('pmon_str')['Similar_text'].nunique()
            total = int(data['Similar_text'].nunique())
        else:
            # 同一個款在期間內只算一次（保留最後出現的月份），與「銷樣款數」報表一致
            data = data.sort_values('pmon_str').drop_duplicates(subset=['ftystyle_text'], keep='last')
            counts = data.groupby('pmon_str')['ftystyle_text'].nunique()
            total = int(len(data))
        return {name: {'values': [int(counts.get(m, 0)) for m in months], 'total': total}}

    # 產出分析
    data = data.copy()
    if not data.empty:
        data['IE'] = data['wkie_float'].fillna(0) * data['qty_int'].fillna(0)
    data = data.rename(columns={'qty_int': 'QTY', 'hour_int': 'HOURS', 'fob_float': 'FOB',
                                'cmt_float': 'CMT', 'wkhour_float': 'WK_HOURS'})
    base = ['FOB', 'HOURS', 'WK_HOURS', 'CMT', 'QTY', 'IE']
    if data.empty:
        monthly = pd.DataFrame(0.0, index=months, columns=base)
    else:
        monthly = data.groupby('pmon_str')[base].sum().reindex(months, fill_value=0)

    def build(frame):
        """frame：每月 DataFrame，或只有一列的「匯總」DataFrame → 各項目的 Series"""
        def ratio(num, den):
            d = frame[den].where(frame[den] != 0)
            return frame[num] / d
        out = {c: frame[c] for c in base}
        out['IE%'] = 100 * ratio('IE', 'WK_HOURS')
        out['FOB/PCS'] = ratio('FOB', 'QTY')
        out['FOB/H'] = ratio('FOB', 'HOURS')
        out['CMT/PCS'] = ratio('CMT', 'QTY')
        out['CMT/H'] = ratio('CMT', 'HOURS')
        return out

    def num(v):
        return None if pd.isna(v) else float(v)

    monthly_series = build(monthly)
    total_series = build(monthly.sum().to_frame().T)       # 先加總，再相除

    return {m: {'values': [num(v) for v in monthly_series[m]],
                'total': num(total_series[m].iloc[0])} for m in measures}


def _diff(c, p):
    return c - p if c is not None and p is not None else None


def _pct(c, p):
    return c / p * 100 if c is not None and p not in (None, 0) else None


def dash_compare(name, cur, prev):
    """
    cur / prev：calc_dash_series 的 {'values': [...], 'total': x}
    加上「今年 - 去年」和「今年 ÷ 去年 × 100」兩列（任一方沒有值或去年為 0 → None），
    每一列另外附上半年匯總（*_total）。
    """
    dec, suffix = DASH_FORMATS.get(name, (0, ''))
    cv, pv = cur['values'], prev['values']
    return {
        'name': name, 'decimals': dec, 'suffix': suffix,
        'cur': cv, 'prev': pv,
        'diff': [_diff(c, p) for c, p in zip(cv, pv)],
        'pct': [_pct(c, p) for c, p in zip(cv, pv)],
        'cur_total': cur['total'], 'prev_total': prev['total'],
        'diff_total': _diff(cur['total'], prev['total']),
        'pct_total': _pct(cur['total'], prev['total']),
    }


def _filter_style_type(df, styletype, types):
    """依「款式」(style_type_text) 篩選。DialyFob 沒有這個欄位，要靠款式主檔對應；
    主檔找不到的款式視為 'TBA'（與分析報表一致）。
    在 pandas 裡篩選，避免對資料庫送出上千個款號的 IN 條件。"""
    if df.empty or not types:
        return df
    master = styletype[['style_text', 'style_type_text']]
    df = df.merge(master, left_on='ftystyle_text', right_on='style_text', how='left')
    df['style_type_text'] = df['style_type_text'].fillna('TBA')
    df = df[df['style_type_text'].isin(types)]
    return df.drop(columns=['style_text', 'style_type_text'])


def _dash_load(item, halfyear, ftys, csts, types=None, styletype=None, attr='bulk'):
    """查詢某個半年的原始資料，並回傳 (月份列表, DataFrame)"""
    months, start, end = _month_range(halfyear)
    qs = _dash_queryset(start, end, ftys, csts)
    if item == 'bulk':
        qs = qs.exclude(mpo_text='0').exclude(mpo_text__endswith='S')
        fields = ['ftystyle_text', 'pmon_str']
    elif item == 'sms':
        qs = qs.filter(mpo_text__endswith='S')
        fields = ['ftystyle_text', 'pmon_str']
    else:
        # 產出分析依「訂單屬性」篩選：大貨 = 非 S 結尾，銷樣 = S 結尾，全部 = 不篩
        if attr == 'bulk':
            qs = qs.exclude(mpo_text__endswith='S')
        elif attr == 'sms':
            qs = qs.filter(mpo_text__endswith='S')
        fields = ['ftystyle_text', 'qty_int', 'hour_int', 'fob_float', 'cmt_float',
                  'wkie_float', 'wkhour_float', 'pmon_str']
    df = pd.DataFrame.from_records(qs.values(*fields))
    return months, _filter_style_type(df, styletype, types)


def json_dashboard(request, halfyear=None):
    """GET ?halfyear=2026-1st&attr=all|bulk|sms&fty=A,B&cst=X,Y&style=T1,T2&measures=款數,HOURS,IE"""
    halfyear = request.GET.get('halfyear', '')
    attr = request.GET.get('attr', 'all')
    if not _HALFYEAR_RE.match(halfyear):
        return JsonResponse({'error': f'年份格式錯誤：{halfyear}'}, status=400)
    if attr not in DASH_ATTRS:
        return JsonResponse({'error': f'未知的訂單屬性：{attr}'}, status=400)

    ftys = _split_csv(request.GET.get('fty'))
    csts = _split_csv(request.GET.get('cst'))
    types = _split_csv(request.GET.get('style'))

    # 「產生分析」：沒選 = ALL（款數 + 全部項目）；固定顯示順序
    valid = [DASH_COUNT] + DASH_MEASURES
    requested = _split_csv(request.GET.get('measures'))
    chosen = [m for m in valid if m in requested] or valid
    measures = [m for m in DASH_MEASURES if m in chosen]
    count_items = (['bulk', 'sms'] if attr == 'all' else [attr]) if DASH_COUNT in chosen else []

    prev = _prev_halfyear(halfyear)
    try:
        styletype = _load_style_master()
        sections = []

        # 款數：大貨款數、銷樣款數各自一張（沿用原本各自的算法）
        for item in count_items:
            cur_months, cur_data = _dash_load(item, halfyear, ftys, csts, types, styletype)
            prev_months, prev_data = _dash_load(item, prev, ftys, csts, types, styletype)
            cur_s = calc_dash_series(item, cur_data, styletype, cur_months, [])
            prev_s = calc_dash_series(item, prev_data, styletype, prev_months, [])
            sections += [dash_compare(n, cur_s[n], prev_s[n]) for n in cur_s]

        # 產出分析：依訂單屬性篩選
        if measures:
            cur_months, cur_data = _dash_load('output', halfyear, ftys, csts, types, styletype, attr)
            prev_months, prev_data = _dash_load('output', prev, ftys, csts, types, styletype, attr)
            cur_s = calc_dash_series('output', cur_data, styletype, cur_months, measures)
            prev_s = calc_dash_series('output', prev_data, styletype, prev_months, measures)
            sections += [dash_compare(n, cur_s[n], prev_s[n]) for n in cur_s]

        months = [m[-2:] for m in _month_range(halfyear)[0]]
    except Exception as exc:
        logger.exception('json_dashboard failed: %s %s', halfyear, attr)
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=500,
                            json_dumps_params={'ensure_ascii': False})

    return JsonResponse({
        'title': f'{halfyear} vs {prev}',
        'cur_year': halfyear[:4], 'prev_year': prev[:4],
        'months': months,                                  # 前端顯示 #04 … #09
        'item': f'訂單屬性：{DASH_ATTRS[attr]}',
        'sections': sections,
    }, json_dumps_params={'ensure_ascii': False})


def json_dashboard_options(request):
    """GET ?halfyear=2026-1st → 工廠、客戶的可選清單（客戶為該年與去年同期出現過的）"""
    halfyear = request.GET.get('halfyear', '')
    if not _HALFYEAR_RE.match(halfyear):
        return JsonResponse({'error': f'年份格式錯誤：{halfyear}'}, status=400)

    ftys = _pki_factories()
    start = _month_range(_prev_halfyear(halfyear))[1]
    end = _month_range(halfyear)[2]
    csts = (DialyFob.objects.filter(fty_text__in=ftys, pmon_str__gte=start, pmon_str__lte=end)
            .exclude(**{_DASH_CUSTOMER_FIELD: ''}).values_list(_DASH_CUSTOMER_FIELD, flat=True)
            .distinct().order_by(_DASH_CUSTOMER_FIELD))
    styles = sorted({t for t in _load_style_master()['style_type_text'].dropna() if str(t).strip()})
    return JsonResponse({'factories': sorted(ftys), 'customers': [c for c in csts if c],
                         'styles': styles + ['TBA'],    # TBA = 款式主檔找不到的款
                         'measures': [DASH_COUNT] + DASH_MEASURES},
                        json_dumps_params={'ensure_ascii': False})


# ======================================================================
# 訂單分析（prd/orderanalysis/）
# 資料來源：PO_erp（實際訂單）+ Polist 中 bulk_text='FCS' 的預測單
#   * MPO 尾碼不是 S、Q
#   * BUY 開頭不是 S、P
# 季度（如 FA26）與上一年同季度（FA25，只改最後兩位年份）逐項比較。
# ======================================================================
import re

OA_BULK_TYPE = 'FCS'                 # Polist 只取這種訂單類型
OA_MPO_EXCLUDE_ENDS = ('S', 'Q')     # MPO 尾碼不是
OA_BUY_EXCLUDE_STARTS = ('S', 'P')    # BUY 不是以這些字母開頭
_SEASON_RE = re.compile(r'^[A-Z]{2}\d{2}$')

# 分析維度（前端名稱 → DataFrame 欄位）
OA_DIMENSIONS = {'客戶': 'customer', '款式': 'prodtype', '系列': 'series'}
# PO_erp.amt_dec 是原幣（美金）；Polist 在 erp_import.update_polist 寫入時一律 × 7.8（港幣）。
# 兩個來源要用同一個單位相加，所以 PO_erp 的金額也 × 7.8，與 Polist 及其他報表一致。
# 想改成以美金顯示：把這個值改為 1，並把 Polist(FCS) 的金額除以 7.8。
OA_ERP_TO_POLIST_RATE = 7.8
OA_METRICS = ['amt', 'qty', 'styles', 'pcs_style', 'fob_pcs', 'pc']
OA_FORMATS = {'amt': 0, 'qty': 0, 'styles': 0, 'pcs_style': 0, 'fob_pcs': 2, 'pc': 1}


def _oa_parse_seasons(text):
    """'FA26,HO26' → (['FA26','HO26'], 對照的上一年 ['FA25','HO25'])；不同年份或格式錯誤會丟出 ValueError"""
    seasons = sorted({x.strip().upper() for x in str(text or '').split(',') if x.strip()})
    if not seasons:
        raise ValueError('請選擇季度')
    bad = [s for s in seasons if not _SEASON_RE.match(s)]
    if bad:
        raise ValueError(f'季度格式錯誤：{",".join(bad)}')
    if len({s[-2:] for s in seasons}) > 1:
        raise ValueError('只能同時選擇同一個年份的季度')
    prev = [f'{s[:2]}{int(s[-2:]) - 1:02d}' for s in seasons]
    return seasons, prev


def _oa_style_master():
    """STYLE_FTY：每個款號取最新的一筆（id 最大）→ 同款、系列"""
    df = pd.DataFrame.from_records(
        Style_fty.objects.exclude(style_text__isnull=True).order_by('id')
        .values('style_text', 'Similar_text', 'series_text'))
    if df.empty:
        return pd.DataFrame(columns=['style_text', 'Similar_text', 'series_text'])
    return df.drop_duplicates(subset=['style_text'], keep='last')


def _oa_apply_rules(qs, buy_field='buy_text', mpo_field='mpo_text'):
    """MPO 尾碼不是 S、Q；BUY 開頭不是 S、P"""
    for ch in OA_MPO_EXCLUDE_ENDS:
        qs = qs.exclude(**{f'{mpo_field}__endswith': ch})
    for ch in OA_BUY_EXCLUDE_STARTS:
        qs = qs.exclude(**{f'{buy_field}__startswith': ch})
    return qs


def oa_convert_erp(erp_df):
    """PO_erp 的金額換算成與 Polist 相同的單位（港幣）"""
    if erp_df is not None and not erp_df.empty:
        erp_df = erp_df.copy()
        erp_df['amt'] = pd.to_numeric(erp_df['amt'], errors='coerce').fillna(0) * OA_ERP_TO_POLIST_RATE
    return erp_df




def _oa_load_catalog(seasons, ftys):
    """新報表專用：保留 SEASON 欄位，FTY 僅使用資料庫實際 A/B/C。"""
    erp = _oa_apply_rules(PO_erp.objects.filter(season_text__in=seasons, ftyname_text__in=['A', 'B', 'C']))
    fcs = _oa_apply_rules(Polist.objects.filter(bulk_text=OA_BULK_TYPE, sea_text__in=seasons, planfty_text__in=['A', 'B', 'C']))
    if ftys:
        erp = erp.filter(ftyname_text__in=ftys)
        fcs = fcs.filter(planfty_text__in=ftys)
    erp_df = pd.DataFrame.from_records(erp.values('season_text', 'customer_text', 'ftyname_text', 'prodtype_text', 'ftystyle_text', 'style_text').annotate(qty=Sum('poqty_int'), amt=Sum('amt_dec')))
    fcs_df = pd.DataFrame.from_records(fcs.values('sea_text', 'customer_text', 'planfty_text', 'prodtype_text', 'series_text', 'ftystyle_text', 'style_text').annotate(qty=Sum('poqty_int'), amt=Sum('amt_dec')))
    erp_df = erp_df.rename(columns={'season_text': 'season', 'customer_text': 'customer', 'ftyname_text': 'factory', 'prodtype_text': 'prodtype'})
    fcs_df = fcs_df.rename(columns={'sea_text': 'season', 'customer_text': 'customer', 'planfty_text': 'factory', 'prodtype_text': 'prodtype', 'series_text': 'series'})
    return oa_convert_erp(erp_df), fcs_df


def _oa_prepare_catalog(erp_df, fcs_df, master):
    frames = [df for df in (erp_df, fcs_df) if df is not None and not df.empty]
    if not frames:
        return pd.DataFrame(columns=['season', 'customer', 'factory', 'prodtype', 'style', 'similar', 'qty', 'amt'])
    data = pd.concat(frames, ignore_index=True)
    data['style'] = data['ftystyle_text'].where(data['ftystyle_text'].fillna('') != '', data['style_text']).fillna('')
    data = data.merge(master[['style_text', 'Similar_text']], left_on='style', right_on='style_text', how='left')
    data['similar'] = data['Similar_text'].where(data['Similar_text'].fillna('') != '', data['style'])
    for col in ('season', 'customer', 'factory', 'prodtype'):
        data[col] = data[col].fillna('').replace('', 'TBA')
    data['qty'] = pd.to_numeric(data['qty'], errors='coerce').fillna(0).astype(float)
    data['amt'] = pd.to_numeric(data['amt'], errors='coerce').fillna(0).astype(float)
    return data[['season', 'customer', 'factory', 'prodtype', 'style', 'similar', 'qty', 'amt']]


def _oa_catalog_metrics(df):
    qty, amt = float(df['qty'].sum()), float(df['amt'].sum())
    styles = int(df['similar'].nunique())
    return {'styles': styles, 'qty': qty, 'amt': amt, 'amt_pcs': amt / qty if qty else None, 'pcs_count': qty / styles if styles else None}


def json_orderanalysis_catalog(request):
    """新分頁分類統計：按 SEASON / CST / TYPE 分段，工廠欄固定 A、B、C、TTL。"""
    seasons = _split_csv(request.GET.get('season'))
    ftys = [f for f in _split_csv(request.GET.get('fty')) if f in ('A', 'B', 'C')]
    catalogs = [c for c in _split_csv(request.GET.get('catalog')) if c in ('SEASON', 'CST', 'TYPE')]
    if not seasons:
        return JsonResponse({'error': '請至少選擇一個 SEASON'}, status=400, json_dumps_params={'ensure_ascii': False})
    try:
        data = _oa_prepare_catalog(*_oa_load_catalog(seasons, ftys), _oa_style_master())
        dimensions = {'SEASON': 'season', 'CST': 'customer', 'TYPE': 'prodtype'}
        sections = []
        for catalog in catalogs:
            col = dimensions[catalog]
            groups = []
            for label, group in data.groupby(col, dropna=False):
                values = {factory: _oa_catalog_metrics(group[group['factory'] == factory]) for factory in ('A', 'B', 'C')}
                values['TTL'] = _oa_catalog_metrics(group)
                groups.append({'label': str(label), 'factories': values})
            groups.sort(key=lambda x: -(x['factories']['TTL']['amt'] or 0))
            total = {factory: _oa_catalog_metrics(data if factory == 'TTL' else data[data['factory'] == factory]) for factory in ('A', 'B', 'C', 'TTL')}
            sections.append({'name': catalog, 'groups': groups, 'total': total})
    except Exception as exc:
        logger.exception('json_orderanalysis_catalog failed: %s', request.GET.dict())
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=500, json_dumps_params={'ensure_ascii': False})
    return JsonResponse({'sections': sections}, json_dumps_params={'ensure_ascii': False})


def _oa_load(seasons, ftys, csts):
    """
    讀取兩個來源並統一欄位：
      customer / factory / prodtype / series / style / qty / amt
    在資料庫先按款式加總，減少傳回的資料量。
    """
    erp = _oa_apply_rules(PO_erp.objects.filter(season_text__in=seasons))
    fcs = _oa_apply_rules(Polist.objects.filter(bulk_text=OA_BULK_TYPE, sea_text__in=seasons))
    if ftys:
        erp = erp.filter(ftyname_text__in=ftys)
        fcs = fcs.filter(planfty_text__in=ftys)
    if csts:
        erp = erp.filter(customer_text__in=csts)
        fcs = fcs.filter(customer_text__in=csts)

    erp_df = pd.DataFrame.from_records(
        erp.values('customer_text', 'ftyname_text', 'prodtype_text', 'ftystyle_text', 'style_text')
        .annotate(qty=Sum('poqty_int'), amt=Sum('amt_dec')))
    fcs_df = pd.DataFrame.from_records(
        fcs.values('customer_text', 'planfty_text', 'prodtype_text', 'series_text', 'ftystyle_text', 'style_text')
        .annotate(qty=Sum('poqty_int'), amt=Sum('amt_dec')))

    erp_df = erp_df.rename(columns={'customer_text': 'customer', 'ftyname_text': 'factory',
                                    'prodtype_text': 'prodtype'})
    fcs_df = fcs_df.rename(columns={'customer_text': 'customer', 'planfty_text': 'factory',
                                    'prodtype_text': 'prodtype', 'series_text': 'series'})
    return oa_convert_erp(erp_df), fcs_df


def oa_prepare(erp_df, fcs_df, master):
    """合併兩個來源，補上 同款 / 系列 / 款式 的預設值"""
    frames = [df for df in (erp_df, fcs_df) if df is not None and not df.empty]
    if not frames:
        return pd.DataFrame(columns=['customer', 'factory', 'prodtype', 'series', 'style', 'similar', 'qty', 'amt'])
    data = pd.concat(frames, ignore_index=True)
    if 'series' not in data.columns:
        data['series'] = None

    # 款號：優先工廠款號，沒有就用 STYLE
    data['style'] = data['ftystyle_text'].where(data['ftystyle_text'].fillna('') != '', data['style_text'])
    data['style'] = data['style'].fillna('')

    data = data.merge(master[['style_text', 'Similar_text', 'series_text']].rename(
        columns={'series_text': 'master_series'}), left_on='style', right_on='style_text', how='left')
    data['similar'] = data['Similar_text'].where(data['Similar_text'].fillna('') != '', data['style'])
    series = data['series'].where(data['series'].fillna('') != '', data['master_series'])
    data['series'] = series.fillna('').replace('', 'TBA')
    data['prodtype'] = data['prodtype'].fillna('').replace('', 'TBA')
    data['customer'] = data['customer'].fillna('').replace('', 'TBA')
    data['factory'] = data['factory'].fillna('').replace('', 'TBA')
    data['qty'] = pd.to_numeric(data['qty'], errors='coerce').fillna(0).astype(float)
    data['amt'] = pd.to_numeric(data['amt'], errors='coerce').fillna(0).astype(float)
    return data[['customer', 'factory', 'prodtype', 'series', 'style', 'similar', 'qty', 'amt']]


def _oa_metrics(df, total_amt):
    """一組資料的 FOB AMT / QTY / STYLE COUNT / PCS/STYLE / FOB/PCS / PC"""
    amt, qty = float(df['amt'].sum()), float(df['qty'].sum())
    styles = int(df['similar'].nunique())          # STYLE COUNT 按同款計算
    return {
        'amt': amt, 'qty': qty, 'styles': styles,
        'pcs_style': qty / styles if styles else None,
        'fob_pcs': amt / qty if qty else None,
        'pc': amt / total_amt * 100 if total_amt else None,   # 占總計（FOB AMT）
    }


def _oa_diff(c, p):
    return c - p if c is not None and p is not None else None


def _oa_pct(c, p):
    return c / p * 100 if c is not None and p not in (None, 0) else None


def oa_compare(cur, prev, dim_col):
    """
    cur / prev：已 oa_prepare 的 DataFrame；dim_col=None 表示只看總計。
    回傳 {'groups': [...], 'total': {...}}，每個區塊含 cur / prev / diff / pct 四組指標。
    """
    cur_total = float(cur['amt'].sum())
    prev_total = float(prev['amt'].sum())

    def block(label, c_df, p_df):
        c = _oa_metrics(c_df, cur_total) if len(c_df) else \
            {'amt': 0.0, 'qty': 0.0, 'styles': 0, 'pcs_style': None, 'fob_pcs': None, 'pc': 0.0 if cur_total else None}
        p = _oa_metrics(p_df, prev_total) if len(p_df) else \
            {'amt': 0.0, 'qty': 0.0, 'styles': 0, 'pcs_style': None, 'fob_pcs': None, 'pc': 0.0 if prev_total else None}
        return {'label': label, 'cur': c, 'prev': p,
                'diff': {k: _oa_diff(c[k], p[k]) for k in OA_METRICS},
                'pct': {k: _oa_pct(c[k], p[k]) for k in OA_METRICS}}

    groups = []
    if dim_col:
        keys = sorted(set(cur[dim_col]) | set(prev[dim_col]))
        cur_g = {k: g for k, g in cur.groupby(dim_col)}
        prev_g = {k: g for k, g in prev.groupby(dim_col)}
        empty = cur.iloc[0:0]
        groups = [block(k, cur_g.get(k, empty), prev_g.get(k, empty)) for k in keys]
        groups.sort(key=lambda b: -(b['cur']['amt'] or 0))     # 依今年 FOB AMT 由大到小

    total = block('總計', cur, prev)
    if cur_total:
        total['cur']['pc'] = 100.0
    if prev_total:
        total['prev']['pc'] = 100.0
    total['diff']['pc'] = _oa_diff(total['cur']['pc'], total['prev']['pc'])
    total['pct']['pc'] = _oa_pct(total['cur']['pc'], total['prev']['pc'])
    return {'groups': groups, 'total': total}


def calc_orderanalysis(cur, prev, dims):
    """dims：要分析的維度名稱列表（客戶/款式/系列）；空 = ALL（只有總計）"""
    if not dims:
        return [dict(name='ALL', **oa_compare(cur, prev, None))]
    return [dict(name=d, **oa_compare(cur, prev, OA_DIMENSIONS[d])) for d in dims]


def json_orderanalysis(request):
    """GET ?season=FA26,HO26&fty=A,B&cst=X,Y&dims=客戶,款式（dims 空 = ALL）"""
    try:
        seasons, prev_seasons = _oa_parse_seasons(request.GET.get('season'))
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400, json_dumps_params={'ensure_ascii': False})

    ftys = _split_csv(request.GET.get('fty'))
    csts = _split_csv(request.GET.get('cst'))
    dims = [d for d in _split_csv(request.GET.get('dims')) if d in OA_DIMENSIONS]

    try:
        master = _oa_style_master()
        cur = oa_prepare(*_oa_load(seasons, ftys, csts), master)
        prev = oa_prepare(*_oa_load(prev_seasons, ftys, csts), master)
        tables = calc_orderanalysis(cur, prev, dims)
    except Exception as exc:
        logger.exception('json_orderanalysis failed: %s', request.GET.dict())
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=500,
                            json_dumps_params={'ensure_ascii': False})

    return JsonResponse({
        'title': f'{",".join(seasons)} vs {",".join(prev_seasons)}',
        'cur_year': f'20{seasons[0][-2:]}', 'prev_year': f'20{prev_seasons[0][-2:]}',
        'decimals': OA_FORMATS, 'tables': tables,
    }, json_dumps_params={'ensure_ascii': False})


def json_orderanalysis_options(request):
    """GET ?season=FA26,HO26 → 季度清單（一律回傳）；工廠、客戶清單（有給季度才回傳，含上一年同季度）"""
    seasons = set(PO_erp.objects.exclude(season_text='').values_list('season_text', flat=True).distinct())
    seasons |= set(Polist.objects.filter(bulk_text=OA_BULK_TYPE).exclude(sea_text='')
                   .values_list('sea_text', flat=True).distinct())
    seasons = sorted((s for s in seasons if s and _SEASON_RE.match(s)), key=lambda s: (-int(s[-2:]), s))

    factories, customers = [], []
    try:
        sel, prev = _oa_parse_seasons(request.GET.get('season'))
        both = sel + prev
        factories = set(PO_erp.objects.filter(season_text__in=both).values_list('ftyname_text', flat=True).distinct())
        factories |= set(Polist.objects.filter(bulk_text=OA_BULK_TYPE, sea_text__in=both)
                         .values_list('planfty_text', flat=True).distinct())
        customers = set(PO_erp.objects.filter(season_text__in=both).values_list('customer_text', flat=True).distinct())
        customers |= set(Polist.objects.filter(bulk_text=OA_BULK_TYPE, sea_text__in=both)
                         .values_list('customer_text', flat=True).distinct())
        factories, customers = sorted(f for f in factories if f), sorted(c for c in customers if c)
    except ValueError:
        pass

    return JsonResponse({'seasons': seasons, 'factories': factories, 'customers': customers,
                         'dims': list(OA_DIMENSIONS)}, json_dumps_params={'ensure_ascii': False})



# ======================================================================
# 庫存預計（prd/inventory/）
# 從所選半年度起，連續兩個半年（12 個月）：
#   每月庫存 = 上月庫存（第一個月用半年期初）+ 本月產值 − 本月貨期訂單金額
# 資料來源：
#   訂單（貨期月份 crdmon_text）：PO_erp（實際單）+ Polist 中 bulk_text='FCS' 的預測單，分開顯示
#   產出：DialyFob 每月 FOB / 數量；有手動輸入「預計產值」的月份以輸入值為準
# 金額單位：港幣（PO_erp 的金額 × 7.8，與 Polist 一致；見 OA_ERP_TO_POLIST_RATE）
# 訂單排除規則與「訂單分析」相同（MPO 尾碼不是 S、Q；BUY 開頭不是 S、P），產出只排除 MPO 尾碼 S、Q。
# ======================================================================
import math
from decimal import Decimal

from django.db import transaction

from .models.models_inventory import InvOpening, InvForecast

INV_MODES = {'amt': '金額', 'qty': '數量'}

def _inv_has_model_change_permission(request, model):
    """使用 Django 自動建立的模型 change permission。"""
    codename = f'{model._meta.app_label}.change_{model._meta.model_name}'
    return request.user.is_authenticated and request.user.has_perm(codename)

_INV_HALFYEAR_RE = re.compile(r'^\d{4}-(1st|2nd)$')


def _inv_next_halfyear(halfyear):
    """2026-1st → 2026-2nd；2026-2nd → 2027-1st"""
    year, half = halfyear.split('-')
    return f'{year}-2nd' if half == '1st' else f'{int(year) + 1}-1st'


def _inv_half_label(halfyear):
    """2026-2nd → 2026下半年；2027-1st → 2027上半年（依月份所屬的起始年份）"""
    year, half = halfyear.split('-')
    return f'{year}{"上" if half == "1st" else "下"}半年'


def calc_inventory(months1, months2, erp, fcs, actual, forecast, opening):
    """
    months1 / months2：兩個半年的月份列表（各 6 個，'YYYYMM'）
    erp / fcs / actual / forecast：{月份: 數值}；forecast 值為 None 表示沒有手動輸入
    回傳 {列代碼: {欄位代碼: 數值或 None}}，欄位代碼 = 'open' / 月份 / 'h1' / 'h2' / 'total'
    """
    months = months1 + months2
    groups = {'h1': months1, 'h2': months2}

    orders = {m: (erp.get(m) or 0) + (fcs.get(m) or 0) for m in months}
    cum, run = {}, 0
    for m in months:
        run += orders[m]
        cum[m] = run

    # 產值：有手動輸入就用輸入值，否則用 DialyFob 實際
    output = {m: (forecast[m] if forecast.get(m) is not None else (actual.get(m) or 0)) for m in months}
    inventory, bal = {}, opening or 0
    for m in months:
        bal = bal + output[m] - orders[m]
        inventory[m] = bal

    # 完成金額：有手動預計產值的月份，顯示 DialyFob 的實際完成（沒有輸入的月份產值本身就是實際，不重複顯示）
    done = {m: ((actual.get(m) or 0) if forecast.get(m) is not None else None) for m in months}

    def with_totals(per_month, kind):
        """kind='sum'：各月相加；'last'：取半年最後一個月；'none'：不顯示合計"""
        out = dict(per_month)
        subs = {}
        for key, ms in groups.items():
            vals = [per_month[m] for m in ms]
            if kind == 'sum':
                present = [v for v in vals if v is not None]
                subs[key] = sum(present) if present else None
            elif kind == 'last':
                subs[key] = vals[-1]
            else:
                subs[key] = None
            out[key] = subs[key]
        if kind == 'sum':
            present = [v for v in subs.values() if v is not None]
            out['total'] = sum(present) if present else None
        elif kind == 'last':
            # 依照範例：年合計 = 兩個半年期末庫存相加
            out['total'] = sum(v for v in subs.values() if v is not None)
        else:
            out['total'] = None
        return out

    rows = {
        'orders': with_totals(orders, 'sum'),
        'erp': with_totals({m: erp.get(m) or 0 for m in months}, 'sum'),
        'fcs': with_totals({m: fcs.get(m) or 0 for m in months}, 'sum'),
        'cum_orders': with_totals(cum, 'last'),
        'output': with_totals(output, 'sum'),
        'inventory': with_totals(inventory, 'last'),
        'done': with_totals(done, 'sum'),
    }
    rows['cum_orders']['total'] = None                 # 範例：累計訂單的年合計留白
    rows['inventory']['open'] = opening or 0           # 期初欄只有庫存列有值
    return rows


def _inv_float(v):
    if v is None:
        return None
    v = float(v)
    return v if math.isfinite(v) else None


def _inv_factory_scope(factory_key):
    """解析庫存預計的工廠篩選：F:單一工廠；G:大工廠（belong_text）。"""
    factory_rows = list(
        Factory.objects.filter(used_bool=True, belong_text__icontains='PKI')
        .order_by('name').values_list('name', 'belong_text')
    )
    if factory_key.startswith('F:'):
        factory_name = factory_key[2:]
        valid_names = {name for name, _ in factory_rows}
        if factory_name not in valid_names:
            raise ValueError('無效的工廠篩選')
        return [factory_name], True, factory_name
    if factory_key.startswith('G:'):
        big_factory = factory_key[2:]
        factory_names = [name for name, belong in factory_rows if belong == big_factory]
        if not factory_names:
            raise ValueError('無效的大工廠篩選')
        return factory_names, False, big_factory
    raise ValueError('請先選擇廠區')


def _inv_load(months, factories):
    """按工廠載入訂單與實際產出，並保留實際產值的工廠分項供大工廠彙總。"""
    erp = (_oa_apply_rules(PO_erp.objects.filter(
                crdmon_text__in=months, ftyname_text__in=factories))
           .order_by().values('ftyname_text', 'crdmon_text')
           .annotate(amt=Sum('amt_dec'), qty=Sum('poqty_int')))
    fcs = (_oa_apply_rules(Polist.objects.filter(
                bulk_text=OA_BULK_TYPE, crdmon_text__in=months, planfty_text__in=factories))
           .order_by().values('planfty_text', 'crdmon_text')
           .annotate(amt=Sum('amt_dec'), qty=Sum('poqty_int')))
    act = DialyFob.objects.filter(pmon_str__in=months, fty_text__in=factories)
    for ch in OA_MPO_EXCLUDE_ENDS:
        act = act.exclude(mpo_text__endswith=ch)
    act = act.order_by().values('fty_text', 'pmon_str').annotate(
        amt=Sum('fob_float'), qty=Sum('qty_int'))

    # 完成金額／數量：PO_prog_cal 登數分配，按 E1M、調控分廠及貨期月份統計。
    done_rows = (PO_prog_cal.objects.filter(
        section_text='E1M', crdmon_text__in=months, ftyname_text__in=factories
    ).order_by().values('ftyname_text', 'crdmon_text').annotate(
        amt=Sum('qcamt_float'), qty=Sum('qc_int')
    ))

    data = {
        'amt': {'erp': {}, 'fcs': {}, 'actual': {}, 'actual_by_factory': {}, 'done': {}},
        'qty': {'erp': {}, 'fcs': {}, 'actual': {}, 'actual_by_factory': {}, 'done': {}},
    }
    for row in done_rows:
        factory, month = row['ftyname_text'], row['crdmon_text']
        for mode, value in (('amt', row['amt']), ('qty', row['qty'])):
            bucket = data[mode]['done']
            bucket[month] = (bucket.get(month) or 0) + (_inv_float(value) or 0)

    for rows, key, factory_field, mon_field, rate in (
        (erp, 'erp', 'ftyname_text', 'crdmon_text', OA_ERP_TO_POLIST_RATE),
        (fcs, 'fcs', 'planfty_text', 'crdmon_text', 1),
        (act, 'actual', 'fty_text', 'pmon_str', 1),
    ):
        for row in rows:
            month = row[mon_field]
            factory = row[factory_field]
            amount = (_inv_float(row['amt']) or 0) * rate
            quantity = _inv_float(row['qty']) or 0
            for mode, value in (('amt', amount), ('qty', quantity)):
                bucket = data[mode][key]
                bucket[month] = bucket.get(month, 0) + value
                if key == 'actual':
                    by_factory = data[mode]['actual_by_factory'].setdefault(factory, {})
                    by_factory[month] = value
    return data


def json_inventory(request):
    """GET ?halfyear=2026-2nd&mode=amt|qty&factory=F:A01 或 G:PKI"""
    halfyear = request.GET.get('halfyear', '')
    mode = request.GET.get('mode', 'amt')
    factory_key = request.GET.get('factory', '')
    if not _INV_HALFYEAR_RE.match(halfyear):
        return JsonResponse({'error': f'半年度格式錯誤：{halfyear}'}, status=400,
                            json_dumps_params={'ensure_ascii': False})
    if mode not in INV_MODES:
        return JsonResponse({'error': f'未知的顯示方式：{mode}'}, status=400,
                            json_dumps_params={'ensure_ascii': False})

    half2 = _inv_next_halfyear(halfyear)
    try:
        factories, editable, factory_label = _inv_factory_scope(factory_key)
        months1 = get_month_list_from_halfyear_tag(halfyear)
        months2 = get_month_list_from_halfyear_tag(half2)
        months = months1 + months2

        src = _inv_load(months, factories)[mode]
        open_field = 'open_amt' if mode == 'amt' else 'open_qty'
        opening = InvOpening.objects.filter(
            halfyear=halfyear, factory__in=factories
        ).aggregate(value=Sum(open_field))['value']
        open_val = _inv_float(opening) or 0

        fcst_field = 'fcst_amt' if mode == 'amt' else 'fcst_qty'
        saved_forecasts = {
            (row.factory, row.month): _inv_float(getattr(row, fcst_field))
            for row in InvForecast.objects.filter(factory__in=factories, month__in=months)
        }
        forecast = {}
        for month in months:
            predicted_total = 0
            has_forecast = False
            for factory in factories:
                manual_value = saved_forecasts.get((factory, month))
                if manual_value is not None:
                    has_forecast = True
                    predicted_total += manual_value
            forecast[month] = predicted_total if has_forecast else None
        done_actual = {month: (src['done'].get(month) or 0) for month in months}

        # 已保存的手動預計值優先；尚未輸入的月份沿用 DAILYFOB 實際產值。
        rows = calc_inventory(
            months1, months2, src['erp'], src['fcs'], src['actual'],
            forecast, open_val
        )
        # 完成列統計 PO_prog_cal E1M 登數分配金額／數量。
        done_values = dict(done_actual)
        for half_key, half_months in (('h1', months1), ('h2', months2)):
            present = [done_values[month] for month in half_months if done_values[month] is not None]
            done_values[half_key] = sum(present) if present else None
        half_totals = [done_values[key] for key in ('h1', 'h2') if done_values[key] is not None]
        done_values['total'] = sum(half_totals) if half_totals else None
        rows['done'] = done_values
    except Exception as exc:
        logger.exception('json_inventory failed: %s %s %s', halfyear, mode, factory_key)
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=400 if isinstance(exc, ValueError) else 500,
                            json_dumps_params={'ensure_ascii': False})

    unit = INV_MODES[mode]
    columns = ([{'key': 'open', 'label': '期初', 'type': 'open'}]
               + [{'key': m, 'label': m, 'type': 'month'} for m in months1]
               + [{'key': 'h1', 'label': f'{_inv_half_label(halfyear)}合計', 'type': 'sub'}]
               + [{'key': m, 'label': m, 'type': 'month'} for m in months2]
               + [{'key': 'h2', 'label': f'{_inv_half_label(half2)}合計', 'type': 'sub'},
                  {'key': 'total', 'label': '年合計', 'type': 'total'}])
    labels = [
        ('orders', f'訂單{unit}', 0), ('erp', '實際單', 1), ('fcs', 'FCS', 1),
        ('cum_orders', f'累計訂單{unit}', 0),
        ('output', '預計產值' if mode == 'amt' else '預計產量', 0),
        ('inventory', '累計庫存', 0),
        ('done', f'完成{unit}', 0),
    ]
    return JsonResponse({
        'halfyear': halfyear, 'next_halfyear': half2, 'mode': mode, 'unit': unit,
        'factory': factory_key, 'factory_label': factory_label, 'editable': editable,
        'can_edit_opening': _inv_has_model_change_permission(request, InvOpening),
        'can_edit_forecast': _inv_has_model_change_permission(request, InvForecast),
        'title': f'{factory_label}｜{halfyear} ～ {half2}',
        'columns': columns,
        'rows': [{'key': k, 'label': lb, 'level': lv, 'values': rows[k]} for k, lb, lv in labels],
        'months': months,
        'actual': {m: src['actual'].get(m, 0) for m in months},
        'forecast': forecast,
        'opening': open_val,
    }, json_dumps_params={'ensure_ascii': False})



def json_inventory_calculate(request):
    """按鈕計算：將選定月份的 DAILYFOB 生產月實際產值／產量寫入預計欄。"""
    import json as _json
    if request.method != 'POST':
        return JsonResponse({'error': '只接受 POST'}, status=405,
                            json_dumps_params={'ensure_ascii': False})
    if not _inv_has_model_change_permission(request, InvForecast):
        return JsonResponse({'error': '沒有修改預計產值／產量的權限'}, status=403,
                            json_dumps_params={'ensure_ascii': False})
    try:
        payload = _json.loads(request.body or b'{}')
        factory = str(payload.get('factory') or '')
        mode = payload.get('mode')
        months = payload.get('months') or []
        if mode not in INV_MODES:
            raise ValueError('顯示方式錯誤')
        factories, editable, _ = _inv_factory_scope('F:' + factory)
        if not editable or factories != [factory]:
            raise ValueError('只允許單一工廠執行計算')
        allowed = set(get_month_list_from_halfyear_tag(payload.get('halfyear', '')))
        allowed.update(get_month_list_from_halfyear_tag(_inv_next_halfyear(payload.get('halfyear', ''))))
        if not months or any(m not in allowed for m in months):
            raise ValueError('請選擇有效的更新月份')
        source = _inv_load(months, factories)[mode]['actual']
        field = 'fcst_amt' if mode == 'amt' else 'fcst_qty'
        # 計算結果一律取整數（四捨五入）
        scale = Decimal('1')
        with transaction.atomic():
            for month in months:
                value = Decimal(str(source.get(month) or 0)).quantize(scale)
                InvForecast.objects.update_or_create(
                    factory=factory, month=month, defaults={field: value}
                )
        return JsonResponse({'success': True, 'updated': len(months)})
    except Exception as exc:
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=400,
                            json_dumps_params={'ensure_ascii': False})

def json_inventory_save(request):
    """POST JSON {halfyear, mode, factory: 工廠名稱, opening, forecast: {月份: 數字或 null}}"""
    import json as _json
    if request.method != 'POST':
        return JsonResponse({'error': '只接受 POST'}, status=405, json_dumps_params={'ensure_ascii': False})
    try:
        payload = _json.loads(request.body or b'{}')
        halfyear, mode = payload.get('halfyear', ''), payload.get('mode', '')
        factory = payload.get('factory', '')
        can_edit_opening = _inv_has_model_change_permission(request, InvOpening)
        can_edit_forecast = _inv_has_model_change_permission(request, InvForecast)
        if 'opening' in payload and not can_edit_opening:
            return JsonResponse({'error': '沒有修改期初庫存的權限'}, status=403,
                                json_dumps_params={'ensure_ascii': False})
        if payload.get('forecast') and not can_edit_forecast:
            return JsonResponse({'error': '沒有修改預計產值／產量的權限'}, status=403,
                                json_dumps_params={'ensure_ascii': False})
        if not _INV_HALFYEAR_RE.match(halfyear) or mode not in INV_MODES:
            raise ValueError('參數錯誤')
        factories, editable, _ = _inv_factory_scope('F:' + factory)
        if not editable or factories != [factory]:
            raise ValueError('只允許儲存單一有效工廠的資料')
        months = (
            get_month_list_from_halfyear_tag(halfyear)
            + get_month_list_from_halfyear_tag(_inv_next_halfyear(halfyear))
        )

        def number(v, allow_none):
            if v is None or v == '':
                if allow_none:
                    return None
                return Decimal(0)
            d = Decimal(str(v).replace(',', ''))
            if not d.is_finite():
                raise ValueError('數值無效')
            return d

        opening = number(payload.get('opening'), False)
        forecast = {m: number(v, True) for m, v in (payload.get('forecast') or {}).items()}
        bad = [m for m in forecast if m not in months]
        if bad:
            raise ValueError(f'月份不在範圍內：{",".join(bad)}')
    except Exception as exc:
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=400,
                            json_dumps_params={'ensure_ascii': False})

    open_field, fcst_field = ('open_amt', 'fcst_amt') if mode == 'amt' else ('open_qty', 'fcst_qty')
    scale = Decimal('0.01') if mode == 'amt' else Decimal('1')
    with transaction.atomic():
        if 'opening' in payload:
            InvOpening.objects.update_or_create(
                factory=factory, halfyear=halfyear,
                defaults={open_field: opening.quantize(scale)}
            )
        if 'forecast' in payload:
            for month, value in forecast.items():
                InvForecast.objects.update_or_create(
                    factory=factory, month=month,
                    defaults={fcst_field: value.quantize(scale) if value is not None else None}
                )
    return JsonResponse({'success': True})


def json_pooa_balance(request, crdlt=1, MPO='ALL'):  # 派工数多于加裁数
    data = PO_erp.objects.get_po_erp(crdlt=crdlt, MPO=MPO, )

    data.fillna(0, inplace=True)
    data.columns = ['#' + data.columns[i] for i in range(0, data.columns.size)]  # 為了json的無序
    data = build_formatters(data, 0)
    data = data.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
def json_pooa_balanceold(request, crdlt=1, MPO='ALL'):  # 派工数多于加裁数
    # def json_pooa_balance(request, crdlt=1, MPO='ALL'):  # 派工数多于加裁数
    # # A 派工数>加裁数
    # df_A = pd.DataFrame.from_records(
    #     PO_prog_cal.objects.filter(qty_int__gt=0).values('mpo_text','col_text').annotate(
    #         QTY_PC=Sum("prd_f_int"),QTY_PO=Sum("qty_int")))
    df_org = pd.DataFrame.from_records(
        PO_prog_cal.objects.filter(section_text='E1M', qty_int__gt=0).values('mpo_text',
                                                                             'col_text').annotate(
            QTY_PC=Sum("prd_f_int"), QTY_PO=Sum("qty_int")))

    # df = pd.DataFrame.from_records(
    #     PO_prog_cal.objects.filter(qty_int__gt=1, crd_date__gte=datetime.today(),
    #     crd_date__lte=datetime.today() + timedelta(days=crdlt)).values().order_by('crd_date'))
    # 从下一周开始（1）
    df = pd.DataFrame.from_records(PO_prog_cal.objects.filter(section_text='E1M', qty_int__gt=1,
                                                              crd_date__gte=skip_monday(
                                                                  datetime.strftime(
                                                                      datetime.today(), "%Y%m%d"),
                                                                  1), crd_date__lte=skip_sunday(
            datetime.strftime(datetime.today(), "%Y%m%d"), crdlt)).values().order_by('crd_date'))

    data = pd.merge(df, df_org, on=['mpo_text', 'col_text', ], how='outer', )
    print('json_pooa_balance', crdlt, MPO, )
    data = data[(data['qty_int'] > data['poqty_int'])]
    if MPO != 'ALL':
        data = data[(data['mpo_text'] == MPO)]
    else:
        data = data[(data['QTY_PC'] > data['QTY_PO'])]
    # if ALLPO=='False':  #False != 0, 已經是文本
    #     data = data[(data['QTY_PC'] > data['QTY_PO'])]
    #
    # condition = "(data['qty_int']>data['poqty_int'])"  #可能加裁
    # if MPO!='ALL':
    #     condition = condition +"&([data['MPO']="+MPO+")]"
    # elif not ALLPO:
    #     condition= condition +"&(data['QTY_PC']>data['QTY_PO'])"
    #    data = data[(data['qty_int']>data['poqty_int'])&((MPO!='') | (data['mpo_text']==MPO))&((
    #    ALLPO==0) | (data['QTY_PC']>data['QTY_PO']) )]
    # data=data[(data['QTY_PC']>data['QTY_PO'])&(data['qty_int']>data['poqty_int'])][[
    # 'ftyname_text','mpo_text','buy_text','style_text','col_text','cpo_text','po_text',
    # 'poitem_text','crd_date','poqty_int','qty_int','QTY_PC','QTY_PO']]
    df['poitem_text'] = df['poitem_text'].astype(str)
    data['3%'] = data['poqty_int'].apply(lambda s: int(s * 1.03))
    data['可出'] = data['3%'] - data['qty_int']
    data['庫存'] = data['QTY_PC'] - data['QTY_PO']
    # data=data[data['QTY_PC']>data['QTY_PO']][['buy_text','style_text','mpo_text','col_text',
    # 'cpo_text','crd_date','crd_date','qty_int']]
    data = data[
        ['ftyname_text', 'mpo_text', 'buy_text', 'style_text', 'col_text', 'cpo_text', 'po_text',
         'poqty_int', 'qty_int', 'QTY_PC', 'QTY_PO', '可出', '庫存', '3%', 'poitem_text',
         'crd_date', ]]

    data.rename(
        columns={'ftyname_text': '廠', 'mpo_text': 'MPO', 'buy_text': 'BUY', 'style_text': 'STYLE',
            'col_text': 'CL', 'cpo_text': 'CPO', 'po_text': 'PO', 'poitem_text': 'Item',
            'crd_date': 'CRD', 'poqty_int': '訂單', 'qty_int': '加裁', 'QTY_PC': '派工',
            'QTY_PO': '出貨', }, inplace=True)

    data.fillna(0, inplace=True)
    data.columns = ['#' + data.columns[i] for i in range(0, data.columns.size)]  # 為了json的無序
    data = build_formatters(data, 0)
    data = data.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
# return data

def json_Learning_Curve(request, mon1, mon2, fac, onlylast=1, lt=20):  # 學習曲線
    # 注意車工和時間IE 是後加的，很多是零
    # 這個SIMILAR TEXT 要改為網頁
    print('json_Learning_Curve', mon1, mon2, fac, onlylast, lt, 'aaaaaaaaaaaaaaaaaaaa')
    faclist = get_faclist(fac)
    start_date = \
    DialyFob.objects.order_by('-prod_date').values_list('prod_date', flat=True).distinct()[
        :int(lt)][int(lt) - 1]
    base_qs = DialyFob.objects.filter(Q(hour_int__gt=0),
                                      Q(prod_date__gte=start_date, pmon_str__gte=mon1,
                                        pmon_str__lte=mon2, fty_text__in=faclist), ).values(
        'group_text').annotate(QTY=Sum('qty_int'), CMT_H=Sum("cmt_float") / Sum("hour_int"),
        IE_rate=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()) / Sum(
            "wkhour_float"), CMT=Sum('cmt_float'), CMT_Hrs=Sum("hour_int"),
        IE=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()),
        WK_Hrs=Sum("wkhour_float"), ).values("group_text", 'ftystyle_text', "prod_date", "QTY",
        "CMT_H", 'CMT', 'IE_rate', 'CMT_Hrs', "IE", "WK_Hrs", "pmon_str").order_by('group_text')

    df = pd.DataFrame.from_records(base_qs)
    SIMILAR = pd.DataFrame.from_records(
        Style_fty.objects.all().values('style_text', 'Similar_text', ).distinct())
    SIMILAR = SIMILAR.drop_duplicates(subset=['style_text', ], keep='last')
    df = pd.merge(df, SIMILAR, left_on=['ftystyle_text'], right_on=['style_text'], how='outer', )

    if onlylast == 'True':
        last_styles_unique = df.groupby(['group_text'], as_index=False).apply(
            lambda x: x.loc[x[x['prod_date'] == x['prod_date'].max()]['QTY'].idxmax()]).reset_index(
            drop=True)
        df = df.merge(last_styles_unique[['group_text', 'Similar_text']],
                      on=['group_text', 'Similar_text'], how='inner')
        print("\n過濾後的數據（僅包含各線最後款式）：", )

    holidaylist = Holiday.objects.all().values_list('hdate_date')
    # 創建一個完整的日期範圍，並排除假期
    all_dates = pd.date_range(start=df['prod_date'].min(), end=df['prod_date'].max())
    working_days = [d for d in all_dates if d not in holidaylist and d.weekday() != 6]
    # 將日期映射到工作日序列的索引
    date_to_working_day = {date: idx for idx, date in enumerate(working_days)}
    df['working_day_idx'] = df['prod_date'].map(date_to_working_day)

    df['DAY'] = 1 * (df['group_text'] == df['group_text'].shift(1)) & (
            df['Similar_text'] == df['Similar_text'].shift(1))
    df['DAY'] = df.groupby('group_text')['DAY'].transform('cumsum') + 1

    df['diff'] = df['working_day_idx'].diff().fillna(0)
    df['group'] = (df['diff'] > 1).cumsum()  # 當工作日索引差超過1，視為新段

    df = df.fillna(0)
    df = df[df['Similar_text'] != 0]

    df.columns = ['#' + df.columns[i] for i in range(0, df.columns.size)]  # 為了json的無序
    df = build_formatters(df, 2)
    df = df.to_dict('records')
    return JsonResponse(df, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
