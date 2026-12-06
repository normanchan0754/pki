import os

import numpy as np
import pandas as pd
import datetime

pd.set_option('display.max_columns', None)

fields_cty = ['MPO', '色組', '尺寸', '國別']
fields_col = ['MPO', '色組', '尺寸']


def droplevel(df, strfrom, strto):
    df.reset_index(inplace=True)
    df.columns = [''.join(col).strip().replace(strfrom, strto) for col in df.columns.values]

    return df


def style2cstyle(s):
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

def splitsum2(df, myfield):  # 將數量進行分配,# 實際訂單和實際進度,FCS 沒有色組
    df[myfield] = 0
    print("one")
    # 第一次分配：欠累欠數 < 總數表示已完成
    df['已分配數'] = 0
    df['欠數'] = df['加裁數']
    df['欠數累計'] = df.groupby(fields_cty)['加裁數'].transform('cumsum')
    df['可分配數'] = df['國別總_' + myfield]
    df[myfield] = df.apply(lambda s: s['加裁數'] if (s['欠數累計'] <= s['可分配數']) else 0, axis=1)
    print("two")
    # 第二次分配：余數放最後一個
    df['已分配數'] = df.groupby(fields_cty)[myfield].transform('sum')
    df['可分配數'] = df['國別總_' + myfield] - df['已分配數']
    df['欠數序號'] = df[(df['加裁數'] - df[myfield]) > 0].groupby(fields_cty).cumcount() + 1
    df.loc[df['欠數序號'] == 1, myfield] = df['可分配數']
    # df[(df['加裁數'] - df[myfield]) > 0][myfield] = df.apply(lambda s: s['可分配數'] if (s['欠數序號'] == 1) else s[myfield],axis=1)
    print("tree")
    # 第三次分配
    df['已分配數'] = df.groupby(fields_col)[myfield].transform('sum')
    df['欠數'] = df['加裁數'] - df[myfield]
    df['欠數累計'] = df.groupby(fields_col)['欠數'].transform('cumsum')
    df['可分配數'] = df['色組總_' + myfield] - df['已分配數']
    df[df['欠數'] > 0][myfield] = df.apply(lambda s: s['加裁數'] if (s['欠數累計'] <= s['可分配數']) else 0, axis=1)
    print("four")
    # 第四次分配
    df['已分配數'] = df.groupby(fields_col)[myfield].transform('sum')
    df['可分配數'] = df['色組總_' + myfield] - df['已分配數']
    df['欠數序號'] = df[(df['加裁數'] - df[myfield]) > 0].groupby(fields_col).cumcount() + 1
    df.loc[df['欠數序號'] == 1, myfield] = df[myfield] + df['可分配數']
    df['項目']=myfield
    df['完成數']=df[myfield]


    return df

def showprog2(df_posize, df_prog, searchfield):   #實際訂單和實際進度
    # 把不同BUY 也分配了
    df_posize['STYLE'] = df_posize['STYLE'].apply(lambda s: style2cstyle(s))
    # 訂單
    mypo_df = df_posize[
        ['客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組', '尺寸', '最新交期', '預計出口日', '出貨方式', '訂單數', '國別', 'CPO', 'PO ITEM',
         '加裁數']].copy()

    mypo_df.sort_values(by=['客戶', '季別', 'BUY', 'STYLE', 'MPO', '色組', '尺寸', '國別', '最新交期', '加裁數', 'CPO'],
                        inplace=True)  # 同貨期不同國家有問題
    mypo_df['STYLE'] = mypo_df['STYLE'].apply(lambda s: style2cstyle(s))
    # 聯結廠區 searchfield
    # mypo_df = pd.merge(mypo_df, df_fty[['季別', 'STYLE', '工廠']], left_on=['季別', 'STYLE'],
    #                    right_on=['季別', 'STYLE'], how='left')
    myprog_df = df_prog[['MPO', '色組', '尺寸', '國別', searchfield]]

    prog_size_cty = pd.pivot_table(myprog_df, index=fields_cty,
                                   values=searchfield,
                                   # values=['排程數', '派工數F', 'QC數', '入倉數'],
                                   aggfunc=[np.sum], fill_value=0)
    prog_size_cty = droplevel(prog_size_cty, 'sum', '國別總_')
    prog_size_col = pd.pivot_table(myprog_df, index=fields_col,
                                   values=searchfield,
                                   # values=['排程數', '派工數F', 'QC數', '入倉數'],
                                   aggfunc=[np.sum], fill_value=0)
    prog_size_col = droplevel(prog_size_col, 'sum', '色組總_')
    PO_PROG = pd.merge(mypo_df, prog_size_cty, how='left', on=fields_cty)
    PO_PROG = pd.merge(PO_PROG, prog_size_col, how='left', on=fields_col)


    PO_PROG = splitsum2(PO_PROG, searchfield)

    # writer = pd.ExcelWriter('D:\\進度.xlsx', engine='openpyxl')
    # PO_PROG.to_excel(writer, sheet_name='Price', index=True)
    # writer.close()

    print('正在查詢進度:',searchfield)
    # 負數是多出來的

    PO_PROG = PO_PROG[PO_PROG[searchfield] != 0]
    output = pd.pivot_table(PO_PROG,
                            index=['項目','CPO', '色組','尺寸','PO ITEM'],
                            values=['完成數'],
                            aggfunc=[np.sum], fill_value=0)

    droplevel(output, 'sum', '')
    return output

