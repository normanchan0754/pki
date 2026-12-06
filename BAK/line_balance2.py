import pandas as pd
import numpy as np
from random import shuffle, randint, choice, uniform
from copy import deepcopy


# 遺傳算法實現裝配線平衡
def genetic_algorithm_assembly_line(tasks_data, cycle_time=None, max_machines=2,
                                    mode='min_stations', target_stations=None,
                                    population_size=50, generations=100, mutation_rate=0.1):
    # 創建數據框架
    df = pd.DataFrame(tasks_data, columns=['Task', 'Time', 'Predecessors', 'Machine'])
    total_task_time = df['Time'].sum()
    tasks = df.to_dict('records')
    n_tasks = len(tasks)

    # 初始cycle_time處理
    if cycle_time is None:
        if mode == 'optimize_takt':
            cycle_time = total_task_time / 2
        elif mode == 'fixed_stations' and target_stations:
            cycle_time = np.ceil(total_task_time / target_stations)
        else:
            cycle_time = total_task_time

    # 檢查前置任務是否滿足
    def is_valid_sequence(seq):
        assigned = set()
        for task_idx in seq:
            task = tasks[task_idx]
            if any(pred not in assigned for pred in task['Predecessors'] if pred != ''):
                return False
            assigned.add(task['Task'])
        return True

    # 分配任務到工作站
    def assign_to_stations(seq, ct):
        stations = []
        current_station = []
        current_machines = set()
        current_time = 0

        for task_idx in seq:
            task = tasks[task_idx]
            new_machines = current_machines | {task['Machine']}
            if (current_time + task['Time'] <= ct and len(new_machines) <= max_machines):
                current_station.append(task['Task'])
                current_machines = new_machines
                current_time += task['Time']
            else:
                stations.append({
                    'Tasks': current_station,
                    'Machines': list(current_machines),
                    'Total_Time': current_time
                })
                current_station = [task['Task']]
                current_machines = {task['Machine']}
                current_time = task['Time']

        if current_station:
            stations.append({
                'Tasks': current_station,
                'Machines': list(current_machines),
                'Total_Time': current_time
            })
        return stations

    # 適應度函數
    def fitness(individual, ct):
        if not is_valid_sequence(individual):
            return float('inf')  # 無效序列給予極大懲罰

        stations = assign_to_stations(individual, ct)
        n_stations = len(stations)

        if mode == 'min_stations':
            return n_stations
        elif mode == 'optimize_takt':
            max_time = max(station['Total_Time'] for station in stations)
            return max_time  # 最小化最大站點時間
        elif mode == 'fixed_stations' and target_stations:
            if n_stations <= target_stations:
                return 0  # 可行解
            return (n_stations - target_stations) * 1000  # 超出目標站數的懲罰
        return n_stations

    # 初始化種群
    def generate_individual():
        seq = list(range(n_tasks))
        shuffle(seq)
        while not is_valid_sequence(seq):  # 確保初始解有效
            shuffle(seq)
        return seq

    population = [generate_individual() for _ in range(population_size)]

    # 選擇操作（錦標賽選擇）
    def tournament_selection(pop, k=3):
        tournament = [choice(pop) for _ in range(k)]
        return min(tournament, key=lambda ind: fitness(ind, cycle_time))

    # 交叉操作（部分映射交叉PMX）
    def crossover(parent1, parent2):
        size = len(parent1)
        # 分步生成p1和p2
        p1 = randint(0, size - 2)
        p2 = randint(p1 + 1, size - 1)
        child = [-1] * size
        child[p1:p2] = parent1[p1:p2]

        for i in range(size):
            if i < p1 or i >= p2:
                val = parent2[i]
                while val in child:
                    val = parent2[parent1.index(val)]
                child[i] = val
        return child

    # 變異操作（交換變異）
    def mutate(individual):
        if uniform(0, 1) < mutation_rate:
            i, j = randint(0, n_tasks - 1), randint(0, n_tasks - 1)
            individual[i], individual[j] = individual[j], individual[i]
        return individual

    # 主循環
    best_solution = None
    best_fitness = float('inf')

    for gen in range(generations):
        new_population = []

        # 保留精英
        elite = min(population, key=lambda ind: fitness(ind, cycle_time))
        new_population.append(elite)

        # 生成新個體
        while len(new_population) < population_size:
            parent1 = tournament_selection(population)
            parent2 = tournament_selection(population)
            child = crossover(parent1, parent2)
            child = mutate(child)
            if is_valid_sequence(child):  # 只保留有效解
                new_population.append(child)

        population = new_population[:population_size]

        # 更新最佳解
        current_best = min(population, key=lambda ind: fitness(ind, cycle_time))
        current_fitness = fitness(current_best, cycle_time)
        if current_fitness < best_fitness:
            best_solution = current_best
            best_fitness = current_fitness

    # 最終分配
    if mode == 'optimize_takt':
        # 優化takt time時，使用二分搜尋找到最小cycle_time
        left, right = max(df['Time']), total_task_time
        best_result = None
        while left <= right:
            mid = (left + right) // 2
            stations = assign_to_stations(best_solution, mid)
            if len(stations) <= n_tasks:  # 可行
                best_result = stations
                right = mid - 1
            else:
                left = mid + 1
        final_cycle_time = left
    else:
        final_cycle_time = cycle_time
        best_result = assign_to_stations(best_solution, cycle_time)

    # 轉換結果
    result_df = pd.DataFrame(best_result)
    result_df['Station'] = range(1, len(result_df) + 1)

    # 計算效率
    n_stations = len(result_df)
    line_efficiency = total_task_time / (n_stations * final_cycle_time) * 100

    print(f"Mode: {mode}")
    print(f"Cycle Time: {final_cycle_time}")
    print(f"Max Machines per Station: {max_machines}")
    print(f"\nWorkstation Assignment:")
    print(result_df[['Station', 'Tasks', 'Machines', 'Total_Time']])
    print(f"\nTotal Task Time: {total_task_time}")
    print(f"Number of Stations: {n_stations}")
    print(f"Line Efficiency: {line_efficiency:.2f}%")

    return result_df, final_cycle_time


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
genetic_algorithm_assembly_line(tasks_data, mode='min_stations')

print("\n2. Optimize TAKT Time:")
genetic_algorithm_assembly_line(tasks_data, mode='optimize_takt')

print("\n3. Fixed Number of Stations (3):")
genetic_algorithm_assembly_line(tasks_data, mode='fixed_stations', target_stations=3)