# 由小排程目標產生的可視小排程
import pandas as pd
import numpy as np
from .myunit import *
import datetime
import openpyxl
from openpyxl.styles import PatternFill, Border, Side, Font, NamedStyle
from openpyxl.utils import get_column_letter
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.formatting.rule import Rule
from .myunit import dict_diangoChange
import os

#不用了
def pygen_balance(polist,capacity,dialy3,mon_list,myfilename): #小排程表

    resultfilelist=[]
    Holiday = dfholiday['hdate_date'].values.tolist()
    factory = df_plan['ftytext_text'].unique()
    mon = mon_list[-1]
    planAll = pd.DataFrame()
    df_plan = dict_diangoChange(df_plan, 'Plan_erp', False)
    df_plan = pd.merge(df_plan, df_mpo, left_on=['MPO'], right_on=['mpo_text'], how='left')
    df_plan.rename(columns={'season_text': '季節'}, inplace=True)
    df_plan['cSTYLE'] = df_plan['STYLE'].apply(lambda s: s.replace(' ', '').split('-').pop(0))
    mysheet1 = df_plan

    font1 = Font(size=9, bold=False)  # 用於產量
    bd1 = Border(left=Side(border_style='thin'), right=Side(border_style='thin'), top=Side(border_style='thick'),
                 bottom=Side(border_style='thin'))
    styDate = NamedStyle(name='styDate', font=font1, number_format='mm/dd')
    styDate1 = NamedStyle(name='styDate1', font=font1, number_format='mm/dd')
    styText = NamedStyle(name='styText', font=font1, number_format='@')
    styQty = NamedStyle(name='styQty', font=font1, number_format='#,#')
    styDec = NamedStyle(name='styDec', font=font1, number_format='#.#')
    styPer = NamedStyle(name='styPer', font=font1, number_format='0%')

    def writesheet(df, ws):
        data = df.values
        max_row1, max_col1 = data.shape
        i = 1
        for column in df.columns:
            ws.cell(row=1, column=i).value = column
            i += 1
        for r1 in range(max_row1):
            for c1 in range(max_col1):
                ws.cell(row=2 + r1, column=1 + c1).value = data[r1][c1]
                if isinstance(data[r1][c1], datetime.date):
                    ws.cell(row=2 + r1, column=1 + c1).style = styDate1

    for fac in factory:
        # 寫入組
        name = mon + '小排程目标' + fac
        # writer = pd.ExcelWriter(path + u'\\rpt\\E小排程' + fac + '.xlsx', engine='openpyxl', date_format='m/d',
        #                         datetime_format='m/d')
        name = myfilename.replace('fac',fac)
        writer = pd.ExcelWriter(name, engine='openpyxl', date_format='m/d',
                                datetime_format='m/d')
        wb = writer.book

        print('開始處理' + fac + '廠.........')
        GroupW = [fac + '01', fac + '02', fac + '03', fac + '04', fac + '05', fac + '06', fac + '07', fac + '08',
                  fac + '09', fac + '10', fac + '11', fac + '12', fac + '13', fac + '14', fac + '15',
                  fac + '16', fac + '17', fac + '18']



        # mysheet2 = mysheet2[(mysheet2['月份'].isin(planmon))] 加了此句planno變了float

        print(fac + '排程裝載完畢aaaa')
        mytable = pd.DataFrame(
            columns=["班組", "款號", "BUY","季節", "上線日", "下線日", "安排數", "目標日期", "目標數", "天數", "CRD5", "配套期", "planno", "planno2",
                     "最新交期", "目標日"])


        # 如果沒有異動貨期，為丟失數據
        # 如果同一天有兩個貨期，取最早的        mysheet1=mysheet1[mysheet1['ftytext_text']=fac]
        mysheet = pd.pivot_table(mysheet1[mysheet1['ftytext_text']==fac], index=['組別', "目標日期", 'BUY',"季節", 'cSTYLE'], values=["目標數量", "異動貨期"],
                                 aggfunc={'目標數量': [np.sum], '異動貨期': [np.min]}, fill_value=0)
        mysheet.reset_index(drop=False, inplace=True)
        mysheet.columns = mysheet.columns.droplevel(1)
        print(fac + '目標數統計完畢')

        key = ''
        key2 = ''
        planno = 0
        planno2 = 0
        # 删除了重复的目标日期,这里会导致丢失了一些目标数,是为计算日期

        mysheet = mysheet.drop_duplicates(subset=["組別", "目標日期"], keep='last')  # 同一天只保留一個款,改成减1天

        for index, plan in mysheet.iterrows():

            group = plan["組別"]
            style1 = plan["cSTYLE"]
            style = style1
            bDate = plan["目標日期"].strftime('%Y%m%d')[0:10]

            eDate = bDate

            # tDate = plan["上線日"].replace(hour=0, minute=0, second=0)
            tqty = plan['目標數量']
            lt = 0  # plan["天數"]
            CRD5 = datetime.datetime.strptime('20210531', "%Y%m%d")  # datetime.datetime.strftime(plan["CPO交期"],"%m%d")
            BUY = plan["BUY"]
            SEASON = plan["季節"]
            tDate = plan["目標日期"]
            Mdate = ''
            GAC = plan["異動貨期"]
            planqty = 0
            # poqty = plan['分配數']
            # print(style,group,bDate)
            if len(style) > 0:
                # 產生每天的日目標，排除假日
                # newkey = group + style + BUY + GAC.strftime('%Y%m%d')+ tDate.strftime('%Y%m%d')[4:6]
                newkey = group + style + BUY+ SEASON
                newkey2 = group + style  # 改为班组+款号
                if key != newkey:
                    key = newkey
                    planno = planno + 1
                if key2 != newkey2:
                    key2 = newkey2
                    planno2 = planno2 + 1

                df2 = pd.DataFrame(
                    [[group, style, BUY, SEASON, bDate, eDate, planqty, tDate.strftime('%Y%m%d'), tqty, lt, CRD5, Mdate,
                      planno, planno2, GAC, tDate]],
                    columns=["班組", "款號", "BUY","季節", "上線日", "下線日", "安排數", "目標日期", "目標數", "天數", "CRD5", "配套期", "planno",
                             "planno2",
                             "最新交期", "目標日"])

                planqty = 0  # 只記錄一次
                #mytable = mytable.append(df2)
                mytable = pd.concat([mytable, df2], ignore_index=True)
        plan = mytable
        plan['生產月'] = plan['目標日期']
        plan['生產月'] = plan['生產月'].apply(lambda s: s[4:6])
        plan['目標數'] = plan['目標數'].astype(int)


        maxplanno2 = plan['planno2'].max()
        for i in range(1, maxplanno2):
            temp = plan[(plan['planno2'] == i)]
            Qtysum = temp['目標數'].sum()
            days = len(temp)
            plan['目標數'][plan['planno2'] == i] = Qtysum / days

        # plan.to_excel(writer, sheet_name='目標', index=True)
        # 按BUY 按款交期消失,因为每天只有一个日期，所以目标数变少，即日产量会变低
        # 如何变得精准
        plan = pd.pivot_table(plan, index=['班組', "planno", '款號', 'BUY','季節'], values=["目標數", "目標日期"],
                              aggfunc={'目標數': [np.mean, np.sum], '目標日期': [np.min, np.max, pd.Series.nunique]},
                              fill_value=0)

        plan.reset_index(drop=False, inplace=True)
        plan.columns = [
            ' '.join(col).replace('目標數', '').replace('目標日期', '').replace('mean', '目標數').replace('sum', '安排數').replace(
                'amin', '上線日').replace('amax', '下線日').replace('nunique', '排程天數').strip() for col in plan.columns.values]

        # plan["季節"] = ''
        plan["配套期"] = ''
        plan["客戶"] = ''
        plan["效率"] = FAC_EIFFIC
        plan["天數"] = 0
        # 不排除重复日期，改成排程天数减一天,不行，因为有些一天有几个目标，
        # 所以要用上线 减 下线，但是要减掉公众假期，取最晚一天和最早一天，然后从mylist中去算天数
        # 排程中已過的可能是改過日目標，或空著，所以還是不理想

        # plan['排程天數'] = plan.apply(lambda s: workdays(s),axis=1)
        plan['目標數'] = plan['安排數'] / plan['排程天數']  # 每个转款有差异
        plan["最新交期"] = datetime.datetime.strptime('20210531', "%Y%m%d")
        plan["上線日"] = plan["上線日"].map(lambda s: datetime.datetime.strptime(s, "%Y%m%d"))
        plan['排程下線日'] = plan['下線日']
        plan = plan[["上線日", "下線日", "班組", "款號", "BUY", "客戶", "季節", "配套期", "最新交期", "安排數", "目標數", "天數", "效率", '排程下線日']]
        planAll = pd.concat([planAll, plan], axis=0, join='outer')
        plan.to_excel(writer, sheet_name='Sewing', index=False)

        sheet1 = wb.create_sheet()
        sheet1.title = 'Holiday'
        sheet1.cell(row=1, column=1).value = 'Holiday'
        for row in range(0, len(Holiday)):
        # for row in range(Holiday):
            sheet1.cell(row=row + 1 + 1, column=1).value = Holiday[row] #datetime.datetime.strptime(Holiday[row], "%Y%m%d")  # 第二行寫起
            sheet1.cell(row=row + 1 + 1, column=1).number_format = 'mm/dd'
        # 要改成短日期格式，才能用

        font1 = Font(size=9, bold=False)  # 用於產量
        bd1 = Border(left=Side(border_style='thin'), right=Side(border_style='thin'), top=Side(border_style='thick'),
                     bottom=Side(border_style='thin'))
        styDate = NamedStyle(name='styDate', font=font1, number_format='mm/dd')
        styText = NamedStyle(name='styText', font=font1, number_format='@')
        styQty = NamedStyle(name='styQty', font=font1, number_format='#,#')
        styDec = NamedStyle(name='styDec', font=font1, number_format='#.#')
        styPer = NamedStyle(name='styPer', font=font1, number_format='0%')

        wsplan = writer.sheets['Sewing']
        group = ''
        for row in range(2, len(plan) + 2):
            if group == wsplan.cell(row=row, column=3).value:
                # if wsplan.cell(row=row, column=1).value == 0:  # 每組第一個已寫好日期
                wsplan.cell(row=row, column=1).value = '=OFFSET(A' + str(row) + ',-1,1)'  # 上線日
                wsplan.cell(row=row, column=3).value = '=OFFSET(C' + str(row) + ',-1,0)'  # 上線日
            else:
                group = wsplan.cell(row=row, column=3).value
                wsplan.cell(row=row, column=1).border = bd1

            wsplan.cell(row=row, column=2).value = '=IF(D' + str(row) + '="","",WORKDAY.INTL(A' + str(row) + ',L' + str(
                row) + '+INT(MOD(A' + str(row) + ',1)+MOD(L' + str(
                    row) + ',1))' + ',17,Holiday!$A$2:$A$101))+MOD(A' + str(
                row) + '+L' + str(row) + ',1)'  # 下線日
            wsplan.cell(row=row, column=12).value = '=J' + str(row) + '/K' + str(row) + '/M' + str(row) + ''  # 天數

        formatC = {'col': ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O'],
                   'width': [5, 5, 5, 14, 11, 5, 5, 16, 16, 5, 5, 3, 3],
                   'style': [styDate, styDate, styText, styText, styText, styText, styText, styText, styDate, styQty,
                             styQty,
                             styDec, styPer, styText, styText]}
        for i in range(0, len(formatC)):
            wsplan.column_dimensions[formatC['col'][i]].width = formatC['width'][i]

        for row in wsplan.iter_rows():
            for cell in row:
                cell.style = formatC['style'][cell.column - 1]

        wsplan.freeze_panes = 'F2'
        FullRange = "A1:" + openpyxl.utils.get_column_letter(wsplan.max_column) + str(wsplan.max_row)
        wsplan.auto_filter.ref = FullRange

        red_fill = PatternFill(bgColor="FF00FF00")
        # dxf = DifferentialStyle(fill=red_fill)
        dxf = DifferentialStyle(font=Font(color="DC143C"))
        r = Rule(type="expression", dxf=dxf, stopIfTrue=True)
        # r.formula = ['MOD(RIGHT($C2,1),2)=0']
        r.formula = ['MOD(RIGHT($C2,1),2)=0']
        wsplan.conditional_formatting.add("A2:M10000", r)

        # wb = writer.book
        # sheet1 = wb.create_sheet()
        # sheet1.title = "sewplan"
        wsplan.cell(row=1, column=14).value='訂單數'
        wsplan.cell(row=1, column=15).value='已排數量'
        wsplan.cell(row=1, column=16).value='工廠'
        wsplan.cell(row=1, column=17).value='MPO'
        wsplan.cell(row=1, column=18).value='序號'
        wsplan.cell(row=1, column=19).value=0
        writer.close()
        resultfilelist.append(fac)
        print(fac + '完成')

    print('ALL完成')
    return resultfilelist