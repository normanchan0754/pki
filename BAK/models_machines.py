from django.db import models
from django.conf import settings
import pandas as pd
import numpy as np
import datetime
from django.db.models import JSONField
from ..models.models_base import Style_fty,Group



class mc_model(models.Model):
    name_text = models.CharField(max_length=14, unique=True,blank=True, verbose_name='模具')
    class Meta:
        verbose_name = u'11.1 模具'
        verbose_name_plural = verbose_name
    def __str__(self):
        return self.name_text

class mc_list(models.Model):
    choice_list = (
        ('MAY TUI', 'MAY TUI'),
        ('MAY THEU', 'MAY THEU'),
        ('MAY DOSO', 'MAY DOSO')
    )
    type_text = models.CharField(max_length=20,choices=choice_list, blank=False, help_text='TYPE',
                                  unique=True,verbose_name='設備')
    model_text = models.ManyToManyField(mc_model, blank=True)
    mc_name_text = models.CharField(max_length=10, default='', blank=False, verbose_name='機器名稱')

    class Meta:
        verbose_name = u'11.2 機器列表'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.mc_name_text

class mc_parts(models.Model):
    style_text = models.CharField(u'款號', max_length=30, blank=False,null=True, unique=False)
    ie_int=models.IntegerField(default=0, help_text='秒數',verbose_name='IE')
    used_bool = models.BooleanField(default=False, verbose_name='使用')
    class Meta:
        verbose_name = u'11.3 款式部件'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.style_text

class mc_parts_detail(models.Model):
    part = models.ForeignKey(mc_parts, on_delete=models.CASCADE, related_name='parts')
    size_text = models.CharField(max_length=20, blank=True, verbose_name='尺寸')
    model_text = models.ForeignKey(mc_model, on_delete=models.CASCADE, related_name='model_text',null=True,
    blank=True)
    class Meta:
        verbose_name = u'11.4 款式部件明細'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"part for {self.model_text}: {self.size_text}"

class po_master(models.Model):
    group_text = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='group')
    style_text = models.ForeignKey(mc_parts, on_delete=models.CASCADE, related_name='style')
    start_date = models.DateField(verbose_name='開始日期')
    end_date = models.DateField(verbose_name='結束日期')
    poqty_int=models.IntegerField(default=0, help_text='加工數量',verbose_name='加工數量')
    daily_int=models.IntegerField(default=0, help_text='日需求',verbose_name='日需求')
    ie_int=models.IntegerField(default=0, help_text='秒數',verbose_name='IE')  #直接取自PART,不要另外設置
    closed_bool=models.BooleanField(default=False, verbose_name='關閉')
    class Meta:
        verbose_name = u'11.5 加工主表'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"part for {self.group_text}: {self.style_text}"

class po_detail(models.Model):
    po_master = models.ForeignKey(po_master, on_delete=models.CASCADE, related_name='parts')
    size_text = models.CharField(max_length=20, blank=True, verbose_name='尺寸')
    priority_int=models.IntegerField(default=0, help_text='順序', verbose_name='順序')
    model_text = models.CharField(max_length=20, blank=True, verbose_name='模具')
    qty_int = models.IntegerField(default=0, help_text='數量', verbose_name='數量')

    class Meta:
        verbose_name = u'11.6 加工明細表'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"part for {self.po_master}"

class mc_plan(models.Model):
    mc_text = models.CharField(max_length=10, blank=True, verbose_name='機器')
    prod_date = models.DateField(verbose_name='生產日期')
    task_id = models.CharField(max_length=30, blank=True, verbose_name='任務號')
    group_text = models.CharField(max_length=10, blank=True, verbose_name='group')
    style_text = models.CharField(max_length=30, blank=True, verbose_name='style')
    size_text = models.CharField(max_length=20, blank=True, verbose_name='SIZE')
    model_text = models.CharField(max_length=20, blank=True, verbose_name='model')
    qty_int=models.IntegerField(default=0, help_text='數量', verbose_name='數量')
    hours_float=models.FloatField(default=0, null=True, verbose_name='使用小時')
    idle_float=models.FloatField(default=0, null=True, verbose_name='使用小時')
    class Meta:
        verbose_name = u'11.7 機器計劃'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"part for {self.mc_text}"

class po_plan(models.Model):
    task_id = models.CharField(max_length=30, blank=True, verbose_name='任務號')
    group_text = models.CharField(max_length=10, blank=True, verbose_name='group')
    style_text = models.CharField(max_length=30, blank=True, verbose_name='style')
    size_text = models.CharField(max_length=20, blank=True, verbose_name='SIZE')
    model_text = models.CharField(max_length=20, blank=True, verbose_name='model')
    qty_int=models.IntegerField(default=0, help_text='數量', verbose_name='數量')
    prod_date = models.DateField(verbose_name='生產日期')
    mc_text = models.CharField(max_length=10, blank=True, verbose_name='機器')
    start_date = models.DateTimeField(verbose_name='開始日期')
    end_date = models.DateTimeField(verbose_name='結束日期')
    due_date = models.DateField(verbose_name='貨期日期')
    hours_flaot=models.FloatField(default=0, null=True, verbose_name='使用小時')
    class Meta:
        verbose_name = u'11.8 生產計劃'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"PLAN for {self.group_text} :{self.style_text}"

