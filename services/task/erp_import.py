import pandas as pd
from django.db import transaction
from pki.connect_server import query_sql, query_sql_chunks

def execute(data, context):
    from pki.progress import Progress
    # from pki.models.models_pki01 import update_datebase26
    from pki.models import Group,Factory,Material_set,DialyFob, PO_prog_cal, Style_fty_ERP, PO_erp, PROC_prog, Plan_erp, work_order,Polist,BUTTONACTION,Style_fty
    from pki.myunit import daily3_format, bulk_create_from_dataframe, po_prog_calformat, style_fty_erpformat, PO_erp_format, \
        PROC_prog_format, Plan_erp_format, work_order_format,Material_set_format
    from django.db.models import Q,Sum,Value,CharField,Avg
    from decimal import Decimal
    # from django.db import models
    def update_polist(buttonname):
        action = (BUTTONACTION.objects.filter(buttonname=buttonname).order_by('-id').first())
        if not action:
            return
        query = Polist.objects.filter(bulk_text='實際單')
        query.delete()
        data = pd.DataFrame.from_records(
            PO_erp.objects.filter(Q(crdmon_text__gte=action.param1), ~Q(mpo_text__endswith='Q'),
                                  ~Q(mpo_text__endswith='P'), ~Q(mpo_text__endswith='T'),
                                  ~Q(buy_text__startswith='YP'), ~Q(cty_text='SC'),
                                  ~Q(cty_text='SMPL'), ~Q(buy_text__startswith='YP'), ).values(
                'customer_text', 'season_text', 'ftystyle_text', 'ftyname_text', # 'ftyarea_text',
                'mpo_text', 'buy_text', 'buy_date', 'crdmon_text', 'pocrd_date').annotate(
                amt_dec1=Sum("amt_dec"), fob_dec1=Sum("amt_dec") / Sum("poqty_int"),
                poqty_int=Sum("poqty_int"),
                bulk_text=Value('實際單', output_field=CharField()), ))
        print('原始', len(data))

        # 23/4/12 改為工廠款號， 有些沒有工廠款號會出現問題
        if data.empty:
            return

        # ============================================================
        # 2. 款號不能為空
        # ============================================================
        data = data[data['ftystyle_text'].notna() & data['ftystyle_text'].ne('')].copy()

        # ============================================================
        # 3. Style_fty 款式資料
        #    原本 data.apply(axis=1) 改成 map，速度會快很多
        # ============================================================
        style_qs = Style_fty.objects.filter(season_text__used_bool=True).values('season_text', 'style_text', 'style_type_text__name',
                                            'series_text', 'proctype_text', )

        style_dict = {(row['season_text'], row['style_text']): (row['style_type_text__name'],
                                                                row['series_text'],
                                                                row['proctype_text'],) for row in
                      style_qs}

        style_keys = list(zip(data['season_text'], data['ftystyle_text']))
        style_info = [style_dict.get(key, (None, None, None)) for key in style_keys]

        data[['style_type', 'series_text', 'proctype_text']] = pd.DataFrame(style_info,
                                                                            index=data.index, )

        # ============================================================
        # 4. 取得 Factory
        # ============================================================
        # data = get_factory(data, 'season_text', 'ftystyle_text', 'buy_text', 'style_type_text',
        #     'series_text', )
        # ============================================================
        # 5. 欄位整理
        # ============================================================
        data.rename(columns={'ftystyle_text': 'style_text', 'season_text': 'sea_text',
                             'pocrd_date': 'crd_date', 'amt_dec1': 'amt_dec', 'fob_dec1': 'fob_dec',
                             'ftyname_text': 'planfty_text', 'style_type': 'prodtype_text',
                             'proctype_text': 'styletype_text'}, inplace=True, )

        # 原本 factoryname_text 是 get_factory 產生的欄位
        if 'factoryname_text' in data.columns:
            data.drop(columns=['factoryname_text'], inplace=True)

        # ============================================================
        # 6. 欄位預設值
        # ============================================================
        # data['prodtype_text'] = data['style_type']
        data['planfty_text'] = data['planfty_text'].fillna('TBA')
        # data['styletype_text'] = data['styletype_text'].fillna('TBA')
        data['prodtype_text'] = data['prodtype_text'].fillna('TBA')

        # ============================================================
        # 7. 金額轉換
        # ============================================================
        data['fob_dec'] = (data['fob_dec'].fillna(0).apply(lambda x: x * Decimal('7.8')))
        data['amt_dec'] = (data['amt_dec'].fillna(0).apply(lambda x: x * Decimal('7.8')))

        # ============================================================
        # 8. 寫入 DB
        # ============================================================
        bulk_create_from_dataframe(data, Polist)
    def update_style_description(style_desc_dict, progress=None):
        """
        根據 season_text + style_text，
        批量更新 Style_fty.styledesc_text
        """

        if not style_desc_dict:
            return 0

        # 取得符合季度及款號的款式
        season_names = {key[0] for key in style_desc_dict}

        style_qs = Style_fty.objects.filter(season_text__name__in=season_names).only('id',
            'season_text_id', 'style_text', 'styledesc_text')

        update_list = []

        for obj in style_qs:
            key = (obj.season_text_id, obj.style_text)

            desc = style_desc_dict.get(key)

            if desc and obj.styledesc_text != desc:
                obj.styledesc_text = desc
                update_list.append(obj)

        # 批量更新
        if update_list:
            Style_fty.objects.bulk_update(update_list, ['styledesc_text'], batch_size=1000)

        if progress:
            progress.log(f"STYLE DESCRIPTION UPDATED: {len(update_list):,}")

        return len(update_list)
    def update_group_sewingworker():
        groups = (DialyFob.objects.filter(sewingworker_int__gt=15).values('fty_text',
                                                                          'group_text').distinct())

        updated = 0

        with transaction.atomic():
            for item in groups:
                last_7_dates = list(DialyFob.objects.filter(fty_text=item['fty_text'],
                    group_text=item['group_text'], sewingworker_int__gt=15,
                    prod_date__isnull=False, ).values_list('prod_date',
                                                           flat=True).distinct().order_by(
                    '-prod_date')[:7])

                if not last_7_dates:
                    continue

                avg_worker = (DialyFob.objects.filter(fty_text=item['fty_text'],
                    group_text=item['group_text'], sewingworker_int__gt=15,
                    prod_date__in=last_7_dates, ).aggregate(avg=Avg('sewingworker_int'))['avg'])

                if avg_worker is not None:
                    Group.objects.filter(dept_text=item['fty_text'],
                        name=item['group_text'], ).update(worker_int=round(avg_worker))
                    updated += 1

        return updated
    def update_datebase26(
            catalog,
            mytable,
            para2,
            para3,
            para4,
            progress,
    ):
        progress.log(f"Import [{catalog}] Start")
        progress.log(f"[{catalog}] Data loaded")
        if catalog == "日结3":
            progress.log(f"[{catalog}] begin {mytable}")
            df = pd.DataFrame(query_sql('select  * from ' + mytable))
            progress.log(f"[{catalog}] df loaded")
            data = daily3_format(df)
            min_date = data["prod_date"].min()
            max_date = data["prod_date"].max()
            ftylist = data["fty_text"].unique()

            with transaction.atomic():
                DialyFob.objects.filter(
                    prod_date__range=(min_date, max_date),
                    fty_text__in=ftylist,
                ).delete()
                progress.set_message("Saving...")
                bulk_create_from_dataframe(
                    data,
                    DialyFob,
                    batch_size=3000,
                )
                progress.set_message("Finished")

            progress.log(f"Import [{catalog}] Finished")
            update_group_sewingworker()
            progress.log(f"更新班組人員完成")
        elif catalog == '訂單生产進度推算':
            df = pd.DataFrame(query_sql('select * from ' + mytable))
            data = po_prog_calformat(df)
            # 補 PO_prog_cal.ftystyle_text
            # 補 PO_prog_cal.ftystyle_text
            # Style ERP 對照表：一次查詢完成
            style_map = {}
            area_map = {}
            for style, fty_style, fty_area in Style_fty_ERP.objects.filter(style_text__isnull=False,
                    ftystyle_text__isnull=False, ftyarea_text__isnull=False, ).exclude(style_text="").exclude(
                ftystyle_text="").exclude(ftyarea_text="").values_list("style_text", "ftystyle_text", "ftyarea_text"):
                style_map[style] = fty_style
                area_map[style] = fty_area
            # 欄位不存在時先建立
            if "ftystyle_text" not in data.columns:
                data["ftystyle_text"] = ""
            if "ftyarea_text" not in data.columns:
                data["ftyarea_text"] = ""

            # 只處理空值 / 空白,當一個款式有兩個廠區時，有問題
            mask = (data["ftystyle_text"].isna() | data["ftystyle_text"].astype(str).str.strip().eq(""))
            maskarea = (data["ftyarea_text"].isna() | data["ftyarea_text"].astype(str).str.strip().eq(""))
            # 根據 style_text 補 ERP 款號 / 工廠
            data.loc[mask, "ftystyle_text"] = (data.loc[mask, "style_text"].map(style_map).fillna(""))
            data.loc[maskarea, "ftyarea_text"] = (data.loc[maskarea, "style_text"].map(area_map).fillna(""))
            data['section_text']=para2
            progress.log(f"訂單生产進度推算：{len(data)}")

            PO_prog_cal.objects.filter(section_text=para2).delete()
            bulk_create_from_dataframe(data, PO_prog_cal, )

            progress.log(f"Import [{catalog}] Finished")
        elif catalog == 'ERP款式厂区':
            df = pd.DataFrame(query_sql('select  * from ' + mytable))
            data = style_fty_erpformat(df)
            progress.log(f'ERP款式厂区:{len(data)}')
            seasonlist = data['season_text'].unique()

            for season in seasonlist:
                query = Style_fty_ERP.objects.filter(season_text=season)
                query.delete()
                bulk_create_from_dataframe(data[data['season_text'] == season], Style_fty_ERP)
            progress.log(f"Import [{catalog}] Finished")

            # ============================================================
            # UPDATE BASE & PROC
            # ============================================================
            style_type_map = {'羽绒': '羽絨', '棉衣': '棉衣', '上衣': '普通', '裤子': '普通',
                '仿绒': '仿絨', '防水': '防水', '防水Goretex': '防水', '防水羽绒': '防水羽絨',
                '帽子': '普通', }

            updated = 0

            for e in Style_fty_ERP.objects.filter(season_text__in=seasonlist).exclude(
                proctype_text__isnull=True).iterator():
                update_data = {'proctype_text': e.proctype_text, }
                # FACTORY
                if e.factoryname_text:
                    factory_name = str(e.factoryname_text).strip()
                    if Factory.objects.filter(name=factory_name).exists():
                        update_data['factoryname_text_id'] = factory_name
                    else:
                        progress.log(f'[FACTORY NOT FOUND] {e.season_text} '
                                     f'{e.ftystyle_text}: {factory_name}')
                # BASE STYLE
                if e.basestyle_text:
                    update_data['basestyle_text'] = e.basestyle_text
                elif e.Similar_text:
                    update_data['basestyle_text'] = e.Similar_text[:19]

                # STYLE TYPE
                raw_style_type = (e.style_type_text or '').strip()
                update_data['style_type_text_id'] = style_type_map.get(raw_style_type, 'TBA')

                # GORETEX
                if 'GORE' in raw_style_type.upper():
                    update_data['series_text'] = 'GORETEX'

                Style_fty.objects.filter(season_text=e.season_text,
                    style_text=e.ftystyle_text).update(**update_data)

                updated += 1

            progress.log(f'UPDATE BASE&PROC Finished: {updated}')
        elif catalog == '訂單ERP':  # 選更新
            season_set = set()
            style_desc_dict = {}
            for chunk_no, fetched, total, df in query_sql_chunks(f"select * from {mytable}", chunksize=10000,
                                                                 progress=progress):
                progress.log(
                    f"Analyzing SEASON (Chunk {chunk_no}) : "
                    f"{fetched:,}/{total:,} "
                    f"({fetched / total * 100:.1f}%)"
                )
                data = PO_erp_format(df)
                season_set.update(data["season_text"].dropna().unique())
                # 收集有效款式描述
                if {'season_text', 'style_text', 'styledesc_text'}.issubset(data.columns):
                    desc_data = data[['season_text', 'style_text', 'styledesc_text']].dropna()
                    desc_data = desc_data[
                        desc_data['styledesc_text'].astype(str).str.strip().ne('') & desc_data[
                            'style_text'].astype(str).str.strip().ne('')]

                    for row in desc_data.itertuples(index=False, name=None):
                        season, style, desc = row
                        style_desc_dict[(season, style)] = desc


            progress.log(f"Total: {len(season_set)} SEASON Found ")

            season_list = sorted(season_set)

            BATCH_SIZE = 200

            for i in range(0, len(season_list), BATCH_SIZE):
                batch = season_list[i:i + BATCH_SIZE]

                PO_erp.objects.filter(
                    season_text__in=batch
                ).delete()

                progress.log(
                    f"Delete SEASON {min(i + BATCH_SIZE, len(season_list))}/{len(season_list)}"
                )

            PO_erp.objects.filter(
                ftyarea_text__in=["TBA", "未指定"]
            ).delete()

            progress.log("開始新增")

            for chunk_no, fetched, total, df in query_sql_chunks(
                    f"select * from {mytable}",
                    chunksize=10000,
                    progress=progress,
            ):
                data = PO_erp_format(df)
                bulk_create_from_dataframe(
                    data,
                    PO_erp,
                    progress=progress,
                    offset=fetched - len(df),
                    grand_total=total,
                )

            progress.log("UPDATE TO POLIST...")
            update_polist('POLIST')
            progress.log("UPDATE STYLE DESCRIPTION...")
            updated_count = update_style_description(style_desc_dict, progress=progress)
            progress.log(f"STYLE DESCRIPTION FINISHED: {updated_count:,} UPDATED")
            progress.log(f"Import [{catalog}] Finished")

        elif catalog == "大段進度":
            df = pd.DataFrame(query_sql('select  * from ' + mytable))
            progress.log(f"[{catalog}] Data checking")
            data = PROC_prog_format(df)
            progress.log(f"{catalog}: {len(data)}")

            for i, (fty_text, factory_data) in enumerate(data.groupby("fty_text"), 1):
                min_date = factory_data["prod_date"].min()
                max_date = factory_data["prod_date"].max()

                progress.log(
                    f"[{i}] {fty_text} Delete {min_date} ~ {max_date}"
                )

                PROC_prog.objects.filter(
                    fty_text=fty_text,
                    prod_date__gte=min_date,
                    prod_date__lte=max_date,
                ).delete()

                bulk_create_from_dataframe(factory_data, PROC_prog)

            progress.log(f"Import [{catalog}] Finished")
        elif catalog == '排程日目標':
            # df = pd.DataFrame(query_sql('select  * from ' + mytable))
            progress.log(f"[{catalog}] Data checking")
            df = pd.DataFrame(query_sql('select  * from ' + mytable))
            data = Plan_erp_format(df)
            progress.log(f'{catalog}：{len(data)}')
            unique_pairs = data[['ftytext_text', 'planmon_text']].drop_duplicates().values
            filter_condition = Q()
            for fty, mon in unique_pairs:
                filter_condition |= Q(ftytext_text=fty, planmon_text=mon)
            # 3. 執行一次性刪除
            if filter_condition:
                Plan_erp.objects.filter(filter_condition).delete()
            bulk_create_from_dataframe(data, Plan_erp)
            progress.log(f"Import [{catalog}] Finished")
        elif catalog == '領料單':  # 派工進度跟蹤表？
            df = pd.DataFrame(query_sql('select  * from ' + mytable))
            progress.log(f"[{catalog}] Data checking")
            data = work_order_format(df)
            progress.log(f'{catalog}：{len(data)}')
            work_order_nos = data['work_order_no'].unique().tolist()
            work_order.objects.filter(work_order_no__in=work_order_nos).delete()
            bulk_create_from_dataframe(data, work_order)
            progress.log(f"Import [{catalog}] Finished")
        elif catalog == '配套表':  # 派工進度跟蹤表？
            df = pd.DataFrame(query_sql('select  * from ' + mytable))
            progress.log(f"[{catalog}] Data checking")
            data = Material_set_format(df)
            progress.log(f'{catalog}：{len(data)}')
            buylist = data['buy_text'].unique().tolist()
            Material_set.objects.filter(buy_text__in=buylist).delete()
            bulk_create_from_dataframe(data, Material_set)
            progress.log(f"Import [{catalog}] Finished")

    task_id = data["task"]

    with Progress(
        task=task_id,
        module="ERP_IMPORT",
        total=100,
        message="Starting..."
    ) as progress:
        print(f'ERP import.....{data}')
        #progress.log('befor import.....','INFO',True)
        update_datebase26(
            catalog=data["catalog"],
            mytable=data["mytable"],
            para2=data.get("para2"),
            para3=data.get("para3"),
            para4=data.get("para4"),
            progress=progress,
        )