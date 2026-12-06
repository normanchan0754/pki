from .models.models_base import *
import pandas as pd
from .myunit import *
import numpy as np

# def get_factory(df,season,style,buy,*args):  #add factory name:factory_text
#     df[style] = df[style].apply(lambda s: style2cstyle(s))
#     print(args,'aaaaaaaaaaaaaaaaaaaa')
#     df_stylefty = pd.DataFrame.from_records(
#         Style_fty.objects.all().values('season_text', 'style_text', 'factoryname_text', ''.join(args)))
#     df_stylefty.rename(columns={"season_text": season,"style_text": style}, inplace=True)
#     df = pd.merge(df, df_stylefty, on=[season, style], how='left')
#     df["factoryname_text"] = df["factoryname_text"].fillna('TBA')
#
#
#     df_buyfty = pd.DataFrame.from_records(
#         BUY_fty.objects.all().values('season_text', 'style_text', 'BUY_text','factoryname_text'))
#     df_buyfty.rename(columns={"season_text": season,"style_text": style,'BUY_text':buy,"factoryname_text": "SPfactory"}, inplace=True)
#
#
#     df = pd.merge(df, df_buyfty, on=[season, style,buy,], how='left',)
#     df['SPfactory'].fillna('DEFAULT',inplace=True)
#     df['factoryname_text'] = df.apply(lambda s: s['SPfactory'] if s['SPfactory']!='DEFAULT' else s['factoryname_text'],axis=1)
#     df.drop('SPfactory', axis=1, inplace=True)
#     # df[df['SPfactory']!='DEFAULT']['factoryname_text']=df['SPfactory']
#     # writer = pd.ExcelWriter('d:\\1.xlsx', engine='openpyxl')
#     # df.to_excel(writer, sheet_name='PLAN', index=True)
#     # writer.close()
#     return df