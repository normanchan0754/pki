from django.db import models
from django.conf import settings
import pandas as pd
import numpy as np
import datetime, re
from django.db.models import JSONField, UniqueConstraint
from django.db.models import Sum, Min, Max, Count
from django.core.exceptions import ValidationError


def convert_to_dict(input_list, delimiter='#', key_prefix='result'):
    """
    Converts a list of dictionaries to a new list of dictionaries,
    processing the 'result' string by splitting it into key-value pairs.

    Args:
        input_list: A list of dictionaries, where each dictionary
                    is expected to have a 'result' key (string) and a 'timestamp' key.
        delimiter: The delimiter string used to split the 'result' string. Defaults to '#'.
        key_prefix: The prefix for the keys generated from the split 'result' string. Defaults to 'result'.

    Returns:
        A new list of dictionaries. Each dictionary will contain the
        split 'result' values under keys prefixed with 'key_prefix_',
        the original 'timestamp', and the raw 'result' string.
    """
    output_list = []

    cleaned_part = input_list.replace('\r', '').replace('\n', '')
    result_parts = cleaned_part.split(delimiter)
    result_dict = {}
    non_empty_index = 0
    for part in result_parts:
        trimmed_part = part.strip().strip('"')
        result_dict[f'{key_prefix}_{non_empty_index}'] = trimmed_part
        non_empty_index += 1
        # 不要管是不是空
        # if trimmed_part:
        #     result_dict[f'{key_prefix}_{non_empty_index}'] = trimmed_part
        #     non_empty_index += 1
    output_item = {
        **result_dict,
    }
    #print(input_list, output_item)
    return output_item


class deptoptions(models.Model):
    ORDER_TYPE_CHOICES = [('DI', 'DI'), ('VE', 'VE')]
    barcodeDept = models.CharField(max_length=10, blank=True, verbose_name='dept')
    memo_text = models.CharField(max_length=60, blank=False, verbose_name='备注')  # 用来区分不同的部门，但都是FG
    process = models.CharField(max_length=10, blank=True, verbose_name='制程')
    nextprocess = models.CharField(max_length=10, blank=True, verbose_name='下一制程')
    specialChar = models.CharField(max_length=10, blank=True, verbose_name='特殊字符')
    splitChar = models.CharField(max_length=20, blank=True, verbose_name='分割符')
    keyPos = models.CharField(max_length=20, blank=True, verbose_name='KEYPOS')
    qtyPos = models.CharField(max_length=20, blank=True, verbose_name='QTYPOS')
    info = models.CharField(max_length=20, blank=True, verbose_name='显示串')
    scanType = models.CharField(max_length=20, blank=True, verbose_name='barcode')
    data = JSONField(null=True, blank=True)
    company = models.CharField(max_length=10, blank=True, verbose_name='COMPANY')
    ordertype_text = models.CharField(max_length=10, default='DI', choices=ORDER_TYPE_CHOICES)
    used_bool = models.BooleanField(default=False, verbose_name='启用')

    class Meta:
        verbose_name = u'10.0 dept_options'
        verbose_name_plural = verbose_name
        # 推荐使用 UniqueConstraint，因为它功能更强，且是 Django 官方目前的标准
        # constraints = [
        #     models.UniqueConstraint(
        #         fields=["barcodeDept", "process"],
        #         name='unique_deptoptions'
        #     )
        # ]
        unique_together = ["barcodeDept", "process"]

    def __str__(self):
        return self.barcodeDept


class processes(models.Model):
    process = models.CharField(max_length=10, blank=True, unique=True, verbose_name='Process')
    memo_text = models.CharField(max_length=60, blank=False, verbose_name='备注')  # 用来区分不同的部门，但都是FG

    serverUrl = models.CharField(max_length=60, blank=True, verbose_name='SERVER')
    apikey = models.CharField(max_length=60, blank=True, verbose_name='apiSecretKey')
    specialChar = models.CharField(max_length=10, blank=True, verbose_name='specialChar')
    splitChar = models.CharField(max_length=1, blank=True, verbose_name='splitChar')
    keyPos = models.CharField(max_length=20, blank=True, verbose_name='Key Position')
    qtyPos = models.CharField(max_length=20, blank=True, verbose_name='QTY Position')
    info = models.CharField(max_length=20, blank=True, verbose_name='Info')
    deleteduplicates = models.BooleanField(default=False, verbose_name='Delete duplicates')
    scanType = models.CharField(max_length=20, blank=True, verbose_name='barcode')
    formatdata = JSONField(null=True, blank=True)
    used_bool = models.BooleanField(default=False, verbose_name='启用')

    class Meta:
        verbose_name = u'10.0.0 process_options'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.process


class barcoderaw(models.Model):
    source = models.CharField(max_length=100, blank=False, default="APP", verbose_name='来源')
    username = models.CharField(max_length=20, blank=False, verbose_name='用户')
    barcodeDept = models.CharField(max_length=20, blank=False, verbose_name='类型')
    barcode_raw = models.CharField(max_length=200, blank=False, verbose_name='原始')
    processed = models.BooleanField(default=False, verbose_name='已经处理')
    process = models.CharField(max_length=20, blank=False, verbose_name='流程')
    created_at = models.DateTimeField(default=datetime.datetime.now)

    class Meta:
        verbose_name = u'10.1 扫描raw'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.username


class barcodeManager(models.Manager):
    def get_new_record(self, process):  # FAB,QTY BY FAC
        # OPTIONS = deptoptions.objects.get(process=process)
        # OPTIONS = deptoptions.objects.filter(process=process)[0]
        OPTIONS = processes.objects.filter(process=process)[0]
        sliptchar = OPTIONS.splitChar
        keyMap = OPTIONS.formatdata
        # keyMap = OPTIONS.data
        NEWDATA = barcoderaw.objects.filter(process=process, processed=False)
        model_data = {}
        for item in NEWDATA:
            barcode_dict = convert_to_dict(item.barcode_raw, sliptchar, 'result')
            for result_key, model_field in keyMap.items():
                if result_key in barcode_dict:
                    #
                    if (model_field == 'moq_int') or (model_field == 'qty_int'):  # 有成品仓的
                        model_data[model_field] = int(barcode_dict[result_key])  # 变成数值
                    else:
                        print(model_field,barcode_dict[result_key])
                        model_data[model_field] = barcode_dict[result_key]
                    model_data['user_text'] = item.username  # 是否应该为大写
                    model_data['process'] = item.process
                    model_data['barcodeDept'] = item.barcodeDept
                    model_data['source'] = item.source

            try:
                model_instance = barcode(**model_data)
                model_instance.save()
                print(f"Successfully added record: {model_instance}")
            except Exception as e:
                print(f"Error adding record: {barcode_dict}. Error: {e}")

            item.processed = True
            item.save()
        return


class barcode(models.Model):  # 全部是PROCESS = 'FG'
    source = models.CharField(max_length=100, blank=False, default="APP", verbose_name='来源')
    process = models.CharField(max_length=20, blank=False, verbose_name='流程')
    barcodeDept = models.CharField(max_length=20, blank=False, verbose_name='类型')  # 用来区分不同的部门，但都是FG
    user_text = models.CharField(max_length=20, blank=True, verbose_name='用户')
    style_text = models.CharField(max_length=30, blank=True, verbose_name='STYLE')
    mpo_text = models.CharField(max_length=20, blank=True, verbose_name='MPO')
    col_text = models.CharField(max_length=50, blank=True, verbose_name='色組')
    size_text = models.CharField(max_length=10, blank=True, verbose_name='尺寸')
    country_text = models.CharField(max_length=20, blank=True, verbose_name='工廠')
    cpo_text = models.CharField(max_length=30, blank=True, verbose_name='C/PO#')
    ctn_text = models.CharField(max_length=20, blank=True, verbose_name='CTN/CTNS')
    pl_text = models.CharField(max_length=20, blank=True, verbose_name='PL NO.')
    pono_text = models.CharField(max_length=50, blank=True, verbose_name='客戶P.O.')
    # date_date = models.DateField(default=0, verbose_name='扫描日期', null=True)
    moq_int = models.IntegerField(default=0, verbose_name='moq')
    qty_int = models.IntegerField(default=0, verbose_name='po qty')
    printed = models.BooleanField(default=False, verbose_name='Printed')
    orderno_text = models.CharField(max_length=20, blank=True, verbose_name='单号')
    ordertype_text = models.CharField(max_length=20, blank=True, verbose_name='类型')
    created_at = models.DateTimeField(default=datetime.datetime.now)
    updated_at = models.DateTimeField(auto_now=True)

    objects = barcodeManager()

    class Meta:
        verbose_name = u'10.2 成品报告'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.style_text


def extract_last_number_group(text):
    # 找到字符串中所有连续的数字组
    number_groups = re.findall(r'\d+', text)

    if number_groups:
        # 如果找到数字，返回列表中的最后一个元素（字符串类型）
        return number_groups[-1]
    else:
        # 如果没有找到任何数字，返回 '0'（字符串类型，与返回的数字类型保持一致）
        return '0'


class barcode_cuttingManager(models.Manager):  # 这里来新增
    def del_duplicate(self):
        # 1. 找出所有重复的组合
        duplicates = (
            self.objects.values(
                'job_text', 'mpo_text', 'col_text', 'size_text', 'part_text', 'bundlesn_text'
            )
                .annotate(count=Count('id'), max_id=Max('id'))
                .filter(count__gt=1)
        )

        # 2. 遍历重复组，删除非最小 ID 的记录
        for item in duplicates:
            # 筛选出这一组中所有的记录
            all_instances = self.objects.filter(
                jobno_text=item['group_text'],
                mpo_text=item['mpo_text'],
                col_text=item['col_text'],
                size_text=item['size_text'],
                part_text=item['part_text'],
                bundlesn_text=item['bundlesn_text']
            )

            # 排除掉 ID 最小的那一条，删除剩下的
            all_instances.exclude(id=item['max_id']).delete()

        print(f"清理完成，处理了 {len(duplicates)} 组重复数据。")
    def get_new_record(self, proecess):  # FAB,QTY BY FAC， 每个PROCESS 的QRCODE 定义必须一样
        print(f'get_new_record')
        # 1. 外部獲取配置（只需一次）
        # 1. 在循環外初始化計數器
        total_count = 0
        created_count = 0
        updated_count = 0
        error_count = 0
        try:
            OPTIONS = processes.objects.filter(process=proecess).first()
            sliptchar = OPTIONS.splitChar
            keyMap = OPTIONS.formatdata
        except (AttributeError, IndexError):
            # 錯誤處理邏輯
            return

        # 2. 外部獲取約束欄位（只需一次）
        def get_unique_fields(model_class):
            for constraint in model_class._meta.constraints:
                if isinstance(constraint, UniqueConstraint):
                    return constraint.fields
            return []

        constraint_fields = get_unique_fields(barcode_cutting)

        # 3. 準備批量處理的容器
        NEWDATA = barcoderaw.objects.filter(process=proecess, processed=False)
        processed_items = []

        for item in NEWDATA:
            total_count += 1
            try:
                barcode_dict = convert_to_dict(item.barcode_raw, sliptchar, 'result')

                # 建立這筆記錄專用的數據字典
                current_model_data = {
                    'user_text': item.username,
                    'process': item.process,
                    'barcodeDept': item.barcodeDept,
                    'source': item.source
                }

                # 資料解析與格式化
                for result_key, model_field in keyMap.items():
                    if result_key in barcode_dict:
                        val = barcode_dict[result_key]
                        if model_field in ['poqty_int', 'qty_int']:
                            current_model_data[model_field] = int(extract_last_number_group(val))
                        else:
                            current_model_data[model_field] = val

                # 處理邏輯欄位,清理數據
                if 'bundlesn_text' in current_model_data:
                    parts = current_model_data['bundlesn_text'].split('-')
                    current_model_data['bundlesnstart_int'] = int(parts[0])
                    current_model_data['bundlesnend_int'] = int(parts[1])

                # 執行資料庫操作 (update_or_create 適合確保數據一致性)
                if constraint_fields:
                    filter_kwargs = {k: current_model_data.pop(k) for k in constraint_fields if k in current_model_data}

                    # 使用 update_or_create 並獲取 created 狀態
                    obj, created = barcode_cutting.objects.update_or_create(
                        **filter_kwargs,
                        defaults=current_model_data
                    )

                    if created:
                        created_count += 1
                    else:
                        updated_count += 1  # 這筆就是因為重複而執行更新的
                else:
                    barcode_cutting.objects.create(**current_model_data)
                    created_count += 1

                item.processed = True
                processed_items.append(item)

            except Exception as e:
                error_count += 1
                print(f"處理出錯: {e}")

            except Exception as e:
                print(f"處理條碼 {item.id} 時出錯: {e}")
        print(f"--- 處理完成報告 ---")
        print(f"掃描總數: {total_count}")
        print(f"新建筆數: {created_count}")
        print(f"重複更新: {updated_count}")  # <--- 這就是你要的數字
        print(f"失敗筆數: {error_count}")
        # 4. 批量更新原始數據狀態 (效率提升關鍵)
        try:
            if processed_items:
                barcoderaw.objects.bulk_update(processed_items, ['processed'])
                print(f"成功處理並批量更新了 {len(processed_items)} 筆記錄")

        except Exception as e:
            print(f"Error adding record: {barcode_dict}. Error: {e}")

        return
    def get_new_record2(self, proecess):  # FAB,QTY BY FAC， 每个PROCESS 的QRCODE 定义必须一样
        # OPTIONS = deptoptions.objects.get(process=proecess)
        print(f'get_new_record')
        OPTIONS = processes.objects.filter(process=proecess)[0]  # 改了
        sliptchar = OPTIONS.splitChar
        keyMap = OPTIONS.formatdata  # 这个是用来找资料的
        NEWDATA = barcoderaw.objects.filter(process=proecess, processed=False)
        model_data = {}

        # 1. 動態從 Model 中找出第一個 UniqueConstraint 的欄位清單
        # 2026/05/05 移到外面來
        def get_unique_fields(model_class):
            for constraint in model_class._meta.constraints:
                if isinstance(constraint, UniqueConstraint):
                    return constraint.fields
            return []

        constraint_fields = get_unique_fields(barcode_cutting)

        for item in NEWDATA:
            try:
                barcode_dict = convert_to_dict(item.barcode_raw, sliptchar, 'result')
                # current_model_data = {
                #     'user_text': item.username,
                #     'process': item.process,
                #     'barcodeDept': item.barcode_Dept,
                #     'source': item.source
                # }
                # 這裏要檢查數據,POQTY_INT 為派工QTY
                for result_key, model_field in keyMap.items():
                    if result_key in barcode_dict:
                        if (model_field == 'poqty_int') or (model_field == 'qty_int'):
                            # if (model_field == 'qty_int'):
                            model_data[model_field] = int(extract_last_number_group(barcode_dict[result_key]))
                            # if barcode_dict[result_key].isdigit():
                            #    model_data[model_field] = int(extract_last_number_group_findall(barcode_dict[result_key]))
                            # else:
                            #     model_data[model_field] = 0
                        else:
                            model_data[model_field] = barcode_dict[result_key]

                    model_data['user_text'] = item.username
                    model_data['process'] = item.process
                    model_data['barcodeDept'] = item.barcodeDept
                    model_data['source'] = item.source

                try:
                    # model_instance = barcode_cutting(**model_data)
                    # model_instance.save()
                    # 1. 提取出作為約束條件的欄位值 (假設是 barcode_no 和 batch_id)
                    # 使用 pop() 可以同時取得值並從 model_data 中移除該鍵，剩下的就是 defaults
                    #         fields=['jobno_text','mpo_text','col_text','size_text', 'part_text', 'bundlesn_text'],

                    #  這個函數已經移到LOOP 外def get_unique_fields(model_class):


                    if not constraint_fields:
                        # 如果沒找到約束，退回到普通儲存或拋出異常
                        model_instance = barcode_cutting.objects.create(**model_data)
                    else:
                        # 3. 根據約束欄位拆分資料
                        parts = model_data['bundlesn_text'].split('-')
                        model_data['bundlesnstart_int'] = int(parts[0])
                        model_data['bundlesnend_int'] = int(parts[1])
                        # print(
                        #     model_data['source'],
                        #     model_data['jobno_text'],
                        #     model_data['barcodeDept'],
                        #     model_data['mpo_text'],
                        #     model_data['col_text'],
                        #     model_data['size_text'],
                        #     model_data['part_text'],
                        #     model_data['bundlesn_text'],
                        #
                        # )
                        filter_kwargs = {k: model_data.pop(k) for k in constraint_fields if k in model_data}
                        # 4. 直接更新或建立（不需要手動 save()）
                        model_instance, created = barcode_cutting.objects.update_or_create(
                            **filter_kwargs,
                            defaults=model_data
                        )

                    if created:
                        print(f"建立了新紀錄:{item.id}")
                    else:
                        print("偵測到重複，已更新現有紀錄")

                    # 清理重复
                    # print(f"Successfully added record: {model_instance}")
                    # 記錄已經操作
                    item.processed = True
                    item.save()
                    #self.del_duplicate()
                except Exception as e:
                    print(f"Error adding record: {barcode_dict}. Error: {e}")

            except ValueError as e:
                # If any int() conversion failed for this 'item', this block catches it.
                print(f"Error processing barcode for item '{item.barcode_raw}': {e}. Skipping to next item.")
                continue  # This jumps immediately to the next iteration of 'for item in NEWDATA:'
            except Exception as e:
                # Catch any other unexpected errors during the processing of an item
                print(f"An unexpected error occurred for item '{item.barcode_raw}': {e}. Skipping to next item.")
                continue
        return


# 1. 新增主表
class InventoryOrder(models.Model):
    ORDER_TYPE_CHOICES = [('DI', 'DI'), ('VE', 'VE')]
    order_no = models.CharField(max_length=20, unique=True, verbose_name='單據編號')
    order_type = models.CharField(max_length=10, choices=ORDER_TYPE_CHOICES)
    dept = models.CharField(max_length=20, default='', verbose_name='部門')
    total_qty = models.IntegerField(default=0)
    status = models.IntegerField(default=0, choices=[(0, '未審核'), (1, '已結案')])
    jobno_text = models.CharField(max_length=20, blank=True,verbose_name='派工單號')
    created_at = models.DateTimeField(auto_now_add=True)
    # 推薦寫法：引用 settings.AUTH_USER_MODEL
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        verbose_name='創建者'
    )


# 3. 月度結算表, 應該每個工廠，每天派工單只能結一次
class MonthlySettlement(models.Model):
    year = models.IntegerField(verbose_name='年份')
    month = models.IntegerField(verbose_name='月份')
    jobno_text = models.CharField(max_length=20, verbose_name='派工單號')
    company = models.CharField(max_length=20, null=True, blank=True)
    opening_balance = models.IntegerField(default=0, verbose_name='期初數量')
    pcqty_int = models.IntegerField(default=0, verbose_name='派工數量')
    settle_qty = models.IntegerField(default=0, verbose_name='月結數量')

    total_in = models.IntegerField(default=0, verbose_name='本月累計入庫')
    total_out = models.IntegerField(default=0, verbose_name='本月累計出庫')
    closing_balance = models.IntegerField(default=0, verbose_name='期末結存')

    is_locked = models.BooleanField(default=False, verbose_name='是否關帳')
    settled_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('year', 'month', 'company','jobno_text',)  # 確保每個月每個派工單只有一條結算記錄
        verbose_name = "月度結帳表"


# 维一性：mpo_text+col_text+group_text+size_text+part_text+bundlesn_text
class barcode_cutting(models.Model):  # 全部是PROCESS = 'KC'
    source = models.CharField(max_length=100, blank=False, default="APP", verbose_name='来源')
    process = models.CharField(max_length=20, blank=False, verbose_name='主流程')
    barcodeDept = models.CharField(max_length=20, blank=False, verbose_name='部门')  # 用来区分不同的部门，但都是FG
    user_text = models.CharField(max_length=20, blank=True, verbose_name='用户')

    jobno_text = models.CharField(max_length=20, blank=False, default="WDXXXX-XXXX", verbose_name='派工單號')
    style_text = models.CharField(max_length=30, blank=True, verbose_name='STYLE')
    mpo_text = models.CharField(max_length=20, blank=True, verbose_name='MPO')
    col_text = models.CharField(max_length=50, blank=True, verbose_name='色組')
    colname_text = models.CharField(max_length=60, blank=True, verbose_name='色組name')
    size_text = models.CharField(max_length=10, blank=True, verbose_name='尺寸')
    cpo_text = models.CharField(max_length=100, blank=True, verbose_name='C/PO#')  # 包括了派工数，在括号内
    poqty_int = models.IntegerField(default=0, verbose_name='poqty')
    qty_int = models.IntegerField(default=0, verbose_name='qty')
    part_text = models.CharField(max_length=100, blank=True, verbose_name='部位')
    fab_text = models.CharField(max_length=20, blank=True, verbose_name='布种')
    group_text = models.CharField(max_length=10, blank=True, verbose_name='GROUP')
    cuttingno_text = models.CharField(max_length=20, blank=True, verbose_name='裁次')
    bundleno_text = models.CharField(max_length=20, blank=True, verbose_name='扎号')
    bundlesn_text = models.CharField(max_length=20, blank=True, verbose_name='扎序号')
    bundlesnstart_int = models.IntegerField(default=0, verbose_name='bundelsnstart')
    bundlesnend_int = models.IntegerField(default=0, verbose_name='bundelsnend')

    printed = models.BooleanField(default=False, verbose_name='Printed')
    orderno_text = models.CharField(max_length=20, blank=True, verbose_name='单号')
    ordertype_text = models.CharField(max_length=20, blank=True, verbose_name='类型')
    created_at = models.DateTimeField(default=datetime.datetime.now)    #(auto_now_add=True)， 应该改为
    updated_at = models.DateTimeField(auto_now=True)

    # 指向主表，null=True 表示還沒被「打包」
    parent_order = models.ForeignKey(
        InventoryOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='items'
    )
    settlement = models.ForeignKey(
        MonthlySettlement,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='details',
        verbose_name="所屬月結單"
    )

    objects = barcode_cuttingManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['jobno_text','barcodeDept','mpo_text','col_text','size_text', 'part_text', 'bundlesn_text'],
                name='unique_barcode_bundle'
            )
        ]

        verbose_name = u'10.2 裁剪报告'
        verbose_name_plural = verbose_name

    def __str__(self):
        return self.style_text

    def created(self):
        return self.activity_time.date() == timezone.now().date()


class barcode_cuttingclosed(models.Model):
    work_order_no = models.CharField(u'领单号', max_length=12, blank=False, unique=False)
    closemon_text = models.CharField(u'月份', max_length=6, blank=False, unique=False)
    closed_bool = models.BooleanField(default=False, verbose_name='關閉')

    def __str__(self):
        return self.work_order_no

class gc_parts(models.Model):   #加工部件  #哪個工廠
    choice_list = (
        ('THEU', 'THEU'),
        ('IN', 'IN'),
        ('WASH', 'WASH')
    )
    type_text = models.CharField(max_length=20,choices=choice_list, blank=False, help_text='TYPE',
                                  verbose_name='GC')
    buy_text = models.CharField(u'BUY', max_length=30, default='202601',blank=False, unique=False)
    style_text = models.CharField(u'款號', max_length=30,default='NF0A3C8D-A-NORDS', blank=False,unique=False)
    ftyprimary_text = models.CharField(max_length=5, default='VD',blank=False, help_text='ftyprimary',
                                  verbose_name='ftyprimary')
    ftysecond_text = models.CharField(max_length=5,blank=True, help_text='ftysecond',
                                  verbose_name='ftysecond')
    pcs_int=models.IntegerField(default=0, help_text='每件掃描加工片數',verbose_name='每件加工片數')
    price_int=models.IntegerField(default=0, help_text='VND',verbose_name='加工总单价')
    ie_int=models.IntegerField(default=0, help_text='每件總針數',verbose_name='每件總針數')
    pattenlist_text = models.CharField(max_length=100,blank=True, help_text='花型(逗號分隔)',
                                  verbose_name='花型')

    memo_text = models.TextField(blank=True, help_text='色组不同价', verbose_name='備注')
    used_bool = models.BooleanField(default=True, verbose_name='使用')
    class Meta:
        verbose_name = u'12.1 款式加工部件'
        verbose_name_plural = verbose_name

        unique_together = ["type_text","buy_text", "style_text"]
    def __str__(self):
        return f'{self.style_text}'

class gc_parts_detail(models.Model):  #例外的顏色配置
    part = models.ForeignKey(gc_parts, on_delete=models.CASCADE, related_name='gc_parts_details')
    col_text = models.CharField(max_length=50, blank=True, verbose_name='色組')
    pcs_int=models.IntegerField(default=1, help_text='每件掃描加工片數',verbose_name='每件加工片數')
    class Meta:
        verbose_name = u'12.2 款式加工部件例外'
        verbose_name_plural = verbose_name

    def __str__(self):
        return f'part for {self.col_text}'


class Contract(models.Model):
    contract_no = models.CharField(max_length=50, unique=True, verbose_name='合同編號')
    company = models.CharField(max_length=50, verbose_name='合約方')  # 來自 deptoptions
    is_finished = models.BooleanField(default=False, verbose_name='結束標記')
    create_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "合同主表"

class ContractDetail(models.Model):
    contract = models.ForeignKey(Contract, related_name='details', on_delete=models.CASCADE)
    style_text = models.CharField(max_length=30, blank=True, verbose_name='STYLE')
    mpo_text = models.CharField(max_length=14, verbose_name='MPO')
    buy_text = models.CharField(max_length=20, verbose_name='BUY')
    part_text=models.CharField(max_length=200,blank=True, help_text='PART',
                                  verbose_name='部位')
    fab_text=models.CharField(max_length=50,blank=True, help_text='FAB',
                                  verbose_name='布料')
    thread_text=models.CharField(max_length=50,blank=True, help_text='THREAD',
                                  verbose_name='線')
    label_text=models.CharField(max_length=50,blank=True, help_text='LABEL',
                                  verbose_name='標')
    unit_price = models.DecimalField(max_digits=10, decimal_places=4, default=0, verbose_name='單價')
    poqty_int = models.IntegerField(default=0, verbose_name='數量')

    class Meta:
        verbose_name = "合同明細"