import numpy as np
import pandas as pd
from .myunit import formatdate, formulaplan, addformula
#import openpyxl


def pygen_auto_plan(file, outfile):
    def getpolist(df_po, group, Similar, dqty, lt, totalqty, begindate):
        # 如果找不到， 要返回原訂單，主要是SMS， 先假單進入PO PLAN
        # 因為日期取整，會導致算出的結果和
        cumdivlt = 0  # 本次累計
        # 如果是START K CO 等會找不到
        for index, row in df_po[df_po['同款'] == Similar].iterrows():
            # print(group, begindate, style, lt, cumdivlt, row['最新交期'])
            if (totalqty > 0) & (row['最新交期'] > begindate):
                style = row['款號']
                crd = row['最新交期'].strftime('%Y-%m-%d')
                polt = np.busday_count(begindate.strftime('%Y-%m-%d'), crd, weekmask='1111110', holidays=holidaylist)
                divlt = min(lt, polt)  # 可能會多一天，後面再來改，一個款有多筆記錄，不能一次取完，取件數
                divqty = min(divlt * dqty, row['未排件数'])  # 要比較數量，就存在了半天的問題,用excel 來處理
                divlt = divqty / dqty  # 反過來算有多少天,要何留小數
                totalqty = totalqty - divqty
                # 新增記錄
                if divqty > 0:
                    df_polist.loc[
                        len(df_polist), ['index', '上線日', '班組', '款號', 'BUY', '客戶', '季節', '最新交期', '安排數', '目標數', '效率',
                                         'MPO', '同款']] = index, begindate, group, style, row['BUY'], row['客戶'], row[
                        '季別'], \
                                                         row[
                                                             '最新交期'], divqty, dqty, 1, row['MPO'], Similar
                    df_po.loc[index, ['未排件数', '已排數量']] = row['未排件数'] - divqty, row['已排數量'] + divqty

                    cumdivlt = cumdivlt + divlt
                    begindate = np.busday_offset(begindate.strftime('%Y-%m-%d'), divlt, roll='forward',
                                                 weekmask='1111110',
                                                 holidays=holidaylist)
                    begindate = pd.to_datetime(str(begindate))
                lt = lt - divlt

        return cumdivlt

    # ******************************************************************************************************************************************
    df_polist = pd.DataFrame(
        columns=['index', '上線日', '下線日', '班組', '款號', 'BUY', '客戶', '季節', '配套期', '最新交期', '安排數', '目標數', '天數', '效率', '件數',
                 '已排數量', '工廠', '同款', 'MPO', '備注'])
    writer = pd.ExcelWriter(outfile, engine='openpyxl', datetime_format='mm/dd')  # 结果文件
    # df_file = pd.read_excel(file, None)

    df_plan = pd.read_excel(file, sheet_name='SewingM', header=0, index_col=None, na_values=['NA'])
    # df_plan = df_plan.replace(r'^\s+$', np.nan, regex=True).dropna(how='all')
    df_plan['同款'].fillna(df_plan['款號'],inplace=True)
    df_plan['planno'] = (
        ~((df_plan['班組'] == df_plan['班組'].shift(1)) & (df_plan['同款'] == df_plan['同款'].shift(1)))).transform('cumsum')
    # output=formulaplan(df_plan,True)


    df_holiday = pd.read_excel(file, sheet_name='Holiday', header=0, index_col=None, na_values=['無'])
    # df_holiday = df_holiday.replace(r'^\s+$', np.nan, regex=True).dropna(how='all')
    holidaylist = df_holiday['Holiday'].apply(lambda s: s.strftime('%Y-%m-%d') if pd.notna(s) else 0).to_list()

    # 要拿最新的未排数
    df_poplan = pd.read_excel(file, sheet_name='PO PLAN', header=0, index_col=None, na_values=['無'])
    df_poplan.sort_values(['同款', '最新交期'], inplace=True)
    df_poplan = formatdate(df_poplan)
    df_poplan.to_excel(writer, sheet_name='PO PLAN', index=False)

    # df_poplan = df_poplan.replace(r'^\s+$', np.nan, regex=True).dropna(how='all')
    # df_poplan = formulaplan(df_poplan,0,False)

    group = ''
    for index, row in df_plan.iterrows():
        # print(index,row)
        # if row['planno']>0:
        # 班組的第一筆要寫上去
        if (group != row['班組']):
            bDate = row['上線日']
            group = row['班組']
            bDatestring = pd.to_datetime(bDate).strftime('%Y-%m-%d')
            cumlt = 0

        print('本次分配的天數:', bDate)
        # 從哪一天開始，
        startdate = np.busday_offset(bDatestring, cumlt, roll='forward', weekmask='1111110',
                                     holidays=holidaylist)
        startdate = pd.to_datetime(str(startdate))
        #print(row['班組'], row['款號'], row['目標數'], row['安排數'] / row['目標數'], row['安排數'], startdate)
        # 改用同款去分配
        mylt = getpolist(df_poplan, row['班組'], row['同款'], row['目標數'], row['安排數'] / row['目標數'], row['安排數'], startdate)

        cumlt = cumlt + mylt

        #print(group, row['款號'], '本次分配的天數:', mylt, '累计天数:', cumlt, '最新上線日')

    df_polist = formatdate(df_polist)
    df_polist = df_polist[
        ['上線日', '下線日', '班組', '款號', 'BUY', '客戶', '季節', '配套期', '最新交期', '安排數', '目標數', '天數', '效率', '件數',
         '已排數量', '工廠', 'MPO', '同款']]
    df_polist[df_polist['安排數'] > 0].to_excel(writer, sheet_name='Sewing', freeze_panes=(1, 2), float_format="%0.1f",
                                             index=False)


    df_holiday = formatdate(df_holiday)
    df_holiday.to_excel(writer, sheet_name='Holiday', index=False)
    df_poplan = formatdate(df_poplan)
    df_poplan['未排FOB'] = df_poplan['未排件数'] * df_poplan['FOBUNIT']
    df_poplan.to_excel(writer, sheet_name='balance', index=False, )

    df_planm = pd.read_excel(file, sheet_name='SewingM', header=0, index_col=None, na_values=['無'])
    # df_plan = df_plan.replace(r'^\s+$', np.nan, regex=True).dropna(how='all')
    df_planm = formatdate(df_planm)
    df_planm.to_excel(writer, sheet_name='SewingM', index=False)

    # formater1 = writer.book.add_format({'num_format': '#,##0.0'})
    # formater2 = writer.book.add_format({'num_format': '#,##0'})
    # formater3 = writer.book.add_format({'num_format': 'mm/dd'})
    # sheet = writer.book.worksheets()[3]
    # sheet.set_column('L:L', 6, formater1)
    # sheet.set_column('J:J', 6, formater2)
    # sheet.set_column('A:B', 6, formater3)

    # 公式还没有进行计算，不能改格式
    # 格式化
    writer.close()

    # addformula(outfile, 'balance,Sewing,Sewing,MPO PLAN,')
    # addformula(outfile, ['balance','Sewing','Sewing','MPO PLAN'])
    addformula(outfile, 'balance')
    addformula(outfile, 'Sewing')
    addformula(outfile, 'SewingM')
    addformula(outfile, 'PO PLAN')

    return outfile
