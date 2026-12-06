from django.http import HttpResponseBadRequest,HttpRequest, HttpResponse, StreamingHttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.urls import reverse
from django.shortcuts import render, redirect, get_object_or_404
from django.core.files.uploadhandler import InMemoryUploadedFile
from .forms.forms_genrep import barcodeForm  # 假設這個是您自定義的
from django import forms
from .models.models_barcode import *  # 假設這些 Models 存在
from .models.models_pki01 import PO_erp, work_order, Plan_erp
from .myunit import *  # 假設這裏包含了 build_formatters, string_to_boolean, UniqueIDGenerator, readFile, add_incremental_number, extract_text_in_parentheses, make_save_path 等輔助函數
from datetime import datetime, timedelta,time
import csv, io, json
from django.db.models import F, Q, Max, Min, Sum, Count, Value as V, Case, When, Exists, OuterRef,DateField,IntegerField, BooleanField
from .gen_qrcode import *
import pandas as pd
from django.db.models.functions import TruncDay, TruncDate
from django.db import transaction
from django.views import View
# 假設您需要 numpy 進行聚合操作
import numpy as np
import openpyxl
from openpyxl.utils.dataframe import dataframe_to_rows
from django.core.exceptions import ValidationError
import requests
from django.conf import settings
import os
#from werkzeug.utils import secure_filename
import shutil  # 為了 shutil.copy2
from pathlib import Path  # 為了 qrcodeKCremoteimport_stream 中的路徑處理
from .data_import import *
# 假設 fitz/pymupdf 不再使用，因為您說用不上
import fitz, traceback
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.utils.dateparse import parse_date



def GC_view(request):
    return render(request, 'barcode\\gc_homepage.html')

# 共用的清理函數，用來清理非KC的bundlesn
def prepare_barcode_process_df(df):
    df = df.copy()

    process_map = dict(
        deptoptions.objects.values_list(
            'barcodeDept', 'process'
        )
    )

    df['process'] = (
        df['barcodeDept']
        .map(process_map)
        .fillna('')
    )

    # 非 KC 不使用實際扎號
    df.loc[
        df['process'].ne('KC'),
        'bundlesn_text'
    ] = 'FG'

    return df
class ReportGenerator:
    def __init__(self, base_qs, selected_company):
        self.selected_company = selected_company
        self.df = pd.DataFrame.from_records(base_qs)
        self.df = self._clean_data(self.df)
        self.df = self._clean_bundlesn(self.df)
        self.df['scan_date'] = pd.to_datetime(self.df['created_at']).dt.date
        self.df['created_at'] = pd.to_datetime(self.df['created_at']).dt.date
        self.df['PC'] = self.df['poqty_int']
        self.DI_df = self.df[self.df['barcodeDept'].str.contains('-DI')].copy()
        # print(self.DI_df[self.DI_df['mpo_text']=='MTNF2605-0492B'])
        self.DI_df['DI_DATE'] = self.DI_df['scan_date']
        self.VE_df = self.df[self.df['barcodeDept'].str.contains('-VE')].copy()
        self.VE_df['VE_DATE'] = self.VE_df['scan_date']
        self.match_cols = ['process', 'jobno_text', 'col_text', 'size_text', 'part_text','bundlesn_text']
        self._init_job_col_part_map()  # 得到style_part_map  jobno_text + part #已經是在某個BARCODE DEPT的前提下了

    def _clean_data(self, df):
        # 移除時區等清洗邏輯
        return remove_timezone_from_df(df)

    def _clean_bundlesn(self,df):
        # 找出 process='WASH' 的部門
        NONKC_depts = set(
            deptoptions.objects.exclude(process='KC').values_list('barcodeDept', flat=True))
        # 只清空 WASH 製程的 bundlesn_text
        self.df.loc[self.df['barcodeDept'].isin(NONKC_depts), 'bundlesn_text'] = 'FG'
        return df
    def _clean_bundlesn(self, df):
        process_map = dict(deptoptions.objects.values_list('barcodeDept', 'process'))

        df = df.copy()
        df['process'] = df['barcodeDept'].map(process_map).fillna('')

        df.loc[df['process'].ne('KC'), 'bundlesn_text'] = 'FG'

        return df
    def _init_job_col_part_map(self):
        # 1. 找出每個 (工單+顏色) 的最早 DI 日期
        # 注意：這裡使用 transform('min') 確保每一行都標註了所屬組別的最早日期
        # self.DI_df['earliest_dt'] = self.DI_df.groupby(['jobno_text', 'col_text'])['scan_date'].transform('min')
        try:
            self.DI_df['earliest_dt'] = self.DI_df.groupby(['jobno_text', 'col_text', 'barcodeDept'])[
                'scan_date'].transform('min')
            # 2. 只篩選出最早日期的記錄作為基準
            earliest_df = self.DI_df[self.DI_df['scan_date'] == self.DI_df['earliest_dt']]
            # 3. 建立 (jobno + col) 對應的基準部位數量地圖
            # 我們將 Key 設為元組 (jobno, col) 以確保唯一性
            self.style_part = earliest_df.groupby(['jobno_text', 'col_text'])['part_text'].nunique()
            self.style_part_map = earliest_df.groupby(['jobno_text', 'col_text'])['part_text'].nunique().to_dict()



        except Exception as e:
            print("❌ 發生錯誤！詳情如下：")
            print(traceback.format_exc())  # 打印完整的報錯堆疊 (Stack Trace)
            # 也可以檢查一下數據
            # print(f"scan_date 類型: {self.DI_df['scan_date'].dtype}")
            # print(self.DI_df['scan_date'].head())

    def get_workorder(self):
        # 按WORKORDER + PC_COL 表示COLOR 的派工數
        work_orderlist = self.df['jobno_text'].unique().tolist()
        wd_qs = work_order.objects.filter(work_order_no__in=work_orderlist).values('work_order_no', 'cpo_text',
                                                                                   'col_text').annotate(
            COLQTY=Sum('orderqty_int'),
            plandate_date=Min('plandate_date'),
            planstart_date=Min('planstart_date'),
            planend_date=Max('planend_date')
        ).values('work_order_no', 'cpo_text', 'col_text', 'ftyname_text', 'COLQTY', 'plandate_date', 'planstart_date',
                 'planend_date')
        wd_df = pd.DataFrame.from_records(wd_qs)

        return wd_df
    def get_detail(self):
        match_cols = self.match_cols

        # 1. DI 按匹配鍵匯總
        # KC：保留扎號
        # 非 KC：bundlesn_text 已統一為 FG
        di_df = self.DI_df.groupby(match_cols, as_index=False, dropna=False).agg(
            scan_date=('scan_date', 'min'), DI_DATE=('DI_DATE', 'min'),
            group_text=('group_text', 'first'), style_text=('style_text', 'first'),
            mpo_text=('mpo_text', 'first'), PC=('PC', 'first'), DI_PICS=('qty_int', 'sum'))

        # 2. VE 按相同匹配鍵匯總
        ve_df = self.VE_df.groupby(match_cols, as_index=False, dropna=False).agg(
            VE_DATE=('VE_DATE', 'max'), group_text_REF=('group_text', 'first'),
            style_text_REF=('style_text', 'first'), mpo_text_REF=('mpo_text', 'first'),
            PC_REF=('PC', 'first'), VE_PICS=('qty_int', 'sum'))

        ve_df['is_back'] = True

        # 3. DI/VE 一對一匯總後再合併
        result_df = pd.merge(di_df, ve_df, on=match_cols, how='outer', validate='one_to_one')

        # 4. VE-only 記錄補齊基本資料
        for col in ['group_text', 'style_text', 'mpo_text', 'PC']:
            ref_col = f'{col}_REF'
            result_df[col] = result_df[col].fillna(result_df[ref_col])

        result_df['scan_date'] = result_df['scan_date'].fillna(result_df['VE_DATE'])

        # 5. 數量
        result_df['DI_PICS'] = pd.to_numeric(result_df['DI_PICS'], errors='coerce').fillna(0)

        result_df['VE_PICS'] = pd.to_numeric(result_df['VE_PICS'], errors='coerce').fillna(0)

        result_df['qty_int'] = result_df['DI_PICS']
        result_df['PC'] = pd.to_numeric(result_df['PC'], errors='coerce').fillna(0)

        # 6. 未返回數量
        result_df['UNRETURNED_QTY'] = (result_df['DI_PICS'] - result_df['VE_PICS'])

        # FINISHED 表示已全部返回
        result_df['FINISHED'] = (
                result_df['DI_PICS'].gt(0) & result_df['VE_PICS'].ge(result_df['DI_PICS']))

        # 7. 部位數
        result_df['parts'] = pd.Series(list(zip(result_df['jobno_text'], result_df['col_text'])),
            index=result_df.index).map(self.style_part_map)

        # 8. 明細輸出
        output_columns = ['scan_date', 'jobno_text', 'group_text', 'style_text', 'PC', 'mpo_text',
            'col_text', 'size_text', 'parts', 'part_text', 'bundlesn_text', 'qty_int', 'DI_DATE',
            'VE_DATE', 'FINISHED']

        result = result_df[output_columns].copy()

        # 9. 彙總（保留原本報表欄位）
        # 統一日期型別，避免 groupby min/max 出錯
        result_df['DI_DATE'] = pd.to_datetime(result_df['DI_DATE'], errors='coerce')
        result_df['VE_DATE'] = pd.to_datetime(result_df['VE_DATE'], errors='coerce')
        result_summary = result_df.groupby(
            ['jobno_text', 'group_text', 'style_text', 'mpo_text', 'col_text', 'parts', 'PC'],
            as_index=False, dropna=False).agg(qty_int=('qty_int', 'sum'),
            DI_PICS=('DI_PICS', 'sum'), VE_PICS=('VE_PICS', 'sum'), DI_DATE=('DI_DATE', 'min'),
            VE_DATE=('VE_DATE', 'max'))

        pd.set_option('display.max_columns', None)

        #这个结果是有COLOR 的

        #2026/6/27
        #wddf_sub = self.get_workorder()[['work_order_no', 'col_text', 'COLQTY']].drop_duplicates()
        wddf_sub = self.get_workorder()[['work_order_no', 'col_text', 'COLQTY']]
        # cpo 可能不一樣，數量會有問題

        wddf_sub['COLQTY'] = pd.to_numeric(wddf_sub['COLQTY'], errors='coerce').fillna(0)

        # 3. 【关键改动】根据关联字段分组求和，确保每个 [work_order_no, col_text] 组合只有唯一的一行
        wddf_sub_aggregated = wddf_sub.groupby(['work_order_no', 'col_text'], as_index=False)['COLQTY'].sum()
        result_summary = pd.merge(
            result_summary,
            wddf_sub_aggregated,  # 使用求和后的 DataFrame
            left_on=['jobno_text', 'col_text'],
            right_on=['work_order_no', 'col_text'],
            how='left'
        )
        # 計算出派工的片數
        result_summary['PC_PICS'] = result_summary['COLQTY'].fillna(0) * result_summary['parts']
        # print(result_summary[['col_text','parts', 'PC','qty_int','DI_PICS','VE_PICS']])
        result_summary = result_summary.groupby(
            #['jobno_text', 'group_text', 'style_text', 'mpo_text', 'PC','parts'], as_index=False).agg({
            ['jobno_text', 'group_text', 'style_text', 'mpo_text', 'PC'], as_index = False).agg({
            'parts': 'max',  # 因為不同色組部位數不一樣，取最大
            'PC_PICS': 'sum',  # 派工 片數
            'qty_int': 'sum',  # 累加總 DI 片數,已经算过了,但是有两个颜色就出问题了
            'VE_PICS': 'sum',  # 累加總 VE 片數,已经算过了,但是有两个颜色就出问题了
            'DI_PICS': 'sum',  # 累加總 VE 片數,已经算过了,但是有两个颜色就出问题了
            'DI_DATE': 'min',  # 取得所有顏色中最全的最早日期
            'VE_DATE': 'max'  # 取得所有顏色中最全的最晚日期
        })
        # print(result_summary[['parts', 'PC','qty_int','DI_PICS','VE_PICS']])



        # 多個色組時，會重複計算
        #result_summary.rename(columns={'qty_int': 'DI_PICS'}, inplace=True)
        result_summary['DI_PC_PICS'] = result_summary['DI_PICS'] - result_summary['PC_PICS']
        result_summary['VE_DI_PICS'] = result_summary['VE_PICS'] - result_summary['DI_PICS']

        result_summary_columns = [
            'jobno_text', 'group_text', 'style_text', 'mpo_text',
            'PC', 'DI_DATE', 'PC_PICS', 'DI_PICS', 'DI_PC_PICS', 'VE_PICS', 'VE_DI_PICS',
            'VE_DATE'
        ]

        qs_contract = ContractDetail.objects.select_related('Contract').filter(
            contract__company=self.selected_company).values('mpo_text', 'contract__contract_no')
        if qs_contract.exists():
            contract = pd.DataFrame.from_records(qs_contract)
            contract.rename(columns={'contract__contract_no': 'contract_no'}, inplace=True)
            result_summary = pd.merge(result_summary, contract, on=['mpo_text'], how='left')
            result_summary = result_summary.fillna('')

        return result, result_summary  # [result_summary_columns]

    def get_output(self, df):
        # 1. 基礎匯總：每日每個部位的原始掃描數量
        group_cols = ['jobno_text', 'style_text', 'PC', 'col_text', 'size_text', 'part_text']
        daily_part_sum = df.groupby(group_cols + ['scan_date'])['qty_int'].sum().reset_index()

        # 2. 計算每個部位隨時間的「累計片數」
        daily_part_sum = daily_part_sum.sort_values(by=group_cols + ['scan_date'])
        daily_part_sum['part_cum_qty'] = daily_part_sum.groupby(group_cols)['qty_int'].cumsum()

        # 3. 計算當天「所有部位片數總和」 (Daily Total Pieces)
        daily_total_pieces = daily_part_sum.groupby(
            ['jobno_text', 'style_text', 'PC', 'col_text', 'size_text', 'scan_date']
        )['qty_int'].sum().reset_index(name='DAILY_TOTAL_PIECES')

        # 4. 透視表：補全日期缺失 (ffill) 用於齊套計算
        pivot_all = daily_part_sum.pivot_table(
            index=['jobno_text', 'style_text', 'PC', 'col_text', 'size_text', 'scan_date'],
            columns='part_text',
            values='part_cum_qty'
        )

        # 填充缺失日期
        pivot_all = pivot_all.groupby(level=['jobno_text', 'style_text', 'PC', 'col_text', 'size_text']).ffill().fillna(
            0)
        final_calc = pivot_all.reset_index()

        # 5. 取得所有部位欄位
        non_part_cols = ['scan_date', 'jobno_text', 'style_text', 'PC', 'col_text', 'size_text']
        all_part_cols = [c for c in final_calc.columns if c not in non_part_cols]

        # 1. 取得標準部位數 (Vectorized Map jobno_text,col_text)
        final_calc['parts_count'] = pd.Series(
            list(zip(final_calc['jobno_text'], final_calc['col_text']))
        ).map(self.style_part_map).fillna(0).astype(int)

        # 2. 取得當前已收回部位數 (Vectorized Sum)
        # all_part_cols 是你之前定義的所有部位欄位
        final_calc['output_parts'] = (final_calc[all_part_cols] > 0).sum(axis=1)

        # 3. 計算累計齊套數 (Vectorized Min with Condition)
        # 先取最小值，然後判斷部位數是否達標
        temp_min = final_calc[all_part_cols].replace(0, np.nan).min(axis=1).fillna(0)

        final_calc['CUM_MATCH_QTY'] = np.where(
            (final_calc['output_parts'] == final_calc['parts_count']) & (final_calc['parts_count'] > 0),
            temp_min,
            0
        )

        # 7. 反推「每日齊套產出」
        final_calc = final_calc.sort_values(by=['jobno_text', 'col_text', 'PC', 'size_text', 'scan_date'])
        final_calc['DAILY_MATCH_OUTPUT'] = final_calc.groupby(
            ['jobno_text', 'style_text', 'PC', 'col_text', 'size_text']
        )['CUM_MATCH_QTY'].diff().fillna(final_calc['CUM_MATCH_QTY'])

        # 8. 計算「累計所有部位片數總和」
        final_calc['CUM_TOTAL_PIECES'] = final_calc[all_part_cols].sum(axis=1)

        # 9. 合併「當日片數總和」
        final_calc = pd.merge(
            final_calc,
            daily_total_pieces,
            on=['jobno_text', 'style_text', 'PC', 'col_text', 'size_text', 'scan_date'],
            how='left'
        ).fillna({'DAILY_TOTAL_PIECES': 0})

        # 10. 最終整理輸出欄位
        output_columns = [
            'scan_date',
            'jobno_text',
            'style_text',
            'PC',
            'col_text',
            'size_text',
            'parts_count',  # 標準部位數 (來自最早 DI 記錄)
            'output_parts',  # 截止當前已收回部位數
            'DAILY_TOTAL_PIECES',  # 當天掃描片數總和
            'CUM_TOTAL_PIECES',  # 截止當前累計片數總計
            'DAILY_MATCH_OUTPUT',  # 當天新增齊套數 (由累計差值反推)
            'CUM_MATCH_QTY',  # 截止當前累計齊套數
        ]

        return final_calc[output_columns]

    def get_output4(self, df):
        # 1. 基礎匯總：每日每個部位的數量
        group_cols = ['jobno_text', 'style_text', 'col_text', 'size_text', 'part_text']
        daily_sum = df.groupby(group_cols + ['scan_date'])['qty_int'].sum().reset_index()

        # 2. 計算每個部位的累計量
        daily_sum = daily_sum.sort_values(by=group_cols + ['scan_date'])
        daily_sum['cum_qty'] = daily_sum.groupby(group_cols)['qty_int'].cumsum()

        # 3. 透視表：將部位轉為橫向，並補全日期缺失 (ffill)
        # 這樣 4/25 的行也能看到 4/24 已經完成的部位數量
        pivot_all = daily_sum.pivot_table(
            index=['jobno_text', 'style_text', 'col_text', 'size_text', 'scan_date'],
            columns='part_text',
            values='cum_qty'
        )

        # 核心步驟：按組進行向前填充 (確保昨天的進度帶到今天)
        pivot_all = pivot_all.groupby(level=['jobno_text', 'style_text', 'col_text', 'size_text']).ffill().fillna(0)
        final_calc = pivot_all.reset_index()

        # 4. 取得所有部位欄位名稱
        non_part_cols = ['scan_date', 'jobno_text', 'style_text', 'col_text', 'size_text']
        all_part_cols = [c for c in final_calc.columns if c not in non_part_cols]

        # 5. 計算「累計齊套數」 (CUM_MATCH_QTY)
        def calculate_cum_match(row):
            # jobno_text,col_text
            target_key = (row['jobno_text'], row['col_text'])
            parts_count = self.style_part_map.get(target_key, 0)

            current_parts = row[all_part_cols]
            actual_types = (current_parts > 0).sum()

            # 只有部位種類齊全時，取各部位累計數的最小值
            if actual_types == parts_count and parts_count > 0:
                return current_parts[current_parts > 0].min()
            return 0

        final_calc['CUM_MATCH_QTY'] = final_calc.apply(calculate_cum_match, axis=1)

        # 6. 【關鍵】反推「每日產出數」 (DAILY_MATCH_OUTPUT)
        # 按組計算 CUM_MATCH_QTY 的差值 (當天累計 - 昨天累計)
        final_calc = final_calc.sort_values(by=['jobno_text', 'col_text', 'size_text', 'scan_date'])

        final_calc['DAILY_MATCH_OUTPUT'] = final_calc.groupby(
            ['jobno_text', 'style_text', 'col_text', 'size_text']
        )['CUM_MATCH_QTY'].diff().fillna(final_calc['CUM_MATCH_QTY'])

        # 7. 整理結果：只保留有產出的日期或所有日期
        output_columns = [
            'scan_date', 'jobno_text', 'style_text', 'col_text',
            'size_text', 'CUM_MATCH_QTY', 'DAILY_MATCH_OUTPUT'
        ]

        return final_calc[output_columns]

    def get_output3(self, df):
        try:
            # 1. 基礎匯總：每日每個部位的數量
            group_cols = ['jobno_text', 'style_text', 'col_text', 'size_text', 'part_text']
            daily_sum = df.groupby(group_cols + ['scan_date'])['qty_int'].sum().reset_index()

            # 2. 【關鍵修正】補齊日期缺失值 (Reindex)
            # 這是為了讓 04-24 的 "Đô Sau" 即使在 04-25 沒掃描，也能出現在 04-25 的統計裡
            # 先建立一個包含所有日期、部位組合的完整索引
            all_dates = daily_sum['scan_date'].unique()
            # 我們針對 Job+Col+Size 級別來補齊部位和日期
            idx_cols = ['jobno_text', 'style_text', 'col_text', 'size_text', 'part_text']

            # 3. 計算「截止到當前日期」的累計量
            # 先按部位排序日期
            daily_sum = daily_sum.sort_values(by=idx_cols + ['scan_date'])
            daily_sum['cum_qty'] = daily_sum.groupby(idx_cols)['qty_int'].cumsum()

            # 4. 【重要步驟】擴展數據：讓 04-25 也能看到 04-24 已經完成的部位
            # 我們將數據重新透視再填充，確保每一天都有「所有部位」的累計數
            pivot_all = daily_sum.pivot_table(
                index=['scan_date', 'jobno_text', 'style_text', 'col_text', 'size_text'],
                columns='part_text',
                values='cum_qty'
            ).groupby(level=['jobno_text', 'style_text', 'col_text', 'size_text']).ffill().fillna(0)

            # 5. 回到長表結構進行齊套計算
            final_calc = pivot_all.reset_index()

            # 獲取所有部位欄位
            non_part_cols = ['scan_date', 'jobno_text', 'style_text', 'col_text', 'size_text']
            all_part_cols = [c for c in final_calc.columns if c not in non_part_cols]

            # 6. 齊套判定邏輯
            def calculate_match(row):
                # jobno_text,col_text
                target_key = (row['jobno_text'], row['col_text'])
                # 從你預設的地圖抓取這個 Job+Col 應有的部位數
                parts_count = self.style_part_map.get(target_key, 0)

                # 找出該行中，值 > 0 的部位數量（即累計已收回的部位數）
                current_parts = row[all_part_cols]
                actual_types = (current_parts > 0).sum()

                if actual_types == parts_count and parts_count > 0:
                    return current_parts[current_parts > 0].min()  # 取所有已齊部位的最小值
                return 0

            final_calc['CUM_MATCH_QTY'] = final_calc.apply(calculate_match, axis=1)
        except Exception as e:
            print("❌ 發生錯誤！詳情如下：")
            print(traceback.format_exc())  # 打印完整的報錯堆疊 (Stack Trace)
            # 也可以檢查一下數據
            # print(f"scan_date 類型: {self.DI_df['scan_date'].dtype}")
            # print(self.DI_df['scan_date'].head())
        return final_calc[non_part_cols + ['CUM_MATCH_QTY']]

    def get_output2(self, df):
        # 1. 數據排序 (按工單、顏色、紮號、日期排序，確保累計正確)
        # df = df.sort_values(by=['jobno_text', 'col_text', 'bundlesn_text', 'part_text', 'scan_date'])
        df = df.sort_values(by=['jobno_text', 'col_text', 'part_text', 'scan_date'])
        # 2. 基礎分組：每日、每個部位的累計收回
        # 這裡的 group_cols 必須包含 col_text
        # group_cols = ['jobno_text', 'style_text', 'col_text', 'size_text', 'bundlesn_text', 'part_text']
        group_cols = ['jobno_text', 'style_text', 'col_text', 'size_text', 'part_text']
        daily_sum = df.groupby(group_cols + ['scan_date'])['qty_int'].sum().reset_index()

        # 3. 計算累計收回數 (Cumulative Sum)
        daily_sum['cum_qty'] = daily_sum.groupby(group_cols)['qty_int'].cumsum()

        # print('daily_sum',daily_sum)
        # 4. 準備每日紮號分組標籤 (用於跨部位比較)
        # bundle_day_cols = ['scan_date', 'jobno_text', 'style_text', 'col_text', 'size_text', 'bundlesn_text'] #]
        bundle_day_cols = ['scan_date', 'jobno_text', 'style_text', 'col_text', 'size_text', ]  # ]
        # 5. 計算當日該紮號累計已收回的「不重複部位數」
        daily_sum['output_parts'] = daily_sum.groupby(bundle_day_cols)['part_text'].transform('nunique')

        # 6. 取當日所有累計部位中的最小值 (即潛在齊套數)
        daily_sum['cum_min'] = daily_sum.groupby(bundle_day_cols)['cum_qty'].transform('min')
        # print('daily_sum',daily_sum)
        # 7. 【核心更正】齊套判定：對比「工單+顏色」的基準數
        # 建立一個臨時 Key 用於對齊 map
        # def check_match(row):
        #     target_key = (row['jobno_text'], row['col_text'])
        #     parts_count = self.job_col_part_map.get(target_key, 0)
        #
        #     # 如果當前部位種類數等於基準數，則返回最小值，否則為 0
        #     if row['output_parts'] == parts_count and parts_count > 0:
        #         return row['cum_min']
        #     return 0

        # 使用 apply 或是先 Map 再比較 (Map 效能較佳)
        # 這裡示範更高效的 Map 做法 jobno_text,col_text：
        daily_sum['parts_count'] = pd.Series(
            list(zip(daily_sum['jobno_text'], daily_sum['col_text']))
        ).map(self.style_part_map)

        # print('daily_sum',daily_sum)
        daily_sum['CUM_MATCH_QTY'] = np.where(
            daily_sum['output_parts'] == daily_sum['parts_count'],
            daily_sum['cum_min'],
            0
        )

        # 8. 去重，保留每日最終累計結果
        final_daily = daily_sum.drop_duplicates(bundle_day_cols, keep='last').copy()

        return final_daily[bundle_day_cols + ['CUM_MATCH_QTY']]


# --- 表單定義 ---
class Gen_query1_Form(forms.Form):  # 按成衣交期查詢
    # 潛在錯誤修正：end_date 的 label 應修改，避免與 start_date 重複
    start_date = forms.DateField(
        widget=forms.TextInput(attrs={'class': 'flatpickr', 'placeholder': 'YYYY-MM-DD'}),
        input_formats=['%Y/%m/%d', '%Y-%m-%d'],
        label='開始日期'
    )
    end_date = forms.DateField(
        widget=forms.TextInput(attrs={'class': 'flatpickr', 'placeholder': 'YYYY-MM-DD'}),
        input_formats=['%Y/%m/%d', '%Y-%m-%d'],
        label='結束日期'  # 修正 label
    )
    di_from = forms.DateField(
        widget=forms.TextInput(attrs={'class': 'flatpickr', 'placeholder': 'YYYY-MM-DD'}),
        input_formats=['%Y/%m/%d', '%Y-%m-%d'],
        label='掃描開始日期'  # 修正 label
    )
    # 潛在錯誤修正：initial 應為 None，在 __init__ 中設定
    barcodeDept = forms.ChoiceField(required=True)

    def __init__(self, *args, **kwargs):
        super(Gen_query1_Form, self).__init__(*args, **kwargs)
        # 性能優化：避免在每次初始化時重複計算 Today
        today = datetime.today()
        start_date = today
        end_date = today + timedelta(days=90)
        di_from = today + timedelta(days=-15)

        self.fields['start_date'].initial = start_date.strftime('%Y-%m-%d')
        self.fields['end_date'].initial = end_date.strftime('%Y-%m-%d')
        self.fields['di_from'].initial = di_from.strftime('%Y-%m-%d')

        # 性能優化：減少數據庫查詢次數，一次性取回數據並設定 choices
        dept_choices = deptoptions.objects.filter(
            ~Q(nextprocess=''), Q(process='KC')
        ).order_by('nextprocess').values_list('nextprocess', 'nextprocess')

        # 確保 'ALL' 選項存在，這是原代碼的 initial 值
        default_choices = [('ALL', 'ALL')]
        # 潛在錯誤修正：choices 應包含所有選項
        self.fields['barcodeDept'].choices = tuple(default_choices) + tuple(dept_choices)
        self.fields['barcodeDept'].initial = 'ALL'


# --- 輔助函數 ---
def modify_dataframe(df):
    """
    修改 DataFrame，將 KEY='GROUP' 的 RAW 值填充到後續行的 GROUP 欄位中。
    性能優化：使用 Pandas 的 fillna(method='ffill') 結合條件操作，比 for 迴圈高效。
    """
    if df.empty:
        return df

    # 確保 GROUP 欄位存在
    if 'GROUP' not in df.columns:
        df['GROUP'] = None

    # 找出 KEY == 'GROUP' 的行，將 RAW 值複製到 GROUP 欄位
    group_rows = df['KEY'] == 'GROUP'
    df.loc[group_rows, 'GROUP'] = df.loc[group_rows, 'RAW']

    # 處理第一行不是 GROUP 的情況
    if df.iloc[0]['KEY'] != 'GROUP':
        # 潛在錯誤修正：原代碼強制為 'PKI'，這裡用 'PKI' 填充第一個 None
        if df.loc[0, 'GROUP'] is None:
            df.loc[0, 'GROUP'] = 'PKI'

    # 使用前向填充 (forward fill) 將 GROUP 值向下傳播
    df['GROUP'].ffill(inplace=True)

    # 刪除 KEY == 'GROUP' 的行，因為它們只是標記
    # return df[df['KEY'] != 'GROUP'].copy() # 如果需要刪除，則取消註釋這行
    return df


def get_barcode_dept_list(barcodeDept):
    """
    輔助函數：根據 nextprocess 獲取所有 barcodeDept 的列表。

    """
    # 建立基礎 QuerySet
    qs = deptoptions.objects.filter(used_bool=True)

    if barcodeDept != 'ALL':
        # 使用 Q 對象處理 OR 邏輯
        qs = qs.filter(Q(barcodeDept=barcodeDept) | Q(nextprocess=barcodeDept))

    # .values_list(..., flat=True) 會直接返回 ['DEPT1', 'DEPT2']
    # .distinct() 可以防止出現重複的部門名稱
    dept_list = list(qs.values_list('barcodeDept', flat=True).distinct())

    print("*******************", barcodeDept, "Result:", dept_list)
    return dept_list


def get_po_erp_qs(start_date, end_date):
    """
    輔助函數：獲取 PO_erp 的聚合查詢集，避免重複查詢。
    """
    return PO_erp.objects.filter(
        pocrd_date__gte=start_date, pocrd_date__lte=end_date,
    ).values('mpo_text', 'col_text').annotate(
        POQTY=Sum('poqty_int'),
        PCQTY=Sum('pcqty_int')
    ).values('buy_text', 'customer_text', 'mpo_text', 'col_text', 'ftystyle_text', 'POQTY', 'PCQTY')


# --- JSON 數據視圖 ---

def json_kcbalancettl(request, barcodeDept, start, end, di_from):
    """
    生成總計表 (TTL)。
    性能優化：在 ORM 層使用 TruncDate 和聚合，減少 Pandas 內存使用和處理時間。
    """
    barcodeDeptlist = get_barcode_dept_list(barcodeDept)
    print(f'查詢：{barcodeDeptlist}')
    # 性能優化：使用 TruncDate 替代 Cast('created_at', output_field=DateField())，更符合 ORM 慣例
    qs = barcode_cutting.objects.filter(
        Q(barcodeDept__in=barcodeDeptlist),
        # 潛在錯誤修正：created_at__gte 應使用 di_from，而不是固定減 10 天
        Q(created_at__gte=di_from),
        created_at__isnull=False
    ).annotate(
        # date=TruncDate('created_at')  # ORM 級別的日期截斷
        # date = F('created_at__date')
        date=TruncDay('created_at')
    ).values(
        'barcodeDept', 'date'  # 分組依據
    ).annotate(
        QTY=Sum('qty_int')
    ).order_by('date')
    # qs = barcode_cutting.objects.filter(
    #     Q(barcodeDept__in=barcodeDeptlist),
    #     Q(created_at__gte=di_from),
    #     created_at__isnull=False
    # ).values(
    #     'barcodeDept',
    #     # 直接使用 __date 查找，它會將 DateTimeField 轉為 DateField
    #     date=F('created_at__date')
    # ).annotate(
    #     QTY=Sum('qty_int')
    # ).order_by('date')
    df = pd.DataFrame.from_records(qs)
    if df.empty:
        return JsonResponse([], safe=False)

    df['DAY'] = pd.to_datetime(df['date']).dt.strftime('%m%d')
    df = df.fillna('')
    # 性能優化：直接使用 aggfunc='sum'
    df_pivot = pd.pivot_table(df,
                              index=['barcodeDept'],
                              columns=['DAY'],
                              values=['QTY'],
                              aggfunc='sum',
                              fill_value=0)  # 減少一次 fillna(0)

    df_pivot.reset_index(inplace=True)

    # 性能優化：簡化列名處理
    new_columns = []
    for col in df_pivot.columns:
        if isinstance(col, tuple):
            # 處理 MultiIndex: ('QTY', '0101') 或 ('barcodeDept', '')
            if col[0] == 'QTY':
                new_columns.append(col[1])
            else:
                new_columns.append(col[0])  # 應為 'barcodeDept'
        else:
            new_columns.append(col)  # 處理單層 index

    df_pivot.columns = new_columns

    # 移除可能重複的 'barcodeDept' 列，只保留 index 的那一列
    if 'barcodeDept' in df_pivot.columns and df_pivot.columns[0] != 'barcodeDept':
        df_pivot = df_pivot.drop(columns='barcodeDept')

    df_pivot.columns = ['#' + col for col in df_pivot.columns]  # 為了 json 的無序

    # 假設 build_formatters 是一個通用的格式化函數
    df_pivot = build_formatters(df_pivot, 0)

    data = df_pivot.to_dict('records')
    # 性能優化：保持原有的 json 參數設定
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })


def json_kcbalancelist(request, barcodeDept, start, end, di_from):
    """
    生成列表數據 (List)。
    性能優化：減少數據庫查詢次數、簡化 Pandas 列處理、使用更高效的差異計算。
    """
    barcodeDeptlist = get_barcode_dept_list(barcodeDept)

    # 性能優化：使用輔助函數獲取 ERP 數據
    dferp_qs = get_po_erp_qs(start, end)
    dferp = pd.DataFrame.from_records(dferp_qs)
    mpo_list = dferp['mpo_text'].unique()

    # 獲取掃描數據
    df_scan_qs = barcode_cutting.objects.filter(
        Q(created_at__gte=di_from),
        Q(mpo_text__in=mpo_list),
        Q(barcodeDept__in=barcodeDeptlist)
    ).values('jobno_text', 'barcodeDept', 'mpo_text', 'col_text', 'part_text').annotate(QTY=Sum('qty_int'))

    df_scan = pd.DataFrame.from_records(df_scan_qs)

    if df_scan.empty:
        return JsonResponse([], safe=False)
    # print('****************************', df_scan)
    # 性能優化：合併
    df = pd.merge(df_scan, dferp, on=["mpo_text", 'col_text'], how='left')

    # 性能優化：樞紐分析
    df_pivot = pd.pivot_table(df,
                              index=['jobno_text', 'customer_text', 'buy_text', 'ftystyle_text', 'mpo_text', 'col_text',
                                     'part_text',
                                     'POQTY', 'PCQTY'],
                              columns=['barcodeDept'],
                              values=['QTY'],
                              aggfunc='sum',
                              fill_value=0  # 減少一次 fillna(0)
                              )

    df_pivot.reset_index(inplace=True)
    # 性能優化：簡化列名處理
    new_columns = []
    for col in df_pivot.columns.values:
        # 處理 MultiIndex: (名稱, '') 或 (名稱, 具體值)
        if isinstance(col, tuple):
            if col[0] == 'QTY':
                new_columns.append(col[1])  # 獲取 barcodeDept 值
            else:
                new_columns.append(col[0])  # 獲取 Index 名稱
        else:
            new_columns.append(col)

    df_pivot.columns = new_columns

    # 性能優化：更穩健地處理差異計算
    dept_di = barcodeDeptlist[0] if barcodeDeptlist else None

    # 獲取實際存在的部門欄位值
    di_qty = df_pivot[dept_di] if dept_di in df_pivot.columns else 0

    df_pivot['DI-PC'] = di_qty - df_pivot['PCQTY']  # 假設 PCQTY 是 index 帶入的欄位名

    # 處理 VE-DI (假設 barcodeDeptlist[1] 存在)
    if len(barcodeDeptlist) > 1:
        dept_ve = barcodeDeptlist[1]
        ve_qty = df_pivot[dept_ve] if dept_ve in df_pivot.columns else 0
        df_pivot['VE-DI'] = ve_qty - di_qty
    else:
        # 如果只有一個部門，VE-DI 欄位可以設為 0 或忽略
        df_pivot['VE-DI'] = 0

    df_pivot['SN'] = df_pivot.groupby(['mpo_text', 'col_text']).cumcount() + 1
    df_pivot = build_formatters(df_pivot, 0)

    # 提高可讀性：統一變量名和欄位重命名
    df_pivot.rename(columns={'customer_text': 'CST', 'buy_text': 'BUY', 'ftystyle_text': 'STYLE',
                             'mpo_text': 'MPO', 'col_text': 'COL',
                             'part_text': 'PART', 'POQTY': 'PO', 'PCQTY': 'PC'}, inplace=True)

    df_pivot.columns = ['#' + col for col in df_pivot.columns]  # 為了 json 的無序
    data = df_pivot.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })


def json_kcbalancedetail(request, barcodeDept, start, end, di_from):
    """
    生成明細表 (Detail)。
    """
    barcodeDeptlist = get_barcode_dept_list(barcodeDept)

    # 性能優化：使用輔助函數獲取 ERP 數據
    dferp_qs = get_po_erp_qs(start, end)
    dferp = pd.DataFrame.from_records(dferp_qs)
    mpo_list = dferp['mpo_text'].unique()

    # 獲取掃描明細數據
    df_detail_qs = barcode_cutting.objects.filter(
        Q(created_at__gte=di_from), Q(mpo_text__in=mpo_list),
        Q(barcodeDept__in=barcodeDeptlist), Q(created_at__isnull=False)
    ).annotate(
        date=TruncDate('created_at')
    ).values(
        'barcodeDept', 'jobno_text', 'style_text', 'mpo_text', 'col_text', 'part_text', 'size_text',
        'poqty_int', 'qty_int', 'group_text', 'cuttingno_text', 'bundleno_text',
        'bundlesn_text', 'date'  # 確保 date 包含在 values 中
    ).order_by('date', 'barcodeDept', 'mpo_text')

    df = pd.DataFrame.from_records(df_detail_qs)

    if df.empty:
        return JsonResponse([], safe=False)

    # 性能優化：這個視圖不需要 Pivot，原代碼中的 Pivot 邏輯是多餘且效率低下的
    # 原始代碼：
    # df = pd.pivot_table(df, index=[...], values=['qty_int', ], aggfunc='first', )
    # 性能優化：移除 pivot_table，直接使用 df

    # 重命名欄位
    df.rename(columns={'barcodeDept': 'DI-VE', 'style_text': 'STYLE',
                       'mpo_text': 'MPO', 'col_text': 'COL',
                       'size_text': 'SIZE', 'part_text': 'PART', 'poqty_int': 'PO', 'qty_int': 'QTY',
                       'group_text': 'GROUP', 'cuttingno_text': 'LAY', 'bundleno_text': 'BL',
                       'bundlesn_text': 'SN'}, inplace=True)

    df = build_formatters(df, 0)
    df.columns = ['#' + col for col in df.columns]  # 為了 json 的無序
    data = df.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })


# --- Web 視圖 (Rendered Views) ---

def kcbalance_list(request):
    """
    渲染 KC Balance 列表頁面。
    """
    dataurl = ''
    ttlurl = ''
    if request.method == "POST":
        form = Gen_query1_Form(request.POST)
        if form.is_valid():
            cleaned_data = form.cleaned_data
            jsonname = request.POST.get('json')  # Get the button's value

            # 性能優化：避免重複取值，單個時數組變成了字串
            raw_dept = cleaned_data.get("barcodeDept")
            # 強制轉換為列表：如果是字串就包成列表，如果是列表就保持原樣
            # if isinstance(raw_dept, str):
            #     barcode_dept = [raw_dept]
            # else:
            #     barcode_dept = list(raw_dept) if raw_dept else []

            barcode_dept = cleaned_data["barcodeDept"]
            start_date = cleaned_data["start_date"].strftime('%Y-%m-%d')
            end_date = cleaned_data["end_date"].strftime('%Y-%m-%d')
            di_from = cleaned_data["di_from"].strftime('%Y-%m-%d')
            # 簡化 URL 參數傳遞
            url_kwargs = {
                'barcodeDept': barcode_dept,
                'start': start_date,
                'end': end_date,
                'di_from': di_from
            }

            ttlurl = reverse('pkiapp:json_kcbalancettl', kwargs=url_kwargs)
            # 潛在錯誤修正：確認 pkiapp:jsonname 路由是否存在

            if isinstance(raw_dept, str):  # 如果只有單個時，CLEAN DATA 返回的是字串
                dataurl = reverse('pkiapp:' + jsonname, kwargs=url_kwargs)
            else:
                dataurl = {}  # 不顯示
    else:
        form = Gen_query1_Form()

    print(dataurl)
    context = {'form': form, 'ttlurl': ttlurl, 'dataurl': dataurl}
    return render(request, 'kcbalance_list.html', context)


# --- 上傳/導入視圖 ---

@csrf_exempt
def upload_csv(request: HttpRequest) -> HttpResponse:
    """
    接收純 CSV 文本作為 POST 請求體。
    """
    if request.method == 'POST' and request.content_type == 'text/csv':
        try:
            csv_data = request.body.decode('utf-8')
            csv_file = io.StringIO(csv_data)
            reader = csv.reader(csv_file)
            header = next(reader)
            # 性能優化：避免創建不必要的 data 列表
            # data = list(reader)

            # 在這裡處理您的 CSV 數據 (header 和 data)
            print("Received CSV Header:", header)
            # print("Received CSV Data:", data)

            # TODO: 實際的數據庫寫入邏輯應放在此處

            return JsonResponse({'code': 0, 'message': '操作成功'})
        except Exception as e:
            return JsonResponse({'code': 1, 'message': f'操作失敗，原因: {str(e)}'}, status=400)
    else:
        return JsonResponse({'code': 1, 'message': '操作失敗，原因: 無效的請求或 Content-Type'}, status=400)




@csrf_exempt
def upload_file(request: HttpRequest) -> HttpResponse:
    """
    接收多部分表單上傳的 CSV 文件。
    """
    if request.method == 'POST' and 'csv_file' in request.FILES:
        uploaded_file: InMemoryUploadedFile = request.FILES['csv_file']
        if uploaded_file.name and uploaded_file.name.endswith('.csv'):
            try:
                # 性能優化：直接從上傳文件讀取，而不是先讀取到內存再 StringIO
                csv_file = io.StringIO(uploaded_file.read().decode('utf-8'))
                reader = csv.reader(csv_file)
                header = next(reader)
                data = list(reader)

                # TODO: 數據庫寫入邏輯

                print("Uploaded CSV Header:", header)
                # print("Uploaded CSV Data:", data)
                return JsonResponse({'code': 0, 'message': '操作成功'})
            except Exception as e:
                return JsonResponse({'code': 1, 'message': f'操作失敗，原因: 文件處理錯誤 {str(e)}'}, status=400)
        else:
            return JsonResponse({'code': 1, 'message': '操作失敗，原因: 無效的文件類型'}, status=400)
    else:
        return JsonResponse({'code': 1, 'message': '操作失敗，原因: 無效的請求或未找到文件'}, status=400)


# --- 打印視圖 (Views for Print) ---

def barcode_print(request, barcodeDept='FG', lt=3, printed=False):  # FG print
    """
    FG 打印視圖。
    """
    data = []
    process = 'FG'

    # 性能優化：將 default 參數處理移到表單初始化外
    lt_days = timedelta(days=-lt)
    if request.method == "POST":
        form = barcodeForm(request.POST, process_param=process)
        if form.is_valid():
            cleaned_data = form.cleaned_data
            barcodeDept = cleaned_data["barcodeDept"]
            lt = cleaned_data["lt"]
            lt_days = timedelta(days=-lt)
            printed = string_to_boolean(cleaned_data["showprinted_boolean"])

            # 假設 get_new_record 是一個同步生成新記錄的方法
            print('barcode_print running.........')
            # barcode.objects.get_new_record(process)

            # 性能優化：使用 .filter() 結合 Q() 查詢，減少數據庫負載
            qs = barcode.objects.filter(
                process=process,
                barcodeDept=barcodeDept,
                printed=printed,
                created_at__gte=datetime.today() + lt_days  # 使用 lt_days 變量
            ).order_by('-created_at').values()

            data = pd.DataFrame.from_records(qs).to_dict('records')
    else:
        form = barcodeForm(process_param=process)

    context = {
        'form': form,
        'data_list': data,
        'barcodeDept': barcodeDept,
        'process': process,
        'lt': lt,
        'printed': printed,
    }
    return render(request, 'print_barcode_FG.html', context)


def barcode_fg_print(request, barcodeDept='FG', lt=3, printed=False):  # KC print
    """
    KC 打印視圖。
    可讀性/維護性優化：將 API 配置讀取提取出來。
    """
    data = []
    process = 'FG'
    # 把涉及的部門也變成列表傳入

    # 可讀性/維護性優化：集中讀取配置，減少重複的數據庫查詢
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
    try:
        dept_options_qs = deptoptions.objects.filter(process=process, used_bool=True).values(
            'barcodeDept',
        )
    except dept_options_qs.DoesNotExist:
        print("Warning: dept options configuration not found.")

    lt_days = timedelta(days=-lt)

    if request.method == "POST":
        form = barcodeForm(request.POST, process_param=process)
        if form.is_valid():
            cleaned_data = form.cleaned_data
            barcodeDept = cleaned_data["barcodeDept"]
            lt = cleaned_data["lt"]
            lt_days = timedelta(days=-lt)
            printed = string_to_boolean(cleaned_data["showprinted_boolean"])

            # 改為barcode_fg
            # barcode_cutting.objects.get_new_record(process)

            # 性能優化：使用 .filter() 結合 Q() 查詢
            qs = barcode_cutting.objects.filter(
                process=process,
                barcodeDept=barcodeDept,
                printed=printed,
                created_at__gte=datetime.today() + lt_days
            ).order_by('-created_at').values()

            data = pd.DataFrame.from_records(qs).to_dict('records')
    else:
        form = barcodeForm(process_param=process)

    context = {
        'form': form,
        'data_list': data,
        'barcodeDept': barcodeDept,
        'process': process,
        'lt': lt,
        'vercelUrl': API_BASE,
        'apikey': API_KEY,
        'printed': printed,
        'depts': dept_options_qs
    }
    return render(request, 'print_barcode_FG.html', context)


@csrf_exempt
def barcode_FG_printXLS(request, barcodeDept=''):  # 打印文件，並記錄
    """
    KC 打印並生成 XLS 文件。
    性能優化：優化 ORM 查詢。
    """
    if request.method == 'POST' and request.content_type == 'application/json':
        try:
            # id_generator = UniqueIDGenerator()
            # new_orderno = id_generator.generate()
            new_orderno = get_next_sequence_name(
                business_type='BARCODE_KC',
                category=barcodeDept
            )

            array_data = json.loads(request.body.decode('utf-8'))
            id_list = [int(s) for s in array_data]
            # 性能優化：單次數據庫更新,改為fg
            # updated_count = barcode_cutting.objects.filter(id__in=id_list).update(
            #     printed=True, orderno_text=new_orderno, ordertype_text='KC')
            # print(f"成功更新了 {updated_count} 个对象")

            Inventory_order = InventoryOrder.objects.create(
                order_no=new_orderno,
                created_by=request.user,  # request.user 就是當前登錄的用戶對象
            )

            items = barcode_cutting.objects.filter(id__in=id_list)  # , parent_order__isnull=True
            total_qty = items.aggregate(total=Sum('qty_int'))['total'] or 0

            items.update(parent_order=Inventory_order, orderno_text=Inventory_order.order_no)
            # 4. 回填總數量到主表
            Inventory_order.total_qty = total_qty
            Inventory_order.save()

            # # 2. 更新選中的子表
            # barcode_cutting.objects.filter(id__in=selected_ids).update(
            #     parent_order=Inventory_order,
            #     orderno_text=Inventory_order.order_no
            # )

            try:
                FILENAME = LOG_File.objects.get(memo_text='CUTTING PRODUCT').F_file.path
            except (LOG_File.DoesNotExist, AttributeError):
                return JsonResponse({'status': 'error', 'message': 'Source file not found'}, status=404)

            NEW_FILENAME = add_incremental_number(FILENAME)
            try:
                shutil.copy2(FILENAME, NEW_FILENAME)
            except Exception as e:
                print(f"複製文件時出錯：{e}")
                return JsonResponse({'status': 'error', 'message': f'文件複製失敗: {e}'}, status=500)

            # 性能優化：在 ORM 層完成數據獲取和排序
            base_qs = barcode_cutting.objects.filter(id__in=id_list).order_by(
                "style_text", "mpo_text", "group_text", "cuttingno_text", "bundleno_text", "bundlesn_text"
            ).values(
                "group_text", "style_text", "mpo_text", "col_text", "size_text", "bundleno_text",
                "cuttingno_text", "part_text", "colname_text", "bundlesn_text",
                "qty_int", "cpo_text"
            )

            # 數據處理：提取 PC
            base_qs1 = [{**item, 'PC': extract_text_in_parentheses(item['cpo_text']), }
                        for item in base_qs]

            valuelist = ["group_text", "style_text", "mpo_text", "bundleno_text", "cuttingno_text", "part_text",
                         "col_text", "colname_text", "size_text", "qty_int", "bundlesn_text", "PC"]

            try:
                UPDATE_FILE(NEW_FILENAME, base_qs1, 'order', barcodeDept or 'order', valuelist, 2)
            except Exception as e:
                print(f'UPDATE_BALANCE FALSE: {e}')

            outputname = 'pki_scan.xlsx'

            response = StreamingHttpResponse(readFile(NEW_FILENAME))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

            return response

        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
        except Exception as e:
            return JsonResponse(
                {'status': 'error', 'message': str(e)},
                status=500,
                content_type='application/json'
            )


def generate_cutting_df(barcodeDept):  # 將未打印的生成編號
    qs = barcode_cutting.objects.filter(
        process='KC',
        printed=0,
    ).values('orderno_text', 'process', 'barcodeDept', 'style_text', 'group_text').annotate(
        QTY=Sum('qty_int')).order_by('-created_at').values('orderno_text', 'process', 'barcodeDept')

    data = pd.DataFrame.from_records(qs).to_dict('records')

    ordertype = barcodeDept.split("-")[-1]
    new_orderno = get_next_sequence_name(
        business_type='BARCODE_KC',
        category=barcodeDept,
    )

    return


def barcode_kc_print(request, barcodeDept='KC', lt=3, printed=False):
    # process = 'KC'
    process = request.GET.get('process', 'KC')
    # 取得 GET 查詢參數
    barcodeDept = request.GET.get('barcodeDept', barcodeDept)
    lt = request.GET.get('lt', 3)

    try:
        lt = int(lt)
        if lt <= 0:
            lt = 3
    except (ValueError, TypeError):
        lt = 3

    printed = int(str(request.GET.get('printed', printed)).lower() in ('true', '1', 'on'))
    try:
        lt = max(0, int(lt))
    except (ValueError, TypeError):
        lt = 3

    # API 配置
    api_config = dict(
        Basedata.objects.filter(
            myname='VERCEL',
            mydesc__in=['URL', 'API_KEY']
        ).values_list('mydesc', 'para1')
    )

    API_BASE = api_config.get('URL', '')
    API_KEY = api_config.get('API_KEY', '')

    process_list = list(
        processes.objects.filter(used_bool=True).order_by('process').values_list('process',
                                                                                 flat=True).distinct())

    if process not in process_list:
        process = process_list[0] if process_list else ''
    # 部門列表
    dept_list = list(
        deptoptions.objects.filter(
            process=process,
            used_bool=True
        ).order_by('barcodeDept')
        .values('barcodeDept')
        .distinct()
    )

    # 保證預設部門有效
    valid_depts = [d['barcodeDept'] for d in dept_list]

    if barcodeDept not in valid_depts:
        barcodeDept = valid_depts[0] if valid_depts else ''

    context = {'processes': process_list,
        'barcodeDept': barcodeDept,
        'process': process,
        'lt': lt,
        'vercelUrl': API_BASE,
        'apikey': API_KEY,
        'printed': printed,
        'depts': dept_list,
    }

    return render(
        request,
        # 'barcode/print_barcode_KC.html',
        'barcode/barcode_home.html',
        context
    )


@require_POST
def barcode_KC_printPDF(request):

    barcodeDept = request.POST.get('barcodeDept', '').strip()
    process = request.POST.get('process', '').strip()

    if not barcodeDept or not process:
        return HttpResponseBadRequest(
            'barcodeDept 和 process 不能為空'
        )

    try:
        jobs = barcode_cutting.objects.filter(printed=0, barcodeDept=barcodeDept).values_list('jobno_text',
                                                                           flat=True).distinct()
        # 2. 開始遍歷
        for job in jobs:
            qs = barcode_cutting.objects.filter(printed=0, jobno_text=job, barcodeDept=barcodeDept).order_by(
                "jobno_text", "style_text", "mpo_text", "group_text", "col_text", "size_text", "part_text",
                "bundlesnstart_int"
            )
            # barcodeDept = qs.values_list('barcodeDept', flat=True).first()
            GP = qs.values_list('group_text', flat=True).first()
            ordertype = barcodeDept.split("-")[-1]

            business_type_map = {'KC': 'BARCODE_KC', 'WASH': 'WASH_DK', }
            business_type = business_type_map.get(process)
            if not business_type:
                raise ValueError(f'不支援的 PROCESS: {process}')

            new_orderno = get_next_sequence_name(business_type=business_type,
                category=barcodeDept, )

            from django.contrib.auth import get_user_model
            User = get_user_model()
            system_user = User.objects.get(username='admin')

            print(job, '...............................')
            Inventory_order = InventoryOrder.objects.create(
                order_no=new_orderno,
                created_by=system_user,  # request.user 就是當前登錄的用戶對象
                order_type=ordertype,
                jobno_text=job,
                dept=barcodeDept,
                total_qty=9
            )
            # 3. 更新子表，並計算總數量
            items = qs
            total_qty = items.aggregate(total=Sum('qty_int'))['total'] or 0
            items.update(parent_order=Inventory_order, orderno_text=Inventory_order.order_no)

            # 4. 回填總數量到主表
            Inventory_order.total_qty = total_qty
            Inventory_order.save()
            print(f"成功創建了 {new_orderno}單據")

            # 針對該部門過濾出對應的資料
            job_items = qs.values(
                "barcodeDept", "group_text", "style_text", "mpo_text", "bundleno_text", "cuttingno_text",
                "part_text",
                "col_text",
                "colname_text", "size_text", "qty_int", "bundlesn_text", "poqty_int"
            )
            try:
                generate_pdf(job, new_orderno, process,barcodeDept, GP, job_items)
                job_items.update(printed=1)
            except Exception as e:
                print("❌ 發生錯誤！詳情如下：")
                print(traceback.format_exc())  # 打印完整的報錯堆疊 (Stack Trace)
        return JsonResponse({'status': 'success', 'message': '成功生成PDF'}, status=200)
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
    except Exception as e:
        return JsonResponse(
            {'status': 'error', 'message': str(e)},
            status=500,
            content_type='application/json'
        )


@csrf_exempt  # 打印進度表
def barcode_KC_reprintPDF(request):  # 重新打印PDF
    if request.method == 'POST':
        try:
            selected_id = request.POST.get('InventoryOrderId', 9)
            qs = barcode_cutting.objects.filter(printed=0, parent_order_id=selected_id).order_by(
                "jobno_text", "style_text", "mpo_text", "group_text", "col_text", "size_text", "part_text",
                "bundlesnstart_int"
            )
            WD = qs.values_list('jobno_text', flat=True).first()
            GP = qs.values_list('group_text', flat=True).first()
            barcodeDept = qs.values_list('barcodeDept', flat=True).first().split("-")[-1]
            new_orderno = qs.values_list('orderno_text', flat=True).first()
            print('reprint')
            # 針對該部門過濾出對應的資料
            job_items = qs.values(
                "barcodeDept", "group_text", "style_text", "mpo_text", "bundleno_text", "cuttingno_text",
                "part_text",
                "col_text",
                "colname_text", "size_text", "qty_int", "bundlesn_text", "poqty_int"
            )
            try:
                generate_pdf(WD, new_orderno, barcodeDept, GP, job_items)
                job_items.update(printed=1)
            except Exception as e:
                print("❌ 發生錯誤！詳情如下：")
                print(traceback.format_exc())  # 打印完整的報錯堆疊 (Stack Trace)
            return JsonResponse({'status': 'success', 'message': '成功生成PDF'}, status=200)
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
        except Exception as e:
            return JsonResponse(
                {'status': 'error', 'message': str(e)},
                status=500,
                content_type='application/json'
            )

#
@csrf_exempt
def barcode_KC_printXLS(request, barcodeDept=''):  # 舊的做法，生成EXCEL
    """
    KC 打印並生成 XLS 文件。
    性能優化：優化 ORM 查詢。
    """
    print(f'barcodeDept: {barcodeDept}')
    print(f'POST: {request.method}')
    if request.method in ['GET','POST']:
        try:
            array_data = json.loads(request.body.decode('utf-8'))
            id_list = [int(s) for s in array_data]
            print(f' POST id_list: {id_list}')

            try:
                FILENAME = LOG_File.objects.get(memo_text='CUTTING PRODUCT').F_file.path
            except (LOG_File.DoesNotExist, AttributeError):
                return JsonResponse({'status': 'error', 'message': 'Source file not found'}, status=404)

            NEW_FILENAME = add_incremental_number(FILENAME)
            try:
                shutil.copy2(FILENAME, NEW_FILENAME)
            except Exception as e:
                print(f"複製文件時出錯：{e}")
                return JsonResponse({'status': 'error', 'message': f'文件複製失敗: {e}'}, status=500)

            # 性能優化：在 ORM 層完成數據獲取和排序
            base_qs = barcode_cutting.objects.filter(id__in=id_list).order_by(
                "barcodeDept", "jobno_text", "style_text", "mpo_text", "group_text", "col_text", "size_text",
                "part_text",
                "bundlesnstart_int"
            ).values(
                "barcodeDept", "jobno_text", "group_text", "style_text", "mpo_text", "col_text", "size_text",
                "bundleno_text",
                "cuttingno_text", "part_text", "colname_text", "bundlesn_text",
                "qty_int", "cpo_text"
            ).annotate(
                created_at=TruncDate('created_at'))  # ORM 級別的日期截斷
            # 數據處理：提取 PC
            base_qs1 = [{**item, 'PC': extract_text_in_parentheses(item['cpo_text']), }
                        for item in base_qs]

            valuelist = ["barcodeDept", "created_at", "jobno_text", "PC", "group_text", "style_text", "mpo_text",
                         "col_text", "colname_text",
                         "size_text", "bundleno_text", "cuttingno_text", "part_text",
                         "bundlesn_text", "qty_int"]

            try:
                UPDATE_FILE(NEW_FILENAME, base_qs1, 'order', barcodeDept or 'order', valuelist, 1)
            except Exception as e:
                print(f'UPDATE_BALANCE FALSE: {e}')

            outputname = 'KC_pki_scan.xlsx'

            response = StreamingHttpResponse(readFile(NEW_FILENAME))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

            return response
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
        except Exception as e:
            return JsonResponse(
                {'status': 'error', 'message': str(e)},
                status=500,
                content_type='application/json'
            )


def process_barcode_details(df):
    df = prepare_barcode_process_df(df)

    match_cols = [
        'process',
        'jobno_text',
        'col_text',
        'size_text',
        'part_text',
        'bundlesn_text'
    ]

    df['dept_type'] = (
        df['barcodeDept'].str.split('-').str[-1]
    )

    di_df = df[df['dept_type'] == 'DI'].copy()
    ve_df = df[df['dept_type'] == 'VE'].copy()

    # DI 匯總
    di_sum = di_df.groupby(
        match_cols,
        as_index=False,
        dropna=False
    ).agg(
        barcodeDept=('barcodeDept', 'first'),
        group_text=('group_text', 'first'),
        style_text=('style_text', 'first'),
        mpo_text=('mpo_text', 'first'),
        qty_int=('qty_int', 'sum'),
        created_at=('created_at', 'min')
    )

    # VE 匯總
    ve_sum = ve_df.groupby(
        match_cols,
        as_index=False,
        dropna=False
    ).agg(
        VE_QTY=('qty_int', 'sum')
    )

    result_df = pd.merge(
        di_sum,
        ve_sum,
        on=match_cols,
        how='left',
        validate='one_to_one'
    )

    result_df['VE_QTY'] = (
        result_df['VE_QTY'].fillna(0)
    )

    result_df['UNRETURNED_QTY'] = (
        result_df['qty_int'] - result_df['VE_QTY']
    )

    result_df['FINISHED'] = (
        result_df['VE_QTY'] >= result_df['qty_int']
    )

    output_columns = [
        'barcodeDept', 'jobno_text',
        'group_text', 'style_text',
        'mpo_text', 'col_text',
        'size_text', 'part_text',
        'bundlesn_text', 'qty_int',
        'created_at', 'FINISHED'
    ]

    return result_df[output_columns]


def calculate_bundle_matching(df):
    df = prepare_barcode_process_df(df)

    df['scan_date'] = pd.to_datetime(
        df['created_at']
    ).dt.date

    di_df = df[
        df['barcodeDept'].str.endswith('-DI', na=False)
    ].copy()

    group_cols = [
        'process',
        'scan_date',
        'jobno_text',
        'style_text',
        'col_text',
        'size_text',
        'bundlesn_text'
    ]

    part_cols = group_cols + ['part_text']

    daily_part_sum = di_df.groupby(
        part_cols,
        as_index=False,
        dropna=False
    )['qty_int'].sum()

    # 每組的最小部位數量
    daily_part_sum['MATCH_QTY'] = (
        daily_part_sum.groupby(
            group_cols,
            dropna=False
        )['qty_int'].transform('min')
    )

    # 每個工單、顏色應有的部位數
    expected_cols = [
        'process',
        'jobno_text',
        'col_text'
    ]

    expected_parts = (
        di_df.groupby(expected_cols, dropna=False)
        ['part_text'].nunique()
        .rename('expected_parts')
        .reset_index()
    )

    daily_part_sum = daily_part_sum.merge(
        expected_parts,
        on=expected_cols,
        how='left'
    )

    daily_part_sum['actual_parts'] = (
        daily_part_sum.groupby(
            group_cols,
            dropna=False
        )['part_text'].transform('nunique')
    )

    daily_part_sum.loc[
        daily_part_sum['actual_parts']
        < daily_part_sum['expected_parts'],
        'MATCH_QTY'
    ] = 0

    final_daily = daily_part_sum.drop_duplicates(
        subset=group_cols
    ).copy()

    return final_daily, final_daily, final_daily


# 執行並獲取結果
# detail_df, summary_df, trend_df = calculate_bundle_matching(df)

@csrf_exempt
def barcode_KC_balanceXLS(request):  # 待月结的明细

    if request.method == 'POST':
        try:
            selected_company = request.GET.get('selected_company') or request.POST.get('selected_company')
            # --- GET 邏輯：列出待結算明細 ---
            company = deptoptions.objects.filter(
                company=selected_company
            ).values('barcodeDept')
            # , Q(jobno_text='WD2604-01885')
            # thirty_days_ago = timezone.now() - timedelta(days=30)，Q(created_at__gte=thirty_days_ago)

            base_qs = barcode_cutting.objects.filter(Q(barcodeDept__in=company),
                                                     Q(settlement_id__isnull=True)).order_by(
                "jobno_text", "poqty_int", "style_text", "mpo_text", "group_text", "col_text", "size_text", "part_text",
                "bundlesnstart_int"
            ).values(
                "jobno_text", "poqty_int", "barcodeDept", "group_text", "style_text", "mpo_text", "col_text",
                "colname_text",
                "size_text",
                "part_text", "cuttingno_text", "bundleno_text", "bundlesn_text",
                "qty_int", "cpo_text", 'created_at',
            )

            # 數據處理：提取 PC
            # base_qs1 = [{**item, 'PC': extract_text_in_parentheses(item['cpo_text']), }
            #             for item in base_qs]

            if base_qs.exists():
                # print(base_qs,'###########################################')
                reporter = ReportGenerator(base_qs, selected_company)

                # 1. 產生檔名
                ext = datetime.now().strftime('%Y%m%d%H%M%S')
                filename = f"KC_{ext}.xlsx"
                # 使用 os.path.join 自動處理斜線，避免 u'\\rpt\\' 的問題
                myfilename = os.path.join(settings.MEDIA_ROOT, 'rpt', filename)
                # 2. 確保目錄存在 (防止目錄不存在導致寫入失敗)
                os.makedirs(os.path.dirname(myfilename), exist_ok=True)

                # 這樣就不需要手動寫 writer.close()
                with pd.ExcelWriter(myfilename, engine='openpyxl') as writer:
                    try:
                        detail, summary = reporter.get_detail()
                        DI_OUTPUT = reporter.get_output(reporter.DI_df)
                        VE_OUTPUT = reporter.get_output(reporter.VE_df)
                    except Exception as e:
                        print("❌ 發生錯誤！詳情如下：")
                        print(traceback.format_exc())  # 打印完整的報錯堆疊 (Stack Trace)

                    detail.to_excel(writer, sheet_name='detail', index=False)
                    summary.to_excel(writer, sheet_name='summary', index=False)
                    DI_OUTPUT.to_excel(writer, sheet_name='DI_OUTPUT', index=False)
                    VE_OUTPUT.to_excel(writer, sheet_name='VE_OUTPUT', index=False)
                    reporter.style_part.reset_index().to_excel(writer, sheet_name='part', index=False)
                    # A.to_excel(writer, sheet_name='A', index=False)
                    # B.to_excel(writer, sheet_name='B', index=False)
                    # C.to_excel(writer, sheet_name='C', index=False)

                # 此時檔案已完全寫入硬碟
                print(f"檔案已保存：{myfilename}, 大小：{os.path.getsize(myfilename)} bytes")

                outputname = 'GC_BALANCE.xlsx'
                response = StreamingHttpResponse(readFile(myfilename))
                response['Content-Type'] = 'application/octet-stream'
                response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

                # 就算只是測試，也必須 return
                return response
                # 或者如果你要回傳檔案
                # return FileResponse(blob_data, as_attachment=True, filename="file.xls")

        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
        except Exception as e:
            return JsonResponse(
                {'status': 'error', 'message': str(e)},
                status=500,
                content_type='application/json'
            )


@csrf_exempt
def barcode_KC_settle_print(request):  # 月结的汇总表
    # 找不到派工數可能會出錯
    if request.method == 'POST':
        try:
            year = request.POST.get('year', datetime.now().year)
            month = request.POST.get('month', datetime.now().month)
            selected_company = request.POST.get('selected_company', '')  # 公司/部門

            # --- 1. 明細查詢 ---
            details_qs = barcode_cutting.objects.select_related('settlement')
            # print(details_qs)
            if selected_company:
                details_qs = details_qs.filter(settlement__company=selected_company)
            if year:
                details_qs = details_qs.filter(settlement__year=year)
            if month:
                details_qs = details_qs.filter(settlement__month=month)

            try:
                details_qs = details_qs.order_by()
                details_qs_ttl = details_qs = details_qs.values(
                    'settlement__year',
                    'settlement__month',
                    'jobno_text',
                    'settlement__pcqty_int',
                    'settlement__settle_qty',
                    'group_text',
                    'style_text',
                    'mpo_text',
                    # 'cpo_text',
                    # 'col_text',
                ).distinct()

                mpolist = details_qs_ttl.values_list('mpo_text', flat=True).distinct()
                pclist = work_order.objects.filter(mpo_text__in=mpolist).values('work_order_no', 'buy_text', 'cpo_text',
                                                                                'col_text', ).annotate(
                    orderqty_int=Sum('orderqty_int'))  # orderqty_int 才是派工數量

                settle_qs = details_qs.order_by(
                    "jobno_text", "poqty_int", "style_text", "mpo_text", "group_text", "col_text", "size_text",
                    "part_text",
                    "bundlesnstart_int"
                ).values(
                    "jobno_text", "poqty_int", "barcodeDept", "group_text", "style_text", "mpo_text", "col_text",
                    "colname_text",
                    "size_text",
                    "part_text", "cuttingno_text", "bundleno_text", "bundlesn_text",
                    "qty_int", "cpo_text", 'created_at', "bundlesnstart_int",
                )

            except Exception as e:
                print("❌ 發生錯誤！詳情如下：")
                print(traceback.format_exc())  # 打印完整的報錯堆疊 (Stack Trace)

            # cpo 裏面有不同的字符

            # 1. 產生檔名
            ext = datetime.now().strftime('%Y%m%d%H%M%S')
            filename = f"KC_{ext}.xlsx"
            # 使用 os.path.join 自動處理斜線，避免 u'\\rpt\\' 的問題
            myfilename = os.path.join(settings.MEDIA_ROOT, 'rpt', filename)
            # 2. 確保目錄存在 (防止目錄不存在導致寫入失敗)
            os.makedirs(os.path.dirname(myfilename), exist_ok=True)
            # 這樣就不需要手動寫 writer.close()
            with pd.ExcelWriter(myfilename, engine='openpyxl') as writer:
                try:
                    df = pd.DataFrame.from_records(details_qs_ttl)
                    pclist_df = pd.DataFrame.from_records(pclist)
                    df = pd.merge(df, pclist_df, left_on=['jobno_text'], right_on=['work_order_no'], how='left')
                    # df['cpo_text'] = df['cpo_text'].str[:14]
                    df = df.drop_duplicates()
                    # 1. 取得兩張表的資料
                    qs_contract = ContractDetail.objects.select_related('Contract').filter(
                        contract__company=selected_company).values('mpo_text', 'contract__contract_no')
                    if qs_contract.exists():
                        df_contract = pd.DataFrame.from_records(qs_contract)
                        df_contract.rename(columns={'contract__contract_no': 'contract_no'}, inplace=True)
                        df = pd.merge(df, df_contract, on=['mpo_text'], how='left')
                        df = df.fillna('')

                    # 接下来是每天明细
                    reporter = ReportGenerator(settle_qs, selected_company)
                    detail, summary = reporter.get_detail()
                except Exception as e:
                    print("❌ 發生錯誤！詳情如下：")
                    print(traceback.format_exc())  # 打印完整的報錯堆疊 (Stack Trace)

                # 可以會找不到派工單
                report_col = ['settlement__year', 'settlement__month', 'jobno_text', 'contract_no', 'group_text',
                              'buy_text',
                              'style_text', 'mpo_text', 'cpo_text', 'col_text', 'settlement__pcqty_int',
                              'settlement__settle_qty',
                              'orderqty_int']

                # output_col = [c for c in df if c in report_col]
                output_col = [c for c in report_col if c in df.columns]
                df[output_col].to_excel(writer, sheet_name='settle', index=False)

                detail.to_excel(writer, sheet_name='detail', index=False)
                summary.to_excel(writer, sheet_name='summary', index=False)
            # 此時檔案已完全寫入硬碟
            print(f"檔案已保存：{myfilename}, 大小：{os.path.getsize(myfilename)} bytes")

            outputname = 'MONTH' + selected_company + '.xlsx'
            response = StreamingHttpResponse(readFile(myfilename))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

            return response
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
        except Exception as e:
            return JsonResponse(
                {'status': 'error', 'message': str(e)},
                status=500,
                content_type='application/json'
            )


# 暂时用不到 (保留原結構和註釋，但如果不需要可以刪除)
def get_and_convert_field_to_list(dict_array, field_name):
    # ... (保持原函數內容，無需優化，因為被註明暫時用不到) ...
    value_list = []
    for item in dict_array:
        if field_name in item:
            value = item[field_name]
            if isinstance(value, str) and value.isdigit():
                value_list.append(int(value))
            elif isinstance(value, str) and value.replace('.', '',
                                                          1).isdigit():  # Handle potential floats as integers (e.g., "3.0" -> 3)
                try:
                    # value_list.append(int(float(value))) # 修正：原代碼註釋掉這行，建議保持原意
                    value_list.append(int(value))
                except ValueError:
                    value_list.append(value)  # Keep as string if conversion fails
                    print(
                        f"Warning: Could not safely convert '{field_name}' value '{value}' to integer. Keeping as string.")
            else:
                value_list.append(value)
        else:
            print(f"Warning: Dictionary in array does not contain '{field_name}' key. Skipping.")
    return value_list


# 通过BASE_QS生成文件
def UPDATE_FILE(FILENAME, base_qs, sheetname, newsheetname, valuelist, minrow):
    """
    性能優化：減少不必要的數據轉換，直接操作 openpyxl 的工作表。
    """
    df = pd.DataFrame.from_records(base_qs)
    # 性能優化：直接在創建 DataFrame 時只選擇需要的欄位
    df = df[valuelist]

    # df['created_at'] = pd.to_datetime(df['created_at']).dt.date
    try:
        wb = openpyxl.load_workbook(FILENAME)
    except FileNotFoundError:
        print(f"Error: 模板文件 {FILENAME} 不存在。")
        return

    if sheetname not in wb.sheetnames:
        print(f"Error: 工作表 {sheetname} 不存在於模板中。")
        return

    ws = wb[sheetname]

    # 清空數據 - 性能優化：只清空需要的行和列
    # 找出數據結束的行
    max_row_to_clear = ws.max_row
    max_col_to_clear = ws.max_column

    # 潛在錯誤修正：清空操作應從 minrow 開始到最大行
    for row_idx in range(minrow, max_row_to_clear + 1):
        for col_idx in range(1, max_col_to_clear + 1):
            ws.cell(row=row_idx, column=col_idx).value = None

    # 將 DataFrame 轉換為 rows 並寫入
    rows = list(dataframe_to_rows(df, index=False))

    # 性能優化：批量寫入，並從 minrow 開始
    for r_idx, row in enumerate(rows, minrow):
        for c_idx, value in enumerate(row, 1):
            target_cell = ws.cell(row=r_idx, column=c_idx)
            # 只修改單元格的值，保留原有格式
            target_cell.value = value

    if sheetname != newsheetname:
        ws.title = newsheetname

    # 性能優化：使用 with 語句確保文件資源被釋放，儘管 openpyxl 的 save() 已經處理
    try:
        wb.save(FILENAME)
    except Exception as e:
        print(f"保存文件時出錯：{e}")
    finally:
        # wb.close() # openpyxl save 後會自動關閉
        pass
    return


@csrf_exempt
def barcode_printXLS(request):
    """
    FG 打印並生成 XLS 文件。
    性能優化：優化 ORM 查詢。
    """
    if request.method == 'POST' and request.content_type == 'application/json':
        try:
            array_data = json.loads(request.body.decode('utf-8'))
            id_list = [int(s) for s in array_data]

            id_generator = UniqueIDGenerator()
            new_orderno = id_generator.generate()
            # new_orderno = get_next_sequence_name(
            #     business_type='BARCODE_KC',
            #     category=barcodeDept,
            # )
            # 性能優化：單次數據庫更新
            updated_count = barcode.objects.filter(id__in=id_list).update(
                printed=True, orderno_text=new_orderno, ordertype_text='FG')
            print(f"成功更新了 {updated_count} 个对象")

            # 獲取源文件路徑
            try:
                # 性能優化：使用 .get() 而不是 .filter().first()，更直接
                FILENAME = LOG_File.objects.get(memo_text='FINISHED PRODUCT').F_file.path
            except (LOG_File.DoesNotExist, AttributeError):
                return JsonResponse({'status': 'error', 'message': 'Source file not found'}, status=404)

            NEW_FILENAME = add_incremental_number(FILENAME)
            # 性能優化：將 shutil.copy2 放入 try-except 區塊
            try:
                shutil.copy2(FILENAME, NEW_FILENAME)
            except Exception as e:
                print(f"複製文件時出錯：{e}")
                return JsonResponse({'status': 'error', 'message': f'文件複製失敗: {e}'}, status=500)

            # 性能優化：在 ORM 層完成聚合
            base_qs = barcode.objects.filter(id__in=id_list).values(
                'user_text', 'style_text', 'mpo_text', 'cpo_text', 'country_text',
                'col_text', 'size_text', 'pono_text'
            ).annotate(
                QTY=Sum("moq_int"),
                CTN=Count("ctn_text"),
            )

            # 數據處理：提取 PO 和 CPO
            base_qs1 = []
            for item in base_qs:
                pono_parts = item['pono_text'].split('/', 1)  # 只拆分一次
                item['PO'] = pono_parts[0] if len(pono_parts) > 0 else ''
                item['CPO'] = pono_parts[1] if len(pono_parts) > 1 else ''
                base_qs1.append(item)

            valuelist = ["user_text", "style_text", "mpo_text", "CPO", "PO", "country_text", "col_text", "size_text",
                         "QTY", "CTN", ]
            # print(base_qs1)
            try:
                UPDATE_FILE(NEW_FILENAME, base_qs1, 'order', 'order', valuelist, 2)
            except Exception as e:
                print(f'UPDATE_BALANCE FALSE: {e}')
                # 潛在錯誤修正：如果文件更新失敗，應返回錯誤
                # return JsonResponse({'status': 'error', 'message': f'文件內容更新失敗: {e}'}, status=500)

            outputname = 'pki_scan.xlsx'

            response = StreamingHttpResponse(readFile(NEW_FILENAME))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

            return response

        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
        except Exception as e:
            return JsonResponse(
                {'status': 'error', 'message': str(e)},
                status=500,
                content_type='application/json'
            )


@csrf_exempt
def barcode_printImport(request):  # RAW 文件導入
    """
    CSV 導入視圖。
    性能優化：使用 Pandas 進行數據預處理和 bulk_create 進行批量插入。
    """
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': '無效的請求方法'}, status=405)
    try:
        csv_file = request.FILES.get('csv_file')
        data_importfromfile(csv_file, 'BARCODE_RAW')
        #
        # barcode_dept = request.POST.get('barcodeDept')
        #
        # if not csv_file:
        #     return JsonResponse({'success': False, 'error': '未提供 CSV 文件'}, status=400)
        #
        # # 性能優化：直接使用 pd.read_csv 讀取文件
        # df = pd.read_csv(csv_file)
        # df.rename(columns={'raw': 'barcode_raw'}, inplace=True)
        #
        # if 'barcodeDept' in df.columns:
        #     # 處理包含 barcodeDept 欄位的文件
        #     if 'process' in df.columns and df['process'].iloc[0] == 'KC':
        #         df['username'] = '{:%Y%m%d%H%M%S}'.format(datetime.now())
        #     elif 'process' in df.columns and df['process'].iloc[0] == 'FG':
        #         df = modify_dataframe(df)  # 假設 modify_dataframe 已經過優化
        #
        # else:
        #     # 處理舊版本的文件 (不包含 barcodeDept 欄位)
        #     df['username'] = '{:%Y%m%d%H%M%S}'.format(datetime.now())
        #     # 潛在錯誤修正：如果 barcode_dept 為空，應處理
        #     if not barcode_dept:
        #         raise ValueError("缺少 barcodeDept 參數")
        #     df['barcodeDept'] = barcode_dept
        #     df['process'] = 'KC'
        #
        # # 確保 DataFrame 包含所有必需的欄位
        # if 'barcode_raw' not in df.columns:
        #     raise ValueError("CSV 文件中缺少 'raw' 或 'barcode_raw' 欄位")
        #
        # # 以下是新增的字段
        # df['processed'] = 0
        # df['created_at'] = datetime.now()
        #
        # # 選擇最終要導入的欄位
        # required_cols = ['username', 'barcodeDept', 'process', 'barcode_raw', 'processed', 'created_at']
        # df = df[required_cols]  # 性能優化：只保留需要的欄位
        #
        # # 性能優化：批量創建對象
        # barcoderaw.objects.bulk_create(
        #     [barcoderaw(**vals) for vals in df.to_dict('records')]
        # )

        return JsonResponse({
            'success': True,
            'message': f'成功導入記錄'
        })

    except pd.errors.EmptyDataError:
        return JsonResponse({'success': False, 'error': 'CSV 文件為空'}, status=400)
    except ValidationError as e:
        return JsonResponse({'success': False, 'error': f'數據驗證失敗: {str(e)}'}, status=400)
    except ValueError as e:
        return JsonResponse({'success': False, 'error': f'{str(e)}'}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'error': f'處理失敗: {str(e)}'}, status=500)


# def qrcodeKCremoteimport_list(request):
#     if request.method != 'GET':
#         return JsonResponse({"error": "Method not allowed"}, status=405)
#
#     # 1. 從前端獲取日期參數
#     selected_date = request.GET.get('remote_date')
#     if not selected_date:
#         return JsonResponse({"error": "缺少日期參數"}, status=400)
#
#     # 2. 設定 API 參數 (從 settings 或直接定義)
#     # 可讀性/維護性優化：集中讀取配置，減少重複的數據庫查詢
#     try:
#         api_base_data = Basedata.objects.get(myname='VERCEL', mydesc='URL')
#         api_key_data = Basedata.objects.get(myname='VERCEL', mydesc='API_KEY')
#         base_url = api_base_data.para1
#         api_key = api_key_data.para1
#
#     except Basedata.DoesNotExist:
#         # 潛在錯誤修正：如果找不到配置，給予默認或錯誤提示
#         base_url = ''
#         api_key = ''
#         print("Warning: VERCEL API configuration not found in Basedata.")
#
#     # ⚠️ 實際應用中請從 settings.py 讀取
#
#     headers = {'Authorization': f'Bearer {api_key}'}
#
#     # 根據前端傳來的日期構造 prefix
#     # 確保格式是 'KC/YYYY-MM-DD/'
#     prefix = f'KC/{selected_date}/'
#
#     # 3. 呼叫外部 API
#     try:
#         list_response = requests.get(
#             f'{base_url}/list',
#             params={'prefix': prefix, 'process': 'KC'},  # 根據您提供的 JavaScript，加上 process=KC
#             headers=headers,
#             timeout=30
#         )
#
#         list_response.raise_for_status()  # 檢查 HTTP 狀態碼 (2xx 以外的拋出異常)
#         list_data = list_response.json()
#
#         # 4. 解析和過濾回應數據
#         files = list_data.get('files', [])
#
#         valid_files = []
#         if files:
#             valid_files = [
#                 {'filename': item['path']}
#                 for item in files
#                 if item.get('path', '').lower().endswith(('.csv', '.txt'))
#             ]
#
#         return JsonResponse({"success": True, "files": valid_files})
#
#     except requests.exceptions.RequestException as e:
#         # 處理網路錯誤或 API 返回非 2xx 狀態碼的情況
#         error_msg = f"外部 API 請求失敗: {e}"
#         if list_response.text:
#             try:
#                 # 嘗試解析外部 API 返回的錯誤信息
#                 error_data = list_response.json()
#                 error_msg += f" (API 錯誤: {error_data.get('error', list_response.text)})"
#             except:
#                 pass
#
#         return JsonResponse({"success": False, "error": error_msg},
#                             status=list_response.status_code if 'list_response' in locals() else 500)
#
#     except Exception as e:
#         return JsonResponse({"success": False, "error": f"伺服器內部錯誤: {e}"}, status=500)


# def qrcodeKCremoteimport_stream(request):
#     """
#     遠程文件導入，使用 StreamingHttpResponse 實現進度流式輸出。
#     性能優化：使用 ORM bulk_create 批量寫入數據。
#     """
#     # 可讀性/維護性優化：集中讀取配置
#     try:
#         api_base_data = Basedata.objects.get(myname='VERCEL', mydesc='URL')
#         api_key_data = Basedata.objects.get(myname='VERCEL', mydesc='API_KEY')
#         API_BASE = api_base_data.para1
#         API_KEY = api_key_data.para1
#     except Basedata.DoesNotExist:
#         # 潛在錯誤修正：如果找不到配置，應返回錯誤
#         def error_gen():
#             yield json.dumps({"success": False, "message": "配置錯誤：找不到 VERCEL API 設定"}) + "\n"
#
#         return StreamingHttpResponse(error_gen(), content_type="text/event-stream")
#
#     HEADERS = {'Authorization': f'Bearer {API_KEY}'}
#     download_url = f"{API_BASE}/download"
#
#     # 潛在錯誤修正：應檢查 request.POST 是否包含 remote_file
#     if request.method != 'POST':
#         def error_gen():
#             yield json.dumps({"success": False, "message": "無效的請求方法"}) + "\n"
#             return StreamingHttpResponse(error_gen(), content_type="text/event-stream")
#
#     remote_files = request.POST.getlist('remote_file')
#
#     def generator():
#         total = len(remote_files)
#         success_count = 0
#         fail_count = 0
#
#         for idx, relative_path in enumerate(remote_files, 1):
#             filename = relative_path.split('/')[-1]
#             status = f"處理{filename}中..."
#
#             try:
#                 yield json.dumps({"process": True, "message": f"[{idx}/{total}]文件:{filename}"}) + "\n"
#
#                 isExistFile = barcoderaw.objects.filter(source=filename)
#                 if isExistFile.exists():
#                     status = "文件已經處理過"
#                     yield json.dumps(
#                         {"progress": True, "current": idx, "total": total, "filename": filename, "status": status},
#                         ensure_ascii=False) + "\n"
#                     continue  # 跳過已處理文件
#
#                 # 1. 下載
#                 download_params = {'file': relative_path}
#                 download_response = requests.get(
#                     download_url, params=download_params, headers=HEADERS, timeout=30, stream=True
#                 )
#
#                 if download_response.status_code == 200:
#                     content_disposition = download_response.headers.get('Content-Disposition', '')
#                     # ... 文件名解析 (保持原邏輯) ...
#                     if 'filename=' in content_disposition:
#                         import re
#                         match = re.search(r'filename="?([^"]+)"?', content_disposition)
#                         if match:
#                             filename = match.group(1)
#
#                     # 2. 儲存
#                     path_obj = Path(relative_path)
#                     parts = ['BARCODE_RAW'] + list(path_obj.parent.parts)
#                     save_path = make_save_path(settings.MEDIA_ROOT, parts, filename)  # 假設 make_save_path 存在
#
#                     with open(save_path, 'wb') as f:
#                         for chunk in download_response.iter_content(chunk_size=8192):
#                             f.write(chunk)
#
#                     # 3. 解析 CSV (使用 Pandas 性能優化)
#                     df = pd.read_csv(save_path)
#                     df.rename(columns={
#                         'SOURCE': 'source', 'raw': 'barcode_raw', 'PROCESS': 'process',
#                         'DEPT': 'barcodeDept', 'USERNAME': 'username',
#                     }, inplace=True)
#
#                     df['processed'] = 0
#                     df['created_at'] = datetime.now()
#
#                     required_cols = ['source', 'username', 'barcodeDept', 'process', 'barcode_raw', 'processed',
#                                      'created_at']
#                     df = df[required_cols]
#
#                     # 性能優化：批量創建記錄
#                     barcoderaw.objects.bulk_create(
#                         [barcoderaw(**vals) for vals in df.to_dict('records')]
#                     )
#                     success_count += 1
#                     status = "成功下載並導入"
#
#                     # 4. 刪除遠程文件
#                     delete_url = f"{API_BASE}/delete"
#                     delete_params = {'file': relative_path}
#                     delete_response = requests.post(delete_url, params=delete_params, headers=HEADERS, timeout=30)
#
#                     if delete_response.status_code == 200:
#                         status = "成功刪除遠程文件"
#                     else:
#                         status = f"成功導入但刪除遠程文件失敗 (Code: {delete_response.status_code})"
#
#                 else:
#                     raise Exception(f"下載失敗，狀態碼 {download_response.status_code}")
#
#             except Exception as e:
#                 fail_count += 1
#                 status = f"失敗：{str(e)}"
#
#             yield json.dumps({
#                 "progress": True,
#                 "current": idx,
#                 "total": total,
#                 "filename": filename,
#                 "status": status
#             }, ensure_ascii=False) + "\n"
#
#         # 最終總結
#         yield json.dumps({
#             "success": True,
#             "message": f"匯入完成！成功 {success_count} 個，失敗 {fail_count} 個"
#         }, ensure_ascii=False) + "\n"
#
#     return StreamingHttpResponse(generator(), content_type="text/event-stream")


# @method_decorator(csrf_exempt, name='dispatch')
@csrf_exempt
def qrcodeKC_generate_pdf(request):
    if request.method == 'POST':

        # def post(self, request, *args, **kwargs):
        # try:
        data = json.loads(request.body)
        options = data.get('options', [])  # 帶了all
        if "all" in options:
            options.remove("all")
        selected_ids = data.get('selected_ids', [])
        barcodeDept = data.get('barcodeDept')
        barcode_dept_list = [opt for opt in options if opt != 'selected']

        UUID4 = '{}'.format(uuid.uuid4())[:8] + ".png"
        output_file = os.path.join(settings.TEMP_IMAGE_DIR, UUID4)  # 定义输出文件名和格式
        final_image = generate_qrcode_kc('PKI XV', 'KC', barcode_dept_list)  # 你自己寫的產生 PDF 函數，回傳 bytes
        print("*************", output_file)

        if final_image:
            # 2. 使用图像对象的 save() 方法生成文件
            try:
                final_image.save(output_file)
                print(f"✅ 图像生成成功，文件已保存到: {output_file}")
                # (可选) 显示图像以验证效果
                # final_image.show()
            except IOError as e:
                print(f"❌ 保存文件时出错: {e}")

        # relative_url_path = os.path.join(settings.TEMP_IMAGE_SUB_DIR, filename)
        # 3. 完整的 URL (使用 MEDIA_URL 作為前綴)
        # 结果是: /media/temp_images/my_temp_file.jpg

        full_url = os.path.join(settings.MEDIA_URL, output_file)  # .replace(os.path.sep, '/')
        print('#################', full_url, settings.MEDIA_URL)
        ret = ''
        ret = ret + '<img src = ' + settings.MEDIA_URL + settings.TEMP_IMAGE_DIR + UUID4 + ' class="img-fluid rounded shadow-sm" width=160 height=160 >'

        return JsonResponse(ret, safe=False)

        # except Exception as e:
        #     return JsonResponse({'error': str(e)}, status=500)


def generate_table_pymupdf(request):  # 用不上
    doc = fitz.open()
    page = doc.new_page(width=fitz.paper_rect("a4").width, height=fitz.paper_rect("a4").height)

    # 表格数据
    table_data = [
        ["Name", "Age", "City"],
        ["Alice", "30", "New York"],
        ["Bob", "25", "London"],
        ["Charlie", "35", "Paris"],
    ]

    # 表格样式参数
    table_x = 50
    table_y = 750
    row_height = 30
    col_widths = [100, 50, 150]
    line_color = (0, 0, 0)  # Black
    font_name = "helv"
    font_size = 10

    # 绘制表格边框
    for i in range(len(table_data) + 1):
        y = table_y - i * row_height
        p1 = fitz.Point(table_x, y)
        p2 = fitz.Point(table_x + sum(col_widths), y)
        page.draw_line(p1, p2, color=line_color)

    # 绘制列边框
    current_x = table_x
    for width in col_widths:
        p1 = fitz.Point(current_x, table_y)
        p2 = fitz.Point(current_x, table_y - len(table_data) * row_height)
        page.draw_line(p1, p2, color=line_color)
        current_x += width

    # 填充表格内容
    font = fitz.Font(font_name)
    y_text = table_y - row_height / 2 + font_size / 2
    for row in table_data:
        x_text = table_x + 5
        for i, cell_data in enumerate(row):
            page.insert_text((x_text, y_text), cell_data, font=font, fontsize=font_size, color=(0, 0, 0))
            x_text += col_widths[i]
        y_text -= row_height

    response = HttpResponse(doc.tobytes(), content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="table_pymupdf.pdf"'
    return response


@csrf_exempt
def get_dept_options(request, process='FG'):  # 用於新機給參數
    """
    獲取部門配置選項。
    性能優化：使用 .values() 獲取指定欄位，避免創建完整的模型實例。
    """
    if request.method == 'GET':
        # 性能優化：直接在 ORM 層篩選和選擇欄位
        dept_options_qs = deptoptions.objects.filter(process=process, used_bool=True).values(
            'barcodeDept',
            'process',
            'specialChar',
            'splitChar',
            'keyPos',
            'qtyPos',
            'info',
            'scanType'
        )

        dept_options = list(dept_options_qs)

        # 潛在錯誤修正：確保 scanType 始終是列表
        for item in dept_options:
            # 確保 scanType 欄位是字串，且不是 None
            scan_type_value = item.get('scanType')
            if scan_type_value is not None and not isinstance(scan_type_value, list):
                item['scanType'] = [scan_type_value]
            elif scan_type_value is None:
                item['scanType'] = []

        return JsonResponse({'code': 0, 'message': '操作成功', 'data': dept_options})

    return JsonResponse({'status': 'error', 'message': 'Only GET requests are allowed'}, status=500)


# 月結的頁面
def settlement_view(request):
    pending_list = [],
    now = datetime.now()
    default_year = now.year
    default_month = now.month

    year = request.GET.get('year', default_year) or request.POST.get('year', default_year)
    month = request.GET.get('month', default_month) or request.POST.get('month', default_month)
    job_no = request.GET.get('jobno_text') or request.POST.get('jobno_text')
    selected_company = request.GET.get('selected_company') or request.POST.get('selected_company')
    # # 限制 1：公司別不能為空
    # if not selected_company or selected_company == "" or selected_company == "None":
    #     return JsonResponse({'status': 'error', 'msg': '操作失敗：必須先選擇「公司/部門」才能進行結算。'})

    # --- GET 邏輯：列出待結算明細 ---
    company = deptoptions.objects.filter(
        company=selected_company
    ).values('barcodeDept')
    # 獲取公司列表
    company_list = deptoptions.objects.filter(
        used_bool=True
    ).values('company').order_by('company').distinct()

    if selected_company and year and month:
        # pending_list = barcode_cutting.objects.filter(
        #     settlement__isnull=True,barcodeDept__in=company
        # ).order_by('created_at')
        # 開始改造
        # 獲取掃描數據

        # 1. 建立基礎過濾條件
        myfilter = Q(settlement__isnull=True)
        # 2. 判斷 job_no 是否有值，有值才加入條件
        if company:  # 可以同時過濾掉 None、""、[] 等空值情況
            myfilter &= Q(barcodeDept__in=company)  # 這裡確保欄位名稱正確，你之前的

        if job_no:  # 可以同時過濾掉 None、""、[] 等空值情況
            myfilter &= Q(jobno_text=job_no)  # 這裡確保欄位名稱正確，你之前的 snippet 是 jobno_text

        base_qs = barcode_cutting.objects.filter(
            myfilter
        ).order_by(
            "jobno_text", "poqty_int", "style_text", "mpo_text", "group_text", "col_text", "size_text", "part_text",
            "bundlesnstart_int").values(
            "jobno_text", "poqty_int", "barcodeDept", "group_text", "style_text", "mpo_text", "col_text",
            "colname_text",
            "size_text",
            "part_text", "cuttingno_text", "bundleno_text", "bundlesn_text",
            "qty_int", "cpo_text", 'created_at',
        )  # .annotate(QTY=Sum('qty_int'))

        # 數據處理：提取 PC
        # base_qs1 = [{**item, 'PC': extract_text_in_parentheses(item['cpo_text']), }
        #             for item in qs]

        if base_qs.exists():
            reporter = ReportGenerator(base_qs, selected_company)
            detail, pending_df = reporter.get_detail()
            # 將NaT 改為 NONE
            pending_df = pending_df.replace({np.nan: None})
            pending_list = pending_df.to_dict(orient='records')  # 減少一次 fillna(0)
        # print(pending_list)
    context = {
        'pending_list': pending_list,
        'company_list': company_list,
        'selected_year': year,
        'selected_month': month,
        'selected_company': selected_company,
        'selected_job': job_no,
        'month_range': range(1, 13),  # 直接傳
    }
    return render(request, 'barcode\\MonthlySettlement.html', context)


@transaction.atomic
def run_settlement(selected_ve_ids, year, month, company):
    print('run_settlement=====================================')
    """
    selected_ve_ids: 前端傳回來的 VE 明細 ID 列表,前端應該有JOBNO,按JOBNO 結案
    """
    # 1. 取得所有選中的 VE 紀錄
    ve_items = barcode_cutting.objects.filter(id__in=selected_ve_ids)  # , barcodeDept='VE')

    if not ve_items.exists():
        return False, "未選中有效的 VE 紀錄"

    # 2. 依據工單分組處理 (一個工單月結產生一筆 MonthlySettlement)
    job_groups = ve_items.values('jobno_text').distinct()

    for group in job_groups:
        job_no = group['jobno_text']

        # 取得或創建該工單的月結主表
        ms_obj, created = MonthlySettlement.objects.get_or_create(
            year=year,
            month=month,
            company=company,
            jobno_text=job_no,
            defaults={'total_in': 0, 'total_out': 0}
        )

        current_job_ves = ve_items.filter(jobno_text=job_no)

        for ve in current_job_ves:
            # --- 核心邏輯：尋找對應的 DI ---
            di_item = barcode_cutting.objects.filter(
                jobno_text=ve.jobno_text,
                bundleno_text=ve.bundleno_text,
                bundlesn_text=ve.bundlesn_text,
                barcodeDept='DI',
                settlement__isnull=True  # 確保這筆 DI 還沒被核銷過
            ).first()

            print(di_item,'=====================================')
            # 將 VE 紀錄掛鉤
            ve.settlement = ms_obj
            ve.save()

            # 如果找到對應 DI，同步掛鉤 (核銷)
            if di_item:
                di_item.settlement = ms_obj
                di_item.save()
            else:
                # 這裡可以記錄 Log，代表有 VE 但找不到來源 DI (異常情況)
                print(f"警告：找不到對應 DI 紀錄 - 扎號: {ve.bundleno_text}")

    return True, "結算成功"


@csrf_exempt
def settlement(request):  # 這是結算的程式
    print(f'settlement==========================================================')
    if request.method == 'POST':
        try:
            # 1. 獲取基本參數 (年份與月份仍由前端決定)
            selected_company = request.POST.get('selected_company')
            year = int(request.POST.get('year'))
            month = int(request.POST.get('month'))

            # 2. 安全解析 selected_ids
            # selectedJobs_raw = request.POST.get('selectedJobs')
            settlement_data_str = request.POST.get('settlement_data')
            # 檢查是否為空字串或 None
            if not settlement_data_str or settlement_data_str == "[]":
                return JsonResponse({'status': 'error',
                                     'msg': 'Please select at least one transaction before proceeding with the settlement.'})

            try:
                # selectedJobs = json.loads(selectedJobs_raw)
                settlement_items = json.loads(settlement_data_str)
                selectedJobs = [item['job'] for item in settlement_items]
                qty_map = {i['job']: i['qty'] for i in settlement_items}
                # 過濾掉可能的空值，並確保都是數字/有效格式
                # selected_jobs = [i for i in selectedJobs if str(i).strip()]
            except json.JSONDecodeError:
                return JsonResponse({'status': 'error', 'msg': '無效的選取格式'})

            #print(f'selected_ids:{selected_jobs}')

            with transaction.atomic():
                # 3. 從選中的 ID 中，找出所有涉及到的 Job No 並分組
                # 我們只處理「尚未結算」的記錄,只取VE的記錄
                # 定義您的轉換字典
                dept_mapping = dict(
                    deptoptions.objects.filter(used_bool=True, company=selected_company).values_list('barcodeDept',
                                                                                                     'ordertype_text'))
                # 變成 {'DI': ['FG_DG', 'DG-DI', 'VD-DI'], 'VE': ['DG-VE', 'VD-VE']}
                # reversed_mapping = {}
                # for full, short in dept_mapping.items():
                #     reversed_mapping.setdefault(short, []).append(full)

                reversed_list = []
                for full, short in dept_mapping.items():
                    reversed_list.append(full)

                target_items = barcode_cutting.objects.filter(
                    jobno_text__in=selectedJobs,
                    barcodeDept__in=reversed_list,
                    settlement__isnull=True
                )

                if not target_items.exists():
                    return JsonResponse(
                        {'status': 'error', 'msg': 'The selected item has been settled or does not exist.'})

                job_summaries = target_items.values('jobno_text').annotate(poqty_int=Max('poqty_int'))
                settled_jobs = []
                # 只結VE 有對應的 DI
                for entry in job_summaries:
                    curr_job_no = entry['jobno_text']
                    pcqty_int = entry['poqty_int']
                    # t_in = entry['poqty_int'] or 0
                    # t_out = entry['poqty_int'] or 0  # 出庫邏輯依需求調整

                    # 4. 尋找該 Job 的上月期初 (Opening Balance)
                    prev_month = month - 1 if month > 1 else 12
                    prev_year = year if month > 1 else year - 1
                    last_settlement = MonthlySettlement.objects.filter(
                        year=prev_year,
                        month=prev_month,
                        jobno_text=curr_job_no,
                        company=selected_company  # 確保是同一個公司的同一個 Job
                    ).first()

                    opening_bal = last_settlement.closing_balance if last_settlement else 0
                    closing_bal = opening_bal  # + t_in - t_out

                    # 5. 為這個 Job 建立結算記錄
                    # 如果該月該 Job 已存在結算單，這裡使用 update_or_create 避免重複
                    # print(settlement_items)
                    try:
                        input_qty = float(qty_map.get(curr_job_no, 0))
                    except (ValueError, TypeError):
                        input_qty = 0

                    settlement_obj, created = MonthlySettlement.objects.update_or_create(
                        year=year,
                        month=month,
                        jobno_text=curr_job_no,
                        company=selected_company,  # 關鍵：存入公司
                        defaults={
                            'opening_balance': opening_bal,
                            'pcqty_int': pcqty_int,
                            'settle_qty': input_qty,
                            # 'total_in': t_in,
                            # 'total_out': t_out,
                            'closing_balance': closing_bal,
                            'is_locked': True
                        }
                    )

                    settled_jobs.append(curr_job_no)
                    updated_count = target_items.filter(jobno_text=curr_job_no).update(settlement=settlement_obj)

                return JsonResponse({
                    'status': 'success',
                    'msg': f'已完成以下 Job 的結算: {", ".join(settled_jobs)}'
                })

        except Exception as e:
            return JsonResponse({'status': 'error', 'msg': str(e)})

    return JsonResponse({'status': 'error', 'msg': '請使用 POST 請求'})


def settlement_detail_list(request):

    # 獲取篩選參數
    year = request.GET.get('year', datetime.now().year)
    month = request.GET.get('month', datetime.now().month)
    selected_company = request.GET.get('selected_company', 'VD')  # 公司/部門
    job_no = request.GET.get('jobno_text')

    # --- 1. 明細查詢 ---
    details_qs = barcode_cutting.objects.filter(settlement__isnull=False).select_related('settlement')

    if selected_company:
        details_qs = details_qs.filter(settlement__company=selected_company)
    if year:
        details_qs = details_qs.filter(settlement__year=year)
    if month:
        details_qs = details_qs.filter(settlement__month=month)
    if job_no:
        details_qs = details_qs.filter(jobno_text__icontains=job_no)

    print(f'year,month,company:{year}_{month}_{selected_company}##########################################')
    # details_qs = barcode_cutting.objects.filter(settlement__year=year).filter(settlement__month=month).select_related('settlement')
    # ms_qs = MonthlySettlement.objects.all()
    # ms_qs.delete()
    # print(details_qs.values(),'##########################################3333')
    # --- 2. 公司當月匯總資料 (合併所有 Job No) ---
    company_summary = None
    if selected_company and year and month:
        # 找出該公司當月所有的結算主表記錄
        ms_qs = MonthlySettlement.objects.filter(
            year=year,
            month=month,
            company=selected_company,
            # 這裡假設你的 MonthlySettlement 有關聯部門或透過 Job 關聯
            # 根據你提供的 scancode.py，我們通常透過明細反查
            id__in=details_qs.values_list('settlement_id', flat=True).distinct()
        )

        history_details_qs = details_qs.values(
            'settlement__year',  # 從關聯的主表拿年份
            'settlement__month',  # 從關聯的主表拿月份
            'settlement__pcqty_int',  # 從關聯的主表拿月份
            'settlement__settle_qty',  # 從關聯的主表拿月份
            'jobno_text',
            'group_text',
            'style_text',
            'mpo_text',
            'settlement_id'
        ).annotate(poqty_int=Max('poqty_int'))

        # 1. 取得兩張表的資料
        qs_contract = ContractDetail.objects.select_related('Contract').filter(
            contract__company=selected_company).values('mpo_text', 'contract__contract_no')
        history_details_df = pd.DataFrame.from_records(history_details_qs)
        if qs_contract.exists() and history_details_qs.exists():
            df_contract = pd.DataFrame.from_records(qs_contract)
            df_contract.rename(columns={'contract__contract_no': 'contract_no'}, inplace=True)
            history_details_df = pd.merge(history_details_df, df_contract, on=['mpo_text'], how='left')
            history_details_df = history_details_df.fillna('')

        company_summary = ms_qs.aggregate(
            total_opening=Sum('opening_balance'),
            pcqty_int=Sum('pcqty_int'),
            settle_qty=Sum('settle_qty'),
            # total_in=Sum('total_in'),
            # total_out=Sum('total_out'),
            total_closing=Sum('closing_balance')
        )

    company_options = deptoptions.objects.filter(
        used_bool=True
    ).values('company').order_by('company').distinct()

    history_details = history_details_df.to_dict('records')
    context = {
        'details': history_details,  # details_qs.order_by('-created_at'),
        'company_summary': company_summary,
        'company_options': company_options,  # 工廠列表
        'selected_company': selected_company,
        'selected_year': int(year),
        'selected_month': int(month),
        'month_range': range(1, 13),
    }
    return render(request, 'barcode\\SettlementDetailList.html', context)


@csrf_exempt
def settlement2(request):  # 這是結算的程式
    if request.method == 'POST':
        try:
            # 1. 獲取基本參數 (年份與月份仍由前端決定)
            selected_company = request.POST.get('selected_company')
            year = int(request.POST.get('year'))
            month = int(request.POST.get('month'))

            # 2. 安全解析 selected_ids
            selectedJobs_raw = request.POST.get('selectedJobs')

            # 檢查是否為空字串或 None
            if not selectedJobs_raw or selectedJobs_raw == "[]":
                return JsonResponse({'status': 'error',
                                     'msg': 'Please select at least one transaction before proceeding with the settlement.'})

            try:
                selectedJobs = json.loads(selectedJobs_raw)
                # 過濾掉可能的空值，並確保都是數字/有效格式
                selected_jobs = [i for i in selectedJobs if str(i).strip()]
            except json.JSONDecodeError:
                return JsonResponse({'status': 'error', 'msg': '無效的選取格式'})

            # print(f'selected_ids:{selected_jobs}')

            with transaction.atomic():
                # 3. 從選中的 ID 中，找出所有涉及到的 Job No 並分組
                # 我們只處理「尚未結算」的記錄,只取VE的記錄
                target_items = barcode_cutting.objects.filter(
                    jobno_text__in=selectedJobs,
                    settlement__isnull=True
                )

                if not target_items.exists():
                    return JsonResponse(
                        {'status': 'error', 'msg': 'The selected item has been settled or does not exist.'})

                # print(target_items.values)
                # 按 jobno_text 分組，計算每一組的總和
                # 結果格式會像： [{'jobno_text': 'JOB001', 't_in': 100}, {'jobno_text': 'JOB002', 't_in': 50}]

                # 定義您的轉換字典
                dept_mapping = dict(
                    deptoptions.objects.filter(used_bool=True, company=selected_company).values_list('barcodeDept',
                                                                                                     'ordertype_text'))
                # 變成 {'DI': ['FG_DG', 'DG-DI', 'VD-DI'], 'VE': ['DG-VE', 'VD-VE']}
                reversed_mapping = {}
                for full, short in dept_mapping.items():
                    reversed_mapping.setdefault(short, []).append(full)

                # 2. 正確建構聚合參數
                # print(reversed_mapping) #{'DI': ['TT-DI'], 'VE': ['TT-VE']}
                annotation_args = {}
                for short_name, full_names in reversed_mapping.items():
                    # Key 必須是 short_name (字串)，例如 'DI'
                    annotation_args[short_name] = Sum(
                        Case(
                            # 使用 __in 匹配列表中的任何一個部門
                            When(barcodeDept__in=full_names, then='qty_int'),
                            default=0,
                            output_field=IntegerField()
                        )
                    )
                # print(annotation_args)
                # {'DI': Sum(CASE WHEN < Q: (AND: ('barcodeDept__in', ['TT-DI'])) > THEN
                # F(qty_int), ELSE
                # Value(0)), 'VE': Sum(CASE
                # WHEN < Q: (AND: ('barcodeDept__in', ['TT-VE'])) > THEN
                # F(qty_int), ELSE
                # Value(0))}
                # 執行分組與條件加總
                # 6. 將屬於「這個 Job」且「被選中」的明細掛鉤到這個結算單
                # 1. 先取得該工單下所有的 DI 紀錄（假設 target_items 裡存的是 DI 紀錄）
                # 2. 結合字典，找出這些 DI 對應的 VE ID
                # 我們遍歷 QuerySet，取得其 ID，並從字典中 lookup
                ve_dept_names = reversed_mapping.get('VE', [])  # 結果是 ['DG-VE']

                job_summaries = target_items.values('jobno_text').annotate(**annotation_args)
                # print(job_summaries,'......................................')
                settled_jobs = []
                # 只結VE 有對應的 DI
                for entry in job_summaries:
                    curr_job_no = entry['jobno_text']
                    t_in = entry['DI'] or 0
                    t_out = entry['VE'] or 0  # 出庫邏輯依需求調整

                    # 4. 尋找該 Job 的上月期初 (Opening Balance)
                    prev_month = month - 1 if month > 1 else 12
                    prev_year = year if month > 1 else year - 1
                    last_settlement = MonthlySettlement.objects.filter(
                        year=prev_year,
                        month=prev_month,
                        jobno_text=curr_job_no,
                        company=selected_company  # 確保是同一個公司的同一個 Job
                    ).first()
                    opening_bal = last_settlement.closing_balance if last_settlement else 0
                    closing_bal = opening_bal + t_in - t_out

                    # 5. 為這個 Job 建立結算記錄
                    # 如果該月該 Job 已存在結算單，這裡使用 update_or_create 避免重複
                    settlement_obj, created = MonthlySettlement.objects.update_or_create(
                        year=year,
                        month=month,
                        jobno_text=curr_job_no,
                        company=selected_company,  # 關鍵：存入公司
                        defaults={
                            'opening_balance': opening_bal,
                            'total_in': t_in,
                            'total_out': t_out,
                            'closing_balance': closing_bal,
                            'is_locked': True
                        }
                    )

                    # 2. 結合工單過濾，並直接取 ID
                    # ve_ids = list(
                    #     target_items.filter(
                    #         jobno_text=curr_job_no,
                    #         barcodeDept__in=ve_dept_names
                    #     ).values_list('id', flat=True)
                    # )

                    # print(f"工單 {curr_job_no} 下對應的 VE ID 列表: {ve_ids}")

                    # 改為run_settlement(selected_ve_ids, year, month, company):
                    # 暫時忽略
                    # target_items.filter(jobno_text=curr_job_no).update(settlement=settlement_obj)
                    # ve_items=target_items.filter(jobno_text=curr_job_no,barcodeDept__in=ve_dept_names)

                    settled_jobs.append(curr_job_no)
                    # 1. 取得該工單下所有的 VE 明細 (這些是使用者在前端勾選或篩選出來要結算的)
                    ve_dept_names = reversed_mapping.get('VE', ['DG-VE'])
                    di_dept_names = reversed_mapping.get('DI', ['DG-DI'])

                    ve_items = target_items.filter(jobno_text=curr_job_no, barcodeDept__in=ve_dept_names)

                    for ve in ve_items:
                        # --- 核心動作 1：掛鉤 VE 本身 ---
                        ve.settlement = settlement_obj  # ms_obj 是您創建的 MonthlySettlement 對象
                        ve.save()

                        # --- 核心動作 2：找出對應的一對 DI 並同時掛鉤 ---
                        # 利用 jobno + bundleno + bundlesn 作為唯一 Key
                        di_record = barcode_cutting.objects.filter(
                            jobno_text=ve.jobno_text,
                            bundleno_text=ve.bundleno_text,
                            bundlesn_text=ve.bundlesn_text,
                            barcodeDept__in=di_dept_names,
                            settlement__isnull=True  # 確保這筆 DI 還沒被別的結算單用掉
                        ).first()

                        if di_record:
                            di_record.settlement = settlement_obj
                            di_record.save()
                        else:
                            # 可選：如果找不到 DI，代表這筆 VE 來源不明，可以在日誌記錄警告
                            print(f"Warning: VE {ve.id} 找不到對應的 DI 紀錄 (扎號:{ve.bundleno_text})")

                return JsonResponse({
                    'status': 'success',
                    'msg': f'已完成以下 Job 的結算: {", ".join(settled_jobs)}'
                })

        except Exception as e:
            return JsonResponse({'status': 'error', 'msg': str(e)})

    return JsonResponse({'status': 'error', 'msg': '請使用 POST 請求'})


def settlement_detail_list2(request):
    # 獲取篩選參數
    year = request.GET.get('year', datetime.now().year)
    month = request.GET.get('month', datetime.now().month)
    selected_company = request.GET.get('selected_company', 'VD')  # 公司/部門
    job_no = request.GET.get('jobno_text')

    # --- 1. 明細查詢 ---
    details_qs = barcode_cutting.objects.filter(settlement__isnull=False).select_related('settlement')

    if selected_company:
        details_qs = details_qs.filter(settlement__company=selected_company)
    if year:
        details_qs = details_qs.filter(settlement__year=year)
    if month:
        details_qs = details_qs.filter(settlement__month=month)
    if job_no:
        details_qs = details_qs.filter(jobno_text__icontains=job_no)

    print(f'year,month,company:{year}_{month}_{selected_company}##########################################')
    # details_qs = barcode_cutting.objects.filter(settlement__year=year).filter(settlement__month=month).select_related('settlement')
    # ms_qs = MonthlySettlement.objects.all()
    # ms_qs.delete()
    # print(details_qs.values(),'##########################################3333')
    # --- 2. 公司當月匯總資料 (合併所有 Job No) ---
    company_summary = None
    if selected_company and year and month:
        # 找出該公司當月所有的結算主表記錄
        ms_qs = MonthlySettlement.objects.filter(
            year=year,
            month=month,
            company=selected_company,
            # 這裡假設你的 MonthlySettlement 有關聯部門或透過 Job 關聯
            # 根據你提供的 scancode.py，我們通常透過明細反查
            id__in=details_qs.values_list('settlement_id', flat=True).distinct()
        )

        details_data = details_qs.values(
            'settlement__year',  # 從關聯的主表拿年份
            'settlement__month',  # 從關聯的主表拿月份
            'jobno_text',
            'group_text',
            'style_text',
            'mpo_text',
            # 'cpo_text',
            # 'colname_text',
            # 'part_text',
            # 'bundleno_text',
            # 'bundlesn_text',
            'barcodeDept',  # 用於 Columns
            'qty_int',  # 用於 Values
            'settlement_id',
            'poqty_int'  # PC QTY
        )

        df = pd.DataFrame.from_records(details_data)

        # 2. 進行 Pivot Table
        if not df.empty:
            dept_dict = dict(deptoptions.objects.filter(used_bool=True).values_list('barcodeDept', 'ordertype_text'))
            df['Dept'] = df['barcodeDept'].map(dept_dict)
            df_pivot = pd.pivot_table(df,
                                      index=[
                                          'settlement__year',
                                          'settlement__month',
                                          'jobno_text',
                                          'poqty_int',
                                          'group_text',
                                          'style_text',
                                          'mpo_text',
                                          # 'cpo_text',
                                          # 'colname_text',
                                          # 'part_text',
                                          # 'bundleno_text',
                                          # 'bundlesn_text',
                                          'settlement_id'
                                      ],
                                      columns=['Dept'],
                                      values=['qty_int'],
                                      aggfunc='sum',
                                      fill_value=0).reset_index()

            # 3. 扁平化欄位名稱 (例如將 ('qty_int', 'DI') 轉為 'DI')
            df_pivot.columns = [
                col[1] if col[1] else col[0]
                for col in df_pivot.columns.values
            ]

            # 將處理後的結果轉為字典傳給前端
            df_pivot.sort_values(by=['mpo_text', 'group_text', ], inplace=True, ascending=True)  # 'bundleno_text',
            history_details = df_pivot.to_dict(orient='records')
        else:
            history_details = []

        company_summary = ms_qs.aggregate(
            total_opening=Sum('opening_balance'),
            total_in=Sum('total_in'),
            total_out=Sum('total_out'),
            total_closing=Sum('closing_balance')
        )

    company_options = deptoptions.objects.filter(
        used_bool=True
    ).values('company').order_by('company').distinct()

    context = {
        'details': history_details,  # details_qs.order_by('-created_at'),
        'company_summary': company_summary,
        'company_options': company_options,
        'selected_company': selected_company,
        'selected_year': int(year),
        'selected_month': int(month),
        'month_range': range(1, 13),
    }
    # print(history_details)
    return render(request, 'barcode\\SettlementDetailList.html', context)


@csrf_exempt
def undo_settlement(request):
    if request.method == 'POST':
        try:
            # 1. 接收前端傳來的結算主表 IDs
            s_ids_raw = request.POST.get('settlement_ids')
            if not s_ids_raw:
                return JsonResponse({'status': 'error', 'msg': '未接收到結算單 ID'})

            s_ids = json.loads(s_ids_raw)  # 這是一個 ID 列表

            with transaction.atomic():
                # 2. 安全檢查：確認這些結算單是否可以被取消（必須是該 Job 的最新月份）
                target_ms_list = MonthlySettlement.objects.filter(id__in=s_ids)

                if not target_ms_list.exists():
                    return JsonResponse({'status': 'error', 'msg': '找不到指定的結算紀錄'})

                for ms in target_ms_list:
                    # 檢查該公司、該工單是否有更晚的紀錄
                    future_exists = MonthlySettlement.objects.filter(
                        company=ms.company,
                        jobno_text=ms.jobno_text
                    ).filter(
                        Q(year__gt=ms.year) | Q(year=ms.year, month__gt=ms.month)
                    ).exists()

                    if future_exists:
                        return JsonResponse({
                            'status': 'error',
                            'msg': f'【工單 {ms.jobno_text}】取消失敗：已有更晚月份的結算，請先由新至舊取消。'
                        })

                # 3. 執行整單撤銷
                # A. 先將明細表中的關聯清空
                target_details = barcode_cutting.objects.filter(settlement_id__in=s_ids)
                total_unsettled = target_details.count()
                target_details.update(settlement=None)

                # B. 刪除主表記錄
                deleted_count = target_ms_list.delete()

                return JsonResponse({
                    'status': 'success',
                    'msg': f'已成功撤銷 {len(s_ids)} 份結算單，共計 {total_unsettled} 筆明細退回待結算。'
                })

        except Exception as e:
            return JsonResponse({'status': 'error', 'msg': f"系統錯誤: {str(e)}"})

    return JsonResponse({'status': 'error', 'msg': '無效請求'})


def contract_create(request):
    company_list = deptoptions.objects.filter(used_bool=True).values('company').distinct()

    buy_query = request.GET.get('buy_text', '').strip()
    style_query = request.GET.get('style_text', '').strip()

    pending_list = []

    if buy_query or style_query:
        # 1. 找出所有已經開過合同的 MPO
        existing_mpos = ContractDetail.objects.values_list('mpo_text', flat=True)

        # 2. 構建過濾條件
        filters = Q()
        if buy_query:
            filters &= Q(buy_text__icontains=buy_query)
        if style_query:
            filters &= Q(ftystyle_text__icontains=style_query)

        # 3. 排除已開過合同的 MPO
        # pending_list = PO_erp.objects.filter(filters).exclude(
        #     mpo_text__in='xxxxx'   #existing_mpos
        # ).values(
        pending_list = PO_erp.objects.filter(filters).values(
            'mpo_text', 'buy_text', 'ftystyle_text'
        ).annotate(
            total_qty=Sum('poqty_int')
        ).order_by('mpo_text')

    context = {
        'company_list': company_list,
        'pending_list': list(pending_list),
        'buy_query': buy_query,
        'style_query': style_query,
    }

    return render(request, 'barcode\\contract_form.html', context)


def contract_edit_view(request, contract_id):
    # 1. 獲取既有合同與明細
    contract = get_object_or_404(Contract, id=contract_id)
    details = contract.details.all()  # 假設 ForeignKey related_name='details'
    company_list = deptoptions.objects.filter(used_bool=True).values('company').distinct()

    if request.method == "POST":
        try:
            data = json.loads(request.body)
            action = data.get('action')  # 'update', 'cancel', 'close'

            with transaction.atomic():
                if action == 'cancel':
                    # 作廢：可以直接刪除或標記狀態
                    contract.delete()
                    return JsonResponse({'status': 'success', 'msg': '合同已作廢'})

                if action == 'close':
                    # 結案：標記 is_finished 為 True
                    contract.is_finished = True
                    contract.save()
                    return JsonResponse({'status': 'success', 'msg': '合同已結案'})

                if action == 'update':
                    # 修改：刪除舊明細，重新寫入新明細
                    contract.company = data.get('company')
                    contract.save()

                    contract.details.all().delete()  # 先清空舊明細
                    new_details = [
                        ContractDetail(
                            contract=contract,
                            mpo_text=item['mpo'],
                            buy_text=item['buy'],
                            part_text=item['part'],
                            fab_text=item['fab'],
                            thread_text=item['thread'],
                            label_text=item['label'],
                            poqty_int=int(item['qty']),
                            unit_price=float(item['price'])
                        ) for item in data.get('details', [])
                    ]
                    ContractDetail.objects.bulk_create(new_details)
                    return JsonResponse({'status': 'success', 'msg': '合同修改成功'})

        except Exception as e:
            return JsonResponse({'status': 'error', 'msg': str(e)})

    context = {
        'contract': contract,
        'details': details,
        'company_list': company_list,
        'is_edit_mode': True  # 標記為編輯模式
    }
    return render(request, 'barcode\\contract_editform.html', context)


@require_POST
def save_contract(request):
    try:
        data = json.loads(request.body)
        contract_no = data.get('contractNo', '').strip()
        details_data = data.get('details', [])
        print(details_data, '######################3333')
        company = data.get('company', ''),
        # 如果是 tuple 或 list，就取出第一個值
        if isinstance(company, (list, tuple)):
            company = company[0] if company else ''

        # 1. 檢查合同號是否重複 (主表)
        if Contract.objects.filter(contract_no=contract_no).exists():
            return JsonResponse({'status': 'error', 'msg': f'合同號 【{contract_no}】 已存在！'}, status=400)

        with transaction.atomic():
            # --- 重點：檢查提交的 MPO 是否已經被其他合同佔用 ---
            # 獲取本次提交的所有 MPO 清單
            incoming_mpos = [item.get('mpo') for item in details_data]

            # 查詢資料庫中是否已有這些 MPO (排除掉當前合同本身，如果是修改模式的話)
            existing_details = ContractDetail.objects.filter(contract__company=company, mpo_text__in=incoming_mpos)

            if existing_details.exists():
                # 找出具體是哪些 MPO 重複了，方便提示用戶
                conflict_mpos = list(existing_details.values_list('mpo_text', flat=True))
                return JsonResponse({
                    'status': 'error',
                    'msg': f'保存失敗！以下 MPO 已存在於其他合同中：{", ".join(conflict_mpos)}'
                }, status=400)

            # 2. 創建合同主體
            contract = Contract.objects.create(
                contract_no=contract_no,
                company=company,
                is_finished=False
            )


            # 3. 創建明細
            new_details = [
                ContractDetail(
                    contract=contract,
                    mpo_text=item.get('mpo'),
                    buy_text=item.get('buy', ''),
                    part_text=item.get('part', ''),
                    fab_text=item.get('fab', ''),
                    thread_text=item.get('thread', ''),
                    label_text=item.get('label', ''),
                    style_text=item.get('style', ''),
                    poqty_int=int(item.get('qty', 0)),
                    unit_price=float(item.get('price', 0))
                ) for item in details_data
            ]
            ContractDetail.objects.bulk_create(new_details)

        return JsonResponse({'status': 'success', 'msg': '合同保存成功！'})

    except Exception as e:
        return JsonResponse({'status': 'error', 'msg': str(e)}, status=500)


def export_contract_detail_to_excel(request):
    # 1. 獲取與查詢頁面相同的過濾條件
    buy_query = request.GET.get('buy_text', '').strip()
    style_query = request.GET.get('style_text', '').strip()

    # 2. 執行查詢並排除已開合同的項目
    existing_mpos = ContractDetail.objects.values_list('mpo_text', flat=True)
    queryset = PO_erp.objects.filter(
        buy_text__icontains=buy_query,
        ftystyle_text__icontains=style_query
    ).exclude(mpo_text__in=existing_mpos).values(
        'ftystyle_text', 'buy_text', 'mpo_text','part_text','fab_text','thread_text','label_text'
    ).annotate(total_qty=Sum('poqty_int'))

    # print(queryset)
    # 3. 轉換為 DataFrame 並準備導出
    data = []
    for item in queryset:
        data.append({
            'STYLE': item['ftystyle_text'],
            'BUY': item['buy_text'],
            'PART': item['part_text'],
            'FAB': item['fab_text'],
            'THREAD': item['thread_text'],
            'LABEL': item['label_text'],
            'MPO': item['mpo_text'],
            'QTY': item['total_qty'],
            'PRICE': 0.00  # 預留給用戶填寫的欄位
        })

    df = pd.DataFrame(data)

    # 4. 寫入內存並回傳
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='ContractDetails')

    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="MPO_Export_{buy_query}.xlsx"'
    return response


def ajax_import_excel_details(request):
    if request.method == "POST" and request.FILES.get('excel_file'):
        file = request.FILES['excel_file']
        file_name = file.name.lower()

        try:
            # 1. 根據文件擴展名選擇讀取方式
            if file_name.endswith('.csv'):
                # 處理 CSV
                # 因為前端導出時加了 \uFEFF (BOM)，這裡建議使用 utf-8-sig 編碼自動過濾 BOM
                # 如果文件較大，用 read_csv 效能更好
                df = pd.read_csv(file, encoding='utf-8-sig')
            elif file_name.endswith(('.xlsx', '.xls')):
                # 處理 Excel
                df = pd.read_excel(file)
            else:
                return JsonResponse({'status': 'error', 'msg': '不支援的文件格式，請上傳 Excel 或 CSV'})

            # 2. 統一清洗列名 (防止大小寫或空格導致抓不到資料)
            # 將所有欄位名稱轉為大寫並去除空格
            df.columns = [str(c).strip().upper() for c in df.columns]

            import_data = []
            errors = []

            # 3. 遍歷數據
            for index, row in df.iterrows():
                # 使用 .get() 並提供預設值，避免 KeyError
                # 注意：這裡的 Key 要跟 CSV/Excel 的表頭一致
                mpo = str(row.get('MPO', '')).strip()

                if not mpo or mpo == 'nan':
                    continue  # 跳過空行

                import_data.append({
                    'style': str(row.get('STYLE', '')),
                    'buy': str(row.get('BUY', '')),
                    'part': str(row.get('PART', '')),
                    'fab': str(row.get('FAB', '')),
                    'thread': str(row.get('THREAD', '')),
                    'label': str(row.get('LABEL', '')),
                    'mpo': mpo,
                    # 確保數字型態轉換正確，處理可能的 NaN 或空值
                    'qty': int(float(row.get('QTY', 0))) if pd.notna(row.get('QTY')) else 0,
                    'price': float(row.get('PRICE', 0)) if pd.notna(row.get('PRICE')) else 0,
                })

            return JsonResponse({'status': 'success', 'data': import_data, 'errors': errors})

        except Exception as e:
            # 打印詳細錯誤以便偵錯
            print(f"Import Error: {str(e)}")
            return JsonResponse({'status': 'error', 'msg': f"讀取失敗: {str(e)}"})

    return JsonResponse({'status': 'error', 'msg': '無效的請求'})


def contract_list_view(request):
    # 1. 獲取合約方清單用於下拉選單
    company_list = deptoptions.objects.filter(used_bool=True).values('company').distinct()

    # 2. 獲取查詢參數
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    selected_company = request.GET.get('selected_company')
    contract_no_query = request.GET.get('contract_no')

    # 3. 構建查詢條件
    filters = Q()
    if start_date and end_date:
        filters &= Q(create_date__date__range=[start_date, end_date])
    if selected_company:
        filters &= Q(company=selected_company)
    if contract_no_query:
        filters &= Q(contract_no__icontains=contract_no_query)

    # 4. 獲取合同清單並依日期倒序排列
    contracts = Contract.objects.filter(filters).order_by('-create_date')

    # 5. 获取当前这一页合同所涉及的所有 (BUY, STYLE) 的组合集合
    contract_details = ContractDetail.objects.filter(contract__in=contracts)

    # 提取当前所有明细里的 buy_text 列表和 style_text 列表（去重，减少数据库负担）
    current_buys = list(contract_details.values_list('buy_text', flat=True).distinct())
    current_styles = list(contract_details.values_list('style_text', flat=True).distinct())

    # 6. 精准查询 gc_parts：
    # 只查 (价格为0) 或者 (属于当前合同且价格大于0) 的数据，其余不相干的几万条正常数据直接忽略！
    gc_dict = {
        (part.buy_text, part.style_text): part.price_int
        for part in gc_parts.objects.filter(
            Q(price_int=0) |
            Q(ftyprimary_text=selected_company,buy_text__in=current_buys, style_text__in=current_styles, price_int__gt=0)
        )
    }

    # 用于在后台控制台打印统计
    total_missing_count = 0
    total_zero_count = 0
    total_contract_price_zero_count = 0  # 新增：合同本身单价为0的统计

    # 用一个字典来按 contract_id 归类存储异常明细
    contract_bad_map = {}
    contract_zeroprice_map = {}


    for detail in contract_details:
        key = (detail.buy_text, detail.style_text)

        is_bad = False
        error_msg = ""

        # ==========================================
        # 核心判断逻辑修改
        # ==========================================
        # 优先判断：如果合同明细本身的 unit_price 为 0
        if detail.unit_price == 0:
            is_bad = True
            error_msg = "合同单价为 0"
            total_contract_price_zero_count += 1
            if detail.contract_id not in contract_zeroprice_map:
                contract_zeroprice_map[detail.contract_id] = []
            contract_zeroprice_map[detail.contract_id].append(detail)
        # 其次判断：比对外部 Excel 导入的工时单价 gc_parts
        elif key in gc_dict:
            # 情况 A：Excel 里有，但加工价格填了 0
            if gc_dict[key] == 0:
                is_bad = True
                error_msg = "price 0"
                total_zero_count += 1
        else:
            # 情况 B：Excel 里压根没有导入这个 (BUY, STYLE)
            is_bad = True
            error_msg = "base lost"
            total_missing_count += 1
        # ==========================================

        # 如果发现任何一种异常，将其挂载到对应的合同分组里
        if is_bad:
            detail.error_reason = error_msg  # 动态追加错误原因，方便前端显示

            if detail.contract_id not in contract_bad_map:
                contract_bad_map[detail.contract_id] = []
            contract_bad_map[detail.contract_id].append(detail)

    # 7. 遍历 contracts，把属于它的异常明细列表动态绑定到合同对象上
    for contract in contracts:
        # 获取该合同的异常明细，没有就是空列表
        contract.missing_in_excel = contract_bad_map.get(contract.id, [])
        contract.bad_count = len(contract.missing_in_excel)
        contract.zero_price = contract_zeroprice_map.get(contract.id, [])
        contract.zero_price_count = len(contract.zero_price)

    # 8. 后台打印最终核对报告
    print("================= 最终核对报告 =================")
    print(f"❌ 1. 本批合同中 Excel 完全缺失的明细数量:   {total_missing_count} 条")
    print(f"⚠️ 2. 本批合同中 加工单价(gc)为 0 的明细数量:  {total_zero_count} 条")
    print(f"💰 3. 本批合同中 合同单价本身为 0 的明细数量:  {total_contract_price_zero_count} 条")
    print("================================================")

    # 9. 返回前端
    context = {
        'company_list': company_list,
        'contracts': contracts,
        'selected_company': selected_company,
        'start_date': start_date,
        'end_date': end_date,
    }
    return render(request, 'barcode/contract_list.html', context)

# def contract_form_view(request, contract_id=None):
#     """
#     此視圖同時處理創建與修改邏輯
#     """
#     # 1. 判斷模式：如果有 ID 就是修改模式，否則為創建模式
#     contract = None
#     if contract_id:
#         contract = get_object_or_404(Contract, id=contract_id)
#
#     # 2. 處理數據保存 (POST)
#     if request.method == "POST":
#         try:
#             data = json.loads(request.body)
#             action = data.get('action')  # 'update', 'close' 或新建邏輯
#
#             with transaction.atomic():
#                 # A. 執行更新或創建主表
#                 if contract:
#                     # 修改模式
#                     contract.company = data.get('company')
#                     contract.save()
#                     # 關鍵：先清除舊明細，再重新寫入新明細（這就是修改前端刪除行的後端體現）
#                     contract.details.all().delete()
#                 else:
#                     # 創建模式
#                     contract_no = data.get('contractNo')
#                     if Contract.objects.filter(contract_no=contract_no).exists():
#                         return JsonResponse({'status': 'error', 'msg': '合同號已存在！'}, status=400)
#
#                     contract = Contract.objects.create(
#                         contract_no=contract_no,
#                         company=data.get('company'),
#                         is_finished=False
#                     )
#
#                 # B. 寫入明細 (創建與修改共用此邏輯)
#                 details_data = data.get('details', [])
#                 new_details = [
#                     ContractDetail(
#                         contract=contract,
#                         mpo_text=item.get('mpo'),
#                         buy_text=item.get('buy', ''),
#                         poqty_int=int(item.get('qty', 0)),
#                         unit_price=float(item.get('price', 0))
#                     ) for item in details_data
#                 ]
#                 ContractDetail.objects.bulk_create(new_details)
#
#             return JsonResponse({'status': 'success', 'msg': '數據已成功保存'})
#
#         except Exception as e:
#             return JsonResponse({'status': 'error', 'msg': str(e)}, status=500)
#
#     # 3. 渲染頁面 (GET)
#     context = {
#         'contract': contract,  # 若為 None 則是創建模式
#         'details': contract.details.all() if contract else [],  # 加載既有明細
#         'company_list': deptoptions.objects.filter(used_bool=True).values('company').distinct(),
#         'is_edit_mode': True if contract else False  # 前端判斷標籤
#     }
#     return render(request, 'barcode\\contract_editform.html', context)

def contract_edit(request, contract_id):
    # 獲取指定合同對象
    contract = get_object_or_404(Contract, id=contract_id)

    if request.method == "POST":
        try:
            data = json.loads(request.body)
            action = data.get('action')  # 操作類型：update 或 close

            with transaction.atomic():
                if action == 'close':
                    # 執行結案邏輯
                    contract.is_finished = True
                    contract.save()
                    return JsonResponse({'status': 'success', 'msg': f'合同 {contract.contract_no} 已成功結案！'})

                if action == 'update':
                    # 執行修改邏輯
                    contract.company = data.get('company')
                    contract.save()

                    # 採用「先刪後插」策略更新明細，確保數據一致性
                    contract.details.all().delete()

                    new_details = [
                        ContractDetail(
                            contract=contract,
                            mpo_text=item.get('mpo'),
                            buy_text=item.get('buy', ''),
                            part_text=item.get('part', ''),
                            fab_text=item.get('fab', ''),
                            thread_text=item.get('thread', ''),
                            label_text=item.get('label', ''),
                            style_text=item.get('style', ''),
                            poqty_int=int(item.get('qty', 0)),
                            unit_price=float(item.get('price', 0))
                        ) for item in data.get('details', [])
                    ]
                    ContractDetail.objects.bulk_create(new_details)
                    return JsonResponse({'status': 'success', 'msg': '合同內容已更新！'})

        except Exception as e:
            return JsonResponse({'status': 'error', 'msg': str(e)}, status=500)

    # ==================== GET 請求：加載編輯界面 ====================

    # 1. 獲取當前合同的所有明細
    details = contract.details.all()

    # 2. 性能優化：提取當前合同明細中涉及到的所有 BUY 和 STYLE（去重）
    current_buys = list(details.values_list('buy_text', flat=True).distinct())
    current_styles = list(details.values_list('style_text', flat=True).distinct())
    current_company = list(details.values_list('contract__company', flat=True).distinct())

    # 3. 精準查詢 gc_parts：只查(價格為0)或者(屬於當前合同且價格大於0)的數據，拒絕全表掃描
    gc_dict = {
        (part.buy_text, part.style_text): part.price_int
        for part in gc_parts.objects.filter(
            #Q(price_int=0) |
            Q(ftyprimary_text=contract.company,buy_text__in=current_buys, style_text__in=current_styles)
        )
    }

    print(current_company,current_buys,gc_dict)



    # 4. 遍歷明細，動態將 Excel 的狀態綁定到每一個 detail 對象中
    for detail in details:
        key = (detail.buy_text, detail.style_text)

        if key in gc_dict:
            if gc_dict[key] == 0:
                detail.error_reason = f'no priceS'
                detail.is_bad = True
            else:
                detail.error_reason = f'{gc_dict[key]}'  # 正常數據
                detail.is_bad = False
        else:
            detail.error_reason = "no base"
            detail.is_bad = True

    # 5. 封裝 Context 返回前端
    context = {
        'contract': contract,
        'details': details,  # 此時的 details 裡面的每個對象都自帶 .error_reason 和 .is_bad 屬性了
        'company_list': deptoptions.objects.filter(used_bool=True).values('company').distinct(),
        'is_edit_mode': True  # 標記為編輯模式，供前端切換按鈕顯示
    }
    return render(request, 'barcode/contract_editform.html', context)


@require_POST
def contract_delete(request, contract_id):
    """
    徹底刪除合同及其關聯明細 (作廢功能)[cite: 1]
    """
    try:
        contract = get_object_or_404(Contract, id=contract_id)
        contract_no = contract.contract_no

        # Django 的 ForeignKey 默認設有 on_delete=models.CASCADE[cite: 1]
        # 刪除主表時，ContractDetail 會自動同步刪除
        contract.delete()

        return JsonResponse({
            'status': 'success',
            'msg': f'合同 【{contract_no}】 已成功作廢並從系統移除。'
        })
    except Exception as e:
        return JsonResponse({'status': 'error', 'msg': str(e)}, status=500)


def processing_plan_view(request):
    """
    加工計劃查詢與導出頁面
    """
    if request.method == "GET" and 'export' in request.GET:
        return export_processing_plan(request)

    # 獲取下拉選單的公司清單 (依據您的要求)
    company_list = deptoptions.objects.filter(
        used_bool=True
    ).values('company').order_by('company').distinct()

    return render(request, 'barcode/processing_plan.html', {
        'company_list': company_list
    })


def export_processing_plan(request):
    """
    執行 SQL 邏輯並導出 Excel
    # 計劃+部位+派工號+進度
    """
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    company = request.GET.get('company')

    try:
        # 1. 執行內層查詢 (對應 SQL 中的 a 表)
        # 內層分組聚合：按 MPO, Style, JobNo 等分組
        plan_qs = Plan_erp.objects.filter(
            ftyarea_text='PKI',
            plandate_date__range=[start_date, end_date]
        ).values(
            'customer_text', 'group_text', 'buy_text', 'style_text',
            'ftystyle_text', 'mpo_text', 'col_text', 'season_text', 'jobno_text'
        ).annotate(
            min_plancrd=Min('plancrd_date'),
            min_plandate=Min('plandate_date'),
            max_plandate=Max('plandate_date'),
            total_planqty=Sum('planqty_int'),
            daily_planqty=Max('planqty_int')
        )

        df_a = pd.DataFrame(list(plan_qs))
        if df_a.empty:
            return HttpResponse("查詢範圍內無數據", content_type="text/plain; charset=utf-8")

        # 2. 關聯 B 表 (pki_work_order) 獲取 pcqty
        job_nos = df_a['jobno_text'].unique().tolist()
        work_order_qs = work_order.objects.filter(
            work_order_no__in=job_nos
        ).values('work_order_no').annotate(pcqty=Sum('planqty_int'))

        df_b = pd.DataFrame(list(work_order_qs))

        # 3. 關聯 C 表 (pki_gc_parts)
        # 這裡套用可選的公司過濾條件
        parts_filter = {}
        if company:
            parts_filter['ftyprimary_text'] = company

        parts_qs = gc_parts.objects.filter(**parts_filter).values(
            'buy_text', 'style_text', 'type_text', 'ftyprimary_text','price_int','memo_text'
        )
        df_c = pd.DataFrame(list(parts_qs))

        # 4. Pandas Merge (模擬 LEFT JOIN)
        # A left join B
        result = pd.merge(df_a, df_b, left_on='jobno_text', right_on='work_order_no', how='left')

        # A left join C (基於 buy 和 style)
        # 如果有選公司，Merge 後會自動過濾掉不匹配的行
        result = pd.merge(result, df_c, on=['buy_text', 'style_text'],
                          how='left')  # how='inner' if company else 'left')

        if result.empty:
            return HttpResponse("匹配公司條件後無數據", content_type="text/plain; charset=utf-8")


        # 再來加進度

        kc_qs = barcode_cutting.objects.filter(Q(jobno_text__in=job_nos)).values(
            'jobno_text', 'barcodeDept', 'settlement_id').annotate(
            # 1. 計算該分組下 settlement_id 為 NULL 的總行數
            null_count=Count('id', filter=Q(settlement_id__isnull=True)),

            # 2. 透過 Case When 將數量轉換成 True/False
            settlement=Case(
                When(null_count=0, then=True),
                default=False,
                output_field=BooleanField()
            ),

            # 你原本的加總
            # QTY=Sum('qty_int'),
            QTY_DI=Sum(
                Case(
                    When(barcodeDept__contains='DI', then='qty_int'),
                    default=0,
                    output_field=IntegerField()
                )
            ),

            # 欄位二：加總所有包含 'VE' 部門的數量 (例如：XXX-VE)
            QTY_VE=Sum(
                Case(
                    When(barcodeDept__contains='VE', then='qty_int'),
                    default=0,
                    output_field=IntegerField()
                )
            )
        ).values('jobno_text','QTY_DI','QTY_VE','settlement')

        if kc_qs:
            df_qc = pd.DataFrame(list(kc_qs))
            df_qc = df_qc.groupby('jobno_text', as_index=False).agg({
                # settlement 只要其中有一個是 True (有NULL)，結果就是 True；否則為 False
                # 如果你的 settlement 代表「是否完全結清」，想表達「只要有一個未結清就是未結清」，可以用 any() 或 all()，這裡示範只要有 True 就保留 True
                'settlement': 'max',
                # 數量欄位直接相加
                'QTY_DI': 'sum',
                'QTY_VE': 'sum'
            })
            print(df_qc[df_qc['jobno_text']=='WD2604-03428'])
            # df_qc = df_qc.pivot_table(
            #     values='QTY',
            #     index='jobno_text',
            #     columns='barcodeDept',
            #     fill_value=0
            # ).reset_index()
            result = pd.merge(result, df_qc, on=['jobno_text'],
                          how='left')  # how='inner' if company else 'left')


        # 5. 排序與清理
        result = result.sort_values(by=[
            'buy_text', 'group_text', 'mpo_text', 'jobno_text', 'total_planqty', 'type_text', 'ftyprimary_text'
        ,'price_int','memo_text'])

        # 移除多餘的 Join Key
        if 'work_order_no' in result.columns:
            result = result.drop(columns=['work_order_no'])

        # 6. 導出 Excel
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            result.to_excel(writer, index=False, sheet_name='ProcessingPlan')

        output.seek(0)
        file_name = f"Plan_{start_date}_to_{end_date}.xlsx"
        response = HttpResponse(
            output.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{file_name}"'
        return response

    except Exception as e:
        return HttpResponse(f"導出出錯: {str(e)}", status=500)


# 假设所有部门只有两个：'DEPT_A' 和 'DEPT_B'，或者根据你的业务定义
# 这里根据 logic: 检查 match_cols 下是否少于 2 个 barcodeDept


def check_missing_barcode(request):
    if request.method != 'POST':
        return JsonResponse({
            'status': 'error',
            'msg': 'Method not allowed',
            'missing_list': []
        }, status=405)

    try:
        data = json.loads(request.body)
        company = data.get('company')
        jobnos = data.get('jobnos', [])

        dept_rows = list(
            deptoptions.objects.filter(
                company=company,
                used_bool=True
            ).values('barcodeDept', 'process')
        )

        if not dept_rows:
            return JsonResponse({
                'status': 'success',
                'msg': 'No config found',
                'missing_list': []
            })

        required_depts = list(
            deptoptions.objects.filter(company=company, used_bool=True, process='KC').values_list(
                'barcodeDept', flat=True))

        dept_process = {
            row['barcodeDept']: row['process']
            for row in dept_rows
        }

        qs = barcode_cutting.objects.filter(process='KC',
            barcodeDept__in=required_depts,
            jobno_text__in=jobnos
        ).values(
            'id', 'barcodeDept', 'jobno_text',
            'col_text', 'size_text', 'part_text',
            'bundlesn_text', 'style_text',
            'qty_int', 'created_at'
        )

        df = pd.DataFrame.from_records(qs)

        if df.empty:
            return JsonResponse({
                'status': 'success',
                'msg': 'Found 0 records.',
                'missing_list': []
            })

        df['process'] = (
            df['barcodeDept'].map(dept_process)
        )

        # 保留原始扎號，補單時需要
        df['original_bundlesn'] = df['bundlesn_text']

        df.loc[
            df['process'].ne('KC'),
            'bundlesn_text'
        ] = 'FG'

        match_cols = [
            'process', 'jobno_text',
            'col_text', 'size_text',
            'part_text', 'bundlesn_text'
        ]

        qty_df = df.groupby(
            match_cols + ['barcodeDept'],
            as_index=False,
            dropna=False
        ).agg(
            qty=('qty_int', 'sum'),
            source_id=('id', 'first'),
            style_text=('style_text', 'first'),
            created_at=('created_at', 'min'),
            original_bundlesn=('original_bundlesn', 'first')
        )

        missing_list = []

        for key, group in qty_df.groupby(
            match_cols, dropna=False
        ):
            entry = dict(zip(match_cols, key))
            process = entry['process']

            expected_depts = [
                dept for dept in required_depts
                if dept_process[dept] == process
            ]

            qty_map = dict(zip(
                group['barcodeDept'],
                group['qty']
            ))

            if not qty_map:
                continue

            # 以已有部門的最大累計量作為檢查基準
            target_qty = max(qty_map.values())

            source_row = group.loc[
                group['qty'].idxmax()
            ]

            for dept in expected_depts:
                actual_qty = qty_map.get(dept, 0)

                if process == 'KC':
                    # KC：保留原本「缺少部門」的判斷
                    missing_qty = (
                        target_qty if dept not in qty_map else 0
                    )
                else:
                    # 非 KC：比較各部門累計數量
                    missing_qty = max(
                        target_qty - actual_qty, 0
                    )

                if missing_qty <= 0:
                    continue

                missing_list.append({
                    'jobno_text': entry['jobno_text'],
                    'col_text': entry['col_text'],
                    'size_text': entry['size_text'],
                    'part_text': entry['part_text'],
                    'bundlesn_text': (
                        source_row['original_bundlesn']
                        if process == 'KC' else 'FG'
                    ),
                    'process': process,
                    'source_id': int(source_row['source_id']),
                    'style_text': source_row['style_text'],
                    'current_dept': ', '.join(qty_map.keys()),
                    'target_dept': dept,
                    'qty': int(missing_qty),
                    'created_date': (
                        source_row['created_at'].strftime('%Y-%m-%d')
                        if pd.notna(source_row['created_at'])
                        else ''
                    )
                })

        return JsonResponse({
            'status': 'success',
            'msg': f'Found {len(missing_list)} records.',
            'missing_list': missing_list
        })

    except Exception as e:
        return JsonResponse({
            'status': 'error',
            'msg': str(e)
        }, status=500)


def create_manual_barcode(request):
    response_data = {'status': 'error', 'msg': 'Unknown error', 'missing_list': []}
    if request.method != 'POST':
        return JsonResponse(response_data, status=405)

    try:
        data = json.loads(request.body)
        items = data.get('items', [])

        # 1. 取得允許補單的 KC 部門
        kc_depts = set(
            deptoptions.objects.filter(process='KC', used_bool=True).values_list('barcodeDept',
                                                                                 flat=True))

        # 2. 先檢查所有補單資料
        # 只要有一筆非 KC，整批拒絕
        for item in items:
            if item.get('target_dept') not in kc_depts:
                return JsonResponse({'status': 'error',
                    'msg': f"只有 KC 製程允許手動補單：{item.get('target_dept')}"}, status=403)

        # 3. 全部驗證通過，才建立 InventoryOrder
        orderno_text = f"FIX-{timezone.now().strftime('%y%m%d%H%M')}-{request.user.username}"

        inventory_order = InventoryOrder.objects.create(order_no=orderno_text,
            created_by=request.user)

        for item in items:
            # 获取原记录
            #fields = ['jobno_text', 'part_text', 'bundlesn_text']
            original = barcode_cutting.objects.filter(process='KC',
                jobno_text=item['jobno_text'],
                col_text=item['col_text'],
                size_text=item['size_text'],
                part_text=item['part_text'],
                bundlesn_text=item['bundlesn_text']
            ).first()
            #print(original,'###############################################')

            if original:
                # 创建新对象（不改变原对象）
                new_record = barcode_cutting()
                # 复制字段（排除 ID）
                for field in original._meta.fields:
                    if field.name != 'id':
                        setattr(new_record, field.name, getattr(original, field.name))

                # 覆盖关键字段
                new_record.barcodeDept = item['target_dept']
                new_record.user_text = item['target_dept']
                new_record.orderno_text = orderno_text
                new_record.parent_order = inventory_order
                new_record.source = "MANUAL_FIX"

                # 使用用户输入的时间
                user_date_str = item.get('manual_created_at')  # 此时是 'YYYY-MM-DD'
                if user_date_str:
                    # 转换为 datetime 对象，时间默认为 00:00:00
                    parsed_date = parse_date(user_date_str)
                    if parsed_date:
                        # 将 date 对象转换为 datetime 对象
                        new_record.created_at = datetime.combine(parsed_date,time())

                # print("--- New Record Details ---")
                # for field in new_record._meta.fields:
                #     field_name = field.name
                #     field_value = getattr(new_record, field_name)
                #     print(f"{field_name}: {field_value} (Type: {type(field_value).__name__})")
                # print("--------------------------")

                new_record.save()
                # qs = barcode_cutting.objects.filter(id=new_record.id).values()
                # generate_pdf(new_record.jobno_text, new_record.orderno_text,new_record.barcodeDept, new_record.group_text,qs)
        return JsonResponse({'status': 'success', 'msg': f'Finished Jobno is {orderno_text}'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'msg': str(e)}, status=500)