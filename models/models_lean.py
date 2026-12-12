from django.db import models
import json,os
from ..models.models_base import *
from django.utils import timezone
from django.db.models import Sum
from django.core.exceptions import ValidationError
from openpyxl.drawing.image import Image as ExcelImage

class GraphModel(models.Model):
    graph_data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Workflow {self.id} - {self.created_at}"


class Lean_Files(models.Model):  # 用於存取各種結果文件給下載
    CATALOG_CHOICES = (
        ('0', 'PROCESS'),
        ('1', 'Human-machine diagram'),
    )
    catalog_text = models.CharField(verbose_name='文件分類', max_length=2, choices=CATALOG_CHOICES, blank=False, null=False)
    style_text = models.ForeignKey(Style_fty, on_delete=models.CASCADE, related_name='style')
    log_date = models.DateTimeField(auto_now=True)
    # 新增版本號欄位
    version_code = models.CharField(
        max_length=20,
        verbose_name='版本號',
        editable=False,  # 設置為不可手動編輯，由系統自動生成
        null=True,
        blank=True)
    memo_text = models.CharField(u'MEMO', max_length=60, blank=False, unique=False)
    F_file = models.FileField(verbose_name='文件名', upload_to='LEANFILES', blank=True,
                              null=True)

    para1 = models.CharField(u'参数1', max_length=200, blank=True, help_text='参数1',
                             unique=False)
    para2 = models.CharField(u'参数2', max_length=40, blank=True, help_text='参数2',
                             unique=False)
    para3 = models.CharField(u'参数3', max_length=40, blank=True, help_text='参数3',
                             unique=False)
    para4 = models.CharField(u'参数4', max_length=40, blank=True, help_text='参数4',
                             unique=False)
    menu_text = models.TextField(blank=True, help_text='', verbose_name='使用說明')

    def save(self, *args, **kwargs):
        # 僅在「新增」資料且版本號為空時自動生成
        if not self.version_code:
            today_str = timezone.now().strftime('%Y%m%d')  # 格式如：20251217
            # 獲取當天已經生成的記錄數量，用來做後綴序號 (可選)
            count_today = Lean_Files.objects.filter(
                version_code__startswith=today_str
            ).count() + 1

            # 生成最終版本號，例如：VER-20251217-001
            self.version_code = f"VER-{today_str}-{count_today:03d}"
        super(Lean_Files, self).save(*args, **kwargs)

    class Meta:
        verbose_name = u'0.5 工序文件分廠'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.catalog_text


class ProductionProcess(models.Model):
    """
    生產效率數據 - 工序標準工時 (SMV) 資料表
    """
    # ------------------ 基本識別資訊 ------------------
    # 序號 (通常 Django 會自動創建 auto-increment primary key，此處作為數據中的序號)
    version_code = models.CharField(
        max_length=50,
        verbose_name='版本號',
        help_text='工序表的版本號',
        null=True, blank=True
    )
    sequence_number = models.IntegerField(
        verbose_name='序號',
        unique=True,
        help_text='數據中的工序序號'
    )

    # ------------------ 工區與流程定位 ------------------
    # work_area_code = models.CharField(
    #     max_length=10,
    #     verbose_name='工區',
    #     help_text='工區代號'
    # )
    work_area_code = models.ForeignKey(work_area, on_delete=models.CASCADE, related_name='work_area')
    # major_section_code = models.CharField(
    #     max_length=10,
    #     verbose_name='大段',
    #     help_text='大段代號'
    # )
    major_section_code = models.ForeignKey(major_section, on_delete=models.CASCADE, related_name='major_section')
    # 可計工票 (部門/個人)
    ticket_calculation_basis = models.CharField(
        max_length=20,
        verbose_name='可計工票',
        help_text='計算工票的依據（部門或個人）',
        null=True, blank=True
    )
    # 線內線外 (B.線外加工)
    in_out_line = models.CharField(
        max_length=50,
        verbose_name='線內線外',
        help_text='工序是在線內還是線外加工',
        null=True, blank=True
    )

    # 前後段 (該欄位為空，可設為 CharField 允許空值)
    pre_post_process = models.CharField(
        max_length=50,
        verbose_name='前後段',
        help_text='用於標記工序屬於前段或後段，允許為空',
        null=True, blank=True
    )

    # 下線工序 (布爾值)
    is_offline_process = models.BooleanField(
        verbose_name='下線工序',
        default=False,
        help_text='是否為下線工序 (True/False)'
    )

    # ------------------ 工序細節與工時計算 ------------------

    process_code = models.CharField(
        max_length=50,
        verbose_name='工序代號'
    )

    # 中文名稱 (該欄位為空，允許空值)
    chinese_name = models.CharField(
        max_length=100,
        verbose_name='中文名稱',
        null=True, blank=True
    )

    # 工序名稱 (該欄位為空，允許空值)
    process_name = models.CharField(
        max_length=100,
        verbose_name='工序名稱',
        null=True, blank=True
    )

    # TPS (時間標準系統，例如 T)
    tps = models.CharField(
        max_length=10,
        verbose_name='TPS',
        help_text='時間標準系統類型',
        null=True, blank=True
    )

    # 原始秒數
    original_seconds = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        verbose_name='原始秒數',
        help_text='基於時間研究的原始秒數'
    )

    # 封膠&充絨加成數(%)
    extra_allowance_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        verbose_name='封膠&充絨加成數(%)',
        default=0.00
    )

    # 工序倍數
    process_multiplier = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        verbose_name='工序倍數',
        default=1.00
    )

    # 標準秒數 (最終 SMV)
    standard_seconds = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        verbose_name='標準秒數',
        help_text='最終計算出的標準秒數 (SMV)'
    )

    # 機器跑動秒數
    machine_running_seconds = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        verbose_name='機器跑動秒數',
        default=0.00
    )

    # 人員動作秒數
    worker_motion_seconds = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        verbose_name='人員動作秒數',
        default=0.00
    )

    # ------------------ 輔助計算參數 (可為空) ------------------

    # 片數 (常用於計算)
    pieces_count = models.IntegerField(
        verbose_name='片數',
        null=True, blank=True
    )

    # 針數 (常用於計算)
    stitches_count = models.IntegerField(
        verbose_name='針數',
        null=True, blank=True
    )

    # 充絨口數 (常用於計算)
    filling_ports_count = models.IntegerField(
        verbose_name='充絨口數',
        null=True, blank=True
    )

    # ------------------ 設備細節 (可為空) ------------------

    machine_code = models.CharField(
        max_length=50,
        verbose_name='機台',
        null=True, blank=True
    )
    machine_name = models.CharField(
        max_length=100,
        verbose_name='機台名稱',
        null=True, blank=True
    )
    needle_code = models.CharField(
        max_length=50,
        verbose_name='車針代號',
        null=True, blank=True
    )
    needle_model = models.CharField(
        max_length=50,
        verbose_name='機針型號',
        null=True, blank=True
    )
    presser_foot_code = models.CharField(
        max_length=50,
        verbose_name='壓腳代號',
        null=True, blank=True
    )
    presser_foot_spec = models.CharField(
        max_length=50,
        verbose_name='壓腳規格',
        null=True, blank=True
    )

    # 備註
    notes = models.TextField(
        verbose_name='備註',
        null=True, blank=True
    )

    class Meta:
        verbose_name = '0.6 生產工序標準工時'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f"{self.process_code} - {self.major_section_code}"

def validate_svg_or_image(value):
    ext = os.path.splitext(value.name)[1].lower()

    allowed_ext = ['.svg', '.png', '.jpg', '.jpeg', '.webp']

    if ext not in allowed_ext:
        raise ValidationError('只允許上傳 SVG / PNG / JPG / WEBP 圖片')
class MachineModel(models.Model):
    code = models.CharField(max_length=20, unique=True, verbose_name='機器代碼')
    name = models.CharField(max_length=100, verbose_name='機器名稱')

    description = models.TextField(blank=True, null=True, verbose_name='說明')

    # 大圖片：Modal 裡顯示
    image = models.ImageField(
        upload_to='machine_models/',
        blank=True,
        null=True,
        verbose_name='機器圖片'
    )

    # 小圖片 / icon：Builder 卡片、Excel 可用
    icon = models.ImageField(
        upload_to='machine_models/icons/',
        blank=True,
        null=True,
        verbose_name='機器小圖標'
    )

    is_active = models.BooleanField(default=True, verbose_name='啟用')
    sort_order = models.IntegerField(default=0, verbose_name='排序')

    class Meta:
        ordering = ['sort_order', 'code']
        verbose_name = 'Lean.Machine Model'
        verbose_name_plural = 'Lean.Machine Model'

    def __str__(self):
        return f'{self.code} - {self.name}'
class Layout(models.Model):
    style_no = models.CharField(
        max_length=50,
        db_index=True
    )

    version = models.CharField(
        max_length=50
    )

    description = models.CharField(
        max_length=200,
        blank=True
    )

    sam = models.IntegerField(
        default=0
    )
    target = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )
    operation_count = models.IntegerField(
        default=0
    )

    workstation_count = models.IntegerField(
        default=0
    )

    balance_rate = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=0
    )
    remark = models.CharField(
        max_length=200,
        blank=True
    )
    status = models.CharField(
        max_length=20,
        default='Draft'
    )

    create_date = models.DateTimeField(
        auto_now_add=True
    )

    update_date = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ['-update_date']


class LayoutImportFile(models.Model):
    layout = models.ForeignKey(
        Layout,
        on_delete=models.CASCADE
    )

    file_name = models.CharField(
        max_length=200
    )

    upload_file = models.FileField(
        upload_to='layout_excel/'
    )

    create_date = models.DateTimeField(
        auto_now_add=True
    )


# 以為工序合並
# 工序主檔
class Operation(models.Model):
    layout = models.ForeignKey(
        Layout,
        related_name='operations',
        on_delete=models.CASCADE
    )
    style_no = models.CharField(
        max_length=50,
        db_index=True
    )
    seq_no = models.IntegerField()
    op_code = models.CharField(
        max_length=30
    )
    op_name = models.CharField(
        max_length=200
    )
    ie_time = models.IntegerField(
        default=0
    )
    machine_type = models.CharField(
        max_length=50,
        blank=True
    )

    section = models.CharField(
        max_length=50,
        blank=True
    )

    skill_level = models.IntegerField(
        default=1
    )

    predecessor = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL
    )

    # ---------- OP 拆分 ----------
    # 拆分出來的子 OP 指向原本的 OP
    parent_operation = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='split_children'
    )

    # 子 OP 的順序（1, 2, 3...）；一般 OP 為 0
    split_no = models.IntegerField(
        default=0
    )

    # 原 OP 已被拆分：保留作為還原依據，但不顯示在 OP 池
    is_split = models.BooleanField(
        default=False
    )

    class Meta:
        ordering = ['seq_no', 'split_no']


class WorkStation(models.Model):
    layout = models.ForeignKey(
        Layout,
        related_name='workstations',
        on_delete=models.CASCADE
    )
    ws_code = models.CharField(
        max_length=20
    )

    ws_name = models.CharField(
        max_length=100
    )

    operator_qty = models.IntegerField(
        default=1
    )
    section = models.CharField(
        max_length=50,
        default='L',
        blank=True
    )
    remark = models.TextField(
        blank=True
    )


class LayoutRelationship(models.Model):
    """
    保存 BUILDER 中的 Relationships / Operation Flow 画布。

    每个 Layout 可以保存两套独立画布：

    1. machine_group
       按 Workstation 内的 Machine Group 建立关系。

    2. operation
       按单个 Operation 建立关系。
    """

    MODE_MACHINE_GROUP = 'machine_group'
    MODE_OPERATION = 'operation'

    MODE_CHOICES = [
        (
            MODE_MACHINE_GROUP,
            'Machine Group Relationships',
        ),
        (
            MODE_OPERATION,
            'Operation Relationships',
        ),
    ]

    layout = models.ForeignKey(
        Layout,
        on_delete=models.CASCADE,
        related_name='relationships',
    )

    mode = models.CharField(
        max_length=30,
        choices=MODE_CHOICES,
    )

    """
    完整的 Drawflow export() 数据，例如：

    {
        "drawflow": {
            "Home": {
                "data": {
                    ...
                }
            }
        }
    }
    """
    graph_data = models.JSONField(
        default=dict,
        blank=True,
    )

    """
    保存从 Drawflow 连接中整理出来的关系数据。

    格式例如：

    {
        "MG-10-1K": [],
        "MG-11-VS3": ["MG-10-1K"]
    }

    operation 模式则可能是：

    {
        "DETAIL-101": [],
        "DETAIL-102": ["DETAIL-101"]
    }
    """
    relationship_data = models.JSONField(
        default=dict,
        blank=True,
    )

    """
    保存画布节点当前对应的 Process 数据快照。

    后续即使 Builder 中工序名称、机器或 IE 改动，
    也可以判断保存时的资料与当前资料是否一致。
    """
    process_data = models.JSONField(
        default=list,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    'layout',
                    'mode',
                ],
                name='unique_layout_relationship_mode',
            ),
        ]

        ordering = [
            'layout_id',
            'mode',
        ]

    def __str__(self):
        return (
            f'{self.layout_id} - '
            f'{self.get_mode_display()}'
        )
    
class OperationGroup(models.Model):
    layout = models.ForeignKey(
        Layout,
        on_delete=models.CASCADE
    )

    workstation = models.ForeignKey(
        WorkStation,
        on_delete=models.CASCADE
    )
    group_name = models.CharField(max_length=100)
    sort_no = models.IntegerField(
        default=0
    )

    @property
    def total_ie(self):
        return (
                self.details.aggregate(
                    total=Sum(
                        'operation__ie_time'
                    )
                )['total']
                or 0
        )


class OperationGroupDetail(models.Model):
    machine_model = models.ForeignKey(
        MachineModel,
        blank=True,
        null=True,
        on_delete=models.SET_NULL
    )
    # 这个是workstaion
    group = models.ForeignKey(
        OperationGroup,
        related_name='details',
        on_delete=models.CASCADE
    )

    operation = models.ForeignKey(
        Operation,
        on_delete=models.CASCADE
    )

    machine_type = models.CharField(
        max_length=50,
        blank=True,
        default=''
    )
    sort_no = models.IntegerField(
        default=0
    )


# 工作站


class LayoutVersion(models.Model):
    style_no = models.CharField(
        max_length=50
    )

    version_no = models.IntegerField()

    json_data = models.JSONField()

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    sort_no = models.IntegerField(
        default=0,
        db_index=True
    )


# 生產線
class LineLayout(models.Model):
    style_no = models.CharField(
        max_length=50
    )

    version = models.IntegerField(
        default=1
    )

    target_qty = models.IntegerField(
        default=0
    )

    working_hours = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=8
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )


# 工作站GROUP
class WorkStationGroup(models.Model):
    workstation = models.ForeignKey(
        WorkStation,
        on_delete=models.CASCADE
    )

    sequence = models.IntegerField()

    custom_name = models.CharField(
        max_length=100
    )


# GROUP 工序
class GroupOperation(models.Model):
    group = models.ForeignKey(
        WorkStationGroup,
        related_name='operations',
        on_delete=models.CASCADE
    )

    operation = models.ForeignKey(
        Operation,
        on_delete=models.CASCADE
    )

    sequence = models.IntegerField(
        default=0
    )
