from tablib import Dataset
import os
# from .models.models_base import Basedata
import pandas as pd
import numpy as np
import datetime
import time, math
from datetime import timedelta
from dateutil import rrule
from pandas.api.types import is_datetime64_any_dtype as is_datetime
import openpyxl
from openpyxl.styles import Alignment, Font, NamedStyle
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.formatting.rule import Rule
from openpyxl.utils import get_column_letter
# from openpyxl.drawing.image import Image
from django.db.models import Q
from django.http import HttpResponse, StreamingHttpResponse
import re, shutil, fitz
from PIL import Image, ImageDraw, ImageFont, ImageOps

# 以下這兩行真的有用嗎？
from PIL import JpegImagePlugin

def addformula(myfilename, sheetnames):
    # wb = writer.sheets['PO PLAN']    ws = wb['PO PLAN']

    fillstart = openpyxl.styles.PatternFill('solid', fgColor='FF8C00')
    fillsms = openpyxl.styles.PatternFill('solid', fgColor='90EE90')
    fillkco = openpyxl.styles.PatternFill('solid', fgColor='D3D3D3')
    filllastplan = openpyxl.styles.PatternFill('solid', fgColor='FDE9D9')

    wb = openpyxl.load_workbook(myfilename)

    for ws in wb.worksheets:
        if ws.title in sheetnames:
            ws.cell(row=1, column=18).value = '同款'
            for row in range(2, ws.max_row + 1):
                ws.cell(row=row, column=1).number_format = 'm/d'
                # 必須都有同款


                ws.cell(row=row, column=2).value = '=IF(D' + str(row) + '="","",WORKDAY.INTL(A' + str(row) + ',L' + str(
                    row) + '+INT(MOD(A' + str(row) + ',1)+MOD(L' + str(
                    row) + ',1))' + ',17,INDIRECT("''Holiday''!$A$2:$A$101")))+MOD(A' + str(
                    row) + '+L' + str(row) + ',1)'  # 日
                ws.cell(row=row, column=2).number_format = 'm/d'

                # CR 值
                ws.cell(row=row, column=24).value = '=IF(J' + str(row) + '>20,(I' + str(
                    row) + '-B' + str(row) + ')/L' + str(row) + ',0)'
                ws.cell(row=row, column=24).number_format = '0.0'

                ws.cell(row=row, column=9).number_format = 'm/d'
                ws.cell(row=row, column=12).value = '=J' + str(row) + '/K' + str(row) + '/M' + str(row) + ''  # 天數
                ws.cell(row=row, column=12).number_format = '#0.00'

                # 第一行或者是小排程
                if (ws.cell(row=row, column=4).value[0:5] != 'START') and (
                        ws.cell(row=row, column=5).value[0:8] != 'PKI PLAN'):  # 要寫回原來的日期
                    ws.cell(row=row, column=1).value = '=OFFSET(A' + str(row) + ',-1,1)'  # 上線日
                    ws.cell(row=row, column=3).value = '=OFFSET(C' + str(row) + ',-1,0)'  # 班組
                else:
                    ws.cell(row=row, column=12).value =0

                # 針對START, SMS, KCO 的顏色處理
                if ws.cell(row=row, column=4).value[0:5] == 'START':
                    for j in range(1, ws.max_column + 1):  # 遍历当前行的所有表格
                        ws.cell(row=row, column=j).fill = fillstart
                elif ws.cell(row=row, column=5).value[0:8] == 'PKI PLAN':
                    for j in range(1, ws.max_column + 1):  # 遍历当前行的所有表格
                        ws.cell(row=row, column=j).fill = filllastplan
                elif ws.cell(row=row, column=4).value[0:3] == 'SMS':
                    for j in range(1, ws.max_column + 1):  # 遍历当前行的所有表格
                        ws.cell(row=row, column=j).fill = fillsms
                elif ws.cell(row=row, column=4).value[0:3] == 'KCO':
                    for j in range(1, ws.max_column + 1):  # 遍历当前行的所有表格
                        ws.cell(row=row, column=j).fill = fillkco
                else:
                    pass

        ws.column_dimensions["D"].width = 20
        ws.column_dimensions['Q'].width = 20
        ws.column_dimensions['R'].width = 20
        # ws.auto_filter.ref = 'A:T'
        ws.freeze_panes = 'E2'

    wb.save(myfilename)
    return True