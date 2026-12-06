from django.http import HttpRequest, HttpResponse, StreamingHttpResponse, JsonResponse
import requests
from pki.models import Basedata
import json
from pathlib import Path  # 為了 qrcodeKCremoteimport_stream 中的路徑處理
from .myunit import *
from django.conf import settings
from .data_import import *

def vercelfiles_list(request):    #將list，process 做成參數,,FUN='list',process='KC',EXT='csv;txt'
    if request.method != 'GET':
        return JsonResponse({"error": "Method not allowed"}, status=405)

    # 1. 從前端獲取日期參數
    selected_date = request.GET.get('remote_date','2026-01-01')
    FUN = request.GET.get('FUN','list')
    process = request.GET.get('process','KC')
    EXT = request.GET.get('EXT','csv;txt')
    if not selected_date:
        return JsonResponse({"error": "缺少日期參數"}, status=400)

    # 2. 設定 API 參數 (從 settings 或直接定義)
    # 可讀性/維護性優化：集中讀取配置，減少重複的數據庫查詢
    try:
        api_base_data = Basedata.objects.get(myname='VERCEL', mydesc='URL')
        api_key_data = Basedata.objects.get(myname='VERCEL', mydesc='API_KEY')
        base_url = api_base_data.para1
        api_key = api_key_data.para1

    except Basedata.DoesNotExist:
        # 潛在錯誤修正：如果找不到配置，給予默認或錯誤提示
        base_url = ''
        api_key = ''
        print("Warning: VERCEL API configuration not found in Basedata.")

    # ⚠️ 實際應用中請從 settings.py 讀取

    headers = {'Authorization': f'Bearer {api_key}'}

    # 根據前端傳來的日期構造 prefix
    prefix = f'{process}/{selected_date}/'
    process=f'{process}'
    # 3. 呼叫外部 API
    try:

        list_response = requests.get(
            f'{base_url}/{FUN}',
            params={'prefix': prefix, 'process': process},  # 根據您提供的 JavaScript，加上 process=KC
            headers=headers,
            timeout=30
        )

        list_response.raise_for_status()  # 檢查 HTTP 狀態碼 (2xx 以外的拋出異常)
        list_data = list_response.json()
        # 4. 解析和過濾回應數據
        files = list_data.get('files', [])
        extensions = tuple(['.' + ext for ext in EXT.split(';')])
        valid_files = []
        if files:
            valid_files = [
                {'filename': item['path']}
                for item in files
                if item.get('path', '').lower().endswith(extensions)
            ]

        return JsonResponse({"success": True, "files": valid_files})

    except requests.exceptions.RequestException as e:
        # 處理網路錯誤或 API 返回非 2xx 狀態碼的情況
        error_msg = f"外部 API 請求失敗: {e}"
        if list_response.text:
            try:
                # 嘗試解析外部 API 返回的錯誤信息
                error_data = list_response.json()
                error_msg += f" (API 錯誤: {error_data.get('error', list_response.text)})"
            except:
                pass

        return JsonResponse({"success": False, "error": error_msg},
                            status=list_response.status_code if 'list_response' in locals() else 500)

    except Exception as e:
        return JsonResponse({"success": False, "error": f"伺服器內部錯誤: {e}"}, status=500)

def vercelimport_stream(request):
    """
    遠程文件導入，使用 StreamingHttpResponse 實現進度流式輸出。
    性能優化：使用 ORM bulk_create 批量寫入數據。
    """

    # 可讀性/維護性優化：集中讀取配置使用的是 method: 'POST'
    LOCALPATH = request.POST.get('LOCALPATH')
    FUN = request.POST.get('FUN','download2')
    FUN_DELETE = request.POST.get('FUN_DELETE','delete2')
    try:
        api_base_data = Basedata.objects.get(myname='VERCEL', mydesc='URL')
        api_key_data = Basedata.objects.get(myname='VERCEL', mydesc='API_KEY')
        API_BASE = api_base_data.para1
        API_KEY = api_key_data.para1
    except Basedata.DoesNotExist:
        # 潛在錯誤修正：如果找不到配置，應返回錯誤
        def error_gen():
            yield json.dumps({"success": False, "message": "配置錯誤：找不到 VERCEL API 設定"}) + "\n"

        return StreamingHttpResponse(error_gen(), content_type="text/event-stream")

    HEADERS = {'Authorization': f'Bearer {API_KEY}'}
    download_url = f"{API_BASE}/{FUN}"

    # 潛在錯誤修正：應檢查 request.POST 是否包含 remote_file
    if request.method != 'POST':
        def error_gen():
            yield json.dumps({"success": False, "message": "無效的請求方法"}) + "\n"
            return StreamingHttpResponse(error_gen(), content_type="text/event-stream")

    remote_files = request.POST.getlist('remote_file')

    def generator():
        total = len(remote_files)
        success_count = 0
        fail_count = 0

        for idx, relative_path in enumerate(remote_files, 1):
            filename = relative_path.split('/')[-1]
            #path_obj = Path(relative_path)  #filename = path_obj.name

            status = f"處理{filename}中..."
            print(f"處理{filename}中...")

            try:
                yield json.dumps({"process": True, "message": f"[{idx}/{total}]文件:{filename}"}) + "\n"

                # 會出現這總情況嗎？
                # isExistFile = barcoderaw.objects.filter(source=filename)
                # if isExistFile.exists():
                #     status = "文件已經處理過"
                #     yield json.dumps(
                #         {"progress": True, "current": idx, "total": total, "filename": filename, "status": status},
                #         ensure_ascii=False) + "\n"
                #     continue  # 跳過已處理文件

                # 1. 下載
                download_params = {'file': relative_path}
                print('開始下載....')
                download_response = requests.get(
                    download_url, params=download_params, headers=HEADERS, timeout=30, stream=True
                )
                print('下載完成....')
                if download_response.status_code == 200:
                    content_disposition = download_response.headers.get('Content-Disposition', '')
                    # ... 文件名解析 (保持原邏輯) ...
                    if 'filename=' in content_disposition:
                        print(f'content_disposition:{content_disposition}')
                        import re
                        match = re.search(r'filename="?([^"]+)"?', content_disposition)
                        if match:
                            filename = match.group(1)

                    # 2. 儲存
                    path_obj = Path(relative_path)
                    parts = [LOCALPATH] + list(path_obj.parent.parts)
                    print(f'parts:{parts}')
                    print(f'filename:{filename}')
                    save_path = make_save_path(settings.MEDIA_ROOT, parts, filename)  # 假設 make_save_path 存在
                    print(f'開始存入....:{save_path}')
                    with open(save_path, 'wb') as f:
                        for chunk in download_response.iter_content(chunk_size=8192):
                                    f.write(chunk)



                    print('存入完成....')
                    # 3. 解析 CSV (使用 Pandas 性能優化)
                    data_importfromfile(save_path,actiontype=LOCALPATH)

                    success_count += 1
                    status = "成功下載並導入"

                    # 4. 刪除遠程文件
                    delete_url = f"{API_BASE}/{FUN_DELETE}"
                    delete_params = {'file': relative_path}
                    print(delete_params)
                    delete_response = requests.post(delete_url, params=delete_params, headers=HEADERS, timeout=30)

                    if delete_response.status_code == 200:
                        status = "成功刪除遠程文件"
                    else:
                        status = f"成功導入但刪除遠程文件失敗 (Code: {delete_response.status_code})"

                else:
                    raise Exception(f"下載失敗，狀態碼 {download_response.status_code}")

            except Exception as e:
                fail_count += 1
                status = f"失敗：{str(e)}"

            yield json.dumps({
                "progress": True,
                "current": idx,
                "total": total,
                "filename": filename,
                "status": status
            }, ensure_ascii=False) + "\n"

        # 最終總結
        yield json.dumps({
            "success": True,
            "message": f"匯入完成！成功 {success_count} 個，失敗 {fail_count} 個"
        }, ensure_ascii=False) + "\n"

    return StreamingHttpResponse(generator(), content_type="text/event-stream")