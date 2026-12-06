def execute(data, context):
    from pki.progress import Progress
    import os
    import requests
    from datetime import datetime
    from django.conf import settings
    from django.db import transaction
    from pki.models.models_base import Basedata
    from pki.data_import import data_importfromfile, gendailqty

    task_id = data["task"]

    with Progress(
            task=task_id,
            module="VERCEL_IMPORT",
            total=100,
            message="Starting..."
    ) as progress:
        # A. 远程文件导入
        # 1. 從 Basedata 獲取配置
        try:
            configs = {
                x.mydesc: x.para1
                for x in Basedata.objects.filter(
                    myname='VERCEL'
                )
            }

            API_BASE = configs['URL']
            API_KEY = configs['API_KEY']
        except Basedata.DoesNotExist:
            progress.log("Error", level="ERROR")
            # self.stderr.write(self.style.ERROR("錯誤：資料庫中找不到 VERCEL API 設定"))
            # 這裡不要 return，讓它繼續執行 B 部分
            # return
        # API_BASE=f'{API_BASE}/list2',
        HEADERS = {'Authorization': f'Bearer {API_KEY}'}

        # 2. 查詢當天文件列表 (模擬 dms_main.html 中的查詢邏輯)
        target_date = datetime.now().strftime('%Y-%m-%d')
        params = {
            # 'remote_date': target_date,
            'prefix': f'dailymanagement/{target_date}',
            'process': 'dailymanagement'
        }

        progress.log(f"正在查詢日期 {target_date} 的遠程 DAILY 文件...")
        session = requests.Session()
        session.headers.update(
            {'Authorization': f'Bearer {API_KEY}'}
        )

        try:
            # 這裡的 URL 組合需根據你的實際 API 路由調整，通常是 API_BASE 或其子路徑
            response = session.get(API_BASE + '/list2', params=params, headers=HEADERS, timeout=30)
            # response = requests.get(API_BASE+'/list2', params=params, headers=HEADERS, timeout=30)

            res_data = response.json()
            if not res_data.get('files'):
                progress.log("Error", level="ERROR")
                # self.stderr.write(f"查詢失敗: {res_data.get('error')}")
                # return
                raise Exception(f"查詢失敗: {res_data.get('error')}")

            # remote_files = [f['filename'] for f in res_data.get('files', []) if f.get('filename')]
            files = res_data.get('files', [])
            extensions = tuple(['.' + ext for ext in 'json'.split(';')])
            remote_files = []
            if files:
                remote_files = [
                    {'filename': item['path']}
                    for item in files
                    if item.get('path', '').lower().endswith(extensions)
                ]
            print(f'查到的文件:{remote_files}')
        except Exception as e:
            progress.log("Error", level="ERROR")
            # self.stderr.write(self.style.ERROR(f"API 請求異常: {str(e)}"))
            # return
            raise Exception(f"API 請求異常: {str(e)}")

        if not files:
            progress.log("今天沒有可供匯入的 JSON 文件。")
            return

        # 3. 處理文件流程
        download_url = f"{API_BASE}/download2"  # 根據 dailymanage.py 配置
        delete_url = f"{API_BASE}/delete2"

        for idx, relative_path in enumerate(remote_files, 1):

            filename = relative_path.get('filename').split('/')[-1]
            remote_path = relative_path.get('filename')
            progress.log(f"[{idx}/{len(remote_files)}] 處理中: {filename}")

            try:
                # 下載文件
                # down_res = requests.get(download_url, params={'file': remote_path}, headers=HEADERS, stream=True)
                down_res = session.get(download_url, params={'file': remote_path}, headers=HEADERS, stream=True)

                temp_dir = os.path.join(settings.MEDIA_ROOT, 'DAILY', 'dailymanagement', target_date)
                os.makedirs(temp_dir, exist_ok=True)
                local_path = os.path.join(temp_dir, filename)

                with open(local_path, 'wb') as f:
                    for chunk in down_res.iter_content(chunk_size=8192):
                        f.write(chunk)

                # 4. 核心導入動作：使用 transaction 確保資料完整性
                # 呼叫 data_importfromfile 並指定 actiontype='DAILY'

                with transaction.atomic():
                    # 這個函數內含：1. 解析 JSON 2. 刪除舊數據 3. bulk_create 明細
                    result = data_importfromfile(local_path, actiontype='DAILY')

                if result != "Unknown":  # 假設導入成功會回傳特定訊息
                    # 5. 導入成功後，刪除遠端文件
                    # del_res = requests.post(delete_url, params={'file': remote_path}, headers=HEADERS)
                    del_res = session.post(delete_url, params={'file': remote_path}, headers=HEADERS)
                    print(remote_path)
                    if del_res.status_code == 200:
                        progress.log(f"完成：{filename} 已導入並刪除遠端")
                    else:
                        progress.log(f"已導入但遠端刪除失敗: {filename}")

            except Exception as e:
                progress.log("Error", level="ERROR")
                # self.stderr.write(self.style.ERROR(f"文件 {filename} 處理失敗: {str(e)}"))

        # 生成是總計文件
        try:
            DAILYQTY_PATH = gendailqty(target_date)
            print(f'DAILYQTY_PATH:{DAILYQTY_PATH}')
            result = data_importfromfile(DAILYQTY_PATH, actiontype='DAILY')
            progress.log(f'日產值處理結果:{result}')
        except Exception as e:
            progress.log("Error", level="ERROR")
            # self.stderr.write(self.style.ERROR(f"DAILY QTY {filename} 處理失敗: {str(e)}"))
        progress.log("所有任務執行完畢。")



