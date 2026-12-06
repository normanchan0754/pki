from django.shortcuts import render
from django.http import JsonResponse, HttpResponse,StreamingHttpResponse
from django.views.decorators.csrf import csrf_protect, csrf_exempt
import json,io, os
import numpy as np
from .models import GraphModel
import pandas as pd
from django.views.decorators.http import require_POST  # 确保只接受 POST 请求
from django.conf import settings
from  .myunit import *
import networkx as nx
import matplotlib

def gen_pos(df):
    matplotlib.use('Agg')
    required_columns = ['Process', 'Pre-process', 'Name', 'Machine', 'IE']
    if not all(col in df.columns for col in required_columns):
        raise ValueError("Excel 檔案 'Operations' 表單缺少一個或多個必要欄位：" + ", ".join(required_columns))

    # Replace NaN or empty values in '前序工序ID' with '無'
    df['Pre-process'] = df['Pre-process'].fillna('NONE')
    G = nx.DiGraph()
    for index, row in df.iterrows():
        process_id = row['Process']
        process_name = row['Name']
        G.add_node(process_id, display_name=process_name)

    for index, row in df.iterrows():
        process_id = row['Process']
        predecessors_str = row['Pre-process']
        Duration = row['IE']

        if predecessors_str != 'NONE':
            predecessors = [p.strip() for p in predecessors_str.split(',')]
            for pred_id in predecessors:
                if pred_id in G:
                    G.add_edge(pred_id, process_id, weight=Duration)

    print("--- 圖形分析 ---")
    description_text = ''
    independent_processes = [node for node, degree in G.in_degree() if degree == 0]
    print(f"OP START (NO PRE OP): {independent_processes}")
    description_text = f"OP END (DONNOT PRE OP): {independent_processes}\n"
    end_processes = [node for node, degree in G.out_degree() if degree == 0]
    print(f"OP END (DONNOT HAVE NEXT OP): {end_processes}")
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

    try:
        # Use nx_agraph.graphviz_layout for a hierarchical layout
        pos = nx.nx_agraph.graphviz_layout(G, prog='dot', args='-Grankdir=LR')
    except ImportError:
        print("未安裝 pygraphviz。回退到 spring_layout。")
        pos = nx.spring_layout(G, seed=50, k=1.5)
    except Exception as e:
        print(f"使用 graphviz_layout 時出錯: {e}。回退到 spring_layout。")
        pos = nx.spring_layout(G, seed=50, k=1.5)
    return pos

def node_view(request):
    # graph = GraphModel.objects.last()
    # return JsonResponse({
    #     'status': 'success',
    #     'graph_data': graph.graph_data if graph else {}
    # })
    return render(request, 'lean/op_list.html')


@csrf_exempt
def node_save(request):
    if request.content_type != 'application/json':
        return JsonResponse({'message': '请求的Content-Type必须是application/json。'}, status=400)

    if request.method == 'POST':
        try:
            # 从 request.body 读取原始 JSON 字符串
            request_body_json = json.loads(request.body)
            graphjson = request_body_json.get('graphData')
            relationships_data = request_body_json.get('relationships')

            return JsonResponse({
                'status': 'success',
                'message': '数据已成功处理',
                'graph': graph_data,
                'relationships': relationships_data  # 将原始输入也返回，以供前端使用
            })
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': '无效的 JSON 数据'}, status=400)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': f'服务器处理错误: {str(e)}'}, status=500)
    return JsonResponse({'status': 'error', 'message': '只接受 POST 请求'}, status=405)

@csrf_exempt
def node_save1(request):
    if request.content_type != 'application/json':
        return JsonResponse({'message': '请求的Content-Type必须是application/json。'}, status=400)

    if request.method == 'POST':
        try:
            # 从 request.body 读取原始 JSON 字符串
            request_body_json = json.loads(request.body)

            # 提取 graphData 和 Relationships
            process_data= request_body_json.get('process_data')
            style= request_body_json.get('style')
            graph_data = request_body_json.get('graphData')
            relationships_data = request_body_json.get('relationships')
            #GraphModel.objects.create(graph_data=graph_data)

            # 将字典的键作为 'Process' 列，值作为其他列
            df = pd.DataFrame.from_dict(process_data, orient='index', columns=['Name', 'Machine', 'IE'])
            df.index.name = 'Process'  # 将索引列命名为 'Process'
            df.reset_index(inplace=True)  # 将索引变成列
            rows = []
            for process, pre_processes in relationships_data.items():
                pre_process = ', '.join(pre_processes)
                rows.append({'Process': process, 'Pre-process': pre_process})
            # Create DataFrame
            df_Pre = pd.DataFrame(rows)

            df = pd.merge(df, df_Pre, on=['Process'], how='left')


            # 这里一定要这样转换
            jsonstr = json.dumps(graph_data)
            df_jon = pd.DataFrame({
                'JSON_str': [jsonstr]
            })

            resultfile = os.path.join(settings.MEDIA_ROOT, 'files', 'styleflow.xlsx')
            outputname='flow.xlsx'
            writer = pd.ExcelWriter(resultfile, engine='openpyxl')
            # with pd.ExcelWriter(resultfile, engine='xlsxwriter',mode='a') as writer:
            df.to_excel(writer, sheet_name=style, index=False)  # index=False 避免写入 Pandas 自动生成的索引列
            df_jon.to_excel(writer, sheet_name='JSON', index=False)
            writer.close()

            response = StreamingHttpResponse(readFile(resultfile))
            response['Content-Type'] = 'application/octet-stream'
            response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
            return response
            # return JsonResponse({'status': 'success', 'message': 'Workflow saved!'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    return JsonResponse({'status': 'error', 'message': 'Invalid request'}, status=400)

def node_list(request):
    graph = GraphModel.objects.last()
    initial_graph_json = json.dumps(graph.graph_data if graph else {})
    return render(request, 'lean/node_editor.html', {'initial_graph_json': initial_graph_json})


def node_editor_view(request):
    """
    渲染包含 LiteGraph 节点图的 HTML 页面。
    可以从这里将初始节点图数据传递给前端。
    """
    initial_graph_data = {
        "nodes": [
            {"id": 1, "type": "basic/start", "pos": [10, 50], "title": "Start", "inputs": [],
             "outputs": [["output", "string"]]},
            {"id": 2, "type": "basic/process", "pos": [220, 50], "title": "Process Data",
             "inputs": [["input", "string"]], "outputs": [["output", "string"]]},
            {"id": 3, "type": "basic/end", "pos": [430, 50], "title": "End", "inputs": [["input", "string"]],
             "outputs": []}
        ],
        "links": [
            [1, 1, 2, 0, "string"],  # [link_id, node_from_id, output_port_index, node_to_id, input_port_index, type]
            [2, 2, 0, 3, 0, "string"]
        ]
    }
    context = {
        'initial_graph_json': json.dumps(initial_graph_data)
    }
    return render(request, 'lean/editor.html', context)


def save_graph_data(request):
    """
    接收前端发送的节点图数据并保存（例如，到数据库）。
    这是一个简单的示例，实际应用中需要更严格的验证和保存逻辑。
    """
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            # 在这里处理接收到的 LiteGraph 数据
            # 例如：保存到 Django 模型中
            print("Received graph data:", data)
            # Example: GraphData.objects.create(data=data)

            # 返回成功响应
            return JsonResponse({'status': 'success', 'message': 'Graph data saved successfully'})
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON'}, status=400)
    return JsonResponse({'status': 'error', 'message': 'Only POST method allowed'}, status=405)


@require_POST
@csrf_exempt  # Disable CSRF for simplicity (use proper CSRF in production)
def node_excel(request):
    excel_file = request.FILES.get('excel_file')
    style_text = request.POST.get('style_text')
    action_type = request.POST.get('action')  # 获取前端发送的 action 参数
    if not excel_file:
        return JsonResponse({'status': 'error', 'message': '没有找到文件。'}, status=400)

    try:
        Postexcel_file = request.FILES['excel_file']
        excel_file = pd.ExcelFile(Postexcel_file)

        df = pd.read_excel(excel_file, engine='openpyxl')
        df=df.fillna('')
        # 将 DataFrame 转换为 Bootstrap Table 所需的格式
        # 1. 获取列名作为表格的 columns 配置
        columns = []
        for col_name in df.columns:
            columns.append({
                "field": col_name,
                "title": col_name,
                "sortable": True  # 允许排序
            })
        # 2. 将 DataFrame 行数据转换为 JSON 数组
        # df.to_dict(orient='records') 会将每一行转换为一个字典
        data_rows = df.to_dict(orient='records')

        # process_count = df['Process'].count()
        # machine_counts = df['Machine'].value_counts()
        # ie_sum = df['IE'].sum()
        # count_dict = {
        #     "process_total_count": process_count,
        #     "machine_counts": machine_counts,
        #     "ie_total_sum": ie_sum
        # }

        if 'JSON' in excel_file.sheet_names:
            isNewfile = False
            df_jon = pd.read_excel(excel_file,sheet_name='JSON', engine='openpyxl')
            drawflow_data=json.loads(df_jon['JSON_str'].iloc[0])
        else:
            # Initialize Drawflow data structure
            isNewfile = True
            nodepos=gen_pos(df)
            drawflow_data = {"drawflow": {"Home": {"data": {}}}}

        response_data = {
            'status': 'success',
            'message': '文件内容已成功读取。',
            'columns': columns,
            'data': data_rows,
            #'graph':drawflow_data,
            # 'count': count_dict,
            'style_text_received': style_text,  # 调试用，可移除
            'action_performed': action_type  # 调试用，可移除
        }

        # 根据 action_type 执行不同的后端逻辑 (示例)
        if action_type == 'node_list':
            # 以下忽略，改为从excel 存好的JSON 读取
            # 如果有JSON, 用JSON 画图，如果没有，只显示左边
            # 在这里添加处理工序关系的后端逻辑
            # 可能返回不同的 columns 或 data，或者额外的信息
            # 示例：假设工序关系会生成一个简化的表
            df = pd.read_excel(excel_file, engine='openpyxl')
            process_data = df.set_index('Process').replace({np.nan: ''}).to_dict(orient='index')


            node_id_counter = 1
            node_map = {}  # Maps process_id to node_id

            # Generate nodes
            for index, (process_id, data) in enumerate(process_data.items()):
                node_id = str(node_id_counter)
                node_id_counter += 1
                node_map[process_id] = node_id
                # Escape HTML content for safety
                html_content = (
                    f'<div class="node-content">'
                    f'<div class="title-box"><i class="fa fa-at"></i>{process_id}:'
                    f'<span class="ie">{data["IE"]}s</span></div>'
                    f'<div><span class="machine">M: {data["Machine"]}</span>'
                    f'</div></div>'
                )

                if isNewfile:
                    drawflow_data["drawflow"]["Home"]["data"][node_id] = {
                        "id": int(node_id),
                        "name": process_id,
                        "data":{},
                        "class":process_id,
                        "html": html_content,
                        # 因为少typenode这个，让我找得好久
                        "typenode": False,
                        "inputs": {"input_1": {"connections": []}},
                        "outputs": {"output_1": {"connections": []}},
                        "pos_x": 50*index,
                        "pos_y": 10*index


                        # "data": {"process": process_id},
                        # "class": "process-node",
                        # "html": html_content,
                        # "pos_x": 100 + (index % 5) * 200,  # Grid layout: 5 columns
                        # "pos_y": 100 + (index // 5) * 150,

                    }

            if isNewfile:
                # Generate connections
                for process_id, data in process_data.items():
                    pre_processes = data['Pre-process']
                    if pre_processes and pre_processes != '':
                        pre_process_list = [pid.strip() for pid in pre_processes.split(',')]
                        for pre_process_id in pre_process_list:
                            if pre_process_id in node_map and process_id in node_map:
                                source_node_id = node_map[pre_process_id]
                                target_node_id = node_map[process_id]
                                # Add connection from source (pre-process) to target (process)
                                drawflow_data["drawflow"]["Home"]["data"][source_node_id]["outputs"]["output_1"][
                                    "connections"].append({
                                    "node": target_node_id,
                                    "output": "input_1"
                                })
                                drawflow_data["drawflow"]["Home"]["data"][target_node_id]["inputs"]["input_1"][
                                    "connections"].append({
                                    "node": source_node_id,
                                    "input": "output_1"
                                })
                            else:
                                print(f"Warning: Invalid connection {pre_process_id} -> {process_id}")

            drawflow_data_json=json.dumps(drawflow_data,ensure_ascii=False)
            return render(request, 'lean/node_editor.html', {'style_text': style_text, 'data': process_data,
                                                             'drawflow_data_json': drawflow_data_json})

            response_data['message'] = '工序关系数据已处理。'
            # response_data['data'] = df[['Process', 'Pre-process']].to_dict(orient='records')
            # response_data['columns'] = [{'field': 'Process', 'title': '工序'}, {'field': 'Pre-process', 'title': '前置工序'}]
            pass
        elif action_type == 'balance':
            # 在这里添加处理工序平衡的后端逻辑
            response_data['message'] = '工序平衡数据已处理。'
            # 例如：可能返回平衡结果的统计数据
            # response_data['data'] = [{'BalanceScore': 95, 'Efficiency': 'Excellent'}]
            # response_data['columns'] = [{'field': 'BalanceScore', 'title': '平衡得分'}]
            pass
        elif action_type == 'display_file_content':
            # 只是显示文件内容，不做额外处理
            pass
        else:
            # 默认或其他未识别的 action
            pass

        return JsonResponse(response_data)

    except Exception as e:
        return JsonResponse({'status': 'error', 'message': f'处理文件失败: {str(e)}'}, status=500)

    # if request.method == 'POST' and request.FILES.get('excel_file'):
    #     try:
    #         # Get the uploaded file
    #         excel_file = request.FILES['excel_file']
    #         style_text = request.POST.get('style_text')
    #         action_type = request.POST.get('action')  # 获取被点击按钮的 value
    #         # print("dict:", df.to_dict(orient='dict'))
    #         # print("list:", df.to_dict(orient='list'))
    #         # print("series:", df.to_dict(orient='series'))
    #         # print("split:", df.to_dict(orient='split'))
    #         # print("records:", df.to_dict(orient='records'))
    #         # print("index:", df.to_dict(orient='index'))
    #
    #         if action_type == 'node_list':
    #             df = pd.read_excel(excel_file, engine='openpyxl')
    #             # data = df.to_dict(orient='dict')
    #             data = df.set_index('Process').replace({np.nan: ''}).to_dict(orient='index')
    #             process_count = df['Process'].count()
    #             machine_counts = df['Machine'].value_counts()
    #             ie_sum = df['IE'].sum()
    #             count_dict = {
    #                 "process_total_count": process_count,
    #                 "machine_counts": machine_counts,
    #                 "ie_total_sum": ie_sum
    #             }
    #             # data = json.dumps(df,ensure_ascii=False)
    #             print(data, '...................................................................')
    #             return render(request, 'lean/node_editor.html',
    #                           {'style_text': style_text, 'data': data, 'count': count_dict})
    #         elif action_type == 'balance':
    #             print(f"处理文件 B: {uploaded_file.name}")
    #             return JsonResponse({'status': 'success', 'message': f'文件 {uploaded_file.name} 已成功上传。'})
    #         else:
    #             print(f"仅上传文件: {uploaded_file.name}")
    #             return JsonResponse({'status': 'error', 'message': '未知的操作类型或未点击按钮。'}, status=400)
    #
    #     except Exception as e:
    #         return JsonResponse({
    #             'status': 'error',
    #             'message': str(e)
    #         }, status=400)
    # else:
    #     return JsonResponse({
    #         'status': 'error',
    #         'message': 'Invalid request or no file uploaded'
    #     }, status=400)


@csrf_exempt  # Disable CSRF for simplicity (use proper CSRF in production)
def uploadexcelop(request):
    if request.method == 'POST' and request.FILES.get('excel_file'):
        try:
            # Get the uploaded file
            excel_file = request.FILES['excel_file']

            df = pd.read_excel(excel_file, engine='openpyxl')
            df=df.fillna('')
            # 将 DataFrame 转换为 Bootstrap Table 所需的格式
            # 1. 获取列名作为表格的 columns 配置
            columns = []
            for col_name in df.columns:
                columns.append({
                    "field": col_name,
                    "title": col_name,
                    "sortable": True  # 允许排序
                })
            data_rows = df.to_dict(orient='records')
            # 不能有NAN 值
            return JsonResponse(
                {'status': 'success', 'message': '成功', 'columns': columns, 'data': data_rows, 'styleText': 'ABC'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    else:
        return JsonResponse({'status': 'error', 'message': 'Invalid request or no file uploaded'}, status=400)

    return
