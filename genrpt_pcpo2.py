import numpy as np
import pandas as pd
import datetime
from .myunit import formatdate, formulaplan, addformula
import re


def pygen_pcpo2(file, outfile):
    def ab(df):
        return '\n'.join(df.values)
    df = pd.read_excel(file, sheet_name=0, header=0, index_col=None, na_values=['NA'],converters={'First': str, 'Now': str})

    if len(df)>0:
        sheetfac1 = df[(df['狀態'] == '3')&(df['料別']=='F')]  # 未到廠的船班, 要設置一個空的FRAME
    else:
        sheetfac1=pd.DataFrame(columns=['MPO', '在途'])


    sheetfac1['本次點收量'] = sheetfac1['本次點收量'].fillna(0)
    sheetfac1['船班'] =     sheetfac1['船班']+    sheetfac1['預計船班']
    sheetfac1['船班'].fillna('',inplace=True)


    sheetfac1 = df
    if len(df) > 0:
        sheetfac1['列表'] = sheetfac1['船班'] + ' :' + sheetfac1['ETC'].map(lambda x: str(x)[5:10]) + ' ' + sheetfac1[
                               '廠商']+ ' #' + sheetfac1['料號'] + '  ' + ' ' + sheetfac1['本次點收量'].map(
            '{:.0f}'.format)
        sheetfac1['列表'].fillna('TBA', inplace=True)
        sheetfac1 = pd.DataFrame(sheetfac1.groupby(['MPO','料別','狀態'])['列表'].apply(ab))
    else:
        sheetfac1['在途'] = ''

    writer = pd.ExcelWriter(outfile, engine='openpyxl',date_format='yyyy/m/d')  # 结果文件
    sheetfac1.to_excel(writer, sheet_name='Material', index=True)
    writer.close()
    return outfile