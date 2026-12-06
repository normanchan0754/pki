import pandas as pd
import numpy as np


def assembly_line_balancing_with_options(tasks_data, cycle_time=None, max_machines=2,
                                         mode='min_stations', target_stations=None):
    # 創建數據框架
    df = pd.DataFrame(tasks_data, columns=['Task', 'Time', 'Predecessors', 'Machine'])
    total_task_time = df['Time'].sum()

    # 如果未提供cycle_time，根據模式計算初始值
    if cycle_time is None:
        if mode == 'optimize_takt':
            cycle_time = total_task_time / 2  # 初始估計，後續優化
        elif mode == 'fixed_stations' and target_stations:
            cycle_time = np.ceil(total_task_time / target_stations)
        else:
            cycle_time = total_task_time  # 初始最大值，後續調整

    def balance_line(ct):
        stations = []
        current_station = []
        current_machines = set()
        current_time = 0
        remaining_tasks = df.copy()

        while not remaining_tasks.empty:
            available_tasks = remaining_tasks[
                remaining_tasks['Predecessors'].apply(
                    lambda x: all(pred not in remaining_tasks['Task'].values
                                  for pred in x if pred != '')
                )
            ].copy()

            if available_tasks.empty and not remaining_tasks.empty:
                return None  # 不可行方案

            available_tasks = available_tasks.sort_values('Time', ascending=False)
            task_added = False

            for _, task in available_tasks.iterrows():
                new_machines = current_machines | {task['Machine']}
                if (current_time + task['Time'] <= ct and
                        len(new_machines) <= max_machines):
                    current_station.append(task['Task'])
                    current_machines = new_machines
                    current_time += task['Time']
                    remaining_tasks = remaining_tasks[remaining_tasks['Task'] != task['Task']]
                    task_added = True
                    break

            if not task_added and current_station:
                stations.append({
                    'Station': len(stations) + 1,
                    'Tasks': current_station.copy(),
                    'Machines': list(current_machines),
                    'Total_Time': current_time
                })
                current_station = []
                current_machines = set()
                current_time = 0
            elif remaining_tasks.empty:
                stations.append({
                    'Station': len(stations) + 1,
                    'Tasks': current_station.copy(),
                    'Machines': list(current_machines),
                    'Total_Time': current_time
                })

        return pd.DataFrame(stations)

    # 根據模式執行
    if mode == 'min_stations':
        # 二分搜尋找到最小工作站數所需的最小cycle_time
        left, right = max(df['Time']), total_task_time
        best_result = None
        while left <= right:
            mid = (left + right) // 2
            result = balance_line(mid)
            if result is not None:
                best_result = result
                right = mid - 1
            else:
                left = mid + 1
        final_result = best_result
        final_cycle_time = left

    elif mode == 'optimize_takt':
        # 優化takt time，找到最小的可行cycle_time
        left, right = max(df['Time']), total_task_time
        best_result = None
        while left <= right:
            mid = (left + right) // 2
            result = balance_line(mid)
            if result is not None:
                best_result = result
                right = mid - 1
            else:
                left = mid + 1
        final_result = best_result
        final_cycle_time = left

    elif mode == 'fixed_stations' and target_stations:
        # 指定工作站數，計算所需最小cycle_time
        min_ct = np.ceil(total_task_time / target_stations)
        final_result = balance_line(min_ct)
        if final_result is None or len(final_result) > target_stations:
            print(f"Cannot achieve {target_stations} stations with given constraints")
            return None
        final_cycle_time = min_ct

    else:
        # 默認使用提供的cycle_time
        final_result = balance_line(cycle_time)
        final_cycle_time = cycle_time

    if final_result is None:
        print("No feasible solution found")
        return None

    # 計算效率
    n_stations = len(final_result)
    line_efficiency = total_task_time / (n_stations * final_cycle_time) * 100

    print(f"Mode: {mode}")
    print(f"Cycle Time: {final_cycle_time}")
    print(f"Max Machines per Station: {max_machines}")
    print(f"\nWorkstation Assignment:")
    print(final_result)
    print(f"\nTotal Task Time: {total_task_time}")
    print(f"Number of Stations: {n_stations}")
    print(f"Line Efficiency: {line_efficiency:.2f}%")

    return final_result, final_cycle_time


# 示例數據
tasks_data = [
    ['A', 5, [''], 'M1'],
    ['B', 4, ['A'], 'M2'],
    ['C', 3, ['A'], 'M1'],
    ['D', 6, ['B'], 'M3'],
    ['E', 4, ['C'], 'M1'],
    ['F', 5, ['D', 'E'], 'M2'],
    ['G', 3, ['F'], 'M3']
]

# 測試不同模式
print("1. Minimize Stations:")
assembly_line_balancing_with_options(tasks_data, mode='min_stations')

print("\n2. Optimize TAKT Time:")
assembly_line_balancing_with_options(tasks_data, mode='optimize_takt')

print("\n3. Fixed Number of Stations (3):")
assembly_line_balancing_with_options(tasks_data, mode='fixed_stations', target_stations=3)