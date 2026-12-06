import pandas as pd
import numpy as np
import datetime
import sys, os, shutil, math
import calendar

#task.sort(key=lamba x:x['end'])

def dygen_planfilldown(PLAN,DF_MACHINE,fobqty):

    # path = os.getcwd()
    # PLAN = pd.read_excel(path + '\\data\\FILLDOWN.xlsx', sheet_name='PLAN', header=0, skiprows=0, index_col=None,
    #                      na_values=[0], converters={'ITEM': str})  # 一定要存在
    # PLAN['START'] = pd.to_datetime(PLAN['START'])



    # DF_MACHINE = pd.read_excel(path + '\\data\\FILLDOWN.xlsx', sheet_name='MACHINE', header=0, skiprows=0, index_col=None,
    #                            na_values=[0], converters={'MACHINE': int,'PORT':int})  # 一定要存在

    dtypes = np.dtype([
        ('DATE', np.datetime64),
        ('MACHINE', int),
        ('PORT', int),
    ])
    data = np.empty(0, dtype=dtypes)
    MACHINE_PLAN = pd.DataFrame(data)

    CURR_DATE = datetime.date(2099, 12, 31)
    ORG_DATE=CURR_DATE
    if fobqty=='GROUP':
        PLAN.sort_values(by=['START', 'GROUP', ], inplace=True, ascending=True)
    else:
        PLAN.sort_values(by=['START', 'ITEM','GROUP' ], inplace=True, ascending=True)

    SPITEM = PLAN.groupby('ITEM')['GROUP'].count().to_frame().reset_index()
    SPITEM_LIST = SPITEM[SPITEM['GROUP'] == 1]['ITEM'].to_list()
    SINGLEPORT = DF_MACHINE.groupby('MACHINE')['PORT'].count().to_frame().reset_index()
    SINGLEPORT_LIST = SINGLEPORT[SINGLEPORT['PORT'] == 1]['MACHINE'].to_list()



    def setplan(id, date, machine, port, group, item, info,MACHINE_PLAN):
        #global MACHINE_PLAN, PLAN
        # PLAN.at[id, 'MACHINE'] = machine
        # PLAN.at[id, 'PORT'] = port
        # 當使用兩機時，因只有一個，也只有一筆記錄，記錄一個端口而已，可以采購MERGE 來解決這個問題
        MACHINE_PLAN.loc[(MACHINE_PLAN['DATE'] == date) & (MACHINE_PLAN['PORT'] == port), 'GROUP'] = group
        MACHINE_PLAN.loc[(MACHINE_PLAN['DATE'] == date) & (MACHINE_PLAN['MACHINE'] == machine), 'ITEM'] = item
        MACHINE_PLAN.loc[(MACHINE_PLAN['DATE'] == date) & (MACHINE_PLAN['PORT'] == port), 'USED'] = 1
        return MACHINE_PLAN
    # 初始化機器的ITEM
    def initnewdate(newdate, olddate,MACHINE_PLAN):
        #global MACHINE_PLAN
        # 第一筆
        if olddate == pd.to_datetime(ORG_DATE):
            MACHINE_PLAN.drop(MACHINE_PLAN.index, inplace=True)
            for id, row in DF_MACHINE.iterrows():
                MACHINE_PLAN = pd.concat([MACHINE_PLAN, pd.DataFrame([{'DATE': newdate, 'MACHINE': row['MACHINE'], 'PORT': row['PORT'],'ITEM':'KHONG','GROUP':'KHONG','USED':0},])], ignore_index=True)
                # MACHINE_PLAN = MACHINE_PLAN.append({'DATE': newdate, 'MACHINE': row['MACHINE'], 'PORT': row['PORT'],'ITEM':'KHONG','GROUP':'KHONG','USED':0},
                #                                    ignore_index=True)
                # MACHINE_PLAN.loc[:,'ITEM'] = 'KHONG'
                # MACHINE_PLAN.loc[:,'GROUP'] = 'KHONG'
                # MACHINE_PLAN.loc[:,'USED'] = 0
        else:
            # COPY 前一天
            MACHINE_PLAN.loc[(MACHINE_PLAN['USED'] == 0) & (MACHINE_PLAN['DATE'] == olddate),'ITEM'] = 'KHONG'  # 前一天
            MACHINE_PLAN.loc[(MACHINE_PLAN['USED'] == 0) & (MACHINE_PLAN['DATE'] == olddate),'GROUP'] = 'KHONG'  # 前一天
            NEWPLAN = MACHINE_PLAN[MACHINE_PLAN['DATE'] == olddate].copy()  # 沒有的要補充
            NEWPLAN.loc[:,'USED'] = 0
            NEWPLAN.loc[:,'DATE'] = newdate
            MACHINE_PLAN = pd.concat([MACHINE_PLAN, NEWPLAN])
        return MACHINE_PLAN

    def APS_round1(MACHINE_PLAN,myplan):
        for id, row in myplan.iterrows():
            for i in range(0, row['QTY']):
                # 找同item的機
                DF_DATE = MACHINE_PLAN[(MACHINE_PLAN['USED'] == 0) & (MACHINE_PLAN['DATE'] == row['START'])]  # 同一天
                DF_ITEM = DF_DATE[DF_DATE['ITEM'] == row['ITEM']]  # 同item
                DF_ITEMGROUP = DF_ITEM[DF_ITEM['GROUP'] == row['GROUP']]  # 同組即使是不同ITEM

            if len(DF_ITEMGROUP) > 0:
                MYMACHINE = DF_ITEMGROUP['MACHINE'].iloc[0].astype(int)
                MYPORT = DF_ITEMGROUP['PORT'].iloc[0].astype(int)
                info = '有同ITEM 同班'
                MACHINE_PLAN= setplan(id, CURR_DATE, MYMACHINE, MYPORT, row['GROUP'], row['ITEM'], info,MACHINE_PLAN)
                myplan.drop(id, inplace=True)
        return MACHINE_PLAN,myplan

    def APS_round2(MACHINE_PLAN,myplan):
        for id, row in myplan.iterrows():
            # 按QTY 確認需要幾個口
            for i in range(0, row['QTY']):
                # 找同item的機
                DF_DATE = MACHINE_PLAN[(MACHINE_PLAN['USED'] == 0) & (MACHINE_PLAN['DATE'] == row['START'])]  # 同一天
                DF_ITEM = DF_DATE[DF_DATE['ITEM'] == row['ITEM']]  # 同item
                DF_KCITEM = MACHINE_PLAN[
                    (MACHINE_PLAN['DATE'] == row['START']) & (MACHINE_PLAN['ITEM'] == 'KHONG')]  # 不同ITEM
                DF_ITEMGROUP = DF_ITEM[DF_ITEM['GROUP'] == row['GROUP']]  # 同組即使是不同ITEM

                if len(DF_DATE) == 0:  # 沒有口
                    print('沒有口', CURR_DATE, row['ITEM', 'GROUP'], )
                    MACHINE_PLAN = pd.concat([MACHINE_PLAN, pd.DataFrame([{'DATE': row['START'], 'MACHINE': 999, 'PORT': 999, 'ITEM': row['ITEM'], 'GROUP': row['GROUP'],
                         'USED': 1}, ])],
                                             ignore_index=True)

                    # MACHINE_PLAN = MACHINE_PLAN.append(
                    #     {'DATE': row['START'], 'MACHINE': 999, 'PORT': 999, 'ITEM': row['ITEM'], 'GROUP': row['GROUP'],
                    #      'USED': 1},
                    #     ignore_index=True)
                    # PLAN.at[id, 'MACHINE'] = 0
                else:
                    if len(DF_ITEM) == 0:  # 沒有同ITEM
                        # 是不是特殊的ITEM,特殊的ITEM 優先安排在單口,以下

                        if (row['ITEM'] in SPITEM_LIST):
                            specialitem = True
                            SPM = MACHINE_PLAN[(MACHINE_PLAN['DATE'] == row['START']) & (MACHINE_PLAN['MACHINE'].isin(SINGLEPORT_LIST)) & (MACHINE_PLAN['ITEM'] == 'KHONG')] # 不同ITEM
                        else:
                            specialitem = False
                            SPM = pd.DataFrame()

                        if SPM.size > 0:
                            MYMACHINE = SPM['MACHINE'].iloc[0].astype(int)
                            MYPORT = SPM['PORT'].iloc[0].astype(int)
                            info = '沒有同ITEM且是特殊ITEM有機'
                            MACHINE_PLAN= setplan(id, CURR_DATE, MYMACHINE, MYPORT, row['GROUP'], row['ITEM'], info,MACHINE_PLAN)
                        elif specialitem:
                            MYMACHINE = DF_KCITEM['MACHINE'].iloc[-1].astype(int)
                            MYPORT = DF_KCITEM['PORT'].iloc[-1].astype(int)
                            info = '沒有同ITEM且是特殊ITEM沒機'
                            MACHINE_PLAN= setplan(id, CURR_DATE, MYMACHINE, MYPORT, row['GROUP'], row['ITEM'], info,MACHINE_PLAN)
                        else:
                            MYMACHINE = DF_KCITEM['MACHINE'].iloc[0].astype(int)
                            MYPORT = DF_KCITEM['PORT'].iloc[0].astype(int)
                            info = '沒有同ITEM'
                            MACHINE_PLAN= setplan(id, CURR_DATE, MYMACHINE, MYPORT, row['GROUP'], row['ITEM'], info,MACHINE_PLAN)
                    # 同ITEM
                    else:
                        # 沒有同班,同班的情況由ROUND2 處理
                        if len(DF_ITEMGROUP) == 0:
                            MYMACHINE = DF_ITEM['MACHINE'].iloc[0].astype(int)
                            MYPORT = DF_ITEM['PORT'].iloc[0].astype(int)
                            info = '沒有同班'
                            MACHINE_PLAN= setplan(id, CURR_DATE, MYMACHINE, MYPORT, row['GROUP'], row['ITEM'], info,MACHINE_PLAN)
        return MACHINE_PLAN
# 修改成按天來處理，這樣可以做二次LOOP,不更新PLAN, 所以不用UPDATE
#     單組單ITEM
#     df = PLAN.groupby('ITEM')['GROUP'].count().to_frame().reset_index()
#     df = df[df['GROUP'] == 1]
    # 單口
    # df = DF_MACHINE.groupby('MACHINE')['PORT'].count().to_frame().reset_index()
    # df = df[df['PORT'] == 1]

    DATE_LIST = PLAN['START'].unique()

    for DATE in DATE_LIST:
        DATE_PLAN = PLAN[(PLAN['START'] == DATE)]

        if CURR_DATE != DATE:
            MACHINE_PLAN = initnewdate(DATE, CURR_DATE,MACHINE_PLAN)
            CURR_DATE = pd.to_datetime(DATE)

        MACHINE_PLAN,DATE_PLAN = APS_round1(MACHINE_PLAN,DATE_PLAN)  # 同ITEM沒有同班的先跳過
        if len(DATE_PLAN) >0:
            MACHINE_PLAN = APS_round2(MACHINE_PLAN,DATE_PLAN)


    # for id, row in PLAN.iterrows():
    #     if CURR_DATE != row['START']:
    #         print(CURR_DATE)
    #         MACHINE_PLAN = initnewdate(row['START'], CURR_DATE,MACHINE_PLAN)
    #         CURR_DATE = pd.to_datetime(row['START'])
    #     # 按QTY 確認需要幾個口
    #     for i in range(0, row['QTY']):
    #         # 找同item的機
    #         DF_DATE = MACHINE_PLAN[(MACHINE_PLAN['USED'] == 0) & (MACHINE_PLAN['DATE'] == row['START'])]  #同一天
    #         DF_ITEM = DF_DATE[DF_DATE['ITEM'] == row['ITEM']] #同item
    #         DF_KCITEM = MACHINE_PLAN[(MACHINE_PLAN['DATE'] == row['START']) & (MACHINE_PLAN['ITEM'] == 'KHONG')]  #不同ITEM
    #         DF_ITEMGROUP = DF_ITEM[DF_ITEM['GROUP'] == row['GROUP']] # 同組即使是不同ITEM
    #
    #         if len(DF_DATE) == 0:  # 沒有口
    #             #print('沒有口', CURR_DATE, row['ITEM', 'GROUP'],)
    #             #PLAN.at[id, 'MACHINE'] = 0
    #             MACHINE_PLAN= MACHINE_PLAN.append({'DATE': row['START'], 'MACHINE': 999, 'PORT': 999,'ITEM':row['ITEM'],'GROUP':row['GROUP'],'USED':1},
    #                                                ignore_index=True)
    #         else:
    #             if len(DF_ITEM) == 0:  # 沒有同ITEM
    #                 MYMACHINE = DF_KCITEM['MACHINE'].iloc[0].astype(int)
    #                 MYPORT = DF_KCITEM['PORT'].iloc[0].astype(int)
    #                 info = '沒有同ITEM'
    #                 MACHINE_PLAN = setplan(id, CURR_DATE, MYMACHINE, MYPORT, row['GROUP'], row['ITEM'],info,MACHINE_PLAN)
    #             #同ITEM
    #             else:
    #                 # 沒有同班,    #先往下走
    #                 if len(DF_ITEMGROUP)==0:
    #                     MYMACHINE = DF_ITEM['MACHINE'].iloc[0].astype(int)
    #                     MYPORT = DF_ITEM['PORT'].iloc[0].astype(int)
    #                     info='沒有同班'
    #                     MACHINE_PLAN = setplan(id, CURR_DATE, MYMACHINE, MYPORT, row['GROUP'], row['ITEM'],info,MACHINE_PLAN)
    #                 # 有同ITEM 同 班
    #                 else:
    #                     MYMACHINE = DF_ITEMGROUP['MACHINE'].iloc[0].astype(int)
    #                     MYPORT = DF_ITEMGROUP['PORT'].iloc[0].astype(int)
    #                     info='有同ITEM 同班'
    #                     MACHINE_PLAN = setplan(id, CURR_DATE, MYMACHINE, MYPORT, row['GROUP'], row['ITEM'],info,MACHINE_PLAN)
    # #PLAN = pd.merge(PLAN, MACHINE_PLAN, left_on=['START','GROUP'], right_on=['DATE','GROUP'], how='left')


    return MACHINE_PLAN[MACHINE_PLAN['USED']==1]
