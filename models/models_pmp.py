"""PMP models: independent process demand and machine scheduling data."""

# PMPPlan	一份 PMP 生產計劃的主檔，保存 PROCESS、開始日期、提前工作日、每日工時、換模工時及 DRAFT/CONFIRMED 狀態	保留
# PMPDemand	計劃內的 WORK ORDER 需求主資料	保留
# PMPDemandDetail	WORK ORDER 下的 MPO、CPO、COL、SIZE 數量明細	保留
# PMPDemandDue	明細對應的來源交期、來源分配 ID、最遲完成日期及最早開工日期	保留
# PMPProcessTask	把需求轉成實際加工任務，保存 PART、SIZE、MODEL、加工秒數及加工數量	保留
#
# PMPDailyAllocation	任務分配到每日的數量，供每日產能及機器排程使用	保留
# PMPMachineSchedule	真正的機器排程資料，保存機器、日期、順序、數量、加工時間、換模時間及確認/鎖定狀態	保留，作為唯一正式排程資料
# PMPMachineDateLock	鎖定某 PROCESS、機器及生產日期，避免全局重新排程佔用	保留
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q



class PMPPlan(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', '草稿'
        CONFIRMED = 'CONFIRMED', '已確認'

    name = models.CharField(max_length=120)
    process = models.CharField(max_length=30, db_index=True)
    source_plan_id = models.PositiveBigIntegerField(db_index=True)
    start_date = models.DateField()
    early_workdays = models.PositiveSmallIntegerField(default=1)
    daily_hours = models.DecimalField(max_digits=5, decimal_places=2, default=9)
    mold_change_hours = models.DecimalField(max_digits=5, decimal_places=2, default=4)
    source_order_date_required = models.BooleanField(default=True)  #要不要按計劃的順序做，還是滿足供應就可以
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    is_locked = models.BooleanField(default=False, db_index=True)
    source_signature = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    global_aps_confirmed_at= models.DateTimeField(null=True, blank=True,default=None)

    class Meta:
        indexes = [models.Index(fields=['process', 'status'])]

class PMPDemand(models.Model):
    plan = models.ForeignKey(PMPPlan, on_delete=models.CASCADE, related_name='demands')
    work_order_no = models.CharField(max_length=60)
    style_text = models.CharField(max_length=50, blank=True)
    group_text = models.CharField(max_length=40, blank=True) # ACTUAL GROUP
    pcgroup_text = models.CharField(max_length=40, blank=True)  # PC GROUP
    qty_int = models.PositiveIntegerField(default=0)  # garments, NOT processed pieces

    class Meta:
        constraints = [models.UniqueConstraint(fields=['plan', 'work_order_no'], name='pmp_uniq_plan_wd')]

class PMPDemandDetail(models.Model):
    demand = models.ForeignKey(PMPDemand, on_delete=models.CASCADE, related_name='details')
    mpo_text = models.CharField(max_length=60, blank=True)
    cpo_text = models.CharField(max_length=60, blank=True)
    col_text = models.CharField(max_length=30, blank=True)
    size_text = models.CharField(max_length=30)
    qty_int = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['demand', 'mpo_text', 'cpo_text', 'col_text', 'size_text'], name='pmp_uniq_demand_detail')]

class PMPDemandDue(models.Model):
    detail = models.ForeignKey(PMPDemandDetail, on_delete=models.CASCADE, related_name='dues')
    source_allocation_id = models.PositiveBigIntegerField()
    source_date = models.DateField()
    due_date = models.DateField()  # latest process completion date
    earliest_start_date = models.DateField(null=True, blank=True)  # manually editable earliest start
    qty_int = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['detail', 'source_allocation_id'], name='pmp_uniq_source_alloc')]
        indexes = [models.Index(fields=['due_date'])]

class PMPProcessTask(models.Model):
    """One task per source DailyPlanAllocation and PART; preserve original order."""
    demand = models.ForeignKey(PMPDemand, on_delete=models.CASCADE, related_name='tasks')
    source_due = models.ForeignKey(PMPDemandDue, on_delete=models.CASCADE, null=True, blank=True, related_name='process_tasks')
    source_sequence = models.PositiveIntegerField(default=0, db_index=True)
    part_no = models.CharField(max_length=50)
    size_text = models.CharField(max_length=30)
    model_text = models.CharField(max_length=50)
    pcs_per_garment = models.PositiveSmallIntegerField(default=1)
    takt_seconds = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    qty_int = models.PositiveIntegerField(default=0)  # processing units
    priority = models.PositiveIntegerField(default=0)
    is_manual = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['source_due', 'part_no', 'model_text'], name='pmp_uniq_source_part_model')]

class PMPDailyAllocation(models.Model):
    """Task production assignment; manual rows survive auto-rescheduling."""
    task = models.ForeignKey(PMPProcessTask, on_delete=models.CASCADE, related_name='allocations')
    prod_date = models.DateField()
    qty_int = models.PositiveIntegerField(default=0)
    is_manual = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['task', 'prod_date'], name='pmp_uniq_task_date')]
        indexes = [models.Index(fields=['prod_date'])]

class PMPMachineSchedule(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', '預覽'
        CONFIRMED = 'CONFIRMED', '已確認'

    task = models.ForeignKey(PMPProcessTask, on_delete=models.PROTECT, related_name='machine_schedules')
    allocation = models.ForeignKey(PMPDailyAllocation, on_delete=models.PROTECT, related_name='machine_schedules')
    machine_text = models.CharField(max_length=40)
    model_text = models.CharField(max_length=50)
    prod_date = models.DateField()
    sequence = models.PositiveSmallIntegerField(default=1)
    qty_int = models.PositiveIntegerField()
    production_minutes = models.PositiveIntegerField(default=0)
    changeover_minutes = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    is_locked = models.BooleanField(
        default=False,
        db_index=True,
        verbose_name='排程鎖定',
    )
    locked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pmp_machine_schedule_locks',
        verbose_name='鎖定人員',
    )
    locked_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='鎖定時間',
    )
    class Meta:
        indexes = [models.Index(fields=['machine_text', 'prod_date', 'status'])]
        constraints = [models.UniqueConstraint(fields=['machine_text', 'prod_date', 'sequence'], name='pmp_uniq_machine_slot')]
# 全局機器日期鎖定模型
class PMPMachineDateLock(models.Model):
    """Global lock for one process, machine and production date."""

    process = models.CharField(max_length=30, db_index=True)
    machine_text = models.CharField(max_length=40)
    prod_date = models.DateField()
    is_locked = models.BooleanField(default=True, db_index=True)
    note = models.CharField(max_length=200, blank=True)
    locked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pmp_machine_date_locks',
    )
    locked_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['process', 'machine_text', 'prod_date'],
                name='pmp_uniq_machine_date_lock',
            ),
        ]
        indexes = [
            models.Index(
                fields=['process', 'prod_date', 'is_locked'],
                name='pmp_mdate_lock_idx',
            ),
        ]

    def __str__(self):
        return f'{self.process} / {self.machine_text} / {self.prod_date}'



