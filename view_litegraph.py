from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse, HttpResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_protect, csrf_exempt
import json, io, os
from html import escape
import numpy as np
from .models import GraphModel
import pandas as pd
from django.views.decorators.http import require_POST  # 确保只接受 POST 请求
from django.conf import settings
from .myunit import *
from .process import *
import networkx as nx
import matplotlib
from collections import OrderedDict
from django.views.decorators.http import require_GET, require_POST
from django.db import transaction
# 请根据你项目的实际文件位置调整 import
from .models.models_lean import (
    Layout,
    WorkStation,
    OperationGroup,
    OperationGroupDetail,
    LayoutRelationship,
)


def gen_pos(df):
    matplotlib.use('Agg')
    required_columns = ['Process', 'Pre-process', 'Name', 'Machine', 'IE']
    if not all(col in df.columns for col in required_columns):
        raise ValueError("Excel 檔案 'Operations' 表單缺少一個或多個必要欄位：" + ", ".join(required_columns))

    print(f'gen_pos')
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
        pos = nx.spring_layout(G, seed=50, k=1 / 50)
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

            graph_data = request_body_json.get('graphData')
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
            process_data = request_body_json.get('process_data')
            style = request_body_json.get('style')
            graph_data = request_body_json.get('graphData')
            relationships_data = request_body_json.get('relationships')
            # GraphModel.objects.create(graph_data=graph_data)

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
            outputname = 'flow.xlsx'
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
    # graph = GraphModel.objects.last()
    # initial_graph_json = json.dumps(graph.graph_data if graph else {})
    # 从 session 中获取之前存储的数据
    drawflow_data_json = request.session.get('drawflow_data_json', '')
    style_text = request.session.get('style_text', '未知 STYLE')
    process_data = request.session.get('data', '{}')
    # print(drawflow_data_json)
    return render(request, 'lean/node_editor.html', {'style_text': style_text, 'data': process_data,
                                                     'drawflow_data_json': drawflow_data_json})
    # return render(request, 'lean/node_editor.html', {'drawflow_data_json': drawflow_data_json})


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


@csrf_exempt  # Temporarily disable CSRF for testing; re-enable with proper token in production
@require_POST
def node_excel(request):
    try:
        request_body_json = json.loads(request.body)
        graphjson = request_body_json.get('graphjson')
        process_data = request_body_json.get('process_data')
        style_text = request_body_json.get('styleText', 'NORMAN')

        # Validate data
        if not process_data or not isinstance(process_data, dict):
            return JsonResponse({'status': 'error', 'message': 'Invalid or missing process_data'}, status=400)

        # 将生成的数据存储到 session，以便 node_list 视图获取
        request.session['drawflow_data_json'] = graphjson
        request.session['style_text'] = style_text
        request.session['data'] = process_data
        request.session.modified = True  # 确保 session 被标记为已修改

        return JsonResponse({'status': 'success', 'message': '工序关系数据已成功处理。'})
    except json.JSONDecodeError:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


def normalize_machine_code(value):
    """
    标准化机器代码，方便匹配。

    例如：
        "1k"   -> "1K"
        " 1K " -> "1K"
        None   -> ""
    """
    return str(value or "").strip().upper()


def get_workstation_machine_group_map(workstation):
    """
    从 WorkStation.remark 中取得机器组名称。

    remark 支持两种格式：

    1. JSONField / Python dict：
       {
           "machine_groups": [
               {
                   "machine": "1K",
                   "machine_group_name": "tra co"
               }
           ]
       }

    2. JSON 字符串：
       '{"machine_groups":[...]}'

    返回格式：
       {
           "1K": "tra co",
           "VS3": "tra nep"
       }
    """
    remark = workstation.remark

    if not remark:
        return {}

    # remark 如果是字符串，先转成 Python 字典
    if isinstance(remark, str):
        try:
            remark = json.loads(remark)
        except (json.JSONDecodeError, TypeError):
            return {}

    if not isinstance(remark, dict):
        return {}

    machine_groups = remark.get("machine_groups", [])

    if not isinstance(machine_groups, list):
        return {}

    result = {}

    for item in machine_groups:
        if not isinstance(item, dict):
            continue

        machine_code = normalize_machine_code(
            item.get("machine")
        )

        machine_group_name = str(
            item.get("machine_group_name") or ""
        ).strip()

        if machine_code:
            result[machine_code] = machine_group_name

    return result


def build_layout_process_rows(layout):
    """
    将 BUILDER Layout 转换成 Line Balance 工序数据。

    编号规则：
    1. 原 Builder WorkStation 依次转换为 W01、W02、W03……
    2. 同一个原 WorkStation 内，不同机器分别生成独立 Process。
    3. Process 编号格式：
       W01-0
       W01-1
       W02-0
    4. Pre-process 指向上一条 Process。
    5. 从 WorkStation.remark.machine_groups 中读取对应机器的
       machine_group_name。
    """

    rows = []
    previous_process = ""

    original_workstations = (
        layout.workstations
        .all()
        .order_by(
            "section",
            "ws_code",
            "id",
        )
    )

    # 每一个原始 WorkStation 生成一个新的 WS 编号
    for ws_index, original_ws in enumerate(
            original_workstations,
            start=1,
    ):
        new_ws_code = f"W{ws_index:02d}"

        # 原 Builder WorkStation 编号
        source_ws_code = (
                original_ws.ws_code
                or str(original_ws.id)
        )

        # 从 WorkStation.remark 生成机器与机器组名称的映射
        machine_group_name_map = (
            get_workstation_machine_group_map(original_ws)
        )

        operation_groups = (
            OperationGroup.objects
            .filter(
                layout=layout,
                workstation=original_ws,
            )
            .prefetch_related(
                "details__machine_model",
                "details__operation",
            )
            .order_by(
                "sort_no",
                "id",
            )
        )

        # 当前 WS 内 Process 的流水号
        process_index = 0

        for operation_group in operation_groups:

            details = (
                operation_group.details
                .all()
                .order_by(
                    "sort_no",
                    "id",
                )
            )

            # ==========================================
            # 同一个 OperationGroup 内按机器分组
            # ==========================================
            machine_groups = OrderedDict()

            for detail in details:

                machine_model = detail.machine_model

                if machine_model:
                    machine_key = f"model_{machine_model.id}"

                    # 用于显示的机器名称
                    machine_name = (
                            machine_model.name
                            or machine_model.code
                            or ""
                    )

                    # 用于与 remark 中 machine 匹配
                    machine_code = (
                            machine_model.code
                            or machine_model.name
                            or ""
                    )

                else:
                    machine_name = (
                            detail.machine_type
                            or ""
                    )

                    machine_code = machine_name

                    machine_key = (
                        f"legacy_{normalize_machine_code(machine_code)}"
                        if machine_code
                        else "no_machine"
                    )

                if machine_key not in machine_groups:
                    machine_groups[machine_key] = {
                        "machine_code": normalize_machine_code(
                            machine_code
                        ),
                        "machine_name": machine_name,
                        "total_ie": 0,
                    }

                if detail.operation:
                    try:
                        machine_groups[
                            machine_key
                        ][
                            "total_ie"
                        ] += float(
                            detail.operation.ie_time or 0
                        )
                    except (TypeError, ValueError):
                        pass

            # ==========================================
            # 每一种机器生成一个独立 Process
            # ==========================================
            for machine_data in machine_groups.values():

                process_code = (
                    f"{new_ws_code}-{process_index:01d}"
                )

                group_ie = machine_data["total_ie"]

                if float(group_ie).is_integer():
                    group_ie = int(group_ie)
                else:
                    group_ie = round(group_ie, 2)

                machine_code = machine_data[
                    "machine_code"
                ]

                machine_name = machine_data[
                    "machine_name"
                ]

                # 从 workstation.remark 中取得对应机器组名称
                machine_group_name = (
                    machine_group_name_map.get(
                        machine_code,
                        "",
                    )
                )

                # 原 OperationGroup 名称继续保留
                operation_group_name = (
                        operation_group.group_name or ""
                )

                # 前端原来使用 Name。
                # 优先显示 Machine Group Name；
                # 如果 remark 没有设置，则退回原 Group Name。
                display_name = (
                        machine_group_name
                        or operation_group_name
                )

                row = {
                    "LAYOUT_ID": layout.id,
                    "STYLE": layout.style_no or "",
                    "LINE": layout.version or "",

                    # 转换后的工作站编号
                    "WS": new_ws_code,

                    # Builder 原始工作站编号
                    "SOURCE_WS": source_ws_code,

                    "Process": process_code,

                    # 保持旧前端兼容
                    "Name": display_name,

                    # 新增加的明确字段
                    "Machine_Group_Name": machine_group_name,

                    # 保留原 OperationGroup 名称
                    "Operation_Group_Name": operation_group_name,

                    "Pre-process": previous_process,

                    # 显示名称，例如 1 KIM
                    "Machine": machine_name,

                    # 标准机器代码，例如 1K
                    "Machine_Code": machine_code,

                    "IE": group_ie,
                }

                rows.append(row)

                previous_process = process_code
                process_index += 1

    return rows


@csrf_exempt  # @require_GET
def builder_layout_list_json(request):
    """
    返回 BUILDER Layout 列表，供用户选择。
    """

    layouts = (
        Layout.objects
        .all()
        .order_by("-id")
    )

    data = []

    for layout in layouts:
        data.append({
            "id": layout.id,
            "style_no": layout.style_no or "",
            "version": layout.version or "",
            "line": layout.description or "",
            "status": layout.status or "",
        })
    print(data, '====================================================')
    return JsonResponse({
        "status": "success",
        "data": data,
    })


@csrf_exempt  # @require_GET
def builder_layout_process_json(request, layout_id):
    """
    将指定的 BUILDER Layout 转换成 Line Balance 工序数据。
    """

    try:
        layout = get_object_or_404(
            Layout,
            id=layout_id,
        )

        data_rows = build_layout_process_rows(layout)

        columns = [
            {
                "field": "LAYOUT_ID",
                "title": "LAYOUT_ID",
                "sortable": True,
            },
            {
                "field": "STYLE",
                "title": "STYLE",
                "sortable": True,
            },
            {
                "field": "LINE",
                "title": "LINE",
                "sortable": True,
            },
            # {
            #     "field": "SOURCE_WS",
            #     "title": "SOURCE WS",
            #     "sortable": True,
            # },
            {
                "field": "WS",
                "title": "WS",
                "sortable": True,
            },
            {
                "field": "Process",
                "title": "Process",
                "sortable": True,
            },
            {
                "field": "Name",
                "title": "Name",
                "sortable": True,
            },
            {
                "field": "Machine_Group_Name",
                "title": "Machine Group Name",
                "sortable": True,
            },
            {
                "field": "Operation_Group_Name",
                "title": "Operation Group Name",
                "sortable": True,
            },
            {
                "field": "Pre-process",
                "title": "Pre-process",
                "sortable": True,
            },
            {
                "field": "Machine",
                "title": "Machine",
                "sortable": True,
            },
            {
                "field": "Machine_Code",
                "title": "Machine Code",
                "sortable": True,
            },
            {
                "field": "IE",
                "title": "IE",
                "sortable": True,
            },
        ]

        process_data = {
            row["Process"]: {
                "LAYOUT_ID": row["LAYOUT_ID"],
                "STYLE": row["STYLE"],
                "LINE": row["LINE"],

                "WS": row["WS"],
                "SOURCE_WS": row.get("SOURCE_WS", ""),

                "Name": row["Name"],

                "Machine_Group_Name": row.get(
                    "Machine_Group_Name",
                    "",
                ),

                "Operation_Group_Name": row.get(
                    "Operation_Group_Name",
                    "",
                ),

                "Pre-process": row["Pre-process"],

                "Machine": row["Machine"],

                "Machine_Code": row.get(
                    "Machine_Code",
                    "",
                ),

                "IE": row["IE"],
            }
            for row in data_rows
        }
        drawflow_data = build_drawflow_data(process_data)

        return JsonResponse({
            "status": "success",
            "message": "Layout 数据读取成功",
            "layout_id": layout.id,
            "styleText": layout.style_no or "",
            "line": layout.version or "",
            "version": layout.version or "",
            "columns": columns,
            "data": data_rows,
            "process_data": process_data,
            "drawflow_data_json": drawflow_data,
        })

    except Exception as e:
        return JsonResponse({
            "status": "error",
            "message": str(e),
        }, status=400)


def normalize_drawflow_node_data(process_id, process_data):
    """
    将不同来源的 process_data 转换为统一的 Drawflow 节点格式。

    支持：
    1. LOAD EXCEL 的旧字段
    2. LOAD LAYOUT 的新字段
    3. 前端 addNodeToDrawFlow 使用的小写字段
    """

    process_data = process_data or {}

    machine_group_name = (
            process_data.get("Machine_Group_Name")
            or process_data.get("machine_group_name")
            or process_data.get("Group_Name")
            or process_data.get("group_name")
            or process_data.get("Name")
            or process_data.get("name")
            or ""
    )

    operation_group_name = (
            process_data.get("Operation_Group_Name")
            or process_data.get("operation_group_name")
            or ""
    )

    machine = (
            process_data.get("Machine")
            or process_data.get("machine")
            or ""
    )

    machine_code = (
            process_data.get("Machine_Code")
            or process_data.get("machine_code")
            or ""
    )

    ie = process_data.get("IE")

    if ie is None:
        ie = process_data.get("ie", 0)

    return {
        # Drawflow 和 relationships 的主键
        "process": str(process_id),

        # 工作站资料
        "ws": (
                process_data.get("WS")
                or process_data.get("ws")
                or ""
        ),
        "source_ws": (
                process_data.get("SOURCE_WS")
                or process_data.get("source_ws")
                or ""
        ),

        # Group 资料
        "machine_group_name": str(machine_group_name),
        "operation_group_name": str(operation_group_name),

        # Machine 资料
        "machine": str(machine),
        "machine_code": str(machine_code),

        # IE
        "ie": ie,
    }


def build_drawflow_data(process_data):
    """
    根据 process_data 生成 Drawflow 数据。

    本函数生成的节点格式与前端 addNodeToDrawFlow 完全一致：

    node.data：
        process
        ws
        source_ws
        machine_group_name
        operation_group_name
        machine
        machine_code
        ie

    节点 HTML：
        第一行：Process + IE
        第二行：Machine Group Name
        第三行：Machine
    """

    drawflow_data = {
        "drawflow": {
            "Home": {
                "data": {}
            }
        }
    }

    if not isinstance(process_data, dict):
        return drawflow_data

    node_map = {}

    # ==========================================
    # 第一轮：建立全部节点
    # ==========================================
    for index, (process_id, source_data) in enumerate(
            process_data.items(),
            start=1,
    ):
        node_id = str(index)

        process_id = str(process_id)
        node_map[process_id] = node_id

        # 将 Excel / Layout / 前端资料统一成一种格式
        node_data = normalize_drawflow_node_data(
            process_id,
            source_data,
        )
        drawflow_data[
            "drawflow"
        ][
            "Home"
        ][
            "data"
        ][node_id] = {
            "id": int(node_id),

            # Drawflow 节点名称
            "name": process_id,

            # 与 addNodeToDrawFlow 完全相同的 data 格式
            "data": node_data,

            # CSS class 中可能出现特殊字符，
            # 所以使用固定 class，不再直接使用 Process
            "class": "process-node",

            "html": '<div class="process-node-placeholder"></div>',
            "typenode": False,

            "inputs": {
                "input_1": {
                    "connections": []
                }
            },

            "outputs": {
                "output_1": {
                    "connections": []
                }
            },

            # 暂时使用对角排列
            "pos_x": 150 * (index - 1),
            "pos_y": 50 * (index - 1),
        }

    # ==========================================
    # 第二轮：根据 Pre-process 建立连线
    # ==========================================
    for process_id, source_data in process_data.items():

        process_id = str(process_id)

        if not isinstance(source_data, dict):
            continue

        pre_processes = (
                source_data.get("Pre-process")
                or source_data.get("pre_process")
                or source_data.get("pre-process")
                or ""
        )

        if not pre_processes:
            continue

        # 支持：
        # "W01-0,W01-1"
        # ["W01-0", "W01-1"]
        if isinstance(pre_processes, (list, tuple, set)):
            pre_process_list = [
                str(item).strip()
                for item in pre_processes
                if str(item).strip()
            ]
        else:
            pre_process_list = [
                item.strip()
                for item in str(pre_processes).split(",")
                if item.strip()
            ]

        for pre_process_id in pre_process_list:

            if pre_process_id not in node_map:
                print(
                    "Warning: Pre-process node not found: "
                    f"{pre_process_id}"
                )
                continue

            if process_id not in node_map:
                print(
                    "Warning: Process node not found: "
                    f"{process_id}"
                )
                continue

            source_node_id = node_map[pre_process_id]
            target_node_id = node_map[process_id]

            # 防止自己连接自己
            if source_node_id == target_node_id:
                continue

            # 来源节点 output
            drawflow_data[
                "drawflow"
            ][
                "Home"
            ][
                "data"
            ][
                source_node_id
            ][
                "outputs"
            ][
                "output_1"
            ][
                "connections"
            ].append({
                "node": target_node_id,
                "output": "input_1",
            })

            # 目标节点 input
            drawflow_data[
                "drawflow"
            ][
                "Home"
            ][
                "data"
            ][
                target_node_id
            ][
                "inputs"
            ][
                "input_1"
            ][
                "connections"
            ].append({
                "node": source_node_id,
                "input": "output_1",
            })

    return drawflow_data


@csrf_exempt  # Disable CSRF for simplicity (use proper CSRF in production)
def uploadexcelop(request):
    print(f'def uploadexcelop')
    if request.method == 'POST':  # and request.FILES.get('excel_file'):
        try:
            # Get the uploaded files
            Postexcel_file = request.FILES['excel_file']
            excel_file = pd.ExcelFile(Postexcel_file)
            COLUMN_MAPPING = {
                # 工区 对应的各种语言可能
                '工區': '工區', '大段': '大段', '標準秒數': '標準秒數',
                # 标准秒数 对应的各种语言可能
                'ĐẠI TRÀ': '大段', '% TỔN THẤT TIÊU CHUẨN': '標準秒數',
                'TÊN QUY TRÌNH': 'NAME', 'MÃ SỐ QUY TRÌNH': 'OP', 'MÁY MÓC': 'MACHINE'
            }
            df = read_excel_auto_header(
                excel_file,
                COLUMN_MAPPING,
            )
            #df = pd.read_excel(excel_file, engine='openpyxl')
            df = df.fillna('')
            print(f'post uploadexcelop')
            nodepos = gen_pos(df)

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
            process_data = df.set_index('Process').replace({np.nan: ''}).to_dict(orient='index')

            # 不能有NAN 值
            if 'JSON' in excel_file.sheet_names:
                df_jon = pd.read_excel(excel_file, sheet_name='JSON', engine='openpyxl')
                drawflow_data = json.loads(df_jon['JSON_str'].iloc[0])
            else:
                drawflow_data = {"drawflow": {"Home": {"data": {}}}}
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
                    drawflow_data["drawflow"]["Home"]["data"][node_id] = {
                        "id": int(node_id),
                        "name": process_id,
                        "data": {},
                        "class": process_id,
                        "html": html_content,
                        # 因为少typenode这个，让我找得好久
                        "typenode": False,
                        "inputs": {"input_1": {"connections": []}},
                        "outputs": {"output_1": {"connections": []}},
                        "pos_x": 150 * index,
                        "pos_y": 50 * index

                        # "pos_x": nodepos[process_id][0]*300,  #[50 * index,
                        # "pos_y": nodepos[process_id][1]*300, #10 * index

                        # "data": {"process": process_id},
                        # "class": "process-node",
                        # "html": html_content,
                        # "pos_x": 100 + (index % 5) * 200,  # Grid layout: 5 columns
                        # "pos_y": 100 + (index // 5) * 150,

                    }
                for process_id, data in process_data.items():
                    pre_processes = data['Pre-process']
                    if pre_processes and pre_processes != '':
                        pre_process_list = [pid.strip() for pid in pre_processes.split(',')]
                        for pre_process_id in pre_process_list:
                            if pre_process_id in node_map and process_id in node_map:
                                source_node_id = node_map[pre_process_id]
                                target_node_id = node_map[process_id]
                                # Add connection from source (pre-process) to target (process)
                                drawflow_data["drawflow"]["Home"]["data"][source_node_id]["outputs"][
                                    "output_1"][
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

            drawflow_data_json = drawflow_data  # json.dumps(drawflow_data, ensure_ascii=False)
            #print(drawflow_data, '================================================')
            return JsonResponse(
                {'status': 'success', 'message': '成功', 'columns': columns, 'data': data_rows,
                 'process_data': process_data, 'styleText': 'ABC',
                 'drawflow_data_json': drawflow_data_json})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    else:
        print(f'not uploadexcelop')
        return JsonResponse({'status': 'error', 'message': 'Invalid request or no file uploaded'}, status=400)

    # return


def processopt(request):
    if request.method == 'POST':
        try:
            data_json = json.loads(request.body)
            process_data = data_json.get('process_data')
            df = pd.DataFrame(process_data['data'])
            cycle_time = int(data_json.get('cycletimeInt'))
            desired_stations = int(data_json.get('stationsInt'))

            result, logs = main(df, optimization_goal='min_stations', cycle_time=cycle_time,
                                desired_stations=desired_stations)
            columns = []
            for col_name in result.columns:
                columns.append({
                    "field": col_name,
                    "title": col_name,
                    "sortable": True  # 允许排序
                })
            data_rows = result.to_dict(orient='records')
            return JsonResponse(
                {'status': 'success', 'message': 'ok', 'logs': logs, 'columns': columns, 'data': data_rows, })
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON'}, status=400)
    return JsonResponse({'status': 'error', 'message': 'Only POST method allowed'}, status=405)

RELATIONSHIP_MODES = {
    LayoutRelationship.MODE_MACHINE_GROUP,
    LayoutRelationship.MODE_OPERATION,
}


def validate_relationship_mode(mode):
    """
    检查 Relationships 模式是否合法。
    """
    mode = str(mode or '').strip()

    if mode not in RELATIONSHIP_MODES:
        raise ValueError(
            f'Invalid relationship mode: {mode}'
        )

    return mode


@require_POST
@transaction.atomic
def save_layout_relationship(request):
    """
    保存 Builder Relationships 画布。

    接收格式：

    {
        "layout_id": 1,
        "mode": "machine_group",
        "graph_data": {...},
        "relationship_data": {...},
        "process_data": [...]
    }
    """
    try:
        payload = json.loads(
            request.body or '{}'
        )

        layout_id = payload.get(
            'layout_id'
        )

        from .models import Layout
        if layout_id and Layout.objects.filter(
            pk=layout_id,
            status='Released'
        ).exists():
            return JsonResponse({
                'success': False,
                'message': '此 Layout 已 Release，禁止修改。請先切換回 Draft。'
            }, status=403)

        mode = validate_relationship_mode(
            payload.get('mode')
        )

        graph_data = payload.get(
            'graph_data'
        ) or {}

        relationship_data = payload.get(
            'relationship_data'
        ) or {}

        process_data = payload.get(
            'process_data'
        ) or []

        if not layout_id:
            return JsonResponse(
                {
                    'success': False,
                    'message': 'layout_id is required',
                },
                status=400,
            )

        if not isinstance(graph_data, dict):
            return JsonResponse(
                {
                    'success': False,
                    'message': 'graph_data must be an object',
                },
                status=400,
            )

        if not isinstance(
            relationship_data,
            dict,
        ):
            return JsonResponse(
                {
                    'success': False,
                    'message':
                        'relationship_data must be an object',
                },
                status=400,
            )

        if not isinstance(process_data, list):
            return JsonResponse(
                {
                    'success': False,
                    'message': 'process_data must be a list',
                },
                status=400,
            )

        layout = get_object_or_404(
            Layout,
            pk=layout_id,
        )

        relationship_obj, created = (
            LayoutRelationship.objects.update_or_create(
                layout=layout,
                mode=mode,
                defaults={
                    'graph_data':
                        graph_data,

                    'relationship_data':
                        relationship_data,

                    'process_data':
                        process_data,
                },
            )
        )

        return JsonResponse({
            'success': True,
            'created': created,
            'layout_id': layout.id,
            'mode': relationship_obj.mode,
            'updated_at':
                relationship_obj
                .updated_at
                .isoformat(),
            'message':
                'Relationships saved successfully',
        })

    except json.JSONDecodeError:
        return JsonResponse(
            {
                'success': False,
                'message': 'Invalid JSON',
            },
            status=400,
        )

    except ValueError as error:
        return JsonResponse(
            {
                'success': False,
                'message': str(error),
            },
            status=400,
        )

    except Exception as error:
        return JsonResponse(
            {
                'success': False,
                'message': str(error),
            },
            status=500,
        )


@require_GET
def load_layout_relationship(request):
    """
    读取指定 Layout、指定模式的 Relationships。

    GET 参数：

    layout_id=1
    mode=machine_group
    """
    try:
        layout_id = request.GET.get(
            'layout_id'
        )

        mode = validate_relationship_mode(
            request.GET.get('mode')
        )

        if not layout_id:
            return JsonResponse(
                {
                    'success': False,
                    'message': 'layout_id is required',
                },
                status=400,
            )

        relationship_obj = (
            LayoutRelationship.objects
            .filter(
                layout_id=layout_id,
                mode=mode,
            )
            .first()
        )

        if not relationship_obj:
            return JsonResponse({
                'success': True,
                'exists': False,
                'layout_id': layout_id,
                'mode': mode,
                'graph_data': None,
                'relationship_data': {},
                'process_data': [],
            })

        return JsonResponse({
            'success': True,
            'exists': True,
            'layout_id':
                relationship_obj.layout_id,

            'mode':
                relationship_obj.mode,

            'graph_data':
                relationship_obj.graph_data,

            'relationship_data':
                relationship_obj.relationship_data,

            'process_data':
                relationship_obj.process_data,

            'updated_at':
                relationship_obj
                .updated_at
                .isoformat(),
        })

    except ValueError as error:
        return JsonResponse(
            {
                'success': False,
                'message': str(error),
            },
            status=400,
        )

    except Exception as error:
        return JsonResponse(
            {
                'success': False,
                'message': str(error),
            },
            status=500,
        )

def build_relationship_process_rows(
        relationship_obj,
):
    """
    将 LayoutRelationship 转换成标准 Process List。

    输出字段：

    Process
    Name
    Pre-process
    Next-process
    Machine
    Machine_Code
    IE
    WS
    Section
    Sequence
    Level
    """

    relationship_data = (
            relationship_obj.relationship_data
            or {}
    )

    process_data = (
            relationship_obj.process_data
            or []
    )

    process_map = {}

    for item in process_data:
        if not isinstance(item, dict):
            continue

        process_key = str(
            item.get("processKey")
            or ""
        ).strip()

        if not process_key:
            continue

        process_map[process_key] = item

    # ==========================================
    # 建立 Next-process
    # ==========================================

    next_process_map = {
        process_key: []
        for process_key in process_map
    }

    for process_key, predecessors in (
            relationship_data.items()
    ):
        process_key = str(process_key)

        if not isinstance(predecessors, list):
            predecessors = []

        for predecessor in predecessors:
            predecessor = str(predecessor)

            next_process_map.setdefault(
                predecessor,
                [],
            )

            if (
                    process_key
                    not in next_process_map[
                predecessor
            ]
            ):
                next_process_map[
                    predecessor
                ].append(process_key)

    # ==========================================
    # 计算 Level 与 Sequence
    #
    # Level 0 = 没有前置工序
    # ==========================================

    all_keys = set(process_map.keys())

    for process_key in relationship_data:
        all_keys.add(str(process_key))

    indegree = {
        key: 0
        for key in all_keys
    }

    adjacency = {
        key: []
        for key in all_keys
    }

    for process_key, predecessors in (
            relationship_data.items()
    ):
        process_key = str(process_key)

        if not isinstance(predecessors, list):
            predecessors = []

        for predecessor in predecessors:
            predecessor = str(predecessor)

            adjacency.setdefault(
                predecessor,
                [],
            ).append(process_key)

            indegree[process_key] = (
                    indegree.get(
                        process_key,
                        0,
                    )
                    + 1
            )

    queue = sorted([
        key
        for key, degree
        in indegree.items()
        if degree == 0
    ])

    level_map = {
        key: 0
        for key in queue
    }

    ordered_keys = []

    while queue:
        current_key = queue.pop(0)

        ordered_keys.append(
            current_key
        )

        current_level = (
            level_map.get(
                current_key,
                0,
            )
        )

        for next_key in adjacency.get(
                current_key,
                [],
        ):
            level_map[next_key] = max(
                level_map.get(
                    next_key,
                    0,
                ),
                current_level + 1,
            )

            indegree[next_key] -= 1

            if indegree[next_key] == 0:
                queue.append(next_key)
                queue.sort()

    # 如果存在无法排序的节点，
    # 先放在结果最后，不在本轮阻止输出。
    remaining_keys = sorted(
        all_keys - set(ordered_keys)
    )

    ordered_keys.extend(
        remaining_keys
    )

    rows = []

    for sequence, process_key in enumerate(
            ordered_keys,
            start=1,
    ):
        item = process_map.get(
            process_key,
            {},
        )

        predecessors = (
                relationship_data.get(
                    process_key,
                    [],
                )
                or []
        )

        next_processes = (
                next_process_map.get(
                    process_key,
                    [],
                )
                or []
        )

        process_code = (
                item.get("processCode")
                or item.get("operationCode")
                or process_key
        )

        process_name = (
                item.get("processName")
                or item.get("operationName")
                or item.get(
            "machineGroupName"
        )
                or ""
        )

        rows.append({
            "Process_Key":
                process_key,

            "Process":
                process_code,

            "Name":
                process_name,

            "Pre-process":
                ", ".join(
                    str(value)
                    for value in predecessors
                ),

            "Next-process":
                ", ".join(
                    str(value)
                    for value in next_processes
                ),

            "Machine":
                item.get(
                    "machineCode",
                    "",
                ),

            "Machine_Code":
                item.get(
                    "machineCode",
                    "",
                ),

            "IE":
                item.get(
                    "ie",
                    0,
                ),

            "WS":
                item.get(
                    "workstation",
                    "",
                ),

            "Section":
                item.get(
                    "section",
                    "",
                ),

            "Operation_Count":
                item.get(
                    "operationCount",
                    0,
                ),

            "Sequence":
                sequence,

            "Level":
                level_map.get(
                    process_key,
                    0,
                ),

            "Has_Cycle":
                process_key in remaining_keys,
        })

    return rows

@require_GET
def layout_relationship_process_json(
        request,
):
    """
    返回 Relationships 转换后的标准 Process List。

    GET 参数：

    layout_id
    mode
    """

    try:
        layout_id = request.GET.get(
            "layout_id"
        )

        mode = validate_relationship_mode(
            request.GET.get("mode")
        )

        if not layout_id:
            return JsonResponse(
                {
                    "success": False,
                    "message":
                        "layout_id is required",
                },
                status=400,
            )

        relationship_obj = (
            LayoutRelationship.objects
            .filter(
                layout_id=layout_id,
                mode=mode,
            )
            .first()
        )

        if not relationship_obj:
            return JsonResponse({
                "success": True,
                "exists": False,
                "layout_id": layout_id,
                "mode": mode,
                "columns": [],
                "data": [],
            })

        rows = build_relationship_process_rows(
            relationship_obj
        )

        columns = [
            {
                "field": "Sequence",
                "title": "SEQ",
                "sortable": True,
            },
            {
                "field": "Level",
                "title": "LEVEL",
                "sortable": True,
            },
            {
                "field": "Process",
                "title": "PROCESS",
                "sortable": True,
            },
            {
                "field": "Name",
                "title": "NAME",
                "sortable": True,
            },
            {
                "field": "Pre-process",
                "title": "PRE-PROCESS",
                "sortable": True,
            },
            {
                "field": "Next-process",
                "title": "NEXT-PROCESS",
                "sortable": True,
            },
            {
                "field": "Machine_Code",
                "title": "MACHINE",
                "sortable": True,
            },
            {
                "field": "IE",
                "title": "IE",
                "sortable": True,
            },
            {
                "field": "WS",
                "title": "WS",
                "sortable": True,
            },
            {
                "field": "Section",
                "title": "SECTION",
                "sortable": True,
            },
            {
                "field": "Operation_Count",
                "title": "OPS",
                "sortable": True,
            },
        ]

        cycle_count = sum(
            1
            for row in rows
            if row["Has_Cycle"]
        )

        return JsonResponse({
            "success": True,
            "exists": True,
            "layout_id":
                relationship_obj.layout_id,
            "mode":
                relationship_obj.mode,
            "columns":
                columns,
            "data":
                rows,
            "process_count":
                len(rows),
            "cycle_count":
                cycle_count,
            "updated_at":
                relationship_obj
                .updated_at
                .isoformat(),
        })

    except ValueError as error:
        return JsonResponse(
            {
                "success": False,
                "message": str(error),
            },
            status=400,
        )

    except Exception as error:
        return JsonResponse(
            {
                "success": False,
                "message": str(error),
            },
            status=500,
        )