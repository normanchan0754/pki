# 由小排程目標產生的可視小排程
import pandas as pd
import numpy as np
import datetime
from .myunit import *
#import openpyxl
from openpyxl.styles import PatternFill, Border, Side, Font, NamedStyle
from openpyxl.utils import get_column_letter
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.formatting.rule import Rule
from .myunit import dict_diangoChange,addformula
import os

# 下載中排程 #
def pygen_fcs_plan(dfholiday, df_plan, df_polist,myfilename):  # 下載中排程
    print('pygen_fcs_plan')
    resultfilelist = []
    mysheet1 = dict_diangoChange(df_plan, 'Fcs_Dialy', False)
    # 如果沒有中排程，會出錯
    factory = mysheet1['工廠'].unique()
    for fac in factory:
        name = myfilename.replace('fac', fac)
        writer = pd.ExcelWriter(name, engine='openpyxl', date_format='m/d',
                                datetime_format='m/d')
        wb = writer.book
        print(fac + '排程裝載完畢')
        mysheet = pd.pivot_table(mysheet1[mysheet1['工廠'] == fac],
                                 index=['班組', "目標日期", '客戶', 'BUY', 'MPO', "季節", '款號', '生產月', "planno1_int",
                                        "planno2_int", '日均產量', '同款'], values=["目標數", "最新交期", "天數"],
                                 aggfunc={'目標數': [np.sum], '天數': [np.sum], '最新交期': [np.min]}, fill_value=0)
        mysheet.reset_index(drop=False, inplace=True)
        mysheet.columns = mysheet.columns.droplevel(1)
        # print(mysheet[mysheet['planno1_int']==-1],'aaaaaaaaaaaaa')
        print(fac + '目標數統計完畢')

        mysheet.rename(columns={"planno1_int": "planno", "planno2_int": "planno2"}, inplace=True)

        mysheet['目標數'] = mysheet['目標數'].astype(int)
        mysheet['日均產量'].fillna(9999, inplace=True)
        #**********************************************************************************************

        planSewing = pd.pivot_table(mysheet, index=['班組', "planno", '客戶', '款號', 'BUY', 'MPO', '季節', '日均產量', '最新交期', '同款'],
                              values=["目標數", "目標日期"],
                              aggfunc={'目標數': [np.sum], '目標日期': [np.min, np.max]},
                              fill_value=0)

        planSewing.reset_index(drop=False, inplace=True)

        planSewing.columns = [
            ' '.join(col).replace('目標日期', '').replace('sum', '').replace('目標數', '安排數').replace('amin', '上線日').replace(
                'amax', '下線日').strip() for col in planSewing.columns.values]
        planSewing["配套期"] = ''
        planSewing["效率"] = FAC_EIFFIC
        planSewing['天數'] = 0 #plan['安排數'] / plan['日均產量']  # 每个转款有差异
        planSewing["上線日"] = planSewing["上線日"]  # .map(lambda s: datetime.datetime.strptime(s, "%Y%m%d"))
        planSewing["件數"] =0
        planSewing["已排數量"] =0
        planSewing["工廠"] =fac

        planSewing.rename(columns={"日均產量":'目標數'},inplace=True)
        planSewing = planSewing[
            ["上線日", "下線日", "班組", "款號", 'BUY', "客戶", "季節", "配套期", "最新交期", "安排數", "目標數", "天數", "效率","件數", "已排數量","工廠",'MPO', '同款']]
        planSewing[planSewing['安排數']>0].to_excel(writer, sheet_name='Sewing', index=False)

        #************************* 忽略 BUY, MPO ****************************************
        planSewingM = pd.pivot_table(mysheet, index=['班組', "planno2","生產月", '同款',  '日均產量'],
                              values=["目標數", "目標日期"],
                              aggfunc={'目標數': [np.sum], '目標日期': [np.min, np.max]},
                              fill_value=0)
        planSewingM.reset_index(drop=False, inplace=True)
        planSewingM.columns = [
            ' '.join(col).replace('目標日期', '').replace('sum', '').replace('目標數', '安排數').replace('amin', '上線日').replace(
                'amax', '下線日').strip() for col in planSewingM.columns.values]
        planSewingM["配套期"] = planSewingM["生產月"]
        planSewingM["效率"] = FAC_EIFFIC
        planSewingM['天數'] = 0 #plan['安排數'] / plan['日均產量']  # 每个转款有差异
        planSewingM["上線日"] = planSewingM["上線日"]  # .map(lambda s: datetime.datetime.strptime(s, "%Y%m%d"))
        planSewingM["款號"] = planSewingM["同款"]
        planSewingM["客戶"] ='ALL'
        planSewingM["BUY"] ='ALL'
        planSewingM["季節"] ='ALL'
        planSewingM["MPO"] ='ALL'
        planSewingM["最新交期"] =datetime.date(2099,12,31)

        planSewingM["件數"] =0
        planSewingM["已排數量"] =0
        planSewingM["工廠"] =fac

        planSewingM.rename(columns={"日均產量":'目標數'},inplace=True)
        planSewingM = planSewingM[
            ["上線日", "下線日", "班組", "款號", 'BUY', "客戶", "季節", "配套期", "最新交期", "安排數", "目標數", "天數", "效率","件數", "已排數量","工廠",'MPO', '同款']]
        planSewingM[planSewingM['安排數']>0].to_excel(writer, sheet_name='SewingM', index=False)
        #**********************************************************************************************************************
        df_polist[df_polist['工廠']==fac].to_excel(writer, sheet_name='PO PLAN', index=False)
        # df_polist.to_excel(writer, sheet_name='PO PLAN', index=False)
        # 将planSewing & df_polist 比较，按BUY,同款
        firstday = planSewing['上線日'].min()
        planSewingcomared=pd.pivot_table(planSewing, index=['同款','BUY'], values=["安排數"],aggfunc={'安排數': [np.sum]},fill_value=0)
        df_polistcomared=pd.pivot_table(df_polist[(df_polist['最新交期']>=firstday) & (df_polist['工廠']==fac)], index=['同款','BUY'], values=["未排件数"],aggfunc={'未排件数': [np.sum]},fill_value=0)
        compared = pd.merge(planSewingcomared,df_polistcomared,on=['同款','BUY'],how='outer')
        compared=compared.fillna(0)
        compared['差異（安排數-訂單件數']=compared['安排數']-compared['未排件数']
        compared.sort_values(['同款','BUY'],inplace=True)
        compared.to_excel(writer, sheet_name='DIFF', index=True)

        Holiday = dfholiday['hdate_date'].values.tolist()
        sheet1 = wb.create_sheet()
        sheet1.title = 'Holiday'
        sheet1.cell(row=1, column=1).value = 'Holiday'
        for row in range(0, len(Holiday)):
            sheet1.cell(row=row + 1 + 1, column=1).value = Holiday[
                row]  # datetime.datetime.strptime(Holiday[row], "%Y%m%d")  # 第二行寫起
            sheet1.cell(row=row + 1 + 1, column=1).number_format = 'mm/dd'

        writer.close()

        addformula(name, 'Sewing')
        #addformula(name, 'SewingM')
        addformula(name, 'PO PLAN')

        resultfilelist.append(fac)
        print(fac + '完成')

    print('ALL完成')
    return resultfilelist
