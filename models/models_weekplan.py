from django.db import models
from django.conf import settings
import pandas as pd
import numpy as np
import datetime
from ..models.models_base import Group
from ..models.models_pki01 import work_order
from django.db.models import Sum,Max
from django.core.exceptions import ValidationError

class weekplan_master(models.Model):   #取自派工單
    work_order_no = models.CharField(u'领单号', max_length=12, blank=False, unique=False)
    group_text = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='weekplan_master')
    ogroup_text = models.CharField(u'原始班', max_length=10, blank=True, unique=False)
    opoqty_int=models.IntegerField(default=0, help_text='派工數量',verbose_name='派工數量')
    start_date = models.DateField(verbose_name='開始日期')
    style_text = models.CharField(u'款號', max_length=30, blank=True, unique=False)
    poqty_int=models.IntegerField(default=0, help_text='加工數量',verbose_name='加工數量')
    daily_int=models.IntegerField(default=0, help_text='日需求',verbose_name='日需求')
    sizelist_text = models.CharField(max_length=100, blank=True, verbose_name='尺寸序')
    colorlist_text = models.CharField(max_length=100, blank=True, verbose_name='色組序')
    closed_bool=models.BooleanField(default=False, verbose_name='關閉')
    d1_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT1')
    d2_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT2')
    d3_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT3')
    d4_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT4')
    d5_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT5')
    d6_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT6')
    d7_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT7')
    d8_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT8')
    d9_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT9')
    d10_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT10')
    d11_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT11')
    d12_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT12')
    d13_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT13')
    d14_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT14')
    d15_int=models.IntegerField(default=1, help_text='目標產量',verbose_name='MT15')
    class Meta:
        verbose_name = u'3.81 周計劃主表'
        verbose_name_plural = verbose_name

    # def __str__(self):
    #     return f"part for {self.group_text}: {self.style_text}"

    def __str__(self):
        return self.work_order_no

class weekplan_detail(models.Model):  #派工單的明細
    weekplan_master = models.ForeignKey(weekplan_master, on_delete=models.CASCADE, related_name='weekplan_detail')
    col_text = models.CharField(max_length=50, verbose_name='色組')
    size_text = models.CharField(max_length=20, blank=True, verbose_name='尺寸')
    priority_int=models.IntegerField(default=0, help_text='順序', verbose_name='順序')
    qty_int = models.IntegerField(default=0, help_text='數量', verbose_name='數量')
    oqty_int = models.IntegerField(default=0, help_text='派工數量', verbose_name='派工數量')

    class Meta:
        verbose_name = u'3.81 周計劃明細表'
        verbose_name_plural = verbose_name
        unique_together = ('weekplan_master', 'col_text', 'size_text')

    def clean(self):
        work_order_no_from_master = self.weekplan_master.work_order_no
        detail_col_text = self.col_text
        detail_size_text = self.size_text


        total_order_qty_data = work_order.objects.filter(
            work_order_no=work_order_no_from_master,
            col_text=detail_col_text,
            size_text=detail_size_text
        ).aggregate(total_order_qty=Sum('orderqty_int'))

        total_order_qty = total_order_qty_data['total_order_qty'] or 0
        if total_order_qty == 0:
            raise ValidationError(
                f"派工單 với领单号'{work_order_no_from_master}', 色組'{detail_col_text}', 尺寸'{detail_size_text}'."
            )

        existing_qty_sum = weekplan_detail.objects.filter(
            weekplan_master__work_order_no=work_order_no_from_master,
            col_text=detail_col_text,
            size_text=detail_size_text
        ).exclude(pk=self.pk).aggregate(current_weekplan_total=Sum('qty_int'))['current_weekplan_total'] or 0

        total_qty_after_save = existing_qty_sum + self.qty_int
        if total_qty_after_save > total_order_qty:
            raise ValidationError(
                f" ({total_qty_after_save}) 领单号'{work_order_no_from_master}', "
                f"色組'{detail_col_text}', 尺寸'{detail_size_text}' "
                f"投產量 ({total_order_qty})."
            )

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self._update_weekplan_master_poqty()

    def delete(self, *args, **kwargs):
        master_to_update = self.weekplan_master
        super().delete(*args, **kwargs)
        self._update_weekplan_master_poqty(master_to_update)

    def _update_weekplan_master_poqty(self, master_obj=None):
        if master_obj is None:
            master_obj = self.weekplan_master

        total_qty_for_master = master_obj.weekplan_detail.aggregate(
            total_poqty=Sum('qty_int')
        )['total_poqty'] or 0

        if master_obj.poqty_int != total_qty_for_master:
            master_obj.poqty_int = total_qty_for_master
            master_obj.save(update_fields=['poqty_int'])
    def __str__(self):
        return f"{self.weekplan_master.work_order_no} - {self.col_text} - {self.size_text} ({self.qty_int})"

class weeklyplaned_detail(models.Model): #已經排入計劃的明細
    weekplan_master = models.ForeignKey(weekplan_master, on_delete=models.CASCADE, related_name='weeklyplaned_detail')
    col_text = models.CharField(max_length=50, verbose_name='色組')
    size_text = models.CharField(max_length=20, blank=True, verbose_name='尺寸')
    priority_int=models.IntegerField(default=0, help_text='順序', verbose_name='順序')
    qty_int = models.IntegerField(default=0, help_text='數量', verbose_name='數量')
    prod_date = models.DateField(blank=True, null=True,verbose_name='目標日期')

    class Meta:
        verbose_name = u'3.82 周計劃排表'
        verbose_name_plural = verbose_name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

    def __str__(self):
        return f"part for {self.weekplan_master}"