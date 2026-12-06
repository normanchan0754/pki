import sys
import os
print("目前的搜索路徑:", sys.path[0])
import requests
import json
from datetime import datetime
from django.core.management.base import BaseCommand
from django.conf import settings
from django.db import transaction
from django.core.management.base import BaseCommand
# 匯入 Model
from pki.models.models_daily import dailymaster, dailydetail
from pki.models.models_base import Basedata
from pki.data_import import data_importfromfile,gendailqty
from pki.sunrise import gensunrisehour

class Command(BaseCommand):
    help = '自動化：查詢當天 Vercel DAILY 文件、下載、導入並刪除遠端文件'
    def handle(self, *args, **options):
        HANGINGLINES = Basedata.objects.filter(myname__startswith='SUN', para1='WORKLINE')  # 鏈接的串
        for LINE in HANGINGLINES:
            link = LINE.mydesc
            fac = LINE.myname.replace('SUN', '')
            result = gensunrisehour(link, fac)
            self.stdout.write(self.style.SUCCESS(f"完成{fac}吊挂线数据导入"))
