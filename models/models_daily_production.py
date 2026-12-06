from django.conf import settings
from django.db import models
from django.db.models import Q
from datetime import date
from decimal import Decimal
# python manage.py shell
# from django.db import transaction
# from pki.models import DailyPlan, DailyPlanChangeLog
#
# with transaction.atomic():
#     # 1. 清除所有排程修改記錄
#     DailyPlanChangeLog.objects.all().delete()
#
#     # 2. 清除所有排程及 CASCADE 關聯資料
#     DailyPlan.objects.all().delete()
#
# print("Daily Plan 測試資料已清除")

class DailyPlan(models.Model):

    class SortMode(models.TextChoices):
        COL_SIZE = 'COL_SIZE', 'COL + SIZE'
        CRD_COL_SIZE = 'CRD_COL_SIZE', 'CRD + COL + SIZE'
        MANUAL = 'MANUAL', 'Manual'

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        CLOSED = 'CLOSED', 'Closed'

    name = models.CharField(max_length=100)

    start_date = models.DateField()
    end_date = models.DateField()

    sort_mode = models.CharField(
        max_length=20,
        choices=SortMode.choices,
        default=SortMode.CRD_COL_SIZE,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'daily_plan'
        ordering = ['-id']


class DailyPlanCapacity(models.Model):

    group_text = models.CharField(
        max_length=50,
        unique=True,
    )

    #這個準備刪除
    capacity_int = models.PositiveIntegerField(
        default=500
    )



    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'daily_plan_capacity'


class DailyPlanCapacityOverride(models.Model):

    group = models.ForeignKey(
        DailyPlanCapacity,
        on_delete=models.CASCADE,
        related_name='overrides',
    )

    plan_date = models.DateField()
    capacity_int = models.PositiveIntegerField(default=500)

    class Meta:
        db_table = 'daily_plan_capacity_override'
        constraints = [
            models.UniqueConstraint(
                fields=['group', 'plan_date'],
                name='uq_daily_capacity_override'
            )
        ]

class DailyPlanItem(models.Model):

    plan = models.ForeignKey(
        DailyPlan,
        on_delete=models.CASCADE,
        related_name='items',
    )

    work_order_no = models.CharField(max_length=100)

    style_text = models.CharField(max_length=100)
    ftystyle_text = models.CharField(max_length=20, blank=True, default='')
    Similar_text = models.CharField(max_length=50, blank=True, default='')
    group_text = models.CharField(max_length=50)
    actual_group_text = models.CharField(max_length=50,blank=True, null=True)
    mpo_text = models.CharField(max_length=100)
    cpo_text = models.CharField(max_length=100)
    col_text = models.CharField(max_length=50)
    size_text = models.CharField(max_length=50)

    orderqty_int = models.PositiveIntegerField(default=0)
    planqty_int = models.PositiveIntegerField(default=0)

    crd_date = models.DateField(null=True, blank=True)

    # SIZE 的順序
    size_sn = models.IntegerField(default=9999)

    # 人工排序
    sort_order = models.PositiveIntegerField(default=0)

    locked = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'daily_plan_item'

        constraints = [
            models.UniqueConstraint(
                fields=[
                    'plan',
                    'work_order_no',
                    'group_text',
                    'mpo_text',
                    'cpo_text',
                    'col_text',
                    'size_text',
                ],
                name='uq_daily_plan_item_key'
            )
        ]

        indexes = [
            models.Index(fields=['plan', 'group_text']),
            models.Index(fields=['work_order_no']),
            models.Index(fields=['crd_date']),
        ]
class DailyPlanItemSource(models.Model):

    item = models.ForeignKey(
        DailyPlanItem,
        on_delete=models.CASCADE,
        related_name='sources',
    )

    work_order_id = models.BigIntegerField()

    source_qty_int = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'daily_plan_item_source'

        constraints = [
            models.UniqueConstraint(
                fields=['item', 'work_order_id'],
                name='uq_daily_plan_source'
            )
        ]

        indexes = [
            models.Index(fields=['work_order_id']),
        ]

class DailyPlanAllocation(models.Model):

    item = models.ForeignKey(
        DailyPlanItem,
        on_delete=models.CASCADE,
        related_name='allocations',
    )

    plan_date = models.DateField()

    qty_int = models.PositiveIntegerField(default=0)

    # True 表示人工修改，重新排程時保留
    is_manual = models.BooleanField(default=False)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'daily_plan_allocation'

        constraints = [
            models.UniqueConstraint(
                fields=['item', 'plan_date'],
                name='uq_daily_plan_allocation'
            )
        ]

        indexes = [
            models.Index(fields=['plan_date']),
        ]

class DailyPlanChangeLog(models.Model):

    plan = models.ForeignKey(
        DailyPlan,
        on_delete=models.PROTECT,
        related_name='change_logs',
    )

    item_id_snapshot = models.BigIntegerField()
    allocation_id_snapshot = models.BigIntegerField(
        null=True,
        blank=True,
    )

    plan_date = models.DateField(null=True, blank=True)

    action = models.CharField(max_length=30)

    old_qty = models.IntegerField(null=True, blank=True)
    new_qty = models.IntegerField(null=True, blank=True)

    changed_by = models.CharField(max_length=100, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'daily_plan_change_log'
        ordering = ['-changed_at']

class DailyPlanGroupCapacity(models.Model):
    plan = models.ForeignKey(
        'DailyPlan',
        on_delete=models.CASCADE,
        related_name='group_capacities'
    )
    group_text = models.CharField(max_length=100)
    capacity_int = models.PositiveIntegerField(default=500)
    capacity_per_hour = models.DecimalField(max_digits=9, decimal_places=2,
        default=Decimal('0.00'), )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['plan', 'group_text'],
                name='unique_dailyplan_group_capacity'
            )
        ]


class DailyPlanDateCapacity(models.Model):
    plan = models.ForeignKey(
        'DailyPlan',
        on_delete=models.CASCADE,
        related_name='date_capacities'
    )
    group_text = models.CharField(max_length=100)
    plan_date = models.DateField()
    capacity_int = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['plan', 'group_text', 'plan_date'],
                name='unique_dailyplan_date_capacity'
            )
        ]

# class FactoryCalendar(models.Model):
#     factory_text = models.CharField(
#         max_length=50,
#         default='PKI',
#         db_index=True,
#     )
#
#     work_date = models.DateField(
#         db_index=True,
#     )
#
#     work_hours = models.DecimalField(
#         max_digits=4,
#         decimal_places=1,
#         default=Decimal('8.0'),
#     )
#
#     ot_hours = models.DecimalField(
#         max_digits=4,
#         decimal_places=1,
#         default=Decimal('0.0'),
#     )
#
#     is_workday = models.BooleanField(
#         default=True,
#     )
#
#     remark = models.CharField(
#         max_length=200,
#         blank=True,
#         default='',
#     )
#
#     updated_at = models.DateTimeField(auto_now=True)
#
#     class Meta:
#         verbose_name = u'Daily - Factory Calendar'
#         verbose_name_plural = verbose_name
#         db_table = 'factory_calendar'
#         ordering = ['work_date']
#         constraints = [
#             models.UniqueConstraint(
#                 fields=['factory_text', 'work_date'],
#                 name='uq_factory_calendar_date',
#             ),
#             models.CheckConstraint(
#                 condition=Q(work_hours__gte=0),
#                 name='ck_factory_work_hours',
#             ),
#             models.CheckConstraint(
#                 condition=Q(ot_hours__gte=0),
#                 name='ck_factory_ot_hours',
#             ),
#         ]
#
#     @property
#     def total_hours(self):
#         if not self.is_workday:
#             return Decimal('0.0')
#
#         return self.work_hours + self.ot_hours
#
#     @classmethod
#     def default_for_date(cls, work_date):
#         is_workday = work_date.weekday() != 6
#
#         return {
#             'is_workday': is_workday,
#             'work_hours': Decimal('8.0') if is_workday else Decimal('0.0'),
#             'ot_hours': Decimal('0.0'),
#         }
#
#     def __str__(self):
#         return f'{self.factory_text} | {self.work_date}'