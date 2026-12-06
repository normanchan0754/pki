import pandas as pd
from datetime import datetime, timedelta
import numpy as np
import uuid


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


# 獲取下一個工作日
def get_next_workday(date, holidays):
    next_date = date
    while not is_workday(next_date, holidays):
        next_date += timedelta(days=1)
    return next_date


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
    if not dedicated_machines and not universal_machines:
        print(f"警告：MODEL {model} 無可用機器，檢查 machines_data 配置。")
    return dedicated_machines, universal_machines


# 任務分配函數
def schedule_tasks():
    subtasks = []
    model_first_machine = {}
    machine_load_balancer = {m: 0 for m in Config.machines_data['Machine']}
    machine_load = {row['Machine']: 0 for _, row in Config.machines_data.iterrows()}
    machine_current_model = {row['Machine']: None for _, row in Config.machines_data.iterrows()}
    machine_mold_changes = {row['Machine']: {} for _, row in Config.machines_data.iterrows()}
    mold_change_applied = {row['Machine']: {} for _, row in Config.machines_data.iterrows()}
    cumulative_qty = {pk: 0 for pk in Config.po_data.index}

    # 初始化
    all_machines = Config.machines_data['Machine'].tolist()
    # 使用 task_data['PROD_DATE'] 和 po_data['EARLYDAY_INT'] 計算日期範圍
    prod_dates = pd.to_datetime(Config.task_data['PROD_DATE']).dt.date
    early_days = pd.to_timedelta(Config.po_data['EARLYDAY_INT'], unit='D')
    # 合併 task_data 和 po_data 以獲取每個任務的 EARLYDAY_INT
    task_with_early = Config.task_data.merge(
        Config.po_data[['EARLYDAY_INT']],
        left_on='parent_id',
        right_index=True,
        how='left'
    )
    min_date = (pd.to_datetime(task_with_early['PROD_DATE']) - pd.to_timedelta(task_with_early['EARLYDAY_INT'],
                                                                               unit='D')).min().date()
    max_date = prod_dates.max()

    workdays = pd.date_range(start=min_date, end=max_date, freq='D')
    workdays = [d.date() for d in workdays if is_workday(d.date(), Config.HOLIDAYS)]

    machine_occupied_hours_df = pd.DataFrame({
        'Machine': [m for m in all_machines for _ in workdays],
        'Date': workdays * len(all_machines),
        'Hours': 0.0
    })

    # 原有機器計劃
    for _, row in Config.mc_plan_data.iterrows():
        machine = row['mc_text']
        date = pd.to_datetime(row['prod_date']).date()
        hours_used = row['hours_float']
        model = row['model_text']
        qty = row['qty_int']
        if pd.isna(date):
            continue
        machine_load[machine] = machine_load.get(machine, 0) + qty
        machine_current_model[machine] = model
        mask = (machine_occupied_hours_df['Machine'] == machine) & (machine_occupied_hours_df['Date'] == date)
        if mask.any():
            machine_occupied_hours_df.loc[mask, 'Hours'] += hours_used

    # 按PROD_DATE計算每日需求
    daily_demands = Config.task_data.groupby(['parent_id', 'PROD_DATE'])['QTY'].sum().reset_index()
    daily_demands['PROD_DATE'] = pd.to_datetime(daily_demands['PROD_DATE']).dt.date

    pk_model_tasks = {}
    for pk in Config.po_data.index:
        pk_tasks = Config.task_data[Config.task_data['parent_id'] == pk].copy()
        for model in pk_tasks['MODEL'].unique():
            model_tasks = pk_tasks[pk_tasks['MODEL'] == model]
            model_tasks = model_tasks.sort_values(by='priority', ascending=True)
            if not model_tasks.empty:
                pk_model_tasks[(pk, model)] = model_tasks

    # 按PROD_DATE進行排程
    current_date = min_date
    while current_date <= max_date:
        if not is_workday(current_date, Config.HOLIDAYS):
            current_date += timedelta(days=1)
            continue

        # 獲取當天所有任務
        daily_tasks = daily_demands[daily_demands['PROD_DATE'] == current_date]
        if daily_tasks.empty:
            current_date += timedelta(days=1)
            continue

        pk_model_scores = []
        for (pk, model) in pk_model_tasks:
            if pk_model_tasks[(pk, model)].empty:
                continue
            size = pk_model_tasks[(pk, model)]['SIZE'].iloc[0]
            if current_date not in pd.to_datetime(pk_model_tasks[(pk, model)]['PROD_DATE']).dt.date.values:
                continue
            pk_model_scores.append((pk, model))

        pk_model_scores.sort(key=lambda x: pk_model_tasks[x]['priority'].min())

        daily_total_allocated = {pk: 0 for pk in Config.po_data.index}

        for pk, model in pk_model_scores:
            if pk_model_tasks[(pk, model)].empty:
                continue

            size = pk_model_tasks[(pk, model)]['SIZE'].iloc[0]
            daily_demand = daily_demands[
                (daily_demands['parent_id'] == pk) &
                (daily_demands['PROD_DATE'] == current_date)
                ]['QTY'].iloc[0] if not daily_demands[
                (daily_demands['parent_id'] == pk) &
                (daily_demands['PROD_DATE'] == current_date)
                ].empty else 0

            remaining_tasks = pk_model_tasks[(pk, model)]
            for _, task_row in remaining_tasks.iterrows():
                if pd.to_datetime(task_row['PROD_DATE']).date() != current_date:
                    continue

                task_pk = task_row['PK']
                size = task_row['SIZE']
                qty = task_row['QTY']
                takt = task_row['TAKT']
                group = task_row['GROUP']
                style = task_row['STYLE']
                podetail_id = task_row['PK']

                remaining_qty_needed = qty
                if remaining_qty_needed <= 0:
                    continue

                task_id = f"{pk}_{size}_{current_date.strftime('%Y%m%d')}"
                dedicated_machines, universal_machines = get_available_machines(model, Config.machines_data)
                machines_to_use = []
                machines_to_use.extend(sorted(
                    dedicated_machines,
                    key=lambda m: (
                        0 if machine_current_model[m] == model else 1,
                        machine_load_balancer.get(m, 0)
                    )
                ))
                if model in model_first_machine:
                    first_machine = model_first_machine[model]
                    if first_machine in universal_machines:
                        machines_to_use.append(first_machine)
                        universal_machines.remove(first_machine)
                if universal_machines:
                    available_universal = sorted(
                        universal_machines,
                        key=lambda m: (
                            0 if machine_current_model[m] == model else 1,
                            machine_load_balancer.get(m, 0),
                            -machine_occupied_hours_df[
                                (machine_occupied_hours_df['Machine'] == m) &
                                (machine_occupied_hours_df['Date'] == current_date)
                                ]['Hours'].iloc[0] if (
                                    (machine_occupied_hours_df['Machine'] == m) &
                                    (machine_occupied_hours_df['Date'] == current_date)
                            ).any() else 0
                        )
                    )
                    machines_to_use.append(available_universal[0])
                    universal_machines.remove(available_universal[0])
                    machines_to_use.extend(universal_machines)

                if machines_to_use:
                    remaining_qty_for_day = min(remaining_qty_needed, daily_demand - daily_total_allocated[pk])
                    if remaining_qty_for_day <= 0:
                        print(f"當天 {current_date} 已達 DAILY DEMAND 限制，跳過 SIZE {size}")
                        continue

                    assigned_model_machines = [
                        m for m in machine_current_model
                        if machine_current_model[m] == model and m in machines_to_use and
                           (machine_occupied_hours_df[
                                (machine_occupied_hours_df['Machine'] == m) &
                                (machine_occupied_hours_df['Date'] == current_date)
                                ]['Hours'].iloc[0] < Config.DAILY_HOURS)
                    ]
                    if assigned_model_machines:
                        machines_to_use = [assigned_model_machines[0]]

                    for machine in machines_to_use:
                        if 'unavailable_dates' in Config.machines_data.columns and current_date.strftime('%Y-%m-%d') in \
                                Config.machines_data[Config.machines_data['Machine'] == machine][
                                    'unavailable_dates'].iloc[0]:
                            print(f"機器 {machine} 在 {current_date} 不可用，跳過。")
                            continue
                        mask = (machine_occupied_hours_df['Machine'] == machine) & (
                                machine_occupied_hours_df['Date'] == current_date)
                        if not mask.any():
                            print(
                                f"錯誤：機器 {machine} 在 {current_date} 無佔用記錄，跳過分配（任務：{task_id}, SIZE: {size}, MODEL: {model}）。")
                            continue
                        occupied_hours = machine_occupied_hours_df.loc[mask, 'Hours'].iloc[0]
                        hours_available = Config.DAILY_HOURS - occupied_hours
                        mold_change = machine_current_model[machine] != model and machine_current_model[
                            machine] is not None
                        if mold_change:
                            if not mold_change_applied[machine].get(current_date, False):
                                hours_available -= Config.MOLD_CHANGE_HOURS
                                mold_change_applied[machine][current_date] = True
                            machine_mold_changes[machine][current_date] = machine_mold_changes[machine].get(
                                current_date, 0) + 1
                        machine_capacity = calculate_machine_capacity(takt, hours_available)
                        machine_qty = min(remaining_qty_for_day, machine_capacity)

                        if machine_qty <= 0:
                            print(f"機器 {machine} 在 {current_date} 產能不足（machine_qty={machine_qty}），嘗試其他機器。")
                            continue

                        if model not in model_first_machine and machine in universal_machines:
                            model_first_machine[model] = machine

                        cumulative_qty[pk] += machine_qty
                        machine_hours = (machine_qty * takt) / 3600
                        if mold_change:
                            machine_hours += Config.MOLD_CHANGE_HOURS

                        subtasks.append({
                            'PK': task_pk,
                            'parent_id': pk,
                            'podetail_id': podetail_id,
                            'GROUP': group,
                            'STYLE': style,
                            'SIZE': size,
                            'QTY': machine_qty,
                            'Date': current_date,
                            'Assigned Machines': [machine],
                            'Task ID': task_id,
                            'Hours Used': machine_hours,
                            'TAKT': takt,
                            'MODEL': model,
                            'PROD_DATE': current_date
                        })
                        machine_load[machine] = machine_load.get(machine, 0) + machine_qty
                        machine_load_balancer[machine] = machine_load_balancer.get(machine, 0) + machine_qty
                        machine_current_model[machine] = model
                        mask = (machine_occupied_hours_df['Machine'] == machine) & (
                                machine_occupied_hours_df['Date'] == current_date)
                        machine_occupied_hours_df.loc[mask, 'Hours'] += min(machine_hours,
                                                                            Config.DAILY_HOURS - occupied_hours)

                        remaining_qty_for_day -= machine_qty
                        remaining_qty_needed -= machine_qty
                        daily_total_allocated[pk] += machine_qty
                        if remaining_qty_for_day <= 0:
                            break

                    pk_model_tasks[(pk, model)].loc[pk_model_tasks[(pk, model)]['PK'] == task_pk, 'QTY'] -= (
                            qty - remaining_qty_needed)
                    if pk_model_tasks[(pk, model)].loc[pk_model_tasks[(pk, model)]['PK'] == task_pk, 'QTY'].iloc[
                        0] <= 0:
                        pk_model_tasks[(pk, model)] = pk_model_tasks[(pk, model)][
                            pk_model_tasks[(pk, model)]['PK'] != task_pk]
                    if remaining_qty_needed > 0:
                        break
                else:
                    print(f"錯誤：PK {pk} 的 {group} {style}（SIZE: {size}, MODEL: {model}）在 {current_date} 無可用機器，跳過分配。")

        current_date += timedelta(days=1)

    subtasks_df = pd.DataFrame(subtasks)
    if subtasks_df.empty:
        print("錯誤：無法生成子任務。")
        return pd.DataFrame(), pd.DataFrame()

    # 驗證 QTY 總和
    for pk in Config.po_data.index:
        expected_qty = Config.task_data[Config.task_data['parent_id'] == pk]['QTY'].sum()
        actual_qty = subtasks_df[subtasks_df['parent_id'] == pk]['QTY'].sum()
        if expected_qty != actual_qty:
            print(f"錯誤：PK {pk} 的總分配量 {actual_qty} pcs 不等於預期 {expected_qty} pcs。")

    # 生成機器排程
    min_date = subtasks_df['Date'].min()
    max_date = subtasks_df['PROD_DATE'].max()
    all_dates = pd.date_range(start=min_date, end=max_date, freq='D')
    workdays = [d.date() for d in all_dates if is_workday(d.date(), Config.HOLIDAYS)]

    machine_schedules = []
    for _, row in Config.mc_plan_data.iterrows():
        machine = row['mc_text']
        date = pd.to_datetime(row['prod_date']).date()
        if pd.isna(date):
            print(f"警告：mc_plan 記錄的 prod_date 無效：{row}")
            continue
        if date in workdays:
            machine_schedules.append({
                'Machine': machine,
                'Date': date,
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
                'Idle Hours': row['idle_float'],
                'Mold_Change': False,
                'Previous_Model': None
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
                    start_time = get_next_workday(max(machine_availability[machine], date), Config.HOLIDAYS)
                    mask = (machine_occupied_hours_df['Machine'] == machine) & (
                            machine_occupied_hours_df['Date'] == start_time)
                    if not mask.any():
                        print(f"錯誤：機器 {machine} 在 {start_time} 無佔用記錄，跳過分配（任務：{task_id}, SIZE: {size}, MODEL: {model}）。")
                        continue
                    occupied_hours = machine_occupied_hours_df.loc[mask, 'Hours'].iloc[0]
                    hours_available = Config.DAILY_HOURS - occupied_hours
                    mold_change = machine_current_model[machine] != model and machine_current_model[machine] is not None
                    if mold_change:
                        if not mold_change_applied[machine].get(start_time, False):
                            hours_available -= Config.MOLD_CHANGE_HOURS
                            mold_change_applied[machine][start_time] = True
                    machine_capacity = calculate_machine_capacity(takt, hours_available)

                    machine_hours = (qty * takt) / 3600
                    if mold_change:
                        machine_hours += Config.MOLD_CHANGE_HOURS

                    machine_schedules.append({
                        'Machine': machine,
                        'Date': date,
                        'Task ID': task_id,
                        'PK': task_pk,
                        'parent_id': pk,
                        'podetail_id': podetail_id,
                        'GROUP': group,
                        'STYLE': style,
                        'SIZE': size,
                        'MODEL': model,
                        'QTY': row['QTY'],
                        'Hours Used': min(machine_hours, Config.DAILY_HOURS),
                        'Idle Hours': max(Config.DAILY_HOURS - machine_hours, 0),
                        'Mold_Change': mold_change,
                        'Previous_Model': machine_current_model[machine] if mold_change else None
                    })

                    days_needed = int(np.ceil(machine_hours / Config.DAILY_HOURS))
                    end_time = start_time + timedelta(days=days_needed)
                    end_time = get_next_workday(end_time, Config.HOLIDAYS)

                    assigned_machines.append(machine)
                    start_times.append(start_time)
                    end_times.append(end_time)
                    machine_availability[machine] = end_time
                    machine_current_model[machine] = model
                    remaining_qty -= row['QTY']
                    mask = (machine_occupied_hours_df['Machine'] == machine) & (
                            machine_occupied_hours_df['Date'] == start_time)
                    machine_occupied_hours_df.loc[mask, 'Hours'] += min(machine_hours,
                                                                        Config.DAILY_HOURS - occupied_hours)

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
                        'Hours Used': min(hours_used, Config.DAILY_HOURS),
                        'MODEL': model,
                        'PROD_DATE': date
                    })

    results_df = pd.DataFrame(results)
    machine_schedule_df = pd.DataFrame(machine_schedules)
    if results_df.empty:
        print("錯誤：無法生成排單結果。")
        return pd.DataFrame(), pd.DataFrame()
    if machine_schedule_df.empty:
        print("錯誤：機器排程數據為空，無法生成 Machine_Schedule。")
        return results_df, pd.DataFrame()

    pivot_df = machine_schedule_df[machine_schedule_df['QTY'] > 0].pivot_table(
        index=['Machine', 'Task ID', 'STYLE', 'SIZE', 'MODEL'],
        columns='Date',
        values='QTY',
        fill_value='',
        aggfunc='sum'
    ).reset_index()
    pivot_df['總計'] = pivot_df.iloc[:, 5:].sum(axis=1, numeric_only=True)

    for machine, changes in machine_mold_changes.items():
        total_changes = sum(changes.values())
        if total_changes > 0:
            print(f"\n機器 {machine} 模具更換次數：{total_changes}")
            for date, count in changes.items():
                print(f"  {date.strftime('%Y-%m-%d')}：{count} 次")

    for size in results_df['SIZE'].unique():
        total_qty = results_df[results_df['SIZE'] == size]['QTY'].sum()
        expected_qty = Config.task_data[Config.task_data['SIZE'] == size]['QTY'].iloc[0]
        print(f"SIZE {size} 總分配量：{total_qty} pcs，預期：{expected_qty} pcs")

    for df in [results_df, machine_schedule_df]:
        for col in ['Date', 'Start Time', 'End Time', 'PROD_DATE']:
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors='coerce').dt.date


    return results_df, machine_schedule_df


# 計算總工期
def get_duration(results_df):
    if results_df.empty:
        return 0
    duration = (pd.to_datetime(results_df['End Time']).max() - pd.to_datetime(results_df['Start Time']).min()).days
    print(f"\n總工期：{duration} 天")
    return duration


# 主程序
def APS_MACHINE(**kwargs):
    if kwargs:
        Config.DAILY_HOURS = kwargs.get("DAILY_HOURS", 9)
        Config.MOLD_CHANGE_HOURS = kwargs.get("MOLD_CHANGE_HOURS", 4)
        Config.HOLIDAYS = kwargs.get("HOLIDAYS", [])
        Config.po_data = kwargs.get("PODATA", [])
        Config.task_data = kwargs.get("TASKDATA", [])
        Config.machines_data = kwargs.get("MCDATA", [])
        Config.mc_plan_data = kwargs.get("MCPLAN", [])

    Config.po_data = Config.po_data[['PK', 'EARLYDAY_INT', 'TAKT']].dropna(subset=['PK']).copy()
    if 'PK' not in Config.po_data.columns:
        Config.po_data['PK'] = [str(uuid.uuid4()) for _ in range(len(Config.po_data))]

    Config.task_data = Config.task_data[
        ['PK', 'parent_id', 'GROUP', 'priority', 'STYLE', 'SIZE', 'MODEL', 'QTY', 'PROD_DATE']].dropna(
        subset=['PK', 'parent_id', 'SIZE', 'QTY', 'PROD_DATE']).copy()
    Config.task_data['PROD_DATE'] = pd.to_datetime(Config.task_data['PROD_DATE']).dt.date

    if 'PK' not in Config.task_data.columns:
        Config.task_data['PK'] = [str(uuid.uuid4()) for _ in range(len(Config.task_data))]
    if 'parent_id' not in Config.task_data.columns:
        Config.task_data = Config.task_data.merge(Config.po_data[['PK']], on=['PK'], how='left', suffixes=('', '_po'))
        Config.task_data['parent_id'] = Config.task_data['PK_po']
        Config.task_data = Config.task_data.drop(columns=['PK_po'])

    invalid_models = Config.task_data[Config.task_data['MODEL'].isna()]
    if not invalid_models.empty:
        print(
            f"錯誤：以下任務的 MODEL 無效：\n{invalid_models[['PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
        exit()

    invalid_dates = Config.task_data[Config.task_data['PROD_DATE'].isna()]
    if not invalid_dates.empty:
        print(
            f"錯誤：以下任務的 PROD_DATE 無效：\n{invalid_dates[['PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
        exit()

    Config.machines_data = Config.machines_data[['Machine', 'MODEL']].dropna(subset=['Machine']).copy()
    Config.machines_data['MODEL'] = Config.machines_data['MODEL'].fillna('').apply(lambda x: x.split(',') if x else [])

    Config.mc_plan_data = Config.mc_plan_data[[
        'pomaster_id', 'podetail_id', 'mc_text', 'prod_date', 'task_id', 'group_text',
        'style_text', 'size_text', 'model_text', 'qty_int', 'hours_float', 'idle_float'
    ]].copy()
    Config.mc_plan_data['prod_date'] = pd.to_datetime(Config.mc_plan_data['prod_date']).dt.date

    holidays = Config.HOLIDAYS
    holidays = pd.DataFrame(holidays).get('Holiday', pd.Series([])).dropna().apply(
        lambda x: pd.to_datetime(x, errors='coerce', origin='1899-12-30', unit='D').date() if isinstance(x, (
            int, float)) else pd.to_datetime(x, errors='coerce').date()
    ).dropna().tolist()

    Config.po_data.set_index('PK', inplace=True)

    Config.task_data = Config.task_data.merge(
        Config.po_data[['TAKT']].reset_index(),
        left_on='parent_id',
        right_on='PK',
        how='left',
        suffixes=('', '_po')
    )
    Config.task_data = Config.task_data.rename(columns={'TAKT': 'TAKT'}).drop(columns=['PK_po'])

    invalid_tasks = Config.task_data[Config.task_data[['TAKT', 'PROD_DATE']].isnull().any(axis=1)]
    if not invalid_tasks.empty:
        print(f"警告：以下任務缺少 TAKT 或 PROD_DATE：\n{invalid_tasks[['PK', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
        exit()
    ##################### 重点 ####################################
    results_df, machine_schedule_df = schedule_tasks()
    ##################### 重点 ####################################

    #duration = get_duration(results_df)

    print("\n=== 生產計劃 ===")
    if not results_df.empty:
        print(results_df[
                  ['Task ID', 'PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE', 'MODEL', 'QTY', 'Date', 'Assigned Machines',
                   'Start Time', 'End Time', 'Hours Used']].to_string(index=False))
    print("\n=== 機器安排計劃 ===")
    if not machine_schedule_df.empty:
        print(machine_schedule_df[
                  ['Machine', 'Date', 'Task ID', 'PK', 'parent_id', 'podetail_id', 'GROUP', 'STYLE', 'SIZE', 'MODEL',
                   'QTY', 'Hours Used', 'Idle Hours', 'Mold_Change', 'Previous_Model']].to_string(index=False))
    else:
        print("錯誤：機器安排計劃為空，請檢查機器分配邏輯。")

    return results_df, machine_schedule_df


if __name__ == "__main__":
    APS_POCKET()