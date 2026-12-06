# 很多json沒有在使用，而是直接使用SCANCORE裏的JSON
from django.http import JsonResponse
from .myunit import *
from .models.models_barcode import *
from .models import work_order, PO_erp
from datetime import datetime
from django.contrib import admin
from django.db.models import Q
from django.db.models.functions import TruncDate, TruncSecond


# dict 加上新的KEY,VALUE
# arrayOutput = [{**d, new_key: new_value} for d in arrayOutput]

def json_barcode(request, barcodeDept='FG', lt=3, printed=False):
    print(lt, printed)

    df = pd.DataFrame.from_records(
        barcode.objects.filter(barcodeDept=barcodeDept, printed=printed,
                               created_at__gte=datetime.today() + timedelta(days=-lt)).values())
    # df.columns = ['#' + df.columns[i] for i in
    #                           range(0, df.columns.size)]  # 為了json的無序
    df = build_formatters(df)
    # print('json_barcode', df)
    data = df.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })


def json_barcodeKC(request, barcodeDept='KC', lt=3, printed=False):
    print(f'json_barcodeKC barcodeDept:{barcodeDept}********{lt}***********{printed}')
    df = pd.DataFrame.from_records(
        barcode_cutting.objects.filter(barcodeDept=barcodeDept, printed=printed,
                                       created_at__gte=datetime.today() + timedelta(days=-lt)).values())
    df_fixed = df.replace({np.nan: None})
    data = df_fixed.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })


def json_barcodeKC_printed(request, barcodeDept='KC', lt=3):
    print(f'json_barcodeKC barcodeDept:{barcodeDept}*******************')
    # 1. 執行聚合查詢
    # 注意：移除了 'id'，因為它會阻止相同 orderno_text 的合併
    # 先忽略dept=barcodeDept,
    queryset = InventoryOrder.objects.filter(
        created_at__gte=datetime.today() + timedelta(-lt)
    ).annotate(
        # 建立一個純日期欄位供顯示和排序
        date=TruncDate('created_at'),
        date2=TruncSecond('created_at'),

    ).values(
        'order_no',
        'jobno_text',
        'dept',
        'date',
        'date2',
        'total_qty'  # 包含日期
    ).order_by('-date','date2','-order_no')  # 使用聚合後的欄位排序

    # queryset = barcode_cutting.objects.filter(
    #     barcodeDept=barcodeDept,
    #     parent_order__isnull=True,
    #     created_at__gte=datetime.today() + timedelta(-lt)
    # ).annotate(
    #     # 建立一個純日期欄位供顯示和排序
    #     date=TruncDate('created_at')
    # ).values(
    #     'orderno_text',
    #     'process',
    #     'barcodeDept',
    #     'date'  # 包含日期
    # ).annotate(
    #     QTY=Sum('qty_int')
    # ).order_by('-date', '-orderno_text')  # 使用聚合後的欄位排序

    # 2. 轉換為 DataFrame
    df = pd.DataFrame.from_records(queryset)

    # 3. 處理格式（可選：將 date 對象轉為字串避免 JSON 報錯）
    if not df.empty:
        df['date'] = df['date'].astype(str)

    # 4. 轉換為字典
    df_fixed = df.replace({np.nan: None})
    data = df_fixed.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })


def json_barcodekcbalance(request, barcodeDept, finished=1):
    print(f'json_barcodekcbalance barcodeDept:{barcodeDept}*******************')
    df_departoptions = pd.DataFrame.from_records(
        deptoptions.objects.filter(Q(barcodeDept=barcodeDept) | Q(nextprocess=barcodeDept)).values('barcodeDept',
                                                                                                   'nextprocess'))
    barcodeDeptlist = df_departoptions[['barcodeDept', 'nextprocess']].values.flatten().tolist()
    # # print('barcodeDeptlist',barcodeDeptlist)
    print('Deptlist', barcodeDeptlist)
    df = pd.DataFrame.from_records(
        barcode_cutting.objects.filter(Q(barcodeDept__in=barcodeDeptlist)).values('barcodeDept', 'jobno_text',
                                                                                  'style_text',
                                                                                  'mpo_text', 'group_text',
                                                                                  'col_text', 'size_text',
                                                                                  'bundleno_text', 'bundlesn_text'
                                                                                  ).annotate(
            QTY=Sum("qty_int"), ))
    df = pd.pivot_table(df, index=['jobno_text', 'style_text', 'mpo_text', 'group_text',
                                   'col_text', 'size_text',
                                   'bundleno_text', 'bundlesn_text'],
                        columns=['barcodeDept'], values=['QTY'], aggfunc=['sum'],
                        )

    pivoted_columns = df.columns
    barcode_dept_columns = pivoted_columns.get_level_values('barcodeDept').unique().tolist()
    df=df.fillna(0)
    df.reset_index(drop=False, inplace=True)
    df.columns = [
        ' '.join(col).replace('sum', '').replace('QTY ', '').strip() for col in df.columns.values]
    # df['BALANCE']=df[]
    # df.columns = ['#' + df.columns[i] for i in
    #                           range(0, df.columns.size)]  # 為了json的無序
    if len(barcode_dept_columns) == 2:
        df['BALANCE'] = df[barcode_dept_columns[0]] - df[barcode_dept_columns[1]]
        if finished == 1:
            df = df[df['BALANCE'] != 0]
    data = df.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })

# def json_PCKC(request,startmon,):
#     dfcutting = pd.DataFrame.from_records(
#         barcode_cutting.objects.filter(Q(created_at__gte=di_from)).values(
#             'barcodeDept', 'mpo_text', 'col_text', 'part_text', ).annotate(QTY=Sum('qty_int'), ))  # 去掉size_text
#
#     mpo_list = dfcutting['mpo_text'].unique()
#
#     df = pd.DataFrame.from_records(
#         work_order.objects.filter(barcodeDept=barcodeDept, printed=printed,
#                                        created_at__gte=datetime.today() + timedelta(days=-lt)).values())
#     # df.columns = ['#' + df.columns[i] for i in
#     #                           range(0, df.columns.size)]  # 為了json的無序
#     data = df.to_dict('records')
#     return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })
