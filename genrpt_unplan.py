from .myunit import *
import numpy as np



def flatten_columns(df):
    df.columns = [
        ''.join(col).strip().replace('sum', '')
        for col in df.columns.values
    ]
    return df





def formattitle(df):
    output = pd.DataFrame(
        columns={'上線日', '下線日', '班組', '款號', 'BUY', '客戶', '季別', '交期年月', '最新交期', '未排件数',
                 '目標數', '天數', '效率'})

    return df


# 未排數#
# def pygen_unplan(df_plan, df_po, df_stylefty, df_fcs, df_price,df_lt,df_Material_set):
def pygen_unplan(df_plan, df_po, df_fcs, df_price, df_lt, df_Material_set, df_erp_style_fty):
    print('pygen_unplan', )
    style_qs = Style_fty.objects.filter(season_text__used_bool=True).values('season_text',
                                                                            'style_text',
                                                                            'Similar_text',
                                                                            'series_text',)
    style_dict = {
        (row['season_text'], row['style_text']): (row['Similar_text'],row['series_text'], ) for row in style_qs}


    result = {}
    result['日目標記錄數'] = str(len(df_plan))
    result['訂單記錄數'] = str(len(df_po))
    # result['款式廠區記錄數'] = str(len(df_stylefty))
    result['FCS記錄數'] = str(len(df_fcs))
    print(result)
    # 如果選到的季節沒PO會出錯
    list_season = df_po['season_text'].unique()


    df_erppo = (
        dict_diangoChange(df_po, 'PO_erp', False)
        .rename(columns={
            'STYLE': '原款號',
            '工廠款號': '款號',
            '加裁數': '件數',
            '同款': '同款erp'
        })
    )


    df_erppo = df_erppo.loc[
        # df_erppo['季別'].isin(df_po['season_text'].unique())
        df_erppo['季別'].isin(list_season)
    ]

    # df_erppo = get_factory(
    #     df_erppo,
    #     '季別',
    #     '款號',
    #     'BUY',
    #     'Similar_text',
    #     'series_text'
    # ).rename(
    #     columns={'Similar_text': '同款'}
    # )

    style_keys = list(zip(df_erppo['季別'], df_erppo['款號']))
    style_info = [style_dict.get(key, (None, None)) for key in style_keys]
    df_erppo[['同款','series_text']] = pd.DataFrame(style_info,index=df_erppo.index, )

    df_Material_set.rename(
        columns={'mpo_text': 'MPO', 'FMaterial_date': '標准到廠期', 'AMaterial_date': '預計到廠期', },
        inplace=True)
    #實際單
    df_erppo = pd.merge(df_erppo, df_Material_set[['MPO', '標准到廠期']], on=['MPO'], how='left')
    df_erppo['預計到廠期'] = df_erppo['series_text']

    plan = dict_diangoChange(df_plan, 'Plan_erp', False)
    # 這裏要取工廠款號
    plan = plan.copy()
    plan.rename(columns={'STYLE': '原款號', '調控分廠': '工廠'}, inplace=True)
    # 12/31
    # plan['原款號'] = plan['原款號'].apply(lambda s: style2cstyle(s))

    plan['款號'] = plan['工廠款號']
    # 12/31
    # plan['款號'].fillna(plan['原款號'],inplace=True)
    # 沒有考慮工廠,當同一個MPO有兩個工廠時有問題，"調控分廠"
    # plan = pd.pivot_table(plan, index=['BUY', 'MPO', '色組', '款號', '工廠'], values=['目標數量'],
    #                       aggfunc=[np.sum], margins=True, fill_value=0)
    # 不要用PIVOT
    plan = (
        plan.groupby(
            ['BUY', 'MPO', '色組', '款號', '工廠'],
            as_index=False
        )['目標數量']
        .sum()
    )

    plan.reset_index(inplace=True)
    plan = flatten_columns(plan)
    # plan.columns = [''.join(col).strip().replace('sum', '') for col in plan.columns.values]

    print('plan:', len(plan))

    # print('AAAAAAAAAAAAAAAAAAAAAAA', plan[plan['BUY'] == '202410'])

    # ************************* PO 用排程与订单比较，找出未排数*****************************************************************
    df_erppo['上線日'] = ''
    df_erppo['下線日'] = ''
    df_erppo['班組'] = ''
    df_erppo = df_erppo[
        ['上線日', '下線日', '班組', '款號', '季別', 'BUY', '客戶', 'MPO', '色組', '國別', '交期年月', '最新交期',
         '件數', '標准到廠期', '預計到廠期', '調控分廠',
         '同款', 'series_text', '下單日']].copy()

    # 加入 FCS, 取同款和系列
    df_fcs.rename(columns={'STYLE': '款號','物料配套期':'標准到廠期'}, inplace=True)

    # df_fcs = get_factory(df_fcs, '季別', '款號', 'BUY', 'Similar_text',
    #                      'series_text')  # 用季別,STYLE,BUY 取得 SIMILAR_TEXT 實際單不要用取得的，只有fcs
    # df_fcs.rename(columns={'Similar_text': '同款'}, inplace=True)
    style_keys = list(zip(df_fcs['季別'], df_fcs['款號']))
    style_info = [style_dict.get(key, (None, None)) for key in style_keys]
    df_fcs[['同款','series_text']] = pd.DataFrame(style_info,index=df_fcs.index, )

    # 將FCS & 實際單合並,下單日和接單日
    po = pd.concat([df_erppo, df_fcs], axis=0, join='outer', ignore_index=True)


    po = safe_date(
        po,
        ['下單日', '最新交期','標准到廠期']
    )

    std_date = np.minimum(
        pd.to_datetime(po['下單日']) + pd.Timedelta(days=75),
        pd.to_datetime(po['最新交期']) - pd.Timedelta(days=35)
    )

    # 強制空白為NAN
    # df_erppo['標准到廠期'] = df_erppo['標准到廠期'].replace(r'^\s*$', np.nan, regex=True)
    # 如果沒有到廠期
    mask = po['標准到廠期'] < po['下單日'] + pd.Timedelta(days=30)
    po.loc[mask, '標准到廠期'] = std_date

    po['標准到廠期'] = po['標准到廠期'].fillna(std_date)
    # po['標准到廠期'] = (po['標准到廠期'].fillna(std_date))

    # 貨期前35天或下BUY後90天
    # po['標准到廠期'].fillna(min(po['接單日']+timedelta(70),po['最新交期']+timedelta(-35)),inplace=True)
    # po['標准到廠期'].fillna(pd.to_datetime(po['接單日']) +timedelta(70),inplace=True)
    # 銷樣沒有35天

    # po['標准到廠期'].fillna(
    #     np.minimum(pd.to_datetime(po['下單日']) + timedelta(90), pd.to_datetime(po['最新交期']) + timedelta(-35)),
    #     inplace=True)

    po['件數'] = po['件數'].fillna(0)

    # po.drop('factoryname_text', axis=1, inplace=True)
    po.rename(columns={"調控分廠": "工廠", }, inplace=True)

    # po['同款'].fillna(po['款號']+'#', inplace=True)
    # po["工廠"].fillna('TBA', inplace=True)

    po['MPO'].fillna((po['BUY'] + po['款號'])[0:20], inplace=True)

    # po['預計到廠期'].fillna(po['標准到廠期'],inplace=True)
    po['預計到廠期'] = po['series_text']

    # po = po.fillna('TBA')
    # 1. 先不要全域 fillna('TBA')，只針對「非日期」的文字欄位補 'TBA'
    text_cols = ['上線日', '下線日', '班組', '款號', '季別', 'BUY', '客戶', 'MPO', '色組', '國別', '交期年月',
         '調控分廠','預計到廠期',
         '同款', 'series_text']
    for col in text_cols:
        if col in po.columns:
            po[col] = po[col].fillna('TBA')

    po['MPO'] = po['MPO'].fillna((po['BUY'].astype(str) + po['款號'].astype(str)).str[0:20])
    po['件數'] = po['件數'].fillna(0)

    # print(po[['MPO','下單日']])
    # 2. 統一資料類型（轉換為 Timestamp）
    # for col in ['最新交期', '標准到廠期','下單日' ]:
    #     if col in po.columns:  # 檢查欄位是否存在於dataframe
    #         po[col] = pd.to_datetime(po[col], errors='coerce')  # 使用errors='coerce'在轉換失敗時回傳NaN

    # null_rows = po[po[['最新交期', '標准到廠期', '下單日']].isna().any(axis=1)]
    po = safe_date(
        po,
        ['最新交期', '標准到廠期', '下單日']
    )

    # 3. 處理 NaN 值 (可選)
    # po['上線日'] = po['上線日'].fillna(pd.Timestamp.max)
    # po['下線日'] = po['下線日'].fillna(pd.Timestamp.max)

    po.reset_index(inplace=True)
    index_columns = ['MPO', '色組', '上線日', '下線日', '班組', '款號', '交期年月', '最新交期', 'BUY', '客戶', '工廠',
                     '季別',
                     '同款', '標准到廠期', '預計到廠期', '下單日']

    # for col in index_columns:
    #     if pd.api.types.is_numeric_dtype(po[col]):  # 判斷是否為數值型
    #         po[col] = po[col].fillna(0)
    #     else:  # 否則視為字串型或其他類型
    #         po[col] = po[col].fillna('')
    # 同貨期合計件數,有可能數值都是NAN
    # print(po.isna().sum())
    # print(po.isin([np.inf, -np.inf]).sum())

    # po=po[0:2000]
    po = po[po['件數'] > 0]
    # poplan = pd.pivot_table(po, index=index_columns,
    #                         values=['件數'],
    #                         aggfunc=[np.sum], fill_value=0)

    poplan = (po.groupby(index_columns, as_index=False, dropna=False)['件數'].sum())
    print("原始總件數:", po['件數'].sum())
    print("Groupby後總件數:", poplan['件數'].sum())
    poplan.reset_index(inplace=True)
    # poplan.columns = [''.join(col).strip().replace('sum', '') for col in poplan.columns.values]
    poplan = flatten_columns(poplan)
    # 用排程与订单比较，找出未排数,只要是PKI 有的工廠，都要寫PKI
    poplan = pd.merge(poplan, plan, on=['BUY', 'MPO', '色組', '款號', '工廠'], how='left')  # 當MPO 有兩個廠時有問題
    # 用cumsum 來實現
    #  2025/1/21 這裏出現了問題
    poplan['未排件数'] = 0
    poplan['已排數量'] = 0
    poplan['訂單FOB'] = 0
    poplan['已排數量'] = 0

    poplan['目標數量'] = poplan['目標數量'].fillna(0)
    poplan['已排總數'] = poplan['目標數量']

    # poplan['件數累計'] = poplan.groupby(['BUY', 'MPO', '色組', '款號', '工廠'])['件數'].transform('cumsum')  # 訂單數
    # poplan['餘數累計'] = poplan.apply(lambda s: max(s['已排總數'] - (s['件數累計'] - s['件數']), 0), axis=1)
    # poplan['已排數量'] = poplan.apply(lambda s: min(s['餘數累計'], s['件數']), axis=1)
    # poplan['未排件数'] = poplan['件數'] - poplan['已排數量']

    grp = ['BUY', 'MPO', '色組', '款號', '工廠']
    # 1. 累計件數（直接用 Pandas 向量化運算，無須 apply）
    poplan['件數累計'] = poplan.groupby(grp)['件數'].cumsum()
    # 2. 計算前一筆的累計件數
    prev_qty = poplan['件數累計'] - poplan['件數']
    # 3. 向量化計算餘數累計與已排數量（效能比 apply 快 30~50 倍）
    poplan['餘數累計'] = np.maximum(poplan['已排總數'].fillna(0) - prev_qty, 0)
    poplan['已排數量'] = np.minimum(poplan['餘數累計'], poplan['件數'])
    # 4. 修正最後一行：加上 poplan['件數']
    poplan['未排件数'] = poplan['件數'] - poplan['已排數量']

    poplan = poplan.fillna('TBA')


    df_price.rename(columns={'season_text_id': '季別', 'style_text': '款號', 'fob_float': 'FOBUNIT'}, inplace=True)
    df_price['季別'] = df_price['季別'].astype('str')  # 當空記錄時，必須強制

    poplan = pd.merge(poplan, df_price[['季別', '款號', 'FOBUNIT']], on=['季別', '款號'], how='left')
    # print(df_price['FOBUNIT'])
    # 加上加工方式
    df_erp_style_fty.rename(columns={'season_text': '季別', 'ftystyle_text': '款號'}, inplace=True)

    # df_erp_style_fty.info()

    #再合并實際單
    poplan = pd.merge(poplan, df_erp_style_fty, on=['季別', '款號', ], how='left')  # 當MPO 有兩個廠時有問題

    poplan['proctype_text'] = poplan['proctype_text'].fillna(0)
    # 未排FOB 改為加工
    poplan['未排FOB'] = poplan['FOBUNIT'] * poplan['未排件数']
    # poplan['未排FOB']=poplan['proctype_text']
    poplan['訂單FOB'] = poplan['FOBUNIT'] * poplan['件數']

    pottl = pd.pivot_table(poplan, index=['BUY'], columns=['季別'], values=['件數', '訂單FOB'], aggfunc=[np.sum],
                           margins=True, fill_value=0)

    poplan = poplan[poplan['未排件数'] > 0]
    # 這裏的標准到廠期，和未排FOB 已經不是原來的用意了
    # 根據欄位類型填充 NaN
    # poplan.columns = [''.join(col).strip().replace('sum', '') for col in poplan.columns.values]
    index_columns = ['款號', 'BUY', '客戶', 'MPO', '交期年月', '最新交期', '工廠', '季別', '同款', '標准到廠期',
                     '預計到廠期', '未排FOB', 'FOBUNIT',
                     '下單日']

    for col in index_columns:
        if pd.api.types.is_numeric_dtype(poplan[col]):  # 判斷是否為數值型
            poplan[col] = poplan[col].fillna(0)
        else:  # 否則視為字串型或其他類型
            poplan[col] = poplan[col].fillna('')

    # poplan = pd.pivot_table(poplan, index=index_columns,
    #                         values=['未排件数', '件數', '已排數量', '訂單FOB', ], aggfunc=[np.sum], fill_value=0)
    poplan = (
        poplan.groupby(
            index_columns,
            as_index=False
        )[
            [
                '未排件数',
                '件數',
                '已排數量',
                '訂單FOB'
            ]
        ]
        .sum()
    )
    poplan.reset_index(inplace=True)
    # poplan.columns = [''.join(col).strip().replace('sum', '') for col in poplan.columns.values]
    poplan = flatten_columns(poplan)
    poplan['天數'] = ''
    poplan['效率'] = FAC_EIFFIC
    poplan['目標數'] = 1000
    poplan['上線日'] = ''
    poplan['下線日'] = ''
    poplan['班組'] = ''

    poplan = formatdate(poplan)
    poplan.sort_values(by=['同款', '最新交期', '款號', 'BUY', 'MPO', '季別'], inplace=True)
    poplan = poplan[
        ['上線日', '下線日', '班組', '款號', 'BUY', '客戶', '季別', '交期年月', '最新交期', '未排件数', '目標數',
         '天數', '效率', '件數', '已排數量',
         '工廠', 'MPO', '同款', '標准到廠期', '預計到廠期', '未排FOB', '訂單FOB', 'FOBUNIT', '下單日']]
    print(f'結果數量：{len(poplan)}')
    print(f'BUY：{poplan['BUY'].unique().tolist()}')
    return pottl, poplan
