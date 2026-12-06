from .myunit import *
import os
import re

import numpy as np
import pandas as pd
from openpyxl.styles import Alignment, Font, NamedStyle


def pygen_pcpo(f1, f2):
    def ab(df):
        return '\n'.join(df.values)

    day_sheets = []
    sheetlist = []

    sheetpo = pd.read_excel(f1, sheet_name=0, header=0, index_col=None, na_values=[""])  # 采購終合查詢

    # sheetfac = pd.read_excel(f2, sheet_name=0, header=0, index_col=None, na_values=[""])  #如果沒有怎麼辦,應付評價
    sheetfac = f2
    sheetfac = dict_diangoChange(sheetfac, 'Notes_payable', False)
    # sheetdk = pd.read_excel(path + '\\data\\存倉抵扣.xls', sheet_name='存倉抵扣', header=0, index_col=None, na_values=[""])

    result = {}

    # 未到廠
    # sheetfac1 = sheetfac[sheetfac['倉入到廠日期'].isnull()]  # 未到廠的船班

    # sheetfac1 = pd.pivot_table(sheetfac1, index=['船班代號', 'STYLE', 'MPO', '廠商名稱', '收貨日期', '料號'],
    #                            values=['本次驗收量'],
    #                            aggfunc={'本次驗收量': np.sum}, fill_value=0)
    # sheetfac1.reset_index(inplace=True)
    if len(sheetfac)>0:
        sheetfac1 = sheetfac[sheetfac['倉入到廠日期'] == '-']  # 未到廠的船班, 要設置一個空的FRAME
    else:
        sheetfac1=pd.DataFrame(columns=['MPO', '未到廠'])



    if len(sheetfac1) > 0:
        sheetfac1['未到廠'] = sheetfac1[
                               '船班代號'] + ' :' + sheetfac1['收貨日期'].map(lambda x: str(x)[5:10]) + ' ' + sheetfac1[
                               '廠商名稱'].map(
            lambda x: re.findall(r'[^()]+', x)[0]) + ' #' + sheetfac1['料號'] + '  ' + ' ' + sheetfac1['本次驗收量'].map(
            '{:.0f}'.format)
        sheetfac1 = pd.DataFrame(sheetfac1.groupby(['MPO'])['未到廠'].apply(ab))
    else:
        sheetfac1['未到廠'] = ''



    # 到廠
    # sheetfac2 = sheetfac[sheetfac['倉入到廠日期'].notnull()]  # 未到廠的船班


    # sheetfac2 = pd.pivot_table(sheetfac2, index=['MPO', '廠商名稱', '料號'],
    #                            values=['本次驗收量'],
    #                            aggfunc={'本次驗收量': np.sum}, fill_value=0)
    # sheetfac2.reset_index(inplace=True)
    if len(sheetfac)>0:
        sheetfac2 = sheetfac[sheetfac['倉入到廠日期'] != '-']  # 未到廠的船班
    else:
        sheetfac2 = pd.DataFrame(columns=['MPO', '到廠'])

    if len(sheetfac2):
        sheetfac2['到廠'] = sheetfac2['廠商名稱'].map(
            lambda x: re.findall(r'[^()]+', x)[0]) + ' #' + sheetfac2['料號'] + '  ' + ' ' + sheetfac2['本次驗收量'].map(
            '{:.0f}'.format)
        sheetfac2 = pd.DataFrame(sheetfac2.groupby(['MPO'])['到廠'].apply(ab))
    else:
        sheetfac2['到廠'] = ''

    typelist = ['F', 'A']
    # sheetpo = sheetpo[
    #     ['BUY', 'STYLE', 'MPO', '料號', '廠商', '大類說明', '採購區域', '料別', '採購單號', '色號', '供應商確認貨期', '採購數量', '驗收數量', '驗收欠數',
    #      'MPO件數',
    #      '最新需求量']]
    sheetpo = sheetpo[
        ['BUY', 'STYLE', 'MPO', '料號', '廠商', '大類說明', '採購區域', '料別', '採購單號', '色號', '供應商確認貨期', '採購數量',
         'MPO件數',
         '最新需求量']]
    # 在這裏結合采購綜合查詢算出
    sheetpo['採購數量'] = sheetpo['採購數量'].fillna(0)

    sheetfac3 = pd.pivot_table(sheetfac, index=['採購單號','料號', '色號', 'MPO'], values=['本次驗收量'], aggfunc={'本次驗收量': np.sum},
                               fill_value=0)
    sheetfac3.columns = [''.join(col).strip().replace('sum', '') for col in sheetfac3.columns.values]  # 總目標數
    sheetfac3.reset_index(drop=False, inplace=True)

    sheetpo=pd.merge(sheetpo,sheetfac3,on=['採購單號','料號', '色號', 'MPO'],how='left')
    sheetpo['本次驗收量'] = sheetpo['本次驗收量'].fillna(0)
    sheetpo.rename(columns={'本次驗收量':'驗收數量'},inplace=True)
    sheetpo['驗收欠數']=sheetpo['驗收數量']-sheetpo['採購數量']

    sheetlast = pd.pivot_table(sheetpo[sheetpo['料別'] == 'F'], index=['MPO'], values=['供應商確認貨期'],
                               aggfunc={'供應商確認貨期': np.max, }, fill_value='')
    sheetlast.columns = [''.join(col).strip().replace('min', '') for col in sheetlast.columns.values]  # 總目標數
    sheetlast.reset_index(drop=False, inplace=True)
    sheetlast.rename(columns={'供應商確認貨期': '主料最晚貨期'}, inplace=True)
    # sheetlast['最晚貨期'] = sheetlast['最晚貨期'].apply(lambda s: '{:%m-%d}'.format(s))

    # 采購量和欠收欠數用應付評價

    # sheetpo = pd.pivot_table(sheetpo, index=['廠商', '料號', '色號', 'BUY', 'STYLE', 'MPO', '大類說明', '採購區域', '料別', '供應商確認貨期'],
    #                          values=['MPO件數', '最新需求量', '採購數量', '驗收數量', '驗收欠數'],
    #                          aggfunc={'MPO件數': np.mean, '最新需求量': np.mean, '採購數量': np.sum, '驗收數量': np.sum,
    #                                   '驗收欠數': [np.sum]},
    #                          fill_value=0)

    # 还是要用采购单号
    sheetpo = pd.pivot_table(sheetpo, index=['廠商', '料號', '色號', 'BUY', 'STYLE', 'MPO', '大類說明', '採購區域', '料別', '供應商確認貨期'],
                             values=['MPO件數', '最新需求量', '採購數量','驗收數量','驗收欠數' ],
                             aggfunc={'MPO件數': np.mean, '最新需求量': np.mean, '採購數量': np.sum, '驗收數量': np.sum,'驗收欠數': np.sum},
                             fill_value=0)
    sheetpo.columns = [''.join(col).strip().replace('sum', '').replace('mean', '') for col in sheetpo.columns.values]  # 總目標數
    sheetpo.reset_index(drop=False, inplace=True)

    sheetpo['type'] = sheetpo['料別']
    sheetMpo = pd.DataFrame({'count': sheetpo.groupby(['BUY', 'STYLE', 'MPO', 'MPO件數']).size()}).reset_index()
    sheetMpo.drop(columns=['count'], inplace=True)

    # output = pd.DataFrame()
    output = sheetMpo.copy(deep=True)
    sheetpo.sort_values('供應商確認貨期')
    for type in typelist:
        sheetpotype = sheetpo[(sheetpo['type'] == type) & (sheetpo['驗收欠數'] < 0)]  # 驗收欠數>0
        # 只是列出了一個，還少了很多
        sheetpotype[type] = sheetpotype['廠商'] + ' #' + sheetpotype['料號'] + '  ' + sheetpotype[
            '色號'].map(str) + ' PI:' + sheetpotype['供應商確認貨期'].map(lambda x: str(x)[5:10]) + ' 欠:-' + sheetpo['驗收欠數'].map(
            str) + '/' + sheetpo['驗收數量'].map(str) + ' [' + sheetpo['最新需求量'].map(
            '{:.0f}'.format) + ']'  + sheetpotype['供應商確認貨期'].map(lambda x: '' if x > datetime.date.today() - datetime.timedelta(days=5) else ' DELAY') # map('%m%d'.format) %.2f
        sheetpotype = pd.DataFrame(sheetpotype.groupby(['MPO'])[type].apply(ab))
        output = pd.merge(output, sheetpotype, left_on=['MPO'], right_on=['MPO'], how='left')

    output = pd.merge(output, sheetlast, left_on=['MPO', ], right_on=['MPO', ], how='left')

    output = pd.merge(output, sheetfac1, left_on=['MPO'], right_on=['MPO'], how='left')
    output = pd.merge(output, sheetfac2, left_on=['MPO'], right_on=['MPO'], how='left')

    output['主料最晚貨期'].fillna(datetime.date.today() + datetime.timedelta(days=90), inplace=True)
    # output['主料最晚貨期'] = output['主料最晚貨期'].apply(lambda  s:'YYYY-MM-DD'.format(s))

    return output
