from datetime import datetime, timedelta
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import render, redirect
import requests
from .models.models_daily import *
from .models.models_barcode import *  # 假設這些 Models 存在
from django.db.models import Max, Sum, IntegerField, Q
from .gen_qrcode import *
from .myunit import *  # 假設這裏包含了 build_formatters, string_to_boolean, UniqueIDGenerator, readFile, add_incremental_number, extract_text_in_parentheses, make_save_path 等輔助函數
import re
from django.utils.safestring import mark_safe
from django.db.models.functions import Cast


def dms(request):  # KC print
    """
    KC 打印視圖。
    可讀性/維護性優化：將 API 配置讀取提取出來。
    """
    data = []
    try:
        api_base_data = Basedata.objects.get(myname='VERCEL', mydesc='URL')
        api_key_data = Basedata.objects.get(myname='VERCEL', mydesc='API_KEY')
        API_BASE = api_base_data.para1
        API_KEY = api_key_data.para1

    except Basedata.DoesNotExist:
        # 潛在錯誤修正：如果找不到配置，給予默認或錯誤提示
        API_BASE = ''
        API_KEY = ''
        print("Warning: VERCEL API configuration not found in Basedata.")

    qs = dailyoptions.objects.all()
    # 手動建立一個清單給 JS 使用
    config_data = []
    for item in qs:
        config_data.append({
            "id": item.config_id,
            "name": item.name or "",
            "description": item.description or "",
            "keywords": item.keywords or "",
            "webkeywords": item.webkeywords or "",
            "purpose": item.purpose or "",
            "username": item.username or "",
            "periods": item.periods or [],
            "items": item.items or [],
            "itemTypes": item.itemTypes or [],
            "showTotal": item.showTotal or "false",

            # HTTP
            "serverUrl": item.serverUrl or "",
            "apiKey": item.apikey_text or "",

            # MQTT
            "uploadType": item.uploadType or "HTTP",
            "mqttUrl": item.mqttUrl or "",
            "mqttPublishTopic": item.mqttPublishTopic or "",
            "mqttSubscribeTopic": item.mqttSubscribeTopic or "",
            "mqttUser": item.mqttUser or "",
            "mqttPassword": item.mqttPassword or "",
        })

    context = {
        'vercelUrl': API_BASE,
        'apikey': API_KEY,
        'configs': qs,  # 用於生成下拉選單的標籤
        # 使用 json.dumps 確保格式標準
        'configs_json': json.dumps(config_data)
    }
    return render(request, 'dms\\dms_main.html', context)


def qrcodeKCremoteimport_stream(request):
    """
    遠程文件導入，使用 StreamingHttpResponse 實現進度流式輸出。
    性能優化：使用 ORM bulk_create 批量寫入數據。
    """
    # 可讀性/維護性優化：集中讀取配置
    try:
        api_base_data = Basedata.objects.get(myname='VERCEL', mydesc='URL')
        api_key_data = Basedata.objects.get(myname='VERCEL', mydesc='API_KEY')
        API_BASE = api_base_data.para1
        API_KEY = api_key_data.para1
    except Basedata.DoesNotExist:
        # 潛在錯誤修正：如果找不到配置，應返回錯誤
        def error_gen():
            yield json.dumps({"success": False, "message": "配置錯誤：找不到 VERCEL API 設定"}) + "\n"

        return StreamingHttpResponse(error_gen(), content_type="text/event-stream")

    HEADERS = {'Authorization': f'Bearer {API_KEY}'}
    download_url = f"{API_BASE}/download"

    # 潛在錯誤修正：應檢查 request.POST 是否包含 remote_file
    if request.method != 'POST':
        def error_gen():
            yield json.dumps({"success": False, "message": "無效的請求方法"}) + "\n"
            return StreamingHttpResponse(error_gen(), content_type="text/event-stream")

    remote_files = request.POST.getlist('remote_file')

    def generator():
        total = len(remote_files)
        success_count = 0
        fail_count = 0

        for idx, relative_path in enumerate(remote_files, 1):
            filename = relative_path.split('/')[-1]
            status = f"處理{filename}中..."

            try:
                yield json.dumps({"process": True, "message": f"[{idx}/{total}]文件:{filename}"}) + "\n"

                isExistFile = barcoderaw.objects.filter(source=filename)
                if isExistFile.exists():
                    status = "文件已經處理過"
                    yield json.dumps(
                        {"progress": True, "current": idx, "total": total, "filename": filename, "status": status},
                        ensure_ascii=False) + "\n"
                    continue  # 跳過已處理文件

                # 1. 下載
                download_params = {'file': relative_path}
                download_response = requests.get(
                    download_url, params=download_params, headers=HEADERS, timeout=30, stream=True
                )

                if download_response.status_code == 200:
                    content_disposition = download_response.headers.get('Content-Disposition', '')
                    # ... 文件名解析 (保持原邏輯) ...
                    if 'filename=' in content_disposition:
                        import re
                        match = re.search(r'filename="?([^"]+)"?', content_disposition)
                        if match:
                            filename = match.group(1)

                    # 2. 儲存
                    path_obj = Path(relative_path)
                    parts = ['BARCODE_RAW'] + list(path_obj.parent.parts)
                    save_path = make_save_path(settings.MEDIA_ROOT, parts, filename)  # 假設 make_save_path 存在

                    with open(save_path, 'wb') as f:
                        for chunk in download_response.iter_content(chunk_size=8192):
                            f.write(chunk)

                    # 3. 解析 CSV (使用 Pandas 性能優化)
                    df = pd.read_csv(save_path)
                    df.rename(columns={
                        'SOURCE': 'source', 'raw': 'barcode_raw', 'PROCESS': 'process',
                        'DEPT': 'barcodeDept', 'USERNAME': 'username',
                    }, inplace=True)

                    df['processed'] = 0
                    df['created_at'] = datetime.datetime.now()

                    required_cols = ['source', 'username', 'barcodeDept', 'process', 'barcode_raw', 'processed',
                                     'created_at']
                    df = df[required_cols]

                    # 性能優化：批量創建記錄
                    barcoderaw.objects.bulk_create(
                        [barcoderaw(**vals) for vals in df.to_dict('records')]
                    )
                    success_count += 1
                    status = "成功下載並導入"

                    # 4. 刪除遠程文件
                    delete_url = f"{API_BASE}/delete"
                    delete_params = {'file': relative_path}
                    delete_response = requests.post(delete_url, params=delete_params, headers=HEADERS, timeout=30)

                    if delete_response.status_code == 200:
                        status = "成功刪除遠程文件"
                    else:
                        status = f"成功導入但刪除遠程文件失敗 (Code: {delete_response.status_code})"

                else:
                    raise Exception(f"下載失敗，狀態碼 {download_response.status_code}")

            except Exception as e:
                fail_count += 1
                status = f"失敗：{str(e)}"

            yield json.dumps({
                "progress": True,
                "current": idx,
                "total": total,
                "filename": filename,
                "status": status
            }, ensure_ascii=False) + "\n"

        # 最終總結
        yield json.dumps({
            "success": True,
            "message": f"匯入完成！成功 {success_count} 個，失敗 {fail_count} 個"
        }, ensure_ascii=False) + "\n"

    return StreamingHttpResponse(generator(), content_type="text/event-stream")


def daily_pivot_view(request):
    # --- 2. 日期邏輯處理 ---

    start_date_str = request.GET.get('start_date')
    name_filter = request.GET.get('name', '')
    kw_filter = request.GET.get('kw', '')

    today = datetime.datetime.now().date()

    # 這裡的 base_date 是前端 Input 顯示的日期
    if start_date_str:
        try:
            base_date = datetime.datetime.strptime(start_date_str, '%Y-%m-%d').date()
        except ValueError:
            base_date = datetime.datetime.strptime(start_date_str, '%Y/%m/%d').date()
    else:
        base_date = today

    web_kw = request.GET.get('web_kw', '')
    view_type = request.GET.get('view_type', 'card')
    all_web_kws = dailymaster.objects.values_list('webkeywords', flat=True).distinct().order_by('webkeywords')
    # 如果使用者沒選，或是原本選的是"全部"(空字串)，則強制指定第一個選項
    if not web_kw and all_web_kws.exists():
        web_kw = all_web_kws[0]

    # --- 3. 根據 view_type 決定實際查詢範圍 ---
    if view_type == 'table':
        # Table 模式：從基準日往前推 7 天 (包含當天)
        search_start = base_date - timedelta(days=6)
        search_end = base_date
    else:
        # Card 模式：僅查詢基準日當天
        search_start = base_date
        search_end = base_date

    # masters = dailymaster.objects.filter(datadate__gte=search_start)
    # masters = dailymaster.objects.filter(datadate__range=[start_date, end_date])
    #
    # if web_kw: masters = masters.filter(webkeywords=web_kw)
    # if name_filter: masters = masters.filter(name=name_filter)
    # if kw_filter: masters = masters.filter(keywords=kw_filter)

    # 取得所有篩選選單的選項
    all_web_kws = dailymaster.objects.values_list('webkeywords', flat=True).distinct().order_by('webkeywords')
    masters_query = dailymaster.objects.filter(
        datadate__range=[search_start, search_end],
        webkeywords=web_kw
    )
    all_names = masters_query.values_list('name', flat=True).distinct()
    all_kws = masters_query.values_list('keywords', flat=True).distinct()

    # --- 3. 樞紐資料轉換 ---
    # 結構: pivot_data[period][(datadate, item)] = data
    pivot_data = {}

    # 修改點：增加 .order_by('id') 確保按導入物理順序讀取
    details = dailydetail.objects.filter(
        master__in=masters_query
    ).select_related('master').order_by('master__datadate', 'master__name', 'id')

    # 使用清單 (List) 紀錄標題順序，避免 set() 隨機化
    ordered_columns = []
    seen_columns = set()

    for d in details:
        # 格式化日期作為標題的一部分
        db_date_str = d.master.datadate.strftime('%Y/%m/%d')
        col_key = (db_date_str, d.item)

        # 依照數據出現的先後順序加入清單
        if col_key not in seen_columns:
            ordered_columns.append(col_key)
            seen_columns.add(col_key)

        # 填充樞紐表內容
        if d.period not in pivot_data:
            pivot_data[d.period] = {}
        pivot_data[d.period][col_key] = d.data

    # 如果您希望大項仍按日期排，但日期內保留原始 Item 順序：
    # sorted_columns = sorted(ordered_columns, key=lambda x: x[0])

    # 如果要完全依照 JSON 裡的出現順序：
    # sorted_columns = ordered_columns

    # --- 4. 執行數據查詢 (使用 search_start/end) ---
    # masters_query = dailymaster.objects.filter(
    #     datadate__range=[search_start, search_end],
    #     webkeywords=web_kw
    # )

    # masters_query = dailymaster.objects.filter(datadate__gte=start_date, webkeywords=web_kw)
    # if web_kw: masters_query = masters_query.filter(webkeywords=web_kw)
    if name_filter: masters_query = masters_query.filter(name=name_filter)
    if kw_filter: masters_query = masters_query.filter(keywords=kw_filter)

    # 2. 核心邏輯：依照 WebKeywords, Name, Keywords 分組
    # 我們將資料整理成： {(web_kw, name, kw): [master1, master2, ...]}
    grouped_data = {}
    for m in masters_query.order_by('datadate', 'name', 'keywords'):
        key = (m.webkeywords, m.name, m.keywords)
        if key not in grouped_data:
            grouped_data[key] = []
        grouped_data[key].append(m)

    # 3. 準備傳給前端的 list
    # 格式：[{'info': (w, n, k), 'masters': [...], 'dates': [...]}, ...]
    cards = []
    for key, m_list in grouped_data.items():
        sorted_m_list = sorted(m_list, key=lambda x: x.datadate)
        dates = [m.datadate for m in sorted_m_list]
        last_description = sorted_m_list[-1].description if sorted_m_list else ""
        # \d+\.?\d* 表示匹配多個數字，中間可能有一個小數點
        match = re.search(r"(\d+\.?\d*)[\s/]*h", last_description)
        # match = re.search(r"(\d+\.?\d *)[\s /]*[hH]", last_description)

        lasttarget = 50
        if match:
            lasttarget = match.group(1)
            highlighted = last_description.replace(lasttarget,
                                                   f'<span class="bg-primary text-white fw-bold" style="font-size: 1 rem;">{lasttarget}</span>')
            last_desc = mark_safe(highlighted)  # 告訴 Django 這是安全的 HTML
        else:
            last_desc = last_description

        # 1. 獲取該組合的配置 (判斷是否顯示 Total)
        # 這裡假設您的 dailymaster 關聯了 dailyoptions，或透過 webkeywords 查找
        show_total = False
        config = dailyoptions.objects.filter(webkeywords=key[0]).first()
        if config:
            # 判斷條件：NONE (null) 或 字串 'true' (不分大小寫)
            if config.showTotal is None or str(config.showTotal).lower() == 'true':
                show_total = True

        cards.append({
            'info': {
                'web_kw': key[0],
                'name': key[1],
                'kw': key[2],
                'last_desc': last_desc,
                'lasttarget': lasttarget,
                'show_total': show_total  # 傳遞給前端判斷
            },
            'masters': sorted_m_list,
            'dates': dates,
        })
    # 獲取視圖模式，預設為 'card'
    view_type = request.GET.get('view_type', 'card')
    # 2. 封裝目前的篩選參數 (移除 view_type，保留其他如 web_kw, name, kw, start_date)
    filter_params = request.GET.copy()
    if 'view_type' in filter_params:
        filter_params.pop('view_type')
    current_filters_query = filter_params.urlencode()

    context = {
        'all_web_kws': all_web_kws,
        'all_names': all_names,  # dailymaster.objects.values_list('name', flat=True).distinct(),
        'all_kws': all_kws,  # dailymaster.objects.values_list('keywords', flat=True).distinct(),
        'selected_web_kw': web_kw,
        'selected': {'name': name_filter, 'kw': kw_filter},
        'start_date': base_date.strftime('%Y-%m-%d'),
        'search_start_label': search_start.strftime('%m/%d'),  # 傳遞給前端顯示範圍
        'search_end_label': search_end.strftime('%m/%d'),
        'cards': cards,
        'view_type': view_type,
        'current_filters_query': current_filters_query,
    }

    return render(request, 'dms\\daily_pivot.html', context)


# dailymanage.py

@csrf_exempt
def delete_daily_group(request):
    """
    根據組合刪除所有相關紀錄
    """
    if request.method == 'POST':
        web_kw = request.POST.get('web_kw')
        name = request.POST.get('name')
        kw = request.POST.get('kw')

        try:
            # 找到符合這三個條件的所有 Master 紀錄
            targets = dailymaster.objects.filter(
                webkeywords=web_kw,
                name=name,
                keywords=kw
            )
            count = targets.count()
            targets.delete()  # 這會連帶刪除對應的 dailydetail

            return JsonResponse({'success': True, 'message': f'成功刪除 {count} 筆紀錄'})
        except Exception as e:
            return JsonResponse({'success': False, 'message': str(e)})

    return JsonResponse({'success': False, 'message': '無效的請求'})


def get_item_summary(username, fac, datadate, item, max_period=None,filter=None):
    qs = (
        dailydetail.objects
        .filter(filter)
        .filter(
            # master__username=username,
            # master__webkeywords__endswith=fac,
            master__datadate=datadate,
            item=item,
        )
    )

    if max_period:
        qs = qs.filter(period__lte=max_period)

    qs = (
        qs.values("master__name")
        .annotate(total=Sum(Cast("data", IntegerField())))
    )

    return {
        r["master__name"]: r["total"]
        for r in qs
    }


@csrf_exempt
def hanging_qty_json(request):
    fac = request.GET.get('fac','A')
    # name = request.POST.get('name')
    # kw = request.POST.get('kw')
    # SAN_XUAT_XB,XC
    filtertype = request.GET.get('filtertype','HANGING')
    master_filter_condition = Q()
    detail_filter_condition: Q = Q()

    if filtertype=='HANGING':
        master_filter_condition |= Q(username='system', webkeywords__endswith="HL_"+fac)
        detail_filter_condition |= Q(master__username='system', master__webkeywords__endswith="HL_"+fac)
    elif filtertype=='DAILY':
        group_names = Group.objects.filter(sunriseline_text='X').values_list('name', flat=True)
        print(group_names)
        master_filter_condition |= (
                Q(webkeywords__endswith="SAN_XUAT_X" + fac) &
                Q(name__in=group_names)
        )

        detail_filter_condition |= (
                Q(master__webkeywords__endswith="SAN_XUAT_X" + fac) &
                Q(master__name__in=group_names)
        )

    today = (
        dailymaster.objects
        .filter(master_filter_condition)
        .aggregate(Max("datadate"))
    )["datadate__max"]


    today_period = (
        dailydetail.objects
        .filter(detail_filter_condition)
        .filter(
            master__datadate=today,
        )
        .aggregate(Max("period"))
    )["period__max"]

    yesterday = (
        dailymaster.objects
        .filter(master_filter_condition)
        .filter(
            datadate__lt=today
        )
        .aggregate(Max("datadate"))
    )["datadate__max"]

    yesterday_period = (
        dailydetail.objects
        .filter(detail_filter_condition)
        .filter(
            master__datadate=yesterday,
            period__lte=today_period,
        )
        .aggregate(Max("period"))
    )["period__max"]

    today_dict = get_item_summary(
        "system",
        fac,
        today,
        "QC",
        max_period=today_period,
        filter=detail_filter_condition,
    )

    yesterday_dict = get_item_summary(
        "system",
        fac,
        yesterday,
        "QC",
        max_period=yesterday_period,
        filter=detail_filter_condition,
    )

    data = []
    for name in sorted(set(today_dict) | set(yesterday_dict)):
        t = today_dict.get(name, 0)
        y = yesterday_dict.get(name, 0)

        data.append({
            "line": name,
            f"{today.strftime('%m-%d')}<br>{today_period}": t,
            f"{yesterday.strftime('%m-%d')}<br>{yesterday_period}": y,
            "diff": t - y,
        })

    return JsonResponse(
        data,
        safe=False,
        json_dumps_params={
            "sort_keys": False,
            "ensure_ascii": False,
        },
    )
