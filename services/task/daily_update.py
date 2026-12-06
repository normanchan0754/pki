# pki/tasks/daily_update.py
import pandas as pd
from django.db import transaction
from pki.connect_server import query_sql, query_sql_chunks
def execute(data, context):
    """
    從 Vercel 下載當天 DAILY JSON，
    導入資料庫，成功後刪除遠端檔案，
    最後產生並導入 DAILY QTY。
    """
    from pki.progress import Progress
    import os
    import requests
    from datetime import datetime
    from django.conf import settings
    from pki.models import Basedata
    from pki.data_import import data_importfromfile, gendailqty

    def message(progress=None,text='', current=None, total=None):
        progress.log(text)
        # if progress:
        #     progress.update(
        #         current=current,
        #         total=total,
        #         message=text,
        #     )

    task_id = data["task"]

    with Progress(
        task=task_id,
        module="DAILY_UPDATE",
        total=100,
        message="Starting..."
    ) as progress:
        print(f'DAILY IMPORT import.....')
        # =========================================================
        # 1. 取得 VERCEL API 設定
        # =========================================================
        try:
            configs = {x.mydesc: x.para1 for x in Basedata.objects.filter(myname='VERCEL')}
            API_BASE = configs['URL']
            API_KEY = configs['API_KEY']

        except Exception as e:
            raise Exception(f"找不到 VERCEL API 設定：{e}")

        HEADERS = {
            'Authorization': f'Bearer {API_KEY}'
        }

        # =========================================================
        # 2. 查詢今天的 DAILY 文件
        # =========================================================
        target_date = datetime.now().strftime('%Y-%m-%d')

        params = {
            'prefix': f'dailymanagement/{target_date}',
            'process': 'dailymanagement'
        }

        message(progress,f"正在查詢日期 {target_date} 的遠程 DAILY 文件...")
        session = requests.Session()
        session.headers.update(HEADERS)

        try:
            response = session.get(
                API_BASE + '/list2',
                params=params,
                timeout=30
            )

            response.raise_for_status()
            res_data = response.json()

        except Exception as e:
            raise Exception(f"Vercel API 請求失敗：{e}")

        files = res_data.get('files', [])

        extensions = ('.json',)

        remote_files = [
            {'filename': item['path']}
            for item in files
            if item.get('path', '').lower().endswith(extensions)
        ]

        if not remote_files:
            message(progress,"今天沒有可供匯入的 JSON 文件。")
        else:
            message(progress,f"查到 {len(remote_files)} 個 DAILY JSON 文件")

        # =========================================================
        # 3. 下載、導入、刪除遠端文件
        # =========================================================
        download_url = f"{API_BASE}/download2"
        delete_url = f"{API_BASE}/delete2"
        total = len(remote_files)
        for idx, relative_path in enumerate(remote_files, 1):
            remote_path = relative_path['filename']
            filename = remote_path.split('/')[-1]
            message(progress,
                f"[{idx}/{total}] 處理中：{filename}",
                current=idx - 1,
                total=total + 1,
            )

            try:
                # -------------------------------------------------
                # 下載
                # -------------------------------------------------
                down_res = session.get(
                    download_url,
                    params={'file': remote_path},
                    stream=True,
                    timeout=120
                )

                down_res.raise_for_status()

                temp_dir = os.path.join(
                    settings.MEDIA_ROOT,
                    'DAILY',
                    'dailymanagement',
                    target_date
                )

                os.makedirs(temp_dir, exist_ok=True)

                local_path = os.path.join(
                    temp_dir,
                    filename
                )

                with open(local_path, 'wb') as f:
                    for chunk in down_res.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)

                # -------------------------------------------------
                # 導入
                # -------------------------------------------------
                with transaction.atomic():

                    result = data_importfromfile(
                        local_path,
                        actiontype='DAILY'
                    )

                if result == "Unknown":
                    raise Exception(
                        f"資料導入結果為 Unknown：{filename}"
                    )

                # -------------------------------------------------
                # 導入成功才刪除遠端
                # -------------------------------------------------
                del_res = session.post(
                    delete_url,
                    params={'file': remote_path},
                    timeout=30
                )

                if del_res.status_code == 200:
                    message(progress,
                        f"完成：{filename} 已導入並刪除遠端",
                        current=idx,
                        total=total + 1,
                    )

                else:
                    message(progress,
                        f"已導入，但遠端刪除失敗：{filename}",
                        current=idx,
                        total=total + 1,
                    )

            except Exception as e:
                # 單一文件失敗不要影響其他 DAILY
                message(progress,
                    f"文件 {filename} 處理失敗：{e}"
                )

        # =========================================================
        # 4. 產生 DAILY QTY
        # =========================================================
        message(progress,"開始產生 DAILY QTY...")
        try:

            DAILYQTY_PATH = gendailqty(target_date)

            message(progress,
                f"DAILY QTY 文件：{DAILYQTY_PATH}"
            )

            result = data_importfromfile(
                DAILYQTY_PATH,
                actiontype='DAILY'
            )

            message(progress,
                f"日產值處理結果：{result}"
            )

        except Exception as e:

            raise Exception(
                f"DAILY QTY 處理失敗：{e}"
            )

        message(progress,
            "所有 DAILY 任務執行完畢。",
            current=total + 1,
            total=total + 1,
        )

        return {
            'date': target_date,
            'files': total,
            'result': 'SUCCESS',
        }

