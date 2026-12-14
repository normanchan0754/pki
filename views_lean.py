from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpRequest, HttpResponse, JsonResponse, StreamingHttpResponse
from django.forms import modelformset_factory
from django import forms
from django.db.models.functions import Round
from .models import *
from django.urls import reverse
from django.db import transaction
from django.db.models import Sum, F, Q, Func, Max, Count, Aggregate, Subquery, OuterRef, FloatField, CharField
import json, logging, datetime, os
from django.db.models import Prefetch
import pandas as pd
from django.views.decorators.csrf import csrf_exempt
import numpy as np
from .myunit import *
from django.views.decorators.http import require_POST
from django.contrib import messages
import json
from decimal import Decimal
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins
from django.contrib.admin.views.decorators import staff_member_required
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.utils.units import pixels_to_EMU
from openpyxl.utils import column_index_from_string
from collections import defaultdict
from django.db import DatabaseError

class GroupConcat(Aggregate):
    function = 'GROUP_CONCAT'
    template = '%(function)s(%(distinct)s%(expressions)s)'
    output_field = CharField()

    allow_distinct = True

    def __init__(self, expression, distinct=False, **extra):
        super().__init__(
            expression,
            distinct='DISTINCT ' if distinct else '',
            **extra
        )


def planie_list_view(request):
    """頁面渲染：將分廠清單傳遞至前端模板"""
    # 依據條件篩選出所屬為 'PKI' 的分廠名稱清單
    fty_list = list(Factory.objects.filter(belong_text='PKI').distinct().values_list('name', flat=True))
    mon_list = list(Plan_erp.objects.order_by('-planmon_text').values_list(
        'planmon_text', flat=True).distinct()[:4])
    context = {
        'fty_list': fty_list, 'mon_list': mon_list
    }
    return render(request, '.\\lean\\planie_list.html', context)


def get_planie_data(request):
    """提供給 Bootstrap Table 的 JSON 資料介面"""
    # 1. 獲取篩選參數
    ftyname = request.GET.get('ftyname_text', '').strip()
    monname = request.GET.get('planmon_text', '').strip()

    filters = {}
    filters['ftyarea_text'] = 'PKI'
    if ftyname:
        filters['ftyname_text'] = ftyname
    if monname:
        filters['planmon_text'] = monname

    # 3. 建立動態子查詢
    # ie_subquery = Style_FOBIE.objects.filter(
    #     season_text=OuterRef('season_text'),
    #     style_text=OuterRef('ftystyle_text')
    # )

    # DEFAULT_BLANK_DATE = date(2099, 12, 31)

    db_rows = (
        Plan_erp.objects
            .filter(**filters)
            .values(
            'planmon_text',
            'ftyname_text',
            'ftyarea_text',
            'ftystyle_text',
            'season_text'
        )
            .annotate(
            GROUPS=GroupConcat('group_text', distinct=True),
            QTY=Sum('planqty_int')
        )
    )

    season_list = (
        Plan_erp.objects.filter(**filters)
            .values_list('season_text', flat=True)
            .distinct()
    )

    fobie_map = {
        (row['season_text__name'], row['style_text']): row
        for row in Style_FOBIE.objects.filter(
            season_text__name__in=season_list,
            season_text__used_bool=True
        ).values(
            'season_text__name',
            'style_text',
            'ie_float',
            'SpecialM_int',
            'TemplateM_l_int',
            'TemplateM_s_int',
            'BONDING_int',
            'trim_int',
            'DownM_int',
        )
    }

    data = []
    for row in db_rows:
        fobie = fobie_map.get(
            (row['season_text'], row['ftystyle_text']),
            {}
        )
        row['IE'] = round(fobie.get('ie_float', 0), 2) if fobie.get('ie_float') else None
        row['MDB'] = fobie.get('SpecialM_int')
        row['MH'] = fobie.get('TemplateM_l_int')
        row['MT'] = fobie.get('TemplateM_s_int')
        row['BD'] = fobie.get('BONDING_int')
        row['TR'] = fobie.get('trim_int')
        row['BL'] = fobie.get('DownM_int')
        row['ALL'] = sum([
            row.get('IE') or 0,
            row.get('MDB') or 0,
            row.get('MH') or 0,
            row.get('MT') or 0,
            row.get('BD') or 0,
            row.get('TR') or 0,
            row.get('BL') or 0,
        ])
        # row['OutlineIE'] = (
        #     round(row['ALL'] - (row['IE'] or 0), 1)
        #     if row['ALL']
        #     else None
        # )
        # row['Outline'] = (
        #     round(100 * (row['OutlineIE']/ row['ALL']), 1)
        #     if row['ALL']
        #     else None
        # )
        row['Outline'] = (
            round(100 * (row['ALL'] - (row['IE'] or 0)) / row['ALL'], 1)
            if row['ALL']
            else None
        )

        data.append(row)

    # print(db_rows.query)
    # data = list(db_rows)
    # print(data)
    return JsonResponse(data, safe=False)

    # 如果有中文
    # return JsonResponse(list(db_rows), safe=False, json_dumps_params={'ensure_ascii': False})
    # 如果有日期
    # return HttpResponse(json.dumps(list(db_rows), cls=DjangoJSONEncoder, ensure_ascii=False),
    #                     content_type='application/json')


@staff_member_required
def layout_list(request):
    return render(
        request,
        'lean/layout_list.html',
    )


def calc_layout_list_summary(layout):
    groups = (
        OperationGroup.objects
            .filter(layout=layout)
            .select_related('workstation')
    )

    chinh_ie = 0
    phu_ie = 0
    chinh_max_ie = 0
    phu_max_ie = 0
    max_ie = 0
    ws_count = 0

    for group in groups:
        total_ie = (
                OperationGroupDetail.objects
                .filter(group=group)
                .aggregate(total=Sum('operation__ie_time'))['total']
                or 0
        )

        if total_ie <= 0:
            continue

        ws_count += 1
        max_ie = max(max_ie, total_ie)

        section = ''
        if group.workstation:
            section = group.workstation.section

        if section == 'CHINH':
            chinh_ie += total_ie
            chinh_max_ie = max(chinh_max_ie, total_ie)

        elif section == 'PHU':
            phu_ie += total_ie
            phu_max_ie = max(phu_max_ie, total_ie)

    total_ie = chinh_ie + phu_ie

    chinh_pcs_hour = 0
    if chinh_max_ie > 0:
        chinh_pcs_hour = 3600 / chinh_max_ie

    ie_ratio = 0
    if chinh_ie and chinh_ie > 0:
        ie_ratio = (phu_ie / chinh_ie - 1) * 100

    # Match BUILDER SUMMARY P vs C:
    # (CHINH max IE - PHU max IE) / PHU max IE * 100
    phu_vs_chinh = 0
    if phu_max_ie > 0 and chinh_max_ie > 0:
        phu_vs_chinh = (
            (chinh_max_ie - phu_max_ie) / phu_max_ie
        ) * 100

    balance_rate = 0
    if max_ie > 0 and ws_count > 0:
        balance_rate = total_ie / (max_ie * ws_count) * 100

    return {
        'chinh_takt': round(chinh_max_ie, 0),
        'chinh_pcs_hour': round(chinh_pcs_hour, 1),
        'chinh_ie': round(chinh_ie, 0),
        'phu_ie': round(phu_ie, 0),
        'phu_max_ie': round(phu_max_ie, 0),
        'total_ie': round(total_ie, 0),
        'ie_ratio': round(ie_ratio, 1),
        'phu_vs_chinh': round(phu_vs_chinh, 1),
        'balance_rate': round(balance_rate, 1),
        'ws_count': ws_count,
    }


def layout_json(request):
    print('layout_json')

    data = []

    qs = Layout.objects.all()

    style_no = request.GET.get('style_no')

    if style_no:
        qs = qs.filter(style_no__icontains=style_no)

    update_date = request.GET.get('update_date')

    if update_date:
        qs = qs.filter(update_date__date__gte=update_date)

    online_date = request.GET.get('online_date')
    if online_date:
        planned_factory_styles = Plan_erp.objects.filter(
            plandate_date__gt=online_date
        ).exclude(
            ftystyle_text=''
        ).values('ftystyle_text').distinct()
        qs = qs.filter(style_no__in=Subquery(planned_factory_styles))

    qs = qs.order_by('-update_date')

    for row in qs:
        summary = calc_layout_list_summary(row)
        ie_pcs_hour = (
            summary['ws_count'] / (summary['total_ie'] / 3600)
            if summary['total_ie'] > 0 else 0
        )

        data.append({
            'id': row.id,
            'style_no': row.style_no,
            'version': f'{row.version}',
            'sam': float(row.sam or 0),
            'remark': row.remark,
            'ops': row.operation_count,
            'ws': summary['ws_count'],
            'ie_pcs_hour': round(ie_pcs_hour, 1),
            'pcs_8h': round(summary['chinh_pcs_hour'] * 8),

            'chinh_takt': summary['chinh_takt'],
            'chinh_pcs_hour': summary['chinh_pcs_hour'],
            'chinh_ie': summary['chinh_ie'],
            'phu_ie': summary['phu_ie'],
            'total_ie': summary['total_ie'],
            'ie_ratio': summary['ie_ratio'],
            'balance': summary['balance_rate'],

            'status': row.status,
            'update_date': row.update_date.strftime('%Y-%m-%d')
        })

    return JsonResponse(data, safe=False)


@require_POST
@transaction.atomic
def delete_layout(request, layout_id):
    try:
        layout = (
            Layout.objects
            .select_for_update(nowait=True)
            .get(pk=layout_id)
        )
    except DatabaseError:
        return JsonResponse({
            "success": False,
            "message": "Layout is being modified by another user."
        }, status=409)

    OperationGroupDetail.objects.filter(
        group__workstation__layout=layout
    ).delete()

    OperationGroup.objects.filter(
        workstation__layout=layout
    ).delete()

    WorkStation.objects.filter(
        layout=layout
    ).delete()

    Operation.objects.filter(
        layout=layout
    ).delete()

    layout.delete()

    return JsonResponse({
        "success": True
    })

@require_POST
def create_layout(request):    #上傳 EXCEL
    style_no = request.POST.get(
        'style_no'
    )

    version_no = request.POST.get(
        'version_no'
    )

    description = request.POST.get(
        'description'
    )
    if not style_no or not version_no:
        messages.error(request, "STYLE_NO IS BLANK OR Version_no IS BLANK")
        return JsonResponse({
            'success': False,
            'error': "STYLE_NO IS BLANK OR Version_no IS BLANK"
        }, status=400)
    else:
        style_exists = Style_fty.objects.filter(style_text=style_no).exists()
        if not style_exists:
            messages.error(request, f"CAN'T FIND：{style_no}，PLEASE RECHECK。")
            return JsonResponse({
                'success': False,
                'error': "STYLE IS NOT EXIST"
            }, status=400)

    excel_file = request.FILES['excel_file']
    if not excel_file:
        messages.error(request, "EXCEL FILE IS BLANK")
        return JsonResponse({
            'success': False,
            'error': "EXCEL FILE IS BLANK"
        }, status=400)
    else:
        COLUMN_MAPPING = {
            # 工区 对应的各种语言可能
            '工區': '工區', '大段': '大段', '標準秒數': '標準秒數',
            # 标准秒数 对应的各种语言可能
            'ĐẠI TRÀ': '大段', '% TỔN THẤT TIÊU CHUẨN': 'ie_time',
            'TÊN QUY TRÌNH': 'op_name', 'MÃ SỐ QUY TRÌNH': 'op_code', 'MÁY MÓC': 'MACHINE'
        }
        # try:
        df = pd.read_excel(excel_file, header=0)
        df.columns = df.columns.astype(str).str.strip()
        df = df.rename(columns=COLUMN_MAPPING)
        df[['seq_no']] = 0
        # df.rename(columns={"SEQ": "seq_no"}, inplace=True)
        required_columns = ['op_code', 'op_name', 'ie_time']  # 'DEPT',
        if not all(col in df.columns for col in required_columns):
            messages.error(request, f"Excel muse include columns: {', '.join(required_columns)}")
            return JsonResponse(
                {'success': False, 'error': f"Excel muse include columns: {', '.join(required_columns)}"}, status=400)
        # 清理欄位名稱與數值的空白
        layout = Layout.objects.create(
            style_no=style_no,
            version=version_no,
            description=description
        )
        df['style_no'] = style_no
        df['op_code'] = df['op_code'].astype(str).str.replace(r'\.0$', '', regex=True)
        df['op_name'] = df['op_name'].astype(str).str.strip()
        df['ie_time'] = pd.to_numeric(df['ie_time'], errors='coerce').fillna(0)
        df['style_no'] = style_no
        df['layout_id'] = layout.id
        df = df.dropna(subset=['op_code'])
        if 'machine_type' not in df.columns:
            df['machine_type'] = '1K'
        else:
            df['machine_type'] = (
                df['machine_type']
                    .fillna('1K')
                    .astype(str)
                    .str.strip()
            )

            df.loc[
                df['machine_type'].isin(['', 'nan', 'NaN', 'None', 'NONE']),
                'machine_type'
            ] = '1K'

            df['machine_type'] = df['machine_type'].str.upper()

        # 💡 安全防護：把不需要用來更新的欄位剔除（如果有的話，沒有就不用寫）
        # update_fields.pop('id', None)
        # update_fields.pop('style_no', None)
        # df['op_code'] = df['op_code'].fillna('UNKNOWN')
        data = df[df['STYLE'].notna()].copy()
        if len(df) > 0:
            Operation.objects.bulk_create(
                Operation(**vals) for vals in
                data[['style_no', 'op_code', 'op_name', 'ie_time', 'machine_type', 'layout_id', 'seq_no']].to_dict(
                    'records')
            )

            return JsonResponse({
                'success': True,
                'layout_id': layout.id
            })
        else:
            return JsonResponse({
                'success': False,
                'error': f"NO DATA"}, status=400)
        # except Exception as e:
        #     messages.error(request, f"ERROR: {str(e)}")
        #     return JsonResponse({
        #         'success': False,
        #         'error': f" 意外ERROR"}, status=400)


def rebuild_layout(layout, stations):
    # 清除舊資料
    OperationGroupDetail.objects.filter(
        group__workstation__layout=layout
    ).delete()

    OperationGroup.objects.filter(
        workstation__layout=layout
    ).delete()

    WorkStation.objects.filter(
        layout=layout
    ).delete()

    # ---------- 一次讀取 Operation ----------
    operation_ids = [
        op['op_id']
        for station in stations
        for op in station['operations']
    ]

    operations = {
        op.pk: op
        for op in Operation.objects.filter(
            pk__in=operation_ids
        )
    }

    # ---------- 一次讀取 MachineModel ----------
    machine_model_ids = {
        op['machine_model_id']
        for station in stations
        for op in station['operations']
        if op.get('machine_model_id')
    }

    machine_models_by_id = {
        m.pk: m
        for m in MachineModel.objects.filter(
            pk__in=machine_model_ids
        )
    }

    machine_codes = {
        (op.get('machine') or '').strip().lower()
        for station in stations
        for op in station['operations']
        if op.get('machine')
    }

    machine_models_by_code = {
        m.code.lower(): m
        for m in MachineModel.objects.filter(
            is_active=True,
            code__in=machine_codes
        )
    }

    ws_ie_list = []

    for ws_no, station in enumerate(stations, start=1):

        ws = WorkStation.objects.create(
            layout=layout,
            ws_name=f'WS{ws_no:02}',
            section=station['section'],
            remark=json.dumps(
                {
                    'machine_groups': station.get(
                        'machine_groups',
                        []
                    )
                },
                ensure_ascii=False
            )
        )

        group = OperationGroup.objects.create(
            layout=layout,
            workstation=ws,
            group_name=station['group_name']
        )

        details = []
        total_ie = Decimal('0')

        for op in station['operations']:

            operation = operations[int(op['op_id'])]

            machine_model = None

            machine_model_id = op.get('machine_model_id')

            machine_code = (
                op.get('machine')
                or operation.machine_type
                or ''
            ).strip()

            if machine_model_id:
                machine_model = machine_models_by_id.get(
                    machine_model_id
                )

            if not machine_model and machine_code:
                machine_model = machine_models_by_code.get(
                    machine_code.lower()
                )

            details.append(
                OperationGroupDetail(
                    group=group,
                    operation=operation,
                    sort_no=op.get('sort_no', 0),
                    machine_type=machine_code or operation.machine_type,
                    machine_model=machine_model
                )
            )

            total_ie += operation.ie_time

        OperationGroupDetail.objects.bulk_create(details)

        ws_ie_list.append(float(total_ie))

    # 更新 Layout 摘要
    layout.workstation_count = len(stations)

    layout.operation_count = sum(
        len(s['operations'])
        for s in stations
    )

    if ws_ie_list:
        balance = (
            sum(ws_ie_list)
            /
            (
                max(ws_ie_list)
                * len(ws_ie_list)
            )
        ) * 100

        layout.balance_rate = round(
            balance,
            2
        )

    layout.save()


# @transaction.atomic
# def save_layout_NEW(request):
#     data = json.loads(request.body)
#
#     layout_id = data.get('layout_id')
#     stations = data.get('stations', [])
#
#     layout = get_object_or_404(
#         Layout,
#         pk=layout_id
#     )
#
#     # 先清掉舊的 group/detail
#     OperationGroupDetail.objects.filter(
#         group__layout=layout
#     ).delete()
#
#     OperationGroup.objects.filter(
#         layout=layout
#     ).delete()
#
#     for station_index, station in enumerate(stations):
#
#         workstation = get_object_or_404(
#             WorkStation,
#             pk=station.get('group_id'),
#             layout=layout
#         )
#
#         machine_groups = station.get('machine_groups', [])
#
#         # 新邏輯：有 machine_groups
#         if machine_groups:
#
#             for mg in machine_groups:
#
#                 group = OperationGroup.objects.create(
#                     layout=layout,
#                     workstation=workstation,
#                     group_name=mg.get('group_name', ''),
#                     machine_type=mg.get('machine', ''),
#                     sort_no=mg.get('sort_no', 0)
#                 )
#
#                 for op in mg.get('operations', []):
#                     operation = get_object_or_404(
#                         Operation,
#                         pk=op.get('op_id'),
#                         layout=layout
#                     )
#
#                     OperationGroupDetail.objects.create(
#                         group=group,
#                         operation=operation,
#                         sort_no=op.get('sort_no', 0)
#                     )
#
#         # 舊資料兼容：沒有 machine_groups 時仍可保存
#         else:
#             group = OperationGroup.objects.create(
#                 layout=layout,
#                 workstation=workstation,
#                 group_name=station.get('group_name', ''),
#                 machine_type='',
#                 sort_no=station_index + 1
#             )
#
#             for op in station.get('operations', []):
#                 operation = get_object_or_404(
#                     Operation,
#                     pk=op.get('op_id'),
#                     layout=layout
#                 )
#
#                 OperationGroupDetail.objects.create(
#                     group=group,
#                     operation=operation,
#                     sort_no=op.get('sort_no', 0)
#                 )
#
#     return JsonResponse({
#         'success': True
#     })


@require_POST
@transaction.atomic
def save_layout(request):
    data = json.loads(
        request.body
    )
    layout_id = data[
        'layout_id'
    ]

    blocked = released_layout_response(layout_id)
    if blocked:
        return blocked

    stations = data[
        'stations'
    ]

    ################ 26.07.29 ##############
    # layout = Layout.objects.get(
    #     pk=layout_id
    # )

    try:
        layout = (
            Layout.objects
            .select_for_update(nowait=True)
            .get(pk=layout_id)
        )
    except DatabaseError:
        return JsonResponse({
            "success": False,
            "message": "Layout is being modified by another user."
        }, status=409)

    rebuild_layout(
        layout,
        stations
    )

    return JsonResponse({
        'success': True,
        'layout_id': layout.id
    })


@require_POST
@transaction.atomic
def save_as_layout(request):
    data = json.loads(request.body)

    source_layout_id = data['source_layout_id']
    version = data['version'].strip()
    remark = data.get('remark', '')
    stations = data['stations']

    source_layout = Layout.objects.get(pk=source_layout_id)

    if Layout.objects.filter(
            style_no=source_layout.style_no,
            version=version
    ).exists():
        return JsonResponse({
            'success': False,
            'message': f'版本 {version} 已存在'
        })

    with transaction.atomic():

        new_layout = Layout.objects.create(
            style_no=source_layout.style_no,
            version=version,
            description=source_layout.description,
            remark=remark,
            sam=source_layout.sam,
            target=source_layout.target,
            status='Draft'
        )

        # 1. 複製全部 Operation，包括左邊 OP Pool 未分配工序
        op_map = {}

        source_operations = Operation.objects.filter(
            layout_id=source_layout_id
        )

        new_ops = {}

        for old_op in source_operations:
            new_op = Operation.objects.create(
                layout=new_layout,
                style_no=old_op.style_no,
                seq_no=old_op.seq_no,
                op_code=old_op.op_code,
                op_name=old_op.op_name,
                ie_time=old_op.ie_time,
                machine_type=old_op.machine_type,
                split_no=old_op.split_no,
                is_split=old_op.is_split,
            )

            op_map[str(old_op.id)] = new_op.id
            new_ops[old_op.id] = (old_op, new_op)

        # 1b. 重建拆分關係（子 OP → 新的原 OP）
        for old_op, new_op in new_ops.values():
            if old_op.parent_operation_id in new_ops:
                new_op.parent_operation = new_ops[old_op.parent_operation_id][1]
                new_op.save(update_fields=['parent_operation'])

        # 2. 把前端 stations 裡的舊 op_id 轉成新 op_id
        for station in stations:
            for op in station.get('operations', []):
                old_op_id = str(op.get('op_id'))

                if old_op_id in op_map:
                    op['op_id'] = op_map[old_op_id]

        # 3. 用新的 operation id 重建 layout
        rebuild_layout(
            new_layout,
            stations
        )

    return JsonResponse({
        'success': True,
        'layout_id': new_layout.id
    })


def apply_range_border(ws, start_row, end_row, start_col, end_col, thin, medium):
    normal_border = Border(
        left=thin,
        right=thin,
        top=thin,
        bottom=thin
    )
    for r in range(start_row, end_row + 1):
        for c in range(start_col, end_col + 1):
            left = medium if c == start_col else thin
            right = medium if c == end_col else thin
            top = medium if r == start_row else thin
            bottom = medium if r == end_row else thin
            ws.cell(r, c).border = normal_border
            ws.cell(r, c).border = Border(
                left=left,
                right=right,
                top=top,
                bottom=bottom
            )


def add_all_section_summary_excel(ws, row, section_map, summary_fill, normal_border):
    """
    在 LAYOUT VIEW 最後加入 Section Summary

    左邊：SECTION PHU SUMMARY
        B:E  項目名稱
        F    數值

    右邊：SECTION TRINH SUMMARY
        H:K  項目名稱
        L    數值
    """

    # --------------------------------------------------
    # Border 樣式
    # thin   ：內框
    # medium ：最外框
    # --------------------------------------------------

    thin = Side(style='thin', color='BFBFBF')
    medium = Side(style='medium', color='000000')
    normal_border = Border(
        left=thin,
        right=thin,
        top=thin,
        bottom=thin
    )
    # 記錄 Summary 起始列
    summary_start_row = row

    # --------------------------------------------------
    # 取得 PHU / TRINH 的所有 Workstation
    # --------------------------------------------------

    phu_groups = section_map.get('PHU', [])

    # 相容舊資料 (CHINH)
    trinh_groups = (
            section_map.get('TRINH', [])
            or section_map.get('CHINH', [])
    )

    # --------------------------------------------------
    # 計算兩個 Section Summary
    # --------------------------------------------------

    phu_summary = calc_section_summary(phu_groups)
    trinh_summary = calc_section_summary(trinh_groups)

    # --------------------------------------------------
    # Summary 標題列
    # --------------------------------------------------

    # 左邊 PHU
    ws.merge_cells(
        start_row=row,
        start_column=2,
        end_row=row,
        end_column=6
    )
    ws.cell(row=row, column=2, value='副流程/luu chinh phu')

    # 右邊 TRINH
    ws.merge_cells(
        start_row=row,
        start_column=8,
        end_row=row,
        end_column=12
    )
    ws.cell(row=row, column=8, value='主流程 / luu trinh chinh')

    # --------------------------------------------------
    # 標題列格式
    # --------------------------------------------------

    for c in list(range(2, 7)) + list(range(8, 13)):
        cell = ws.cell(row=row, column=c)

        cell.fill = summary_fill
        cell.font = Font(bold=True)
        cell.border = normal_border

        cell.alignment = Alignment(
            horizontal='center',
            vertical='center'
        )

    row += 1

    # --------------------------------------------------
    # Summary 顯示項目
    # --------------------------------------------------

    # summary_rows = [
    #     'SECS/8H',
    #     'WORKSTATION COUNT',
    #     'TOTAL IE',
    #     'AVG IE',
    #     'MAX IE',
    #     'PCS/8H',
    #     'PCS/H',
    # ]
    summary_rows = [
        '1 ngày/giây 1天/秒',
        'số người thuc te 实际人数',
        'thời gian thuc te',
        'thời gian bình quân',
        'tg cao nhất',
        'sản lượng/ngày 产量/天  8H',
        'sản lượng/giờ 产量/小时',
    ]

    # --------------------------------------------------
    # 輸出每一列 Summary
    # --------------------------------------------------

    for key in summary_rows:

        # ==========================
        # PHU Summary
        # ==========================

        # B:E 合併為項目名稱
        ws.merge_cells(
            start_row=row,
            start_column=2,
            end_row=row,
            end_column=5
        )

        # 項目名稱
        ws.cell(
            row=row,
            column=2,
            value=key
        )

        # 數值放 F
        ws.cell(
            row=row,
            column=6,
            value=phu_summary[key]
        )

        # ==========================
        # TRINH Summary
        # ==========================

        # H:K 合併為項目名稱
        ws.merge_cells(
            start_row=row,
            start_column=8,
            end_row=row,
            end_column=11
        )

        # 項目名稱
        ws.cell(
            row=row,
            column=8,
            value=key
        )

        # 數值放 L
        ws.cell(
            row=row,
            column=12,
            value=trinh_summary[key]
        )

        # ==========================
        # 每列格式
        # ==========================

        for c in list(range(2, 7)) + list(range(8, 13)):
            cell = ws.cell(row=row, column=c)

            cell.border = normal_border

            cell.alignment = Alignment(
                horizontal='center',
                vertical='center'
            )

        row += 1

    # --------------------------------------------------
    # Summary 結束列
    # --------------------------------------------------

    summary_end_row = row - 1

    # --------------------------------------------------
    # PHU Summary 外框
    # --------------------------------------------------

    apply_range_border(
        ws=ws,
        start_row=summary_start_row,
        end_row=summary_end_row,
        start_col=2,
        end_col=6,
        thin=thin,
        medium=medium
    )

    # --------------------------------------------------
    # TRINH Summary 外框
    # --------------------------------------------------

    apply_range_border(
        ws=ws,
        start_row=summary_start_row,
        end_row=summary_end_row,
        start_col=8,
        end_col=12,
        thin=thin,
        medium=medium
    )

    # --------------------------------------------------
    # 回傳下一個可使用的列號
    # --------------------------------------------------

    return row

def add_machine_icon_excel(
        ws,
        cell_ref,
        icon_file,
        width=24,
        height=24,
        left_offset=10,
        top_offset=9
):
    """
    Excel 插入 Machine 小圖標
    圖片不貼住單元格左上角，
    left_offset / top_offset 用 pixel 控制留白
    """

    if not icon_file:
        return False

    try:
        ext = os.path.splitext(icon_file.name)[1].lower()

        if ext not in ['.png', '.jpg', '.jpeg']:
            return False

        img = ExcelImage(icon_file.path)
        img.width = width
        img.height = height

        col_letter = ''.join(filter(str.isalpha, cell_ref))
        row_number = int(''.join(filter(str.isdigit, cell_ref)))

        col_index = column_index_from_string(col_letter)

        marker = AnchorMarker(
            col=col_index - 1,
            colOff=pixels_to_EMU(left_offset),
            row=row_number - 1,
            rowOff=pixels_to_EMU(top_offset)
        )

        img.anchor = OneCellAnchor(
            _from=marker,
            ext=XDRPositiveSize2D(
                pixels_to_EMU(width),
                pixels_to_EMU(height)
            )
        )

        ws.add_image(img)

        return True

    except Exception as e:
        print('ADD MACHINE ICON ERROR:', e)
        return False
def add_layout_view_sheet(wb, layout,top_summary=None):
    """
    建立 Excel 的 LAYOUT VIEW 工作表

    功能：
    1. 第一行顯示 Style / Layout Version / Line
    2. 依 Section 輸出 Workstation
    3. 每兩個 Workstation 左右排列
    4. 顯示 Machine / Machine Group / Group IE
    5. 合併 WS_ID / WS IE / GROUP NAME
    6. 最後輸出 PHU / TRINH Summary
    """

    # ===== 建立 LAYOUT VIEW sheet =====
    ws = wb.create_sheet('LAYOUT VIEW')
    pending_icons = []
    # ===== 取得 Layout 基本資料 =====
    layout_obj = Layout.objects.get(pk=layout)

    # ===== 第一行標題 =====
    ws.merge_cells('B1:C1')
    ws.merge_cells('E1:H1')
    ws.merge_cells('I1:L1')

    ws['B1'] = f"STYLE : {layout_obj.style_no}"
    ws['E1'] = f"LAYOUT {layout_obj.description or ''}"
    ws['I1'] = f"LINE : {layout_obj.version or ''}"

    title_fill = PatternFill('solid', fgColor='FFFFFF')  # fgColor='4472C4')
    title_font = Font(bold=True, color='000000', size=14)


    cell = ws['B1']
    cell.fill = title_fill
    cell.font = title_font
    cell.alignment = Alignment(horizontal='left', vertical='center')

    cell = ws['E1']
    cell.fill = title_fill
    cell.font = title_font
    cell.alignment = Alignment(horizontal='center', vertical='center')

    cell = ws['I1']
    cell.fill = title_fill
    cell.font = title_font
    cell.alignment = Alignment(horizontal='right', vertical='center')

    ws.row_dimensions[1].height = 28


    # ===== 從資料庫讀取 Layout 的所有 Workstation Group =====
    groups = (
        OperationGroup.objects
            .filter(layout_id=layout)
            .select_related('workstation')
            .prefetch_related('details__operation')
            .order_by(
            'workstation__section',
            'workstation__id',
            'id'
        )
    )

    # ===== 第二行：Builder Top Summary =====
    top_summary = top_summary or {}

    machine_count = defaultdict(int)

    for group in groups:

        machines = set()

        for detail in group.details.all():

            machine = (
                    detail.machine_type
                    or detail.operation.machine_type
                    or ''
            ).strip()

            if machine:
                machines.add(machine)

        # 同一個 Workstation 相同 Machine 只算一次
        for machine in machines:
            machine_count[machine] += 1

    machine_summary = " | ".join(
        f"{m}:{machine_count[m]}"
        for m in sorted(machine_count)
    )
    summary_text = (
        f"WS: {top_summary.get('stations', '')}|"
        f"IE: {top_summary.get('ie', '')}|"
        f"MAX: {top_summary.get('max_ie', '')}|"
        f"Pcs/H: {top_summary.get('pcs_hour', '')}|"
        f"8H: {top_summary.get('pcs_8h', '')}|"
        f"9.5H: {top_summary.get('pcs_95h', '')}|"
        f"P/C: {top_summary.get('phu_vs_chinh', '')}|"
        f"BAL: {top_summary.get('balance', '')}|"
        f"C: {top_summary.get('chinh_balance', '')}|"
        f"P: {top_summary.get('phu_balance', '')}"
    )
    ws.merge_cells('B2:L2')
    cell = ws['B2']
    cell.value = summary_text
    cell.font = Font(size=10, bold=True)
    cell.alignment = Alignment(
        horizontal='center',
        vertical='center'
    )
    cell.border =  Border()

    ws.row_dimensions[2].height = 22

    # ===== 依 Section 分組，例如 PHU / TRINH =====
    section_map = {}

    for group in groups:
        section = group.workstation.section or 'NO SECTION'
        section_map.setdefault(section.upper(), []).append(group)

    # Excel 內容從第 3 行開始
    row = 3

    # ===== Excel 樣式設定 =====
    thin = Side(style='thin', color='BFBFBF')
    medium = Side(style='medium', color='000000')

    # 無邊框
    no_border = Border()

    normal_border = Border(
        left=thin,
        right=thin,
        top=thin,
        bottom=thin
    )

    def apply_outer_border(start_row, end_row, start_col, end_col):
        """
        只給指定區塊加框線：
        1. 區塊內全部細框
        2. 區塊外圈粗框
        3. 區塊外、空白欄、空白行完全不加框
        """
        for r in range(start_row, end_row + 1):
            for c in range(start_col, end_col + 1):
                cell = ws.cell(row=r, column=c)

                cell.border = Border(
                    left=medium if c == start_col else thin,
                    right=medium if c == end_col else thin,
                    top=medium if r == start_row else thin,
                    bottom=medium if r == end_row else thin
                )

    header_fill = PatternFill('solid', fgColor='FFFFFF')  # 'D9EAF7')
    machine_fill = PatternFill('solid', fgColor='FFFFFF')  # 'E2F0D9')
    section_fill = PatternFill('solid', fgColor='FFFFFF')  # 'FCE4D6')
    block_fill_1 = PatternFill('solid', fgColor='FFFFFF')  # 'FFFFFF')
    block_fill_2 = PatternFill('solid', fgColor='FFFFFF')  # 'F7F7F7')
    summary_fill = PatternFill('solid', fgColor='FFFFFF')  # 'FFF2CC')

    # ===== 開始輸出每一個 Section =====
    # 依 Workstation ID 倒序排列 (WS10 → WS09 → WS08 ...)

    for section, section_groups in section_map.items():
        # 工作站的排列順序
        section_groups.sort(
            key=lambda g: g.workstation.id,
            reverse=True
        )
        # 記錄 Section 起始列
        # ===== Section 標題列 =====
        ws.cell(row=row, column=3, value='流程 luu: '+section)
        # ws.cell(row=row, column=4, value=section)

        for c in range(1, 14):
            cell = ws.cell(row=row, column=c)
            cell.fill = section_fill
            cell.font = Font(bold=True)
            cell.border = no_border
            cell.alignment = Alignment(
                horizontal='center',
                vertical='center'
            )

        ws.row_dimensions[row].height = 28
        # SECTION 標題輸出完成後
        row += 1

        # 粗外框會從 SECTION 標題列開始
        section_start_row = row
        # ===== 欄位標題 =====
        headers = [
            'WS_ID',
            'máy',
            'CÔNG ĐOẠN',
            'TG',
            'TG',
            'Cn',
            '',
            'Cn',
            'TG',
            'TG',
            'CÔNG ĐOẠN',
            'máy',
            '' #WS_ID
        ]

        for col, title in enumerate(headers, start=1):
            cell = ws.cell(row=row, column=col, value=title)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(
                horizontal='center',
                vertical='center'
            )
            cell.border = normal_border  #標題

            # # Workstation 資訊欄位底色
            # if col in [1, 5, 6, 8, 9, 13]:
            #     cell.fill = header_fill
            #
            # # Machine Group 欄位底色
            # elif col != 7:
            #     cell.fill = machine_fill

        ws.row_dimensions[row].height = 30   #標題的高度
        # 左側 Header（A:F）粗外框
        apply_outer_border(
            row,
            row,
            1,
            6
        )

        # 右側 Header（H:M）粗外框
        apply_outer_border(
            row,
            row,
            8,
            13
        )
        row += 1

        pair_index = 3

        # ===== 每兩個 Workstation 左右排列 =====
        for i in range(0, len(section_groups), 2):

            start_row = row

            # 左邊 Workstation
            left_group = section_groups[i]

            # 右邊 Workstation，如果沒有則為 None
            right_group = (
                section_groups[i + 1]
                if i + 1 < len(section_groups)
                else None
            )

            # 取得左邊 Workstation 的 Machine Group 資料
            left_rows = get_machine_group_excel_rows(left_group)

            # 取得右邊 Workstation 的 Machine Group 資料
            right_rows = (
                get_machine_group_excel_rows(right_group)
                if right_group
                else []
            )

            max_rows = max(len(left_rows), len(right_rows), 1)

            # Workstation 區塊交錯底色
            block_fill = (
                block_fill_1
                if pair_index % 2 == 0
                else block_fill_2
            )

            # ===== 輸出 Machine Group 資料 =====
            for idx in range(max_rows):

                left = left_rows[idx] if idx < len(left_rows) else None
                right = right_rows[idx] if idx < len(right_rows) else None

                # ===== 左邊 Workstation 資訊，只在第一列顯示 =====
                if idx == 0:
                    ws.cell(row=row, column=1, value=left_group.workstation.id)
                    ws.cell(row=row, column=5, value=round(left_group.total_ie or 0))
                    ws.cell(row=row, column=6, value=left_group.group_name)

                # ===== 左邊 Machine Group =====
                if left:
                    ws.cell(row=row, column=3, value=left['machine_group_name'])
                    ws.cell(row=row, column=4, value=round(left['group_ie']))
                    cell = ws.cell(row=row, column=2, value=left['machine'])

                    # 白色字，作為備用內容
                    cell.font = Font(
                        color="FFFFFF",
                        size=9
                    )

                    if left.get('icon'):
                        ok = add_machine_icon_excel(
                            ws,
                            f'B{row}',
                            left['icon']
                        )


                # # ===== 右邊 Workstation 資訊，只在第一列顯示 =====
                if right_group and idx == 0:
                    ws.cell(row=row, column=8, value=right_group.group_name)
                    ws.cell(row=row, column=9, value=round(right_group.total_ie or 0))
                    ws.cell(row=row, column=13, value=right_group.workstation.id)

                # ===== 右邊 Machine Group =====
                if right:
                    ws.cell(row=row, column=10, value=round(right['group_ie']))
                    ws.cell(row=row, column=11, value=right['machine_group_name'])
                    cell = ws.cell(row=row, column=12, value=right['machine'])

                    cell.font = Font(
                        color="FFFFFF",
                        size=9
                    )
                    if right.get('icon'):
                        ok = add_machine_icon_excel(
                            ws,
                            f'L{row}',
                            right['icon']
                        )

                # ===== 每一列基本樣式 =====
                for c in range(1, 14):
                    cell = ws.cell(row=row, column=c)
                    cell.fill = block_fill
                    cell.border = no_border
                    cell.alignment = Alignment(
                        horizontal='center',
                        vertical='center',
                        wrap_text=True
                    )

                ws.row_dimensions[row].height = 30  #每一行的高度
                row += 1

            end_row = row - 1
            # 左邊 Workstation 粗外框：A:F
            apply_outer_border(
                start_row,
                end_row,
                1,
                6
            )

            # 右邊 Workstation 粗外框：H:M
            if right_group:
                apply_outer_border(
                    start_row,
                    end_row,
                    8,
                    13
                )

            # ===== 合併 Workstation 資訊欄位 =====
            # 左邊合併 WS_ID / WS IE / GROUP NAME
            if end_row > start_row:
                ws.merge_cells(start_row=start_row, start_column=1, end_row=end_row, end_column=1)
                ws.merge_cells(start_row=start_row, start_column=5, end_row=end_row, end_column=5)
                ws.merge_cells(start_row=start_row, start_column=6, end_row=end_row, end_column=6)

                # 右邊合併 GROUP NAME / WS IE / WS_ID
                if right_group:
                    ws.merge_cells(start_row=start_row, start_column=8, end_row=end_row, end_column=8)
                    ws.merge_cells(start_row=start_row, start_column=9, end_row=end_row, end_column=9)
                    ws.merge_cells(start_row=start_row, start_column=13, end_row=end_row, end_column=13)

                # 加粗外框
                section_end_row = row - 1
                # 左邊 Workstation 粗外框：A:F
                apply_outer_border(start_row, end_row, 1, 6)

                # 右邊 Workstation 粗外框：H:M
                if right_group:
                    apply_outer_border(start_row, end_row, 8, 13)

                pair_index += 1

        # 清除空白列邊框
        for c in range(1, 14):
            ws.cell(row=row, column=c).border = no_border
            ws.cell(row=row + 1, column=c).border = no_border

        # Section 之間留空白列
        row += 2

    # ===== 所有 Section 輸出完成後，在整張表最後加入 PHU / TRINH Summary =====
    for c in range(1, 14):
        ws.cell(row=row, column=c).border = no_border
        ws.cell(row=row + 1, column=c).border = no_border
    row += 1
    row = add_all_section_summary_excel(
        ws=ws,
        row=row,
        section_map=section_map,
        summary_fill=summary_fill,
        normal_border=normal_border
    )

    # 机器列表
    row+=1
    ws.merge_cells(
        start_row=row,
        start_column=2,
        end_row=row,
        end_column=12
    )

    cell = ws.cell(
        row=row,
        column=2,
        value=f"MACHINE : {machine_summary}"
    )

    cell.value = 'MACHINE:'+machine_summary
    cell.font = Font(size=10, bold=True)
    cell.alignment = Alignment(
        horizontal='left',
        vertical='center'
    )
    cell.border =  Border()

    ws.row_dimensions[2].height = 22

    # ===== IE 欄位不顯示小數 =====
    for r in range(1, ws.max_row + 1):
        for c in [4, 5, 9, 10]:
            ws.cell(r, c).number_format = '0'

    # ===== 欄寬設定 =====
    widths = {
        'A': 1,
        'M': 1,

        'B': 6,
        'L': 6,

        'C': 30,
        'K': 30,

        'D': 4,
        'J': 4,

        'E': 4,
        'I': 4,

        'F': 6,
        'H': 6,

        'G': 2,
    }

    for col, width in widths.items():
        ws.column_dimensions[col].width = width

    # ===== 列印設定 =====
    ws.print_area = f'B1:L{ws.max_row}'
    ws.page_setup.orientation = 'portrait'   #'landscape'

    # # 一頁寬，自動高度
    # ws.page_setup.fitToWidth = 1
    # ws.page_setup.fitToHeight = 0

    # 啟用縮放
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1

    return ws

def get_machine_group_excel_rows(group):
    if not group:
        return []

    try:
        remark_data = json.loads(group.workstation.remark or '{}')
    except Exception:
        remark_data = {}

    machine_group_names = {}

    for mg in remark_data.get('machine_groups', []):
        machine = mg.get('machine', '')
        machine_group_name = (
            mg.get('machine_group_name')
            or mg.get('group_name')
            or machine
        )
        machine_group_names[machine] = machine_group_name

    rows_map = {}

    details = (
        group.details.all()
        .select_related(
            'operation',
            'machine_model'
        )
        .order_by('sort_no')
    )

    for detail in details:
        machine = (
            detail.machine_type
            or detail.operation.machine_type
            or 'NO MACHINE'
        )

        if machine not in rows_map:
            rows_map[machine] = {
                'machine': machine,
                'machine_group_name': machine_group_names.get(machine, machine),
                'group_ie': 0,
                'op_code': detail.operation.op_code,
                'icon': (
                    detail.machine_model.icon
                    if detail.machine_model and detail.machine_model.icon
                    else None
                ),
            }

        rows_map[machine]['group_ie'] += float(
            detail.operation.ie_time or 0
        )

    return list(rows_map.values())
# def get_machine_group_excel_rows2(group):
#     if not group:
#         return []
#
#     try:
#         remark_data = json.loads(group.workstation.remark or '{}')
#     except Exception:
#         remark_data = {}
#
#     machine_group_names = {}
#
#     for mg in remark_data.get('machine_groups', []):
#         machine = mg.get('machine', '')
#         machine_group_name = (
#             mg.get('machine_group_name')
#             or mg.get('group_name')
#             or machine
#         )
#         machine_group_names[machine] = machine_group_name
#
#     rows_map = {}
#
#     details = (
#         group.details.all()
#         .select_related('operation')
#         .order_by('sort_no')
#     )
#
#     for detail in details:
#         machine = (
#             detail.machine_type
#             or detail.operation.machine_type
#             or 'NO MACHINE'
#         )
#
#         if machine not in rows_map:
#             rows_map[machine] = {
#                 'machine': machine,
#                 'machine_group_name': machine_group_names.get(machine, machine),
#                 'group_ie': 0,
#             }
#
#         rows_map[machine]['group_ie'] += float(
#             detail.operation.ie_time or 0
#         )
#
#     return list(rows_map.values())


def calc_section_summary(section_groups):
    total_ie = 0
    station_ies = []

    for group in section_groups:
        ws_ie = float(group.total_ie or 0)

        if ws_ie > 0:
            station_ies.append(ws_ie)
            total_ie += ws_ie

    workstation_count = len(station_ies)
    avg_ie = total_ie / workstation_count if workstation_count else 0
    max_ie = max(station_ies) if station_ies else 0
    pcs_h = 3600 / max_ie if max_ie else 0
    pcs_8h = pcs_h * 8 if pcs_h else 0

    return {

        '1 ngày/giây 1天/秒': '28800',
        'số người thuc te 实际人数': workstation_count,
        'thời gian thuc te': f'{round(total_ie)}S',
        'thời gian bình quân': f'{round(avg_ie)}S',
        'tg cao nhất': f'{round(max_ie)}S',
        'sản lượng/ngày 产量/天  8H': f'{round(pcs_8h)}pcs',
        'sản lượng/giờ 产量/小时': f'{round(pcs_h)}pcs',
    }


@require_POST
def export_balance_excel(request):
    # 讀取前端傳來的 JSON 資料
    data = json.loads(request.body)
    # 前端傳來的工作站資料
    # 目前主要用於 Balance sheet
    stations = data.get('stations', [])

    # Layout 基本資料
    style_no = data.get('style_no', '')
    version = data.get('version', '')
    total_ie = data.get('total_ie', '')
    total_ops = data.get('total_ops', '')
    layout_id = data.get('layout_id', '')

    top_summary = {
        'stations': data.get('sum_stations', ''),
        'ie': data.get('total_ie', ''),
        'ops': data.get('total_ops', ''),
        'max_ie': data.get('max_ie', ''),
        'avg_ie': data.get('avg_ie', ''),
        'pcs_hour': data.get('pcs_hour', ''),
        'pcs_8h': data.get('pcs_8h', ''),
        'pcs_95h': data.get('pcs_95h', ''),
        'phu_vs_chinh': data.get('phu_vs_chinh', ''),
        'balance': data.get('balance', ''),
        'chinh_balance': data.get('chinh_balance', ''),
        'phu_balance': data.get('phu_balance', ''),
    }

    # 建立 Excel workbook
    wb = Workbook()

    print(f'layout_id:{layout_id} ==================================')

    # 新增 LAYOUT VIEW sheet
    # 這個 sheet 會直接從資料庫依 layout_id 讀取最新 Layout 資料
    add_layout_view_sheet(wb, layout_id,top_summary)

    # 預設 active sheet 作為 Balance 明細表
    ws = wb.active
    ws.title = 'Balance'

    # ===== Balance Sheet Summary =====
    # 顯示 Style / Version
    ws.append(['STYLE', style_no, 'VERSION', version])

    # 顯示 Total IE / Total OPS
    ws.append(['TOTAL IE', total_ie, 'TOTAL OPS', total_ops])

    # 空白列
    ws.append([])

    # ===== Balance Sheet Header =====
    headers = [
        'Section',
        'WS No',
        'Group Name',
        'Station IE',
        'OP Count',
        'GAP',
        'Sort',
        'OP Code',
        'OP Name',
        'Machine',
        'IE'
    ]

    ws.append(headers)

    header_row = ws.max_row

    # Header 樣式
    # for cell in ws[header_row]:
    #     cell.font = Font(bold=True, color='FFFFFF')
    #     cell.fill = PatternFill('solid', fgColor='305496')
    #     cell.alignment = Alignment(
    #         horizontal='center',
    #         vertical='center'
    #     )

    # ===== Balance Sheet Detail =====
    # 逐個工作站輸出 OP 明細
    for station in stations:

        operations = station.get('operations', [])

        # 如果工作站沒有 OP，則不輸出
        if not operations:
            continue

        first = True

        for op in operations:

            # 每個工作站第一筆 OP 顯示工作站資訊
            if first:
                ws.append([
                    station.get('section', ''),
                    station.get('ws_no', ''),
                    station.get('group_name', ''),
                    station.get('total_ie', ''),
                    station.get('op_count', ''),
                    station.get('gap', ''),
                    op.get('sort_no', ''),
                    op.get('op_code', ''),
                    op.get('op_name', ''),
                    op.get('machine', ''),
                    op.get('ie', '')
                ])

                first = False

            # 同一個工作站後續 OP 不重複顯示工作站資訊
            else:
                ws.append([
                    '',
                    '',
                    '',
                    '',
                    '',
                    '',
                    op.get('sort_no', ''),
                    op.get('op_code', ''),
                    op.get('op_name', ''),
                    op.get('machine', ''),
                    op.get('ie', '')
                ])

    # ===== Balance Sheet Style =====
    thin = Side(style='thin', color='D9D9D9')

    # 全表加框線與垂直置中
    for row in ws.iter_rows():
        for cell in row:
            cell.border = Border(
                left=thin,
                right=thin,
                top=thin,
                bottom=thin
            )
            cell.alignment = Alignment(
                vertical='center',
                wrap_text=True
            )

    # 欄寬設定
    widths = {
        'A': 10,  # Section
        'B': 4,  # WS No
        'C': 18,  # Group Name
        'D': 5,  # Station IE
        'E': 5,  # OP Count
        'F': 8,  # GAP
        'G': 8,  # Sort
        'H': 14,  # OP Code
        'I': 45,  # OP Name
        'J': 14,  # Machine
        'K': 8  # IE
    }

    for col, width in widths.items():
        ws.column_dimensions[col].width = width

    # 凍結表頭
    ws.freeze_panes = 'A4'

    # 建立 Excel HTTP response
    response = HttpResponse(
        content_type=
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

    # 下載檔名
    filename = (
        f'{style_no}_{version}.xlsx'
    )
    response['Content-Disposition'] = (
        'attachment; filename="{filename}"'
    )

    # 將 workbook 寫入 response
    # 將 LAYOUT VIEW 移到第一個 Sheet
    layout_ws = wb['LAYOUT VIEW']
    wb._sheets.remove(layout_ws)
    wb._sheets.insert(0, layout_ws)
    wb.save(response)

    return response


@staff_member_required
def create_workstation(request):
    print('===== CREATE WORKSTATION =====')

    try:
        data = json.loads(request.body)

        op_id = data.get('operation_id')
        layout_id = data.get('layout_id')
        section = data.get('section')
        source_detail_id = data.get('source_detail_id')

        if not op_id:
            return JsonResponse({
                'success': False,
                'message': '缺少 operation_id'
            })

        if not layout_id:
            return JsonResponse({
                'success': False,
                'message': '缺少 layout_id'
            })

        blocked = released_layout_response(layout_id)
        if blocked:
            return blocked

        with transaction.atomic():
            operation = Operation.objects.get(pk=op_id)
            layout = Layout.objects.get(pk=layout_id)

            next_no = WorkStation.objects.filter(
                layout=layout
            ).count() + 1

            ws = WorkStation.objects.create(
                layout=layout,
                section=section,
                ws_code=f'WS{next_no:02}',
                ws_name=f'WS{next_no:02}'
            )

            group = OperationGroup.objects.create(
                layout=layout,
                group_name=operation.op_code,
                workstation=ws,
                sort_no=next_no
            )

            old_group_id = None
            old_total_ie = None

            if source_detail_id:
                detail = OperationGroupDetail.objects.filter(
                    pk=source_detail_id
                ).first()

                if detail:
                    old_group_id = detail.group_id

                    detail.group = group
                    detail.sort_no = 1
                    detail.save()

                    old_total_ie = (
                            OperationGroupDetail.objects
                            .filter(group_id=old_group_id)
                            .aggregate(total=Sum('operation__ie_time'))['total']
                            or 0
                    )

                else:
                    detail = OperationGroupDetail.objects.create(
                        group=group,
                        operation=operation,
                        sort_no=1
                    )

            else:
                detail = OperationGroupDetail.objects.create(
                    group=group,
                    operation=operation,
                    sort_no=1
                )

            total_ie = (
                    OperationGroupDetail.objects
                    .filter(group=group)
                    .aggregate(total=Sum('operation__ie_time'))['total']
                    or 0
            )

        return JsonResponse({
            'success': True,
            'group_id': group.id,
            'group_name': group.group_name,
            'ws_id': ws.id,
            'ws_name': ws.ws_name,
            'section': section,
            'operation_id': operation.id,
            'operation_name': operation.op_name,
            'op_code': operation.op_code,
            'detail_id': detail.id,
            'total_ie': float(total_ie),
            'old_group_id': old_group_id,
            'old_total_ie': float(old_total_ie) if old_total_ie is not None else None
        })

    except Operation.DoesNotExist:
        return JsonResponse({
            'success': False,
            'message': '工序不存在'
        })

    except Layout.DoesNotExist:
        return JsonResponse({
            'success': False,
            'message': 'Layout 不存在'
        })

    except Exception as e:
        print('CREATE WORKSTATION ERROR:', e)
        return JsonResponse({
            'success': False,
            'message': str(e)
        })


@csrf_exempt
def add_operation_to_group(request):
    data = json.loads(request.body)

    group_id = data.get('group_id')
    operation_id = data.get('operation_id')
    layout_id = data.get('layout_id')

    if not group_id:
        return JsonResponse({
            'success': False,
            'message': '缺少 group_id'
        })

    try:
        group = OperationGroup.objects.get(
            id=group_id
        )
    except OperationGroup.DoesNotExist:
        return JsonResponse({
            'success': False,
            'message': f'工作站不存在：group_id={group_id}'
        })

    operation = Operation.objects.get(id=operation_id)

    detail = OperationGroupDetail.objects.create(
        group=group,
        operation=operation,
        sort_no=group.details.count() + 1
    )

    return JsonResponse({
        'success': True,
        'group_id': group.id,
        'detail_id': detail.id,
        'total_ie': group.total_ie
    })


@require_POST
def add_operation_to_group2(request):
    data = json.loads(
        request.body
    )

    op_id = data['operation_id']

    group_id = data['group_id']

    group = OperationGroup.objects.get(
        pk=group_id
    )

    operation = Operation.objects.get(
        pk=op_id
    )

    next_sort = (
            group.details.count() + 1
    )

    if operation.layout_id != group.layout_id:
        return JsonResponse({
            'success': False,
            'message': 'Layout mismatch'
        })

    detail = OperationGroupDetail.objects.create(
        group=group,
        operation=operation,
        sort_no=next_sort
    )

    total_ie = (
            group.details.aggregate(
                total=Sum(
                    'operation__ie_time'
                )
            )['total']
            or 0
    )

    return JsonResponse({

        'success': True,
        'detail_id': detail.id,
        'total_ie': float(
            total_ie
        )

    })


@require_POST
def remove_operation(request):
    data = json.loads(request.body)
    detail_id = data['detail_id']
    detail = (
        OperationGroupDetail.objects
            .select_related('group')
            .get(pk=detail_id)
    )

    detail.delete()
    group_id = detail.group_id
    print(f'remove:{detail_id} to {group_id}')
    total_ie = (
            OperationGroupDetail.objects
            .filter(group_id=group_id)
            .aggregate(
                total=Sum(
                    'operation__ie_time'
                )
            )['total']
            or 0
    )

    return JsonResponse({
        'success': True,
        'group_id': group_id,
        'total_ie': float(total_ie)
    })


@require_POST
def move_operation(request):
    data = json.loads(
        request.body
    )

    detail_id = data['detail_id']

    new_group_id = data['group_id']
    # layout_id= data['layout_id']
    detail = (
        OperationGroupDetail.objects
            .get(pk=detail_id)
    )

    old_group = detail.group
    old_group_id = detail.group_id
    detail.group_id = new_group_id
    detail.save()

    old_ie = (
            OperationGroupDetail.objects
            .filter(group_id=old_group_id)
            .aggregate(
                total=Sum(
                    'operation__ie_time'
                )
            )['total']
            or 0
    )

    new_ie = (
            OperationGroupDetail.objects
            .filter(group_id=new_group_id)
            .aggregate(
                total=Sum(
                    'operation__ie_time'
                )
            )['total']
            or 0
    )
    remaining_count = (
        OperationGroupDetail.objects
            .filter(group_id=old_group_id)
            .count()
    )

    return JsonResponse({

        'success': True,

        'old_group_id':
            old_group.id,

        'old_ie':
            float(old_ie),

        'new_group_id':
            int(new_group_id),

        'new_ie':
            float(new_ie),
        'remaining_count': remaining_count
    })


@require_POST
@transaction.atomic
def delete_workstation(request):
    data = json.loads(request.body)
    group_id = data["group_id"]

    group = (
        OperationGroup.objects
        .select_for_update()
        .select_related("workstation")
        .get(pk=group_id)
    )

    ws = (
        WorkStation.objects
        .select_for_update()
        .get(pk=group.workstation_id)
    )

    group.delete()

    if not OperationGroup.objects.filter(
            workstation=ws
    ).exists():
        ws.delete()

    return JsonResponse({
        "success": True
    })


@require_POST
@transaction.atomic
def update_sort_no(request):
    data = json.loads(request.body)

    items = data["items"]

    details = []

    for idx, item in enumerate(items, start=1):
        details.append(
            OperationGroupDetail(
                id=item["detail_id"],
                sort_no=idx
            )
        )

    OperationGroupDetail.objects.bulk_update(
        details,
        ["sort_no"]
    )

    return JsonResponse({
        "success": True
    })


def workstation_builder(
        request,
        layout_id
):
    print(f'workstation_builder:{layout_id}')
    layout = get_object_or_404(
        Layout,
        pk=layout_id
    )

    # operations = (
    #     Operation.objects
    #         .filter(
    #         layout=layout
    #     )
    #         .order_by(
    #         'seq_no'
    #     )
    # )

    # groups = (
    #     OperationGroup.objects
    #         .filter(layout=layout)
    #         .select_related(
    #         'workstation'
    #     )
    #         .prefetch_related(
    #         'details__operation'
    #     )
    #         .order_by(
    #         'sort_no'
    #     )
    # )

    assigned_ids = (
        OperationGroupDetail.objects
            .filter(
            group__layout=layout
        )
            .values_list(
            'operation_id',
            flat=True
        )
    )

    operations = (
        Operation.objects
            .filter(
            layout=layout,
            is_split=False
        )
            .exclude(
            id__in=assigned_ids
        )
            .order_by(
            'seq_no',
            'split_no'
        )
    )

    groups_data = []

    groups = (
        OperationGroup.objects
            .filter(layout=layout)
            .select_related(
            'workstation'
        )
            .prefetch_related(
            'details__operation'
        )
            .order_by(
            'sort_no'
        )
    )
    for group in groups:
        try:
            ws_remark = json.loads(group.workstation.remark or '{}')
        except Exception:
            ws_remark = {}

        groups_data.append({

            'group_id':
                group.id,

            'group_name':
                group.group_name,

            'section':
                group.workstation.section,

            'workstation_id':
                group.workstation.id,

            'machine_groups':
                ws_remark.get('machine_groups', []),

            'total_ie':
                group.total_ie,
            'workstation_name': group.workstation.ws_name,
            'operations': [

                {

                    'detail_id':
                        detail.id,

                    'op_id':
                        detail.operation.id,

                    'op_code':
                        detail.operation.op_code,

                    'op_name':
                        detail.operation.op_name,

                    'ie_time':
                        detail.operation.ie_time,
                    # 優先使用 Builder 修改後保存的 machine_type
                    'machine_type': detail.machine_type or detail.operation.machine_type,

                    # 帶回 MachineModel ID，前端可以繼續識別
                    'machine_model_id': detail.machine_model_id or '',

                    'sort_no':
                        detail.sort_no,

                }

                for detail in
                group.details.all()
                    .order_by('sort_no')

            ]

        })
    machine_models_data = []
    machine_models = MachineModel.objects.filter(
        is_active=True
    ).order_by(
        'sort_order',
        'code'
    )

    for m in machine_models:
        machine_models_data.append({
            'id': m.id,
            'code': m.code,
            'name': m.name,
            'description': m.description or '',
            'image_url': m.image.url if m.image else '',
            'icon_url': m.icon.url if m.icon else '',
        })
    return render(
        request,
        'lean/builder/builder.html',
        {
            'layout': layout,
            'operations': operations,
            'machine_models_data': machine_models_data,
            # 'groups': groups,
            'groups_data': groups_data
        }
    )


@require_POST
def split_operation(request):
    """
    拆分 OP 池中未分配的 OP。
    body: { operation_id, parts: [ie_time, ie_time, ...] }
    """
    try:
        data = json.loads(request.body)
        op = get_object_or_404(Operation, pk=data.get('operation_id'))

        blocked = released_layout_response(op.layout_id)
        if blocked:
            return blocked

        try:
            parts = [int(x) for x in data.get('parts', [])]
        except (TypeError, ValueError):
            return JsonResponse({'success': False, 'message': 'IE 時間必須是整數'})

        if len(parts) < 2:
            return JsonResponse({'success': False, 'message': '至少要拆成 2 份'})
        if any(p <= 0 for p in parts):
            return JsonResponse({'success': False, 'message': '每份 IE 時間必須大於 0'})
        if sum(parts) != op.ie_time:
            return JsonResponse({
                'success': False,
                'message': f'各份 IE 時間總和（{sum(parts)}）必須等於原本的 {op.ie_time}'
            })
        if op.is_split:
            return JsonResponse({'success': False, 'message': '此 OP 已經拆分過'})
        if op.parent_operation_id:
            return JsonResponse({'success': False, 'message': '拆分出來的 OP 不能再拆分，請先合併還原'})
        if OperationGroupDetail.objects.filter(operation=op).exists():
            return JsonResponse({'success': False, 'message': '只能拆分 OP 池中尚未分配的 OP'})

        n = len(parts)

        with transaction.atomic():
            children = []
            previous = op.predecessor

            for i, ie in enumerate(parts, start=1):
                child = Operation.objects.create(
                    layout=op.layout,
                    style_no=op.style_no,
                    seq_no=op.seq_no,
                    op_code=f'{op.op_code}-{i}',
                    op_name=f'{op.op_name} ({i}/{n})',
                    ie_time=ie,
                    machine_type=op.machine_type,
                    section=op.section,
                    skill_level=op.skill_level,
                    predecessor=previous,
                    parent_operation=op,
                    split_no=i,
                )
                children.append(child)
                previous = child

            # 原本以此 OP 為前置工序的 OP，改接到最後一份
            Operation.objects.filter(
                predecessor=op
            ).exclude(
                pk__in=[c.pk for c in children]
            ).update(
                predecessor=children[-1]
            )

            op.is_split = True
            op.save(update_fields=['is_split'])

        print(f'split_operation:{op.id} -> {[c.id for c in children]}')

        return JsonResponse({'success': True, 'children': [c.id for c in children]})

    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


@require_POST
def merge_operation(request):
    """
    合併還原：刪除所有子 OP，恢復原本的 OP。
    body: { operation_id }（可傳原 OP 或任何一個子 OP 的 id）
    """
    try:
        data = json.loads(request.body)
        op = get_object_or_404(Operation, pk=data.get('operation_id'))
        parent = op.parent_operation if op.parent_operation_id else op

        blocked = released_layout_response(parent.layout_id)
        if blocked:
            return blocked

        if not parent.is_split:
            return JsonResponse({'success': False, 'message': '此 OP 不是拆分出來的'})

        children = list(parent.split_children.order_by('split_no'))

        if OperationGroupDetail.objects.filter(operation__in=children).exists():
            return JsonResponse({
                'success': False,
                'message': '還有拆分出來的 OP 已分配到工作站，請先全部移回 OP 池並儲存，再合併'
            })

        with transaction.atomic():
            if children:
                Operation.objects.filter(
                    predecessor=children[-1]
                ).exclude(
                    pk__in=[c.pk for c in children]
                ).update(
                    predecessor=parent
                )

            Operation.objects.filter(
                pk__in=[c.pk for c in children]
            ).delete()

            parent.is_split = False
            parent.save(update_fields=['is_split'])

        print(f'merge_operation:{parent.id}')

        return JsonResponse({'success': True, 'operation_id': parent.id})

    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def released_layout_response(layout_id):
    """
    Layout 為 Released 時禁止任何修改，回傳 403；否則回傳 None。
    """
    if layout_id and Layout.objects.filter(
        pk=layout_id,
        status='Released'
    ).exists():
        return JsonResponse({
            'success': False,
            'message': '此 Layout 已 Release，禁止修改。請先切換回 Draft。'
        }, status=403)

    return None


@require_POST
def draft_layout(request, layout_id):
    """
    將 Released 的 Layout 返回 Draft 狀態，之後可以再次修改。
    """
    layout = get_object_or_404(
        Layout,
        pk=layout_id
    )

    Layout.objects.filter(
        pk=layout.pk
    ).update(
        status='Draft'
    )

    print(f'draft_layout:{layout_id}')

    return JsonResponse({
        'success': True
    })


@require_POST
def release_layout(request, layout_id):
    """
    Release Layout：
    1. 刪除工序池中未分配到任何工作站的 OP（未出現在 OperationGroupDetail）
    2. 將 Layout 狀態改為 Released
    兩步驟在同一個 transaction 內，任何一步失敗都會整體回滾。
    """
    layout = get_object_or_404(
        Layout,
        pk=layout_id
    )

    if layout.status == 'Released':
        return JsonResponse({
            'success': False,
            'message': '此 Layout 已經是 Released 狀態'
        }, status=400)

    with transaction.atomic():
        assigned_ids = (
            OperationGroupDetail.objects
                .filter(
                group__layout=layout
            )
                .values_list(
                'operation_id',
                flat=True
            )
        )

        unassigned_operations = (
            Operation.objects
                .filter(
                layout=layout,
                is_split=False
            )
                .exclude(
                id__in=assigned_ids
            )
        )

        deleted_count = unassigned_operations.count()
        unassigned_operations.delete()

        Layout.objects.filter(
            pk=layout.pk
        ).update(
            status='Released'
        )

    print(f'release_layout:{layout_id} deleted_unassigned_ops={deleted_count}')

    return JsonResponse({
        'success': True,
        'deleted_operations': deleted_count
    })


def section_summary(request, layout_id):
    result = []
    print(f'section_summary:{layout_id}')
    for section in ['CHINH', 'PHU']:
        stations = (
            WorkStation.objects
                .filter(
                layout_id=layout_id,
                section=section
            )
        )
        ws_count = stations.count()
        groups = (OperationGroup.objects.filter(workstation__in=stations))
        op_count = (OperationGroupDetail.objects.filter(group__in=groups).count())
        ie_list = []
        for g in groups:
            total_ie = (
                    OperationGroupDetail.objects
                    .filter(group=g)
                    .aggregate(
                        total=Sum(
                            'operation__ie_time'
                        )
                    )['total']
                    or 0
            )
            ie_list.append(float(total_ie))
        total_ie = sum(ie_list)
        balance = 0
        if ie_list:
            balance = round(min(ie_list) / max(ie_list) * 100, 1)

        result.append({
            'section': section,
            'ws': ws_count,
            'ops': op_count,
            'ie': round(total_ie, 2),
            'balance': balance
        })
    return JsonResponse(result, safe=False)


def station_summary(request, layout_id, group_id):
    summary = (
        OperationGroupDetail.objects
            .filter(group_id=group_id)
            .aggregate(
            total_ie=Sum('operation__ie_time')
        )
    )

    machine_count = (
        OperationGroupDetail.objects
            .filter(group_id=group_id)
            .values(
            'operation__machine_type'
        )
            .distinct()
            .count()
    )

    operation_count = (
        OperationGroupDetail.objects
            .filter(group_id=group_id)
            .count()
    )

    print(f'station summary:{layout_id},{group_id}:{summary["total_ie"]},{operation_count},{machine_count}')
    return JsonResponse({
        'group_id': group_id,
        'total_ie': float(
            summary['total_ie'] or 0
        ),
        'operation_count': operation_count,
        'machine_count': machine_count
    })


@require_POST
def update_group_name(request):
    data = json.loads(
        request.body
    )

    group = (
        OperationGroup.objects.get(
            pk=data['group_id']
        )
    )

    blocked = released_layout_response(group.layout_id)
    if blocked:
        return blocked

    group.group_name = (
        data['group_name']
    )

    group.save(
        update_fields=[
            'group_name'
        ]
    )

    return JsonResponse({
        'success': True
    })
    # @csrf_exempt
    # def save_group(request):
    #     data = json.loads(request.body)
    #     op_id = data['operation']
    #     group_id = data['group']
    #     OperationGroupDetail.objects.update_or_create(operation_id=op_id, defaults={'group_id': group_id})
    #     return JsonResponse({'success': True})
    #
    #
    # @csrf_exempt
    # def rename_group(request):
    #     data = json.loads(
    #         request.body
    #     )
    #
    #     group = OperationGroup.objects.get(
    #         id=data['group']
    #     )
    #
    #     group.group_name = data['name']

    group.save()

    return JsonResponse({
        'success': True
    })


def get_station_sam(group):
    return (group.operations.aggregate(total=Sum('operation__ie_time'))['total'] or 0)


def cycle_time(layout):
    available_time = (layout.working_hours * 3600)
    return (available_time / layout.target_qty)


# 工作站效率
def station_balance(group, layout):
    station_sam = get_station_sam(group)
    ct = cycle_time(layout)
    return round(station_sam / ct * 100, 1)


# 整線平衡率
# def line_balance(layout):
#     stations = (WorkStationGroup.objects.filter(layout=layout))
#     sams = []
#     for s in stations:
#         sams.append(get_station_sam(s))
#     if not sams:
#         return 0
#     max_sam = max(sams)
#     return round(sum(sams) / (len(sams) * max_sam) * 100, 1)


# 改群組名稱
@csrf_exempt
def rename_group(request):
    data = json.loads(request.body)
    group = OperationGroup.objects.get(id=data['group'])
    group.group_name = data['name']
    group.save()
    return JsonResponse({'success': True})
