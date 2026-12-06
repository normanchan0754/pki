import pandas as pd
from django.db import transaction
from django.utils import timezone
import os

def execute(data, context):
    from pki.progress import Progress
    from pki.models import TaskProgress,LOG_File,APS_File,BaseFile,Lean_Files,LayoutImportFile
    from django.db.models import Q
    from django.utils import timezone
    from datetime import date, timedelta,datetime
    from django.conf import settings

    def cleanup_unused_files(model, file_field, days=7):
        field = model._meta.get_field(file_field)
        upload_to = field.upload_to
        if callable(upload_to):
            raise ValueError('暫不支援 callable upload_to')
        file_dir = os.path.join(settings.MEDIA_ROOT, upload_to)
        used_files = set(model.objects.exclude(**{file_field: ''}).values_list(file_field, flat=True))

        if not os.path.exists(file_dir):
            return

        expire_time = timezone.now() - timedelta(days=days)
        print('ok===========================================')
        for filename in os.listdir(file_dir):
            file_path = os.path.join(file_dir, filename)

            if not os.path.isfile(file_path):
                continue

            relative_path = os.path.join(upload_to, filename).replace('\\', '/')

            # DB 還有引用
            if relative_path in used_files:
                continue

            expire_timestamp = expire_time.timestamp()

            if os.path.getmtime(file_path) >= expire_timestamp:
                continue
            # 文件未超過 days 天
            # if os.path.getmtime(file_path) >= expire_time:
            #     continue

            os.remove(file_path)
            print(f'Deleted: {file_path}')

    task_id = data["task"]
    with Progress(
        task=task_id,
        module="DATA_CLEAN",
        total=100,
        message="Starting..."
    ) as progress:
        print(f'DATA_CLEAN.....')
        with transaction.atomic():
            delete_date = timezone.now() + timedelta(days=-7)
            progress.log(f"開始CLEAN")
            progress.log(f"1.刪除TaskProgress")
            TaskProgress.objects.filter(started_at__lt=delete_date ).delete()
            print(f'TaskProgress 清潔完成.....')

        progress.log(f"2.刪除過期文件")
        progress.log(f"2.1 LOG_File")
        cleanup_unused_files(LOG_File, 'F_file')
        progress.log(f"2.2 APS_File")
        cleanup_unused_files(APS_File, 'F_file')
        progress.log(f"2.3 BaseFile")
        cleanup_unused_files(BaseFile, 'myfile')


