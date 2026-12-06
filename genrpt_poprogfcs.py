import os

import numpy as np
import pandas as pd
from datetime import datetime

pd.set_option('display.max_columns', None)

fields_cty = ['MPO', '色組', '尺寸', '國別']
fields_col = ['MPO', '色組', '尺寸']


def droplevel(df, strfrom, strto):
    df.reset_index(inplace=True)
    df.columns = [''.join(col).strip().replace(strfrom, strto) for col in df.columns.values]

    return df


def style2cstyle(s):  #已經不能滿足了
    #FAN 位數太少，要加判斷
    if type(s) != 'str':
        s = str(s)
    return s.replace(' ', '').split('-').pop(0)


def groupdf(df, key, valuecol):
    temp = pd.pivot_table(df, index=key,
                          values=valuecol,
                          aggfunc=[np.sum], fill_value=0)
    temp = droplevel(temp, 'sum')
    return temp


def cumsumcolumn(df, key, cumcol):
    temp = df.groupby(key)[cumcol].cumsum()  # 遞增的相加, 大大簡化了程序
    return temp


def splitsumfcs(mypo_df, myprog_df):  # 將數量進行分配,# 實際訂單和實際進度,FCS 沒有色組

    mypo_df['加裁數累計'] = mypo_df.groupby(['STYLE'])['加裁數'].transform(
        'cumsum')  # 已经按货期排序
    # po 的順序決定分配

    myprog_df['目標數累計'] = myprog_df.groupby(['STYLE'])['目標數量'].transform('cumsum')  # 已经日期排序
    output = pd.merge(mypo_df, myprog_df, how='left', on=['STYLE'])
    # 過濾
    output['完成超數'] = output['目標數累計'] - output['加裁數累計']
    output = output[output['完成超數']>=0]
    output = pd.pivot_table(output, index=['CPO', '色組','PO ITEM'],
                            values=['目標日期'], aggfunc={'目標日期': np.min})

    return output

#12/31 已經沒有在用了
# def showprogfcs(df_po, df_plan):  # fcs訂單和fcs進度
#     # 小排程要先按MPO，色組，不存在2次分配
#     mypo_df = df_po[
#         ['訂單類型','客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組',  '最新交期', '國別', 'CPO','客戶P.O.', 'PO ITEM','訂單數','加裁數']].copy()
#     mypo_df['STYLE'] = mypo_df['STYLE'].apply(lambda s: style2cstyle(s))   # 是否有必要？
#
#     # mypo_df.sort_values(by=['STYLE',  'BUY','色組','MPO','最新交期', 'CPO',  'PO ITEM'],
#     #                     inplace=True)  # 同貨期不同國家有問題
#     # 不要貨期(用同一個交期就可以解決）
#     mypo_df.sort_values(by=['STYLE', '最新交期', 'BUY','色組','MPO', 'CPO',  'PO ITEM'],
#                         inplace=True)
#
#     # 小排程按MPO，色組填數
#     # 中排程按款號填數
#     myprog_df = df_plan[['STYLE', '目標日期', '目標數量']].copy()
#     myprog_df['STYLE'] = myprog_df['STYLE'].apply(lambda s: style2cstyle(s))  # 是否有必要？有，因為中排已改了
#     myprog_df.sort_values(by=['STYLE', '目標日期'],
#                           inplace=True)
#
#     PO_PROG = splitsumfcs(mypo_df, myprog_df)
#     output= pd.merge(mypo_df,PO_PROG,how='left',on=['CPO', '色組', 'PO ITEM'])
#     return output
