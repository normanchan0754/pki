from django.db import models


class InvOpening(models.Model):
    """庫存預計：起始半年度的期初庫存（金額、數量）"""
    factory = models.CharField('工廠', max_length=8, blank=True, default='')
    halfyear = models.CharField('起始半年度', max_length=10)      # 如 2026-2nd
    open_amt = models.DecimalField('期初庫存金額', max_digits=16, decimal_places=2, default=0)
    open_qty = models.DecimalField('期初庫存數量', max_digits=14, decimal_places=0, default=0)
    updated = models.DateTimeField('更新時間', auto_now=True)

    class Meta:
        verbose_name = '庫存預計期初'
        verbose_name_plural = verbose_name
        unique_together = [('factory', 'halfyear')]

    def __str__(self):
        return f'{self.factory} {self.halfyear}: {self.open_amt} / {self.open_qty}'


class InvForecast(models.Model):
    """庫存預計：每月預計產值（手動輸入；沒有輸入的月份使用 DialyFob 的實際產出）"""
    factory = models.CharField('工廠', max_length=8, blank=True, default='')
    month = models.CharField('月份', max_length=6)                # 如 202612
    fcst_amt = models.DecimalField('預計產值金額', max_digits=16, decimal_places=2, null=True, blank=True)
    fcst_qty = models.DecimalField('預計產量', max_digits=14, decimal_places=0, null=True, blank=True)
    updated = models.DateTimeField('更新時間', auto_now=True)

    class Meta:
        verbose_name = '庫存預計產值'
        verbose_name_plural = verbose_name
        ordering = ['factory', 'month']
        unique_together = [('factory', 'month')]

    def __str__(self):
        return f'{self.factory} {self.month}: {self.fcst_amt} / {self.fcst_qty}'
