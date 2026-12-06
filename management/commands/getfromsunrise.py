from django.db import transaction
from django.core.management.base import BaseCommand
from pki.models.models_base import Basedata
from pki.sunrise import *

class Command(BaseCommand):
    def handle(self, *args, **options):
        constr='SUNC'
        q = Basedata.objects.filter(myname=constr)  # 鏈接的串
        link = q[0].mydesc
        print(f'link:{link}')

        df, df_rack = gensunrise(link, constr.replace('SUN', ''))

