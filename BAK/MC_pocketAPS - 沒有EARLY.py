import pandas as pd
from datetime import datetime, timedelta
import numpy as np
import uuid
from openpyxl import load_workbook


# 配置類
class Config:
    HOLIDAYS = frozenset(["2025-03-08", "2025-03-09"])
    DAILY_HOURS = 9
    MOLD_CHANGE_HOURS = 4
    po_data = []
    task_data = []
    machines_data = []
    mc_plan_data = []


# 排除周日和節假日
def is_workday(date, holidays):
    return date.weekday() < 6 and date not in holidays


# 靈活的日期解析函數
def parse_date(date_input):
    try:
        if pd.isna(date_input):
            return pd.NaT
        if isinstance(date_input, (pd.Timestamp, datetime, datetime.date)):
            return pd.to_datetime(date_input)
        if isinstance(date_input, str):
            if '月' in date_input and '日' in date_input:
                month = int(date_input.split('月')[0])
                day = int(date_input.split('月')[1].replace('日', ''))
                return pd.to_datetime(f"2025-{month:02d}-{day:02d}")
            for fmt in ['%Y-%m-%d', '%Y/%m/%d', '%Y-%m-%d %H:%M:%S', '%Y/%m/%d %H:%M:%S']:
                try:
                    return pd.to_datetime(date_input, format=fmt, errors='raise')
                except ValueError:
                    continue
            return pd.to_datetime(date_input, errors='coerce')
        if isinstance(date_input, (int, float)):
            if date_input < 0 or date_input > 100000:
                print(f"無效的 Excel 日期數字：{date_input}")
                return pd.NaT
            return pd.to_datetime(date_input, origin='1899-12-30', unit='D', errors='coerce')
        return pd.NaT
    except Exception as e:
        print(f"日期解析錯誤：{date_input}，錯誤訊息：{e}")
        return pd.NaT


# 計算每日機器產能
def calculate_machine_capacity(takt, hours_available):
    return int((hours_available * 3600) / takt)


# 檢查機器是否支援模具
def get_available_machines(model, machines_data):
    dedicated_machines = []
    universal_machines = []
    for _, row in machines_data.iterrows():
        machine = row['Machine']
        supported_models = row['MODEL']
        if not supported_models:
            universal_machines.append(machine)
        elif model in supported_models:
            dedicated_machines.append(machine)
    return dedicated_machines, universal_machines


# 計算競爭分數
def calculate_competition_score(pk, task_group, machine_load, current_date):
    models = task_group['MODEL'].unique()
    machines = set()
    for model in models:
        dedicated, universal = get_available_machines(model, Config.machines_data)
        machines.update(dedicated + universal)
    qty = task_group['QTY'].sum()
    due_date = task_group['DUE DATE'].min()
    load_score = sum(machine_load.get(m, 0) for m in machines) / len(machines) if machines else 0
    qty_score = qty / 1000
    days_to_due = (due_date - current_date).days if due_date >= current_date else -100
    urgency_score = 1 / (days_to_due + 1) if days_to_due > 0 else 10
    return load_score * 0.4 + qty_score * 0.3 + urgency_score * 0.3


# 任務分配函數
def schedule_tasks():
    subtasks = []
    pk_daily_allocated = {pk: {} for pk in Config.po_data.index}
    machine_load = {row['Machine']: 0 for _, row in Config.machines_data.iterrows()}
    machine_current_model = {row['Machine']: None for _, row in Config.machines_data.iterrows()}

    # 處理 mc_plan 數據
    machine_occupied_hours = {}
    for _, row in Config.mc_plan_data.iterrows():
        machine = row['mc_text']
        date = pd.to_datetime(row['prod_date'])
        hours_used = row['hours_float']
        model = row['model_text']
        qty = row['qty_int']
        machine_load[machine] = machine_load.get(machine, 0) + qty
        machine_current_model[machine] = model
        key = (machine, date)
        machine_occupied_hours[key] = machine_occupied_hours.get(key, 0) + hours_used

    # 按 parent_id 準備任務
    pk_tasks = {pk: Config.task_data[Config.task_data['parent_id'] == pk].copy() for pk in Config.po_data.index}
    for pk in pk_tasks:
        pk_tasks[pk] = pk_tasks[pk].sort_values(by='priority', ascending=True)

    # 動態分配
    current_date = min(Config.po_data['START DATE'])
    max_due_date = max(Config.po_data['DUE DATE'])

    while current_date <= max_due_date and any(not pk_tasks[pk].empty for pk in pk_tasks):
        if not is_workday(current_date, Config.HOLIDAYS):
            current_date += timedelta(days=1)
            continue

        pk_scores = []
        for pk in pk_tasks:
            if pk_tasks[pk].empty:
                continue
            score = calculate_competition_score(pk, pk_tasks[pk], machine_load, current_date)
            pk_scores.append((pk, score))

        pk_scores.sort(key=lambda x: x[1])

        for pk, _ in pk_scores:
            if pk_tasks[pk].empty:
                continue

            allocated_qty = pk_daily_allocated[pk].get(current_date, 0)
            daily_demand = Config.po_data.loc[pk, 'DAILY DEMAND']
            if allocated_qty >= daily_demand:
                continue

            remaining_tasks = pk_tasks[pk]
            remaining_qty_needed = daily_demand - allocated_qty
            for size in remaining_tasks['SIZE'].unique():
                if remaining_qty_needed <= 0:
                    break

                size_tasks = remaining_tasks[remaining_tasks['SIZE'] == size]
                if size_tasks.empty:
                    continue

                task_row = size_tasks.iloc[0]
                task_pk = task_row['PK']
                size = task_row['SIZE']
                qty = task_row['QTY']
                model = task_row['MODEL']
                takt = task_row['TAKT']
                due_date = task_row['DUE DATE']
                group = task_row['GROUP']
                style = task_row['STYLE']
                podetail_id = task_row['PK']

                qty_for_day = min(remaining_qty_needed, qty)
                if qty_for_day <= 0:
                    continue

                task_id = f"{pk}_{size}_{current_date.strftime('%Y%m%d')}"
                dedicated_machines, universal_machines = get_available_machines(model, Config.machines_data)

                machines_to_use = []
                for machine in dedicated_machines + universal_machines:
                    key = (machine, current_date)
                    occupied_hours = machine_occupied_hours.get(key, 0)
                    hours_available = Config.DAILY_HOURS - occupied_hours
                    if machine_current_model[machine] != model and machine_current_model[machine] is not None:
                        hours_available -= Config.MOLD_CHANGE_HOURS
                    if hours_available <= 0:
                        continue
                    machine_capacity = calculate_machine_capacity(takt, hours_available)
                    if machine_capacity > 0:
                        machines_to_use.append(machine)

                if machines_to_use:
                    subtasks.append({
                        'PK': task_pk,
                        'parent_id': pk,
                        'podetail_id': podetail_id,
                        'GROUP': group,
                        'STYLE': style,
                        'SIZE': size,
                        'QTY': qty_for_day,
                        'Date': current_date,
                        'Assigned Machines': machines_to_use,
                        'Task ID': task_id,
                        'DUE DATE': due_date,
                        'Hours Used': (qty_for_day * takt) / 3600,
                        'TAKT': takt,
                        'MODEL': model
                    })
                    pk_daily_allocated[pk][current_date] = allocated_qty + qty_for_day
                    remaining_qty_needed -= qty_for_day

                    pk_tasks[pk].loc[pk_tasks[pk]['PK'] == task_pk, 'QTY'] -= qty_for_day
                    if pk_tasks[pk].loc[pk_tasks[pk]['PK'] == task_pk, 'QTY'].iloc[0] <= 0:
                        pk_tasks[pk] = pk_tasks[pk][pk_tasks[pk]['PK'] != task_pk]

                    for machine in machines_to_use:
                        machine_load[machine] = machine_load.get(machine, 0) + qty_for_day / len(machines_to_use)
                        machine_current_model[machine] = model
                        machine_occupied_hours[(machine, current_date)] = machine_occupied_hours.get(
                            (machine, current_date), 0) + (qty_for_day * takt) / 3600
                else:
                    print(f"錯誤：PK {pk} 的 {group} {style}（SIZE: {size}, MODEL: {model}）無可用機器，跳過分配。")

        current_date += timedelta(days=1)

    # 記錄延遲任務
    for pk in pk_tasks:
        for _, row in pk_tasks[pk].iterrows():
            task_pk = row['PK']
            size = row['SIZE']
            qty = row['QTY']
            model = row['MODEL']
            due_date = row['DUE DATE']
            takt = row['TAKT']
            group = row['GROUP']
            style = row['STYLE']
            podetail_id = row['PK']
            if qty > 0:
                dedicated_machines, universal_machines = get_available_machines(model, Config.machines_data)
                available_machines = []
                for machine in dedicated_machines + universal_machines:
                    key = (machine, due_date + timedelta(days=1))
                    occupied_hours = machine_occupied_hours.get(key, 0)
                    hours_available = Config.DAILY_HOURS - occupied_hours
                    if machine_current_model[machine] != model and machine_current_model[machine] is not None:
                        hours_available -= Config.MOLD_CHANGE_HOURS
                    machine_capacity = calculate_machine_capacity(takt, hours_available)
                    if machine_capacity > 0:
                        available_machines.append(machine)

                subtasks.append({
                    'PK': task_pk,
                    'parent_id': pk,
                    'podetail_id': podetail_id,
                    'GROUP': group,
                    'STYLE': style,
                    'SIZE': size,
                    'QTY': qty,
                    'Date': due_date + timedelta(days=1),
                    'Assigned Machines': available_machines,
                    'Task ID': f"{pk}_{size}_late",
                    'DUE DATE': due_date,
                    'Hours Used': (qty * takt) / 3600,
                    'TAKT': takt,
                    'MODEL': model
                })

    subtasks_df = pd.DataFrame(subtasks)
    if subtasks_df.empty:
        print("錯誤：無法生成子任務。")
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    # 確定所有工作日
    min_date = subtasks_df['Date'].min()
    max_date = subtasks_df['DUE DATE'].max()
    all_dates = pd.date_range(start=min_date, end=max_date, freq='D')
    workdays = [d for d in all_dates if is_workday(d, Config.HOLIDAYS)]

    # 初始化機器排程
    machine_schedules = []
    for _, machine_row in Config.machines_data.iterrows():
        machine = machine_row['Machine']
        for workday in workdays:
            occupied_hours = machine_occupied_hours.get((machine, workday), 0)
            idle_hours = Config.DAILY_HOURS - occupied_hours
            machine_schedules.append({
                'Machine': machine,
                'Date': workday,
                'Task ID': '',
                'PK': '',
                'parent_id': '',
                'podetail_id': '',
                'GROUP': '',
                'STYLE': '',
                'SIZE': '',
                'MODEL': '',
                'QTY': 0,
                'Hours Used': 0,
                'Idle Hours': idle_hours
            })

    # 合併 mc_plan 數據到 machine_schedules
    for _, row in Config.mc_plan_data.iterrows():
        machine = row['mc_text']
        date = pd.to_datetime(row['prod_date'])
        if pd.isna(date):
            print(f"警告：mc_plan 記錄的 prod_date 無效：{row}")
            continue
        if date in workdays:
            for schedule in machine_schedules:
                # 修正日期比較
                if schedule['Machine'] == machine and schedule['Date'].date() == date.date():
                    schedule.update({
                        'Task ID': row['task_id'],
                        'PK': row['podetail_id'] or '',
                        'parent_id': row['pomaster_id'] or '',
                        'podetail_id': row['podetail_id'] or '',
                        'GROUP': row['group_text'],
                        'STYLE': row['style_text'],
                        'SIZE': row['size_text'],
                        'MODEL': row['model_text'],
                        'QTY': row['qty_int'],
                        'Hours Used': row['hours_float'],
                        'Idle Hours': row['idle_float']
                    })
                    break

    machine_availability = {row['Machine']: subtasks_df['Date'].min() for _, row in Config.machines_data.iterrows()}
    results = []

    for pk in subtasks_df['parent_id'].unique():
        pk_subtasks = subtasks_df[subtasks_df['parent_id'] == pk]
        for size in pk_subtasks['SIZE'].unique():
            size_subtasks = pk_subtasks[pk_subtasks['SIZE'] == size].sort_values(by='Date')
            for _, row in size_subtasks.iterrows():
                task_pk = row['PK']
                qty = row['QTY']
                machines = row['Assigned Machines']
                date = row['Date']
                task_id = row['Task ID']
                due_date = row['DUE DATE']
                hours_used = row['Hours Used']
                takt = row['TAKT']
                model = row['MODEL']
                group = row['GROUP']
                style = row['STYLE']
                podetail_id = row['podetail_id']

                start_times = []
                end_times = []
                assigned_machines = []
                remaining_qty = qty

                if not machines:
                    print(f"警告：任務 {task_id}（PK: {task_pk}, parent_id: {pk}, MODEL: {model}）未分配機器。")
                    continue

                for machine in machines:
                    if remaining_qty <= 0:
                        break
                    start_time = max(machine_availability[machine], date)
                    key = (machine, start_time)
                    occupied_hours = machine_occupied_hours.get(key, 0)
                    hours_available = Config.DAILY_HOURS - occupied_hours
                    if machine_current_model[machine] != model and machine_current_model[machine] is not None:
                        hours_available -= Config.MOLD_CHANGE_HOURS
                    machine_capacity = calculate_machine_capacity(takt, hours_available)
                    qty_for_machine = min(remaining_qty, machine_capacity)
                    if qty_for_machine <= 0:
                        print(f"警告：機器 {machine} 無可用產能（MODEL: {model}, QTY: {qty_for_machine}）。")
                        continue

                    machine_hours = (qty_for_machine * takt) / 3600
                    if machine_current_model[machine] != model and machine_current_model[machine] is not None:
                        machine_hours += Config.MOLD_CHANGE_HOURS

                    # 更新機器排程
                    updated = False
                    for schedule in machine_schedules:
                        # 修正日期比較
                        if schedule['Machine'] == machine and schedule['Date'].date() == date.date():
                            schedule.update({
                                'Task ID': task_id,
                                'PK': task_pk,
                                'parent_id': pk,
                                'podetail_id': podetail_id,
                                'GROUP': group,
                                'STYLE': style,
                                'SIZE': size,
                                'MODEL': model,
                                'QTY': qty_for_machine,
                                'Hours Used': min(machine_hours, Config.DAILY_HOURS),
                                'Idle Hours': max(Config.DAILY_HOURS - machine_hours, schedule['Idle Hours'])
                            })
                            updated = True
                            print(f"更新機器排程：{machine} 在 {date} 分配任務 {task_id}（MODEL: {model}, QTY: {qty_for_machine}）")
                            break
                    if not updated:
                        print(f"錯誤：無法更新機器 {machine} 在 {date} 的排程，未找到匹配日期。")

                    days_needed = machine_hours / Config.DAILY_HOURS
                    end_time = start_time + timedelta(days=days_needed)

                    assigned_machines.append(machine)
                    start_times.append(start_time)
                    end_times.append(end_time)
                    machine_availability[machine] = end_time
                    machine_current_model[machine] = model
                    remaining_qty -= qty_for_machine
                    machine_occupied_hours[key] = machine_occupied_hours.get(key, 0) + machine_hours

                if start_times:
                    results.append({
                        'Task ID': task_id,
                        'PK': task_pk,
                        'parent_id': pk,
                        'podetail_id': podetail_id,
                        'GROUP': group,
                        'STYLE': style,
                        'SIZE': size,
                        'QTY': qty,
                        'Date': date,
                        'Assigned Machines': ','.join(assigned_machines),
                        'Start Time': min(start_times),
                        'End Time': max(end_times),
                        'DUE DATE': due_date,
                        'Hours Used': min(hours_used, Config.DAILY_HOURS),
                        'MODEL': model
                    })

    results_df = pd.DataFrame(results)
    machine_schedule_df = pd.DataFrame(machine_schedules)
    if results_df.empty:
        print("錯誤：無法生成排單結果。")
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    if machine_schedule_df.empty:
        print("錯誤：機器排程數據為空，無法生成 Machine_Schedule。")
        return results_df, pd.DataFrame(), pd.DataFrame()

    results_df['Start Time'] = results_df['Start Time']
    results_df['End Time'] = results_df['End Time']
    results_df['Date'] = results_df['Date']
    results_df['DUE DATE'] = results_df['DUE DATE']
    machine_schedule_df['Date'] = machine_schedule_df['Date']

    late_tasks = results_df[pd.to_datetime(results_df['End Time']) > pd.to_datetime(results_df['DUE DATE'])]
    if not late_tasks.empty:
        print("\n以下任務未能在 DUE DATE 前完成：")
        print(late_tasks[['Task ID', 'PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE', 'End Time', 'DUE DATE']].to_string(
            index=False))
        late_tasks = late_tasks.copy()
    else:
        print("\n所有任務均在 DUE DATE 前完成。")

    return results_df, machine_schedule_df, late_tasks


# 計算總工期
def get_duration(results_df):
    if results_df.empty:
        return 0
    duration = (pd.to_datetime(results_df['End Time']).max() - pd.to_datetime(results_df['Start Time']).min()).days
    print(f"\n總工期：{duration} 天")
    return duration


# 主程序
def APS_POCKET(**kwargs):
    if kwargs:
        Config.DAILY_HOURS = kwargs.get("DAILY_HOURS", 9)
        Config.MOLD_CHANGE_HOURS = kwargs.get("MOLD_CHANGE_HOURS", 4)
        Config.HOLIDAYS = kwargs.get("HOLIDAYS", [])
        Config.po_data = kwargs.get("PODATA", [])
        Config.task_data = kwargs.get("TASKDATA", [])
        Config.machines_data = kwargs.get("MCDATA", [])
        Config.mc_plan_data = kwargs.get("MCPLAN", [])

    # 處理 PO 數據
    Config.po_data = Config.po_data[['PK', 'GROUP', 'STYLE', 'START DATE', 'DUE DATE', 'TAKT', 'DAILY DEMAND']].dropna(
        subset=['PK']).copy()
    if 'PK' not in Config.po_data.columns:
        Config.po_data['PK'] = [str(uuid.uuid4()) for _ in range(len(Config.po_data))]
    print(f"PO 工作表欄名：{Config.po_data.columns.tolist()}")

    # 繞過 parse_date（根據您的描述）
    print("START DATE 原始值：", Config.po_data['START DATE'].tolist())
    print("DUE DATE 原始值：", Config.po_data['DUE DATE'].tolist())
    print("START DATE 類型：", Config.po_data['START DATE'].apply(type).value_counts())
    print("DUE DATE 類型：", Config.po_data['DUE DATE'].apply(type).value_counts())

    # 假設 po_data 的日期已經是 datetime.date 或 datetime.datetime
    Config.po_data['START DATE'] = pd.to_datetime(Config.po_data['START DATE'])
    Config.po_data['DUE DATE'] = pd.to_datetime(Config.po_data['DUE DATE'])

    # 檢查無效日期
    invalid_dates = Config.po_data[Config.po_data[['START DATE', 'DUE DATE']].isna().any(axis=1)]
    if not invalid_dates.empty:
        print(f"錯誤：以下 PK 的 START DATE 或 DUE DATE 無效：\n{invalid_dates[['PK', 'START DATE', 'DUE DATE']].to_string()}")
        exit()

    # 處理 TASK 數據
    Config.task_data = Config.task_data[
        ['PK', 'parent_id', 'GROUP', 'priority', 'STYLE', 'SIZE', 'MODEL', 'QTY']].dropna(
        subset=['PK', 'parent_id', 'SIZE', 'QTY']).copy()
    if 'PK' not in Config.task_data.columns:
        Config.task_data['PK'] = [str(uuid.uuid4()) for _ in range(len(Config.task_data))]
    if 'parent_id' not in Config.task_data.columns:
        Config.task_data = Config.task_data.merge(Config.po_data[['GROUP', 'STYLE', 'PK']], on=['GROUP', 'STYLE'],
                                                  how='left',
                                                  suffixes=('', '_po'))
        Config.task_data['parent_id'] = Config.task_data['PK_po']
        Config.task_data = Config.task_data.drop(columns=['PK_po'])
    print(f"TASK 工作表欄名：{Config.task_data.columns.tolist()}")

    # 處理 Machines 數據
    Config.machines_data = Config.machines_data[['Machine', 'MODEL']].dropna(subset=['Machine']).copy()
    Config.machines_data['MODEL'] = Config.machines_data['MODEL'].fillna('').apply(lambda x: x.split(',') if x else [])
    print(f"Machines 工作表欄名：{Config.machines_data.columns.tolist()}")

    # 處理 mc_plan 數據
    Config.mc_plan_data = Config.mc_plan_data[
        ['pomaster_id', 'podetail_id', 'mc_text', 'prod_date', 'task_id', 'group_text',
         'style_text', 'size_text', 'model_text', 'qty_int', 'hours_float', 'idle_float']].copy()
    Config.mc_plan_data['prod_date'] = pd.to_datetime(Config.mc_plan_data['prod_date'])
    print(f"mc_plan 工作表欄名：{Config.mc_plan_data.columns.tolist()}")

    # 處理節假日
    holidays = Config.HOLIDAYS
    holidays = holidays['Holiday'].dropna().apply(
        lambda x: pd.to_datetime(x, errors='coerce', origin='1899-12-30', unit='D') if isinstance(x, (
            int, float)) else pd.to_datetime(x, errors='coerce')).dropna().tolist()
    print(f"有效節假日：{[h.strftime('%Y-%m-%d') for h in holidays]}")

    Config.po_data.set_index('PK', inplace=True)

    Config.task_data = Config.task_data.merge(
        Config.po_data[['START DATE', 'DUE DATE', 'TAKT', 'DAILY DEMAND']].reset_index(),
        left_on='parent_id',
        right_on='PK',
        how='left',
        suffixes=('', '_po')
    )
    Config.task_data = Config.task_data.rename(columns={
        'START DATE': 'START DATE',
        'DUE DATE': 'DUE DATE',
        'TAKT': 'TAKT',
        'DAILY DEMAND': 'DAILY DEMAND'
    }).drop(columns=['PK_po'])

    invalid_tasks = Config.task_data[
        Config.task_data[['START DATE', 'DUE DATE', 'TAKT', 'DAILY DEMAND']].isnull().any(axis=1)]
    if not invalid_tasks.empty:
        print(
            f"警告：以下任務缺少 START DATE, DUE DATE, TAKT 或 DAILY DEMAND：\n{invalid_tasks[['PK', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
        exit()

    invalid_models = Config.task_data[Config.task_data['MODEL'].isnull()]
    if not invalid_models.empty:
        print(f"錯誤：以下任務缺少 MODEL：\n{invalid_models[['PK', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
        exit()

    for pk, task_group in Config.task_data.groupby('parent_id'):
        total_qty = task_group['QTY'].sum()
        start_date = task_group['START DATE'].min()
        due_date = task_group['DUE DATE'].min()
        daily_qty = task_group['DAILY DEMAND'].iloc[0]
        days_needed = int(np.ceil(total_qty / daily_qty))
        available_days = sum(
            is_workday(d, Config.HOLIDAYS) for d in pd.date_range(start=start_date, end=due_date, freq='D'))
        if days_needed > available_days:
            group = task_group['GROUP'].iloc[0]
            style = task_group['STYLE'].iloc[0]
            print(f"警告：PK {pk} 的 {group} {style} 任務（{total_qty} 件）無法在 {due_date.strftime('%Y-%m-%d')} 前完成，"
                  f"需要 {days_needed} 個工作日，僅有 {available_days} 個工作日可用。")

    results_df, machine_schedule_df, late_tasks_df = schedule_tasks()
    duration = get_duration(results_df)

    print("\n=== 生產計劃 ===")
    if not results_df.empty:
        print(results_df[
                  ['Task ID', 'PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE', 'MODEL', 'QTY', 'Date', 'Assigned Machines',
                   'Start Time', 'End Time', 'DUE DATE', 'Hours Used']].to_string(index=False))
    print("\n=== 機器安排計劃 ===")
    if not machine_schedule_df.empty:
        print(machine_schedule_df[
                  ['Machine', 'Date', 'Task ID', 'PK', 'parent_id', 'podetail_id', 'GROUP', 'STYLE', 'SIZE', 'MODEL',
                   'QTY',
                   'Hours Used', 'Idle Hours']].to_string(index=False))
    else:
        print("錯誤：機器安排計劃為空，請檢查機器分配邏輯。")

    return results_df, machine_schedule_df, late_tasks_df


if __name__ == "__main__":
    APS_POCKET()