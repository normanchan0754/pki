# 通過Excel 產生可視排程表, 每個廠要走一次
# 由於同一天有兩個款，所以匯總目標和與訂單數會有差異
# 數量小於一天的可能會被漏過
# 如果一個款有多個班組，用相同的色來填充
import calendar
import datetime
import numpy as np
import pandas as pd
from openpyxl.styles import PatternFill, Border, Side, Alignment, Font, NamedStyle
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.pagebreak import Break


# 上傳中排程#
def pygen_layout(myfilename, df_price, df_style):
    def get_one_mon_all_daylist(dates):
        a_mon_daylist = []
        mon_days = calendar.monthrange(int(dates[:4]), int(dates[4:6]))[1]  # 得到当前月的天数
        for i in range(1, int(mon_days) + 1):
            if len(str(i)) == 1:
                a_mon_daylist.append(dates[:6] + "0" + str(i))
            elif len(str(i)) == 2:
                a_mon_daylist.append(dates[:6] + str(i))
        return a_mon_daylist  # 日期

    def get_month_range(start_day, end_day):
        months = (end_day.year - start_day.year) * 12 + end_day.month - start_day.month
        month_range = ['%s%s' % (start_day.year + mon // 12, "%02d" % (mon % 12 + 1)) for mon in
                       range(start_day.month - 1, start_day.month + months)]
        return month_range

    def daterange(d1, d2):
        return (d1 + datetime.timedelta(days=i) for i in range((d2 - d1).days + 1))

    # model 生成了下劃線
    filename1 = myfilename.split('.').pop(0)
    filename2 = myfilename.split('.').pop()
    filename = filename1 + '-中排.' + filename2

    writer = pd.ExcelWriter(filename, engine='openpyxl')
    dtypes = {'上線日': datetime.datetime, '下線日': datetime.datetime}
    mysheet = pd.read_excel(
        read_excel,
        sheet_name='Sewing',
        header=0,
        index_col=None,
        parse_dates=['上線日','下線日'],
        na_values=[''],
        converters={'BUY': str, '配套期': str}
    )

    # mysheet = pd.read_excel(myfilename, sheet_name='Sewing', header=0, index_col=None, dtype=dtypes,
    #                         na_values=[''], converters={'BUY': str, '配套期': str})

    factory = mysheet['工廠'].unique()[0]

    # mysheet['最新交期'].fillna('',inplace=True)
    print(mysheet['上線日'])
    mysheet['配套期'] = mysheet['配套期'].fillna('')

    # 為防止被手動修改，這裏要update 一次，可以在程序外
    df_style.rename(columns={'season_text__name': '季節', 'style_text': '款號', 'Similar_text': '同款'}, inplace=True)
    mysheet.pop('同款')
    mysheet = pd.merge(mysheet, df_style[['季節', '款號', '同款']], on=['季節', '款號'], how='left')
    mysheet['同款'].fillna(mysheet['款號'], inplace=True)
    # mysheet.update(mysheet, df_style, join='left')

    mysheet2 = pd.read_excel(myfilename, sheet_name='Holiday', header=0, index_col=None,
                             na_values=[''], converters={'BUY': str, '配套期': str})
    Holiday = []
    for id, h in mysheet2.iterrows():
        Holiday.append(h['Holiday'].strftime('%Y%m%d'))

    # 不需要用到廠，涉及的月份

    firstday = min(mysheet['上線日'])
    lastday = max(mysheet['下線日'])
    promonlist = get_month_range(firstday, lastday)

    fontG = Font(size=24, bold=True)  # 用於Group
    font1 = Font(size=9, bold=False)  # 用於產量
    font2 = Font(size=10, bold=True)  # 用於BUY，日期
    font3 = Font(size=8, bold=True, italic=True, color="FFFF0000")  #
    font4 = Font(size=6, bold=False)  # 用於班組
    bd1 = Border(left=Side(border_style='thin'), right=Side(border_style='thin'), top=Side(border_style='thick'),
                 bottom=Side(border_style='thin'))
    bd2 = Border(left=Side(border_style='thick'))  # 左粗線
    bd3 = Border(left=Side(border_style='dashDot'))  # 左虛線
    bd7 = Border(bottom=Side(border_style='double'))  # qty  左粗線，底雙線

    styGroup = NamedStyle(name='styGroup', font=fontG, border=bd1, fill=PatternFill('lightGray', fgColor='FF00FF00'),
                          alignment=Alignment(horizontal='center', vertical='center', wrap_text=False, text_rotation=0))
    styBuy21 = NamedStyle(name='styBuy21', font=font1, border=bd2,
                          alignment=Alignment(horizontal='center', vertical='center', wrap_text=False, text_rotation=0))
    styBuy22 = NamedStyle(name='styBuy22', font=font1, border=bd3,
                          alignment=Alignment(horizontal='center', vertical='center', wrap_text=False, text_rotation=0))

    styStyle21 = NamedStyle(name='styStyle21', font=font2, border=bd2,
                            alignment=Alignment(horizontal='left', vertical='center', wrap_text=False, text_rotation=0))
    styStyle22 = NamedStyle(name='styStyle22', font=font2, border=bd3,
                            alignment=Alignment(horizontal='left', vertical='center', wrap_text=False, text_rotation=0))
    styOther21 = NamedStyle(name='styOther21', font=font3, border=bd2)
    styOther22 = NamedStyle(name='styOther22', font=font4, border=bd3)

    fixcol = 1
    fixrow = 1
    Mylist = []

    for m in promonlist:
        for date in get_one_mon_all_daylist(m):
            Mylist.append(date)

    mytable = pd.DataFrame(
        columns=["班組", "款號", "BUY", "客户", "季節", "上線日", "下線日", "安排數", "目標日期", "目標數", "天數", "CRD5", "配套期", "planno",
                 '同款'])

    # 如何將安排數按月切開
    print('read xls', datetime.datetime.now())
    key = ''
    key2 = ''

    planno = 0
    planno2 = 0
    print('mysheet:', len(mysheet))
    # 丟失了小數

    for index, Line in mysheet.iterrows():
        # print(Line)
        group = Line["班組"]
        style = Line["款號"]
        customer = Line["客戶"]
        season = Line["季節"]
        # bDate = Line["上線日"].replace(hour=0, minute=0, second=0, microsecond=0)
        # eDate = Line["下線日"].replace(hour=0, minute=0, second=0, microsecond=0)
        bDate = Line["上線日"]
        eDate = Line["下線日"]
        planqty = Line['安排數']
        dailyqty = Line['目標數']
        lt = Line["天數"]
        CRD5 = Line["最新交期"]
        BUY = Line["BUY"]
        MPO = Line["MPO"]
        Mdate = Line["配套期"]
        Similar = Line["同款"]

        # poqty = Line['分配數']
        if (len(style) > 0):
            # 產生每天的日目標，排除假日
            ltcount = 0
            planqtyttl = 0
            planqtyorg = planqty
            # 要按每天的目標數進行限制
            for tDate in daterange(bDate.date(), eDate.date()):
                newkey = group + style + BUY + MPO + tDate.strftime('%Y%m%d')[4:6]  # 隔月重寫一次
                newkey2 = group + Similar  # 改为班组+款号(同款）
                if key != newkey:
                    key = newkey
                    planno = planno + 1
                if key2 != newkey2:
                    key2 = newkey2
                    planno2 = planno2 + 1

                tqty = Line['目標數']
                # TARGETdate = Line["目標日"]
                # 在這裏丟失了數量,

                if (tDate.weekday() == 6) or (tDate.strftime('%Y%m%d') in Holiday):  # 目標數為零
                    tqty = 0  # 這個數量還是要分配出去
                elif (planqtyttl < planqtyorg):
                    tqty = min(tqty, planqtyorg - planqtyttl)
                    planqtyttl = planqtyttl + tqty
                else:
                    tqty = 0

                # 為了計算貨期，暫時修改
                # if (planqtyttl < planqtyorg):
                #     tqty = min(tqty, planqtyorg - planqtyttl)
                #     planqtyttl = planqtyttl + tqty
                # else:
                #     tqty = 0
                lt = tqty / dailyqty
                df2 = pd.DataFrame(
                    [[group, style, BUY, MPO, customer, season, bDate, eDate, planqty, tDate.strftime('%Y%m%d'), tqty,
                      lt, CRD5, Mdate,
                      planno, planno2, tDate, dailyqty, Similar]],
                    columns=["班組", "款號", "BUY", "MPO", "客户", "季節", "上線日", "下線日", "安排數", "目標日期", "目標數", "天數", "最新交期",
                             "配套期", "planno",
                             "planno2", "目標日", "日目標", "同款"])
                planqty = 0  # 只記錄一次
                #mytable = mytable.append(df2)
                mytable = pd.concat([mytable, df2], ignore_index=True)
    # 上面一步很慢
    print('mytable 完成')
    mytable['分配數'] = 0

    mytable['生產月'] = mytable['目標日期']
    mytable['生產月'] = mytable['生產月'].apply(lambda s: s[0:6])

    mytable['工廠'] = factory
    # mytable['工廠'] = mytable['班組'].apply(lambda s: s[0:1])

    # 算出FOB

    df_price.rename(columns={'season_text__name': '季節', 'style_text': '款號', 'fob_float': '報價單價', 'ie_float': 'IE'},
                    inplace=True)
    mytable = pd.merge(mytable, df_price[['季節', '款號', '報價單價', 'IE']], on=['季節', '款號'], how='left')

    mytable['同款'].fillna(mytable['款號'], inplace=True)
    mytable['金額'] = mytable['報價單價'] * mytable['目標數']
    mytable['總IE'] = mytable['IE'] * mytable['目標數']

    mytable2 = mytable.copy()
    mytable2["目標日期"] = mytable2["目標日期"].map(lambda s: datetime.datetime.strptime(s, '%Y%m%d'))
    mytable2.to_excel(writer, sheet_name='LIST', index=True)
    # output = pd.pivot_table(mytable2,index={'planno2',"班組", "款號"},values={"目標日", "目標數"},aggfunc={"目標日": [np.min, np.max],"目標數":[np.sum]})
    # output = pd.pivot_table(mytable2,index={'planno2',"班組", "款號"},values={"目標日", "目標數"},aggfunc={"目標日": [np.min, np.max],"目標數":[np.sum]})
    #不知道為什麼，順序是錯的

    output = pd.pivot_table(mytable2[~mytable2['款號'].str.startswith('START', na=False)], index={ "班組","同款", }, values={"目標日", "目標數"},
                            aggfunc={"目標日": [np.min, np.max], "目標數": [np.sum]})
    print(output)
    output.to_excel(writer, sheet_name='PLAN', index=True)

    # 按計劃號1匯總目標數
    plansum = pd.pivot_table(mytable, index=['planno'], values=['目標數'],
                             aggfunc=[np.sum], fill_value=0)
    plansum.columns = [''.join(col).strip().replace('sum', '總') for col in plansum.columns.values]  # 總目標數
    plansum.reset_index(drop=False, inplace=True)
    # 按計劃號2匯總目標數
    plansum2 = pd.pivot_table(mytable, index=['planno2'], values=['目標數'],
                              aggfunc=[np.sum], fill_value=0)
    plansum2.columns = [''.join(col).strip().replace('sum', '款') for col in plansum2.columns.values]  # 總目標數
    plansum2.reset_index(drop=False, inplace=True)
    # 一天只保留一款
    plan = mytable.drop_duplicates(subset=["班組", "目標日期"], keep='last')  # 會失去一些數量

    plan["planno"] = plan["planno"].astype(str).astype(int)
    # plan["planno2"] = plan["planno2"].astype(str).astype(int)
    plan = pd.merge(plan, plansum, left_on=['planno'], right_on=['planno'], how='left')
    plan = pd.merge(plan, plansum2, left_on=['planno2'], right_on=['planno2'], how='left')
    print(datetime.datetime.now())
    plan.reset_index(drop=True, inplace=True)  # 產生序號
    print('目標完成', datetime.datetime.now())

    plan['總目標數'] = plan.groupby('planno')['目標數'].transform('sum')
    plan['款目標數'] = plan.groupby('planno2')['目標數'].transform('sum')

    qty = 0
    poqty_index = list(plan.columns).index('分配數')

    # for id,row in plan.iterrows():
    #     qty=plansum[(plansum["班組"] == row["班組"]) & (plansum["款號"] == row["款號"]) & (plansum["BUY"] == row["BUY"])]["安排數"]
    #     plan.loc[id, u'分配數'] = int(qty)
    # print('分配數太慢',datetime.datetime.now())

    # plansum.to_excel(writer, sheet_name='plansum')
    # plansum2.to_excel(writer, sheet_name='plansum2')

    # plan = pd.merge(plan, sheetMachine, left_on=['cSTYLE'], right_on=['cSTYLE'], how='left')
    # plan['H TTL'] = plan['目標數'] * plan['H'] / 3600
    # plan['T TTL'] = plan['目標數'] * plan['T'] / 3600

    plan['H'] = 0
    plan['T'] = 0
    plan['H TTL'] = 0
    plan['T TTL'] = 0

    plan[['H', 'T', 'H TTL', 'T TTL']] = plan[['H', 'T', 'H TTL', 'T TTL']].fillna(0)
    planMH = pd.pivot_table(plan, index=['班組', '款號'], columns=['目標日期'], values=['H TTL'],
                            aggfunc=[np.sum], fill_value=0, margins=True, margins_name='合計')
    planMH.reset_index(inplace=True)
    planMT = pd.pivot_table(plan, index=['班組', '款號'], columns=['目標日期'], values=['T TTL'],
                            aggfunc=[np.sum], fill_value=0, margins=True, margins_name='合計')
    planMT.reset_index(inplace=True)
    plan['cSTYLE'] = plan['款號']
    # plan.to_excel(writer,
    #               columns=['班組', '款號', 'BUY', '上線日', '下線日', '目標日期', '目標數', '配套期', '總目標數', '款目標數', 'planno', 'planno2',
    #                        'cSTYLE', '生產月', '目標日'], sheet_name='明細', index=False)

    print('基礎數據完成')

    maxGroup = 18
    # 寫入組

    # wb = writer.book
    # 寫入組

    wb = writer.book
    sheet1 = wb.create_sheet(0)
    sheet1.title = "實際"

    print('開始處理.........')
    # GroupW = [fac + '01', fac + '02', fac + '03', fac + '04', fac + '05', fac + '06', fac + '07', fac + '08',
    #           fac + '09', fac + '10', fac + '11', fac + '12', fac + '13', fac + '14', fac + '15',
    #           fac + '16', fac + '17', fac + '18']
    GroupW = plan['班組'].unique().tolist()

    myCell = sheet1.cell(row=1, column=1)  # fixcol fixrow 來設置才正確
    myCell.value = '日期'
    myCell.border = Border(top=Side(border_style='thick'), bottom=Side(border_style='medium'))

    for i in range(0, len(GroupW)):
        print('group:' + GroupW[i])
        # 寫入組別,openpyxl 是從1行1列開始算起
        ####### sheet1

        sheet1.cell(row=1 + fixrow + i * 5, column=1).style = styGroup  # 只畫再合並，但最後一格還是沒有畫到
        sheet1.merge_cells(start_row=1 + fixrow + i * 5, start_column=1, end_row=1 + fixrow + i * 5 + 4,
                           end_column=1)
        sheet1.cell(row=1 + fixrow + i * 5, column=1).value = GroupW[i]
        sheet1.row_dimensions[1 + fixrow + i * 5].height = 10  # BUY
        sheet1.row_dimensions[1 + fixrow + i * 5 + 1].height = 18  # STYLE
        sheet1.row_dimensions[1 + fixrow + i * 5 + 2].height = 10  # PO QTY
        sheet1.row_dimensions[1 + fixrow + i * 5 + 3].height = 10  # MATERIAL
        sheet1.row_dimensions[1 + fixrow + i * 5 + 4].height = 10  # PLAN QTY

        sheet1.row_dimensions[1 + fixrow + i * 5].height = 1  # BUY
        sheet1.row_dimensions[1 + fixrow + i * 5 + 1].height = 18  # STYLE
        sheet1.row_dimensions[1 + fixrow + i * 5 + 2].height = 1  # PO QTY
        sheet1.row_dimensions[1 + fixrow + i * 5 + 3].height = 1  # MATERIAL
        sheet1.row_dimensions[1 + fixrow + i * 5 + 4].height = 10  # PLAN QTY

    # 寫入日期

    for i in range(0, len(Mylist)):
        # sheet1
        sheet1.column_dimensions[get_column_letter(1 + fixcol + i)].width = 2
        myCell1 = sheet1.cell(row=fixrow, column=fixcol + i + 1)
        myCell1.border = Border(top=Side(border_style='thick'), bottom=Side(border_style='medium'))

        for k in range(1, 19):
            sheet1.cell(row=fixrow + k * 5, column=1 + fixcol + i).border = bd7

        if Mylist[i][6:] == '01':
            myCell1.value = Mylist[i][4:6]
            myCell1.fill = PatternFill('solid', fgColor='FFBB00')

        else:
            myCell1.value = Mylist[i][6:]

    print('廠表頭處理完畢', len(plan))

    x = 0
    fixcol = 1
    fixrow = 1

    formulalist = []
    for i in range(0, len(Mylist)):
        myformula = ''
        for k in range(0, len(GroupW)):
            myformula = myformula + get_column_letter(1 + i + 1) + str(1 + fixrow + 3 + k * 5) + '+'
        myformula = myformula + '0'
        formulalist.append(myformula)

    OldKey = 0
    OldKey2 = 0

    NewStyle = 0
    # 同月份，同組，同款，同BUY按順序分切
    plan = plan[plan['目標日期'] >= promonlist[0]]  # 避免第一个日期有错

    # print(plan.head())
    for index, row in plan.iterrows():
        Row1 = GroupW.index(row["班組"])
        # print(row["班組"])
        if row["目標日期"] in Mylist:
            Col1 = Mylist.index(row["目標日期"])

            Key = row['planno']
            Key2 = row['planno2']
            sheet1.cell(row=1 + fixrow + Row1 * 5 + 4, column=1 + Col1 + fixcol).value = row["目標數"]  # 永遠都不受影響
            if (row["目標日"] > row["最新交期"]):  # 区分虚线和实线
                sheet1.cell(row=1 + fixrow + Row1 * 5 + 4, column=1 + Col1 + fixcol
                            ).fill = PatternFill('solid', fgColor='FFBB00')

            sheet1.cell(row=1 + fixrow + Row1 * 5 + 4, column=1 + Col1 + fixcol).font = font4  # 永遠都不受影響

            if Key != OldKey:  # key = plan no     #同款不再打印
                OldKey = Key
                # 當同一KEY被分開時有問題
                iCount = plan[plan["planno"] == Key].shape[0] - 1

                sheet1.merge_cells(start_row=1 + fixrow + Row1 * 5, start_column=1 + Col1 + fixcol,
                                   end_row=1 + fixrow + Row1 * 5,
                                   end_column=1 + Col1 + fixcol + iCount)
                sheet1.merge_cells(start_row=1 + fixrow + Row1 * 5 + 2, start_column=1 + Col1 + fixcol,
                                   end_row=1 + fixrow + Row1 * 5 + 2,
                                   end_column=1 + Col1 + fixcol + iCount)

                sheet1.cell(row=1 + fixrow + Row1 * 5, column=1 + Col1 + fixcol
                            ).value = row['BUY']  # + '({:.0f})'.format(row['總目標數'])

                if Key2 != OldKey2:  # key = plan no     #同款不再打印
                    OldKey2 = Key2
                    iCount2 = plan[plan["planno2"] == Key2].shape[0] - 1
                    sheet1.merge_cells(start_row=1 + fixrow + Row1 * 5 + 1, start_column=1 + Col1 + fixcol,
                                       end_row=1 + fixrow + Row1 * 5 + 1,
                                       end_column=1 + Col1 + fixcol + iCount2)  # 中排程不要merge, 以便第一个可以显示出来
                    if 'SMP' not in row['BUY']:
                        sheet1.cell(row=1 + fixrow + Row1 * 5 + 1, column=1 + Col1 + fixcol
                                    ).value = row["款號"] + ' (' + '{:.0f}'.format(row["款目標數"]) + ')'

                # 配套改成數量
                sheet1.cell(row=1 + fixrow + Row1 * 5 + 2, column=1 + Col1 + fixcol
                            ).value = '{:.0f}'.format(row['總目標數'])  # + ' avg：{:.0f}'.format(row["目標數"])
                sheet1.cell(row=1 + fixrow + Row1 * 5 + 3, column=1 + Col1 + fixcol
                            ).value = 'M:' + row["配套期"] + ' CRD:' + row["最新交期"].strftime('%m%d')

                if NewStyle != row["班組"] + row["款號"]:  # 区分虚线和实线
                    sheet1.cell(row=1 + fixrow + Row1 * 5, column=1 + Col1 + fixcol
                                ).style = styBuy21
                    sheet1.cell(row=1 + fixrow + Row1 * 5 + 1, column=1 + Col1 + fixcol
                                ).style = styStyle21
                    sheet1.cell(row=1 + fixrow + Row1 * 5 + 2, column=1 + Col1 + fixcol).style = styOther21
                    sheet1.cell(row=1 + fixrow + Row1 * 5 + 3, column=1 + Col1 + fixcol).style = styOther21
                    # sheet1.cell(row=1 + fixrow + Row1 * 5 + 4, column=1 + Col1 + fixcol).style = styTarget21

                else:
                    sheet1.cell(row=1 + fixrow + Row1 * 5, column=1 + Col1 + fixcol
                                ).style = styBuy22
                    sheet1.cell(row=1 + fixrow + Row1 * 5 + 1, column=1 + Col1 + fixcol
                                ).style = styStyle22
                    sheet1.cell(row=1 + fixrow + Row1 * 5 + 2, column=1 + Col1 + fixcol).style = styOther22
                    sheet1.cell(row=1 + fixrow + Row1 * 5 + 3, column=1 + Col1 + fixcol).style = styOther22

                NewStyle = row["班組"] + row["款號"]

                # 獨立處理字體，改原色
            sheet1.cell(row=1 + fixrow + Row1 * 5 + 2, column=1 + Col1 + fixcol
                        ).font = font1
            sheet1.cell(row=1 + fixrow + Row1 * 5 + 3, column=1 + Col1 + fixcol
                        ).font = font4

    # 格式貨 sheet1

    sheet1.freeze_panes = 'B2'
    sheet1.page_setup.paperSize = sheet1.PAPERSIZE_A4  # 纸张大小
    sheet1.page_setup.orientation = 'landscape'
    sheet1.page_margins.left = 0.1
    sheet1.page_margins.right = 0.2
    sheet1.page_margins.top = 0.4
    sheet1.page_margins.bottom = 0.2
    sheet1.page_margins.header = 0.0
    sheet1.oddHeader.right.text = "Page &[Page] of &N"
    sheet1.print_title_cols = 'A:A'  # the first two cols
    sheet1.print_title_rows = '1:1'  # the first row
    sheet1.oddHeader.left.text = '中排程'
    try:
        sheet1.page_breaks.append(Break(id=46))
    except:
        sheet1.row_breaks.append(Break(id=46))

    writer.close()
    return filename, mytable2  # table2 保持了完整的記錄
