#process_allocation_with_goal_switch_updated.py
import pandas as pd
import networkx as nx
import numpy as np
from collections import defaultdict
import random,logging
import matplotlib.pyplot as plt
from django.utils import timezone

logs = [['Result:']] # 用于存储执行期间的信息
# 1. Read process data from Excel
def read_process_data(file_path):
    """
    Read process data from Excel, including process name, predecessors, time, and required machine.
    Returns: Dictionary with process names as keys and details (time, predecessors, machine) as values.
    """
    df = pd.read_excel(file_path)
    df['Pre-process'] = df['Pre-process'].apply(lambda x: x.split(',') if isinstance(x, str) else [])
    df['Machine'] = df['Machine'].fillna('')
    processes = df.set_index('Process').to_dict('index')
    return processes

def read_process_df(df):
    df['Pre-process'] = df['Pre-process'].apply(lambda x: x.split(',') if isinstance(x, str) else [])
    df['Machine'] = df['Machine'].fillna('')
    processes = df.set_index('Process').to_dict('index')
    return processes

# 2. Build directed acyclic graph (DAG)
def build_dag(processes):
    """
    Build a DAG based on process precedence constraints.
    Args: Processes dictionary
    Returns: NetworkX DiGraph with nodes containing time and machine info.
    """
    print(processes)
    G = nx.DiGraph()
    for process, info in processes.items():
        G.add_node(process, time=info['IE'], machine=info['Machine'])
        for predecessor in info['Pre-process']:
            if predecessor.strip() and predecessor.strip() in processes:
                G.add_edge(predecessor.strip(), process,weight=info['IE'])
    try:
        if not nx.is_directed_acyclic_graph(G):
            cycles = list(nx.find_cycle(G, orientation='original'))
            print(f"Warning: Detected cycle in dependencies: {cycles}")
            logs.append(f"Warning: Detected cycle in dependencies: {cycles}")
            for u, v, _ in cycles:
                G.remove_edge(u, v)
                print(f"Removed edge {u} -> {v} to break cycle")
                logs.append(f"Removed edge {u} -> {v} to break cycle")

    except nx.NetworkXNoCycle:
        pass

    print("--- 分析 ---")
    description_text = ''
    independent_processes = [node for node, degree in G.in_degree() if degree == 0]
    print(f"OP START (NO PRE OP): {independent_processes}")
    # logs.append(f"OP START (NO PRE OP): {independent_processes}")
    description_text = f"OP START (DONNOT PRE OP): {independent_processes}\n"
    end_processes = [node for node, degree in G.out_degree() if degree == 0]
    print(f"OP END (DONNOT HAVE NEXT OP): {end_processes}")
    # logs.append(f"OP END (DONNOT HAVE NEXT OP): {end_processes}")
    description_text = description_text + f"OP END (DONNOT HAVE NEXT OP): {end_processes}\n"


    try:
        longest_path = nx.dag_longest_path(G)
        print(f"Longest path: {longest_path}")
        description_text = description_text + f"Longest path: {longest_path}\n"
        longest_path_length = nx.dag_longest_path_length(G)
        print(f"Longest path IE: {longest_path_length} ")
        description_text = description_text + f"Longest path IE: {longest_path_length} \n"
    except nx.NetworkXError as e:
        print(f"無法找到最長路徑: {e}。 (圖形可能包含循環，非 DAG)。")

    logs.append(description_text)
    return G


# 3. Check if process can be assigned to a workstation
def can_assign_to_station(G, process, assigned_processes):
    """
    Check if a process satisfies precedence constraints for assignment.
    Args: Graph, process, set of assigned processes
    Returns: Boolean indicating if assignment is possible
    """
    for pred in G.predecessors(process):
        if pred not in assigned_processes:
            return False
    return True


# 4. Assign processes to workstations (initial allocation)
def assign_workstations(G, cycle_time, optimization_goal='min_stations', all_processes=None):
    """
    Greedily assign processes to workstations to minimize stations or balance load.
    Args: Graph, cycle time, optimization goal, set of all processes
    Returns: List of workstations, each as (process list, total time, machine set)
    """
    topo_order = list(nx.topological_sort(G))
    workstations = []
    current_station = []
    current_time = 0
    current_machines = set()
    assigned_processes = set()

    for process in topo_order:
        process_time = G.nodes[process]['time']
        process_machine = G.nodes[process]['machine']

        # Set time check based on optimization goal
        time_check = (current_time + process_time <= cycle_time) if optimization_goal == 'balance_load' else True

        # Add strict constraint for min_stations to avoid single station
        if optimization_goal == 'min_stations':
            max_time = cycle_time * 1.2  # Allow slight overrun (20% above takt time)
            time_check = current_time + process_time <= max_time

        if time_check and can_assign_to_station(G, process, assigned_processes):
            if process_machine:
                current_machines.add(process_machine)
            current_station.append(process)
            current_time += process_time
            assigned_processes.add(process)
        else:
            if current_station:
                workstations.append((current_station, current_time, current_machines))
            assigned_processes.update(current_station)
            current_station = [process]
            current_time = process_time
            current_machines = {process_machine} if process_machine else set()
            assigned_processes.add(process)

    if current_station:
        workstations.append((current_station, current_time, current_machines))

    # Check for unassigned processes
    unassigned = set(all_processes) - assigned_processes
    if unassigned:
        print(f"Warning: Unassigned processes: {unassigned}")
        logs.append(f"Warning: Unassigned processes: {unassigned}")
        total_time = sum(G.nodes[p]['time'] for p in unassigned if p in G.nodes)
        machines = {G.nodes[p]['machine'] for p in unassigned if p in G.nodes and G.nodes[p]['machine']}
        workstations.append((list(unassigned), total_time, machines))
        assigned_processes.update(unassigned)

    return workstations


# 5. Optimize load balancing (using simulated annealing)
def balance_workstations(G, workstations, cycle_time, all_processes, max_iterations=500):
    """
    Optimize workstation load using simulated annealing to minimize time standard deviation.
    Args: Graph, workstations, cycle time, all processes, max iterations
    Returns: Optimized workstation list
    """

    def calculate_cost(workstations):
        times = [total_time for _, total_time, _ in workstations]
        assigned = set(proc for station, _, _ in workstations for proc in station)
        unassigned_penalty = 1000 * len(set(all_processes) - assigned)
        return np.std(times) + unassigned_penalty if times else unassigned_penalty

    best_workstations = workstations.copy()
    best_cost = calculate_cost(workstations)

    for _ in range(max_iterations):
        if len(workstations) < 2:
            break
        i, j = random.sample(range(len(workstations)), 2)
        if not workstations[i][0] or not workstations[j][0]:
            continue

        proc1 = random.choice(workstations[i][0])
        proc2 = random.choice(workstations[j][0])

        if not (nx.has_path(G, proc1, proc2) or nx.has_path(G, proc2, proc1)):
            new_workstations = [list(station) for station in workstations]
            new_workstations[i] = (new_workstations[i][0].copy(), new_workstations[i][1], new_workstations[i][2].copy())
            new_workstations[j] = (new_workstations[j][0].copy(), new_workstations[j][1], new_workstations[j][2].copy())

            new_workstations[i][0].remove(proc1)
            new_workstations[i][0].append(proc2)
            new_workstations[j][0].remove(proc2)
            new_workstations[j][0].append(proc1)

            for idx, (station, _, machines) in enumerate(new_workstations):
                total_time = sum(G.nodes[p]['time'] for p in station if p in G.nodes)
                new_machines = {G.nodes[p]['machine'] for p in station if p in G.nodes and G.nodes[p]['machine']}
                new_workstations[idx] = (station, total_time, new_machines)

            valid = all(total_time <= cycle_time for _, total_time, _ in new_workstations if total_time > 0)
            if valid:
                new_cost = calculate_cost(new_workstations)
                if new_cost < best_cost:
                    best_workstations = new_workstations
                    best_cost = new_cost

    return best_workstations


# 6. Print workstation assignments and balance rate
def print_workstations(workstations, all_processes, total_processing_time):
    """
    Print workstation assignments, including processes, total time, machines, and balance rate.
    Balance Rate = Total Processing Time / (Max Workstation Time * Number of Workstations)
    Args: Workstation list, set of all processes, total processing time
    """
    total_machines = set()
    assigned = set(proc for station, _, _ in workstations for proc in station)
    unassigned = set(all_processes) - assigned
    if unassigned:
        print(f"Warning: Unassigned processes: {unassigned}")
        logs.append(f"Warning: Unassigned processes: {unassigned}")
    max_time = max(total_time for _, total_time, _ in workstations) if workstations else 0
    num_stations = len(workstations)
    balance_rate = total_processing_time / (max_time * num_stations) if max_time > 0 and num_stations > 0 else 0

    for i, (processes, total_time, machines) in enumerate(workstations, 1):
        machines_str = ', '.join(machines) if machines else 'No specific machine'
        print(
            f"Workstation {i}: Processes = {processes}, Total Time = {total_time:.2f} minutes, Machines = {machines_str}")
        #logs.append(f"Workstation {i}: Processes = {processes}, Total Time = {total_time:.2f} minutes, Machines = {machines_str}")
        total_machines.update(machines)


    print(f"Total number of machine types used: {len(total_machines)}")
    logs.append(f"Total number of machine types used: {len(total_machines)}")
    print(
        f"Balance Rate: <b>{balance_rate:.4f}</b> (Max Time = {max_time:.2f} min, Stations = {num_stations}, Total Processing Time = {total_processing_time:.2f} min)")
    logs.append(f"Balance Rate: {balance_rate:.4f} (Max Time = {max_time:.2f} min, Stations = {num_stations}, Total Processing Time = {total_processing_time:.2f} min)")
    logs.append(f"Balance Rate: total_processing_time div (Max Time*Stations)")
# 7. Plot Gantt chart
def plot_gantt_chart(workstations, optimization_goal, cycle_time):
    """
    Plot a Gantt chart for workstation assignments, highlighting takt time violations.
    Args: Workstation list, optimization goal, cycle time
    """
    fig, ax = plt.subplots(figsize=(12, len(workstations)))
    for i, (processes, total_time, machines) in enumerate(workstations, 1):
        color = 'tab:red' if total_time > cycle_time else 'tab:blue'
        ax.broken_barh([(0, total_time)], (i - 0.4, 0.8), facecolors=color, edgecolors='black')
        machines_str = ', '.join(machines) if machines else 'No specific machine'
        ax.text(total_time + 0.1, i, f"Workstation {i}: {processes} ({machines_str})", fontsize=8)
    ax.axvline(x=cycle_time, color='r', linestyle='--', label=f'Takt Time ({cycle_time:.2f} min)')
    ax.set_ylim(0, len(workstations))
    ax.set_xlim(0, max(total_time for _, total_time, _ in workstations) + 1)
    ax.set_xlabel('Time (minutes)')
    ax.set_yticks(range(len(workstations)))
    ax.set_yticklabels([f'Workstation {i + 1}' for i in range(len(workstations))])
    ax.legend()
    plt.title(f'Production Line Workstation Allocation Gantt Chart ({optimization_goal})')
    plt.tight_layout()
    plt.show()


# 8. Main program
def main(df,optimization_goal='min_stations', cycle_time=None, desired_stations=None):
    logs.clear()  #这里LOGS 是全局变量，如果logs=[],会认为是局部变量
    """
    Main function to run the process allocation optimization.
    Args: Optimization goal, cycle time, desired number of stations
    """
    # file_path = 'flow.xlsx'
    default_cycle_time = 2  # Provided TAKT TIME

    # processes = read_process_data(file_path)
    processes = read_process_df(df)

    all_processes = set(processes.keys())

    # Validate total processing time
    total_processing_time = sum(processes[process]['IE'] for process in processes)
    print(f"Total processing time: {total_processing_time:.2f} minutes")

    # if abs(total_processing_time - ttltime) > 0.1:
    #     print(f"Warning: Total time differs from expected 17.67 minutes. Please verify 'process_data.xlsx'.")
    #     logs.append(f"Warning: Total time differs from expected 17.67 minutes.")

    G = build_dag(processes)


    if optimization_goal == 'min_stations' and desired_stations:
        cycle_time = total_processing_time / desired_stations if desired_stations else default_cycle_time
    else:
        cycle_time = cycle_time or default_cycle_time

    workstations = assign_workstations(G, cycle_time, optimization_goal, all_processes)

    if optimization_goal == 'balance_load':
        workstations = balance_workstations(G, workstations, cycle_time, all_processes)

    goal_str = 'Minimize Number of Workstations' if optimization_goal == 'min_stations' else 'Balance Workstation Load'
    print(f"Optimization Goal: {goal_str}")
    logs.append(f"Optimization Goal: {goal_str}")
    print(f"Actual Takt Time Used(total_time/stations): {cycle_time:.2f} minutes")
    logs.append(f"Actual Takt Time Used: {cycle_time:.2f} minutes")
    print_workstations(workstations, all_processes, total_processing_time)

    result_df = pd.DataFrame([
        {'Workstation': f'Workstation {i + 1}', 'Processes': ', '.join(processes), 'Total Time': total_time,
         'Machines': ', '.join(machines) if machines else 'No specific machine'}
        for i, (processes, total_time, machines) in enumerate(workstations)
    ])
    # result_df['Balance Rate'] = total_processing_time / (
    #             max(total_time for _, total_time, _ in workstations) * len(workstations)) if workstations else 0

    # result_df.to_excel(f'workstation_assignment_{optimization_goal}.xlsx', index=False)
    # print(f"Assignment results saved to 'workstation_assignment_{optimization_goal}.xlsx'")
    # logs.append(f"Assignment results saved to 'workstation_assignment_{optimization_goal}.xlsx'")
    # plot_gantt_chart(workstations, goal_str, cycle_time)
    return  result_df,logs


# if __name__ == '__main__':
#     main(optimization_goal='min_stations', desired_stations=13)
#     main(optimization_goal='balance_load', cycle_time=120)