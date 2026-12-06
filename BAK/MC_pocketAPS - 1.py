import pandas as pd
from datetime import datetime, timedelta
import numpy as np
import uuid
from openpyxl import load_workbook


# 配置類
class Config:
    HOLIDAYS = frozenset(["2025-03-08", "2025-03-09"])  # 使用frozenset提高查找效率
    DAILY_HOURS=9
    MOLD_CHANGE_HOURS = 4  # 換模時間（小時）
    po_data = []
    task_data =[]
    machines_data =[]

# 排除周日和節假日
def is_workday(date, holidays):
    return date.weekday() < 6 and date not in holidays
# 靈活的日期解析函數
def parse_date(date_input):
    try:
        if pd.isna(date_input):
            return pd.NaT
        if isinstance(date_input, (pd.Timestamp, datetime)):
            return date_input
        if isinstance(date_input, str):
            if '月' in date_input and '日' in date_input:
                month = int(date_input.split('月')[0])
                day = int(date_input.split('月')[1].replace('日', ''))
                return pd.to_datetime(f"2025-{month:02d}-{day:02d}")
            return pd.to_datetime(date_input, errors='coerce')
        if isinstance(date_input, (int, float)):
            return pd.to_datetime(date_input, origin='1899-12-30', unit='D', errors='coerce')
        return pd.NaT
    except Exception as e:
        print(f"日期解析錯誤：{date_input}，錯誤訊息：{e}")
        return pd.NaT



# 計算每日機器產能（考慮 TAKT 和換模時間）
def calculate_machine_capacity(takt, hours_available=Config.DAILY_HOURS):
    return int((hours_available * 3600) / takt)  # 秒/件 -> 件/天

# 檢查機器是否支援模具，返回專用和通用機器
def get_available_machines(model, machines_data):
    dedicated_machines = []
    universal_machines = []
    for _, row in machines_data.iterrows():
        machine = row['Machine']
        supported_models = row['MODEL']
        if not supported_models:  # 通用機器
            universal_machines.append(machine)
        elif model in supported_models:  # 專用機器
            dedicated_machines.append(machine)
    return dedicated_machines, universal_machines

# 計算任務的競爭分數
def calculate_competition_score(pk, task_group, machine_load, current_date):
    models = task_group['MODEL'].unique()
    machines = set()
    for model in models:
        dedicated, universal = get_available_machines(model, Config.machines_data)
        machines.update(dedicated + universal)
    qty = task_group['QTY'].sum()
    due_date = task_group['DUE DATE'].min()

    # 機器負載分數
    load_score = sum(machine_load.get(m, 0) for m in machines) / len(machines) if machines else 0

    # QTY 分數
    qty_score = qty / 1000  # 標準化

    # 緊急度分數
    days_to_due = (due_date - current_date).days if due_date >= current_date else -100
    urgency_score = 1 / (days_to_due + 1) if days_to_due > 0 else 10
    print('calculate_competition_score',task_group,machine_load,load_score,qty_score,urgency_score)
    return load_score * 0.4 + qty_score * 0.3 + urgency_score * 0.3

# 任務分配函數
def schedule_tasks():
    subtasks = []
    pk_daily_allocated = {pk: {} for pk in Config.po_data.index}
    machine_load = {row['Machine']: 0 for _, row in Config.machines_data.iterrows()}  # 追蹤機器負載
    machine_current_model = {row['Machine']: None for _, row in Config.machines_data.iterrows()}  # 追蹤當前模具

    # 按 parent_id 準備任務
    pk_tasks = {pk: Config.task_data[Config.task_data['parent_id'] == pk].copy() for pk in Config.po_data.index}
    for pk in pk_tasks:
        pk_tasks[pk] = pk_tasks[pk].sort_values(by='priority', ascending=True)  # 按 QTY 降序,幾種先擇，按機器的產能，也是一種

    # 動態分配
    current_date = min(Config.po_data['START DATE'])
    max_due_date = max(Config.po_data['DUE DATE'])

    while current_date <= max_due_date and any(not pk_tasks[pk].empty for pk in pk_tasks):
        if not is_workday(current_date, Config.HOLIDAYS):
            current_date += timedelta(days=1)
            continue

        # 計算每個 PK 的競爭分數
        pk_scores = []
        for pk in pk_tasks:
            if pk_tasks[pk].empty:
                continue
            score = calculate_competition_score(pk, pk_tasks[pk], machine_load, current_date)
            pk_scores.append((pk, score))

        # 按分數升序排序（分數低優先）
        pk_scores.sort(key=lambda x: x[1])

        for pk, _ in pk_scores:
            if pk_tasks[pk].empty:
                continue

            allocated_qty = pk_daily_allocated[pk].get(current_date, 0)
            daily_demand = Config.po_data.loc[pk, 'DAILY DEMAND']
            if allocated_qty >= daily_demand:
                continue

            # 按 SIZE 順序處理
            remaining_tasks = pk_tasks[pk]
            remaining_qty_needed = daily_demand - allocated_qty
            for size in remaining_tasks['SIZE'].unique():
                if remaining_qty_needed <= 0:
                    break

                size_tasks = remaining_tasks[remaining_tasks['SIZE'] == size]
                if size_tasks.empty:
                    continue

                # 選擇第一個未完成的任務
                task_row = pk_tasks[pk].iloc[0]
                task_pk = task_row['PK']
                size = task_row['SIZE']
                qty = task_row['QTY']
                model = task_row['MODEL']
                takt = task_row['TAKT']
                due_date = task_row['DUE DATE']
                group = task_row['GROUP']
                style = task_row['STYLE']

                #qty_for_day = min(daily_demand - allocated_qty, qty)
                # 分配當前 SIZE 的 QTY，滿足剩餘需求或耗盡 QTY
                qty_for_day = min(remaining_qty_needed, qty)
                if qty_for_day <= 0:
                    continue


                task_id = f"{pk}_{size}_{current_date.strftime('%Y%m%d')}"
                dedicated_machines, universal_machines = get_available_machines(model, Config.machines_data)

                # 檢查所有可用機器（專用 + 通用）
                machines_to_use = []
                for machine in dedicated_machines + universal_machines:
                    current_model = machine_current_model[machine]
                    hours_available = Config.DAILY_HOURS
                    if current_model and current_model != model:
                        hours_available -= Config.MOLD_CHANGE_HOURS
                    machine_capacity = calculate_machine_capacity(takt, hours_available)
                    if machine_capacity > 0:
                        machines_to_use.append(machine)

                if machines_to_use:
                    subtasks.append({
                        'PK': task_pk,
                        'parent_id': pk,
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

                    # 更新剩餘 QTY
                    pk_tasks[pk].loc[pk_tasks[pk]['PK'] == task_pk, 'QTY'] -= qty_for_day
                    if pk_tasks[pk].loc[pk_tasks[pk]['PK'] == task_pk, 'QTY'].iloc[0] <= 0:
                        pk_tasks[pk] = pk_tasks[pk][pk_tasks[pk]['PK'] != task_pk]

                    # 更新機器負載和模具
                    for machine in machines_to_use:
                        machine_load[machine] = machine_load.get(machine, 0) + qty_for_day / len(machines_to_use)
                        machine_current_model[machine] = model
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
            if qty > 0:
                dedicated_machines, universal_machines = get_available_machines(model, Config.machines_data)

                # 檢查所有可用機器（專用 + 通用）
                available_machines = []
                for machine in dedicated_machines + universal_machines:
                    current_model = machine_current_model[machine]
                    hours_available = Config.DAILY_HOURS
                    if current_model and current_model != model:
                        hours_available -= Config.MOLD_CHANGE_HOURS
                    machine_capacity = calculate_machine_capacity(takt, hours_available)
                    if machine_capacity > 0:
                        available_machines.append(machine)

                if not available_machines:
                    print(f"錯誤：延遲任務 {pk}_{size}（MODEL: {model}）無可用機器。")
                    available_machines = []

                subtasks.append({
                    'PK': task_pk,
                    'parent_id': pk,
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
            machine_schedules.append({
                'Machine': machine,
                'Date': workday,
                'Task ID': '',
                'PK': '',
                'parent_id': '',
                'GROUP': '',
                'STYLE': '',
                'SIZE': '',
                'MODEL': '',
                'QTY': 0,
                'Hours Used': 0,
                'Idle Hours': Config.DAILY_HOURS
            })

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
                    machine_capacity = calculate_machine_capacity(takt, Config.DAILY_HOURS - (
                        Config.MOLD_CHANGE_HOURS if machine_current_model[machine] != model else 0))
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
                        if schedule['Machine'] == machine and schedule['Date'].date() == date():
                            schedule.update({
                                'Task ID': task_id,
                                'PK': task_pk,
                                'parent_id': pk,
                                'GROUP': group,
                                'STYLE': style,
                                'SIZE': size,
                                'MODEL': model,
                                'QTY': qty_for_machine,
                                'Hours Used': min(machine_hours, Config.DAILY_HOURS),
                                'Idle Hours': max(Config.DAILY_HOURS - machine_hours, 0)
                            })
                            updated = True
                            print(
                                f"更新機器排程：{machine} 在 {date} 分配任務 {task_id}（MODEL: {model}, QTY: {qty_for_machine}）")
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

                if start_times:
                    results.append({
                        'Task ID': task_id,
                        'PK': task_pk,
                        'parent_id': pk,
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

    # 格式化日期
    results_df['Start Time'] = results_df['Start Time']  #.dt.strftime('%Y-%m-%d %H:%M')
    results_df['End Time'] = results_df['End Time']  #.dt.strftime('%Y-%m-%d %H:%M')
    results_df['Date'] = results_df['Date'] #.dt.strftime('%Y-%m-%d')
    results_df['DUE DATE'] = results_df['DUE DATE'] #.dt.strftime('%Y-%m-%d')
    machine_schedule_df['Date'] = machine_schedule_df['Date'] #.dt.strftime('%Y-%m-%d')

    # 檢查延遲任務
    late_tasks = results_df[pd.to_datetime(results_df['End Time']) > pd.to_datetime(results_df['DUE DATE'])]
    if not late_tasks.empty:
        print("\n以下任務未能在 DUE DATE 前完成：")
        print(late_tasks[['Task ID', 'PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE', 'End Time', 'DUE DATE']].to_string(index=False))
        late_tasks = late_tasks.copy()  # 保留原始值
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
# if kwargs 這一段要完整保留
# po_data,task_data,machines_data,HOLIDAYS
def APS_POCKET(**kwargs):
    if kwargs:
        Config.DAILY_HOURS = kwargs.get("DAILY_HOURS", 9)
        Config.MOLD_CHANGE_HOURS = kwargs.get("MOLD_CHANGE_HOURS", 4)
        Config.HOLIDAYS = kwargs.get("HOLIDAYS", [])

        Config.po_data = kwargs.get("PODATA", [])
        Config.task_data= kwargs.get("TASKDATA", [])
        Config.machines_data= kwargs.get("MCDATA", [])


    # 處理 PO 數據
    Config.po_data = Config.po_data[['PK', 'GROUP', 'STYLE', 'START DATE', 'DUE DATE', 'TAKT', 'DAILY DEMAND']].dropna(
        subset=['PK']).copy()
    if 'PK' not in Config.po_data.columns:
        Config.po_data['PK'] = [str(uuid.uuid4()) for _ in range(len(Config.po_data))]
    print(f"PO 工作表欄名：{Config.po_data.columns.tolist()}")

    # 處理 TASK 數據
    Config.task_data = Config.task_data[['PK', 'parent_id', 'GROUP','priority', 'STYLE', 'SIZE', 'MODEL', 'QTY']].dropna(
        subset=['PK', 'parent_id', 'SIZE', 'QTY']).copy()
    if 'PK' not in Config.task_data.columns:
        Config.task_data['PK'] = [str(uuid.uuid4()) for _ in range(len(Config.task_data))]
    if 'parent_id' not in Config.task_data.columns:
        # 假設 TASK 的 GROUP 和 STYLE 與 PO 匹配來分配 parent_id
        Config.task_data = Config.task_data.merge(Config.po_data[['GROUP', 'STYLE', 'PK']], on=['GROUP', 'STYLE'], how='left',
                                    suffixes=('', '_po'))
        Config.task_data['parent_id'] = Config.task_data['PK_po']
        Config.task_data = Config.task_data.drop(columns=['PK_po'])
    print(f"TASK 工作表欄名：{Config.task_data.columns.tolist()}")

    # 處理 Machines 數據

    Config.machines_data = Config.machines_data[['Machine', 'MODEL']].dropna(subset=['Machine']).copy()
    Config.machines_data['MODEL'] = Config.machines_data['MODEL'].fillna('').apply(lambda x: x.split(',') if x else [])
    print(f"Machines 工作表欄名：{Config.machines_data.columns.tolist()}")

    # 處理節假日
    holidays = Config.HOLIDAYS
    holidays = holidays['Holiday'].dropna().apply(
        lambda x: pd.to_datetime(x, errors='coerce', origin='1899-12-30', unit='D') if isinstance(x, (
            int, float)) else pd.to_datetime(x, errors='coerce')).dropna().tolist()
    #holidays = [h for h in Config.HOLIDAYS if h.year == 2025]  # 僅保留 2025 年的節假日
    print(f"有效節假日：{[h.strftime('%Y-%m-%d') for h in holidays]}")

    # 解析 PO 數據中的日期
    # print(Config.po_data, Config.task_data)
    # Config.po_data['START DATE'] = Config.po_data['START DATE'].apply(parse_date)
    # Config.po_data['DUE DATE'] = Config.po_data['DUE DATE'].apply(parse_date)
    Config.po_data.set_index('PK', inplace=True)

    # 檢查日期解析
    invalid_dates = Config.po_data[Config.po_data[['START DATE', 'DUE DATE']].isnull().any(axis=1)]
    if not invalid_dates.empty:
        print(f"警告：以下 PK 的 START DATE 或 DUE DATE 解析失敗：\n{invalid_dates[['START DATE', 'DUE DATE']].to_string()}")

    # 合併 PO 資訊到 TASK 數據
    print(Config.po_data,Config.task_data)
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

    # 檢查合併
    invalid_tasks = Config.task_data[Config.task_data[['START DATE', 'DUE DATE', 'TAKT', 'DAILY DEMAND']].isnull().any(axis=1)]
    if not invalid_tasks.empty:
        print(
            f"警告：以下任務缺少 START DATE, DUE DATE, TAKT 或 DAILY DEMAND：\n{invalid_tasks[['PK', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
        exit()  # 若合併失敗，終止程式

        # 檢查 MODEL 是否缺失
        invalid_models = Config.task_data[Config.task_data['MODEL'].isnull()]
        if not invalid_models.empty:
            print(f"錯誤：以下任務缺少 MODEL：\n{invalid_models[['PK', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
            exit()  # 若 MODEL 缺失，終止程式

        # 檢查 DUE DATE 是否可行
        for pk, task_group in Config.task_data.groupby('parent_id'):
            total_qty = task_group['QTY'].sum()
            start_date = task_group['START DATE'].min()
            due_date = task_group['DUE DATE'].min()
            daily_qty = task_group['DAILY DEMAND'].iloc[0]
            days_needed = int(np.ceil(total_qty / daily_qty))
            available_days = sum(is_workday(d, Config.HOLIDAYS) for d in pd.date_range(start=start_date, end=due_date, freq='D'))
            if days_needed > available_days:
                group = task_group['GROUP'].iloc[0]
                style = task_group['STYLE'].iloc[0]
                print(f"警告：PK {pk} 的 {group} {style} 任務（{total_qty} 件）無法在 {due_date.strftime('%Y-%m-%d')} 前完成，"
                      f"需要 {days_needed} 個工作日，僅有 {available_days} 個工作日可用。")

    # 運行分配
    results_df, machine_schedule_df, late_tasks_df = schedule_tasks()
    duration = get_duration(results_df)

    # 輸出結果
    print("\n=== 生產計劃 ===")
    if not results_df.empty:
        print(results_df[
                  ['Task ID', 'PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE', 'MODEL', 'QTY', 'Date', 'Assigned Machines',
                   'Start Time',
                   'End Time', 'DUE DATE', 'Hours Used']].to_string(index=False))
    print("\n=== 機器安排計劃 ===")
    if not machine_schedule_df.empty:
        print(machine_schedule_df[
                  ['Machine', 'Date', 'Task ID', 'PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE', 'MODEL', 'QTY',
                   'Hours Used',
                   'Idle Hours']].to_string(index=False))
    else:
        print("錯誤：機器安排計劃為空，請檢查機器分配邏輯。")

    return results_df, machine_schedule_df, late_tasks_df

if __name__ == "__main__":
    APS_POCKET()