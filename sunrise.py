import pymssql, json
import pandas as pd
import numpy as np
# from datetime import timedelta
import datetime, time  # 这个顺序很重要
# from dateutil import rrule
# from .myunit import *
# from .models.models_base import *
from .models.models_pki01 import *
from .data_import import *
from django.db import connection
import pyodbc

def gensunrise(constr, fac):
    print('constr')
    # start_date = datetime.strptime("2022-05-27 07:30:00", "%Y-%m-%d %H:%M:%S")
    start_date = datetime.strptime(datetime.today().strftime("%Y-%m-%d") + " 07:25:00",
                                   "%Y-%m-%d %H:%M:%S")
    end_date = datetime.today()
    gap = gap_time(start_date, end_date, begin=7.5, rest=11.5, restend=12.5, end=18.0)  # 今天到现在的分钟
    # 以下當休假時會取不到數據
    workhour = pd.DataFrame.from_records(DialyFob.objects.workhours_lastdays(-16))  # 8 or 9.5
    # print(workhour.head(10),'=============================================')
    workhour['dayhour_float'] = workhour['dayhour_float'].apply(lambda s: 8 if s < 8.5 else 9.5)
    workhour['prod_date'] = pd.to_datetime(workhour['prod_date'])  # 转换成DATETIME 格式

    # conn = pymssql.connect(host="172.22.83.251",user="sa",
    #                        password="pki.123",database="SUNRISE10_CDB",
    #                       charset="utf8")
    # conn = pymssql.connect(host="172.22.83.248",user="sa",
    #                        password="prokingtex.123",database="SUNRISE10_CDB",
    #                       charset="utf8")
    constr = constr.split(',')
    print(constr)
    # conn = pymssql.connect(tds_version='7.0', host=constr[0], user=constr[1], password=constr[2], database=constr[3],
    #                        charset=constr[4])
    conn = pyodbc.connect(
        f"DRIVER={{ODBC Driver 18 for SQL Server}};"
        f"SERVER={constr[0]};"
        f"DATABASE={constr[3]};"
        f"UID={constr[1]};"
        f"PWD={constr[2]};"
        "TrustServerCertificate=yes;"
        "Encrypt=no;"
    )

    # sql = "select * from vm_rp_New_DAY_SubOutput"

    sql = "select * from vm_rp_New_WorkLineCompareOut WHERE dDate >= getdate()-10"
    df = pd.read_sql(sql, conn)  # 當天的產量

    sql = "select a.WorkLine,a.StationID,a.qty,isnull(b.InStationQty,0) as InStationQty from (select WorkLine,StationID,count (distinct BarGuid)  as qty from tWorkHis a with(nolock) where dDate= cast(GETDATE() as date) and InsOrder=1 and IsMerge=0 group by WorkLine,StationID) a left join (select  c.WorkLine,b.StationID,COUNT(1) as InStationQty from tRackInf a  with(nolock) inner join tStation b  with(nolock) on a.Station_guid=b.guid inner join tLine c  with(nolock) on b.Line_guid=c.guid where a.InStation=1 and a.Station_guid is not null and (b.SeqKind=0 or b.SeqKind=2) group by c.WorkLine,b.StationID) b on a.StationID=b.StationID and a.WorkLine=b.WorkLine"

    df_rack = pd.read_sql(sql, conn)  # WORK LINE, STATIONID,qty, Instationqty

    df_rack1 = df_rack[df_rack['StationID'] == 1][['WorkLine', 'qty']]  # 配套
    df_rack1.rename(columns={"qty": "配套"}, inplace=True)  # 只有配套可以用QTY 當產量，其它不行，因為是按工序算的
    df_rackQC = df_rack[df_rack['StationID'] == 9][['WorkLine', 'InStationQty']]  # QC衣架
    df_rackQC.rename(columns={"InStationQty": "QC"}, inplace=True)

    df_wip = df_rack.groupby(['WorkLine'])['InStationQty'].sum().reset_index()
    df_wip.rename(columns={"InStationQty": "WIP"}, inplace=True)
    df_wip2 = df_rack[df_rack['StationID'] == 2].groupby(['WorkLine'])['InStationQty'].sum().reset_index()
    df_wip2.rename(columns={"InStationQty": "W2"}, inplace=True)

    # df_rackTOP = df_rack[df_rack['InStationQty'] > 22].sort('InStationQty',ascending=False).groupby('WorkLine',as_index=False).first()
    # df_top=df_rack.iloc[df_rack.groupby(['WorkLine']).apply(lambda x:x['InStationQty'].idxmax())]
    # df_top.rename(columns={"InStationQty":"最多"}, inplace=True)
    # print(df_top.head())
    # df_min= df_rack[df_rack['StationID']>1]
    # df_bottom=df_min.iloc[df_min.groupby(['WorkLine']).apply(lambda x:x['InStationQty'].idxmin())]
    # df_bottom.rename(columns={"InStationQty":"最少"}, inplace=True)
    # print(df_bottom.head(18))
    df_rack.sort_values(['WorkLine', 'InStationQty'], ascending=[1, 0], inplace=True)

    df_high = df_rack[(df_rack['StationID'] > 2) & (df_rack['StationID'] < 19) & (df_rack['StationID'] != 9)].groupby(
        ['WorkLine']).head(1)
    df_high['H'] = df_high['StationID'].map(lambda x: '[' + str(x) + '] ') + df_high['InStationQty'].map(
        lambda x: str(x) + '*' if x > 14 else str(x))
    df_rack.sort_values(['WorkLine', 'InStationQty'], ascending=[1, 1], inplace=True)
    df_low = df_rack[(df_rack['StationID'] > 2) & (df_rack['StationID'] < 19) & (df_rack['StationID'] != 9)].groupby(
        ['WorkLine']).head(1)
    df_low['L'] = df_low['StationID'].map(lambda x: '[' + str(x) + '] ') + df_low['InStationQty'].map(
        lambda x: str(x) + '#' if x < 3 else str(x))

    # 這裏要限制廠加盟
    dfgroup = pd.DataFrame.from_records(Group.objects.filter(dept_text=fac).values("sunriseline_text", "name"))
    df = pd.merge(df, df_rack1, on="WorkLine", how="left", )
    df = pd.merge(df, df_rackQC, on="WorkLine", how="left", )
    df = pd.merge(df, df_wip, on="WorkLine", how="left", )
    df = pd.merge(df, df_wip2, on="WorkLine", how="left", )
    df = pd.merge(df, df_high, on="WorkLine", how="left", )
    df = pd.merge(df, df_low, on="WorkLine", how="left", )

    df = pd.merge(df, dfgroup, left_on="WorkLine", right_on="sunriseline_text", how="left", )
    df = pd.merge(df, workhour, left_on=["dDate", "WorkLine"], right_on=["prod_date", "group_text"], how="left", )

    df['dayhour_float'].fillna(8, inplace=True)  # defalut 8 hours
    # df["workhours"]=df["dDate"].apply(lambda s:8 if s.weekday()==7 else 9.5)   # 按周六没加班计算，要改成按日结3的工时来算, 這樣寫太死
    df["workhours"] = df['dayhour_float']

    df["workhours"] = df.apply(
        lambda s: gap if s["dDate"] == pd.Timestamp(datetime.today().date()) else s["workhours"], axis=1)
    # df["name"]=df.apply(lambda s:s["name"]+"("+s["WorkLine"][1:]+")",axis=1)
    df["Qty/H"] = round(df["OutputQty"] / df["workhours"], 1)

    df["dDate"] = df["dDate"].apply(lambda s: "{:%y%m%d}".format(s))
    # df = pd.pivot_table(df, index=["WorkLine"], columns=["dDate"], values=["OutputQty",], aggfunc="sum",
    #                        fill_value=0, margins=False,                       margins_name="匯總")
    df = df.fillna('')

    df["OutputQty"] = pd.to_numeric(df["OutputQty"], errors="coerce")
    df["Qty/H"] = pd.to_numeric(df["Qty/H"], errors="coerce")
    df = np.round(
        pd.pivot_table(
            df,
            index=["name", "WorkLine", "配套", "W2", "WIP", "QC", "H", "L"],
            columns=["dDate"],
            values=["OutputQty", "Qty/H"],
            aggfunc={
                "OutputQty": "sum",
                "Qty/H": "mean",
            },
            fill_value=0,
            margins=True,
            margins_name="TTL",
        ),
        1
    )
    # df = np.round(pd.pivot_table(df, index=["name", "WorkLine", "配套", "W2", "WIP", "QC", "H", "L"], columns=["dDate"],
    #                              values=["OutputQty", "Qty/H", ],
    #                              aggfunc={"OutputQty": "sum", "Qty/H": "mean", }, fill_value=0, margins=True,
    #                              margins_name="TTL"), 1)

    df = df.stack(level=-2)  # trans fob amt
    df = df.stack(level=-1)  # trans po qty
    df = df.unstack(level=-1).fillna(0).reset_index()  # unstack crd mon
    # df.info()
    df.rename(columns={"level_8": "項目", "name": "班", }, inplace=True)
    df = df.drop(columns=['TTL'])
    cols = ['配套', 'W2', 'QC', 'WIP']

    for col in cols:
        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

    df.loc[df["項目"] == 'Qty/H', cols] = 0
    df.loc[df["項目"] == 'Qty/H', ['班', 'WorkLine', 'H', 'L']] = ''

    conn.close()
    return df, df_rack


def gensunriseTTL(constr, fac):
    print('constr')
    # start_date = datetime.strptime("2022-05-27 07:30:00", "%Y-%m-%d %H:%M:%S")
    start_date = datetime.strptime(datetime.today().strftime("%Y-%m-%d") + " 07:25:00",
                                   "%Y-%m-%d %H:%M:%S")
    end_date = datetime.today()
    gap = gap_time(start_date, end_date, begin=7.5, rest=11.5, restend=12.5, end=18.0)  # 今天到现在的分钟
    # 以下當休假時會取不到數據
    workhour = pd.DataFrame.from_records(DialyFob.objects.workhours_lastdays(-16))  # 8 or 9.5
    # print(workhour.head(10))
    workhour['dayhour_float'] = workhour['dayhour_float'].apply(lambda s: 8 if s < 8.5 else 9.5)
    workhour['prod_date'] = pd.to_datetime(workhour['prod_date'])  # 转换成DATETIME 格式

    # conn = pymssql.connect(host="172.22.83.251",user="sa",
    #                        password="pki.123",database="SUNRISE10_CDB",
    #                       charset="utf8")
    # conn = pymssql.connect(host="172.22.83.248",user="sa",
    #                        password="prokingtex.123",database="SUNRISE10_CDB",
    #                       charset="utf8")
    constr = constr.split(',')

    conn = pymssql.connect(host=constr[0], user=constr[1], password=constr[2], database=constr[3], charset=constr[4])

    # sql = "select * from vm_rp_New_DAY_SubOutput"

    sql = "select * from vm_rp_New_WorkLineCompareOut WHERE (dDate >= getdate()-2) AND (dDate < getdate()-1) "  # 不含括今天
    df = pd.read_sql(sql, conn)  # 當天的產量

    sql = "select a.WorkLine,a.StationID,a.qty,isnull(b.InStationQty,0) as InStationQty from (select WorkLine,StationID,count (distinct BarGuid)  as qty from tWorkHis a with(nolock) where dDate= cast(GETDATE() as date) and InsOrder=1 and IsMerge=0 group by WorkLine,StationID) a left join (select  c.WorkLine,b.StationID,COUNT(1) as InStationQty from tRackInf a  with(nolock) inner join tStation b  with(nolock) on a.Station_guid=b.guid inner join tLine c  with(nolock) on b.Line_guid=c.guid where a.InStation=1 and a.Station_guid is not null and (b.SeqKind=0 or b.SeqKind=2) group by c.WorkLine,b.StationID) b on a.StationID=b.StationID and a.WorkLine=b.WorkLine"

    df_rack = pd.read_sql(sql, conn)  # WORK LINE, STATIONID,qty, Instationqty

    df_rack1 = df_rack[df_rack['StationID'] == 1][['WorkLine', 'qty']]  # 配套
    df_rack1.rename(columns={"qty": "W1"}, inplace=True)  # 只有配套可以用QTY 當產量，其它不行，因為是按工序算的
    df_rackQC = df_rack[df_rack['StationID'] == 9][['WorkLine', 'InStationQty']]  # QC衣架
    df_rackQC.rename(columns={"InStationQty": "QC"}, inplace=True)

    df_wip = df_rack.groupby(['WorkLine'])['InStationQty'].sum().reset_index()
    df_wip.rename(columns={"InStationQty": "WIP"}, inplace=True)
    df_wip2 = df_rack[df_rack['StationID'] == 2].groupby(['WorkLine'])['InStationQty'].sum().reset_index()
    df_wip2.rename(columns={"InStationQty": "W2"}, inplace=True)

    df_rack.sort_values(['WorkLine', 'InStationQty'], ascending=[1, 0], inplace=True)

    df_high = df_rack[(df_rack['StationID'] > 2) & (df_rack['StationID'] < 19) & (df_rack['StationID'] != 9)].groupby(
        ['WorkLine']).head(1)
    df_high['H'] = df_high['StationID'].map(lambda x: '[' + str(x) + '] ') + df_high['InStationQty'].map(
        lambda x: str(x) + '*' if x > 14 else str(x))
    df_rack.sort_values(['WorkLine', 'InStationQty'], ascending=[1, 1], inplace=True)
    df_low = df_rack[(df_rack['StationID'] > 2) & (df_rack['StationID'] < 19) & (df_rack['StationID'] != 9)].groupby(
        ['WorkLine']).head(1)
    df_low['L'] = df_low['StationID'].map(lambda x: '[' + str(x) + '] ') + df_low['InStationQty'].map(
        lambda x: str(x) + '#' if x < 3 else str(x))

    # 這裏要限制廠加盟
    dfgroup = pd.DataFrame.from_records(Group.objects.filter(dept_text=fac).values("sunriseline_text", "name"))
    df = pd.merge(df, df_rack1, on="WorkLine", how="left", )
    df = pd.merge(df, df_rackQC, on="WorkLine", how="left", )
    df = pd.merge(df, df_wip, on="WorkLine", how="left", )
    df = pd.merge(df, df_wip2, on="WorkLine", how="left", )
    df = pd.merge(df, df_high, on="WorkLine", how="left", )
    df = pd.merge(df, df_low, on="WorkLine", how="left", )

    df = pd.merge(df, dfgroup, left_on="WorkLine", right_on="sunriseline_text", how="left", )
    df = pd.merge(df, workhour, left_on=["dDate", "WorkLine"], right_on=["prod_date", "group_text"], how="left", )

    df['dayhour_float'].fillna(8, inplace=True)  # defalut 8 hours
    # df["workhours"]=df["dDate"].apply(lambda s:8 if s.weekday()==7 else 9.5)   # 按周六没加班计算，要改成按日结3的工时来算, 這樣寫太死
    df["workhours"] = df['dayhour_float']

    df["workhours"] = df.apply(
        lambda s: gap if s["dDate"] == pd.Timestamp(datetime.today().date()) else s["workhours"], axis=1)
    # df["name"]=df.apply(lambda s:s["name"]+"("+s["WorkLine"][1:]+")",axis=1)
    df["Qty/H"] = round(df["OutputQty"] / df["workhours"], 1)

    df["dDate"] = df["dDate"].apply(lambda s: "{:%y%m%d}".format(s))
    # df = pd.pivot_table(df, index=["WorkLine"], columns=["dDate"], values=["OutputQty",], aggfunc="sum",
    #                        fill_value=0, margins=False,                       margins_name="匯總")
    df = df.fillna('')
    df['dDate'] = 'QTY'
    # df = np.round(pd.pivot_table(df, index=["name", "WorkLine","W1","W2","WIP","QC","H","L","Qty/H"], columns=["dDate"], values=["OutputQty",  ],
    #                     aggfunc={"OutputQty": "sum", }, fill_value=0, margins=False, margins_name="TTL"),1)

    # 一步一步來
    df = np.round(pd.pivot_table(df, index=["name", "WorkLine", "W1", "W2", "WIP", "Qty/H"], columns=["dDate"],
                                 values=["OutputQty", ],
                                 aggfunc={"OutputQty": "sum", }, fill_value=0, margins=False, margins_name="TTL"), 1)

    df.reset_index(drop=False, inplace=True)
    df.columns = [
        ' '.join(col).replace('OutputQty', '').strip() for col in df.columns.values]

    df.reset_index()

    # df = df.stack(level=-2)  # trans fob amt
    # df = df.stack(level=-1)  # trans po qty
    # df = df.unstack(level=-1).fillna(0).reset_index()  # unstack crd mon
    # # df.info()
    # df.rename(columns={"level_8": "項目", "name": "班",}, inplace=True)
    # df = df.drop(columns=['TTL'])
    # df.loc[df["項目"]=='Qty/H', ['配套','W2','QC','WIP']] = 0
    # df.loc[df["項目"]=='Qty/H', ['班','WorkLine','H','L']] = ''

    conn.close()
    return df, df_rack


def gensunrisehourold(constr, fac='C'):
    # print('constr')
    # workhour = pd.DataFrame.from_records(DialyFob.objects.workhours_lastdays(-16))  # 8 or 9.5
    # workhour['dayhour_float'] = workhour['dayhour_float'].apply(lambda s: 8 if s < 8.5 else 9.5)
    # workhour['prod_date'] = pd.to_datetime(workhour['prod_date'])  # 转换成DATETIME 格式
    constr = constr.split(',')
    conn = pymssql.connect(tds_version='7.0', host=constr[0], user=constr[1], password=constr[2], database=constr[3],
                           charset=constr[4])

    # 选择多少天
    # sql = "select * from vm_rp_New_WorkLineCompareOut WHERE dDate >= getdate()-10"
    # df = pd.read_sql(sql, conn)  # 當天的產量
    sql = "select a.WorkLine,a.StationID,a.qty,isnull(b.InStationQty,0) as InStationQty from (select WorkLine,StationID,count (distinct BarGuid)  as qty from tWorkHis a with(nolock) where dDate= cast(GETDATE() as date) and InsOrder=1 and IsMerge=0 group by WorkLine,StationID) a left join (select  c.WorkLine,b.StationID,COUNT(1) as InStationQty from tRackInf a  with(nolock) inner join tStation b  with(nolock) on a.Station_guid=b.guid inner join tLine c  with(nolock) on b.Line_guid=c.guid where a.InStation=1 and a.Station_guid is not null and (b.SeqKind=0 or b.SeqKind=2) group by c.WorkLine,b.StationID) b on a.StationID=b.StationID and a.WorkLine=b.WorkLine"

    df_rack = pd.read_sql(sql, conn)  # WORK LINE, STATIONID,qty, Instationqty
    conn.close()
    dfgroup = pd.DataFrame.from_records(Group.objects.filter(dept_text=fac).values("sunriseline_text", "name"))
    df_rack = pd.merge(df_rack, dfgroup, left_on="WorkLine", right_on="sunriseline_text", how="left", )

    # 1. 获取今天的日期

    now = datetime.now()
    today = now.date()
    current_date = now.strftime("%Y/%m/%d")
    date_suffix = now.strftime("%Y%m%d")
    current_time_prefix = f'{now.strftime("%H:%M")}'  # 例如 "08:30"

    # 2. 仅获取今天的数据构建缓存（实现“逻辑清零”）
    # 昨天的旧数据会留在数据库中，但不会参与今天的减法计算
    db_data = {
        (obj.WorkLine, obj.StationID): {'qty': obj.qty, 'InStationQty': obj.InStationQty}
        for obj in hanging_linettemp.objects.filter(update_date=today)
    }

    results = []
    for (workline, name), group in df_rack.groupby(['WorkLine', 'name']):
        # 2. 修改辅助函数，加入减法逻辑
        station_map = {
            row['StationID']: row
            for _, row in group.iterrows()
        }

        def get_val(sid, col):
            row = station_map.get(sid)
            current_val = int(row[col]) if row is not None else 0

            if col == 'qty':
                history_val = db_data.get((workline, sid), {}).get(col, 0)
            else:
                history_val = 0

            return str(current_val - history_val)

        # 3. 构建 records 字典
        records = {
            f"{current_time_prefix}_Ph": get_val(1, 'qty'),
            f"{current_time_prefix}_WIP": get_val(2, 'InStationQty'),
            f"{current_time_prefix}_END": get_val(18, 'qty'),
            f"{current_time_prefix}_QCWIP": get_val(9, 'InStationQty'),
            f"{current_time_prefix}_QC": get_val(9, 'qty')
        }
        # 4. 更新数据库：确保今日数据被记录或更新
        for index, row in group.iterrows():
            hanging_linettemp.objects.update_or_create(
                WorkLine=workline,
                StationID=row['StationID'],
                update_date=today,  # 锁定日期
                defaults={
                    'qty': row['qty'],
                    'InStationQty': row['InStationQty'],
                }
            )
        # 构建单个对象
        item = {
            "catalogId": f"HL_auto_{fac}_{name}_{date_suffix}",
            "name": name,
            "date": current_date,
            "keywords": f'HL:{workline}',
            "description": "Hanging line 0/h",
            "username": "system",
            "records": records,
            "note": "",
            "webkeywords": f"HL_{fac}"
        }

        results.append(item)

    # 转换为 JSON 字符串（ensure_ascii=False 保证中文正常显示）
    json_output = json.dumps(results, indent=2, ensure_ascii=False)

    result = import_hanging_line_json(json_output)
    # print(f'{result}')
    return df_rack


def gensunrisehour(constr, fac='C'):
    constr = constr.split(',')

    conn = pymssql.connect(
        tds_version='7.0',
        host=constr[0],
        user=constr[1],
        password=constr[2],
        database=constr[3],
        charset=constr[4]
    )

    sql = """
    select
        a.WorkLine,
        a.StationID,
        a.qty,
        isnull(b.InStationQty,0) as InStationQty
    from
    (
        select
            WorkLine,
            StationID,
            count(distinct BarGuid) as qty
        from tWorkHis a with(nolock)
        where
            dDate = cast(GETDATE() as date)
            and InsOrder=1
            and IsMerge=0
        group by WorkLine,StationID
    ) a
    left join
    (
        select
            c.WorkLine,
            b.StationID,
            COUNT(1) as InStationQty
        from tRackInf a with(nolock)
        inner join tStation b with(nolock)
            on a.Station_guid=b.guid
        inner join tLine c with(nolock)
            on b.Line_guid=c.guid
        where
            a.InStation=1
            and a.Station_guid is not null
            and (b.SeqKind=0 or b.SeqKind=2)
        group by
            c.WorkLine,
            b.StationID
    ) b
    on a.StationID=b.StationID
    and a.WorkLine=b.WorkLine
    """

    df_rack = pd.read_sql(sql, conn)

    conn.close()

    if df_rack.empty:
        return pd.DataFrame()

    dfgroup = pd.DataFrame.from_records(
        Group.objects.filter(
            dept_text=fac
        ).values(
            "sunriseline_text",
            "name"
        )
    )

    df_rack = pd.merge(
        df_rack,
        dfgroup,
        left_on="WorkLine",
        right_on="sunriseline_text",
        how="left"
    )

    now = datetime.now()
    today = now.date()
    current_date = now.strftime("%Y/%m/%d")
    date_suffix = now.strftime("%Y%m%d")
    current_time_prefix = now.strftime("%H:%M")
    # ==========================
    # 今天已存在資料
    # ==========================

    old_records = list(
        hanging_linettemp.objects.filter(
            update_date=today
        )
    )

    db_data = {
        (r.WorkLine, r.StationID): {
            'qty': r.qty,
            'InStationQty': r.InStationQty
        }
        for r in old_records
    }

    existing_keys = set(db_data.keys())

    results = []

    to_create = []
    to_update = []

    # ==========================================
    # 先準備批量更新資料
    # ==========================================

    for _, row in df_rack.iterrows():

        key = (row['WorkLine'], row['StationID'])

        obj = hanging_linettemp(
            WorkLine=row['WorkLine'],
            StationID=row['StationID'],
            update_date=today,
            qty=int(row['qty']),
            InStationQty=int(row['InStationQty'])
        )

        if key in existing_keys:
            to_update.append(obj)
        else:
            to_create.append(obj)

    # ==========================================
    # JSON資料產生
    # ==========================================

    for (workline, name), group in df_rack.groupby(['WorkLine', 'name']):

        station_map = {
            int(row['StationID']): row
            for _, row in group.iterrows()
        }

        def get_val(station_id, column):

            row = station_map.get(station_id)

            current_val = (
                int(row[column])
                if row is not None
                else 0
            )

            if column == 'qty':
                history_val = db_data.get(
                    (workline, station_id),
                    {}
                ).get('qty', 0)
            else:
                history_val = 0

            return str(current_val - history_val)

        records = {
            f"{current_time_prefix}_Ph": get_val(1, 'qty'),
            f"{current_time_prefix}_WIP": get_val(2, 'InStationQty'),
            f"{current_time_prefix}_END": get_val(18, 'qty'),
            f"{current_time_prefix}_QCWIP": get_val(9, 'InStationQty'),
            f"{current_time_prefix}_QC": get_val(9, 'qty')
        }

        results.append({
            "catalogId": f"HL_auto_{fac}_{name}_{date_suffix}",
            "name": name,
            "date": current_date,
            "keywords": f"HL:{workline}",
            "description": "Hanging line 0/h",
            "username": "system",
            "records": records,
            "note": "",
            "webkeywords": f"HL_{fac}"
        })

    # ==========================================
    # 批量新增
    # ==========================================

    if to_create:
        hanging_linettemp.objects.bulk_create(
            to_create,
            batch_size=1000
        )

    # ==========================================
    # 批量更新
    # ==========================================

    if to_update:

        update_map = {
            (obj.WorkLine, obj.StationID): obj
            for obj in to_update
        }

        update_objs = []

        for old in old_records:

            key = (old.WorkLine, old.StationID)

            if key in update_map:
                new_obj = update_map[key]

                old.qty = new_obj.qty
                old.InStationQty = new_obj.InStationQty

                update_objs.append(old)

        hanging_linettemp.objects.bulk_update(
            update_objs,
            ['qty', 'InStationQty'],
            batch_size=1000
        )

    json_output = json.dumps(
        results,
        ensure_ascii=False
    )

    result = import_hanging_line_json(
        json_output
    )

    # print(result)

    return df_rack
