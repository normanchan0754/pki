# pip install reportlab==3.6.12
from django.http import HttpResponse, JsonResponse
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Table, TableStyle, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import cm
from django.db.models import Sum
from django.conf import settings
from .models.models_barcode import barcode_cutting, InventoryOrder
from .myunit import *
from datetime import datetime
import io, json
import pandas as pd


# 簡單的寬度估算邏輯
def get_col_widths(df):
    # 取每欄最長字串長度 * 係數
    widths = []
    for col in df.columns:
        max_len = max(df[col].astype(str).map(len).max(), len(col))
        widths.append(max_len * 7)  # 7 是一個經驗數值，可微調
    return widths


# --- 頁首頁尾設置函數 ---
def my_header_footer(canvas, doc):
    canvas.saveState()

    info = getattr(doc, 'report_info', {})

    title = str(info.get('title', ''))
    orderno = str(info.get('orderno', ''))
    report_date = str(info.get('date', ''))
    dept = str(info.get('dept', ''))
    WD = str(info.get('WORKORDER', ''))
    GP = str(info.get('GROUP', ''))
    process = info.get('process', 'KC')

    page_width, page_height = doc.pagesize

    left = doc.leftMargin
    right = page_width - doc.rightMargin
    center = page_width / 2

    # 頁首基準位置
    # top = page_height - 0.65 * cm
    # KC 保持原本位置，WASH 頁首向下移
    top = page_height - (1.3 if process == 'WASH' else 0.65) * cm

    # 標題
    canvas.setFont('MSJH', 22)
    canvas.drawCentredString(center, top, title)

    canvas.setFont('MSJH', 9)

    if process == 'WASH':
        # A4 直向：資訊分兩行，避免互相重疊

        row1 = top - 0.65 * cm
        row2 = top - 1.15 * cm

        # 第一行
        canvas.drawString(left, row1, f"To:{dept}")
        canvas.drawRightString(right, row1, f"No:{orderno}")

        # 第二行
        canvas.drawString(left, row2, f"WD:{WD}")
        canvas.drawCentredString(center, row2, f"GROUP:{GP}")
        canvas.drawRightString(right, row2, f"Date:{report_date}")

    else:
        # KC：A4 橫向
        row1 = top - 0.75 * cm

        canvas.drawString(left, row1, f"To:{dept}")
        canvas.drawString(left + 2.5 * cm, row1, f"WD:{WD}")
        canvas.drawCentredString(center, row1, f"GROUP:{GP}")
        canvas.drawRightString(right, row1, f"No:{orderno}")

        row2 = row1 - 0.45 * cm
        canvas.drawRightString(right, row2, f"Date:{report_date}")

    # 頁尾
    footer_y = 1.0 * cm

    canvas.setFont('MSJH', 9)

    canvas.drawString(left, footer_y, 'NGUOI NHAN')
    canvas.drawCentredString(
        center, footer_y, f"PAGE: {doc.page}"
    )
    canvas.drawRightString(
        right, footer_y, 'NGUOI GIAO'
    )

    canvas.restoreState()
def generate_pdf_df(request):
    if request.method == 'POST':
        try:
            # 1. 數據獲取
            # 假設這裡從資料庫抓取數據
            # df = pd.DataFrame(...)
            # 這裡用你的原始邏輯模擬數據
            # id_generator = UniqueIDGenerator()
            # new_orderno = id_generator.generate()

            ids_json = request.POST.get('selected_ids', '[]')

            selected_ids = json.loads(ids_json)  # 解析字串回 list
            print(f'selected_ids:{selected_ids}')
            if not selected_ids:
                return JsonResponse({'error': '沒有選中任何數據'}, status=400)

            # data = json.loads(request.body)
            # selected_ids = data.get('selected_ids', [])
            # 性能優化：單次數據庫更新
            barcodeDept = request.POST.get('barcodeDept', '[]')
            ordertype = barcodeDept.split("-")[-1]
            new_orderno = get_next_sequence_name(
                business_type='BARCODE_KC',
                category=barcodeDept,
            )

            # updated_count = barcode_cutting.objects.filter(id__in=selected_ids).update(
            #     printed=True, orderno_text=new_orderno, ordertype_text='FG')
            # print(f"成功更新了 {updated_count} 个对象")

            Inventory_order = InventoryOrder.objects.create(
                order_no=new_orderno,
                created_by=request.user,  # request.user 就是當前登錄的用戶對象
                order_type=ordertype,
                dept=barcodeDept,
                total_qty=9
            )

            # 2. 更新選中的子表
            # barcode_cutting.objects.filter(id__in=selected_ids).update(
            #     parent_order=Inventory_order,
            #     orderno_text=Inventory_order.order_no
            # )

            # 3. 更新子表，並計算總數量
            items = barcode_cutting.objects.filter(id__in=selected_ids)  # , parent_order__isnull=True
            total_qty = items.aggregate(total=Sum('qty_int'))['total'] or 0

            items.update(parent_order=Inventory_order, orderno_text=Inventory_order.order_no)

            # 4. 回填總數量到主表
            Inventory_order.total_qty = total_qty
            Inventory_order.save()

            #print(f"成功創建了 {new_orderno}單據")

            base_qs = barcode_cutting.objects.filter(id__in=selected_ids).order_by(
                "style_text", "mpo_text", "group_text", "cuttingno_text", "bundleno_text", "bundlesn_text"
            ).values(
                "group_text", "style_text", "mpo_text", "bundleno_text", "cuttingno_text", "part_text", "col_text",
                "colname_text", "size_text", "qty_int", "bundlesn_text", "poqty_int"
            )

            df = pd.DataFrame.from_records(base_qs)

            # 3. 將 poqty_int 轉換為字符串 (Object)
            df['poqty_int'] = df['poqty_int'].astype(str)
            # 如果真的需要兩個一樣內容的列，可以手動複製
            df['qty_int'] = df['qty_int'].astype(str)

            df.rename(columns={'group_text': 'Grp', 'style_text': 'STYLE', 'mpo_text': 'MPO', 'bundlesn_text': 'SN',
                               'cuttingno_text': 'Layer', 'part_text': 'part', 'col_text': 'COLOR',
                               'colname_text': 'CLR NAME',
                               'size_text': 'Size', 'qty_int': 'QTY', 'poqty_int': 'PC', },
                      inplace=True)

            # 2. 設置 Buffer 與字體
            buffer = io.BytesIO()
            font_path = "C:/Windows/Fonts/msjh.ttc"
            pdfmetrics.registerFont(TTFont('MSJH', font_path))

            current_pagesize = landscape(A4)

            doc = BaseDocTemplate(
                buffer,
                pagesize=current_pagesize,
                leftMargin=1.5 * cm,
                rightMargin=1.5 * cm,
                topMargin=2.0 * cm,  # 頁首
                bottomMargin=1.5 * cm  # 頁尾
            )

            report_info = {'title': title, 'orderno': new_orderno, 'dept': barcodeDept,
                'date': datetime.today().strftime('%Y-%m-%d'), 'WORKORDER': WD, 'GROUP': GP,
                'process': process, }
            # --- 關鍵修改：將參數掛載到 doc 對象上 ---
            doc.report_info = report_info

            # 2. 定義內容區域 (Frame) 會自動抓取橫向後的 doc.width
            frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id='normal')

            # 將頁首頁尾函數綁定
            template = PageTemplate(id='test', frames=frame, onPage=my_header_footer)
            doc.addPageTemplates([template])

            elements = []
            styles = getSampleStyleSheet()
            styles['Normal'].fontName = 'MSJH'
            styles['Title'].fontName = 'MSJH'

            # 4. 內容添加
            # elements.append(Paragraph("條碼生產清單", styles['Title']))
            # elements.append(Spacer(1, 0.5 * cm))

            # 5. 表格處理
            data_list = [df.columns.tolist()] + df.values.tolist()

            # 自動計算寬度：doc.width / 欄位數，或者手動調整
            # col_widths = [doc.width * 0.2, doc.width * 0.4, doc.width * 0.4]
            col_widths = [30, 140, 80, 40, 40, 100, 40, 100, 50, 40, 60, 40]
            table = Table(data_list, colWidths=col_widths, repeatRows=1)  # repeatRows=1 實現 Excel 標題列重複

            table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (-1, -1), 'MSJH'),
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),

                # 針對特定列設定靠右 (ALIGN, (起始列, 起始行), (結束列, 結束行), 'RIGHT')
                # 假設最後一欄 (索引為 -1) 是數字
                ('ALIGN', (-2, 0), (-2, -1), 'LEFT'),
                # 假設倒數第二欄 (索引為 -2) 也是數字
                ('ALIGN', (-3, 0), (-3, -1), 'RIGHT'),
                # 假設倒數第二欄 (索引為 -2) 也是數字
                ('ALIGN', (-9, 0), (-9, -1), 'RIGHT'),

                ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
            ]))

            elements.append(table)

            # 6. 生成 PDF
            doc.build(elements)

            # --- 新增儲存邏輯 ---
            # 獲取 PDF 的二進位數據
            pdf_data = buffer.getvalue()

            # 定義儲存路徑 (建議在 settings.py 中定義 MEDIA_ROOT)
            save_dir = os.path.join(settings.MEDIA_ROOT, 'pdf_barcode', barcodeDept)
            if not os.path.exists(save_dir):
                os.makedirs(save_dir)

            # 使用生成的單號作為檔名
            save_filename = f"{new_orderno}.pdf"
            full_save_path = os.path.join(save_dir, save_filename)

            # 寫入本地文件
            with open(full_save_path, 'wb') as f:
                f.write(pdf_data)

            # 7. 返回 Response (改為 inline)
            buffer.seek(0)

            response = HttpResponse(buffer, content_type='application/pdf')
            # 修改為 inline 讓瀏覽器直接打開
            response['Content-Disposition'] = 'inline; filename="report.pdf"'
            # print(f'################################333{df}')
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=500)
        return response


def generate_pdf(WD, new_orderno,process,barcodeDept,GP,qs):
    df = pd.DataFrame.from_records(qs)    #要加上VALUES
    # barcodeDept = df['barcodeDept'].iloc[0]
    # GP = df['group_text'].iloc[0]
    # ordertype = barcodeDept.split("-")[-1]
    # new_orderno = get_next_sequence_name(
    #     business_type='BARCODE_KC',
    #     category=barcodeDept,
    # )
    #
    # from django.contrib.auth import get_user_model
    # User = get_user_model()
    # system_user = User.objects.get(username='admin')
    # Inventory_order = InventoryOrder.objects.create(
    #     order_no=new_orderno,
    #     created_by=system_user,  # request.user 就是當前登錄的用戶對象
    #     order_type=ordertype,
    #     dept=barcodeDept,
    #     total_qty=9
    # )
    #
    # # 3. 更新子表，並計算總數量
    # items = qs
    # total_qty = items.aggregate(total=Sum('qty_int'))['total'] or 0
    # items.update(parent_order=Inventory_order, orderno_text=Inventory_order.order_no)
    #
    # # 4. 回填總數量到主表
    # Inventory_order.total_qty = total_qty
    # Inventory_order.save()
    #
    # print(f"成功創建了 {new_orderno}單據")

    # base_qs = barcode_cutting.objects.filter(id__in=selected_ids).order_by(
    #     "jobno_text", "style_text", "mpo_text", "group_text", "col_text", "size_text", "part_text", "bundlesnstart_int"
    # ).values(
    #     "group_text", "style_text", "mpo_text", "bundleno_text", "cuttingno_text", "part_text", "col_text",
    #     "colname_text", "size_text", "qty_int", "bundlesn_text", "poqty_int"
    # )





    # 3. 將 poqty_int 轉換為字符串 (Object)
    df['poqty_int'] = df['poqty_int'].astype(str)
    # 如果真的需要兩個一樣內容的列，可以手動複製
    df['qty_int'] = df['qty_int'].astype(str)
    df = df[[
        "style_text", "mpo_text", "bundleno_text", "cuttingno_text", "part_text",
        "col_text",
        "colname_text", "size_text", "qty_int", "bundlesn_text", "poqty_int"
    ]]
    df.rename(columns={'style_text': 'STYLE', 'mpo_text': 'MPO', 'bundleno_text': 'BN',
                       'cuttingno_text': 'Layer', 'part_text': 'part', 'col_text': 'COLOR',
                       'colname_text': 'CLR NAME',
                       'size_text': 'Size', 'qty_int': 'QTY', "bundlesn_text":'SN','poqty_int': 'PC', },
              inplace=True)
    PROCESS_CONFIG = {'KC': {
        'columns': ["STYLE", "MPO", "BN", "Layer", "part", "COLOR", "CLR NAME", "Size", "QTY", "SN",
            "PC"],
        'col_widths': [170, 80, 40, 40, 100, 40, 100, 50, 40, 60, 40],
        'align': {'STYLE': 'CENTER', 'MPO': 'LEFT', 'BN': 'RIGHT', 'Layer': 'RIGHT', 'part': 'LEFT',
            'COLOR': 'CENTER', 'CLR NAME': 'LEFT', 'Size': 'CENTER', 'QTY': 'RIGHT', 'SN': 'CENTER',
            'PC': 'RIGHT', },
        'pagesize': landscape(A4),
        'margin': 1.5,
        'font_size': 8, },
        'WASH': {
            'columns': ["STYLE", "MPO", "COLOR", "CLR NAME", "Size", "QTY", "PC"],
            'align': {'STYLE': 'CENTER', 'MPO': 'LEFT', 'COLOR': 'CENTER', 'CLR NAME': 'LEFT',
                'Size': 'CENTER', 'QTY': 'RIGHT', 'PC': 'RIGHT', },
            'col_widths': [80, 85, 45, 100, 50, 50, 45],
            'pagesize': A4,
            'margin': 1.2,
            'font_size': 8, }, }

    title_map = {'KC': '裁片出庫單', 'WASH': '洗水成衣出庫單', }
    title = title_map.get(process)

    if not title:
        raise ValueError(f'不支援的 PROCESS: {process}')


    config = PROCESS_CONFIG.get(process)
    if config is None:
        raise ValueError(f'不支援的 PROCESS: {process}')
    missing_columns = [col for col in config['columns'] if col not in df.columns]
    if missing_columns:
        raise ValueError(f'缺少欄位: {missing_columns}')
    if len(config['columns']) != len(config['col_widths']):
        raise ValueError('欄位數量與 PDF 欄寬數量不一致')
    df = df[config['columns']].copy()
    col_widths = config['col_widths']

    if process == 'WASH':
        page_width = config['pagesize'][0]
        margin = config['margin'] * cm

        available_width = page_width - 2 * margin - 12
        # 自動適應
        scale = available_width / sum(col_widths)
        col_widths = [w * scale for w in col_widths]


    # 2. 設置 Buffer 與字體
    buffer = io.BytesIO()
    font_path = "C:/Windows/Fonts/msjh.ttc"
    pdfmetrics.registerFont(TTFont('MSJH', font_path))

    current_pagesize = config['pagesize']
    margin = config['margin'] * cm

    doc = BaseDocTemplate(buffer,
                          pagesize=current_pagesize,
                          leftMargin=margin,
                          rightMargin=margin,
                          #修改頁首
                          topMargin=(2.5 if process == 'WASH' else 2.0) * cm,
                          bottomMargin=1.5 * cm)

    report_info = {
        # 'title': "裁片出庫單",
        'title': title,
        'orderno': new_orderno,  # 剛剛生成的編號
        'dept': barcodeDept,  # 部門
        'date': datetime.today().strftime('%Y-%m-%d'),
        'WORKORDER':WD,
        'GROUP':GP,
        'process': process,
    }
    # --- 關鍵修改：將參數掛載到 doc 對象上 ---
    doc.report_info = report_info

    # 2. 定義內容區域 (Frame) 會自動抓取橫向後的 doc.width
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id='normal')

    # 將頁首頁尾函數綁定
    template = PageTemplate(id='test', frames=frame, onPage=my_header_footer)
    doc.addPageTemplates([template])

    elements = []
    styles = getSampleStyleSheet()
    styles['Normal'].fontName = 'MSJH'
    styles['Title'].fontName = 'MSJH'

    # 4. 內容添加
    # elements.append(Paragraph("條碼生產清單", styles['Title']))
    # elements.append(Spacer(1, 0.5 * cm))

    # 5. 表格處理
    data_list = [df.columns.tolist()] + df.values.tolist()

    # 自動計算寬度：doc.width / 欄位數，或者手動調整
    # col_widths = [doc.width * 0.2, doc.width * 0.4, doc.width * 0.4]


    table = Table(data_list, colWidths=col_widths, repeatRows=1)  # repeatRows=1 實現 Excel 標題列重複
    # 根據欄位名稱產生對齊設定
    column_align_styles = []

    for col_name, align in config.get('align', {}).items():
        if col_name in df.columns:
            col_index = df.columns.get_loc(col_name)
            column_align_styles.append(('ALIGN', (col_index, 1), (col_index, -1), align))

    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), 'MSJH'),
        ('FONTSIZE', (0, 0), (-1, -1), config['font_size']),
        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        # 根據欄位名稱覆蓋資料對齊方式
        *column_align_styles,
        # 針對特定列設定靠右 (ALIGN, (起始列, 起始行), (結束列, 結束行), 'RIGHT')
        # 假設最後一欄 (索引為 -1) 是數字
        # ('ALIGN', (-2, 0), (-2, -1), 'LEFT'),
        # # 假設倒數第二欄 (索引為 -2) 也是數字
        # ('ALIGN', (-3, 0), (-3, -1), 'RIGHT'),
        # # 假設倒數第二欄 (索引為 -2) 也是數字
        # ('ALIGN', (-9, 0), (-9, -1), 'RIGHT'),

        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
    ]))

    elements.append(table)

    # 6. 生成 PDF
    doc.build(elements)

    # --- 新增儲存邏輯 ---
    # 獲取 PDF 的二進位數據
    pdf_data = buffer.getvalue()

    # 定義儲存路徑 (建議在 settings.py 中定義 MEDIA_ROOT)
    save_dir = os.path.join(settings.MEDIA_ROOT, 'pdf_barcode', barcodeDept)
    if not os.path.exists(save_dir):
        os.makedirs(save_dir)

    # 使用生成的單號作為檔名
    save_filename = f"{new_orderno}.pdf"
    full_save_path = os.path.join(save_dir, save_filename)

    # 寫入本地文件
    with open(full_save_path, 'wb') as f:
        f.write(pdf_data)

    # 7. 返回 Response (改為 inline)
    buffer.seek(0)

# def generate_pdf_report(request):
#     # 1. 準備數據 (這裡模擬你從 Excel/CSV 讀取的數據)
#     data_list = [
#         ['STYLE', 'MPO', 'COLOR', 'QTY'],  # 表頭
#         ['HM7151', 'MNIK2507-0535B', 'CLAY GREEN', '49'],
#         ['HM7151', 'MNIK2507-0535B', 'CLAY GREEN', '49'],
#         # ... 可以從你的 request.FILES 或 Session 中獲取
#     ]
#
#     # 2. 創建一個內存緩衝區來存放 PDF
#     buffer = io.BytesIO()
#
#     # 3. 設置 PDF 文檔
#     doc = SimpleDocTemplate(buffer, pagesize=A4)
#     elements = []
#
#     # --- 關鍵：解決中文顯示問題 ---
#     # 你需要指定一個電腦裡存在的中文路徑，例如微軟正黑體
#     font_path = "C:/Windows/Fonts/msjh.ttc"  # 微軟正黑體
#     pdfmetrics.registerFont(TTFont('MSJH', font_path))
#
#     styles = getSampleStyleSheet()
#     styles['Normal'].fontName = 'MSJH'  # 設置默認字體為中文
#
#     # 4. 標題
#     title = Paragraph("<b>條碼生產清單 (ReportLab)</b>", styles['Normal'])
#     elements.append(title)
#
#     # 5. 創建表格
#     table = Table(data_list, colWidths=[100, 150, 100, 50])
#
#     # 6. 設置表格樣式
#     style = TableStyle([
#         ('FONTNAME', (0, 0), (-1, -1), 'MSJH'),  # 全局使用中文字體
#         ('BACKGROUND', (0, 0), (-1, 0), colors.grey),  # 表頭背景
#         ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),  # 表頭文字顏色
#         ('ALIGN', (0, 0), (-1, -1), 'CENTER'),  # 居中對齊
#         ('FONTSIZE', (0, 0), (-1, -1), 10),
#         ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
#         ('GRID', (0, 0), (-1, -1), 1, colors.black),  # 顯示網格
#     ])
#     table.setStyle(style)
#     elements.append(table)
#
#     # 7. 構建 PDF
#     doc.build(elements)
#
#     # 8. 返回 Response
#     buffer.seek(0)
#     response = HttpResponse(buffer, content_type='application/pdf')
#     response['Content-Disposition'] = 'attachment; filename="report.pdf"'
#     return response
