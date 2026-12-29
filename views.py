import base64, logging, shutil, tempfile, pickle, json, os, io, time
from django.views.generic import View, TemplateView
from django.shortcuts import render, redirect
from django.http import HttpResponse, StreamingHttpResponse, JsonResponse,FileResponse
from django.views.decorators.csrf import csrf_exempt
from PIL import Image
from openpyxl.styles import Side, Border, PatternFill, Font
from rapidfuzz import process, fuzz
from django.db.models import Exists, F, Case, Q, BooleanField,When, Sum, Avg, Count, Max, Func, Min, CharField, DateTimeField, \
    DateField, FloatField, IntegerField, Subquery, OuterRef, ExpressionWrapper, Value
from django.db.models.functions import Round, Cast, TruncDate, Trunc, JSONObject, Lower, Concat, Coalesce
from .filters import Style_ftyFilter, Style_polistFilter, buyFilter, VideoFilter
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from django.conf import settings
from django.urls import resolve, reverse
from .forms.forms_genrep import Gen_plan_polist_Form, Gen_plan_Form, Gen_buy_Form, Gen_prog_Form, Gen_yearfac_Form, \
    ChooseSeason_Form, Gen_showkpi_Form, Gen_fac_Form, Gen_cmt_Form, Gen_update_Form, Gen_catalog_Form, \
    Gen_halfyear_Form, Gen_polistpic_Form, Gen_OA_Form, Gen_DialyFob_MON_FAC_Form, POOrderForm
from .sunrise import *
from .connect_server import *
from datetime import datetime, date
from dateutil.relativedelta import relativedelta
from .models.models_base import Events, Video, Tag, TaskProgress, Factory
from .models.models_lean import Layout
from .views_json import *
from .page_componet import *
# from .myunit import *
from .MYCV2 import *
from django.views import generic
from .helpers import get_page_list  # , ajax_required

from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.views.decorators.http import require_POST, require_http_methods
from django.contrib import admin, messages
from django.core.serializers.json import DjangoJSONEncoder
from pathlib import *
from .CAPACITY_Evaluate import *
from django.db import transaction
from .dxf_qr_utils import (
    generate_dxf,
    generate_rdworks_dxf,
    load_rdworks_glyph_sources,
    MAX_DXF_SIZE,
)

logger = logging.getLogger('task_logger')
num_progress = 0
progress = 0

# def start_task(request):
#     global progress
#     progress = 0  # 重置進度
#     # 模擬長時間任務
#     for i in range(1, 11):
#         time.sleep(1)  # 模擬工作，每秒進度增加 10%
#         print(i)
#         progress = i * 10
#     return JsonResponse({'status': 'completed'})


# def get_progress(request):
#     global progress
#     return JsonResponse({'progress': progress})
from .services.weather_service import get_weather


def daily_health(request):
    now = timezone.now()

    weather = get_weather(
        latitude=10.8231,
        longitude=106.6297,
        city="Ho Chi Minh City",
    )

    return render(
        request,
        "daily_health.html",
        {
            "date": now.strftime("%A"),
            "date_number": now.strftime("%d %B %Y"),
            "time": now.strftime("%H:%M"),
            "check_time": now.strftime("%Y-%m-%d %H:%M:%S"),

            "weather": weather,
        },
    )


def dashboard(request):
    return render(request, "dashboard.html")


def group_check(user):
    return user.is_authpolist_pic_excelenticated() and user.is_god()


def test_progress1(request):
    # return JsonResponse(num_progress, safe=False)
    #
    return render(request, 'showprogress.html')


'''
前端JS需要访问此程序来更新数据
'''


def show_progress(request):
    # print('show_progress----------' + str(num_progress))
    # 定義全局變量，在處理程序中改變，然後給前端查詢
    return JsonResponse(num_progress, safe=False)


'''
后台实际处理程序，即要處理的事務
'''


def process_data(request):
    # ...
    global num_progress
    for i in range(12345666):
        # ... 数据处理业务
        num_progress = i * 100 / 12345666;  # 更新后台进度值，因为想返回百分数所以乘100
        # print 'num_progress=' + str(num_progress)
        # time.sleep(1)
        res = num_progress
        # print 'i='+str(i)
        # print 'res----='+str(res)
    return JsonResponse(res, safe=False)


def test2(request):  # 檢查權限可以加到VIEW CLASS 裏
    qs = dailyoptions.objects.all()
    # 手動建立一個清單給 JS 使用
    config_data = []
    for item in qs:
        config_data.append({
            "id": item.config_id,
            "name": "TEST",
            "keywords": item.webkeywords,
            "periods": item.periods or [],
            "items": item.items or [],
            "itemtypes": item.itemTypes or [],
            "serverUrl": item.serverUrl,
            "apikey": item.apikey,
            "description": item.description,
        })

    context = {
        'configs': qs,  # 用於生成下拉選單的標籤
        # 使用 json.dumps 確保格式標準
        'configs_json': json.dumps(config_data)
    }
    print(context)
    return render(request, 'dms_qrcode.html', context)


# AJAX 更新視圖
def update_test_qty(request):
    from .mqtt_service import mqtt_service
    mqtt_service.publish(
        "factory/test",
        "hello",
        qos=1,
    )
    return JsonResponse({'status': 'error'}, status=400)


def updatemodel_field(self, key, value):  # update django model
    # This will raise an AttributeError if the key isn't an attribute
    # of your model
    getattr(self, key)
    setattr(self, key, value)


class StyleAutocompleteView(View):
    def get(self, request):
        # 獲取前端輸入的關鍵字
        q = request.GET.get('term', '').strip()
        results = []

        if q:
            # 使用 __icontains 進行不區分大小寫的模糊搜尋
            # distinct() 避免因為多條紀錄導致款號重複出現
            season_list = Season.objects.filter(used_bool=True).values_list('name', flat=True)
            styles = Style_FOBIE.objects.filter(season_text__in=season_list, style_text__icontains=q).values_list(
                'style_text',
                flat=True).distinct()[
                :50]  # 限制最多回傳 10 筆，優化效能
            results = list(styles)
        return JsonResponse(results, safe=False)


class GroupAutocompleteView(View):
    def get(self, request):
        # 獲取前端輸入的關鍵字
        q = request.GET.get('term', '').strip()
        results = []

        if q:
            groups = Group.objects.filter(catolog_text='WORKLINE', name__icontains=q).order_by('name').values_list(
                'name',
                flat=True).distinct()[
                :50]
            results = list(groups)
        return JsonResponse(results, safe=False)


def project_show(request, catalog):
    # Resolve catalog first so LEAN can use month choices for its BUY filter.
    current_catalog = request.POST.get("catalog", catalog) if request.method == "POST" else catalog
    used_only = request.method != "POST" or request.POST.get("used_only") == "1"

    if request.method == "POST":
        form = Gen_catalog_Form(request.POST)
    else:
        # GET 请求时，初始化表单并默认选中 URL 传进来的 catalog
        form = Gen_catalog_Form(initial={'catalog': current_catalog})

    lean_month_choices = []
    if current_catalog == 'LEAN':
        month_dates = buyprojectdetail.objects.filter(
            buyproject__catolog_text='LEAN', prod_date__isnull=False
        ).dates('prod_date', 'month', order='DESC')
        lean_month_choices = [(month.strftime('%Y-%m'), month.strftime('%Y-%m')) for month in month_dates]
        month_values = {value for value, _ in lean_month_choices}
        form.fields['buy'].label = 'Month'
        form.fields['buy'].choices = lean_month_choices
        form.fields['buy'].required = bool(lean_month_choices)
        if request.method == 'POST':
            selected_month = request.POST.get('buy', '')
            if selected_month not in month_values and lean_month_choices:
                form_data = request.POST.copy()
                form_data['buy'] = lean_month_choices[0][0] if lean_month_choices else ''
                form = Gen_catalog_Form(form_data)
                form.fields['buy'].label = 'Month'
                form.fields['buy'].choices = lean_month_choices
                form.fields['buy'].required = True
        elif lean_month_choices:
            form.initial['buy'] = lean_month_choices[0][0]
    elif request.method == 'POST':
        available_buys = {value for value, _ in form.fields['buy'].choices}
        selected_buy = request.POST.get('buy', '')
        if selected_buy not in available_buys:
            form_data = request.POST.copy()
            form_data['buy'] = ''
            form = Gen_catalog_Form(form_data)

    fty_choices = [('', '-- ALL --')] + list(
        Factory.objects.filter(belong_text='PKI').order_by('name').values_list('name', 'name')
    )
    form.fields['fct'].label = 'FTY'
    form.fields['fct'].choices = fty_choices
    if request.method == 'POST' and request.POST.get('fct', '') not in {value for value, _ in fty_choices}:
        form_data = request.POST.copy()
        form_data['fct'] = ''
        if current_catalog == 'LEAN':
            selected_month = request.POST.get('buy', '')
            if selected_month not in month_values:
                form_data['buy'] = lean_month_choices[0][0] if lean_month_choices else ''
        form = Gen_catalog_Form(form_data)
        form.fields['fct'].label = 'FTY'
        form.fields['fct'].choices = fty_choices
        if current_catalog == 'LEAN':
            form.fields['buy'].label = 'Month'
            form.fields['buy'].choices = lean_month_choices
            form.fields['buy'].required = bool(lean_month_choices)

    if request.method == 'POST' and form.is_valid():
        current_catalog = form.cleaned_data.get('catalog') or current_catalog

    # 统一动态生成数据源 URL
    dataurl = reverse('pkiapp:json_project', kwargs={'catalog': current_catalog})

    # --- 核心性能优化 1：一次性查出 project 及其关联的看板数据，避免 N+1 ---
    # 假设 buyproject 到 kanban 是多对多，通过 prefetch_related 降低查询消耗
    project_obj = buyproject.objects.filter(catolog_text=current_catalog).prefetch_related('kanban').first()

    columnlist = []
    kanbans = []

    if project_obj:
        # 解析基础列
        if project_obj.basecolumn_text:
            try:
                columnlist = json.loads(project_obj.basecolumn_text)
            except json.JSONDecodeError:
                try:
                    columnlist = json.loads(project_obj.basecolumn_text.replace("'", '"'))
                except json.JSONDecodeError:
                    columnlist = []

        # 依 BUYPROJECT 已保存的 KANBAN 順序生成前端欄位，未設定過順序時按名稱排列。
        kanban_items = [k for k in project_obj.kanban.all() if k.name]
        kanban_by_id = {str(k.pk): k for k in kanban_items}
        saved_kanban_order = [str(item_id) for item_id in (project_obj.kanban_order_json or [])]
        kanbans = [kanban_by_id[item_id] for item_id in saved_kanban_order if item_id in kanban_by_id]
        ordered_ids = {str(k.pk) for k in kanbans}
        kanbans.extend(sorted(
            (k for k in kanban_items if str(k.pk) not in ordered_ids),
            key=lambda k: (k.name.casefold(), k.pk),
        ))

    # 构造前端所需的列配置
    columnarray = []

    # 1. 第一栏：USED
    columnarray.append({
        'title': 'USED',
        'field': 'used_bool',
        'editor': 'usedEditor',
        'input_type': 'checkbox',
        'formatter': "tickCross"
    })

    # --- 核心性能优化 3：字典推导式移到循环外（只执行一次） ---
    field_dic = {field.name: field.verbose_name for field in buyprojectdetail._meta.fields}
    model_fields = {field.name: field for field in buyprojectdetail._meta.fields}

    # 2. 基础栏位
    for col in columnlist:
        vartitle = field_dic.get(col, col).replace("\n", "")
        model_field = model_fields.get(col)
        internal_type = model_field.get_internal_type() if model_field else 'CharField'
        if internal_type in ('DateField', 'DateTimeField'):
            input_type = 'date'
        elif internal_type in ('IntegerField', 'BigIntegerField', 'SmallIntegerField', 'PositiveIntegerField', 'PositiveSmallIntegerField', 'FloatField', 'DecimalField'):
            input_type = 'number'
        elif internal_type in ('TextField',):
            input_type = 'textarea'
        else:
            input_type = 'text'
        columnarray.append({
            'title': vartitle,
            'field': col,
            'editor': 'baseEditor',
            'input_type': input_type,
            'width': 80,
            'widthUnit': 'px'
        })

    # 3. 看板/进度日期栏位 (基于前面一次性提取的普通 List 循环，速度极快)
    for i, kanban in enumerate(kanbans):
        vartitle = kanban.name.replace("\n", "")
        kanban_column = {
            'title': vartitle,
            'field': f"f{i + 1}_plan_date",
            'editor': 'dateEditor',
            'width': 120,
            'widthUnit': 'px',
            'visible': True
        }
        if current_catalog == 'LEAN':
            kanban_column['lt_int'] = kanban.lt_int
        columnarray.append(kanban_column)

    # 序列化传给前端
    columnarray_json = json.dumps(columnarray, cls=DjangoJSONEncoder)

    # print(columnarray_json)
    context = {
        'form': form,
        'dataurl': dataurl,
        'columnarray': columnarray_json,
        'current_catalog': current_catalog,
        'used_only': used_only,
    }
    return render(request, 'projectshow.html', context)


def export_project_excel(request):
    data = json.loads(request.POST['json'])
    cols = json.loads(request.POST['columns'])

    kanban_fields = {
        col.get('field') for col in cols
        if isinstance(col.get('field'), str) and col['field'].endswith('_plan_date')
    }
    # NV PP 使用獨立規則：空值=未復；早於今天=OK；今天或未來保留日期
    nv_pp_fields = {
        col.get('field') for col in cols
        if col.get('title') == 'NV PP' or col.get('field') == 'NV PP'
    }
    today_date = pd.Timestamp.today().date()
    for row in data:
        for field in nv_pp_fields:
            value = row.get(field)
            if value is None or str(value).strip() == '':
                row[field] = '未復'
            else:
                try:
                    nv_pp_date = datetime.strptime(str(value)[:10], '%Y-%m-%d').date()
                    row[field] = 'OK' if nv_pp_date < today_date else nv_pp_date
                except (TypeError, ValueError):
                    # 非日期的既有文字值保持原樣
                    pass

        for field in kanban_fields - nv_pp_fields:
            value = row.get(field)
            if isinstance(value, str) and value:
                try:
                    row[field] = datetime.strptime(value[:10], '%Y-%m-%d').date()
                except ValueError:
                    pass

    df = pd.DataFrame(data)

    renameMap = {c['field']: c['title'] for c in cols}
    df.rename(columns=renameMap, inplace=True)

    order = [c['title'] for c in cols]
    df = df[order]
    kanban_excel_columns = {
        index for index, col in enumerate(cols, start=1)
        if col.get('field') in kanban_fields
    }
    nv_pp_excel_columns = {
        index for index, col in enumerate(cols, start=1)
        if col.get('field') in nv_pp_fields
    }

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Kanban')
        ws = writer.sheets['Kanban']
        ws.row_dimensions[1].height = 40
        for cell in ws[1]:
            cell.alignment = Alignment(
                wrap_text=True,
                vertical='center',
                horizontal='center'
            )
        greenFill = PatternFill(start_color='00AA00', end_color='00AA00', fill_type='solid')
        yellowFill = PatternFill(start_color='FFFF00', end_color='FFFF00', fill_type='solid')
        overdueFill = PatternFill(start_color='FF0000', end_color='FF0000', fill_type='solid')
        redFont = Font(color='FF0000', bold=True)
        whiteFont = Font(color='FFFFFF', bold=True)
        today = pd.Timestamp.today().normalize()
        thin = Side(border_style='thin', color='000000')
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.border = border
                if cell.column in nv_pp_excel_columns:
                    if cell.value == '未復':
                        cell.fill = yellowFill
                        cell.font = redFont
                    elif cell.value == 'OK':
                        cell.fill = greenFill
                        cell.font = whiteFont
                    else:
                        try:
                            pd.to_datetime(cell.value)
                            cell.number_format = 'yyyy-mm-dd'
                            ws.column_dimensions[cell.column_letter].width = 12
                        except (TypeError, ValueError):
                            pass
                    continue
                if cell.column in kanban_excel_columns:
                    if cell.value in [None, '']:
                        cell.fill = yellowFill
                        cell.font = redFont
                        continue
                    if cell.value == 'OK':
                        cell.fill = greenFill
                        cell.font = whiteFont
                        continue
                    try:
                        kanban_date = pd.to_datetime(cell.value)
                        cell.number_format = 'yyyy-mm-dd'
                        ws.column_dimensions[cell.column_letter].width = 12
                        if kanban_date.normalize() < today:
                            cell.fill = overdueFill
                            cell.font = whiteFont
                    except (TypeError, ValueError):
                        pass
                    continue
                if cell.value in [None, '']:
                    cell.fill = yellowFill
                    cell.font = redFont
                    continue
                try:
                    d = pd.to_datetime(cell.value)
                    ws.column_dimensions[cell.column_letter].width = 12

                    if d.normalize() < today:
                        cell.value = 'OK'
                        cell.fill = greenFill
                        cell.font = whiteFont
                    else:
                        cell.number_format = 'yyyy-mm-dd'

                except:
                    pass
        # for col in ws.columns:
        #     maxlen = max(len(str(cell.value))
        #                  if cell.value
        #                  else 0
        #                  for cell in col
        #                  )
        #     ws.column_dimensions[col[0].column_letter].width = (
        #             maxlen + 3
        #     )

    output.seek(0)
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename=project.xlsx'
    return response


def export_project_excel2(request):
    data = json.loads(request.POST.get('json', '[]'))
    df = pd.DataFrame(data)
    # 去掉不要欄位
    # dropcols = ['state', '_data']
    # df.drop(
    #     columns=dropcols,
    #     errors='ignore',
    #     inplace=True
    # )
    # 日期格式
    # datecols = [
    #     '最新交期',
    #     '標准到廠期',
    #     '預計到廠期',
    #     '下單日'
    # ]
    #
    # for c in datecols:
    #     if c in df:
    #         df[c] = pd.to_datetime(
    #             df[c],
    #             errors='coerce'
    #         )
    #         df[c] = df[c].dt.strftime(
    #             '%Y-%m-%d'
    #         )

    # 數字格式
    # moneycols = [
    #     '未排FOB',
    #     '訂單FOB',
    #     'FOBUNIT'
    # ]
    #
    # for c in moneycols:
    #     if c in df:
    #         df[c] = pd.to_numeric(
    #             df[c],
    #             errors='coerce'
    #         ).fillna(0)
    #
    #         # 修改內容
    # df.replace(
    #     'TBA',
    #     '',
    #     inplace=True
    # )

    # 新欄
    # df['FOB合計'] = (
    #         df['未排FOB']
    #         +
    #         df['訂單FOB']
    # )

    # 排序
    # sortcols = [
    #     'BUY',
    #     '工廠',
    #     '最新交期'
    # ]
    #
    # sortcols = [
    #     c for c in sortcols
    #     if c in df.columns
    # ]
    #
    # if sortcols:
    #     df.sort_values(
    #         sortcols,
    #         inplace=True
    #     )

    output = io.BytesIO()
    with pd.ExcelWriter(
            output,
            engine=
            'openpyxl'
    ) as writer:
        df.to_excel(
            writer,
            index=False,
            sheet_name=
            'Kanban'
        )
        ws = writer.sheets[
            'Kanban'
        ]

        # 欄寬
        for col in ws.columns:
            maxlen = max(
                len(
                    str(
                        cell.value
                    )
                )
                if cell.value

                else 0

                for cell in col

            )

            ws.column_dimensions[
                col[0]
                .column_letter
            ].width = (
                    maxlen + 3
            )

    output.seek(0)

    response = HttpResponse(
        output.read(),
        content_type=
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

    response[
        'Content-Disposition'
    ] = (
        'attachment; '
        'filename=project.xlsx'
    )

    return response


def project_show2(request, catalog):  # 給出data 的url , 並傳入一些參數，可以再加入FORM,不使用AJAX
    dataurl = reverse('pkiapp:json_project',
                      kwargs={'catalog': catalog})
    columnarray = []
    if request.method == "POST":
        form = Gen_catalog_Form(request.POST)
        if form.is_valid():
            dataurl = reverse('pkiapp:json_project',
                              kwargs={'catalog': form.cleaned_data["catalog"]})
            columnlist = eval(
                buyproject.objects.filter(catolog_text=form.cleaned_data["catalog"]).values('basecolumn_text')[0][
                    'basecolumn_text'])
            kanbanlist = buyproject.objects.filter(catolog_text=form.cleaned_data["catalog"]).values('kanban__name')

            # for key, value in duplicate_image_mapping.items():
            #     f.write(f"{key} : {value}\n")
            columnarray = []
            columnarray.append({'title': 'USED', 'field': 'used_bool', 'editor': True, 'formatter': "tickCross",
                                'headerVertical': True, })
            field_dic = {}
            for field in buyprojectdetail._meta.fields:
                field_dic[field.name] = field.verbose_name

            for i in range(len(columnlist)):  # 如何轉換成可讀名稱
                vartitle = field_dic[columnlist[i]]
                columnarray.append(
                    {'title': f"{vartitle}".replace("\n", ""), 'field': columnlist[i], 'headerWordWrap': True,
                     'width': 65, 'headerMenu': 'headerMenu', 'headerFilter': "list",
                     'headerFilterParams': {'valuesLookup': True, 'clearable': True}})

            for i in range(len(kanbanlist)):
                vartitle = kanbanlist[i]['kanban__name']
                columnarray.append(
                    {'title': f"{vartitle}".replace("\n", ""), 'field': "f" + str(i + 1) + "_plan_date",
                     'editor': 'dateEditor', 'accessorDownload': 'myAccessor',
                     'headerWordWrap': True, 'formatter': "textarea", 'headerMenu': 'headerMenu'})


    else:
        form = Gen_catalog_Form()

    # 還沒有cleaned_data,注意錯誤的斜杠
    # print(columnarray)

    columnarray = json.dumps(columnarray, cls=DjangoJSONEncoder)
    context = {'form': form, 'dataurl': dataurl, 'columnarray': columnarray}
    return render(request, 'prdtabulatortable.html', context)


def json_projectsave(request):  # editable save
    if request.method == 'POST':
        myjson = request.POST.get('json', None)
        if myjson:
            data = json.loads(myjson)
            for item in data:
                try:
                    obj = buyprojectdetail.objects.get(pk=item['id'])
                    for key, value in item.items():
                        if (key.find('_plan_date') > 0) & (value == ''):  # 前面寫錯，沒有用到f1_plan_date
                            # print(key,value,'nnnnnnnnnnnnnnnnnnnnnnnnn')
                            getattr(obj, key)
                            setattr(obj, key, None)
                        else:
                            getattr(obj, key)
                            setattr(obj, key, value)
                        # 當日期為空時，不能儲存
                        # obj.save(update_fields=key)
                        # print(item['id'], key, value, 'aaaaaaaaaaaaaaaaa')
                    obj.save()
                except:
                    raise
    context = {}
    context["status"] = 200
    response = JsonResponse(context)
    return response


def check_simpic(request):  # 檢查權限可以加到VIEW CLASS 裏
    seasonlist = Polist.objects.all().values('sea_text').distinct()
    stylelist = Polist.objects.all().values('style_text').distinct()
    base_qs = Style_fty.objects.filter(season_text__in=seasonlist, style_text__in=stylelist)
    # .values('id', 'season_text','style_text','Similar_text','basestyle_text','photo', )

    ext = '{:%Y%m%d%H%M%S}'.format(datetime.now())
    filename = settings.MEDIA_ROOT + u'\\rpt\\simimage_' + ext + '.xlsx'
    writer = pd.ExcelWriter(filename, engine='openpyxl')
    dict = find_duplicate_polist(base_qs)
    df = pd.DataFrame(dict)
    df.to_excel(writer, sheet_name='similar', index=False)
    writer.close()

    outputname = 'pki_simimg.xlsx'
    response = StreamingHttpResponse(readFile(filename))
    response['Content-Type'] = 'application/octet-stream'
    response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
    return response


# def showstyle(request, style):
#     img = Style_fty.objects.filter(style_text=style)
#     for i in img:
#         print(i.season_text, i.photo.url, 'aaaaaaaaaaapraaaaaaaaaaaaaaa')
#     return render(request, "showstyle.html", {'img': img})


# Create your views here.

def index(request):
    return render(request, "base.html")


def index26(request):
    return render(request, "base26.html")


def prdindex(request, Context):
    return render(request, "prdindex.html")


# def change_field(request,model,field,pklist=None,simvalue=None,):
def change_field(request):
    jsondata = json.loads(request.body)
    # kwargs = {
    #     # 动态查询的字段
    # }
    # kwargs[myfield] = myvalue
    # mymodel.objects.filter(**kwargs)
    for key in jsondata:
        model = jsondata['model']
        field = jsondata['field']
        simvalue = jsondata['simvalue']
        pklist = jsondata['pklist']

    mymodel = apps.get_model(app_label='pki', model_name=model)
    for i in pklist:
        # print(eval(i[0]))
        myObj = mymodel.objects.get(pk=eval(i[0]))
        setattr(myObj, field, simvalue)
        myObj.save(update_fields=[field])
        # fields = model._meta.get_fields()
        # matching_fields = [f for f in fields if isinstance(f, models.FileField) and f.name == field_name]
        # search for `VideoFields`
        # fields = instance._meta.fields
        # for field in fields:
        #     if isinstance(field, VideoField):
        #         if not getattr(instance, field.name):
        #             # ignore empty fields
        #             continue
        #
        #         # trigger conversion
        #         fieldfile = getattr(instance, field.name)
        #         convert_video(fieldfile)
    #     data = data.decode('utf-8')
    #     # parse the JSON data
    #     data = json.loads(data)
    #     # now you can access the data as a dictionary
    #     my_field = data['my_field']
    #     ...
    #     ...
    #     ...
    #     # return a JSON response
    #     return JsonResponse({'message': 'Data received'}, safe=False)
    # else:
    #     return JsonResponse({'error': 'Bad request'}, status=400)
    # return HttpResponse("已更改同款")
    context = {}
    context["status"] = 200
    response = JsonResponse(context)
    return response

    # def fcs_dialy(request, fac, lt, searchfield):
    fcsdaily_obj = Fcs_Dialy.objects.all()
    base_qs = Fcs_Dialy.objects.extra(
        select={'photo': 'pki_style_fty.photo'},
        tables=['pki_style_fty'],
        where=['pki_fcs_dialy.season_text=pki_style_fty.season_text',
               'pki_fcs_dialy.style_text=pki_style_fty.style_text']
    ).values('fty_text', 'pmon_str').annotate(
        FOB=Sum("fobamt_float"), QTY=Sum("qty_int"))

    fcs_dialytable = Prod_histtable(base_qs)
    # RequestConfig(request).configure(fcs_dialytable)

    context = {"table": fcs_dialytable}
    return render(request, 'fcs_dialy.html', context)


def get_poprog_df(fac, lt, searchfield):
    # 当除数为零时，结果有NONE, 先取得近10天
    # 要全部算完再來filter,一個用於計算，一個用於結果
    # 当除数为零时，结果有NONE, 先取得近10天
    # 要全部算完再來filter,一個用於計算，一個用於結果
    faclist = fac.split(',')
    data_now = []
    df_posize = pd.DataFrame.from_records(PO_erp.objects.filter(pocrd_date__gte=datetime.today(),
                                                                pocrd_date__lt=datetime.today() + timedelta(
                                                                    lt)).values())
    if len(df_posize) > 0:
        df_posize = dict_diangoChange(df_posize, 'PO_erp', False)
        df_fty = pd.DataFrame.from_records(Style_fty.objects.all().values())
        df_fty = dict_diangoChange(df_fty, 'Style_fty', False)
        df_posize['STYLE'] = df_posize['STYLE'].apply(lambda s: style2cstyle(s))
        df_posize = pd.merge(df_posize, df_fty[['季別', 'STYLE', '工廠']], how='left', left_on=['季別', 'STYLE'],
                             right_on=['季別', 'STYLE'])
        df_posize['工廠'].fillna('TBA', inplace=True)  #
        df_posize = df_posize[df_posize['工廠'].isin(faclist)]
        if len(df_posize) > 0:
            # print(searchfield)
            if searchfield == 'QC數':
                df_prog = pd.DataFrame.from_records(VIEW_PO_prog.objects.filter(prog_text='QC數').values())
                df_prog = dict_diangoChange(df_prog, 'VIEW_PO_prog', True)

                df_prog = df_prog.fillna(0)

            elif searchfield == '在制品數':
                df_prog1 = pd.DataFrame.from_records(VIEW_PO_prog.objects.filter(prog_text='派工數F').values())
                df_prog1 = dict_diangoChange(df_prog1, 'VIEW_PO_prog', True)
                df_prog2 = pd.DataFrame.from_records(VIEW_PO_prog.objects.filter(prog_text='QC數').values())
                df_prog2 = dict_diangoChange(df_prog2, 'VIEW_PO_prog', True)
                df_prog = pd.merge(df_prog1, df_prog2, how="left", on=['CPO', '色組', '尺寸', 'PO ITEM'],
                                   suffixes=("X", "Y"))
                df_prog = df_prog.fillna(0)
                # df_prog['欠數']=df_prog['完成數X']-df_prog['完成數Y']
                # df_prog=df_prog[df_prog['欠數']!=0]
            elif searchfield == '成品數':
                df_prog = pd.DataFrame.from_records(VIEW_PO_prog.objects.filter(prog_text='入倉數').values())
                df_prog = dict_diangoChange(df_prog, 'VIEW_PO_prog', True)
            else:
                df_prog = pd.DataFrame.from_records(VIEW_PO_prog.objects.filter(prog_text=searchfield).values())
                df_prog = dict_diangoChange(df_prog, 'VIEW_PO_prog', True)

            if len(df_prog) > 0:
                # 連接工廠，STYLE 要轉換才行
                data_now = pd.merge(df_posize, df_prog, how='left', on=['CPO', '色組', '尺寸', 'PO ITEM'])
                data_now = data_now.fillna(0)

                # 選擇要顯示什麼數據
                data_now = data_now[data_now['出貨方式'] != 'SB']  # 不顯示
                if len(data_now) > 0:
                    if (searchfield == '未包裝數') | (searchfield == '在制品數'):  # 計算的方式
                        data_now['欠數'] = data_now['完成數X'] - data_now['完成數Y']
                        # writer = pd.ExcelWriter('D:\\進度.xlsx', engine='openpyxl')
                        # data_now.to_excel(writer, sheet_name='進度', index=False)
                        # writer.close()
                        data_now = data_now[data_now['欠數'] != 0]
                    elif searchfield == '成品數':
                        data_now['欠數'] = data_now['加裁數'] - data_now['完成數']
                        # data_now = data_now[data_now['欠數'] == 0]  尺碼無欠不等於全部無欠,負數表示有多
                    else:
                        data_now['欠數'] = data_now['加裁數'] - data_now['完成數']
                        # writer = pd.ExcelWriter('D:\\進度.xlsx', engine='openpyxl')
                        # data_now.to_excel(writer, sheet_name='進度', index=False)
                        # writer.close()
                        data_now = data_now[data_now['欠數'] != 0]

                    # 准備資料

                    if len(data_now) > 0:
                        data_now = pd.pivot_table(data_now,
                                                  index=['客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組', '國別', 'CPO',
                                                         '最新交期',
                                                         '出貨方式', '工廠'], values=['訂單數', '加裁數', '欠數'],
                                                  aggfunc=[np.sum],
                                                  fill_value='')
                        data_now.sort_values(by=['最新交期', 'STYLE'], inplace=True)
                        data_now.reset_index(inplace=True)
                        data_now.columns = [''.join(col).strip().replace('sum', '') for col in
                                            data_now.columns.values]
                        # writer = pd.ExcelWriter('D:\\進度.xlsx', engine='openpyxl')
                        # data_now.to_excel(writer, sheet_name='進度', index=False)
                        # writer.close()
                        data_now = data_now[
                            ['客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組', '國別', 'CPO', '最新交期', '出貨方式',
                             '工廠', '訂單數', '加裁數',
                             '欠數']]

    return data_now


def get_poprogware_df(request, fac, showtotal):  # '取得包裝庫存數
    # faclist = fac.split(',')
    df_prog = pd.DataFrame.from_records(PO_prog.objects.filter(crd2_date__gte=datetime.today()).values())
    df_prog = dict_diangoChange(df_prog, 'po_prog', False)
    df_prog['STYLE'] = df_prog['STYLE'].apply(lambda s: style2cstyle(s))

    data_now = get_factory(df_prog, '季別', 'STYLE', 'BUY', 'proctype_text')
    data_now.rename(columns={'factoryname_text': '工廠', }, inplace=True)

    # if fac == 'ALL':
    #     fac = FAC_ALL
    # if type(fac).__name__ == 'str':
    #     fac = list(fac.split(','))
    #
    # data_now = data_now[data_now['工廠'].isin(fac)]

    faclist = get_faclist(fac)

    data_now = data_now[data_now['工廠'].isin(faclist)]

    if showtotal == 'true':
        data_now = pd.pivot_table(data_now,
                                  index=['工廠', ], values=['訂單數', 'QC數', '入倉數'],
                                  aggfunc=[np.sum],
                                  fill_value='')
        data_now['STYLE'] = ''
        data_now['BUY'] = ''


    else:
        data_now = pd.pivot_table(data_now,
                                  index=['工廠', 'STYLE', 'BUY', ], values=['訂單數', 'QC數', '入倉數'],
                                  aggfunc=[np.sum],
                                  fill_value='')
    data_now.reset_index(inplace=True)
    data_now.columns = [''.join(col).strip().replace('sum', '') for col in
                        data_now.columns.values]

    data_now['包裝積壓'] = data_now['QC數'] - data_now['入倉數']
    data_now = data_now[data_now['包裝積壓'] > 0]
    data_now = data_now[
        ['工廠', 'STYLE', 'BUY', '訂單數', 'QC數', '入倉數', '包裝積壓', ]]
    data_now = data_now.fillna('')
    data = data_now.to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })  # OK 9/25 0:35


def analysisFMS_Rpt(request):  # 給出data 的url , 並傳入一些參數，可以再加入FORM,不使用AJAX
    dataurl = reverse('pkiapp:json_analysisFMS',
                      kwargs={'halfyear': '2024-1nd', 'fieldlist': 'default'})
    if request.method == "POST":
        form = Gen_halfyear_Form(request.POST)
        if form.is_valid():
            dataurl = reverse('pkiapp:json_analysisFMS',
                              kwargs={'halfyear': form.cleaned_data["halfyear_choice"], 'fieldlist': 'default'})
    else:
        form = Gen_halfyear_Form()
    context = {'form': form, 'dataurl': dataurl, }
    return render(request, 'prdformNtablemulti.html', context)


# def analysis_Rpt(request):  # 給出data 的url , 並傳入一些參數，可以再加入FORM,不使用AJAX
#     halfyear = '2024-1st'
#     # if request.method == "POST":
#     #     form = Gen_halfyear_Form(request.POST)
#     #     if form.is_valid():
#     #         halfyear = form.cleaned_data["halfyear_choice"]
#     # else:
#     #     form = Gen_halfyear_Form()
#
#     # if request.method == "POST":
#     #     if request.POST.get("OK"):
#     #         print('abc')
#     #     # elif request.POST.get("inlineRadio1"):
#     #     #     txt = response.POST.get("new")
#
#     # urlencode(params)
#
#     halfyear = Basedata.objects.filter(myname='HALFYEAR', used_bool=True).order_by('-mydesc').values_list(
#         'mydesc', 'mydesc')
#
#     fielddict = {
#         '客戶': 'CUSTOMER',
#         '系列': 'series_text',
#         '工廠': 'fty_text',
#         '生產線': 'group_text',
#     }
#     jsonlist = {'大貨轉款': 'json_qcocount',
#                 '銷樣款數': 'json_smsqcocount',
#                 '訂單分析': 'json_fobprice',
#                 '續航分析': 'json_endurance',
#                 '款式分析': 'json_analycus',
#                 '系列分析': 'json_analyser',
#                 }
#     context = {'halfyear': halfyear, 'jsonlist': jsonlist,'fielddict':fielddict}
#     # return render(request, 'prdformAnalytable.html', context)
#     return render(request, 'prdformAnalytable.html', context)


class analysisView(TemplateView):
    template_name = "prdformAnalytable.html"

    # 前端顯示的報表名稱 → json_analysis 可呼叫的報表函式名稱（需與 views_json.json_analysis 白名單一致）
    JSON_REPORTS = {
        '大貨轉款': 'json_qcocount',
        '銷樣款數': 'json_smsqcocount',
        '產出分析': 'json_analyoutput',
    }

    def get(self, request, *args, **kwargs):
        halfyear = Basedata.objects.filter(
            myname='HALFYEAR', used_bool=True
        ).order_by('-mydesc').values_list('mydesc', 'mydesc')

        context = {
            'halfyear': halfyear,
            'jsonlist': self.JSON_REPORTS,
            'fielddict': ANALYSIS_DIMENSIONS,  # 與後端共用同一份維度定義
        }
        return self.render_to_response(context)


class inventoryForecastView(TemplateView):
    """庫存預計頁面（資料由 views_json.json_inventory 提供）"""
    template_name = "prdinventory.html"

    def get(self, request, *args, **kwargs):
        halfyear = Basedata.objects.filter(
            myname='HALFYEAR', used_bool=True
        ).order_by('-mydesc').values_list('mydesc', 'mydesc')
        factory_rows = list(
            Factory.objects.filter(used_bool=True, belong_text__icontains='PKI').order_by('name')
            .values_list('name', 'belong_text')
        )
        factory_choices = []
        big_factories = sorted({belong for _, belong in factory_rows if belong})
        for big_factory in big_factories:
            factory_choices.append(('G:' + big_factory, big_factory + '（大工廠）'))
        for factory_name, _ in factory_rows:
            factory_choices.append(('F:' + factory_name, factory_name))
        return self.render_to_response({
            'halfyear': halfyear,
            'factory_choices': factory_choices,
        })


class orderAnalysisView(TemplateView):
    """訂單分析頁面（資料由 views_json.json_orderanalysis 提供）"""
    template_name = "prdorderanalysis.html"


# def analysisQCO_Rpt(request):  # 給出data 的url , 並傳入一些參數，可以再加入FORM,不使用AJAX
#     dataurl = reverse('pkiapp:json_qcocount',
#                       kwargs={'halfyear': '2024-1nd'})
#     if request.method == "POST":
#         form = Gen_halfyear_Form(request.POST)
#         if form.is_valid():
#             dataurl = reverse('pkiapp:json_qcocount',
#                               kwargs={'halfyear': form.cleaned_data["halfyear_choice"],})
#     else:
#         form = Gen_halfyear_Form()
#     context = {'form': form, 'dataurl': dataurl, }
#     return render(request, 'prdformNtable.html', context)

# def analysissmsQCO_Rpt(request):  # 給出data 的url , 並傳入一些參數，可以再加入FORM,不使用AJAX
#     dataurl = reverse('pkiapp:json_smsqcocount',
#                       kwargs={'halfyear': '2024-1nd'})
#     if request.method == "POST":
#         form = Gen_halfyear_Form(request.POST)
#         if form.is_valid():
#             dataurl = reverse('pkiapp:json_smsqcocount',
#                               kwargs={'halfyear': form.cleaned_data["halfyear_choice"],})
#     else:
#         form = Gen_halfyear_Form()
#     context = {'form': form, 'dataurl': dataurl, }
#     return render(request, 'prdformNtable.html', context)


def poprogware(request, fac, showtotal):  # 給出data 的url , 並傳入一些參數，可以再加入FORM,不使用AJAX
    dataurl = reverse('pkiapp:get_poprogware_df',
                      kwargs={'fac': 'ALL', 'showtotal': 'false'})
    if request.method == "POST":
        form = Gen_fac_Form(request.POST)
        if form.is_valid():
            dataurl = reverse('pkiapp:get_poprogware_df',
                              kwargs={'fac': form.cleaned_data["fac_choice"], 'showtotal': showtotal})

    else:
        form = Gen_fac_Form()
    context = {'form': form, 'dataurl': dataurl, }
    return render(request, 'prdformNtable.html', context)


def get_schNcrd_df(request, fac):  # '排程和貨期
    now = datetime.now().date() + relativedelta(months=1)
    nextmon = '{:%Y%m}'.format(now)

    # print(nextmon, 'hahahahahaha')
    df_plan1 = pd.DataFrame.from_records(Plan_erp.objects.filter(planmon_text=nextmon).values())
    df_plan1['style_text'] = df_plan1['style_text'].apply(lambda s: style2cstyle(s))
    df_plan1.rename(columns={'planqty_int': 'qty_int', 'plancrd_date': 'pocrd_date', 'ftytext_text': 'fty_text',
                             'planmon_text': 'pmon_str', 'amt_dec': 'fobamt_float', }, inplace=True)
    df_plan1['sch'] = 'ERP'

    df_plan2 = pd.DataFrame.from_records(Fcs_Dialy.objects.values())
    df_plan2['sch'] = 'EXL'

    data_now = pd.concat([df_plan1[['sch',
                                    'group_text', 'customer_text', 'style_text', 'buy_text', 'qty_int', 'pocrd_date',
                                    'fty_text', 'pmon_str', 'fobamt_float', ]],
                          df_plan2[['sch',
                                    'group_text', 'customer_text', 'style_text', 'buy_text', 'qty_int', 'pocrd_date',
                                    'fty_text', 'pmon_str', 'fobamt_float', ]]], join='outer', axis=0)

    # if fac == 'ALL':
    #     fac = FAC_ALL
    #     data_now['fty_text'] = 'ALL'
    # if type(fac).__name__ == 'str':
    #     fac = list(fac.split(','))
    #     data_now = data_now[data_now['fty_text'].isin(fac)]
    faclist = get_faclist(fac)
    data_now = data_now[data_now['fty_text'].isin(faclist)]
    data_now['CRDMON'] = data_now['pocrd_date'].apply(lambda s: '{:%Y%m}'.format(s))
    data_now['fobamt_float'].astype('int64')
    data_now = pd.pivot_table(data_now,
                              index=['sch', 'fty_text', 'pmon_str', ], columns=['CRDMON'], values=['fobamt_float', ],
                              aggfunc=[np.sum], margins=True,
                              fill_value=0)

    data_now.reset_index(inplace=True)
    data_now.columns = [''.join(col).strip().replace('sum', '').replace('fobamt_float', '#') for col in
                        data_now.columns.values]

    data_now = build_formatters(data_now)
    data = data_now.to_dict('records')

    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })  # OK 9/25 0:35


def schNcrd(request, fac):  # 排程和貨期

    dataurl = reverse('pkiapp:get_schNcrd_df',
                      kwargs={'fac': 'ALL'})
    if request.method == "POST":
        form = Gen_fac_Form(request.POST)
        if form.is_valid():
            dataurl = reverse('pkiapp:get_schNcrd_df',
                              kwargs={'fac': form.cleaned_data["fac_choice"]})

    else:
        form = Gen_fac_Form()
    context = {'form': form, 'dataurl': dataurl, }
    return render(request, 'prdformNtable.html', context)


def get_poprog_cal_df(fac, lt, searchfield):  # 沒有再用了

    faclist = fac.split(',')
    data_now = []
    mytotal = pd.DataFrame(columns=['None'])
    data_now = pd.DataFrame.from_records(PO_prog_cal.objects.filter(section_text='E1M',crd_date__gte=datetime.today(),
                                                                    crd_date__lt=datetime.today() + timedelta(
                                                                        lt)).values())

    if len(data_now) > 0:
        data_now = dict_diangoChange(data_now, 'po_prog_cal', False)
        df_fty = pd.DataFrame.from_records(Style_fty.objects.all().values())
        df_fty = dict_diangoChange(df_fty, 'Style_fty', False)
        data_now['STYLE'] = data_now['STYLE'].apply(lambda s: style2cstyle(s))
        data_now = pd.merge(data_now, df_fty[['季別', 'STYLE', '工廠']], how='left', left_on=['季別', 'STYLE'],
                            right_on=['季別', 'STYLE'])

        data_now['工廠'].fillna('TBA', inplace=True)  #
        data_now = data_now[data_now['工廠'].isin(faclist)]

        if searchfield == 'QC數':
            data_now = pd.pivot_table(data_now[data_now['分配完成1'] == 'NG'],
                                      index=['客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組', '國別', 'CPO', '最新交期',
                                             '工廠'], values=['加裁數', '欠數1'],
                                      aggfunc=[np.sum],
                                      fill_value='')
            data_now.rename(columns={'欠數1': '欠數'}, inplace=True)
        elif searchfield == '排程數':
            data_now = pd.pivot_table(data_now[data_now['分配完成2'] == 'NG'],
                                      index=['客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組', '國別', 'CPO', '最新交期',
                                             '工廠'], values=['加裁數', '欠數2'],
                                      aggfunc=[np.sum],
                                      fill_value='')
            data_now.rename(columns={'欠數2': '欠數'}, inplace=True)

        data_now.sort_values(by=['最新交期', 'STYLE'], inplace=True)
        data_now.reset_index(inplace=True)
        data_now.columns = [''.join(col).strip().replace('sum', '') for col in
                            data_now.columns.values]
        data_now['出貨方式'] = ''
        data_now['訂單數'] = data_now['加裁數']
        data_now = data_now[
            ['客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組', '國別', 'CPO', '最新交期', '出貨方式', '工廠', '訂單數',
             '加裁數',
             '欠數']]

    return data_now


# def GenRpt_warepham(request, fac, lt, searchfield):  # 成品库存
#     # QC欠數只列出有欠數的PO，完整的PO沒有列出，將訂單表和欠數表結合
#     df_poerp = pd.DataFrame.from_records(PO_erp.objects.filter(pocrd_date__gte=datetime.today()).values())
#     df_poerp['style_text'] = df_poerp['style_text'].apply(lambda s: style2cstyle(s))
#     df_poerp = dict_diangoChange(df_poerp, 'PO_erp', False)
#     df_poerp = df_poerp[df_poerp['出貨方式'] != 'SB']
#     df_poerp.fillna('', inplace=True)
#
#     df_stylefty = pd.DataFrame.from_records(
#         Style_fty.objects.all().values('season_text', 'style_text', 'factoryname_text'))
#     df_stylefty.rename(columns={'season_text': '季別', 'style_text': 'STYLE', 'factoryname_text': '工廠'}, inplace=True)
#     df_poerp = pd.merge(df_poerp, df_stylefty[['季別', 'STYLE', '工廠']], how='left', on=['季別', 'STYLE'])
#
#     # ['客戶', '季別', 'BUY', 'STYLE', '最新交期', 'MPO', '國別', 'CPO', '訂單數', '加裁數', '客戶P.O.', 'PO ITEM']]
#     df_poerp = pd.pivot_table(df_poerp,
#                               index=['客戶', '季別', 'BUY', 'STYLE', '最新交期', 'MPO', '國別', 'CPO', '色組', '客戶P.O.', '工廠'
#                                      ], values=['訂單數', '加裁數', ], aggfunc=[np.sum], fill_value=0)
#     df_poerp.reset_index(inplace=True)
#     df_poerp.columns = [''.join(col).strip().replace('sum', '') for col in df_poerp.columns.values]
#
#     # 要避開外發的訂單
#     print('ERP PO ')
#     data_now = get_poprog_df(fac, lt, searchfield)  # 無po item
#     # 結合po & 欠數
#     data_now = pd.merge(df_poerp, data_now[['CPO', '色組', '最新交期', '國別', '欠數']], left_on=['CPO', '色組', '最新交期', '國別', ],
#                         right_on=['CPO', '色組', '最新交期', '國別', ], how='left')
#     data_now['欠數'].fillna(0, inplace=True)
#     data_now['庫存數'] = data_now['加裁數'] - data_now['欠數']
#     data_now['貨期月'] = data_now['最新交期'].apply(lambda s: '{:%Y%m}'.format(s))
#     data_now['完成'] = data_now['欠數'].apply(lambda s: 'OK' if s == 0 else 'NG')
#
#     df_fobie = pd.DataFrame.from_records(
#         Style_FOBIE.objects.all().values('season_text', 'style_text', 'fob_float'))
#     df_fobie = df_fobie.rename(columns={'season_text': '季別', 'style_text': 'STYLE', 'fob_float': 'FOB'})
#     data_now = pd.merge(data_now, df_fobie, how='left', on=['季別', 'STYLE'])
#     data_now['FOB'].fillna(0, inplace=True)
#     data_now['庫存金额'] = data_now['庫存數'] * data_now['FOB']
#     data_now.sort_values(by=['最新交期', 'STYLE', '國別', 'CPO', '色組'], inplace=True)
#     ext = '{:%Y%m%d%H%M%S}'.format(datetime.now())
#     title = '成品庫存'
#     myfile = settings.MEDIA_ROOT + u'\\rpt\\成品庫存_' + ext + '.xlsx'
#     writer = pd.ExcelWriter(myfile, engine='openpyxl', date_format='mm/dd')
#     data_now.to_excel(writer, sheet_name='成品庫存', index=False)
#     writer.close()
#     filepath = u'\\rpt\\成品庫存_' + ext + '.xlsx'
#     context = {'title': title, 'filepath': filepath}
#     return render(request, "prdfordownload.html", context)

def poprog2(request):  # qc, 排程進度
    context = {'form': [], 'theads': [], 'trows': [], }
    if request.method == "POST":
        form = Gen_prog_Form(request.POST)
        if form.is_valid():
            # 这样子写有时会取不到cleaned_data属性值，原因定义自定义的清洗函数对某些字段进行清洗后，该字段将会从cleaned_data属性中删除
            fac = form.cleaned_data["fac_choice"]
            # faclist = fac
            # # faclist = fac.split()
            # if fac == 'ALL':
            #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠

            faclist = get_faclist(fac)
            data = PO_prog_cal.objects.get_poprog_cal(faclist, form.cleaned_data["lt_int"],
                                                      form.cleaned_data["field_choice"], 1,'E1M')

            trows = data.to_dict('records')
            theads = data.columns.tolist()
            context = {'form': form, 'theads': theads, 'trows': trows, }
    else:
        form = Gen_prog_Form()
        context = {'form': form, 'theads': [], 'trows': [], }
    return render(request, 'po_prog2.html', context)


class planpics(TemplateView):
    template_name = "planpics.html"

    def get(self, request, *args, **kwargs):
        halfyear = Basedata.objects.filter(myname='HALFYEAR', used_bool=True).order_by('-mydesc').values_list(
            'mydesc', 'mydesc')
        facs = Factory.objects.filter(used_bool=True, belong_text='PKI').values_list('name', 'name')
        context = {'halfyear': halfyear, 'facs': facs, 'type': 0}
        context["filedlist"] = 'abc'
        return self.render_to_response(context)


@staff_member_required
def planpic(request):  # 中排程圖片  # 再加入小排
    context = {'form': [], 'theads': [], 'trows': [], }
    if request.method == "POST":
        form = Gen_yearfac_Form(request.POST)
        if form.is_valid():
            # 这样子写有时会取不到cleaned_data属性值，原因定义自定义的清洗函数对某些字段进行清洗后，该字段将会从cleaned_data属性中删除
            fac = form.cleaned_data["fac_choice"]
            # faclist = fac.split()
            # if fac == 'PKI':
            #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
            # faclist = get_faclist(fac)
            faclist = fac
            # monlist = HALF_OF_YEAR[form.cleaned_data["halfyear_choice"]]
            monlist = get_month_list_from_halfyear_tag(form.cleaned_data["halfyear_choice"])
            dataplan = Plan_erp.objects.get_Dialy_FACPIC2(monlist, faclist)
            data = Fcs_Dialy.objects.get_Fcs_Dialy_FACPIC2(monlist, faclist)

            if len(dataplan) > 0:
                data = pd.merge(dataplan, data, on=['廠', '班組'])

            trows = data.to_dict('records')
            theads = data.columns.tolist()
            context = {'form': form, 'theads': theads, 'trows': trows, }
    else:
        form = Gen_yearfac_Form()
        context = {'form': form, 'theads': [], 'trows': [], }

    return render(request, 'planpic.html', context)


@staff_member_required
def historypic(request):  # 曆史圖片  # 再加入小排
    context = {'form': [], 'theads': [], 'trows': [], }
    if request.method == "POST":
        form = Gen_yearfac_Form(request.POST)
        if form.is_valid():
            # 这样子写有时会取不到cleaned_data属性值，原因定义自定义的清洗函数对某些字段进行清洗后，该字段将会从cleaned_data属性中删除
            fac = form.cleaned_data["fac_choice"]
            # faclist = fac.split()
            # if fac == 'PKI':
            #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
            faclist = get_faclist(fac)
            # monlist = HALF_OF_YEAR[form.cleaned_data["halfyear_choice"]]
            monlist = get_month_list_from_halfyear_tag(form.cleaned_data["halfyear_choice"])
            data = DialyFob.objects.get_history_dailyPIC(monlist, faclist)

            # if len(dataplan) > 0:
            #     data = pd.merge(dataplan, data, on=['廠', '班組'])

            trows = data.to_dict('records')
            theads = data.columns.tolist()
            context = {'form': form, 'theads': theads, 'trows': trows, }
    else:
        form = Gen_yearfac_Form()
        context = {'form': form, 'theads': [], 'trows': [], }

    return render(request, 'historypic.html', context)


def get_onstyle_fromsim(simstyle='33RG'):
    styleno = Style_fty.objects.filter(Similar_text=simstyle).values_list('style_text', flat=True)
    if len(styleno) > 0:
        name = styleno[0]
    else:
        name = ''
    # print('Style_pic',filename)
    return name


@staff_member_required
def polistpic(request):  # 訂單貨期圖片
    if request.method == "POST":
        form = Gen_yearfac_Form(request.POST)
        if form.is_valid():
            # 这样子写有时会取不到cleaned_data属性值，原因定义自定义的清洗函数对某些字段进行清洗后，该字段将会从cleaned_data属性中删除
            fac = form.cleaned_data["fac_choice"]
            # faclist = fac.split()
            # faclist=''.join(fac)
            # if fac == 'PKI':
            #     faclist = FAC_ALL  # MODEL 首次查詢要用所有廠
            faclist = get_faclist(fac)
            # monlist = HALF_OF_YEAR[form.cleaned_data["halfyear_choice"]]
            monlist = get_month_list_from_halfyear_tag(form.cleaned_data["halfyear_choice"])
            print('polistpic', monlist, faclist)
            # data = Polist.objects.get_Fcs_POLISTPIC2(monlist, faclist)

            base_qs = Polist.objects.filter(poqty_int__gt=0, crdmon_text__gte=monlist[0], crdmon_text__lte=monlist[1],
                                            planfty_text__in=faclist).extra(
                select={'photo': 'pki_style_fty.photo',
                        'series_text': 'pki_style_fty.series_text',
                        'Similar_text': 'pki_style_fty.Similar_text', },
                tables=['pki_style_fty'],
                where=['pki_polist.sea_text=pki_style_fty.season_text',
                       'pki_polist.style_text=pki_style_fty.style_text']
            ).values('sea_text', 'style_text',
                     'planfty_text',
                     'photo',
                     # 'factoryname_text',
                     'Similar_text',
                     ).annotate(
                QTY=Sum("poqty_int"))

            # Get column names from queryset.
            # header = list(base_qs.values().first().keys())
            # Get rows from queryset
            # rows = list(base_qs.values())
            df = pd.DataFrame.from_records(base_qs.values())
            df.rename(
                columns={'customer_text': '客戶', 'series_text': '系列', 'Similar_text': '同款',
                         'styletype_text': '订单类型',
                         'planfty_text': '工廠', 'poqty_int': '订单数量',
                         'crdmon_text': 'CRD MON', },
                inplace=True)
            # 這裏不能加PHOTO
            df = pd.pivot_table(df, index=['客戶', '同款', '系列', '订单类型', '工廠', ], columns=['CRD MON'],
                                values=['订单数量'],
                                aggfunc={'订单数量': np.sum}, fill_value=0, margins=True)
            df.reset_index(drop=False, inplace=True)
            df.columns = [''.join(col).strip().replace('订单数量', '') for col in
                          df.columns.values]
            df['STYLE'] = df['同款'].apply(lambda s: get_onstyle_fromsim(s))
            df_STYLE = df.STYLE
            df = df.drop('STYLE', axis=1)
            df.insert(0, 'STYLE', df_STYLE)

            context = {'form': form, "df": df}  # , 'header': header, 'rows': rows}
    else:
        form = Gen_yearfac_Form()
        context = {'form': form, "df": []}

    return render(request, 'polistpic.html', context)


@staff_member_required
def polist_1pic(request):  # 訂單貨期圖片
    if request.method == "POST":
        form = Gen_polistpic_Form(request.POST)
        if form.is_valid():
            # 这样子写有时会取不到cleaned_data属性值，原因定义自定义的清洗函数对某些字段进行清洗后，该字段将会从cleaned_data属性中删除
            fac = form.cleaned_data["fac_choice"]
            faclist = get_faclist(fac)

            crdmonstart = form.cleaned_data["crdmonstart"]
            crdmonend = form.cleaned_data["crdmonend"]
            buydatestart = form.cleaned_data["buydatestart"]
            buydateend = form.cleaned_data["buydateend"]
            season = form.cleaned_data["season"]
            customer = form.cleaned_data["customer"]
            serial = form.cleaned_data["serial"]
            bulkonly = form.cleaned_data["bulkonly"]


            base_qs = Polist.objects.filter(Q(poqty_int__gt=0), Q(crdmon_text__gte=crdmonstart),
                                            Q(crdmon_text__lte=crdmonend),
                                            Q(buy_date__gte=buydatestart), Q(buy_date__lte=buydateend),
                                            Q(series_text__in=serial), Q(sea_text__in=season),
                                            Q(customer_text__in=customer),
                                            ~Q(buy_text__contains='S'), Q(planfty_text__in=faclist)).values('sea_text',
                                                                                                            'customer_text',
                                                                                                            'style_text',
                                                                                                            'buy_text',
                                                                                                            'planfty_text',
                                                                                                            'series_text',
                                                                                                            ).annotate(
                QTY=Sum("poqty_int"),
                AMT=Sum("amt_dec"))

            # print('polist_1pic',base_qs)

            df = Polist.objects.get_Fcs_POLISTPIC3(base_qs)
            # 2025.1.8 在這裏學GROUP BY
            df1 = pd.DataFrame({'count': df.groupby(['planfty_text', 'series_text']).size()}).reset_index()


            # 以下得出每個系列最多的同款，以確定要開多大的相片
            idx = df1.groupby('series_text')['count'].idxmax()  # 取INDEX
            # seriesdict= df1.loc[idx, ['series_text', 'count']].set_index(['series_text'])['count'].to_dict()
            seriesdict = df1.loc[idx, ['series_text', 'count']].set_index(['series_text'])['count']

            df.rename(columns={'season_text': 'sea_text'}, inplace=True)
            ext = '{:%Y%m%d%H%M%S}'.format(datetime.now())
            myfilename = settings.MEDIA_ROOT + u'\\rpt\\Epolist_PIC' + ext + '.jpg'
            polist_picwall2(myfilename, df, seriesdict)
            resultfile = myfilename
            # resultfile = query_savetoexcel(myfilename, base_qs, valuelist)
            outputname = 'polist_pic.jpg'
            response = StreamingHttpResponse(readFile(resultfile))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
            context = {'form': form, }
            # response = HttpResponse('<h1>完成</h1>'+str(count))
            return response
    else:
        form = Gen_polistpic_Form()
        context = {'form': form, "df": []}

    return render(request, 'polistpic2.html', context)


def poprog_cal_list_view(request):
    """
    負責打開出貨欠數與產能推算查詢的 HTML 頁面
    並帶入工廠清單供前端下拉選單使用
    """
    print('poprog_cal_list_view triggered')

    # 1. 取得工廠清單 (您可以依據實際的 Model 或固定清單調整)
    # 這裡從 Plan_erp 撈取所有不重複的工廠名稱，並排除空值或 TBA
    # fty_qs = Plan_erp.objects.exclude(ftyname_text__in=['', 'TBA']) \
    #     .values_list('ftyname_text', flat=True) \
    #     .distinct()
    # fty_list = list(fty_qs)
    #
    # # 如果資料庫目前沒資料，給予預設值防呆
    # if not fty_list:
    fty_list = ['A', 'B', 'C', 'PKI']

    # 2. 將工廠清單打包傳給前端樣板
    context = {
        'fty_list': fty_list
    }

    # 3. 渲染頁面 (請確保路徑符合您 app 的 template 配置)
    return render(request, 'poprog_cal_list.html', context)


# def poprog_cal(request, fac, lt, searchfield):
#     data_now = get_poprog_cal_df(fac, lt, searchfield)
#     temp = data_now.copy()

# if len(temp) > 0:
#     mytotal = pd.pivot_table(temp, index=['最新交期'], columns=['工廠'], values=['欠數'],
#                              aggfunc=[np.sum],
#                              fill_value=0, margins=True)
#     mytotal.reset_index(inplace=True)
#     mytotal.columns = [''.join(col).strip().replace('sum', '').replace('欠欠', '') for col in
#                        mytotal.columns.values]
#
#     mytotalrows = mytotal.to_dict('records')
#     mytotalheads = mytotal.columns.tolist()
#
#     trows = data_now.to_dict('records')
#     theads = data_now.columns.tolist()
#     context = {'lt': lt, 'mytotalrows': mytotalrows, 'mytotalheads': mytotalheads, 'theads': theads, 'trows': trows,
#                'searchfield': searchfield}
# else:
#     context = {'lt': lt, 'mytotalrows': [], 'mytotalheads': [], 'theads': [], 'trows': [],
#                'searchfield': searchfield}
#
# return render(request, "po_prog.html", context)


# def get_poprog_fcs_df(request, fac, lt):  # 計算交期， 還有在用，改
#     # 中排沒有色組
#
#     faclist = fac.split(',')
#     data_now = []
#     # 訂單：由ERP & POLIST( FCS) 組成， 實際單先碰MPO，不考慮色組和國家，按貨期分配，貨期已過的訂單不需考慮，從中取season
#     # 進度：由排程目標和FCS 目標組成
#     # 首先進行合並
#     # 需要的欄位
#     # '客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組', '國別', 'CPO', '最新交期', '出貨方式',
#     seasonlist = PO_erp.objects.get_season()
#     df_poerp = pd.DataFrame.from_records(PO_erp.objects.filter(season_text__in=seasonlist).values())
#     df_poerp = dict_diangoChange(df_poerp, 'PO_erp', False)
#     df_poerp['訂單類型'] = '實際單'
#     df_poerp = df_poerp[df_poerp['出貨方式'] != 'SB']
#     df_poerp = df_poerp[
#         ['訂單類型', '客戶', '季別', 'BUY', 'STYLE', '最新交期', 'MPO', '色組', '國別', 'CPO', '訂單數', '加裁數', '客戶P.O.', 'PO ITEM']]
#     # 要避開外發的訂單
#     print('ERP PO ')
#     mpolist = df_poerp['MPO'].unique()
#
#     # 取POlist的FCS
#     df_pofcs = pd.DataFrame.from_records(Polist.objects.filter(bulk_text='FCS').values())
#     df_pofcs = dict_diangoChange(df_pofcs, 'Polist', False)
#     df_pofcs = df_pofcs[['客戶', '季別', 'BUY', 'STYLE', '订单数量', '客戶交期']]
#     df_pofcs = df_pofcs.rename(columns={'订单数量': '加裁數', '客戶交期': '最新交期'})
#     df_pofcs['订单数'] = df_pofcs['加裁數']
#     df_pofcs['訂單類型'] = 'FCS'
#     # 這裏只有本廠的訂單
#     print('FCS')
#
#     # 合並實際單和FCS
#     # df_po = pd.concat([df_poerp.groupby(['訂單類型','客戶', '季別', 'BUY', 'STYLE', 'MPO','CPO', '色組', '國別',  '最新交期', '客戶P.O.', 'PO ITEM'], as_index=False)['訂單數','加裁數'].sum(),
#     #                    df_pofcs.groupby(['訂單類型','客戶', '季別', 'BUY', 'STYLE', '最新交期'], as_index=False)['订单数',
#     #                        '加裁數'].sum()], axis=0, join='outer', ignore_index=True).sort_values(
#     #     ['STYLE', '最新交期'])
#     # 只列出實際單
#     df_po = \
#         df_poerp.groupby(['訂單類型', '客戶', '季別', 'BUY', 'STYLE', 'MPO', 'CPO', '色組', '國別', '最新交期', '客戶P.O.', 'PO ITEM'],
#                          as_index=False)['訂單數', '加裁數'].sum().sort_values(['STYLE', 'BUY', '色組', 'MPO', '最新交期', ])
#
#     print('PO&FCS')
#     # 取中排程的目標數， 沒有MPO, 色組，要加上
#     df_fcs_dialy = pd.DataFrame.from_records(Fcs_Dialy.objects.all().values())
#     df_fcs_dialy = dict_diangoChange(df_fcs_dialy, 'Fcs_Dialy', False)
#     df_fcs_dialy = df_fcs_dialy[['班組', '款號', '目標日期', '目標數']]
#     df_fcs_dialy['MPO'] = 'TBA'
#     df_fcs_dialy['色組'] = 'TBA'
#     df_fcs_dialy = df_fcs_dialy.rename(columns={'款號': 'STYLE', '班組': '組別', '目標數': '目標數量'})
#     df_fcs_dialy['排程類型'] = '2中排'
#     firstday = df_fcs_dialy['目標日期'].min()
#     print('中排 ')
#
#     # 取已排的目標數
#     df_planerp = pd.DataFrame.from_records(
#         Plan_erp.objects.filter(mpo_text__in=mpolist, plandate_date__lt=firstday).values())
#     df_planerp = dict_diangoChange(df_planerp, 'Plan_erp', False)
#     df_planerp = df_planerp[['組別', 'STYLE', 'MPO', '色組', '目標日期', '目標數量']]
#     df_planerp['排程類型'] = '1小排'
#     print('日目標')
#
#     # 合並兩個目標數
#     # df_plan = pd.concat([df_planerp.groupby(['排程類型','STYLE','目標日期'], as_index=False)['目標數量'].sum(),
#     #                    df_fcs_dialy.groupby(['排程類型','STYLE', '目標日期'], as_index=False)[
#     #                        '目標數量'].sum()], axis=0, join='outer', ignore_index=True).sort_values(
#     #     ['STYLE','目標日期'])
#     df_plan = pd.concat([df_planerp.groupby(['排程類型', 'STYLE', '目標日期'], as_index=False)['目標數量'].sum(),
#                          df_fcs_dialy.groupby(['排程類型', 'STYLE', '目標日期'], as_index=False)[
#                              '目標數量'].sum()], axis=0, join='outer', ignore_index=True).sort_values(
#         ['STYLE', '目標日期'])
#     # writer = pd.ExcelWriter('D:\\日進度.xlsx', engine='openpyxl')
#     # df_plan.to_excel(writer, sheet_name='df_plan', index=True)
#     # writer.close()
#     print('合并计划目标')
#     # 取結果
#
#     data_now = showprogfcs(df_po, df_plan)
#
#     df_stylefty = pd.DataFrame.from_records(
#         Style_fty.objects.all().values('season_text', 'style_text', 'factoryname_text'))
#     df_stylefty.rename(columns={'season_text': '季別', 'style_text': 'STYLE', 'factoryname_text': '工廠'}, inplace=True)
#     data_now = pd.merge(data_now, df_stylefty[['季別', 'STYLE', '工廠']], how='left', on=['季別', 'STYLE'])
#
#     # writer = pd.ExcelWriter('D:\\進度.xlsx', engine='openpyxl')
#     # data_now.to_excel(writer, sheet_name='df_plan', index=True)
#     # writer.close()
#
#     data_now = data_now[(pd.to_datetime(data_now['最新交期']) > datetime.today()) & (data_now['訂單類型'] == '實際單') & (
#         data_now['工廠'].isin(faclist))]
#     data_now['最新交期'] = data_now['最新交期'].apply(lambda s: '' if pd.isnull(s) else '{:%y/%m/%d}'.format(s))
#     data_now['目標日期'] = data_now['目標日期'].apply(lambda s: '' if pd.isnull(s) else '{:%y/%m/%d}'.format(s))
#     data_now['DELAY'] = (data_now['目標日期'] > data_now['最新交期']) | pd.isnull(data_now['目標日期'])
#
#     data_now.fillna('', inplace=True)
#     # data_now['目標日期'] = data_now['目標日期'].dt.strftime('%Y/%m/%d')
#
#     data = data_now.to_dict('records')
#     return JsonResponse(data, safe=False,
#                         json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })  # OK 9/25 0:35


# def poprogfcs(request, fac, lt):  #中排程進度
#     myjson_url = reverse('pkiapp:get_poprog_fcs_df', kwargs={'fac': fac, 'lt': 30, })
#     context = {'dataurl': myjson_url}
#     return render(request, "po_progfcs.html", context)


def get_poprog_pki_df(request):  # 計算交期， 還有在用，改
    def join_unique(series):
        """去除空值、重复值后，以逗号合并。"""
        values = (
            series.dropna()
            .astype(str)
            .str.strip()
        )
        values = values[values != ''].drop_duplicates()
        return ','.join(values)

    # 國別,最新交期
    df_prog_cal = pd.DataFrame.from_records(
        PO_prog_cal.objects.filter(cus_text='NIK', ftyname_text__in=['A', 'B', 'C', 'PKI']).values())
    df_prog_cal = dict_diangoChange(df_prog_cal, 'po_prog_cal', False)

    # 取已排的目標數
    # 已排目标数：同一个 MPO / 色組 的最早、最晚目标日期
    df_planerp = pd.DataFrame.from_records(Plan_erp.objects.values())
    df_planerp = dict_diangoChange(df_planerp, 'Plan_erp', False)

    # 異動貨期
    df_planerp = (
        df_planerp
        .groupby(['MPO', '異動貨期'], as_index=False)
        .agg(
            上線=('目標日期', 'min'),
            下線=('目標日期', 'max'),
            組別=('組別', join_unique),
        )
    )

    df_Fcs_Dialy = pd.DataFrame.from_records(Fcs_Dialy.objects.values())
    df_Fcs_Dialy = dict_diangoChange(df_Fcs_Dialy, 'Fcs_Dialy', False)

    # 最新交期
    df_Fcs_Dialy = (
        df_Fcs_Dialy
        .groupby(['MPO', '最新交期'], as_index=False)
        .agg(
            预上線=('目標日期', 'min'),
            预下線=('目標日期', 'max'),
            班組=('班組', join_unique),
        )
    )

    data_now = pd.merge(df_prog_cal, df_planerp, left_on=['MPO', '最新交期'], right_on=['MPO', '異動貨期'], how='left')
    data_now = pd.merge(data_now, df_Fcs_Dialy, on=['MPO', '最新交期'], how='left')

    data_now = data_now.fillna('')
    # data_now['目標日期'] = data_now['目標日期'].dt.strftime('%Y/%m/%d')
    data = data_now[data_now['PO ITEM'] != '0'].to_dict('records')
    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })  # OK 9/25 0:35
    # return data_now


@staff_member_required
def poprogpki(request):
    myjson_url = reverse('pkiapp:get_poprog_pki_df', kwargs={})
    context = {'dataurl': myjson_url}
    return render(request, "po_progpki.html", context)


@staff_member_required
def dailypic(request):
    # 当除数为零时，结果有NONE, 先取得近10天
    lastday = DialyFob.objects.get_lastday()

    data_raw = DialyFob.objects.filter(hour_int__gt=0, prod_date__gte=lastday, ).values('group_text',
                                                                                        'prod_date').annotate(
        STY=Max("style_text"))
    context = {'data': data_raw}
    return render(request, "dailypic.html", context)


def Style_pic(styleno='33RG'):
    picname = Style_fty.objects.filter(style_text=styleno).values_list('photo', flat=True)

    if len(picname) > 0:
        filename = picname[0]
    else:
        filename = ''
    return filename


# def get_next_style(sim, fac, group):
#     future_plan = Plan_erp.objects.filter(
#         plandate_date__gt=datetime.today(),
#     ).exclude(
#         mpo_text__endswith='S'
#     ).values(
#         'Similar_text',
#         'ftyname_text',
#         'group_text',
#         'ftystyle_text',
#         'plandate_date'
#     ).order_by('plandate_date')
#
#     next_style_dict = {}
#     for row in future_plan:
#         key = (
#             row['Similar_text'],
#             row['ftyname_text'],
#             row['group_text']
#         )
#         if key not in next_style_dict:
#             next_style_dict[key] = (
#                 row['ftystyle_text'],
#                 row['plandate_date']
#             )
#     return next_style_dict.get(
#         (sim, fac, group),
#         ('', datetime.today().date())
#     )


def NEXT_Style(curstyle='33RG', group='A01', fac='A'):
    # condition = (df['value'] > 10) & (df['status'] == 'active')
    # latest_index = df[condition].index.max()
    # result = df.loc[latest_index]

    # condition = {'style_text__': curstyle,'group_text}
    nextstyle = ''
    lastrow = Plan_erp.objects.filter(Q(plandate_date__gt=datetime.today()), ~Q(Similar_text=curstyle),
                                      Q(ftyname_text=fac), Q(group_text=group), ~Q(mpo_text__endswith='S')).order_by(
        'plandate_date').first()
    if lastrow:
        nextstyle = lastrow.ftystyle_text
        nextstart = lastrow.plandate_date
        # print(group, curstyle, nextstyle, nextstart)
        picname = Style_fty.objects.filter(style_text=nextstyle).values_list('photo', flat=True)
        if len(picname) > 0:
            nextfilename = picname[0]
        else:
            nextfilename = ''
    # print('Style_pic',filename)
    if nextstyle == '':
        nextfilename = ''
        nextstart = datetime.today().date() + timedelta(days=0)

    return nextfilename, nextstart, nextstyle


def cmt_heatmap(request, fac='ALL'):
    today = datetime.today()
    dataurl = reverse('pkiapp:jsonlearningcurve',
                      kwargs={'mon1': last_mon(today), 'mon2': this_mon(today), 'fac': fac, 'onlylast': True, 'lt': 20})
    factory_list = [
        # ('ALL', 'TOAN XUONG'),
        ('PKI', 'CAC XUONG'),
        ('A', 'XUONG A'),
        ('B', 'XUONG B'),
        ('C', 'XUONG C'),
        # ('LNN_A', 'XUONG LA'),
    ]
    context = {'dataurl': dataurl, 'factory_list': factory_list, }
    return render(request, 'dailycmtheatmap.html', context)


def dailycmt(request, fac, lt):
    print(fac, lt, '**********************************************************************')  # 會印出 A 10
    lastday = DialyFob.objects.get_lastday() + timedelta(days=-lt)
    base_queryset = DialyFob.objects.filter(
        hour_int__gt=0,
        prod_date__gte=lastday
    )
    common_annotate = {
        'FOB': Sum("fob_float"),
        'CMT': Sum("cmt_float"),
        'QTY': Sum("qty_int"),
        'HRS': Sum("hour_int"),
        'CMT_H': Sum("cmt_float") / Sum("hour_int"),
        'WK': Avg("sewingworker_int"),
        'WKRATE': Sum(
            F('qty_int') * F('wkie_float'),
            output_field=models.FloatField()
        ) / Sum('wkhour_float')
    }
    if fac == 'PKI':
        data_raw = (base_queryset
        .filter(fty_text__in=['A', 'B', 'C'])
        .values('fty_text', 'prod_date')
        .annotate(
            **common_annotate,
            WKHRS=Value(0)
        ))
    elif fac == 'ALL':
        data_raw = (base_queryset
        .values('prod_date')
        .annotate(
            **common_annotate,
            WKHRS=Value(0)
        ))
    else:
        data_raw = (base_queryset
        .filter(fty_text=fac)
        .values('fty_text', 'group_text', 'prod_date')
        .annotate(
            **common_annotate,
            STY=Max("style_text"),
            SIM=Max("Similar_text"),
            WKHRS=Sum("wkhour_float")
        ))
    data = pd.DataFrame(data_raw)
    # print('dailycmt',data)
    if fac == 'PKI':
        data.rename(columns={'fty_text': 'group_text'}, inplace=True)
        data['fty_text'] = 'ALL'
        data['STY'] = '------'
        data['SIM'] = '------'
    elif fac == 'ALL':
        data['STY'] = '------'
        data['SIM'] = '------'
        data['group_text'] = 'ALL'
        data['fty_text'] = 'ALL'

    # data['prod_date'] = data['prod_date'].map(lambda x: datetime.strftime(x, '%y%m%d'))
    data['prod_date'] = pd.to_datetime(data['prod_date']).dt.strftime('%y%m%d')

    # 只是將數字欄位變0
    num_cols = data.select_dtypes(include=[np.number]).columns
    data[num_cols] = data[num_cols].fillna(0)
    # 处理CHART 要用到的数据

    data_chart = pd.pivot_table(data, index=['group_text'], columns=['prod_date'], values=['WKRATE'],
                                aggfunc={np.sum}, fill_value=0)

    cols = list(data_chart.columns)
    column_now = cols[-1]
    column_pre = cols[-2]
    chartlabels = [col[2] for col in cols]

    data_chart['CMT_P'] = (data_chart[column_now] - data_chart[column_pre]) / data_chart[column_pre]
    data_chart.fillna(0, inplace=True)
    data_chart.reset_index(inplace=True)
    data_chart.columns = [''.join(col).strip().replace('sum', '').replace('CMT_H', '').replace('WKRATE', '') for col in
                          data_chart.columns.values]
    data_now = data[data['prod_date'] == column_now[-1]].copy()

    style_photo_dict = dict(Style_fty.objects.values_list('style_text', 'photo'))

    plan_dict = defaultdict(list)
    future_plan = (
        Plan_erp.objects
        .filter(plandate_date__gt=datetime.today())
        .exclude(mpo_text__endswith='S')
        .values(
            'Similar_text',
            'ftyname_text',
            'group_text',
            'ftystyle_text',
            'plandate_date'
        )
        .order_by('plandate_date')
    )
    for row in future_plan:
        plan_dict[
            (
                row['ftyname_text'],
                row['group_text']
            )
        ].append(
            (
                row['Similar_text'],
                row['ftystyle_text'],
                row['plandate_date']
            )
        )

    next_data = []
    for _, row in data_now.iterrows():
        filename = style_photo_dict.get(row['STY'], '')
        nextstyle = ''
        nextstart = datetime.today().date()
        plans = plan_dict.get((row['fty_text'], row['group_text']), [])
        for plan_sim, plan_style, plan_date in plans:
            if plan_sim != row['SIM']:
                nextstyle = plan_style
                nextstart = plan_date
                break
        nextfilename = style_photo_dict.get(nextstyle, '')
        next_data.append((filename, nextfilename, nextstart, nextstyle))

    next_df = pd.DataFrame(
        next_data,
        columns=[
            'filename',
            'nextfilename',
            'nextstartdate',
            'nextstyle'
        ]
    )

    data_now = pd.concat(
        [
            data_now.reset_index(drop=True),
            next_df
        ],
        axis=1
    )
    # data_now[['filename', 'nextfilename', 'nextstartdate', 'nextstyle']] = pd.DataFrame(next_data,
    #                                                                                         index=data_now.index)
    data_now = pd.merge(data_now, data_chart, on=['group_text'], how='left')

    # 從 Layout List 取得已 Released 的 CH TT / BAL%，以 GROUP + 工廠款號配對。
    layout_values = {}
    if fac not in ('PKI', 'ALL') and not data_now.empty:
        from .views_lean import calc_layout_list_summary

        group_values = data_now['group_text'].astype(str).str.strip().unique().tolist()
        style_values = data_now['STY'].astype(str).str.strip().unique().tolist()
        released_layouts = Layout.objects.filter(
            status__iexact='Released',
            version__in=group_values,
            style_no__in=style_values,
        )

        for layout_row in released_layouts:
            summary = calc_layout_list_summary(layout_row)
            key = (str(layout_row.version).strip(), str(layout_row.style_no).strip())
            layout_values[key] = {
                'CH_TT': summary.get('chinh_takt', 0) or 0,
                'CH_PCS_HOUR': summary.get('chinh_pcs_hour', 0) or 0,
                'BAL': float(summary.get('balance_rate', 0) or 0),
                'P_VS_C': summary.get('phu_vs_chinh', 0) or 0,
            }

    data_now['CH_TT'] = data_now.apply(
        lambda row: layout_values.get(
            (str(row['group_text']).strip(), str(row['STY']).strip()), {}
        ).get('CH_TT', ''),
        axis=1
    )
    data_now['BAL'] = data_now.apply(
        lambda row: layout_values.get(
            (str(row['group_text']).strip(), str(row['STY']).strip()), {}
        ).get('BAL', ''),
        axis=1
    )
    data_now['CH_PCS_HOUR'] = data_now.apply(
        lambda row: layout_values.get(
            (str(row['group_text']).strip(), str(row['STY']).strip()), {}
        ).get('CH_PCS_HOUR', ''),
        axis=1
    )
    data_now['P_VS_C'] = data_now.apply(
        lambda row: layout_values.get(
            (str(row['group_text']).strip(), str(row['STY']).strip()), {}
        ).get('P_VS_C', ''),
        axis=1
    )
    data_now['BAL'] = data_now['BAL'].apply(
        lambda value: f'{value:.0f}%' if value != '' else ''
    )
    data_now['P_VS_C'] = data_now['P_VS_C'].apply(
        lambda value: f'{value:.1f}%' if value != '' else ''
    )

    data_now['HRS'] = data_now['WKHRS'] / data_now['WK']
    # data_now['STY'] = data_now['STY'].apply(lambda x: x[:8])

    data_now['FOB'] = data_now['FOB'].apply(lambda x: format(x, ',.0f'))
    data_now['CMT_P'] = data_now['CMT_P'].apply(lambda x: format(x, '.2%'))
    data_now['WKRATE'] = data_now['WKRATE'].apply(lambda x: format(x, '.0%'))
    data_now['WK'] = data_now['WK'].apply(lambda x: format(x, '.1f'))
    data_now['HRS'] = data_now['HRS'].apply(lambda x: format(x, ',.1f'))

    data_now.sort_values(by=['group_text', 'prod_date'], inplace=True)
    # 将数据格式化后给trows, 结果为records,是dict的集合
    trows = data_now.to_dict('records')
    theads = [u'班别', u'出勤人數/工時', u'PIC', u'趋势', u'CO/DATE', u'PIC_co', u'CH TT', u'BAL%', u'CMT', u'IE%', u'FOB/QTY', ]

    chartdata = [
        [['date', 'cmt']] +
        [[d, item[d]] for d in chartlabels]
        for item in trows
    ]
    factory_list = [
        ('A', 'XUONG A'),
        ('B', 'XUONG B'),
        ('C', 'XUONG C')
    ]

    # context = {'fac': fac, 'theads': theads, 'trows': trows, 'chartlabels': chartlabels, 'chartdata': chartdata, }

    return render(request, "dailycmt.html",
                  {'lt': lt, 'fac': fac, 'factory_list': factory_list, 'theads': theads, 'trows': trows,
                   'chartlabels': chartlabels,
                   'chartdata': chartdata, })


# def dailycmt2(request, fac, lt):
#     # 当除数为零时，结果有NONE, 先取得近10天
#     print(fac, lt, '**********************************************************************')  # 會印出 A 10
#     lastday = DialyFob.objects.get_lastday() + timedelta(days=-lt)
#
#     base_queryset = DialyFob.objects.filter(
#         hour_int__gt=0,
#         prod_date__gte=lastday
#     )
#     common_annotate = {
#         'FOB': Sum("fob_float"),
#         'CMT': Sum("cmt_float"),
#         'QTY': Sum("qty_int"),
#         'HRS': Sum("hour_int"),
#         'CMT_H': Sum("cmt_float") / Sum("hour_int"),
#         'WK': Avg("sewingworker_int"),
#         'WKRATE': Sum(
#             F('qty_int') * F('wkie_float'),
#             output_field=models.FloatField()
#         ) / Sum('wkhour_float')
#     }
#
#     if fac == 'PKI':
#         data_raw = DialyFob.objects.filter(hour_int__gt=0, prod_date__gte=lastday, fty_text__in=['A', 'B', 'C']).values(
#             'fty_text',
#             'prod_date').annotate(
#             FOB=Sum("fob_float"), CMT=Sum("cmt_float"), QTY=Sum("qty_int"),
#             HRS=Sum("hour_int"), CMT_H=Sum("cmt_float") / Sum("hour_int"),
#             WK=Avg("sewingworker_int"), WKHRS=Sum(0),
#             WKRATE=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()) / Sum('wkhour_float'))
#
#
#     elif fac == 'ALL':
#         data_raw = DialyFob.objects.filter(hour_int__gt=0, prod_date__gte=lastday, ).values('prod_date').annotate(
#             FOB=Sum("fob_float"), CMT=Sum("cmt_float"), QTY=Sum("qty_int"),
#             HRS=Sum("hour_int"), CMT_H=Sum("cmt_float") / Sum("hour_int"),
#             WK=Avg("sewingworker_int"), WKHRS=Sum(0),
#             WKRATE=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()) / Sum('wkhour_float'))
#
#     else:
#         data_raw = DialyFob.objects.filter(fty_text=fac, hour_int__gt=0, prod_date__gte=lastday, ).values('fty_text',
#                                                                                                           'group_text',
#                                                                                                           'prod_date').annotate(
#             FOB=Sum("fob_float"), CMT=Sum("cmt_float"), QTY=Sum("qty_int"),
#             HRS=Sum("hour_int"), STY=Max("style_text"), SIM=Max("Similar_text"),
#             CMT_H=Sum("cmt_float") / Sum("hour_int"),
#             WK=Avg("sewingworker_int"), WKHRS=Sum("wkhour_float"),
#             WKRATE=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()) / Sum('wkhour_float'))
#
#     data = pd.DataFrame(data_raw)
#     # print('dailycmt',data)
#     if fac == 'PKI':
#         data.rename(columns={'fty_text': 'group_text'}, inplace=True)
#         data['fty_text'] = 'ALL'
#         data['STY'] = '------'
#         data['SIM'] = '------'
#     elif fac == 'ALL':
#         data['STY'] = '------'
#         data['SIM'] = '------'
#         data['group_text'] = 'ALL'
#         data['fty_text'] = 'ALL'
#
#     data['prod_date'] = data['prod_date'].map(lambda x: datetime.strftime(x, '%y%m%d'))
#
#     data['filename'] = data['STY'].apply(lambda s: '' if s == '' else Style_pic(s))
#
#     data.fillna(0, inplace=True)
#     # 处理CHART 要用到的数据
#     data_chart = pd.pivot_table(data, index=['group_text'], columns=['prod_date'], values=['WKRATE'],
#                                 aggfunc={np.sum}, fill_value=0)
#
#     chartlabels = data_chart.columns.get_level_values(2).tolist()  # 取日期的栏位
#     column_now = data_chart.columns.values.tolist()[-1]
#     column_pre = data_chart.columns.values.tolist()[-2]
#
#     data_chart['CMT_P'] = (data_chart[column_now] - data_chart[column_pre]) / data_chart[column_pre]
#     data_chart.fillna(0, inplace=True)
#     data_chart.reset_index(inplace=True)
#     data_chart.columns = [''.join(col).strip().replace('sum', '').replace('CMT_H', '').replace('WKRATE', '') for col in
#                           data_chart.columns.values]
#     data_now = data[(data['prod_date'] == column_now[-1])]
#
#     # NEXT STYLE
#     # 應用：返回 pd.Series，指定兩個欄位
#     # 創建遮罩
#     # mask = data_now['prod_date'] == lastday
#     #
#     #
#     # data_now.loc[mask, ['nextfilename', 'nextstartdate']] = data.apply(
#     #     lambda row: pd.Series(('1', '1') if row['STY'] == '' else NEXT_Style(row['STY'], row['group_text'])),
#     #     axis=1
#     # )
#     # 改用SIMSTYLE
#
#     data_now[['nextfilename', 'nextstartdate', 'nextstyle']] = data_now.apply(
#         lambda row: pd.Series(
#             ('1', '1') if row['STY'] == '' else NEXT_Style(row['SIM'], row['group_text'], row['fty_text'])),
#         axis=1
#     )
#
#     # print(data_now)
#
#     data_now = pd.merge(data_now, data_chart, left_on=['group_text'], right_on=['group_text'], how='left')
#     data_now['HRS'] = data_now['WKHRS'] / data_now['WK']
#     # data_now['STY'] = data_now['STY'].apply(lambda x: x[:8])
#
#     data_now['FOB'] = data_now['FOB'].apply(lambda x: format(x, ',.0f'))
#     data_now['CMT_P'] = data_now['CMT_P'].apply(lambda x: format(x, '.2%'))
#     data_now['WKRATE'] = data_now['WKRATE'].apply(lambda x: format(x, '.0%'))
#     data_now['WK'] = data_now['WK'].apply(lambda x: format(x, '.1f'))
#     data_now['HRS'] = data_now['HRS'].apply(lambda x: format(x, ',.1f'))
#
#     data_now.sort_values(by=['group_text', 'prod_date'], inplace=True)
#     # 将数据格式化后给trows, 结果为records,是dict的集合
#     trows = data_now.to_dict('records')
#     # 2025.2.14 增加IE RATE
#     theads = [u'班别', u'出勤人數/工時', u'PIC', u'趋势', u'CO/DATE', u'PIC_co', u'CMT', u'IE%', u'FOB/QTY', ]
#     # 构造一个chartdata与trows同步
#     # chartdata = []
#     # for item in trows:
#     #     sublist = []
#     #     for i in chartlabels:
#     #         sublist.append(item[i])
#     #     chartdata.append(sublist)
#
#     chartdata = []
#     for item in trows:
#         sublist = [['date', 'cmt']]
#         for i in chartlabels:
#             sublist.append([i, item[i]])
#         chartdata.append(sublist)
#
#     factory_list = [
#         # ('ALL', 'TOAN XUONG'),
#         # ('PKI', 'CAC XUONG'),
#         ('A', 'XUONG A'),
#         ('B', 'XUONG B'),
#         ('C', 'XUONG C'),
#         # ('LNN_A', 'XUONG LA'),
#     ]
#
#     # context = {'fac': fac, 'theads': theads, 'trows': trows, 'chartlabels': chartlabels, 'chartdata': chartdata, }
#
#     return render(request, "dailycmt.html",
#                   {'lt': lt, 'fac': fac, 'factory_list': factory_list, 'theads': theads, 'trows': trows,
#                    'chartlabels': chartlabels,
#                    'chartdata': chartdata, })


def dailydetail(request, fac, group):  # 每日的產量,這裏的fac
    print('dailydetail', fac)
    # 当除数为零时，结果有NONE, 先取得近10天
    lastday = DialyFob.objects.get_lastday() + timedelta(days=-360)
    if fac in ['A', 'B', 'C', 'LNN_A']:
        data_raw = DialyFob.objects.filter(fty_text=fac, group_text=group, hour_int__gt=0,
                                           prod_date__gte=lastday, ).values('fty_text', 'group_text',
                                                                            'prod_date').annotate(
            FOB=Sum("fob_float"), CMT=Sum("cmt_float"), QTY=Sum("qty_int"), WK=Avg("sewingworker_int"),
            WKHRS=Sum("wkhour_float"), STY=Max("Similar_text"), CMT_H=Sum("cmt_float") / Sum("hour_int"),
            WKIE=Sum('wkie_float'),
            WKRATE=Sum(F('qty_int') * F('wkie_float') * 1, output_field=models.IntegerField()) / Sum('wkhour_float')).order_by('-prod_date')

    # lastsim = DialyFob.objects.filter(fty_text=fac, group_text=group, hour_int__gt=0,
    #                                        prod_date__gte=lastday, ).values_list("Similar_text", flat=True).first()
    data = pd.DataFrame.from_records(data_raw)


    data['FOB'] = data['FOB'].apply(lambda x: format(x, ',.0f'))
    data['CMT'] = data['CMT'].apply(lambda x: format(x, ',.0f'))
    data['CMT_H'] = data['CMT_H'].apply(lambda x: format(x, '.2f'))
    data['WKRATE'].fillna(0, inplace=True)
    data['WKRATE'] = data['WKRATE'].apply(lambda x: format(x, '.0%'))
    data['HRS'] = data['WKHRS'] / data['WK']

    # 将数据格式化后给trows, 结果为records,是dict的集合
    data.sort_values(['fty_text', 'group_text', 'prod_date'], ascending=False, inplace=True)
    trows = data.to_dict('records')
    theads = [u'日期', '款式', 'QTY', 'WKHRS', 'FOB', 'CMT', 'CMT/H', 'WKRATE']

    # 找出所有款，每款再求
    simstyles = data['STY'].unique().tolist()
    styleplan = []
    data.rename(columns={"prod_date": "DATE", "group_text": "GROUP", "STY": "STYLE", "HRS": "HOURS"}, inplace=True)
    station_summary=[]
    for s in simstyles:
        if len(s) > 2:
            df = data[data['STYLE'] == s].copy()
            # df.rename(columns={"prod_date": "DATE", "group_text": "GROUP", "STY": "STYLE", "HRS": "HOURS"},
            #           inplace=True)
            # STYLE, GROUP, DATE, QTY, HOURS
            # df = data[data['STYLE'] == lastsim].copy()
            df["IntervalSec"] = df["QTY"] / df["HOURS"]
            result = analyze_interval_density(df["IntervalSec"],min_bin_width=5)
            print(s,result)
            cycle_time = result.get("CycleTime")
            result["h8"] = round(cycle_time * 8, 0) if cycle_time is not None else None
            result["ot"] = round(cycle_time * 9.5, 0) if cycle_time is not None else None
            result["Station"]=s
            station_summary.append(result)

            # A, B, C = eva_ABC(df, 5)
            # row = [s, A, B, C, C * 8, C * 9.5]
            # styleplan.append(row)






    # dfstyle = pd.DataFrame(styleplan, columns=['STYLE', 'PLAN', 'AVG', 'PRO', 'QTY', 'OT_QTY'])
    # plan_to_front = dfstyle.to_dict(orient='records')
    # return render(request, "dailydetail.html",
    #               {'analyze':station_summary,'plan': plan_to_front, 'fac': fac, 'theads': theads, 'trows': trows, })

    return render(request, "dailydetail.html",
                  {'analyze':station_summary,'fac': fac, 'theads': theads, 'trows': trows, })

def cmtsort(request, lt=7, sort='LAST', countn=10):  # 給出data 的url , 並傳入一些參數，可以再加入FORM,不使用AJAX

    dataurl = reverse('pkiapp:json_cmtsort',
                      kwargs={'lt': lt, 'sort': sort, 'countn': countn})
    if request.method == "POST":
        form = Gen_cmt_Form(request.POST)
        if form.is_valid():
            dataurl = reverse('pkiapp:json_cmtsort',
                              kwargs={'lt': form.cleaned_data["lt_choice"], 'sort': form.cleaned_data["sort_choice"],
                                      'countn': form.cleaned_data["day_choice"], })

    else:
        form = Gen_cmt_Form()
    context = {'form': form, 'dataurl': dataurl, }
    # print(dataurl)
    return render(request, 'prdformNtable.html', context)


class AddOAView(View):
    def get(self, request, *args, **kwargs):
        product_id = self.kwargs.get('styleid', '')
        if product_id:
            if cart_str:
                # cart_bytes = cart_str.encode()
                # cart_bytes = base64.b64decode(cart_bytes)
                # cart_dict = pickle.loads(cart_bytes)
                cart_dict = json.loads(cart_str)
            else:
                cart_dict = {}

            if str(product_id) in cart_dict:
                del cart_dict[str(product_id)]

            # cart_str = base64.b64encode(pickle.dumps(cart_dict)).decode()
            cart_str = json.dumps(cart_dict, ensure_ascii=False)

        context = {}
        context["status"] = 200
        response = JsonResponse(context)
        return response


def rpt_pooa_balance(request, lt=30, MPO='ALL', SIZE='L'):  # 給出data 的url , 並傳入一些參數，可以再加入FORM,不使用AJAX

    # dataurl = reverse('pkiapp:json_pooabalance',
    #                   kwargs={'crdlt': lt,'MPO':'ALL'})
    data = []
    column_names = []
    if request.method == "POST":
        form = Gen_OA_Form(request.POST)

        if form.is_valid():
            MPO = form.cleaned_data["MPO_choice"]
            SIZE = form.cleaned_data["SIZE_choice"]
            if MPO == '':
                MPO = 'ALL'
            data = PO_erp.objects.get_po_erp(crdlt=form.cleaned_data["lt_choice"], MPO=MPO, SIZE=SIZE)
            # 獲取列名
            column_names = data.columns.tolist()
            # 將 DataFrame 轉為字典列表，每行是一個字典
            data = data.to_dict('records')
    else:
        form = Gen_OA_Form()

    # 傳遞到模板的上下文
    context = {
        'form': form,
        'column_names': column_names,  # 列名
        'data_list': data,  # 數據行
    }
    return render(request, 'oabalance.html', context)
    # context = {'form': form, 'dataurl': dataurl, }
    # return render(request, 'prdformNtable.html', context)

def Style_polist_Search(request, orderfield='style_text'):
    orderfield = request.GET.get("orderfield", 'style_text')

    # 1. 保持原有的基礎 QuerySet
    base_qs = Polist.objects.filter(poqty_int__gt=0).extra(
        select={
            'styleid': 'pki_style_fty.id',
            'photo': 'pki_style_fty.photo',
            'factoryname_text': 'factoryname_text',
            'photolarge': 'pki_style_fty.photolarge',
            'styletype': 'pki_style_fty.style_type_text',
            'proctype_text': 'pki_style_fty.proctype_text',
            'isnewstyle_bool': 'pki_style_fty.isnewstyle_bool',
            'Specfiles_text': 'pki_style_fty.Specfiles_text',
            'basestyle_text': 'pki_style_fty.basestyle_text',
            'Similar_text': 'pki_style_fty.Similar_text',
        },
        tables=['pki_style_fty'],
        where=['pki_polist.sea_text=pki_style_fty.season_text', 'pki_polist.style_text=pki_style_fty.style_text']
    ).values(
        'styleid', 'sea_text', 'style_text', 'customer_text', 'Specfiles_text',
        'styletype', 'planfty_text', 'photo', 'photolarge', 'proctype_text',
        'isnewstyle_bool', 'factoryname_text', 'series_text', 'Similar_text', 'basestyle_text'
    ).annotate(
        FOB=Sum("amt_dec"),
        QTY=Sum("poqty_int"),
        PRICE=Sum("amt_dec") / Sum("poqty_int"),
        SIM=Value('Similar_text', output_field=CharField()),
        DELIVERY=Min(
            Case(
                When(Q(crd_date__gt=Cast(datetime.today(), DateField())), then=0),
                default=1,
                output_field=models.IntegerField()
            )
        )
    ).order_by(orderfield)

    # 2. 篩選
    f = Style_polistFilter(request.GET, queryset=base_qs)

    # 3. 大幅優化：計算全站總計 (避免直接對已群組的 QS 再次 Aggregate)
    # 直接使用原始過濾結果進行基本的 SUM
    sum_result = f.qs.aggregate(
        total_qty=Sum('poqty_int'),
        total_fob=Sum('amt_dec')
    )

    # 4. 分頁處理
    paginator = Paginator(f.qs, 30)
    page = request.GET.get('page', 1)
    try:
        page_obj = paginator.page(page)
    except PageNotAnInteger:
        page_obj = paginator.page(1)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages)

    try:
        page = int(page)
    except Exception:
        page = 1
    if page > paginator.num_pages:
        page = 1

    num_pages = paginator.num_pages
    if num_pages < 11:
        pages = range(1, num_pages + 1)
    elif page <= 3:
        pages = range(1, 11)
    elif num_pages - page <= 2:
        pages = range(num_pages - 8, num_pages + 1)
    else:
        pages = range(page - 2, page + 8)

    is_paginated = True if paginator.num_pages > 1 else False

    # 5. 將當頁資料轉為 list，避免重複向資料庫發送請求
    page_list = list(page_obj.object_list)

    # 6. 大幅優化：用 Python 記憶體計算當頁總計，取代原先沉重的資料庫 aggregate
    ttl_fob = sum(item['FOB'] or 0 for item in page_list)
    ttl_qty = sum(item['QTY'] or 0 for item in page_list)
    fobqty = {
        'TTLFOB': ttl_fob,
        'TTLQTY': ttl_qty,
        'PRICE': (ttl_fob / ttl_qty) if ttl_qty > 0 else 0
    }

    styleid = [item['styleid'] for item in page_list]
    styleid_json = json.dumps(styleid, cls=DjangoJSONEncoder)

    # 7. 移除 context 中的 'list': f.qs 阻斷潛在的全表載入問題
    context = {
        'page_obj': page_obj,
        'paginator': paginator,
        'is_paginated': is_paginated,
        'filter': f,
        'pages': pages,
        'jsonid': styleid_json,
        'fobqty': fobqty,
        'sum_result': sum_result
    }
    return render(request, 'Style_polist_Search.html', context)

def Style_polist_Search1208(request, orderfield='style_text'):
    orderfield = request.GET.get("orderfield", 'style_text')

    # 1. 保持原有的基礎 QuerySet
    base_qs = Polist.objects.filter(poqty_int__gt=0).extra(
        select={
            'styleid': 'pki_style_fty.id',
            'photo': 'pki_style_fty.photo',
            'factoryname_text': 'factoryname_text',
            'photolarge': 'pki_style_fty.photolarge',
            'styletype': 'pki_style_fty.style_type_text',
            'proctype_text': 'pki_style_fty.proctype_text',
            'isnewstyle_bool': 'pki_style_fty.isnewstyle_bool',
            'Specfiles_text': 'pki_style_fty.Specfiles_text',
            'basestyle_text': 'pki_style_fty.basestyle_text',
            'Similar_text': 'pki_style_fty.Similar_text',
            'series_text': 'pki_style_fty.series_text',
        },
        tables=['pki_style_fty'],
        where=['pki_polist.sea_text=pki_style_fty.season_text', 'pki_polist.style_text=pki_style_fty.style_text']
    ).values(
        'styleid', 'sea_text', 'style_text', 'customer_text', 'Specfiles_text',
        'styletype', 'planfty_text', 'photo', 'photolarge', 'proctype_text',
        'isnewstyle_bool', 'factoryname_text', 'series_text', 'Similar_text', 'basestyle_text',
    ).annotate(
        FOB=Sum("amt_dec"),
        QTY=Sum("poqty_int"),
        PRICE=Sum("amt_dec") / Sum("poqty_int"),
        # SIM=Value('Similar_text', output_field=CharField()),
        DELIVERY=Min(
            Case(
                When(Q(crd_date__gt=Cast(datetime.today(), DateField())), then=0),
                default=1,
                output_field=models.IntegerField()
            )
        )
    ).order_by(orderfield)


    # 2. 此頁列出的篩選器使用重複參數支援多選；其他頁面仍沿用原 FilterSet。
    multi_filter_fields = {
        "bulk_text": "bulk_text",
        "customer_text": "customer_text",
        "sea_text": "sea_text",
        "planfty_text": "planfty_text",
        "prodtype_text": "prodtype_text",
        "buy_text": "buy_text",
        "crdmon_text": "crdmon_text",
    }
    selected_filters = {
        parameter: [value for value in request.GET.getlist(parameter) if value]
        for parameter in multi_filter_fields
    }
    filter_data = request.GET.copy()
    for parameter in multi_filter_fields:
        filter_data.pop(parameter, None)
    f = Style_polistFilter(filter_data, queryset=base_qs)
    filtered_qs = f.qs
    for parameter, field_name in multi_filter_fields.items():
        selected_values = selected_filters[parameter]
        if selected_values:
            filtered_qs = filtered_qs.filter(**{f"{field_name}__in": selected_values})

    # 3. 大幅優化：計算全站總計 (避免直接對已群組的 QS 再次 Aggregate)
    # 直接使用原始過濾結果進行基本的 SUM
    # sum_result = f.qs.aggregate(
    #     total_qty=Sum('poqty_int'),
    #     total_fob=Sum('amt_dec')
    # )
    sum_result = filtered_qs.order_by().aggregate(total_qty=Sum('QTY'), total_fob=Sum('FOB'))
    # 4. 分頁處理
    paginator = Paginator(filtered_qs, 30)
    page = request.GET.get('page', 1)
    try:
        page_obj = paginator.page(page)
    except PageNotAnInteger:
        page_obj = paginator.page(1)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages)

    try:
        page = int(page)
    except Exception:
        page = 1
    if page > paginator.num_pages:
        page = 1

    num_pages = paginator.num_pages
    if num_pages < 11:
        pages = range(1, num_pages + 1)
    elif page <= 3:
        pages = range(1, 11)
    elif num_pages - page <= 2:
        pages = range(num_pages - 8, num_pages + 1)
    else:
        pages = range(page - 2, page + 8)

    is_paginated = True if paginator.num_pages > 1 else False

    # 5. 將當頁資料轉為 list，避免重複向資料庫發送請求
    page_list = list(page_obj.object_list)

    page_obj.object_list = list(page_obj.object_list)

    for item in page_obj.object_list:
        proctype = item.get('proctype_text') or ''
        series = item.get('series_text') or ''
        item['has_wash'] = 'W' in proctype.upper() or 'V' in proctype.upper()
        item['is_core'] = 'GORE' in series.upper()


    page_list = page_obj.object_list
    # 6. 大幅優化：用 Python 記憶體計算當頁總計，取代原先沉重的資料庫 aggregate
    ttl_fob = sum(item['FOB'] or 0 for item in page_list)
    ttl_qty = sum(item['QTY'] or 0 for item in page_list)
    fobqty = {
        'TTLFOB': ttl_fob,
        'TTLQTY': ttl_qty,
        'PRICE': (ttl_fob / ttl_qty) if ttl_qty > 0 else 0
    }

    styleid = [item['styleid'] for item in page_list]
    styleid_json = json.dumps(styleid, cls=DjangoJSONEncoder)

    selected_filter_display = {}
    for parameter, selected_values in selected_filters.items():
        labels = {
            str(value): str(label)
            for value, label in f.form.fields[parameter].choices
            if value
        }
        selected_labels = [
            labels[value] for value in selected_values if value in labels
        ]
        selected_filter_display[parameter] = (
            selected_labels[0]
            if len(selected_labels) == 1
            else f"已選 {len(selected_labels)} 個"
            if selected_labels
            else "全部"
        )
    # 7. 移除 context 中的 'list': f.qs 阻斷潛在的全表載入問題
    context = {
        'page_obj': page_obj,
        'paginator': paginator,
        'is_paginated': is_paginated,
        'filter': f,
        'pages': pages,
        'jsonid': styleid_json,
        'fobqty': fobqty,
        'sum_result': sum_result,
        'selected_filters': selected_filters,
        'selected_filter_display': selected_filter_display,
    }

    return render(request, 'Style_polist_Search1208.html', context)


@admin.site.admin_view
@staff_member_required
def Style_polist_download(request, orderfield='style_text'):
    base_qs = Polist.objects.filter(poqty_int__gt=0).extra(
        select={'photo': 'pki_style_fty.photo',
                'factoryname_text': 'factoryname_text',
                'photolarge': 'pki_style_fty.photolarge',
                'styletype': 'pki_style_fty.style_type_text',
                'proctype_text': 'pki_style_fty.proctype_text',
                'isnewstyle_bool': 'pki_style_fty.isnewstyle_bool',
                'Similar_text': 'pki_style_fty.Similar_text',
                'series_txt': 'pki_style_fty.series_text',
                },
        tables=['pki_style_fty'],
        where=['pki_polist.sea_text=pki_style_fty.season_text', 'pki_polist.style_text=pki_style_fty.style_text']
    ).annotate(CRD=Min(F('crd_date') - timedelta(days=7), output_field=DateField())).values('id', 'bulk_text',
                                                                                            'series_txt',
                                                                                            'customer_text', 'sea_text',
                                                                                            'style_text',
                                                                                            'Similar_text', 'buy_text',
                                                                                            'buy_date', 'styletype',
                                                                                            'isnewstyle_bool',
                                                                                            'planfty_text', 'buy_text',
                                                                                            'mpo_text', 'crd_date',
                                                                                            'proctype_text',
                                                                                            'crdmon_text', 'fob_dec',
                                                                                            'amt_dec', 'poqty_int',
                                                                                            'CRD').order_by(orderfield)

    f = Style_polistFilter(request.GET, queryset=base_qs)
    context = {'filter': f, "base_qs": f.qs}
    return render(request, 'Style_polist_download.html', context)


@staff_member_required
def polist_pic_excel(request):
    cart_str = request.COOKIES.get('cart', '')
    cart_dict = json.loads(cart_str)
    # cart_bytes = cart_str.encode()
    # cart_bytes = base64.b64decode(cart_bytes)
    # cart_dict = pickle.loads(cart_bytes)
    keys = ', '.join(str(key) for key in cart_dict)
    # print(keys,'aaaaaaaaaaaaaa')
    base_qs = Polist.objects.filter(poqty_int__gt=0).extra(
        select={'id': 'pki_style_fty.id',
                'photo': 'pki_style_fty.photo',
                'photolarge': 'pki_style_fty.photolarge',
                'factoryname_text': 'factoryname_text',
                'styletype': 'pki_style_fty.style_type_text',
                'proctype_text': 'pki_style_fty.proctype_text',
                'Similar_text': 'pki_style_fty.Similar_text',
                'series_text': 'pki_style_fty.series_text',
                },
        tables=['pki_style_fty'],
        where=['pki_style_fty.id in (' + keys + ')', 'pki_polist.sea_text=pki_style_fty.season_text',
               'pki_polist.style_text=pki_style_fty.style_text']
    ).values('id', 'photo', 'photolarge', 'customer_text', 'sea_text', 'style_text', 'Similar_text', 'series_text',
             'styletype_text', 'crdmon_text', 'crd_date', 'planfty_text',
             ).annotate(
        QTY=Sum("poqty_int"), FOB=Sum("amt_dec"))
    # 因為AMT 有空，可以變成字符
    # print(base_qs)
    ext = '{:%Y%m%d%H%M%S}'.format(datetime.now())
    myfilename = settings.MEDIA_ROOT + u'\\rpt\\Epolist_' + ext + '.xlsx'

    # 改變圖形的路徑來選擇大小圖
    # photo=request.GET
    # print(photo,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
    resultfile = polist_save_toexcel(myfilename, base_qs, True)
    outputname = 'pki_epolist.xlsx'
    response = StreamingHttpResponse(readFile(resultfile))
    response['Content-Type'] = 'application/octet-stream'
    response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
    # print(list(cart_dict.keys()))
    # print(base_qs)
    return response
    # return    HttpResponse("DOWNLOAD finish!")





def balance_excel(request, type):  # 用於計算各種EXCEL
    # 讀取POLIST
    # 用於計算各種EXCEL

    dataurl = reverse('pkiapp:json_balance_excel', kwargs={'choised': type})
    if request.method == "POST":
        form = Gen_update_Form(request.POST)
        if form.is_valid():
            formdata = form.cleaned_data
            # print(formdata["choiced"],'aaaaaaaaaaaaaaaaaaaaaaaaaaa')
            dataurl = reverse('pkiapp:json_balance_excel',
                              kwargs={'choised': formdata["choiced"]})
    else:
        form = Gen_update_Form()

    context = {'form': form, 'dataurl': dataurl, }
    return render(request, 'prdformNtable.html', context)


def Learning_Curve(request):  # 學習曲線
    today = datetime.today()
    dataurl = reverse('pkiapp:jsonlearningcurve',
                      kwargs={'mon1': last_mon(today), 'mon2': this_mon(today), 'fac': 'ALL', 'onlylast': 1, 'lt': 30})
    if request.method == "POST":
        form = Gen_DialyFob_MON_FAC_Form(request.POST)
        if form.is_valid():
            formdata = form.cleaned_data
            dataurl = reverse('pkiapp:jsonlearningcurve',
                              kwargs={'mon1': formdata["mon1_choice"], 'mon2': formdata["mon2_choice"],
                                      'fac': formdata["fac_choice"], 'onlylast': formdata["onlylast_choice"],
                                      'lt': formdata["lt_int"]})
    else:
        form = Gen_DialyFob_MON_FAC_Form()

    context = {'form': form, 'dataurl': dataurl, }
    return render(request, 'prdformNtable.html', context)


@staff_member_required
def video_search(request):
    f = VideoFilter(request.GET, queryset=Video.objects.filter(used_bool=True).order_by('-create_time', '-pk'))
    qs = f.qs
    counts = {}
    for pk, st in set(qs.values_list('pk', 'status')):
        counts[st] = counts.get(st, 0) + 1
    status = request.GET.get('status', '')
    tabs = [('', '全部', sum(counts.values()))]
    tabs += [(k, v, counts.get(k, 0)) for k, v in Video.STATUS_CHOICES]
    if status:
        qs = qs.filter(status=status)
    page_obj = Paginator(qs, 28).get_page(request.GET.get('page'))
    return render(request, 'video_search.html', {
        'page_obj': page_obj, 'tabs': tabs, 'status': status,
        'all_tags': Tag.objects.order_by('name'), 'tag': request.GET.get('tags', ''),
    })


def video_stream(request, pk):
    """支援 HTTP Range 的影片串流，進度條才能拖曳。"""
    import mimetypes
    import os
    import re
    from django.contrib.auth.views import redirect_to_login
    from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
    from django.shortcuts import get_object_or_404

    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    video = get_object_or_404(Video, pk=pk, used_bool=True)
    try:
        path = video.file.path
        size = os.path.getsize(path)
    except (ValueError, OSError):
        raise Http404
    ctype = mimetypes.guess_type(path)[0] or 'video/mp4'
    m = re.fullmatch(r'bytes=(\d*)-(\d*)', request.headers.get('Range', ''))
    if not m or not any(m.groups()):
        response = FileResponse(open(path, 'rb'), content_type=ctype)
        response['Accept-Ranges'] = 'bytes'
        return response
    first, last = m.groups()
    if first:
        start, end = int(first), min(int(last), size - 1) if last else size - 1
    else:
        start, end = max(size - int(last), 0), size - 1
    if start > end:
        response = HttpResponse(status=416)
        response['Content-Range'] = 'bytes */{}'.format(size)
        return response

    def chunks():
        left = end - start + 1
        with open(path, 'rb') as fh:
            fh.seek(start)
            while left > 0:
                data = fh.read(min(left, 512 * 1024))
                if not data:
                    break
                left -= len(data)
                yield data

    response = StreamingHttpResponse(chunks(), status=206, content_type=ctype)
    response['Content-Length'] = str(end - start + 1)
    response['Content-Range'] = 'bytes {}-{}/{}'.format(start, end, size)
    response['Accept-Ranges'] = 'bytes'
    return response


@staff_member_required
def video_set_cover(request, pk):
    import uuid
    from django.shortcuts import get_object_or_404
    from django import forms
    from django.core.files.storage import default_storage
    from django.http import JsonResponse

    class CoverForm(forms.Form):
        cover = forms.ImageField()

    if request.method != 'POST':
        return JsonResponse({'error': 'POST only'}, status=405)
    if not request.user.has_perm('pki.change_video'):
        return JsonResponse({'error': '沒有修改影片的權限'}, status=403)
    video = get_object_or_404(Video, pk=pk)
    form = CoverForm(request.POST, request.FILES)
    if not form.is_valid() or form.cleaned_data['cover'].size > 5 * 1024 * 1024:
        return JsonResponse({'error': '請使用 5MB 以內的圖片'}, status=400)
    img = form.cleaned_data['cover']
    ext = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}.get(img.image.format)
    if not ext:
        return JsonResponse({'error': '只支援 JPG / PNG / WEBP'}, status=400)
    img.seek(0)
    if request.POST.get('source') == 'frame':  # 擷取影格才加文字，上傳的封面保持原樣
        from io import BytesIO
        from django.core.files.base import ContentFile
        from PIL import Image
        from .MYFUN import add_cover_text
        try:
            frame = Image.open(img).convert('RGB')
            height = max(1, round(frame.height * 540 / frame.width))
            frame = frame.resize((540, height))
            if height < 780:  # 橫式畫面補黑邊，避免文字超出
                canvas = Image.new('RGB', (540, 780))
                canvas.paste(frame, (0, (780 - height) // 2))
                frame = canvas
            out = BytesIO()
            add_cover_text(frame, video.title, video.desc).save(out, 'JPEG', quality=90)
        except OSError as e:
            return JsonResponse({'error': '封面加字失敗：{}'.format(e)}, status=500)
        img, ext = ContentFile(out.getvalue()), 'jpg'
    name = default_storage.save('cover/{}.{}'.format(uuid.uuid4().hex[:10], ext), img)
    Video.objects.filter(pk=pk).update(cover=name)  # 不經過 save()
    return JsonResponse({'url': default_storage.url(name)})


def style_detail2(request, styleno, seano):  # 12/8 重新格式化 顯示款式的詳細資料
    current_similar_text = Style_fty.objects.filter(style_text=styleno).values_list('Similar_text', flat=True).first()
    # 根據 Similar_text 撈出所有關聯的相似款式代號清單 (後續多個 Query 共用，極大提升速度)
    similar_style_list = Style_fty.objects.filter(Similar_text=current_similar_text).values_list('style_text',
                                                                                                 flat=True) if current_similar_text else [
        styleno]

    # ==========================================
    # 1. base_qs 優化 (加入安全除法，防範 QTY=0 崩潰)
    # ==========================================
    base_qs = Polist.objects.filter(
        style_text=styleno,
        # sea_text=seano
    ).values(
        'sea_text', 'buy_text', 'bulk_text'
    ).annotate(
        FOB=Sum("amt_dec", output_field=IntegerField()),
        QTY=Sum("poqty_int"),
        # 安全除法：當 QTY > 0 時才進行除法計算，否則給 0
        price=ExpressionWrapper(
            Case(
                When(QTY__gt=0, then=Sum("amt_dec") / Cast(Sum("poqty_int"), FloatField())),
                default=0,
                output_field=FloatField()
            ),
            output_field=FloatField()
        )
    ).order_by('buy_text')

    # ==========================================
    # 2. style_qs & video_list 優化
    # ==========================================
    # values()[:1] 寫法保留，但建议如果只取一条可以使用 .first()
    style_qs = Style_fty.objects.filter(style_text=styleno).values()[:1] #, season_text=seano

    # 獲取影片清單
    try:
        video_list = Style_fty.objects.get(style_text=styleno, season_text=seano).VideoTitle.all().values('id', 'title',
                                                                                                          'cover')
    except Style_fty.DoesNotExist:
        video_list = []

    # ==========================================
    # 3. simstyle_qs 優化 (幹掉 .extra() 廢棄語法)
    # ==========================================
    # 假設 pki_style_fobie 在 Django 中有與 Style_fty 建立關聯模型 StyleFobIE
    # 這裡使用 Subquery 替代原來的 extra tables join，效率更高且符合新版規範
    ie_subquery = Style_FOBIE.objects.filter(
        season_text=OuterRef('season_text'),
        style_text=OuterRef('style_text')
    ).values('ie_float')[:1]

    simstyle_qs = Style_fty.objects.filter(
        style_text__in=similar_style_list
    ).annotate(
        IE=Func(Subquery(ie_subquery), 2, function='ROUND', output_field=FloatField()),
        MDB=Subquery(ie_subquery.values('SpecialM_int')[:1]),
        MH=Subquery(ie_subquery.values('TemplateM_l_int')[:1]),
        MT=Subquery(ie_subquery.values('TemplateM_s_int')[:1]),
        BD=Subquery(ie_subquery.values('BONDING_int')[:1]),
        TR=Subquery(ie_subquery.values('trim_int')[:1]),
        BL=Subquery(ie_subquery.values('DownM_int')[:1])
    ).values()

    # 1. 定義你想串接的欄位順序
    fields_to_connect = ['ie_float', 'SpecialM_int', 'TemplateM_l_int', 'TemplateM_s_int', 'BONDING_int', 'trim_int',
                         'DownM_int']
    # 明確指定 Value(0) 是 IntegerField
    total_expression = sum(
        Cast(
            Coalesce(field, Value(0.0, output_field=FloatField())),
            output_field=FloatField()
        )
        for field in fields_to_connect
    )

    ie_qs = Style_FOBIE.objects.filter(
        style_text=styleno
    ).annotate(
        TTL=Cast(total_expression, output_field=FloatField())
    ).annotate(
        # 新增的計算欄位：OUTLINE = TTL - IE_FLOAT
        # 為了安全，一樣用 Cast 確保 ie_float 是浮點數型態
        OUTLINE=F('TTL') - Cast(F('ie_float'), output_field=FloatField()),
        # 原本的 Outline_p (加上 Case When 防止 TTL 為 0 的除以零錯誤)
        Outline_p=Case(
            When(TTL=0.0, then=Value(1.0)),  # 如果總和為 0，1 - 0 依然為 1 (或依業務邏輯調整)
            default=Value(1.0) - (Cast(F('ie_float'), output_field=FloatField()) / F('TTL')),
            output_field=FloatField()
        )
    ).values().first()  # 👈 括號內保持留空

    ie_qs_data = []
    if ie_qs:
        # 轉換成前端好解讀的 鍵值對 陣列
        FIELD_MAPPING = {
            'TTL': {'name': 'TTL', 'type': 'number'},
            'ie_float': {'name': 'Inline', 'type': 'number'},  # 原本的 ie_float 改名後的結果
            'OUTLINE': {'name': 'Outline', 'type': 'number'},
            'Outline_p': {'name': '%', 'type': 'percent'},
        }

        # 只轉換我們有定義在 MAPPING 裡的欄位，舊的 ie_float 就會被自動丟棄
        # ie_qs_data = [
        #     {"column_name": FIELD_MAPPING[key], "column_value": value}
        #     for key, value in ie_qs.items() if key in FIELD_MAPPING  # 👈 有這一行
        # ]
        if ie_qs:
            for key, config in FIELD_MAPPING.items():
                if key in ie_qs:
                    value = ie_qs[key]

                    # 如果是百分比，你可以選擇在後端先乘以 100
                    if config['type'] == 'percent' and value is not None:
                        value = value * 100

                    ie_qs_data.append({
                        "column_name": config['name'],
                        "column_value": value,
                        "column_type": config['type']  # 👈 傳給前端的關鍵
                    })
    else:
        ie_qs_data = []

    # print(ie_qs_data, '..................')

    # ==========================================
    # 4. 歷史產量查詢優化 (使用預先查好的 similar_style_list)
    # ==========================================
    history_qs = DialyFob.objects.filter(
        hour_int__gt=0,
        style_text__in=similar_style_list
    ).values(
        'style_text', 'fty_text', 'group_text', 'mpo_text', 'prod_date'
    ).annotate(
        QTY=Sum("qty_int")
    ).order_by('-prod_date', 'fty_text', 'group_text')

    # ==========================================
    # 5. historyTTL_qs 效率優化
    # ==========================================
    start_date = datetime.today() - timedelta(days=360)  # 提早計算時間變數，避免在 ORM 裡重演

    historyTTL_qs = DialyFob.objects.filter(
        hour_int__gt=0,
        prod_date__gte=start_date,
        style_text__in=similar_style_list
    ).values(
        'fty_text', 'group_text'
    ).annotate(
        QTY=Sum("qty_int"),
        PCS_H=100 * Cast(Sum(F("qty_int") * F("wkie_float")), FloatField()) / Cast(Sum("wkhour_float"), FloatField())
    ).order_by('-PCS_H', '-QTY', 'fty_text', 'group_text')

    # ==========================================
    # 6. pocrd_qs 與 Pandas 處理優化 (精簡資料轉換代碼)
    # ==========================================
    pocrd_qs_FCS = Polist.objects.filter(bulk_text='FCS',crd_date__gte=datetime.today(), style_text__in=similar_style_list).values(
        'buy_text', 'style_text', 'mpo_text', 'planfty_text', 'crd_date', 'sea_text').annotate(
        ftystyle_text=F('style_text'), ftyname_text=F('planfty_text'), QTY=Sum('poqty_int'),
        FMaterial_date=F('material_date'),QC=Value(0, output_field=IntegerField()),KHO=Value(0, output_field=IntegerField()), ).values('buy_text', 'ftystyle_text', 'mpo_text', 'ftyname_text',
        'crd_date', 'sea_text', 'QTY', 'QC', 'KHO','FMaterial_date','buy_date')

    pocrd_qs_BULK = PO_prog_cal.objects.filter(crd_date__gte=datetime.today(),
                                               ftystyle_text__in=similar_style_list).values(
        'buy_text', 'ftystyle_text', 'mpo_text', 'ftyname_text', 'crd_date', 'sea_text').annotate(
        QTY=Sum('qty_int', filter=Q(section_text='E1M')),  QC=Sum('qc_int', filter=Q(section_text='E1M')),
    KHO=Sum('qc_int', filter=Q(section_text='E2M')),
        FMaterial_date=Value(None, output_field=DateField()), buy_date=Value(None, output_field=DateField()),).values('buy_text', 'ftystyle_text',
                                                                       'mpo_text', 'ftyname_text',
                                                                       'crd_date', 'sea_text',
                                                                       'QTY', 'QC','KHO',
                                                                       'FMaterial_date','buy_date')
    pocrd_qs = pocrd_qs_FCS.union(pocrd_qs_BULK, all=True).order_by('buy_text', 'crd_date')

    # 直接將 QuerySet 轉為 DataFrame，不需加 .values()，Django 效能更好
    df_pocrd_qs = pd.DataFrame(list(pocrd_qs))

    if not df_pocrd_qs.empty:
        # 讀取物料配套數據
        df_Material_set = pd.DataFrame(
            list(Material_set.objects.all().values('mpo_text', 'FMaterial_date', 'prod_date', 'group_text')))


        df_pocrd_qs = pd.merge(df_pocrd_qs, df_Material_set, on='mpo_text', how='left',suffixes=('', '_material'))
        df_pocrd_qs['FMaterial_date'] = df_pocrd_qs['FMaterial_date'].combine_first(
            df_pocrd_qs['FMaterial_date_material'])

        df_pocrd_qs.drop(columns=['FMaterial_date_material'], inplace=True)

        df_pocrd_qs = safe_date(df_pocrd_qs, ['buy_date', 'crd_date', 'FMaterial_date'])

        buy_date = pd.to_datetime(df_pocrd_qs['buy_date'])
        crd_date = pd.to_datetime(df_pocrd_qs['crd_date'])
        material_date = pd.to_datetime(df_pocrd_qs['FMaterial_date'])

        std_date = pd.concat([buy_date + pd.Timedelta(days=75), crd_date - pd.Timedelta(days=35)],
            axis=1).min(axis=1)

        mask = (material_date.isna() | (material_date < buy_date + pd.Timedelta(days=30)))

        df_pocrd_qs.loc[mask, 'FMaterial_date'] = std_date[mask]

        # 如果 buy_date / crd_date 缺失，std_date 仍可能是 NaT
        # Django template 的 date filter 不能處理 pandas.NaT
        for col in ['buy_date', 'crd_date', 'FMaterial_date']:
            df_pocrd_qs[col] = df_pocrd_qs[col].apply(lambda x: x.date() if pd.notna(x) else None)

        df_pocrd_qs = df_pocrd_qs.fillna('')
        pocrd_qs = df_pocrd_qs.to_dict(orient='records')
    else:
        pocrd_qs = []

    context = {"base": base_qs, 'simstyle': simstyle_qs, 'history': history_qs, 'historyTTL': historyTTL_qs,
               'style': style_qs, 'pocrd_qs': pocrd_qs, 'video_list': video_list, 'ie_qs': ie_qs_data}

    return render(request, 'prdpolistdetail.html', context)


@staff_member_required
def style_spec(request, styleid):
    base_qs = Style_fty.objects.get(pk=styleid)  # [ 'pk','season_text', 'style_text', 'photo','Specfiles_text']
    files = load_spcepic(base_qs.style_text)
    # print(files,base_qs.photo,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
    # 找出STYLE SPE 的目錄，並COPY 到TEMP
    # speclist= base_qs.Specfiles_text.splitlines()  #.split('\n')       #[str for str in base_qs.Specfiles_text] #[ imgstr for imgstr in ]

    context = {'qs': base_qs, 'piclist': files}

    return render(request, 'Style_polist_Spec.html', context)


def style_spec_update(request):
    if request.method == 'POST':
        # no need to do this
        # request_csrf_token = request.POST.get('csrfmiddlewaretoken', '')
        myjson = request.POST.get('imgs', None)
        # mylist = '{"0": "http://127.0.0.1:8000/media/DD5048.jpg", "1": "http://127.0.0.1:8000/media/DD5048.jpg", "test": "abc"}'
        # mylist = '{"name": "John", "age": 30}'
        # only one item
        if myjson:
            data = json.loads(myjson)
            piclist = []
            style = data['style']
            for item in data['imgs']:
                # 先將src 換成本地路徑，傳入為http://..../media/style_spec/n.png,或 /style_text/n.png
                # 取第一個media後的字串
                src = os.path.join(settings.MEDIA_ROOT, item['src'].split('/media/')[1])
                # (filepath, tempfilename) = os.path.split(item['src'])
                # piclist.append(item['src'].replace(settings.HOST+settings.MEDIA_URL[1:],settings.MEDIA_ROOT+'\\'))
                piclist.append(src)
                # print(item['src'])   # 有帶了IP

        # 建立文件夾，並儲都相片到JPG
        reseult = save_spcepic(style, piclist)

        # Style_fty.objects.filter(season_text=season,style_text=style).update(Specfiles_text='\n'.join(piclist))
        context = {}
        context["status"] = 200
        response = JsonResponse(context)
        return response


def style_update_pic(request, ):
    if request.method == 'POST':
        myjson = request.POST.get('imgs', None)
        if myjson:
            data = json.loads(myjson)
            new = os.path.join(settings.MEDIA_ROOT, data['src'].split('/media/')[1])
            UUID4 = '{}'.format(uuid.uuid4())[:8]
            # 看大小圖是不是同一張, #強制小圖，大圖的命名
            old1 = Style_fty.objects.filter(style_text=data['style'], season_text=data['season']).values('photo')[0][
                'photo']
            old2 = old1.replace('.', 'L.')

            imgobj = Style_fty.objects.get(style_text=data['style'], season_text=data['season'])
            # You must use a path relative to the settings.MEDIA_ROOT.
            imgobj.photolarge = data['style'] + 'L.jpg'
            imgobj.save()

            if data['fieldname'] == 'photo':
                old = Style_fty.objects.get(style_text=data['style'], season_text=data['season']).photo.path
            else:
                old = Style_fty.objects.get(style_text=data['style'], season_text=data['season']).photolarge.path

            ext = old.split('.').pop(1)
            oldbak = os.path.join(settings.MEDIA_ROOT, 'style_spec', data['style'], UUID4 + '.' + ext)

            # print(old,oldbak,new)
            try:
                shutil.move(old, oldbak)
            except:
                print('update error')

            try:
                shutil.move(new, old)
            except:
                print('update error')

        context = {}
        context["status"] = 200
        response = JsonResponse(context)
        return response


def style_spec_play(request, styleno):
    filelist = load_spcepic(styleno)
    playlist = {}
    for i in range(len(filelist)):
        playlist[i] = filelist[i]

    # print(playlist)

    context = {"piclist": filelist}
    return render(request, 'Style_polist_play.html', context)


class CartView(TemplateView):
    template_name = "cart.html"

    def get(self, request, *args, **kwargs):
        cart_str = request.COOKIES.get('cart', '')
        product_dict = {}
        if cart_str:
            # cart_bytes = cart_str.encode()
            # cart_bytes = base64.b64decode(cart_bytes)
            # cart_dict = pickle.loads(cart_bytes)
            cart_dict = json.loads(cart_str)
            product_dict = cart_dict.copy()
            for product_id in cart_dict:
                if style := Style_fty.objects.filter(id=product_id).first():
                    ftys = (Polist.objects
                            .filter(sea_text=style.season_text_id,
                                    style_text=style.style_text,
                                    bulk_text='實際單')
                            .exclude(planfty_text='')
                            .values_list('planfty_text', flat=True)
                            .order_by('planfty_text')
                            .distinct())
                    product_dict[product_id]["product"] = style
                    product_dict[product_id]["ftys"] = list(ftys)
                else:
                    del product_dict[product_id]
        context = self.get_context_data(**kwargs)
        context["product_dict"] = product_dict
        # print(product_dict)
        return self.render_to_response(context)


class addcart(View):  # 12/8 重新格式化 顯示款式的詳細資料

    def get(self, request, *args, **kwargs):
        styleid = self.kwargs.get('styleid', '')
        cart_str = request.COOKIES.get('cart', '')
        if styleid:
            if cart_str:
                # cart_bytes = cart_str.encode()  #變字串
                # cart_bytes = base64.b64decode(cart_bytes) #變2進制
                # cart_dict = pickle.loads(cart_bytes) #反序列
                cart_dict = json.loads(cart_str)
            else:
                cart_dict = {}
            # 不要計數
            # if styleid not in cart_dict:
            #     cart_dict[styleid] = {
            #         'count': 1,
            #     }

            if styleid in cart_dict:
                cart_dict[styleid]['count'] += 1
            else:
                cart_dict[styleid] = {
                    'count': 1,
                }
            # cart_str = base64.b64encode(pickle.dumps(cart_dict)).decode()
            cart_str = json.dumps(cart_dict, ensure_ascii=False)
        context = {}
        context["status"] = 200
        response = JsonResponse(context)
        response.set_cookie("cart", cart_str)
        return response


def addpagecart(request, list):  # 12/8 重新格式化 顯示款式的詳細資料
    # table = json.load(list)
    # print(table)
    cart_str = request.COOKIES.get('cart', '')
    # 這一點非常重要，不然變成一個一個
    # 第一個和最後一個多了 [  & ]

    # idlist = list.split(',')
    # for i in range(len(idlist)):
    #     styleid=idlist[i]
    # cart_str is string
    # change int to string
    # list = str(list)
    for styleid in list:
        if styleid:
            if cart_str:
                # cart_bytes = cart_str.encode()
                # cart_bytes = base64.b64decode(cart_bytes)
                # cart_dict = pickle.loads(cart_bytes)
                cart_dict = json.loads(cart_str)
            else:
                cart_dict = {}
            # 不要計數
            if styleid not in cart_dict:
                cart_dict[styleid] = {}

            # if styleid in cart_dict:
            #     cart_dict[styleid]['count'] += 1
            # else:
            #     cart_dict[styleid] = {
            #         'count': 1,
            #     }

    # cart_str = base64.b64encode(pickle.dumps(cart_dict)).decode()
    cart_str = json.dumps(cart_dict, ensure_ascii=False)
    context = {}
    context["status"] = 200
    response = JsonResponse(context)
    response.set_cookie("cart", cart_str)
    # return HttpResponse('0')
    return response


class DeleteCartView(View):
    def get(self, request, *args, **kwargs):
        product_id = self.kwargs.get('styleid', '')

        cart_str = request.COOKIES.get('cart', '')
        if product_id:
            if cart_str:
                # cart_bytes = cart_str.encode()
                # cart_bytes = base64.b64decode(cart_bytes)
                # cart_dict = pickle.loads(cart_bytes)
                cart_dict = json.loads(cart_str)
            else:
                cart_dict = {}

            if str(product_id) in cart_dict:
                del cart_dict[str(product_id)]

            # cart_str = base64.b64encode(pickle.dumps(cart_dict)).decode()
            cart_str = json.dumps(cart_dict, ensure_ascii=False)

        context = {}
        context["status"] = 200
        response = JsonResponse(context)
        response.set_cookie("cart", cart_str)
        return response


class ClearCartView(View):  # 直接在這裏改
    def get(self, request, *args, **kwargs):
        cart_dict = {}
        # cart_str = base64.b64encode(pickle.dumps(cart_dict)).decode()
        cart_str = json.dumps(cart_dict, ensure_ascii=False)
        context = {}
        context["status"] = 200
        response = JsonResponse(context)
        response.set_cookie("cart", cart_str)
        return response


@staff_member_required
def stylenoimg_excel(request):  # 檢查權限可以加到VIEW CLASS 裏
    seasonlist = Polist.objects.all().values('sea_text').distinct()
    stylelist = Polist.objects.all().values('style_text').distinct()
    base_qs = Style_fty.objects.filter(season_text__in=seasonlist, style_text__in=stylelist,
                                       pk__in=[obj.pk for obj in Style_fty.objects.all() if
                                               (obj.photo == '') or (not os.path.exists(obj.photo.path))]).values()

    # for obj in base_qs:
    #     print(obj.style_text)
    #     print(obj.photo=='')
    # base_qs = Style_fty.objects.filter(season_text__in=seasonlist,style_text__in=stylelist,
    #     pk__in=[obj.pk for obj in Style_fty.objects.all() if (obj.photo==None) or (not os.path.exists(obj.photo.path))]).values()

    # Q(photo='') | Q(photo=None) | Q(photo__exact=None)
    # and (not os.path.exists(obj.photo.path)
    # print(base_qs)
    ext = '{:%Y%m%d%H%M%S}'.format(datetime.now())
    filename = settings.MEDIA_ROOT + u'\\rpt\\noimage_' + ext + '.xlsx'
    valuelist = ["customer_text_id", "season_text_id", "style_text", "photo"]
    writer = pd.ExcelWriter(filename, engine='openpyxl')
    df = pd.DataFrame.from_records(base_qs)
    df[valuelist].to_excel(writer, sheet_name='noimg', index=False)
    writer.close()

    resultfile = filename
    outputname = 'pki_noimg.xlsx'
    response = StreamingHttpResponse(readFile(resultfile))
    response['Content-Type'] = 'application/octet-stream'
    response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
    return response


@staff_member_required
def polist_excel(request):  # 下载POLIST
    # base_qs = Polist.objects.filter(poqty_int__gt=0).extra(
    #     select={'styletype': 'pki_style_fty.style_type_text',
    #             'proctype_text': 'pki_style_fty.proctype_text',
    #             'isnewstyle_bool': 'pki_style_fty.isnewstyle_bool',
    #             'Similar_text': 'pki_style_fty.Similar_text',
    #             'series_txt': 'pki_style_fty.series_text',
    #             },
    #     tables=['pki_style_fty'],
    #     where=['pki_polist.sea_text=pki_style_fty.season_text', 'pki_polist.style_text=pki_style_fty.style_text']
    # ).annotate(AMT=Min(('amt_dec') * 1, output_field=IntegerField()),
    #            PRICE=Min(('fob_dec') * 1, output_field=IntegerField())).values('id', 'bulk_text',
    #                                                                            'series_txt',
    #                                                                            'customer_text', 'sea_text',
    #                                                                            'style_text',
    #                                                                            'Similar_text', 'buy_text',
    #                                                                            'buy_date', 'styletype',
    #                                                                            'isnewstyle_bool',
    #                                                                            'planfty_text', 'buy_text',
    #                                                                            'mpo_text', 'crd_date',
    #                                                                            'proctype_text',
    #                                                                            'crdmon_text', 'PRICE',
    #                                                                            'AMT', 'poqty_int',
    #                                                                            ).order_by('bulk_text')
    # 1. 先建立對 pki_style_fty 表的子查詢基礎
    # 透過 OuterRef 與外部的 Polist 建立條件：season_text = sea_text 且 style_text = style_text
    style_subquery = Style_fty.objects.filter(
        season_text=OuterRef('sea_text'),
        style_text=OuterRef('style_text')
    )

    fobie_subquery = Style_FOBIE.objects.filter(
        season_text=OuterRef('sea_text'),
        style_text=OuterRef('style_text')
    )

    # 2. 改寫主查詢
    base_qs = Polist.objects.filter(poqty_int__gt=0).annotate(
        # 使用 Subquery 動態抓取對應欄位
        styletype=Subquery(style_subquery.values('style_type_text')[:1]),
        proctype_text=Subquery(style_subquery.values('proctype_text')[:1]),
        isnewstyle_bool=Subquery(style_subquery.values('isnewstyle_bool')[:1]),
        Similar_text=Subquery(style_subquery.values('Similar_text')[:1]),
        series_txt=Subquery(style_subquery.values('series_text')[:1]),
        ie_int=Subquery(fobie_subquery.values('ie_float')[:1]),

        # 這裡移除原先的 * 1，直接轉型，減少運算開銷
        AMT=Min('amt_dec', output_field=IntegerField()),
        PRICE=Min('fob_dec', output_field=IntegerField())
    ).values(
        'id', 'bulk_text', 'series_txt', 'customer_text', 'sea_text',
        'style_text', 'Similar_text', 'buy_text', 'buy_date', 'styletype',
        'isnewstyle_bool', 'planfty_text', 'mpo_text', 'crd_date',
        'proctype_text', 'crdmon_text', 'PRICE', 'AMT', 'poqty_int', 'ie_int'
    ).order_by('bulk_text')

    ext = '{:%Y%m%d%H%M%S}'.format(datetime.now())
    myfilename = settings.MEDIA_ROOT + u'\\rpt\\Epolist_' + ext + '.xlsx'
    # writer = pd.ExcelWriter(myfilename, engine='openpyxl')
    writer = pd.ExcelWriter(myfilename,
                            date_format='YY/mm/dd')
    df = pd.DataFrame.from_records(base_qs)
    df.sort_values(['Similar_text', 'style_text', 'crd_date'], inplace=True)
    # df['stylenew'] = (df['style_text'] != df['style_text'].shift(1)) * 1
    # df['simnew'] = (df['Similar_text'] != df['Similar_text'].shift(1)) * 1

    df_Material_set = pd.DataFrame.from_records(Material_set.objects.all().values())
    df = pd.merge(df, df_Material_set[['mpo_text', 'FMaterial_date', 'prod_date', 'group_text']],
                  on=['mpo_text'],
                  how='left')
    valuelist = ["bulk_text", "series_txt", "planfty_text", "customer_text", "sea_text", "style_text", 'ie_int',
                 "Similar_text",
                 "buy_text", "buy_date", "styletype", "proctype_text", "crdmon_text", "poqty_int", "crd_date",
                 "mpo_text", "PRICE", "AMT", 'FMaterial_date', 'prod_date', 'group_text']
    df[valuelist].to_excel(writer, sheet_name='detail', index=False)
    writer.close()
    resultfile = myfilename
    # resultfile = query_savetoexcel(myfilename, base_qs, valuelist)
    outputname = 'pki_polist.xlsx'
    response = StreamingHttpResponse(readFile(resultfile))
    response['Content-Type'] = 'application/octet-stream'
    response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
    # print(list(cart_dict.keys()))
    # print(base_qs)
    return response


@staff_member_required
def polist_pic(request):  # 生成一張圖片
    base_qs = Polist.objects.filter(poqty_int__gt=0).extra(
        select={'photo': 'pki_style_fty.photo',
                'Similar_text': 'pki_style_fty.Similar_text',
                'series_txt': 'pki_style_fty.series_text',
                'factoryname_text': 'pki_style_fty.factoryname_text',
                },
        tables=['pki_style_fty'],
        where=['pki_polist.sea_text=pki_style_fty.season_text', 'pki_polist.style_text=pki_style_fty.style_text']
    ).values('id', 'photo',
             'sea_text',
             'style_text',
             'Similar_text',
             'factoryname_text',
             'series_txt'
             )

    ext = '{:%Y%m%d%H%M%S}'.format(datetime.now())
    myfilename = settings.MEDIA_ROOT + u'\\rpt\\Epolist_PIC' + ext + '.jpg'
    df = pd.DataFrame.from_records(base_qs)
    df = df.drop_duplicates(subset=['photo',
                                    'sea_text',
                                    'style_text',
                                    'factoryname_text',
                                    # 'Similar_text',
                                    # 'series_txt'
                                    ], keep='last')  # 會失去一些數量
    df.sort_values(['Similar_text', 'style_text', ], inplace=True)
    df.reset_index(inplace=True)
    polist_picwall(myfilename, df)

    resultfile = myfilename
    # resultfile = query_savetoexcel(myfilename, base_qs, valuelist)
    outputname = 'polist_pic.jpg'
    response = StreamingHttpResponse(readFile(resultfile))
    response['Content-Type'] = 'application/octet-stream'
    response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
    # print(list(cart_dict.keys()))
    # print(base_qs)
    return response


@staff_member_required
def polist_piclist(request):  # 生成POLIST圖片 excel
    base_qs = Polist.objects.filter(Q(poqty_int__gt=0), ~Q(mpo_text__endswith='P'), ~Q(mpo_text__endswith='S'),
                                    Q(crd_date__gt=datetime.today()), Q(planfty_text__in=FAC_ALL)).extra(
        select={'photo': 'pki_style_fty.photo',
                'Similar_text': 'pki_style_fty.Similar_text',
                'photolarge': 'pki_style_fty.photolarge',
                'series_text': 'pki_style_fty.series_text',
                },
        tables=['pki_style_fty'],
        where=['pki_polist.sea_text=pki_style_fty.season_text', 'pki_polist.style_text=pki_style_fty.style_text']
    ).values('id', 'photo', 'photolarge', 'crdmon_text', 'customer_text', 'crd_date', 'styletype_text',
             'sea_text',
             'buy_text',
             'style_text',
             'Similar_text',
             'planfty_text',
             'series_text',
             'crdmon_text',
             ).annotate(
        FOB=Sum("amt_dec"), QTY=Sum("poqty_int"), PRICE=Sum("amt_dec") / Sum("poqty_int"),
        SIM=Value('Similar_text', output_field=CharField()),
    ).order_by('planfty_text', 'series_text', 'Similar_text', 'style_text', )

    ext = '{:%Y%m%d%H%M%S}'.format(datetime.now())
    myfilename = settings.MEDIA_ROOT + u'\\rpt\\Epolistpic.xlsx'

    resultfile = polist_save_toexcel(myfilename, base_qs)
    outputname = 'pki_epolist.xlsx'
    response = StreamingHttpResponse(readFile(resultfile))
    response['Content-Type'] = 'application/octet-stream'
    response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
    return response


class video_detail(generic.DetailView):
    model = Video
    template_name = 'video_detail.html'

    def get_object(self, queryset=None):
        obj = super().get_object()
        # obj.increase_view_count()  # 调用自增函数
        return obj

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # 播放順序與列表頁一致（同樣的搜尋、Tags、STATUS，新到舊）
        qs = VideoFilter(self.request.GET, queryset=Video.objects.filter(used_bool=True)).qs
        status = self.request.GET.get('status')
        if status:
            qs = qs.filter(status=status)
        ids = list(dict.fromkeys(qs.order_by('-create_time', '-pk').values_list('pk', flat=True)))
        if self.object.pk not in ids:
            ids.insert(0, self.object.pk)
        i = ids.index(self.object.pk)
        start = max(0, i - 10)
        window = ids[start:i + 21]  # 只載入目前影片前 10、後 20 支
        videos = Video.objects.prefetch_related('tags').in_bulk(window)
        ctx['slides'] = [videos[pk] for pk in window]
        ctx['more_prev'] = start > 0
        ctx['more_next'] = i + 21 < len(ids)
        return ctx


# def fcsmonplan(request):  # 中排程月產量，上線日
#     df = pd.DataFrame.from_records(
#         Fcs_Dialy.objects.exclude(style_text='START').values('group_text', 'pmon_str', 'style_text',
#                                                              'dailyqty_int').annotate(
#             qty=Sum('qty_int'), online=Min('prod_date')))
#     print(df['pmon_str'].unique())
#     df2 = pd.DataFrame.from_records(
#         DialyFob.objects.filter(pmon_str__in=df['pmon_str'].unique()).values('pmon_str', 'group_text',
#                                                                              'style_text').annotate(
#             qty2=Sum('qty_int'), online2=Min('prod_date')))
#     df = pd.merge(df, df2, how='left', on=['pmon_str', 'group_text', 'style_text'])
#     df = pd.pivot_table(df, index=['group_text', 'pmon_str', 'online', 'style_text', 'dailyqty_int'],
#                         values=['qty', 'qty2'],
#                         aggfunc={'qty': np.sum, 'qty2': np.sum}, fill_value='0')
#     df.reset_index(inplace=True)
#     df.columns = [''.join(col).strip().replace('sum', '') for col in
#                   df.columns.values]
#     df.rename(columns={
#         'group_text': '組',
#         'pmon_str': '月',
#         'online': '上線',
#         'style_text': '款',
#         'dailyqty_int': '目標',
#         'qty': '中排總數',
#         'qty2': '小排總數'
#     }, inplace=True)
#
#     context = {"df": df}
#     return render(request, 'pandas.html', context)


def prdplan(request, jsondata):  # 排程的訂單表9.25 完成
    myjson_url = reverse('pkiapp:' + jsondata,
                         kwargs={'fac': '111', 'halfyear': '222', 'fobonly': '333', 'showfac': '444', 'showcst': '555'})
    print(myjson_url,'==========================')
    if request.method == "POST":
        if 'polist' in request.POST:
            form_polist = Gen_plan_polist_Form(request.POST, prefix='polist')
    else:
        form_polist = Gen_plan_polist_Form(prefix='polist')

    context = {'form_polist': form_polist, 'tabledataurl': myjson_url, 'title': get_htmltitle(jsondata)}
    return render(request, 'prdplan.html', context)


class UserTemplateView(View):
    # 在JSON
    # 1. 讀取日期區間
    # start_date = request.GET.get('start_date', '')
    # end_date = request.GET.get('end_date', '')
    #
    # # 2. 💡 讀取 Checkbox 複選清單 (必須使用 getlist)
    # # 如果勾了 VIP 和 新註冊，tags_list 會是 ['vip', 'new']
    # tags_list = request.GET.getlist('tags')
    def get(self, request, *args, **kwargs):
        print('.......', request.GET.get('hy_choice', ''))
        # 後端定義：要發送給前端的完整配置
        params = {
            'fac': request.GET.get('fac_choice', '') or 'ALL',
            'halfyear': request.GET.get('hy_choice', '') or '2026-1st',
            'fobonly': 1,  # 必須符合 int 型態
            'showfac': 'true',
            'showcst': 'false',
        }

        resolved_url = reverse('pkiapp:json_po_sch', kwargs=params)  # args=['json_po_sch'])
        search_conditions = [
            get_halfyear_choice(),
            get_fac_choice(initial='ALL'),
            get_cst_choice(initial='ALL'),
        ]

        page_config = {
            "searchConditions": search_conditions,
            # 2. TABLE 的顯示參數 (欄位設定)
            # "tableColumns": [
            #     {"field": "id", "title": "ID", "sortable": True, "align": "center"},
            #     {"field": "username", "title": "帳號", "sortable": True},
            #     {"field": "realName", "title": "真實姓名"},
            #     {"field": "statusLabel", "title": "狀態", "align": "center"}
            # ],
            # 3. 返回 DATA 的 URL (表格後續會往這個網址要數據)
            "dataUrl": resolved_url
        }

        context = {
            # 將 Python dict 序列化為 JSON 字串發送
            "backend_config_json": json.dumps(page_config)
        }

        return render(request, 'UserTemplateView.html', context)


# 大改造
class UserTemplateView2(View):

    # 在JSON
    # 1. 讀取日期區間
    # start_date = request.GET.get('start_date', '')
    # end_date = request.GET.get('end_date', '')
    #
    # # 2. 💡 讀取 Checkbox 複選清單 (必須使用 getlist)
    # # 如果勾了 VIP 和 新註冊，tags_list 會是 ['vip', 'new']
    # tags_list = request.GET.getlist('tags')
    def get(self, request, *args, **kwargs):
        # username = request.GET.get('username', '')
        # status = request.GET.get('status', '')
        # 後端定義：要發送給前端的完整配置
        resolved_url = reverse('pkiapp:json_notes_group', args=['A'])
        page_config = {
            "searchConditions": [
                {"id": "username", "label": "用戶名稱", "type": "text", "placeholder": "輸入帳號..."},
                {"id": "status", "label": "狀態", "type": "select", "options": [{"value": "vip", "text": "VIP會員"},
                                                                                {"value": "new", "text": "新註冊"},
                                                                                {"value": "blacklist",
                                                                                 "text": "黑名單"}]},
                {"id": "create_date", "label": "建立日期", "type": "date_range", "start_id": "start_date",
                 "end_id": "end_date"},
                {"id": "tags", "label": "用戶標籤", "type": "checkbox", "options": [{"value": "vip", "text": "VIP會員"},
                                                                                    {"value": "new", "text": "新註冊"},
                                                                                    {"value": "blacklist",
                                                                                     "text": "黑名單"}]},

                # 3. 新增：單選按鈕 (Radio) 類型
                {
                    "id": "gender",
                    "label": "性別",
                    "type": "radio",
                    "options": [
                        {"value": "", "text": "不限", "checked": True},  # 可設定預設勾選
                        {"value": "M", "text": "男"},
                        {"value": "F", "text": "女"}
                    ]
                }
            ],
            # 2. TABLE 的顯示參數 (欄位設定)
            # "tableColumns": [
            #     {"field": "id", "title": "ID", "sortable": True, "align": "center"},
            #     {"field": "username", "title": "帳號", "sortable": True},
            #     {"field": "realName", "title": "真實姓名"},
            #     {"field": "statusLabel", "title": "狀態", "align": "center"}
            # ],
            # 3. 返回 DATA 的 URL (表格後續會往這個網址要數據)
            "dataUrl": resolved_url
        }

        context = {
            # 將 Python dict 序列化為 JSON 字串發送
            "backend_config_json": json.dumps(page_config)
        }

        return render(request, 'UserTemplateView.html', context)


def prdplanqty(request, jsondata):  # 小排程的目標表9.25 完成 26/05/21 不再使用
    myjson_url = reverse('pkiapp:' + jsondata, kwargs={'fac': '111', 'mon': '222', 'fobqty': '333'})

    if jsondata == 'json_fac_targetqty':
        fobqty_choice = [('STYLE', 'STYLE'), ('FOB', 'FOB'), ('CMT', 'CMT')]
    elif jsondata == 'json_plancompare':
        fobqty_choice = [('STYLE', 'STYLE'), ('FOB', 'FOB'), ('CMT', 'CMT')]
    elif jsondata == 'json_fac_Capacity':
        fobqty_choice = [('車縫', '車縫'), ('裁剪', '裁剪'), ('大單頭', '大單頭'), ('小單頭', '小單頭'),
                         ('充絨', '充絨'), ('特機', '特機'),
                         ('輔料', '輔料'),
                         ('包裝', '包裝'), ('繡花', '繡花'), ('轉印', '轉印'), ('bonding', 'bonding'), ('鐳射', '鐳射'),
                         ('STYLE', 'STYLE'), ('ALL', 'ALL')]
    elif jsondata == 'json_fac_fobcmt':
        fobqty_choice = [('時均', '時均'), ]
    elif jsondata == 'json_Rap_Capacity':
        fobqty_choice = [('STYLE', 'STYLE',), ]
    elif jsondata == 'json_Down_Capacity':
        fobqty_choice = [('STYLE', 'STYLE',), ]
    elif jsondata == 'json_Down_Fillplan':
        fobqty_choice = [('GROUP', 'GROUP',), ('ITEM', 'ITEM',)]
    elif jsondata == 'json_wip':  # 不再使用
        fobqty_choice = [('ALL', 'ALL',), ]
    else:
        fobqty_choice = [('待定', '待定'), ]

    if request.method == "POST":
        if 'planlist' in request.POST:
            form_plan = Gen_plan_Form(request.POST, prefix='planlist', initial={"fobqty_choice": fobqty_choice})
            # if form_polist.is_valid():
            #     context = {'form_polist': form_polist,'tabledataurl':myjson_url }
            #     return render(request, 'prdplan.html',context)
    else:
        form_plan = Gen_plan_Form(prefix='planlist', initial={"fobqty_choice": fobqty_choice})

    context = {'form_plan': form_plan, 'tabledataurl': myjson_url, 'title': get_htmltitle(jsondata)}
    return render(request, 'prdplanqty.html', context)

    # context = {'form': form_plan, 'dataurl': myjson_url, }
    # return render(request, 'prdformNtable.html', context)


@staff_member_required
def rpt_fcs_planpic(request, mon1, mon2):  # 中排程圖片
    monlist = [mon1, mon2]
    FOBQTY_FCS_PLANPIC = Fcs_Dialy.objects.get_Fcs_Dialy_FACPIC(monlist)
    context = {"df": FOBQTY_FCS_PLANPIC}
    return render(request, 'pandas_pic.html', context)


@staff_member_required
def rpt_history_pic(request, mon1, mon2):  # 中排程圖片
    monlist = [mon1, mon2]
    FOBQTY_HISTORY_PIC = DialyFob.objects.get_HISTORY_PIC(monlist)
    context = {"df": FOBQTY_HISTORY_PIC}
    return render(request, 'pandas_pic.html', context)


@staff_member_required
def rpt_fcs_polistpic(request, mon1, mon2):  # POLIST圖片, 拿掉了圖片
    monlist = ['202204', '202209']
    monlist = [mon1, mon2]
    FOBQTY_FCS_POLISTPIC = Polist.objects.get_Fcs_POLISTPIC(monlist)

    context = {"df": FOBQTY_FCS_POLISTPIC}
    return render(request, 'pic_polist.html', context)

    # base_qs = Polist.objects.filter(poqty_int__gt=0).extra(
    #     select={'photo': 'pki_style_fty.photo', 'factoryname_text': 'factoryname_text',
    #             'Similar_text': 'pki_style_fty.Similar_text', },
    #     tables=['pki_style_fty'],
    #     where=['pki_polist.sea_text=pki_style_fty.season_text', 'pki_polist.style_text=pki_style_fty.style_text']
    # ).values('customer_text', 'sea_text', 'style_text', 'planfty_text',
    #          'photo',
    #          'factoryname_text', 'Similar_text',).annotate(
    #     QTY=Sum("poqty_int")).order_by(orderfield)


@staff_member_required
def rpt_fcs_polistpic2(request, mon1, mon2):  # POLIST圖片, 拿掉了圖片
    if request.method == "POST":
        if 'buylist' in request.POST:
            form_polist = Gen_buy_Form(request.POST, prefix='buylist')
    else:
        form_polist = Gen_buy_Form(prefix='buylist')

    context = {'form_polist': form_polist, }
    return render(request, 'prdplan.html', context)


# def rpt_BUY_polistpic(request):  # BUY圖片
#     f = buyFilter(request.GET, queryset=Polist.objects.filter(poqty_int__gt=10000))
#     FOBQTY_FCS_POLISTPIC = pd.DataFrame.from_records(f.qs.values())
#     context = {"df": FOBQTY_FCS_POLISTPIC, 'filter': f, }
#     return render(request, 'pic_buy.html', context)


# def prdplanno(request, mon, fac):  # 時程門檻表 計劃號   #只取21天內的， 另外寫一個針對計畫號新增，只取第一筆款號
#
#     df_planno = Plan_erp.objects.get_Plan_Dialy(fac)
#     print(len(df_planno), 'df_planno')
#     df_sch = proschedule.objects.get_Planno_exit(fac)
#     print(len(df_sch), 'df_sch')
#     # df = dict_diangoChange(df_planno, 'Plan_erp', False)
#     # df = pd.pivot_table(df, index=['組別','計劃號','STYLE'], values=['目標日期','目標數量'], aggfunc={'目標日期':np.min,'目標數量':np.sum}, fill_value='')
#
#     # df = pd.pivot_table(df_planno, index=['group_text', 'plangroupno_text'],
#     #                     values=['style_text','plandate_date', 'planqty_int'],
#     #                     aggfunc={'style_text': np.min,'plandate_date': np.min, 'planqty_int': np.sum}, fill_value='')
#     df = pd.pivot_table(df_planno, index=['group_text', 'plangroupno_text'],
#                         values=['style_text', 'plandate_date', 'planqty_int'],
#                         aggfunc={'style_text': np.min, 'plandate_date': np.min, 'planqty_int': np.sum}, fill_value='')
#
#     df.reset_index(inplace=True)
#     df.columns = [''.join(col).strip().replace('sum', '').replace('amin', '') for col in
#                   df.columns.values]
#     df = df[(~df['plangroupno_text'].isin(df_sch['plangroupno_text'].tolist())) & (df['plangroupno_text'] != '0')]
#     df['ftytext_text'] = df['group_text'].apply(lambda s: s[:1])
#     # df['proctype_text'].fillna('T4',inplace=True)
#     # df.info()
#     # 如果計劃號要更新，先刪除原來的計劃號
#     newplannolist = df['plangroupno_text'].tolist()
#
#     proschedule.objects.bulk_create(
#         proschedule(**vals) for vals in df.to_dict('records')
#     )
#
#     a = proschedule.objects.myupdate_prosch(newplannolist)
#     # a =  proschedule.objects.filter(proschedule__in=plangroupno_list].objects.myupdate_prosch()
#
#     context = {"df": df}
#     return render(request, 'pandas.html', context)


# def prdbyplanno(request, planno):  # 時程門檻表 計劃號   #只取21天內的， 另外寫一個針對計畫號新增
#
#     df_planno = Plan_erp.objects.get_Plan_byno(planno)
#     df = pd.pivot_table(df_planno, index=['group_text', 'plangroupno_text', 'style_text'],
#                         values=['plandate_date', 'planqty_int'],
#                         aggfunc={'plandate_date': np.min, 'planqty_int': np.sum}, fill_value='')
#
#     df.reset_index(inplace=True)
#     df.columns = [''.join(col).strip().replace('sum', '').replace('amin', '') for col in
#                   df.columns.values]
#     df['ftytext_text'] = df['group_text'].apply(lambda s: s[:1])
#     # 如果計劃號要更新，先刪除原來的計劃號
#     newplannolist = df['plangroupno_text'].tolist()
#
#     proschedule.objects.bulk_create(
#         proschedule(**vals) for vals in df.to_dict('records')
#     )
#
#     a = proschedule.objects.myupdate_prosch(newplannolist)
#     # a =  proschedule.objects.filter(proschedule__in=plangroupno_list].objects.myupdate_prosch()
#
#     context = {"df": df}
#     return render(request, 'pandas.html', context)


# def prdschview(request, fac):  # 計劃號
#     df = pd.DataFrame.from_records(
#         proschedule.objects.filter(ftytext_text=fac, f1_close_date__isnull=True, f2_close_date__isnull=True,
#                                    end_bool=False).values())
#     df1 = df[['id',
#               'group_text',
#               'style_text',
#               'plandate_date',
#               'planqty_int',
#               'plangroupno_text',
#               'f1_plan_date',
#               'f2_plan_date',
#               'f3_plan_date',
#               'f4_plan_date',
#               'f5_plan_date',
#               'f6_plan_date',
#               'f7_plan_date',
#               'f8_plan_date',
#               'f9_plan_date',
#               'f10_plan_date',
#               'f11_plan_date', ]]
#     df2 = df[['id',
#               'group_text',
#               'proctype_text',
#               'plangroupno_text',
#               'f1_close_date',
#               'f2_close_date',
#               'f3_close_date',
#               'f4_close_date',
#               'f5_close_date',
#               'f6_close_date',
#               'f7_close_date',
#               'f8_close_date',
#               'f9_close_date',
#               'f10_close_date',
#               'f11_close_date', ]]
#     df1.rename(columns={'f1_plan_date': 'KHAU_DAU',
#                         'f2_plan_date': 'PL',
#                         'f3_plan_date': 'IN_GC',
#                         'f4_plan_date': 'KC',
#                         'f5_plan_date': 'CL',
#                         'f6_plan_date': 'PC',
#                         'f7_plan_date': 'SO_DO',
#                         'f8_plan_date': 'DO_RUT',
#                         'f9_plan_date': 'BM',
#                         'f10_plan_date': 'CL_VE',
#                         'f11_plan_date': 'PL_VE'}, inplace=True)
#     df2.rename(columns={
#         'proctype_text': 'style_text',
#         'f1_close_date': 'KHAU_DAU',
#         'f2_close_date': 'PL',
#         'f3_close_date': 'IN_GC',
#         'f4_close_date': 'KC',
#         'f5_close_date': 'CL',
#         'f6_close_date': 'PC',
#         'f7_close_date': 'SO_DO',
#         'f8_close_date': 'DO_RUT',
#         'f9_close_date': 'BM',
#         'f10_close_date': 'CL_VE',
#         'f11_close_date': 'PL_VE'}, inplace=True)
#
#     df_all = pd.concat([df1, df2], join="outer", axis=0)
#     df_all.sort_values(by=['group_text', 'id'], inplace=True)
#     df_all.fillna('', inplace=True)
#     df_all.rename(columns={'group_text': 'CHUYEN',
#                            'style_text': 'STYLE',
#                            'plandate_date': 'NGAY_CL',
#                            'planqty_int': 'MT_SL',
#                            'plangroupno_text': '計劃號', }, inplace=True)
#     # df_all = df_all[
#     #     ['CHUYEN', 'STYLE', 'NGAY_CL', 'MT_SL', '計劃號', 'KHAU_DAU', 'PL', 'IN_GC', 'KC', 'CL', 'PC', 'SO_DO', 'DO_RUT',
#     #      'BM', 'CL_VE', 'PL_VE', ]]
#     df_all = df_all[
#         ['CHUYEN', 'STYLE', 'NGAY_CL', 'MT_SL', '計劃號', 'KHAU_DAU', 'PL', 'IN_GC', 'KC', 'CL', 'PC']]
#     context = {"df": df_all}
#     return render(request, 'pandas_sch.html', context)


def check_planprog(request, mon, fac):  # 檢查實際和小排程
    # 1. 取得基準日並轉換月份格式
    dailylastday = DialyFob.objects.get_lastday()
    mon = dailylastday.strftime('%Y%m')  # 更直覺的時間轉字串
    start_3day = dailylastday - timedelta(days=2)

    # ==================== 2. 資料庫撈取 (優化：合併查詢、減少I/O) ====================

    # 撈取 Plan_erp 基礎資料 (涵蓋 planlast 與 plan 的範圍)
    plan_qs = Plan_erp.objects.filter(
        ftyarea_text='PKI',
        planmon_text=mon,
        ftytext_text=fac,
        plandate_date__lte=dailylastday
    ).values('group_text', 'style_text', 'plandate_date').annotate(
        total_qty=Sum("planqty_int", output_field=IntegerField())
    )

    df_plan_raw = pd.DataFrame(list(plan_qs))
    if df_plan_raw.empty:
        # 防呆：若沒資料直接回傳空畫面
        return render(request, 'pandas.html', {"df": pd.DataFrame(), 'factory_list': []})

    # 標準化款式代碼 (一次性處理)
    df_plan_raw['style_text'] = df_plan_raw['style_text'].apply(style2cstyle)

    # 撈取 DialyFob 基礎資料 (包含累計與近3天)
    dialy_qs = DialyFob.objects.filter(
        pmon_str=mon,
        fty_text=fac,
        prod_date__lte=dailylastday
    ).values('group_text', 'style_text', 'prod_date').annotate(
        total_qty=Sum("qty_int", output_field=IntegerField())
    )

    df_dialy_raw = pd.DataFrame(list(dialy_qs))
    df_dialy_raw['style_text'] = df_dialy_raw['style_text'].apply(style2cstyle)

    # ==================== 3. Pandas 資料加工處理 ====================

    # --- [Plan 部分加工] ---
    # 累計排程 (PLANQTY)
    df_plan = df_plan_raw.groupby(['group_text', 'style_text'])['total_qty'].sum().reset_index(name='PLANQTY')

    # 最後一天排程 (lastday, MT)
    df_planlast = df_plan_raw[df_plan_raw['plandate_date'] == dailylastday].copy()
    df_planlast = df_planlast.groupby(['group_text', 'style_text']).agg(
        lastday=('plandate_date', 'max'),
        MT=('total_qty', 'sum')
    ).reset_index()

    # --- [Daily 部分加工] ---
    # 累計實際產量 (QTY)
    df_dialy = df_dialy_raw.groupby(['group_text', 'style_text'])['total_qty'].sum().reset_index(name='QTY')

    # 近3天產量樞紐 (SL#月日)
    df_3day = df_dialy_raw[df_dialy_raw['prod_date'] >= start_3day].copy()
    # 使用 Pandas 內建 dt 轉換時間格式，效能更好
    df_3day['prod_date_str'] = pd.to_datetime(df_3day['prod_date']).dt.strftime('SL#%m%d')

    # 利用 pivot 展開近3天欄位
    df_dialy3day = df_3day.pivot_table(
        index=['group_text', 'style_text'],
        columns='prod_date_str',
        values='total_qty',
        aggfunc='sum',
        fill_value=0
    ).reset_index()

    # ==================== 4. 資料合併與計算 ====================

    # 以 df_planlast 為主體進行 left join
    df = df_planlast.merge(df_dialy3day, on=['group_text', 'style_text'], how='left') \
        .merge(df_plan, on=['group_text', 'style_text'], how='left') \
        .merge(df_dialy, on=['group_text', 'style_text'], how='left')

    # 填補 0 並計算
    df = df.fillna(0)
    df['delayqty'] = df['QTY'] - df['PLANQTY']

    # 1. 調整百分比計算：先算成真正的百分比數字，再轉成字串帶 %
    df['per'] = np.where(df['PLANQTY'] != 0, (df['delayqty'] / df['PLANQTY']) * 100, 0.0)
    df['per'] = df['per'].map(lambda x: f"{x:.2f}%")

    # 排序
    df.sort_values('group_text', inplace=True)

    # 工廠對照表
    factory_list = [
        ('A', 'XUONG A'),
        ('B', 'XUONG B'),
        ('C', 'XUONG C'),
    ]

    # ------------------ 開始動態加工 ------------------

    # 找出所有以 'SL#' 開頭的欄位，並排序找出最後一個（最新的一天）
    sl_columns = sorted([col for col in df.columns if col.startswith('SL#')])

    if sl_columns:
        last_sl_col = sl_columns[-1]  # 這就是最後一個 SL#xxxx 欄位名稱

        # 需求 1: 当最后一个 SL#xxxx 大于等于 MT 时，字体为蓝色，否则为红色
        def format_last_sl(row):
            val = int(row[last_sl_col])
            mt_val = int(row['MT'])

            if val >= mt_val:
                return f'<span class="text-primary fw-bold">{val}</span>'
            else:
                return f'<span class="text-danger fw-bold">{val}</span>'

        # 將最後一個 SL#xxxx 欄位內容替換為帶有顏色標籤的字串
        df[last_sl_col] = df.apply(format_last_sl, axis=1)

    # 需求 3: delay 正数蓝色，负数红字
    df['delayqty_raw'] = df['QTY'] - df['PLANQTY']  # 保留原始數值計算用

    def format_delay(val):
        if val > 0:
            return f'<span class="text-primary">{int(val)}</span>'
        elif val < 0:
            return f'<span class="text-danger">{int(val)}</span>'
        return str(int(val))

    df['delayqty'] = df['delayqty_raw'].apply(format_delay)

    # 需求 2: per 改为 %
    df['per'] = np.where(df['PLANQTY'] != 0, (df['delayqty_raw'] / df['PLANQTY']) * 100, 0.0)
    df['per'] = df['per'].map(lambda x: f"{x:.2f}%")

    # 移除暫存用的計算欄位
    df.drop(columns=['delayqty_raw'], inplace=True)
    context = {"df": df, 'factory_list': factory_list}
    return render(request, 'check_planprog.html', context)


# def check_basedata(request):
#     df_polist = pd.DataFrame.from_records(
#         Polist.objects.all().values('sea_text', 'style_text', 'planfty_text').distinct())
#     # df_poerp = pd.DataFrame.from_records(PO_erp.objects.all().values('season_text', 'style_text'))
#     df_stylefty = pd.DataFrame.from_records(
#         Style_fty.objects.all().values('season_text', 'style_text', 'factoryname_text'))
#     df_fobie = pd.DataFrame.from_records(
#         Style_FOBIE.objects.all().values('season_text', 'style_text', 'ie_float', 'fob_float'))
#
#     df_polist_no = pd.merge(df_polist, df_stylefty, how='left', left_on=['sea_text', 'style_text'],
#                             right_on=['season_text', 'style_text'])
#     df_polist_no = pd.merge(df_polist_no, df_fobie, how='left', left_on=['sea_text', 'style_text'],
#                             right_on=['season_text', 'style_text'])
#     df_polist_no['ie_float'].fillna(0, inplace=True)
#     df_polist_no['check'] = df_polist_no.apply(lambda s: '無IE' if s['ie_float'] == 0 else 's', axis=1)
#     df_polist_no['fob_float'].fillna(0, inplace=True)
#     df_polist_no['check'] = df_polist_no.apply(lambda s: '無FOB' if s['fob_float'] == 0 else s['check'], axis=1)
#     df_polist_no['factoryname_text'].fillna("NONE", inplace=True)
#     df_polist_no['check'] = df_polist_no.apply(lambda s: '無款式檔' if s['factoryname_text'] == 'NONE' else s['check'],
#                                                axis=1)
#
#     POLIST_CHECK = pd.DataFrame()
#     POLIST_CHECK = POLIST_CHECK.append(df_polist_no[(df_polist_no['ie_float'] == 0)])
#     POLIST_CHECK = POLIST_CHECK.append(df_polist_no[(df_polist_no['fob_float'] == 0)])
#     POLIST_CHECK = POLIST_CHECK.append(df_polist_no[(df_polist_no['factoryname_text'] == 'NONE')])
#     context = {"df": POLIST_CHECK}
#     return render(request, 'pandas.html', context)


def sunrise_view(request):
    context = {
        'df': df,
        'chartdata': chartdata,
        'chartlabels': chartlabels,
        'chart_url': chart_url,
        # 新增以下三個按鈕的 URL
        'url_suna': reverse('pkiapp:SUNRISE', args=['SUNA']),
        'url_sunb': reverse('pkiapp:SUNRISE', args=['SUNB']),
        'url_sunc': reverse('pkiapp:SUNRISE', args=['SUNC']),
    }
    return render(request, 'sunrise4.html', context)


def SUNRISE(request, constr):
    q = Basedata.objects.filter(myname=constr)  # 鏈接的串
    chart_url = Basedata.objects.filter(myname=constr + 'CHART')[0].mydesc
    link = q[0].mydesc

    df, df_rack = gensunrise(link, constr.replace('SUN', ''))

    chartlabels = []
    labels = df.columns.values.tolist()

    for x in labels:
        if x.isdigit():
            chartlabels.append(x)

    chartdata = []
    for id, item in df.iterrows():
        sublist = [['date', 'cmt']]
        for i in chartlabels:
            sublist.append([i, item[i]])
        chartdata.append(sublist)

    factory_list = [
        ('SUNA', 'XUONG A'),
        ('SUNB', 'XUONG B'),
        ('SUNC', 'XUONG C'),
        # ('LNN_A', 'XUONG LA'),
    ]
    context = {"df": df, 'constr':constr,'factory_list': factory_list, 'chartdata': chartdata, 'chartlabels': chartlabels,
               'chart_url': chart_url,
                }
    return render(request, 'sunrise4.html', context)


def SUNRISE2(request, constr):
    # q = Basedata.objects.filter(myname=constr)
    chart_url = Basedata.objects.filter(myname=constr + 'CHART')[0].mydesc
    # A=>XA, B=>XB,C=>XC
    df = pd.DataFrame.from_records(Group.objects.filter(catolog_text='WORKLINE', dept_text=constr.replace("SUN", ""),
                                                        sunriseline_text__regex=r'.{3}.*').values("sunriseline_text",
                                                                                                  "name"))
    # df = pd.DataFrame.from_records(Group.objects.filter(catolog_text='WORKLINE', dept_text=constr[-1],
    #                                                     sunriseline_text__regex=r'.{3}.*').values("sunriseline_text",
    #                                                                                               "name"))
    context = {"df": df, 'link': chart_url}
    return render(request, 'sunrise2.html', context)


def SUNRISE3(request):
    chart_url_df = pd.DataFrame.from_records(
        Basedata.objects.filter(myname__endswith='CHART').values("myname", "mydesc"))
    # chart_url_df["dept_text"] = chart_url_df["myname"].apply(lambda s: "X" + s[3:4])
    chart_url_df["dept_text"] = chart_url_df["myname"].apply(lambda s: s[3:4])
    df = pd.DataFrame.from_records(
        Group.objects.filter(catolog_text='WORKLINE', sunriseline_text__regex=r'.{3}.*').values("sunriseline_text",
                                                                                                "dept_text", "name"))
    df = pd.merge(df, chart_url_df, on=["dept_text"], how="left")
    # print(df.head(20))
    context = {"df": df}
    return render(request, 'sunrise3.html', context)


def SUNRISETTL(request):  # 不使用
    constr = 'SUNB'
    q = Basedata.objects.filter(myname=constr)  # 鏈接的串
    link = q[0].mydesc

    df, df_rack = gensunriseTTL(link, constr.replace('SUN', ''))
    print(df)
    context = {"df": df}
    return render(request, 'sunriseTTL.html', context)


# def ajax_demo1(request):
#     return render(request, "test.html")
#
#
# def ajax_add(request):
#     i1 = int(request.GET.get("i1"))
#     i2 = int(request.GET.get("i2"))
#     ret = i1 + i2
#     print(ret, 'dddddddddddddddddddddddddddddddddddddddddddddd')
#     return JsonResponse(ret, safe=False)
#
#
def dashbaorad26(request):
    print('text.........................................')
    # 數據在VIEWS_JSON裏
    # 改三个厂
    # HANGINGLINES = Basedata.objects.filter(myname__startswith='SUN', para1='WORKLINE')  # 鏈接的串
    # for LINE in HANGINGLINES:
    #     link = LINE.mydesc
    #     fac = LINE.myname.replace('SUN', '')
    #     df = gensunrisehour(link, fac)
    return render(request, "dashboard2.html")


def poster_studio(request):
    return render(request, 'posters/studio.html', {'initial_data': initial_data})


def query_order(request):
    data = request.POST  # 获取 bootstrap-table post请求的数据，直接POST获取！

    lastday = DialyFob.objects.get_lastday() + timedelta(days=-360)
    queryResult = DialyFob.objects.filter(fty_text=data['FAC'], hour_int__gt=0, prod_date__gte=lastday, ).values(
        'fty_text',
        'prod_date').annotate(
        FOB=Sum("fob_float"), CMT=Sum("cmt_float"), QTY=Sum("qty_int"),
        HRS=Sum("hour_int"), CMT_H=Sum("cmt_float") / Sum("hour_int"), )
    if queryResult == 0:
        return HttpResponse('0')

    elif queryResult == -1:
        return HttpResponse('-1')

    else:
        '''服务端分页时，前端需要传回：limit（每页需要显示的数据量），offset（分页时 数据的偏移量，即第几页）'''
        '''mysql 利用 limit语法 进行分页查询'''
        '''服务端分页时，需要返回：total（数据总量），rows（每行数据）  如： {"total": total, "rows": []}'''
        returnData = {"rows": []}  #########非常重要############
        # with open("slg/others/country", "r") as f:
        #     datas = json.loads(f.read())  # 直接读出来，是dic对象，用key，value获取。。。上面的是转换为 对象了，可以用 “.” 获取
        # '''遍历 查询结果集'''
        for results in queryResult:
            '''遍历 country.json 输出 订单状态'''
            # for data in datas['order']:
            #     if data['stateNum'] == str(results['purchasestate']):
            #         orderStateResult = data['stateResult']
            #
            # '''遍历 country.json 输出 国家名称'''
            # for data in datas['country']:
            #     if data['shorthand'] == results['countrycode']:
            #         countryName = data['name']

            returnData['rows'].append({
                "group_text": results['group_text'],
                "登數日期": results['登數日期'],
                "STYLE": results['STYLE'],
                "TEST": "NORMAN",
                "qty_int": str(results['qty_int']),
                # "PurchaseState": orderStateResult,
                # "PurchaseTime": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.gmtime(results['purchasetime'])),  #将 时间戳 转换为 UTC时间
                # "AccountId": results['accountid'],
                # "CountryCode": countryName
            })
        # 最后用dumps包装下，json.dumps({"rows": [{"gameorderid": 1}, {"gameorderid": 22}]})
        return HttpResponse(json.dumps(returnData))


# 查询订单
# def db_queryOrder(data):
#     ''' 充值时间 '''
#     rechargeStartTime = toTimeStamp(data['rechargeStartTime'])
#     rechargeEndTime = toTimeStamp(data['rechargeEndTime'])
#     result = db.TbBills.objects.filter(purchasetime__gte=rechargeStartTime, purchasetime__lte=rechargeEndTime).values()    #### 一定要获取它的 Fields 数据！#####
#     ''' 区服 '''
#     if data['zoneID']:
#         result = result.filter(zoneid=data['zoneID'])
#     ''' 充值金额 '''
#     if data['rechargeStartMoney'] and data['rechargeEndMoney']:
#         result = result.filter(priceamount__gte=rechargeStartMoney, priceamount__lte=rechargeEndMoney)
#
#     try:
#
#         if result.count() == 0:
#             return 0
#
#         else:
#             return result
#
#     except BaseException:
#         print(traceback.format_exc())
#         return -1


# 格式化时间（UTC） --> struct_time(时间元祖) --> 时间戳 转换方法
def toTimeStamp(times):
    structTime = time.strptime(times, "%Y-%m-%d %H:%M:%S")
    timeStramp = time.mktime(structTime)
    return timeStramp


def ERP_newstyle(request):
    # 找出POLIST中的最早日期
    lastdate = Polist.objects.filter(bulk_text='實際單').aggregate(min('crd_date'))
    # 找出ERP3 對應的訂單，沒有同款的款號
    # 在POLIST 中找出實際單，全沒有廠區
    q = PO_erp.objects.filter(Similar_text='').values('season_text', 'season_text').distinct()
    STYLE_LIST = Polist.objects.filter(bulk_text='實際單', planfty_text='TBA').values('sea_text',
                                                                                      'style_text').distinct()
    # 從款式廠區列出這些款號的資讀
    data = pd.DataFrame.from_records(Style_fty.objects.filter(season_text__in=STYLE_LIST.values_list('sea_text'),
                                                              style_text__in=STYLE_LIST.values_list('style_text')))
    # 導出文件

    return HttpResponse('0')


# def copytostyleseason(request, ct, ids):
#     styleid = ids.split(',')
#     data = pd.DataFrame.from_records(Style_fty.objects.filter(id__in=styleid).values())
#     if request.method == "POST":
#         form = ChooseSeason_Form(request.POST)
#         if form.is_valid():
#             # 这样子写有时会取不到cleaned_data属性值，原因定义自定义的清洗函数对某些字段进行清洗后，该字段将会从cleaned_data属性中删除
#             season = form.cleaned_data["season_choice"]
#             data.drop('id', inplace=True, axis=1)
#             data['season_text_id'] = season
#
#             Style_fty.objects.bulk_create(
#                 Style_fty(**vals) for vals in data.to_dict('records')
#             )
#
#             context = {'form': form, 'df': data}
#     else:
#         form = ChooseSeason_Form()
#         context = {'form': form, "df": data}
#
#     return render(request, 'prdcopytostyle.html', context)


def showkpi(request, catolog, dept, lt, showdetail):
    # DEFALSE
    dataurl = reverse('pkiapp:json_showkpi', kwargs={'catolog': catolog,
                                                     'dept': dept,
                                                     'lt': lt,
                                                     'showdetail': showdetail})

    if request.method == "POST":
        form = Gen_showkpi_Form(request.POST)
        if form.is_valid():
            dataurl = reverse('pkiapp:json_showkpi', kwargs={'catolog': form.cleaned_data["catolog_choice"],
                                                             'dept': form.cleaned_data["dept_choice"],
                                                             'lt': form.cleaned_data["lt_int"],
                                                             'showdetail': form.cleaned_data["detail_boot"]})

    else:
        form = Gen_showkpi_Form()
    context = {'form': form, 'dataurl': dataurl, }
    return render(request, 'showallkpi.html', context)


# 展示大促日历表
def calendar(request, fac):  # 轉款日曆表
    now = datetime.today()
    # if fac == 'ALL':
    #     fac = FAC_ALL
    fac = get_faclist(fac)
    # all_events = Events.objects.all().filter(Q(factoryname_text_id__in=fac) & (Q(start_date__week_day__gte=datetime.today().weekday()) | Q(
    #     start_date__month__gte=datetime.today().month))).order_by('start_date','factoryname_text')

    # 12月會有問題，不能用MONTH GTE
    all_events = Events.objects.all().filter(
        Q(factoryname_text_id__in=fac) & Q(start_date__gte=datetime(now.year, now.month, 1))).order_by('-start_date',
                                                                                                       'factoryname_text')

    events_mon = Events.objects.all().filter(
        Q(factoryname_text_id__in=fac) & Q(start_date__gte=datetime(now.year, now.month, 1))).values(
        'factoryname_text', 'styleco_text').annotate(QTY=Count("group_text")).order_by('factoryname_text')
    context = {
        "events": all_events, 'events_mon': events_mon,
    }

    return render(request, 'prd_calendar.html', context)


def playpic(request, filename):
    filepath = os.path.join(settings.MEDIA_ROOT, 'meeting/')
    data = pd.read_excel(filepath + filename, sheet_name=0, header=0, index_col=None, na_values=['NA'])
    context = {"df": data}
    return render(request, 'playpic.html', context)


@csrf_exempt
def scanqrcode(request):
    """
    跟踪匿名用户访问次数的视图函数。
    """
    if not request.session.session_key:
        # 如果用户没有会话 ID，创建一个新的
        request.session.create()

    visit_count = request.session.get('anonymous_visit_count', 0)
    visit_count += 1
    request.session['anonymous_visit_count'] = visit_count

    context = {
        'visit_count': visit_count,
        'session_key': request.session.session_key,
    }
    return render(request, 'qrcode3.html', context)


@csrf_exempt
def scanqrcoderesult(request):
    """處理前端發送的多個 QR 碼數據"""
    if request.method != 'POST':
        return JsonResponse({'status': '錯誤', 'message': '僅支援 POST 請求'}, status=405)
    if request.method == 'POST':
        qr_codes_json = request.POST.get('qr_codes')
        # 解析 JSON 格式的 QR 碼列表
        qr_codes_json = json.loads(request.POST.get('qr_codes', '[]'))
        device_name = request.POST.get('device_name', '未知設備')
        session_key = request.POST.get('session_key', '未知')
        print('scanqrcoderesult', device_name)
        if qr_codes_json:
            print(f'nqrcoderesult:session_key {session_key}', )
            try:
                for item in qr_codes_json:
                    print(item)
                # 在這裡加入邏輯，例如查詢資料庫
                valid_codes = []
                invalid_codes = []
                if True:
                    valid_codes.append(qr_code)
                else:
                    invalid_codes.append(qr_code)

                message = f"有效 QR 碼: {len(valid_codes)} 個, 無效 QR 碼: {len(invalid_codes)} {device_name}個"
                return JsonResponse({'status': '成功', 'message': message})
            except json.JSONDecodeError:
                return JsonResponse({'status': '錯誤', 'message': 'QR 碼數據格式錯誤'})
        else:
            return JsonResponse({'status': '錯誤', 'message': '未提供 QR 碼數據'})
    return JsonResponse({'status': '錯誤', 'message': '無效請求'})


def print_fgood(request):
    efficiency_data = [
        {"時均": "6.5", "效率": "91%"}, {"時均": "6.0", "效率": "84%"},
        {"時均": "5.5", "效率": "77%"}, {"時均": "5.0", "效率": "70%"},
        {"時均": "4.5", "效率": "63%"}, {"時均": "4.0", "效率": "56%"},
        {"時均": "3.5", "效率": "49%"}, {"時均": "3.0", "效率": "42%"},
        {"時均": "2.5", "效率": "35%"},
    ]
    learning_data = [
        {"IE": "<0.5", "值": "7"}, {"IE": "0.5 - 1.5", "值": "8"}, {"IE": ">1.5", "值": "12"},
    ]
    type_data = [
        {"类型": "NIK", "效率": "70%"}, {"类型": "TNF", "效率": "80%"}, {"类型": "特别", "效率": "55%"},
    ]
    context = {
        "efficiency_data": efficiency_data,
        "learning_data": learning_data,
        "type_data": type_data,
    }
    return render(request, 'dashboard.html', context)


# @require_POST
def generate_pdf(request):
    # 獲取前端傳來的選中記錄 ID
    selected_ids = request.POST.getlist('selected_ids')
    if not selected_ids:
        return HttpResponse("請選擇至少一條記錄", status=400)

    # 查詢選中的記錄
    selected_records = Efficiency.objects.filter(id__in=selected_ids)

    # 按類別分組數據
    efficiency_data = []
    learning_data = []
    type_data = []
    for record in selected_records:
        if record.category == "時均":
            efficiency_data.append({"時均": record.time_avg, "效率": record.efficiency})

    # 創建 PDF
    doc = fitz.open()
    page = doc.new_page()
    p = fitz.Point(50, 50)

    # 添加標題
    page.insert_text(p, "效率報告", fontsize=14, fontname="helv", fontweight="bold")
    p.y += 30

    # 效率表 (時均)
    if efficiency_data:
        page.insert_text(p, "效率表 (時均)", fontsize=12)
        p.y += 20
        col_width = 50
        row_height = 20
        headers = ["時均"] + [item["時均"] for item in efficiency_data]
        for i, header in enumerate(headers):
            page.insert_text(fitz.Point(p.x + i * col_width, p.y), header, fontsize=10)
        p.y += row_height
        page.insert_text(fitz.Point(p.x, p.y), "效率", fontsize=10)
        for i, item in enumerate(efficiency_data):
            page.insert_text(fitz.Point(p.x + (i + 1) * col_width, p.y), item["效率"], fontsize=10)
        p.y += row_height * 2

    # 保存 PDF
    pdf_bytes = doc.write()
    doc.close()

    # 返回 PDF 響應
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="efficiency_report.pdf"'
    return response


def resize_pic(request, old, new):
    return


def list_files_pathlib(directory, pre, ext):
    return [str(file) for file in Path(directory).iterdir() if
            file.is_file() and file.name.startswith(pre) and file.name.endswith(ext)]


def mulfiles(request):
    result = {}
    if request.method == 'POST':
        # request.POST属性里放着user与pwd用户输入的值
        # <QueryDict: {'csrfmiddlewaretoken': ['YAD39hpTY5mKmgNpgkscCS03avYij1KAwvc2X4zLYolsSBUmyr2VBA7oHiI9lRAS'], 'user': ['whw'], 'pwd': ['123']}>
        # 我们想获取用户输入的数据可以在request.POST中获取
        # print(request.POST)

        # request.FILES中放着我们上传的文件
        # <MultiValueDict: {'files': [<InMemoryUploadedFile: git常用命令.png (image/png)>, <InMemoryUploadedFile: readme模板.md (text/x-markdown)>]}>
        # 上传文件的处理在request.FILES中处理
        # print(request.FILES)
        ##通过getlist方法获取多个文件进行操作
        UUID4 = '{}'.format(uuid.uuid4())
        temp_pdf_dir = os.path.join(settings.TEMP_IMAGE_DIR, UUID4)
        os.makedirs(temp_pdf_dir)
        obj_list = request.FILES.getlist('pdf_files')
        for pdffiles in obj_list:
            # file.name获取文件名
            pdffile = os.path.join(temp_pdf_dir, pdffiles.name)
            # file.size获取文件大小～～这里也可以用的chunks()方法做～
            file_size = pdffiles.size
            with open(pdffile, 'wb') as f:
                while file_size > 1024:
                    data = pdffiles.read(1024)
                    f.write(data)
                    file_size -= 1024
                else:
                    data = pdffiles.read()
                    f.write(data)

            # 展開所有的圖片
            pdf2image1(pdffile, os.path.join(settings.TEMP_IMAGE_DIR), UUID4)
            # 自定議函數，列出所有的文件，這裏的文件會造成重複
            pngfiles = list_files_pathlib(settings.TEMP_IMAGE_DIR, UUID4, '.jpg')
            # files = os.path.basename(settings.TEMP_IMAGE_DIR)
            # files = str(file) for file in Path(directory).iterdir() if file.is_file()
            # files = [name for name in os.listdir(settings.TEMP_IMAGE_DIR) if name.endswith('.png')]
            # files = list(filter(lambda x: '.png' in x, files))
            # for root, dir, files in os.walk(settings.TEMP_IMAGE_DIR):
            #     for filename in files:
            #         if filename.endswith(".png"):
            #             print(filename,'OK')

            if pngfiles:
                image_url_list = []
                for file_name in pngfiles:
                    # image_url_list.append(handle_uploaded_file(os.path.join(files.get(file_name))))  # 处理上传文件
                    image_url_list.append(
                        # handle_pngfile(os.path.join(settings.TEMP_IMAGE_DIR, file_name)))  # 处理上传文件
                        handle_pngfile(os.path.join(file_name)))  # 处理上传文件
                result = {'msg': 'success', "image_list": image_url_list, }
            else:
                result = {'msg': 'failed', "image_url_list": []}
        return HttpResponse(
            json.dumps(result, ensure_ascii=False))  # , content_type="application/json,charset=utf-8"))  # 返回json


# from django.views.decorators.csrf import csrf_exempt

def handle_pngfile(file):
    # 分割文件名，提取拓展名

    extension = os.path.splitext(file)
    dir = os.path.split(file)[0]
    # 使用uuid4重命名文件，防止重名文件相互覆盖
    # 注意首先在项目的根目录下新建media/tempimg，或者自己使用python代码创建目录
    file_name = '{}{}'.format(uuid.uuid4(), extension[1])
    with open(file, 'rb') as fda:
        with open(settings.TEMP_IMAGE_DIR + file_name, 'wb') as fdb:
            shutil.copyfileobj(fda, fdb, length=64 * 1024 * 1)
    # return os.path.join(settings.WEB_HOST_MEDIA_URL, file_name)
    return os.path.join(file_name)


def handle_uploaded_file(file):
    # 分割文件名，提取拓展名
    extension = os.path.splitext(file.name)
    # 使用uuid4重命名文件，防止重名文件相互覆盖
    # 注意首先在项目的根目录下新建media/tempimg，或者自己使用python代码创建目录
    file_name = '{}{}'.format(uuid.uuid4(), extension[1])
    with open(settings.TEMP_IMAGE_DIR + file_name, 'wb+') as destination:
        for chunk in file.chunks():  # 防止文件太大导致内存溢出
            destination.write(chunk)
    # 返回图片的URL
    return os.path.join(settings.WEB_HOST_MEDIA_URL, file_name)


def upload_temp_image(request):
    result = {}
    if request.method == 'POST':
        files = request.FILES
        if files:
            image_url_list = []
            for file_name in files:
                # image_url_list.append(files.get(file_name))  # 处理上传文件
                image_url_list.append(handle_uploaded_file(files.get(file_name)))  # 处理上传文件
            result = {'msg': 'success', "image_list": image_url_list, }
        else:
            result = {'msg': 'failed', "image_list": []}

        return HttpResponse(
            json.dumps(result, ensure_ascii=False))  # , content_type="application/json,charset=utf-8")  # 返回json


@csrf_exempt
def add_PO_outsourcing(request):
    if request.method == "POST":
        data = json.loads(request.body)
        FMaterial_date = data['FMaterial_date']
        if FMaterial_date == '':
            FMaterial_date = datetime.strftime(datetime.today() + timedelta(90), '%m/%d/%y')
        # print('add_PO_outsourcing', FMaterial_date)
        item = PO_outsourcing(
            buy_text=data['buy_text'], style_text=data['style_text'],
            mpo_text=data['mpo_text'],
            poqty_int=int(data['poqty_int'].replace(",", "")),
            pocrd_date=datetime.strptime(data['pocrd_date'], '%m/%d/%y'),
            ftyname_text=data['ftyname_text'],
            fab_date=datetime.strptime(FMaterial_date, '%m/%d/%y'), )
        item.save()  # 就剩餘這裏了

        return JsonResponse({'status': 'success', 'item_id': item.style_text})
    return JsonResponse({'status': 'failed'}, status=400)


@csrf_exempt
def add_POOA(request):
    if request.method == "POST":
        data = json.loads(request.body)
        # 日期字段不能為空
        # FMaterial_date = data['FMaterial_date']
        # if FMaterial_date=='':
        #     FMaterial_date=datetime.strftime(datetime.today() + timedelta(90),'%m/%d/%y')
        print('add_POOA', )
        item = PO_OA(
            oa_mpo_text=data['oa_mpo_text'],
            oa_cpo_text=data['oa_cpo_text'],
            oa_col_text=data['oa_col_text'],
            oa_size_text=data['oa_size_text'],
            adjust_qty_int=data['adjust_qty_int'],
        )
        print('add_POOA', item)
        item.save()  # 就剩餘這裏了
        return JsonResponse({'status': 'success', 'cpo': item.oa_cpo_text})
    return JsonResponse({'status': 'failed'}, status=400)


class StyleExcelUploadView(View):  # UPLOAD STYLE IE
    def get(self, request):
        return render(request, 'upload_styleie.html')

    def post(self, request):
        style_text = request.POST.get('style_text', '').strip()
        excel_file = request.FILES.get('excel_file')

        # 安全檢查
        if not style_text or not excel_file:
            messages.error(request, "STYLE NO IS BLANK, UPLOAD Excel FILE。")
            return render(request, 'upload_styleie.html')

        # 2. 檢查資料庫是否存在該款號
        style_exists = Style_FOBIE.objects.filter(style_text=style_text).exists()
        if not style_exists:
            messages.error(request, f"CAN'T FIND：{style_text}，PLEASE RECHECK。")
            return render(request, 'upload_styleie.html')

        # 1. 定义多语言到标准英文（或你习惯的命名）的映射字典
        COLUMN_MAPPING = {
            # 工区 对应的各种语言可能
            '工區': '工區', '大段': '大段', '標準秒數': '標準秒數',
            # 标准秒数 对应的各种语言可能
            'ĐẠI TRÀ': '大段', 'TÊN TRÀ':'大段','% TỔN THẤT TIÊU CHUẨN': '標準秒數',
            'TÊN QUY TRÌNH': 'NAME', 'MÃ SỐ QUY TRÌNH': 'OP', 'MÁY MÓC': 'MACHINE'
        }

        try:
            # 3. 讀取 Excel 內容到 Pandas DataFrame
            # 支援 .xls 與 .xlsx
            # df = pd.read_excel(excel_file, header=1)
            # AUTO READ
            df = read_excel_auto_header(
                excel_file,
                COLUMN_MAPPING,
            )

            # 3. 彻底清洗表头（防止因为前后空格导致匹配失败）
            df.columns = df.columns.astype(str).str.strip()
            # 4. 使用 rename 转换表头，errors='ignore' 表示如果没匹配到就不管它
            df = df.rename(columns=COLUMN_MAPPING)

            # 檢查必要欄位是否存在
            required_columns = ['工區', '大段', '標準秒數']  # 'DEPT',
            if not all(col in df.columns for col in required_columns):
                messages.error(request, f"Excel must include columns: {', '.join(required_columns)}")
                return render(request, 'upload_styleie.html')

            # 清理欄位名稱與數值的空白
            df['工區'] = df['工區'].astype(str).str.strip()
            # df['DEPT'] = df['DEPT'].astype(str).str.strip()
            df['標準秒數'] = pd.to_numeric(df['標準秒數'], errors='coerce').fillna(0)

            # 4. 按「工區」分類到新欄位 "fieldname"
            # 這裡定義對應關係（可根據實際需求調整對應值，如 '7.0', '7' 等字串處理）
            def mapping_fieldname(row):
                work_area = row['工區']
                section = row['大段']  # 取得大段的數值

                # 範例邏輯：您可以根據實際的業務規則修改這裡的 if-else 條件
                # 工區8是組合區，有打結，充絨，整燙，要分開
                # 這裡假設 工區在 7,8,9 且大段符合特定條件時歸類為 ie_float
                if work_area in ['7', '8', '9', '7.0', '8.0', '9.0']:

                    if work_area in ['8', '8.0'] and section in ['S', '充絨 Isi bulu']:
                        return 'DownM_int'
                    return 'ie_float'
                elif work_area in ['2', '2.0']:
                    return 'trim_int'
                elif work_area in ['3', '3.0']:
                    return 'CuttingM_int'
                elif work_area in ['4', '4.0'] and section in [ 'I','K','轉印 Emboss']:
                    return 'HT_int'
                elif work_area in ['4', '4.0'] and section in [ 'N','鐳射 Laser']:
                    return 'laser_int'
                elif work_area in ['4', '4.0'] and section in [ 'J','']:
                    return 'EmbM_int'
                elif work_area in ['4', '4.0'] and section in [ 'M','Bonding','補壓機 bemis']:
                    return 'BONDING_int'
                elif work_area in ['5', '5.0', '15', '15.0']:
                    return 'SpecialM_int'
                elif work_area in ['6', '6.0'] and section in [ 'H','大單頭機 Mesin besar']:
                    return 'TemplateM_l_int'
                elif work_area in ['6', '6.0'] and section in [ 'T','小模板 Mika kecil']:
                    return 'TemplateM_s_int'
                else:
                    return 'Other'

            # DownM_int = models.IntegerField(default=0, null=True, verbose_name='充絨秒數')

            # df['fieldname'] = df['工區'].apply(mapping_fieldname)
            df['fieldname'] = df.apply(mapping_fieldname, axis=1)
            # 5. 按 DEPT 與 fieldname 統計「標准秒數」的總和
            # （若您的目標是按這兩個維度聚合，使用 groupby 加總）
            summary_df = df.groupby(['fieldname'])['標準秒數'].sum().reset_index()

            # 6. 更新到 Style_FOBIE 資料庫
            # 根據需求：ie_float = 對應 "ie_float" 的標準秒數，CuttingM_int = 對應 "CuttingM" 的標準秒數
            # 這裡假設您是想更新特定 DEPT 條件下，或是該款號整體的欄位。
            # 以下範例為「更新該款號符合條件的統計值」：

            update_fields = {}

            # 從整理好的 summary_df 中提取數值
            for _, row in summary_df.iterrows():
                f_name = row['fieldname']
                seconds = row['標準秒數']

                if f_name != 'Other':
                    update_fields[f_name] = seconds

                # if f_name == 'ie_float':
                #     update_fields['ie_float'] = seconds
                # elif f_name == 'CuttingM':
                #     update_fields['CuttingM_int'] = seconds

            if update_fields:
                # 執行資料庫更新
                Style_FOBIE.objects.filter(style_text=style_text).update(**update_fields)
                messages.success(request, f"STYLE {style_text} UPDATE OK！")  # fields: {update_fields}")
            else:
                messages.warning(request, f"STYLE {style_text} CHECKED，Excel not include data。")

        except Exception as e:
            messages.error(request, f"ERROR: {str(e)}")

        return render(request, 'upload_styleie.html')


class CrosstabView(View):
    def get(self, request):
        products = Product.objects.all()
        sizes = SizeInventory.objects.values('size').distinct()

        # 建立交叉表數據
        crosstab_data = {}
        for product in products:
            product_sizes = SizeInventory.objects.filter(product=product)
            crosstab_data[product.name] = {
                size['size']: next((item.quantity for item in product_sizes if item.size == size['size']), 0)
                for size in sizes
            }

        context = {
            'products': products,
            'sizes': sizes,
            'crosstab_data': crosstab_data
        }
        return render(request, 'crosstab/edit.html', context)

    def post(self, request):
        # 處理表單提交的更新
        product_id = request.POST.get('product_id')
        size = request.POST.get('size')
        quantity = request.POST.get('quantity')

        size_inventory, created = SizeInventory.objects.get_or_create(
            product_id=product_id,
            size=size,
            defaults={'quantity': quantity}
        )

        if not created:
            size_inventory.quantity = quantity
            size_inventory.save()

        return JsonResponse({'status': 'success'})


class StyleSizeMatrixView(View):
    template_name = 'CROSSTABLE2.html'

    def get(self, request):
        sizes = PO_erp.objects.filter(mpo_text='MNIK2304-0153R').values('size_text').distinct()
        cols = PO_erp.objects.filter(mpo_text='MNIK2304-0153R').values('col_text').distinct()
        unique_instances_queryset = PO_erp.objects.filter(mpo_text='MNIK2304-0153R').values('size_text',
                                                                                            'col_text').annotate(
            min_pk=Min('pk')).values('min_pk')
        unique_pks = [item['min_pk'] for item in unique_instances_queryset]
        matrix = PO_erp.objects.filter(pk__in=unique_pks)
        # matrix = PO_erp.objects.filter(mpo_text='MNIK2304-0153R').distinct('size_text', 'col_text')
        matrix_dict = {
            f"{item.col_text}_{item.size_text}": 0
            for item in matrix
        }

        context = {
            'cols': cols,
            'sizes': sizes,
            'matrix': matrix_dict,
        }
        print(context)
        return render(request, self.template_name, context)

    def post(self, request):
        styles = Style.objects.all()
        sizes = Size.objects.all()

        for style in styles:
            for size in sizes:
                value = request.POST.get(f'matrix_{style.id}_{size.id}')
                if value is not None:
                    try:
                        value = float(value)
                        matrix_item, created = StyleSizeMatrix.objects.get_or_create(
                            style=style,
                            size=size,
                            defaults={'value': value}
                        )
                        if not created:
                            matrix_item.value = value
                            matrix_item.save()
                    except ValueError:
                        messages.error(request, f'無效的數值: {value}')
                        return redirect('matrix-view')

        messages.success(request, '矩陣數據已成功保存')
        return redirect('matrix-view')

# 派工單進度 #####################################################################
def work_order_list_view(request):
    """頁面渲染：將分廠清單傳遞至前端模板"""
    # 依據條件篩選出所屬為 'PKI' 的分廠名稱清單
    fty_list = list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))

    context = {
        'fty_list': fty_list
    }
    return render(request, 'work_order_list.html', context)
def latest_status_subquery(process):
    return Subquery(
        DocumentStatusLog.objects.filter(
            doc_type='WORKORDER',
            process=process,
            doc_no=OuterRef('work_order_no')
        ).order_by('-changed_at').values('status')[:1]
    )
# 复制这个可以收主副料使用，现在是这个是入库结案
def get_work_order_data(request):
    """提供給 Bootstrap Table 的 JSON 資料介面"""
    # 1. 獲取篩選參數
    ftyname = request.GET.get('ftyname_text', '').strip()
    work_order_no = request.GET.get('work_order_no', '').strip()
    style = request.GET.get('style_text', '').strip()
    mpo = request.GET.get('mpo_text', '').strip()
    create_start_str = request.GET.get('create_start', '')
    material_start_str = request.GET.get('material_start', '')
    status_filter = request.GET.get('status_filter', 'PENDING').strip()
    show_pending_ware = request.GET.get('w_pending') == "true"
    show_pending_fab = request.GET.get('f_pending') == "true"
    show_pending_trim = request.GET.get('a_pending') == "true"

    # 日期參數處理
    default_start_date = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    planstart_date_str = request.GET.get('planstart_date', default_start_date)

    filters = {}
    if create_start_str:
        # 如果前端有傳值，就用前端選擇的日期
        filters['created_date__gte'] = create_start_str
    else:
        # 💡 關鍵：如果前端沒有傳值（代表網頁初次打開），預設只查 60 天內的工單
        default_create_date = datetime.now() - timedelta(days=60)
        filters['created_date__gte'] = default_create_date.strftime('%Y-%m-%d')

    if material_start_str and (show_pending_fab or show_pending_trim):
        # 如果前端有傳值，就用前端選擇的日期
        filters['material_date__gte'] = material_start_str
    # else:
    #     # 💡 關鍵：如果前端沒有傳值（代表網頁初次打開），預設只查 60 天內的工單
    #     default_material_date = datetime.now() - timedelta(days=7)
    #     filters['material_date__gte'] = default_material_date.strftime('%Y-%m-%d')

    if ftyname:
        filters['ftyname_text'] = ftyname
    if work_order_no:
        filters['work_order_no'] = work_order_no
    if style:
        filters['style_text__contains'] = style
    if mpo:
        filters['mpo_text__contains'] = mpo

    ware_exists = Exists(
        DocumentStatusLog.objects.filter(
            doc_type='WORKORDER',
            process='PRODUCTION',
            doc_no=OuterRef('work_order_no')
        )
    )
    fab_exists = Exists(
        DocumentStatusLog.objects.filter(
            doc_type='WORKORDER',
            process='FABDATE',
            doc_no=OuterRef('work_order_no')
        )
    )

    trim_exists = Exists(
        DocumentStatusLog.objects.filter(
            doc_type='WORKORDER',
            process='TRIMDATE',
            doc_no=OuterRef('work_order_no')
        )
    )
    DEFAULT_BLANK_DATE = date(2099, 12, 31)

    # ==========================================
    # 1. 撈取基礎數據 (不帶日期 filter),問題太多筆了，應該加CREATE DATE
    # ==========================================
    # 接下來執行原本的查詢，此時資料庫只會掃描最近 3 個月的資料，速度極快！
    # db_rows = work_order.objects.filter(**filters).values(
    #     'ftyname_text', 'work_order_no', 'group_text', 'style_text',
    #     'material_date','planstart_date', 'planend_date', 'orderqty_int', 'qcqty_int', 'goodqty_int'
    # ).annotate(
    #     current_status=latest_status_subquery('PRODUCTION'),
    #     Fstatus=latest_status_subquery('FABDATE'),
    #     Astatus=latest_status_subquery('TRIMDATE'),
    # )
    db_rows = work_order.objects.filter(**filters).values(
        'ftyname_text', 'work_order_no', 'group_text', 'style_text',
        'material_date', 'planstart_date', 'planend_date', 'orderqty_int', 'qcqty_int', 'goodqty_int'
    ).annotate(
        current_status=latest_status_subquery('PRODUCTION'),
        w_status=ware_exists,
        f_status=fab_exists,
        a_status=trim_exists
    )

    if not show_pending_ware:
        db_rows = db_rows.filter(w_status=False)

    q = Q()

    if show_pending_fab:
        q |= Q(f_status=False)

    if show_pending_trim:
        q |= Q(a_status=False)

    if q:
        db_rows = db_rows.filter(q)

    # ==========================================
    # 2. 精準熔煉合併 (💡 核心修改：取 MIN & MAX 時排除 2099)
    # ==========================================
    merged_data = {}

    for row in db_rows:
        unique_key = f"{row['work_order_no']}_{row['group_text']}"

        # 預先取出這一行的日期
        row_start = row['planstart_date']
        row_end = row['planend_date']

        if unique_key not in merged_data:
            # 第一次遇到這張工單，建立基準點
            merged_data[unique_key] = {
                'ftyname_text': row['ftyname_text'],
                'work_order_no': row['work_order_no'],
                'group_text': row['group_text'],
                'style_text': row['style_text'],
                'material_date': row['material_date'],
                # 💡 防呆：如果第一筆偏偏是 2099，先給 None，後面迴圈遇到真實數據會覆蓋它
                'min_planstart': row_start if row_start != DEFAULT_BLANK_DATE else None,
                'max_planend': row_end if row_end != DEFAULT_BLANK_DATE else None,
                'sum_orderqty': row['orderqty_int'] or 0,
                'sum_qcqty': row['qcqty_int'] or 0,
                'sum_goodqty': row['goodqty_int'] or 0,
                'current_status': row['current_status'],
                # 'Fstatus': row['Fstatus'],
                # 'Astatus': row['Astatus'],
                'Fstatus': 'CLOSED' if row['f_status'] else 'PENDING',
                'Astatus': 'CLOSED' if row['a_status'] else 'PENDING',
            }
        else:
            # 重複的工單，進行數量累加
            item = merged_data[unique_key]
            item['sum_orderqty'] += (row['orderqty_int'] or 0)
            item['sum_qcqty'] += (row['qcqty_int'] or 0)
            item['sum_goodqty'] += (row['goodqty_int'] or 0)

            # 💡 【核心修改】動態比對最早與最晚日期：嚴格排除 2099-12-31
            if row_start and row_start != DEFAULT_BLANK_DATE:
                if not item['min_planstart'] or row_start < item['min_planstart']:
                    item['min_planstart'] = row_start

            if row_end and row_end != DEFAULT_BLANK_DATE:
                if not item['max_planend'] or row_end > item['max_planend']:
                    item['max_planend'] = row_end

    # ==========================================
    # 3. 同時滿足之日期範圍篩選 (工單層級)
    # ==========================================
    search_start_date = datetime.strptime(planstart_date_str,
                                          "%Y-%m-%d").date() if planstart_date_str else None

    date_filtered_rows = []

    for item in merged_data.values():
        # 💡 因為你保證「工單一定有一筆有真實數據」，所以經過上面的排除後，
        # 這裡的 item['min_planstart'] 和 max_planend 100% 會是工單真正的開工與下線日期！

        keep_this_item = True

        # 檢查 LINE START
        if search_start_date and item['min_planstart']:
            if item['min_planstart'] < search_start_date:
                keep_this_item = False

        if keep_this_item:
            date_filtered_rows.append(item)

    # ==========================================
    # 4. 狀態過濾與轉字串輸出
    # ==========================================
    status_mapping = {'PENDING': 'PENDING', 'CLOSED': 'CLOSED', None: 'PENDING'}
    final_filtered_rows = []

    for row in date_filtered_rows:
        # 轉為前端看得懂的字串
        row['min_planstart'] = str(row['min_planstart']) if row['min_planstart'] else ''
        row['max_planend'] = str(row['max_planend']) if row['max_planend'] else ''

        # current_status_val = status_mapping.get(row['current_status'], 'PENDING')

        # if status_filter == 'PENDING' and current_status_val != 'PENDING':
        #     continue
        # elif status_filter == 'CLOSED' and current_status_val != 'CLOSED':
        #     continue

        final_filtered_rows.append(row)

    # 5. 排序
    final_filtered_rows.sort(
        key=lambda x: (
            x['group_text'] if x['group_text'] else '',
            x['min_planstart'] if x['min_planstart'] else '2099-12-31'
        )
    )

    for row in final_filtered_rows:
        row['current_status'] = status_mapping.get(row['current_status'], '進行中')

    data = final_filtered_rows  # 完美出貨給前端！
    return JsonResponse(data, safe=False)
def update_work_order_status(request):
    """更新 WORKORDER 各製程狀態"""

    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': '不支援的請求方法'})

    work_order_no = request.POST.get('work_order_no')
    process = request.POST.get('process', 'PRODUCTION')  # 預設仍為 PRODUCTION

    if not work_order_no:
        return JsonResponse({'success': False, 'message': '缺少領單號'})

    if process not in ['PRODUCTION', 'FABDATE', 'TRIMDATE']:
        return JsonResponse({'success': False, 'message': 'Process Error'})

    try:

        if not work_order.objects.filter(work_order_no=work_order_no).exists():
            return JsonResponse({
                'success': False,
                'message': f'Cannot find {work_order_no}'
            })

        remark_map = {
            'PRODUCTION': '前端用戶點擊【生產結束】變更',
            'FABDATE': '前端用戶點擊【布料到齊】變更',
            'TRIMDATE': '前端用戶點擊【副料到齊】變更',
        }

        DocumentStatusLog.objects.create(
            doc_type='WORKORDER',
            doc_no=work_order_no,
            process=process,
            status='CLOSED',
            remark=remark_map.get(process, '')
        )

        return JsonResponse({
            'success': True,
            'message': f'{work_order_no} {process} Closed'
        })

    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })

# BACKTO_OGAC進度 #####################################################################
def backto_ogac_view(request):
    """頁面渲染：將分廠清單傳遞至前端模板"""
    # 依據條件篩選出所屬為 'PKI' 的分廠名稱清單
    fty_list = list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))

    context = {
        'fty_list': fty_list
    }
    return render(request, 'backto_ogac.html', context)
def backtoogac_status_subquery(process, field='status'):
    return Subquery(
        DocumentStatusLog.objects.filter(
            doc_type='OGAC',
            process=process,
            doc_no=Concat(
                OuterRef('pono_text'),
                OuterRef('poitem_text'),
            ),
        ).order_by('-changed_at', '-pk').values(field)[:1]
    )
# 复制这个可以收主副料使用，现在是这个是入库结案
def get_backto_ogac_data(request):
    """提供給 Bootstrap Table 的 JSON 資料介面"""
    # 1. 獲取篩選參數
    ftyname = request.GET.get('ftyname_text', '').strip()
    pono_text = request.GET.get('pono_text', '').strip()
    style = request.GET.get('style_text', '').strip()
    mpo = request.GET.get('mpo_text', '').strip()
    CRD_start_str = request.GET.get('CRD_start', '')
    alldata =  request.GET.get('alldata') == "true"

    # 提前的應該也是在這里
    filters = {}
    if CRD_start_str:
        # 如果前端有傳值，就用前端選擇的日期
        filters['cpocrd_date__gt'] = CRD_start_str
    else:
        # 💡 關鍵：如果前端沒有傳值（代表網頁初次打開），預設只查 60 天內的工單
        default_create_date = datetime.now() + timedelta(days=15)
        filters['cpocrd_date__gt'] = default_create_date.strftime('%Y-%m-%d')




    if ftyname:
        filters['ftyname_text'] = ftyname
    if pono_text:
        filters['pono_text'] = pono_text
    if style:
        filters['style_text__contains'] = style
    if mpo:
        filters['mpo_text__contains'] = mpo

    # closed_status = Exists(
    #     DocumentStatusLog.objects.filter(
    #         doc_type='BACKTOOGAC',
    #         process='BACKTOOGAC',
    #         doc_no=OuterRef('cpo_text')
    #     )
    # )
    DEFAULT_BLANK_DATE = date(2099, 12, 31)
    db_rows = PO_erp.objects.filter(**filters).filter(pocrd_date__gt=F('cpocrd_date'),
                                                      customer_text='NIK',
                                                      ftyarea_text='PKI').exclude(
        shipmode_text='SB').exclude(mpo_text__endswith="S").values('style_text', 'mpo_text',
                                                                   'pono_text',
                                                                   'poitem_text').annotate(
        poqty_int=Sum('poqty_int'), ).annotate(
    closed_status=backtoogac_status_subquery('BACKTOOGAC', 'status'),
    suggestion=backtoogac_status_subquery('BACKTOOGAC', 'remark'),
).values('style_text', 'mpo_text',
                                                                         'pono_text', 'poitem_text',
                                                                         'cpo_text', 'col_text',
                                                                         'poqty_int', 'pocrd_date',
                                                                         'cpocrd_date',
                                                                         'ftyname_text',
                                                                         'closed_status',
         'suggestion',
                                                                         'proctype_text',
                                                                         'podesc_text')

    if not alldata:
        db_rows = db_rows.filter(Q(closed_status__isnull=True)) # | ~Q(closed_status='CLOSED'))


    # ==========================================
    # 2. 精準熔煉合併 (💡 核心修改：取 MIN & MAX 時排除 2099)
    # ==========================================
    merged_data = {}
    for row in db_rows:
        target_date_limit = row['cpocrd_date'] - timedelta(days=7)
        plan = (Plan_erp.objects.filter(cpo_text=row['cpo_text'], col_text=row['col_text'],
            plandate_date__lt=target_date_limit, ).values('cpo_text', 'col_text').annotate(
            PLANQTY=Sum('planqty_int'), PLANDATE=Max('plandate_date'), )
                .filter(PLANQTY__gte=row['poqty_int'])
                .values('PLANQTY', 'PLANDATE','group_text',).order_by('PLANDATE').first())
        # if row['cpo_text']=='NIK26110000832':
        #     print(plan)
        prog = PO_prog_cal.objects.filter(po_text=row['pono_text'], poitem_text=row['poitem_text'],
                                             section_text='E1M', ).exclude(
        shipmode_text='SB').values('qc_int').order_by('poitem_text').first()


        unique_key = f"{row['pono_text']}_{row['poitem_text']}"
        if plan:
            if unique_key not in merged_data:
                    # 第一次遇到這張工單，建立基準點
                    merged_data[unique_key] = {'ftyname_text': row['ftyname_text'],
                                               'cpo_text': row['cpo_text'],
                                               'pono_text': row['pono_text'],
                                               'poitem_text': row['poitem_text'],
                                               'style_text': row['style_text'],
                                               'poqty_int': row['poqty_int'],
                                               'pocrd_date': row['pocrd_date'],
                                               'cpocrd_date': row['cpocrd_date'],
                                               'proctype_text': row['proctype_text'],
                                               'podesc_text': row['podesc_text'],
                                               'group_text': plan['group_text'] if plan and plan[
                                                   'group_text'] else DEFAULT_BLANK_DATE,
                                               'max_planend': plan['PLANDATE'] if plan and plan[
                                                   'PLANDATE'] else DEFAULT_BLANK_DATE,
                                               'PLANQTY': plan['PLANQTY'] if plan and plan[
                                                   'PLANQTY'] else 0,
                                               'closed_status': 'CLOSED' if row['closed_status'] else 'PENDING',
                                               'suggestion': row['suggestion'],
                                               'QC': prog['qc_int'] if prog and prog[
                                                   'qc_int'] else 0, }  # merged_data[
                    # unique_key].update(  #     {'QC': prog['qc_int'] if prog and prog['qc_int']
                    # else 0, })

    data = list(merged_data.values())  # 完美出貨給前端！
    return JsonResponse(data, safe=False)


# EARLY SHIP：獨立查詢，不修改 BACK TO OGAC 原有查詢邏輯
def early_ship_view(request):
    return render(request, 'early_ship.html')



def early_ship_status_subquery(field='status'):
    return Subquery(
        DocumentStatusLog.objects.filter(
            doc_type='EARLYSHIP',
            process='BACKTOOGAC',
            doc_no=Concat(OuterRef('pono_text'), OuterRef('poitem_text')),
        ).order_by('-changed_at', '-pk').values(field)[:1]
    )

def get_early_ship_data(request):
    """以 PO_prog_cal（E1M）為主要資料來源查詢 EARLY SHIP。"""
    import re

    raw_po = request.GET.get('po_text', '')
    pairs = set()
    po_only = set()
    for line in raw_po.splitlines():
        parts = [part for part in re.split(r'[\s,，]+', line.strip()) if part]
        if len(parts) >= 2:
            po_item = parts[1]
            # POITEM 為數字時忽略前置 0，例如 010 -> 10。
            if po_item.isdigit():
                po_item = str(int(po_item))
            pairs.add((parts[0], po_item))
        elif len(parts) == 1:
            # 只有 PO 時，列出此 PO 在 PO_prog_cal 的全部 E1M POITEM。
            po_only.add(parts[0])

    if not pairs and not po_only:
        return JsonResponse([], safe=False)

    pair_filter = Q()
    if po_only:
        pair_filter |= Q(pono_text__in=po_only)
    for po_no, po_item in pairs:
        if po_item.isdigit():
            pair_filter |= Q(pono_text=po_no, _poitem_numeric=int(po_item))
        else:
            pair_filter |= Q(pono_text=po_no, poitem_text=po_item)

    default_blank_date = date(2099, 12, 31)

    # PO_prog_cal 是主要來源。只取 E1M，避免同一訂單的 E2M 庫存記錄重複成為訂單列。
    db_rows = PO_prog_cal.objects.filter(section_text='E1M').annotate(
        pono_text=F('po_text'),
        _poitem_numeric=Cast('poitem_text', IntegerField()),
    ).filter(pair_filter).values(
        'pono_text', 'poitem_text', 'style_text', 'ftystyle_text', 'mpo_text',
        'cpo_text', 'col_text', 'crd_date', 'ftyname_text',
    ).annotate(
        poqty_int=Sum('poqty_int'),
        QC=Sum('qc_int'),
        closed_status=early_ship_status_subquery('status'),
        suggestion=early_ship_status_subquery('remark'),
    )

    merged_data = {}
    for row in db_rows:
        # PO_erp 僅作補充資料來源；即使找不到 PO_erp，也不影響 PO_prog_cal 訂單顯示。
        erp_filter = Q(pono_text=row['pono_text'])
        if row['poitem_text'].isdigit():
            erp_filter &= Q(_poitem_numeric=int(row['poitem_text']))
        else:
            erp_filter &= Q(poitem_text=row['poitem_text'])

        erp_row = PO_erp.objects.annotate(
            _poitem_numeric=Cast('poitem_text', IntegerField())
        ).filter(erp_filter).values(
            'cpocrd_date', 'proctype_text', 'podesc_text'
        ).first() or {}

        cpocrd_date = erp_row.get('cpocrd_date') or row['crd_date']
        target_date_limit = (
            cpocrd_date - timedelta(days=7)
            if cpocrd_date else default_blank_date
        )

        # PLAN 是補充資訊，不再作為顯示訂單的必要條件。
        plan = None
        if row['cpo_text'] and row['col_text'] and target_date_limit != default_blank_date:
            plan = (
                Plan_erp.objects.filter(
                    cpo_text=row['cpo_text'],
                    col_text=row['col_text'],
                    plandate_date__lt=target_date_limit,
                ).values('cpo_text', 'col_text').annotate(
                    PLANQTY=Sum('planqty_int'),
                    PLANDATE=Max('plandate_date'),
                ).filter(PLANQTY__gte=row['poqty_int']).values(
                    'PLANQTY', 'PLANDATE', 'group_text'
                ).order_by('PLANDATE').first()
            )

        # KHO QTY：沿用 /prd/styledetail 的 E2M qc_int 定義。
        kho_qty = PO_prog_cal.objects.filter(
            mpo_text=row['mpo_text'],
            ftystyle_text=row['ftystyle_text'] or row['style_text'],
            ftyname_text=row['ftyname_text'],
            crd_date=row['crd_date'],
            section_text='E2M',
        ).aggregate(total=Sum('qc_int'))['total'] or 0

        # PLAN START：同一 MPO 取最早 Material_set.prod_date。
        plan_start = Material_set.objects.filter(
            mpo_text=row['mpo_text'],
            prod_date__isnull=False,
        ).aggregate(first_start=Min('prod_date'))['first_start']

        unique_key = f"{row['pono_text']}_{row['poitem_text']}"
        if unique_key not in merged_data:
            merged_data[unique_key] = {
                'ftyname_text': row['ftyname_text'],
                'mpo_text': row['mpo_text'] or '',
                'cpo_text': row['cpo_text'],
                'pono_text': row['pono_text'],
                'poitem_text': row['poitem_text'],
                'style_text': row['style_text'],
                'poqty_int': row['poqty_int'] or 0,
                'pocrd_date': row['crd_date'] or default_blank_date,
                'cpocrd_date': cpocrd_date or default_blank_date,
                'proctype_text': erp_row.get('proctype_text', ''),
                'podesc_text': erp_row.get('podesc_text', ''),
                'group_text': plan['group_text'] if plan else '',
                'max_planend': plan['PLANDATE'] if plan else default_blank_date,
                'PLANQTY': plan['PLANQTY'] if plan else 0,
                'KHO_QTY': kho_qty,
                'PLAN_START': plan_start or default_blank_date,
                'closed_status': 'CLOSED' if row['closed_status'] else 'PENDING',
                'suggestion': row['suggestion'],
                'QC': row['QC'] or 0,
            }

    return JsonResponse(list(merged_data.values()), safe=False)


def update_early_ship_status(request):
    """EARLY SHIP 獨立狀態更新端點，避免改動 BACK TO OGAC API。"""
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': '不支援的請求方法'})

    po_no = request.POST.get('pono_text', '')
    poitem_text = request.POST.get('poitem_text', '')
    process = request.POST.get('process', 'BACKTOOGAC')
    action = request.POST.get('action')
    suggestion = request.POST.get('suggestion', '').strip()

    if not po_no or not poitem_text:
        return JsonResponse({'success': False, 'message': '缺少 PO 或 POITEM'})
    if process != 'BACKTOOGAC':
        return JsonResponse({'success': False, 'message': 'Process Error'})

    try:
        DocumentStatusLog.objects.create(
            doc_type='EARLYSHIP',
            doc_no=po_no + poitem_text,
            process=process,
            status=action,
            remark=suggestion,
        )
        return JsonResponse({
            'success': True,
            'message': f'{po_no + poitem_text} {process} Added'
        })
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})

def update_backto_ogac_status(request):
    """更新 WORKORDER 各製程狀態"""

    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': '不支援的請求方法'})

    po_no = request.POST.get('pono_text')
    poitem_text = request.POST.get('poitem_text')
    process = request.POST.get('process', 'BACKTOOGAC')  # 預設仍為 PRODUCTION
    # 新增
    action = request.POST.get('action')
    suggestion = request.POST.get('suggestion', '').strip()

    if not po_no:
        return JsonResponse({'success': False, 'message': '缺少po_no'})

    if process not in ['BACKTOOGAC']:
        return JsonResponse({'success': False, 'message': 'Process Error'})

    try:

        # remark_map = {
        #     'BACKTOOGAC': '前端用戶點擊【生產結束】變更',
        # }

        DocumentStatusLog.objects.create(
            doc_type='OGAC',
            doc_no=po_no+poitem_text,
            process=process,
            # status='CLOSED',
            status=action,
            remark=suggestion
            # remark=remark_map.get(process, '')
        )

        return JsonResponse({
            'success': True,
            'message': f'{po_no+poitem_text} {process} Added'
        })

    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })

def json_board(request):
    jobs = [
        {
            "id": "hanginga",
            "factory": "XA",
            "title": "QC",
            "color": "#0d6efd",
            "class_name": "bg-gradient-a",
            "url": reverse("pkiapp:hanging_qty_json") + "?fac=A",
        },
        {
            "id": "hangingb",
            "factory": "XB",
            "title": "QC",
            "color": "#198754",
            "class_name": "bg-gradient-b",
            "url": reverse("pkiapp:hanging_qty_json") + "?fac=B",
        },
        {
            "id": "hangingc",
            "factory": "XC",
            "title": "QC",
            "color": "#6f42c1",
            "class_name": "bg-gradient-c",
            "url": reverse("pkiapp:hanging_qty_json") + "?fac=C",
        },
    ]

    return render(request, "pkiapp/dashboard.html", {"jobs": jobs})

# 將以下 imports / helper / view 放入 pki/views.py，並以本函數取代舊的
# dxf_qr_generator_rdworks(request)。不需要修改 AutoCAD view。

# import io
# import os
# import re
# import tempfile
import zipfile
#
# from openpyxl import load_workbook
# from django.http import HttpResponse
# from django.views.decorators.http import require_POST
#
# from .dxf_qr_utils import generate_rdworks_dxf
import ezdxf
class _EzdxfNoneAttributeWarningFilter(logging.Filter):
    """只過濾 ezdxf 對 None DXF attribute 的重複提示。"""
    def filter(self, record):
        message = record.getMessage()
        return not (
            record.name.startswith("ezdxf")
            and "DXF attribute" in message
            and "not written because its a None value" in message
        )


def _suppress_ezdxf_none_attribute_warning():
    warning_filter = _EzdxfNoneAttributeWarningFilter()
    handlers = list(logging.getLogger().handlers)
    handlers.extend(logging.getLogger("ezdxf").handlers)
    for handler in set(handlers):
        if not any(isinstance(item, _EzdxfNoneAttributeWarningFilter) for item in handler.filters):
            handler.addFilter(warning_filter)


def _excel_cell_to_sn(cell):
    """保留 Excel 數字格式中的前導零，例如 123 + 格式 000000 -> 000123。"""
    value = cell.value
    if value is None:
        return ""

    if isinstance(value, bool):
        return str(value)

    if isinstance(value, int):
        fmt = str(cell.number_format or "")
        if re.fullmatch(r"0+", fmt):
            return str(value).zfill(len(fmt))
        return str(value)

    if isinstance(value, float) and value.is_integer():
        fmt = str(cell.number_format or "")
        if re.fullmatch(r"0+", fmt):
            return str(int(value)).zfill(len(fmt))
        return str(int(value))

    return str(value).strip()


def _excel_column_number(column_text):
    """Excel 欄位字母轉 1-based 欄號；例如 A=1、Z=26、AA=27。"""
    text = str(column_text or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{1,3}", text):
        return None
    number = 0
    for char in text:
        number = number * 26 + (ord(char) - ord("A") + 1)
    return number


def _read_excel_sn_values(uploaded, column_text, has_header=True):
    """讀取 .xlsx 指定欄位；欄位可填 Excel 欄位字母或第一列標題。"""
    if not uploaded.name.lower().endswith(".xlsx"):
        raise ValueError("目前 Excel 匯入支援 .xlsx 格式，請先將 .xls 另存為 .xlsx。")

    workbook = load_workbook(io.BytesIO(uploaded.read()), read_only=True, data_only=True)
    try:
        sheet = workbook.active
        column_text = str(column_text or "").strip()
        if not column_text:
            raise ValueError("請填寫 Excel SN 欄位，例如 A 或 SN_TEXT。")

        column_number = _excel_column_number(column_text)
        start_row = 1

        if has_header:
            header_cells = next(sheet.iter_rows(min_row=1, max_row=1), ())
            if column_number is None:
                matches = [
                    index + 1
                    for index, cell in enumerate(header_cells)
                    if str(cell.value or "").strip().casefold() == column_text.casefold()
                ]
                if not matches:
                    headers = [str(c.value or "").strip() for c in header_cells]
                    raise ValueError(
                        f"找不到欄位標題「{column_text}」。目前標題：{', '.join(x for x in headers if x)}"
                    )
                column_number = matches[0]
            start_row = 2
        elif column_number is None:
            raise ValueError("未勾選「第一列是標題」時，Excel 欄位請填 A、B、C 等欄位字母。")

        values = []
        for row in sheet.iter_rows(min_row=start_row, min_col=column_number, max_col=column_number):
            cell = row[0]
            value = _excel_cell_to_sn(cell)
            if value:
                values.append(value)
            if len(values) > 10000:
                raise ValueError("單次最多匯入 10,000 筆 SN。")

        if not values:
            raise ValueError("指定的 Excel 欄位沒有 SN 資料。")
        return values
    finally:
        workbook.close()


@require_POST
def dxf_qr_generator_rdworks(request):
    """RDWorks 固定版面：800 × 800 mm，每版 80 筆，8 欄 × 10 行。"""
    try:
        _suppress_ezdxf_none_attribute_warning()
        mode = request.POST.get("sn_mode", "excel")
        excel_upload = request.FILES.get("excel_file")

        if mode == "excel":
            if not excel_upload:
                raise ValueError("請上傳 Excel 檔案。")
            if excel_upload.size > 20 * 1024 * 1024:
                raise ValueError("Excel 檔案不能超過 20MB。")
            sn_values = _read_excel_sn_values(
                excel_upload,
                request.POST.get("excel_column", "SN_TEXT"),
                has_header=request.POST.get("excel_has_header") == "on",
            )
        else:
            start_sn = request.POST.get("start_sn", "").strip()
            count = int(request.POST.get("count", 1))
            if not start_sn.isdigit():
                raise ValueError("SN 必須只包含 0–9。")
            if count < 1 or count > 10000:
                raise ValueError("Total Labels 必須介於 1 至 10,000。")
            sn_values = [
                str(int(start_sn) + offset).zfill(len(start_sn))
                for offset in range(count)
            ]

        total_count = len(sn_values)
        if total_count > 10000:
            raise ValueError("單次最多生成 10,000 筆 SN。")
        for index, sn in enumerate(sn_values, start=1):
            if not str(sn).isdigit():
                raise ValueError(f"第 {index} 筆 SN「{sn}」含有非數字字元，只接受 0–9。")

        capacity = 80
        total_files = (total_count + capacity - 1) // capacity
        print(
            f"========== RDWorks DXF GENERATION START ==========\n"
            f"SN 數量：{total_count}；每版：{capacity}；DXF 數量：{total_files}",
            flush=True,
        )

        # 同一次請求只讀取 digit0～digit9 一次，所有輸出檔共用快取。
        glyph_load_started = time.perf_counter()
        glyph_sources = load_rdworks_glyph_sources()
        print(
            f"[GLYPH CACHE] 載入 10 個 digit DXF："
            f"{(time.perf_counter() - glyph_load_started) * 1000:.1f} ms",
            flush=True,
        )

        def report_sn_progress(completed, total, sn):
            print(f"SN_TEXT [{completed:04d}/{total:04d}] 生成完成：{sn}", flush=True)

        with tempfile.TemporaryDirectory() as temp_dir:
            output_paths = []
            for file_index, offset in enumerate(range(0, total_count, capacity), start=1):
                batch_values = sn_values[offset:offset + capacity]
                output_path = os.path.join(temp_dir, f"RDWorks_SN_{file_index:03d}.dxf")
                print(
                    f"--- 開始生成 DXF {file_index}/{total_files}（{len(batch_values)} 筆 SN）---",
                    flush=True,
                )
                dxf_started = time.perf_counter()

                def report_stage_timing(stage, elapsed):
                    print(
                        f"[DXF {file_index}/{total_files}] {stage:<12}: "
                        f"{elapsed * 1000:.1f} ms",
                        flush=True,
                    )

                def report_save_diagnostics(stage, metrics):
                    if stage == "BEFORE SAVE":
                        entity_types = ", ".join(
                            f"{name}={count}"
                            for name, count in metrics["entity_types"].items()
                        ) or "(empty)"
                        print(
                            f"[DXF {file_index}/{total_files}] SAVE 前："
                            f"Modelspace={metrics['modelspace_entities']} entities；"
                            f"EntityDB={metrics['entitydb_entries']} entries；"
                            f"類型：{entity_types}",
                            flush=True,
                        )
                    elif stage == "AFTER SAVE":
                        print(
                            f"[DXF {file_index}/{total_files}] SAVE 後："
                            f"檔案={metrics['file_size_bytes'] / 1024:.1f} KB；"
                            f"SAVE={metrics['save_elapsed_ms']:.1f} ms",
                            flush=True,
                        )

                generate_rdworks_dxf(
                    output_path=output_path,
                    sn_values=batch_values,
                    glyph_sources=glyph_sources,
                    progress_callback=report_sn_progress,
                    progress_offset=offset,
                    total_count=total_count,
                    timing_callback=report_stage_timing,
                    diagnostics_callback=report_save_diagnostics,
                )
                output_paths.append(output_path)
                print(
                    f"[DXF {file_index}/{total_files}] TOTAL       : "
                    f"{(time.perf_counter() - dxf_started) * 1000:.1f} ms",
                    flush=True,
                )
                print(f"--- DXF {file_index}/{total_files} 完成 ---", flush=True)

            print(
                f"========== RDWorks DXF GENERATION COMPLETED："
                f"{total_count} SN / {total_files} DXF ==========",
                flush=True,
            )

            if len(output_paths) == 1:
                with open(output_paths[0], "rb") as source:
                    response = HttpResponse(source.read(), content_type="application/dxf")
                response["Content-Disposition"] = 'attachment; filename="RDWorks_SN_001.dxf"'
                return response

            zip_started = time.perf_counter()
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for path in output_paths:
                    archive.write(path, arcname=os.path.basename(path))
            print(
                f"[ZIP] 壓縮 {len(output_paths)} 張 DXF："
                f"{(time.perf_counter() - zip_started) * 1000:.1f} ms；"
                f"ZIP 大小：{zip_buffer.tell() / 1024:.1f} KB",
                flush=True,
            )
            response = HttpResponse(zip_buffer.getvalue(), content_type="application/zip")
            response["Content-Disposition"] = 'attachment; filename="RDWorks_SN_DXF.zip"'
            return response

    except Exception as exc:
        logger.exception("RDWorks DXF generation failed")
        return HttpResponse(f"RDWorks DXF 生成失敗：{exc}", status=400)

@require_http_methods(["GET", "POST"])
def dxf_qr_generator(request):

    if request.method == "GET":

        return render(
            request,
            "dxf_qr_generator.html"
        )

    uploaded = request.FILES.get("dxf_file")

    if not uploaded:
        return render(
            request,
            "dxf_qr_generator.html",
            {"error": "請選擇 DXF 模板。"}
        )

    if not uploaded.name.lower().endswith(".dxf"):
        return render(
            request,
            "dxf_qr_generator.html",
            {"error": "只接受 DXF 檔案。"}
        )

    if uploaded.size > MAX_DXF_SIZE:
        return render(
            request,
            "dxf_qr_generator.html",
            {"error": "DXF 檔案不能超過 20 MB。"}
        )

    try:

        start_sn = request.POST.get(
            "start_sn", ""
        ).strip()

        count = int(request.POST.get("count", 1))

        rows = int(request.POST.get("rows", 1))

        cols = int(request.POST.get("cols", 1))

        gap_x = float(request.POST.get("gap_x", 2))

        gap_y = float(request.POST.get("gap_y", 2))

        # from django.conf import settings
        key = bytes.fromhex(settings.DXF_AES_KEY)

        if len(key) != 16:
            raise ValueError(
                "AES-256 金鑰必須是 8 位十六進位字元。"
            )

        if count > 500:
            raise ValueError(
                "單次最多生成 500 個標籤。"
            )

        if count < 1 or rows < 1 or cols < 1:
            raise ValueError(
                "數量、行數及列數必須大於 0。"
            )

        if count > rows * cols:
            raise ValueError(
                "生成數量不能大於行數 × 列數。"
            )

        if gap_x < 0 or gap_y < 0:
            raise ValueError(
                "間距不能小於 0。"
            )

        with tempfile.TemporaryDirectory() as temp_dir:

            input_path = Path(temp_dir) / "template.dxf"

            output_path = Path(temp_dir) / "QR_SN_OUTPUT.dxf"

            with open(input_path, "wb") as f:
                for chunk in uploaded.chunks():
                    f.write(chunk)

            generate_dxf(
                template_path=str(input_path),
                output_path=str(output_path),
                start_sn=start_sn,
                count=count,
                rows=rows,
                cols=cols,
                gap_x=gap_x,
                gap_y=gap_y,
                key=key
            )

            # 先讀入記憶體，再刪除臨時資料夾
            with open(output_path, "rb") as f:
                file_data = f.read()

        from io import BytesIO

        response = FileResponse(
            BytesIO(file_data),
            as_attachment=True,
            filename="QR_SN_OUTPUT.dxf",
            content_type="application/dxf"
        )

        return response

    except Exception as exc:

        return render(
            request,
            "dxf_qr_generator.html",
            {
                "error": str(exc)
            }
        )
