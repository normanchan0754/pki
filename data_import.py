from .models.models_barcode import *
from .models.models_daily import *
import pandas as pd, json
from datetime import datetime, timedelta
# import random
# from django.utils import timezone
from django.db.models import OuterRef, Subquery, Sum, IntegerField, Q
from django.db.models.functions import Lower, Cast
from django.conf import settings
import os
import json
from pathlib import Path  # 為了 qrcodeKCremoteimport_stream 中的路徑處理
from .Gen_pdfrpt import generate_pdf
from .myunit import get_next_sequence_name


def cleanup_empty_masters():
    """
    刪除所有沒有關聯 dailydetail 的 dailymaster 紀錄
    """
    # 假設 dailydetail 中指向 dailymaster 的 ForeignKey
    # 沒有設定 related_name，預設會是 dailydetail_set
    # 如果你在 Model 中設定了 related_name='details'，請將下面的 dailydetail 改為 details

    empty_masters = dailymaster.objects.filter(dailydetail__isnull=True)
    count = empty_masters.count()

    if count > 0:
        empty_masters.delete()
        message = f"成功清理了 {count} 筆沒有明細的 Master 紀錄。"
    else:
        message = "沒有發現多餘的 Master 紀錄。"


def data_importfromfile(save_path, actiontype='BARCODE_RAW'):
    print(f'#################{actiontype}################')
    try:
        if actiontype == 'BARCODE_RAW':  # barcodecutting
            df = pd.read_csv(save_path)
            df.rename(columns={
                'SOURCE': 'source', 'raw': 'barcode_raw', 'PROCESS': 'process',
                'DEPT': 'barcodeDept', 'USERNAME': 'username',
            }, inplace=True)

            df['processed'] = 0
            df['created_at'] = datetime.now()

            required_cols = ['source', 'username', 'barcodeDept', 'process', 'barcode_raw', 'processed',
                             'created_at']
            df = df[required_cols]

            # 性能優化：批量創建記錄
            barcoderaw.objects.bulk_create(
                [barcoderaw(**vals) for vals in df.to_dict('records')]
            )
            barcode_cutting.objects.get_new_record('KC')
            # jobs = barcode_cutting.objects.filter(printed=0).values_list('jobno_text', flat=True).distinct()
            # # 2. 開始遍歷
            # for job in jobs:
            #     qs = barcode_cutting.objects.filter(printed=0, jobno_text=job).order_by(
            #         "jobno_text", "style_text", "mpo_text", "group_text", "col_text", "size_text", "part_text",
            #         "bundlesnstart_int"
            #     )
            #     barcodeDept = qs.values_list('barcodeDept', flat=True).first()
            #     GP = qs.values_list('group_text', flat=True).first()
            #     ordertype = barcodeDept.split("-")[-1]
            #     new_orderno = get_next_sequence_name(
            #         business_type='BARCODE_KC',
            #         category=barcodeDept,
            #     )
            #     from django.contrib.auth import get_user_model
            #     User = get_user_model()
            #     system_user = User.objects.get(username='admin')
            #     Inventory_order = InventoryOrder.objects.create(
            #         order_no=new_orderno,
            #         created_by=system_user,  # request.user 就是當前登錄的用戶對象
            #         order_type=ordertype,
            #         dept=barcodeDept,
            #         total_qty=9
            #     )
            #     # 3. 更新子表，並計算總數量
            #     items = qs
            #     total_qty = items.aggregate(total=Sum('qty_int'))['total'] or 0
            #     items.update(parent_order=Inventory_order, orderno_text=Inventory_order.order_no)
            #
            #     # 4. 回填總數量到主表
            #     Inventory_order.total_qty = total_qty
            #     Inventory_order.save()
            #     #print(f"成功創建了 {new_orderno}單據")
            #
            #     # 針對該部門過濾出對應的資料
            #     job_items = qs.values(
            #         "barcodeDept","group_text", "style_text", "mpo_text", "bundleno_text", "cuttingno_text", "part_text", "col_text",
            #         "colname_text", "size_text", "qty_int", "bundlesn_text", "poqty_int"
            #     )
            #     generate_pdf(job, new_orderno,barcodeDept,GP,job_items)
            #     job_items.update(printed=1)
        elif actiontype == 'DAILY':
            df = pd.read_json(save_path)
            path_obj = Path(save_path)
            filedate = path_obj.parent.name
            print(f'save_path{save_path}')
            for index, row in df.iterrows():
                # 取得日期字串，例如 "2026/1/25",改为取目录日期
                date_val = filedate
                # date_val = row.get('date')
                formatted_date = None
                if date_val is not None:
                    # 判斷是否已經是 Pandas 的 Timestamp 或 datetime 物件
                    if isinstance(date_val, (pd.Timestamp, datetime)):
                        formatted_date = date_val.date() if hasattr(date_val, 'date') else date_val
                    # 如果還是字串，才執行 strptime
                    elif isinstance(date_val, str):
                        try:
                            formatted_date = datetime.strptime(date_val, '%d/%m/%Y').date()
                        except ValueError:
                            # 處理不同的格式，例如 2026-01-25
                            formatted_date = pd.to_datetime(date_val).date()

                    # 2. 獲取篩選條件
                    # current_webkeywords = row.get('webkeywords', '').strip()
                    # current_name = row.get('name', '').strip()
                    # current_keywords = row.get('keywords', '').strip()

                    # 3. 執行「刪除舊數據」動作
                    # 條件：相同日期 AND 相同 webkeywords AND 相同 name AND 相同 keywords
                    if formatted_date:
                        deleted_count, _ = dailymaster.objects.filter(
                            datadate=formatted_date,
                            webkeywords=row.get('webkeywords', ''),
                            name=row.get('name', ''),
                            keywords=row.get('keywords', ''),
                        ).delete()

                        if deleted_count > 0:
                            print(f"已刪除 {formatted_date} 下相同的舊記錄 {deleted_count} 筆")

                print(f'begin to create master_obj', row)
                # 2. 建立 Master (主表)
                master_obj = dailymaster.objects.create(
                    config_id=row.get('catalogId', ''),
                    name=row.get('name', '')[:20],
                    datadate=formatted_date,  # 現在這裡會是正確的 date 物件
                    username=row.get('username', ''),
                    keywords=row.get('keywords', '')[:20],
                    description=row.get('description', '')[:50],
                    note=row.get('note', '')[:100],
                    webkeywords=row.get('webkeywords', '')[:20],
                    showTotal=row.get('showTotal', '')
                )

                # 3. 解析 records (子表)
                # 這裡 row['records'] 是一個字典: {"T1_A": "22", "T1_B": "22", ...}
                records = row.get('records', {})

                # 如果 records 是字串形式（有時 pd 讀入會變字串），則需 json.loads
                if isinstance(records, str):
                    records = json.loads(records)

                # data_import.py

                detail_list = []
                # 使用 enumerate 取得當前項目的索引作為順序依據
                # for index, (key, value) in enumerate(records.items()):
                for key, value in records.items():
                    if "_" in key:
                        parts = key.split('_', 1)
                        period_val = parts[0]
                        item_val = parts[1]
                    else:
                        period_val = key
                        item_val = ""

                    # 如果 period 是 H:MM，统一补成 HH:MM
                    if isinstance(period_val, str):
                        try:
                            period_val = datetime.strptime(period_val.strip(), "%H:%M").strftime("%H:%M")
                        except ValueError:
                            pass

                    detail_list.append(
                        dailydetail(
                            master=master_obj,
                            period=period_val,
                            item=item_val,
                            data=str(value)
                        )
                    )

                    # 使用 bulk_create 批量寫入，Django 會按列表順序執行插入
                if detail_list:
                    dailydetail.objects.bulk_create(detail_list)
            # create_test_data(count=100)
            print(f"成功匯入 {len(df)} 筆主資料及其明細。")

            empty_masters = dailymaster.objects.filter(dailydetail__isnull=True)
            count = empty_masters.count()
            if count > 0:
                empty_masters.delete()
                print(f"成功清理了 {count} 筆沒有明細的 Master 紀錄。")
            else:
                print(f"沒有發現多餘的 Master 紀錄。")

        return "Success"
    except Exception as e:
        print(f"API 請求異常: {str(e)}")
        return "Unknown"


def import_hanging_line_json(json_data):
    """
    专门用于导入吊挂线生成的 JSON 数据到 dailymaster 和 dailydetail
    json_data: 可以是 JSON 字符串，也可以是已经解析好的 list
    """
    # 1. 解析输入数据 (支持字符串或 List)
    if isinstance(json_data, str):
        data_list = json.loads(json_data)
    else:
        data_list = json_data

    current_date = datetime.now().date()
    master_count = 0
    detail_total_count = 0

    for row in data_list:
        catalog_id = row.get('catalogId', '')

        # 2. 查找是否已存在相同 config_id 的主表记录
        master_obj = dailymaster.objects.filter(config_id=catalog_id).first()

        if not master_obj:
            # 3. 如果不存在，则建立 Master
            master_obj = dailymaster.objects.create(
                config_id=catalog_id,
                name=row.get('name', ''),
                datadate=current_date,
                username=row.get('username', 'system'),
                keywords=row.get('keywords', ''),
                description=row.get('description', ''),
                note=row.get('note', 'Auto-created'),
                webkeywords=row.get('webkeywords', '')
            )
            master_count += 1
            print(f"Created new Master: {catalog_id}")
        else:
            print(f"Master exists, appending details to: {catalog_id}")

        # 4. 准备追加到 Detail 表的数据
        records = row.get('records', {})
        detail_list = []

        # 参考 DAILY 逻辑进行 key 分解 (例如 "8:30_Ph")
        for key, value in records.items():
            if "_" in key:
                parts = key.split('_', 1)
                period_val = parts[0]
                item_val = parts[1]
            else:
                period_val = key
                item_val = ""

            # 如果 period 是 H:MM，统一补成 HH:MM
            if isinstance(period_val, str):
                try:
                    period_val = datetime.strptime(period_val.strip(), "%H:%M").strftime("%H:%M")
                except ValueError:
                    pass

            detail_list.append(
                dailydetail(
                    master=master_obj,
                    period=period_val,
                    item=item_val,
                    data=str(value)
                )
            )

        # 5. 批量写入 Detail
        create_list = []

        existing = set(
            dailydetail.objects.filter(
                master=master_obj
            ).values_list(
                "period",
                "item",
            )
        )

        for detail in detail_list:

            if (detail.period, detail.item) not in existing:
                create_list.append(detail)

        if create_list:
            dailydetail.objects.bulk_create(create_list, batch_size=1000)

        detail_total_count += len(create_list)

        print("Import finished")

    return f"Import finished. New Masters: {master_count}, Total Details Added: {detail_total_count}"


# 從每個班組中取得日產值
def gendailqty(target_date_str):
    print(f'進入gendailqty')
    target_date = datetime.strptime(target_date_str, '%Y-%m-%d').date()
    # 2. 定位每個 (webkeywords, name) 當天最後一筆 Master ID
    # 必須加入 webkeywords 進行 OuterRef，否則不同組別的同名(name)數據會遺失
    last_master_ids = dailymaster.objects.filter(
        webkeywords=OuterRef('webkeywords'),
        name=OuterRef('name'),
        datadate=target_date
    ).order_by('-id').values('id')[:1]

    # 3. 執行聚合查詢：按 webkeywords 和 name 同時分組
    summary_results = dailydetail.objects.filter(
        master_id__in=Subquery(
            dailymaster.objects.filter(datadate=target_date)
            .values('webkeywords', 'name')
            .annotate(last_id=Subquery(last_master_ids))
            .values('last_id')
        )
    ).annotate(
        low_item=Lower('item')
    ).filter(
        low_item='qc'
    ).values(
        'master__webkeywords',
        'master__name'
    ).annotate(
        total_qc=Sum(Cast('data', output_field=IntegerField()))
    ).order_by('master__webkeywords', 'master__name')

    # 4. 在 Python 中按 webkeywords 進行二級分組
    temp_groups = {}
    for entry in summary_results:
        wk = entry['master__webkeywords']
        name = entry['master__name']
        val = str(entry['total_qc'])

        if wk not in temp_groups:
            temp_groups[wk] = {}

        # 格式: QC_A01
        temp_groups[wk][f"QC_{name}"] = val

    # 5. 組裝最終的字典數組 (output_data)
    output_data = []
    for wk, records in temp_groups.items():
        output_data.append({
            "catalogId": "system",
            "name": "PKI DAILY OUTPUT",
            "date": target_date.strftime('%Y/%m/%d'),
            "keywords": wk,  # keywords 帶入分組的 webkeywords
            "description": "auto generated",
            "username": "system",
            "records": records,  # 該組下的所有 QC 記錄
            "note": "auto generated",
            "webkeywords": "PKI_OUTPUT"  # webkeywords 固定為 PKI_OUTPUT
        })

    # 6. 儲存為文件
    file_name = f"daily_output_{target_date_str}.json"
    save_path = os.path.join(settings.MEDIA_ROOT, f'DAILY\\dailymanagement\\{target_date_str}', file_name)

    # 確保目錄存在
    os.makedirs(os.path.dirname(save_path), exist_ok=True)

    with open(save_path, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)
    return save_path

# def create_test_data(count=50):
#     # 準備隨機池
#     names = ['C01', 'C02', 'C08', 'C10', 'B05']
#     web_kws = ['CT', 'MT', 'PT', 'QA']
#     keywords = ['C8D', 'A12', 'X99', 'B20']
#     periods = ['T1', 'T2', 'T3', 'T4']
#     items = ['A', 'B', 'C', 'TEMP', 'HUMID']
#
#     # 取得今天日期作為基準
#     base_date = datetime.now().date()
#
#     print(f"開始建立 {count} 條測試數據...")
#
#     for i in range(count):
#         # 1. 隨機產生日期 (過去 14 天內)
#         random_days = random.randint(0, 14)
#         target_date = base_date - timedelta(days=random_days)
#
#         # 2. 隨機選取關鍵字
#         name = random.choice(names)
#         web_kw = random.choice(web_kws)
#         kw = random.choice(keywords)
#
#         # 3. 建立 Master (先刪除重複，模擬您的匯入邏輯)
#         dailymaster.objects.filter(
#             datadate=target_date,
#             webkeywords=web_kw,
#             name=name,
#             keywords=kw
#         ).delete()
#
#         master = dailymaster.objects.create(
#             config_id=f"CFG-{random.randint(1000, 9999)}",
#             name=name,
#             datadate=target_date,
#             username=f"User-{random.randint(1, 10)}",
#             keywords=kw,
#             description=f"Desc for {name}",
#             webkeywords=web_kw,
#             note="Auto-generated test data"
#         )
#
#         # 4. 建立該 Master 的 Detail (隨機產生 3-6 條紀錄)
#         details = []
#         for _ in range(random.randint(3, 6)):
#             p = random.choice(periods)
#             it = random.choice(items)
#             details.append(dailydetail(
#                 master=master,
#                 period=p,
#                 item=it,
#                 data=str(random.randint(10, 100))
#             ))
#
#         dailydetail.objects.bulk_create(details)
#
#     print(f"✅ 成功建立 {count} 筆 Master 資料及其對應的 Detail 資料！")
