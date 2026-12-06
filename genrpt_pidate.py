import numpy as np
import pandas as pd
import datetime
import pdfplumber
from .myunit import formatdate, formulaplan, addformula

def pygen_pidate(vendor,file, outfile):
    writer = pd.ExcelWriter(outfile, engine='openpyxl', date_format='yyyy/m/d')  # 结果文件
    if vendor == 'YKK':
        df_ykk = pd.read_excel(file, sheet_name=0, header=1, index_col=None, na_values=['NA'],converters={'First': str, 'Now': str})
        df_ykk['CustmerOrderNo']=df_ykk['CustmerOrderNo'].apply(lambda s:s[0:9])
        df_output=pd.pivot_table(df_ykk,index=['CustmerOrderNo','Color','OrderNo'],values=['First'],aggfunc=np.max)
        df_output.reset_index(drop=False, inplace=True)
        df_output.columns = [''.join(col).strip().replace('max', '') for col in df_output.columns.values]  # 總目標數
        #df_output['CustmerOrderNo']=df_output['CustmerOrderNo'].apply(lambda s:s[0:9])
        df_output['key']=df_output['CustmerOrderNo']+df_output['Color']
        df_output['First']=df_output['First'].apply(lambda s:datetime.datetime.strptime(s, "%Y%m%d"))
        #df_output['Now']=df_output['Now'].apply(lambda s:datetime.datetime.strptime(s, "%Y%m%d"))
        df_output = formatdate(df_output)
        df_output[['key','CustmerOrderNo','Color','OrderNo','First']].to_excel(writer, sheet_name='YKK', index=False)

    elif vendor == 'BYIA':
        df_output=pd.DataFrame(columns=["PO","VENDORPO","PIDATE"])
        with pdfplumber.open(file) as pdf:
            content = ''
            for i in range(len(pdf.pages)):
                # 读取PDF文档第i+1页
                page = pdf.pages[i]
                page_content = '\n'.join(page.extract_text().split('\n')[:-1])
                if "E.TEXTINT CORP." in page_content:
                    pidate = page_content.split('Delivery')[1].split('Fax')[0].split(':')[1].strip()
                    po = page_content.split('Your Ref.')[1].split('Payment')[0].split(':')[1].strip()
                    vendorpo = page_content.split('Ref .')[1].split('Rm905')[0].split(':')[1].strip()
                    print(po,pidate,vendorpo)
                    df_output.loc[i] =[po,vendorpo,pidate]

        df_output = formatdate(df_output)
        df_output.to_excel(writer, sheet_name='BYIA', index=False)


    writer.close()
    return outfile