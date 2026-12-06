from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpRequest, HttpResponse, JsonResponse, StreamingHttpResponse
from django.forms import modelformset_factory
from django import forms
from .models import work_order, weekplan_master, weekplan_detail, weeklyplaned_detail
from .models.models_base import sizes, Holiday, Factory
from django.urls import reverse
from django.db import transaction
import json, logging, datetime, os
import pandas as pd
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Sum, F
import numpy as np
from .myunit import *
from django.utils import timezone

logger = logging.getLogger(__name__)


class Gen_FTY_Form(forms.Form):
    start_date = forms.ChoiceField(required=False)  # title
    end_date = forms.ChoiceField(required=False, initial='')  # title
    fac_choice = forms.ChoiceField(required=True, initial='PKI')
    start_date.label = '開始'
    end_date.label = '結束'
    fac_choice.label = '工廠'
    widgets = {
        'start_date': forms.TextInput(attrs={'class': 'flatpickr', 'placeholder': 'YYYY-MM-DD'}),
        'end_date': forms.TextInput(attrs={'placeholder': 'YYYY-MM-DD', 'readonly': 'readonly'}),
    }

    def __init__(self, *args, **kwargs):
        super(Gen_FTY_Form, self).__init__(*args, **kwargs)
        self.fields['fac_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        self.fields['start_date'].choices = (
            Polist.objects.all().order_by('buy_date').values_list(
                'buy_date', 'buy_date')).distinct()
        self.fields['end_date'].choices = (
            Polist.objects.all().order_by('-buy_date').values_list(
                'buy_date', 'buy_date')).distinct()


class Gen_DATE_FT_Form(forms.Form):  # DATE FROM TO
    # 要重新啟動
    fty_choice = forms.ChoiceField(required=True, initial='PKI')
    fty_choice.label = '工廠'
    start_date = forms.DateField(
        widget=forms.TextInput(attrs={'class': 'flatpickr', 'placeholder': 'YYYY-MM-DD'}),
        input_formats=['%Y/%m/%d', '%Y-%m-%d'],
        label='開始日期'  # Optional label
    )
    end_date = forms.DateField(
        widget=forms.TextInput(attrs={'class': 'flatpickr', 'placeholder': 'YYYY-MM-DD'}),
        input_formats=['%Y/%m/%d', '%Y-%m-%d'],
        label='結束日期'  # Optional label
    )

    def __init__(self, *args, **kwargs):
        super(Gen_DATE_FT_Form, self).__init__(*args, **kwargs)
        self.fields['fty_choice'].choices = (Factory.objects.filter(used_bool=True).order_by('name').values_list(
            'name', 'name'))
        today = datetime.date.today()
        self.fields['start_date'].initial = skip_monday(today.strftime('%Y%m%d'), 1)  # today.strftime('%Y-%m-%d')
        self.fields['end_date'].initial = skip_sunday(today.strftime('%Y%m%d'), 2)  # today.strftime('%Y-%m-%d')


class Weekplan_MasterForm(forms.ModelForm):
    class Meta:
        model = weekplan_master
        fields = ['work_order_no', 'group_text', 'ogroup_text', 'start_date', 'poqty_int', 'opoqty_int', 'daily_int',
                  'colorlist_text', 'sizelist_text', 'd1_int', 'd2_int', 'd3_int', 'd4_int', 'd5_int', 'd6_int',
                  'd7_int', 'd8_int', 'd9_int', 'd10_int', 'd11_int', 'd12_int', 'd13_int', 'd14_int', 'd15_int', ]
        widgets = {
            'start_date': forms.TextInput(attrs={'class': 'flatpickr', 'placeholder': 'YYYY-MM-DD'}),
            'end_date': forms.TextInput(attrs={'placeholder': 'YYYY-MM-DD', 'readonly': 'readonly'}),
            # 'sizelist_text': forms.TextInput(attrs={'size': '100', 'maxlength': '100'}),
            'colorlist_text': forms.TextInput(attrs={'class': 'sizelist'}),
            'sizelist_text': forms.TextInput(attrs={'class': 'sizelist'}),

            # Make end_date readonly
            'ogroup_text': forms.TextInput(attrs={'readonly': 'readonly'}),
            'poqty_int': forms.TextInput(attrs={'readonly': 'readonly'}),
            'opoqty_int': forms.TextInput(attrs={'readonly': 'readonly'}),
            'd1_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd2_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd3_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd4_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd5_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd6_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd7_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd8_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd9_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd10_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd11_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd12_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd13_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd14_int': forms.TextInput(attrs={'class': 'mt-input'}),
            'd15_int': forms.TextInput(attrs={'class': 'mt-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['start_date'].input_formats = ['%Y/%m/%d', '%Y-%m-%d']
        self.fields['poqty_int'].required = False
        self.fields['opoqty_int'].required = False
        self.fields['d1_int'].required = False
        self.fields['d2_int'].required = False
        self.fields['d3_int'].required = False
        self.fields['d4_int'].required = False
        self.fields['d5_int'].required = False
        self.fields['d6_int'].required = False
        self.fields['d7_int'].required = False
        self.fields['d8_int'].required = False
        self.fields['d9_int'].required = False
        self.fields['d10_int'].required = False
        self.fields['d11_int'].required = False
        self.fields['d12_int'].required = False
        self.fields['d13_int'].required = False
        self.fields['d14_int'].required = False
        self.fields['d15_int'].required = False

        self.fields['customer_name_display'] = forms.CharField(
            label="Customer Name",
            initial='abc',
            widget=forms.TextInput(attrs={'readonly': 'readonly'}),
            required=False
        )

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        # start_date = self.cleaned_data.get('start_date')
        # daily_int = self.cleaned_data.get('daily_int')
        # poqty_int = self.cleaned_data.get('poqty_int')
        if commit:
            instance.save()
        return instance


class Weekplan_DetailForm(forms.ModelForm):
    size_text = forms.CharField(required=False, label='Size', widget=forms.TextInput(attrs={'readonly': 'readonly'}))
    color_text = forms.CharField(required=False, label='Col', widget=forms.TextInput(attrs={'readonly': 'readonly'}))
    qty_int = forms.IntegerField(min_value=0, required=True, label='Quantity',widget=forms.TextInput(attrs={'readonly': 'readonly'}))
    # priority_int = forms.IntegerField(widget=forms.HiddenInput(), required=False)
    priority_int = forms.IntegerField(min_value=0, required=True,
                                      widget=forms.TextInput(attrs={'readonly': 'readonly'}))

    class Meta:
        model = weekplan_detail
        fields = ['col_text', 'size_text', 'qty_int', 'priority_int', 'oqty_int']
        widgets = {
            'priority_int': forms.TextInput(attrs={'readonly': 'readonly'}),
            'col_text': forms.TextInput(attrs={'readonly': 'readonly'}),
            'size_text': forms.TextInput(attrs={'readonly': 'readonly'}),
            'qty_int': forms.TextInput(attrs={'readonly': 'readonly'}),
            'oqty_int': forms.TextInput(attrs={'readonly': 'readonly'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.initial['priority_int'] = self.instance.priority_int

    def clean(self):
        cleaned_data = super().clean()
        qty = cleaned_data.get('qty_int')
        if qty is not None and qty < 0:
            raise forms.ValidationError("Quantity cannot be negative.")
        return cleaned_data


def weekplan_master_list(request):
    # # #weekplan_masters = weekplan_master.objects.filter(closed_bool=False).values()
    # # # 即使你已經使用了.values()    將    QuerySet    中的模型實例轉換成了字典，但    weekplan_masters
    # # # 本身仍然是一個    QuerySet    物件，它是一個惰性(lazy)    的查詢結果集合，而不是一個純粹的    Python    列表。
    # # # 將 QuerySet 轉換為一個列表，這樣它就變成 JSON 可序列化的
    # # weekplan_masters = list(weekplan_master.objects.filter(closed_bool=False).values(
    # #     'pk', 'work_order_no', 'group_text', 'ogroup_text', # 確保這裡包含所有你在模板中使用的字段
    # #     'start_date', 'poqty_int', 'opoqty_int', 'daily_int'
    # # ))
    # #
    # # # **重要：日期字段处理**
    # # # Django 的日期和时间对象默认也是不可 JSON 序列化的。
    # # # 如果你的 start_date 是日期字段，你需要手动将其转换为字符串格式。
    # # for master in weekplan_masters:
    # #     if isinstance(master.get('start_date'), (datetime.date, datetime.datetime)):
    # #         master['start_date'] = master['start_date'].strftime('%Y-%m-%d') # 或者你需要的其他格式
    #
    # masters = weekplan_master.objects.filter(closed_bool=False, start_date__gte=datetime.date.today()).values(
    #     'id', 'group_text__name', 'style_text', 'start_date', 'colorlist_text', 'sizelist_text','poqty_int','opoqty_int'
    # )
    # result = []
    # for master in masters:
    #     master_data = {
    #         'id': master['id'],
    #         'group_text': master['group_text__name'],
    #         'style_text': master['style_text'],
    #         'start_date': master['start_date'].strftime('%Y-%m-%d'),  #為了序列貨
    #         'poqty_int': master['poqty_int'],
    #         'opoqty_int': master['opoqty_int'],
    #         'colorlist': master['colorlist_text'],
    #         'sizelist': master['sizelist_text']
    #     }
    #     result.append(master_data)
    #
    # print(result,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
    # context = {
    #     'weekplan_masters': result
    # }
    return render(request, 'weekplan/weekplan_master_list.html')


def weeklyplaned(request):  # 進入周計劃
    return render(request, 'weekplan/weeklyplaned.html')


def assign_orders(target, po, start, holiday):  # 初始化 DataFrame B 的剩餘數量
    # TARGET 'prod_date','QTY TARGET'
    # PO 'SN' 'priority_int','qty_int'
    target['ALLOCATED_SN'] = [[] for _ in range(len(target))]
    target['ALLOCATED_QTY_FROM_SN'] = [[] for _ in range(len(target))]
    target['REMAINING_TARGET'] = target['QTY TARGET']  # 暫時用來追蹤每個DAY剩餘的需求
    po.sort_values(by=['priority_int'], inplace=True)
    po['REMAINING_QTY'] = po['qty_int']
    # 迭代器指針
    day_idx = 0
    sn_idx = 0
    result = pd.DataFrame(columns=['prod_date', 'SN', 'QTY'])
    # 進行分配
    current_date = start
    while day_idx < len(target) and sn_idx < len(po):
        current_day_target = target.loc[day_idx, 'REMAINING_TARGET']
        work_order_no = target.loc[day_idx, 'work_order_no']
        current_sn_qty = po.loc[sn_idx, 'REMAINING_QTY']
        current_sn = po.loc[sn_idx, 'priority_int']

        # 這是第一筆
        while current_date.strftime('%Y-%m-%d') in holiday or current_date.weekday() >= 6:
            current_date += timedelta(days=1)

        # 計算本次可以分配的數量
        allocated_amount = min(current_day_target, current_sn_qty)
        if allocated_amount > 0:
            # 創建一個新的行 (必須是 Series 或 DataFrame)
            new_row = pd.Series(
                {'work_order_no': work_order_no, 'prod_date': current_date, 'SN': current_sn, 'QTY': allocated_amount})
            # 注意：ignore_index=True 會重新設定索引
            result = pd.concat([result, new_row.to_frame().T], ignore_index=True)

            # 更新 target_data 的分配記錄
            target.loc[day_idx, 'ALLOCATED_SN'].append(current_sn)
            target.loc[day_idx, 'ALLOCATED_QTY_FROM_SN'].append(allocated_amount)
            target.loc[day_idx, 'REMAINING_TARGET'] -= allocated_amount

            # 更新 df_B 的剩餘數量
            po.loc[sn_idx, 'REMAINING_QTY'] -= allocated_amount

        # 判斷移動到下一個 DAY 或下一個 SN
        if target.loc[day_idx, 'REMAINING_TARGET'] == 0:
            day_idx += 1
            current_date += timedelta(days=1)
        if po.loc[sn_idx, 'REMAINING_QTY'] == 0:
            sn_idx += 1

    return result


def weekplan_master_create(request):
    if request.method == 'POST':
        form = Weekplan_MasterForm(request.POST)
        #判斷明細是否為零
        if form.is_valid():
            weekplan_master_instance = form.save(commit=False)
            weekplan_master_instance.poqty_int = 0
            weekplan_master_instance.save()

            work_order_no = form.cleaned_data['work_order_no']

            work_orderqty = work_order.objects.filter(work_order_no=work_order_no).values('work_order_no').annotate(
                QTY=Sum('orderqty_int')).values('style_text', 'group_text', 'QTY')[0]

            # work_ordersize_map = lines.groupby('style')['complexity'].min().to_dict()

            # 給SIZE 排序
            work_ordersize = work_order.objects.filter(work_order_no=work_order_no).values_list('size_text',
                                                                                                flat=True).distinct()
            size_order_data = sizes.objects.filter(
                name_text__in=work_ordersize
            ).values('name_text', 'basesize_bool', 'sn_int').distinct().order_by('-basesize_bool', '-sn_int')
            size_to_sn = {}

            for index, item in enumerate(size_order_data):
                size_to_sn[str(item['name_text'])] = index

            reordered_size_array = sorted(
                work_ordersize,
                key=lambda size: size_to_sn.get(size, float('inf'))  # 如果尺码不在 size_to_sn 中，将其排到最后
            )
            size_to_sn_str = ";".join(reordered_size_array)

            # COL 排序
            work_ordercol = work_order.objects.filter(work_order_no=work_order_no).values('col_text').annotate(
                QTY=Sum('orderqty_int')).order_by('-QTY').values_list('col_text', flat=True).distinct()

            col_to_sn = {}
            for index, item in enumerate(work_ordercol):
                col_to_sn[item] = index

            reordered_col_array = sorted(
                work_ordercol,
                key=lambda col: col_to_sn.get(col, float('inf'))  #
            )
            col_to_sn_str = ";".join(reordered_col_array)
            # weekplan_master.objects.filter(work_order_no=work_order_no).update(ogroup_text=work_orderqty['group_text'],
            #                                                                    sizelist_text=size_to_sn_str,
            #                                                                    colorlist_text=col_to_sn_str,
            #                                                                    opoqty_int=work_orderqty['QTY'])

            setattr(weekplan_master_instance, 'ogroup_text', work_orderqty['group_text'])
            setattr(weekplan_master_instance, 'sizelist_text', size_to_sn_str)
            setattr(weekplan_master_instance, 'colorlist_text', col_to_sn_str)
            setattr(weekplan_master_instance, 'opoqty_int', work_orderqty['QTY'])
            setattr(weekplan_master_instance, 'style_text', work_orderqty['style_text'])
            daily_fields = [f'd{i}_int' for i in range(1, 16)]
            for field in daily_fields:
                setattr(weekplan_master_instance, field, weekplan_master_instance.daily_int)
            weekplan_master_instance.save()

            # sizes = work_order.objects.filter(work_order_no=work_order_no).values_list('size_text', flat=True).distinct()
            # work_order: 派工單號
            sizeqty = work_order.objects.filter(work_order_no=work_order_no).values('col_text', 'size_text').annotate(
                QTY=Sum('orderqty_int')).values('col_text', 'size_text',
                                                'QTY')

            # 判斷是否全部為零
            for index, item in enumerate(sizeqty):
                current_col_text = item['col_text']
                current_size_text = item['size_text']

                existing_weekplan_detail_qty_sum = weekplan_detail.objects.filter(
                    weekplan_master__work_order_no=work_order_no,
                    col_text=current_col_text,
                    size_text=current_size_text
                ).aggregate(total_existing_qty=Sum('qty_int'))['total_existing_qty'] or 0

                new_qty_for_detail = item['QTY'] - existing_weekplan_detail_qty_sum
                if new_qty_for_detail < 0:
                    new_qty_for_detail = 0
                weekplan_detail_instance = weekplan_detail.objects.create(
                    weekplan_master=weekplan_master_instance,
                    size_text=current_size_text,  # item['size_text'],
                    col_text=current_col_text,  # item['col_text'],
                    qty_int=new_qty_for_detail,  # item['QTY'],
                    oqty_int=item['QTY'],
                    priority_int=100 * col_to_sn[item['col_text']] + size_to_sn[item['size_text']],
                    # reordered_size_array.index(item['size_text'])  #index
                )
                # weekplan_detail_instance = weekplan_detail.objects.create(
                #     weekplan_master=weekplan_master_instance,
                #     size_text=size,
                #     qty_int=0,
                #     priority_int=index
                # )
            return redirect('pkiapp:weekplan_master_update', pk=weekplan_master_instance.pk)
    else:
        form = Weekplan_MasterForm(initial={'poqty_int': 0})
    return render(request, 'weekplan/weekplan_master_create.html', {
        'form': form,
        'action': 'Create'
    })


def weekplan_master_update(request, pk):
    weekplan_master_instance = get_object_or_404(weekplan_master, pk=pk)
    WeekplanDetailFormSet = modelformset_factory(weekplan_detail, form=Weekplan_DetailForm, extra=0, can_delete=False)

    if request.method == 'POST':
        form = Weekplan_MasterForm(request.POST, instance=weekplan_master_instance)
        formset = WeekplanDetailFormSet(request.POST,
                                        queryset=weekplan_detail.objects.filter(
                                            weekplan_master=weekplan_master_instance).order_by(
                                            'priority_int'))

        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                # SAVE MASTER, 存最新的COL,SIZE 序號
                # weekplan_master_instance = form.save()  # Save the po_master
                # 更新MASTER
                # weekplan_master_instance.poqty_int = sum(
                #     detail.qty_int for detail in weekplan_master_instance.weekplan_detail.all())
                # Get colorlist and sizelist for priority calculation
                colorlist = form.cleaned_data.get('colorlist_text', '').split(';')
                sizelist = form.cleaned_data.get('sizelist_text', '').split(';')
                col_to_sn = {col: index for index, col in enumerate(colorlist) if col}
                size_to_sn = {size: index for index, size in enumerate(sizelist) if size}

                # Calculate end_date AFTER calculating poqty_int
                # start_date = form.cleaned_data.get('start_date')
                # daily_int = form.cleaned_data.get('daily_int')
                # if start_date and daily_int and weekplan_master_instance.poqty_int:
                #     pass
                # else:
                #     pass

                # daily_fields = [f'd{i}_int' for i in range(1, 16)]
                # for field in daily_fields:
                #     setattr(weekplan_master_instance, field, weekplan_master_instance.daily_int)
                weekplan_master_instance.save()  # Save again with updated poqty_int and end_date

                for detail_form in formset:
                    if detail_form.cleaned_data:
                        # 根據colorlist&sizelist 更新DETAIL 每一行的 priority_int
                        detail = detail_form.save(commit=False)
                        detail.weekplan_master = weekplan_master_instance
                        # Calculate new priority_int: COL sequence * 10 + SIZE sequence
                        col = detail_form.cleaned_data.get('col_text')
                        size = detail_form.cleaned_data.get('size_text')
                        if col in col_to_sn and size in size_to_sn:
                            detail.priority_int = col_to_sn[col] * 10 + size_to_sn[size]
                        else:
                            detail.priority_int = 999  # Fallback for invalid COL/SIZE
                        # if detail_form.cleaned_data.get('priority_int') is not None:
                        #     # 更新priority_int
                        #     detail.priority_int = detail_form.cleaned_data['priority_int']
                        detail.save()

            return redirect('pkiapp:weekplan_master_list')
        else:
            pass
    else:
        form = Weekplan_MasterForm(instance=weekplan_master_instance)
        formset = WeekplanDetailFormSet(
            queryset=weekplan_detail.objects.filter(weekplan_master=weekplan_master_instance).order_by('priority_int'))
        # daily_fields = [(f'd{i}_int', f'D{i}', form[f'd{i}_int'].auto_id) for i in range(1, 16)]

    return render(request, 'weekplan/weekplan_master_update.html', {
        'form': form,
        'formset': formset,
        'po_master': weekplan_master_instance,
        'action': 'Update'
        # 'daily_fields': daily_fields
        # 'col_list': [{'col_text': col, 'sequence': index * 10} for index, col in enumerate(
        #     weekplan_master_instance.colorlist_text.split(';')) if col],
        # 'size_list': [{'size_text': size, 'sequence': index} for index, size in enumerate(
        #     weekplan_master_instance.sizelist_text.split(';')) if size],
    })


# def weekplan_master_delete(request, pk):
#     weekplan_master_instance = get_object_or_404(weekplan_master, pk=pk)
#     if request.method == 'POST':
#         weekplan_master_instance.delete()
#         return redirect('pkiapp:weekplan_master_list')
#     return render(request, 'weekplan/weekplan_master_delete.html', {'weekplan_master': weekplan_master_instance})


@csrf_exempt
def delete_pc(request, master_id):  # 刪除排的計劃
    try:
        master = weekplan_master.objects.get(id=master_id)
        master.delete()
        return JsonResponse({'message': '刪除成功'})
    except po_master.DoesNotExist:
        return JsonResponse({'error': '主表記錄不存在'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


@csrf_exempt
def delete_weekplan(request, master_id):  # 刪除排的計劃
    try:
        master = weekplan_master.objects.get(id=master_id)
        weeklyplaned_detail.objects.filter(weekplan_master_id=master_id).delete()
        # 退回
        master.closed_bool = False
        master.save()
        return JsonResponse({'message': '刪除成功'})
    except po_master.DoesNotExist:
        return JsonResponse({'error': '主表記錄不存在'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


# def reorder_detail(request):
#     if request.method == 'POST':
#         detail_id = request.POST.get('detail_id')
#         direction = request.POST.get('direction')
#         try:
#             with transaction.atomic():
#                 detail = get_object_or_404(po_detail, id=detail_id)
#                 details = weekplan_detail.objects.filter(weekplan_master=detail.weekplan_master).order_by(
#                     'priority_int')
#                 details_list = list(details)
#                 current_index = next(i for i, d in enumerate(details_list) if d.id == detail.id)
#
#                 if direction == 'up' and current_index > 0:
#                     details_list[current_index], details_list[current_index - 1] = details_list[current_index - 1], \
#                                                                                    details_list[current_index]
#                 elif direction == 'down' and current_index < len(details_list) - 1:
#                     details_list[current_index], details_list[current_index + 1] = details_list[current_index + 1], \
#                                                                                    details_list[current_index]
#                 else:
#                     return JsonResponse({'status': 'error', 'message': 'Cannot move further'})
#
#                 for index, d in enumerate(details_list):
#                     d.priority_int = index
#                     d.save()
#
#                 return JsonResponse({'status': 'success'})
#         except Exception as e:
#             return JsonResponse({'status': 'error', 'message': str(e)})
#     return JsonResponse({'status': 'error', 'message': 'Invalid request'})


# @csrf_exempt
def pc2plan(request):  # 請求排單,將派工明細排到計劃中
    print('success!')
    if request.method == 'POST':
        try:
            ids_str = request.POST.get('ids', '[]')
            logger.debug(f"Raw ids string: {ids_str},type is MAY TUI")
            ids = json.loads(ids_str)
            logger.debug(f"Parsed ids: {ids}")
            valid_ids = [int(id) for id in ids if isinstance(id, (int, str)) and str(id).isdigit() and int(id) > 0]
            logger.debug(f"Valid IDs: {valid_ids}")
            if not valid_ids:
                logger.warning("No valid IDs provided")
                return JsonResponse({'status': 'error', 'message': 'No valid records selected'}, status=400)

            # 每一個IDS 來處理
            holiday_data = pd.DataFrame.from_records(Holiday.objects.all().values())
            for master_id in valid_ids:

                #     .values(
                #     "id", "group_text__name", "style_text", "start_date", "sizelist_text", "colorlist_text",
                #     "daily_int",
                #     "d1_int","d2_int","d3_int","d4_int","d5_int","d6_int","d7_int","d8_int",
                #     "d9_int","d10_int","d11_int","d12_int","d13_int","d14_int","d15_int",
                # ))
                dict_A = {
                    'weekplan_master': [],
                    'work_order_no': [],
                    'prod_date': [],
                    'QTY TARGET': []
                }
                plan_data = weekplan_master.objects.get(id=master_id)  # object
                start_date = getattr(plan_data, f'start_date')
                work_order_no = getattr(plan_data, f'work_order_no')
                for i in range(1, 16):
                    dict_A['weekplan_master'].append(plan_data)
                    dict_A['work_order_no'].append(getattr(plan_data, f'work_order_no'))
                    dict_A['prod_date'].append(i)
                    dict_A['QTY TARGET'].append(getattr(plan_data, f'd{i}_int'))

                # 再增加，以最後一天為目標
                for i in range(1, 15):
                    dict_A['weekplan_master'].append(plan_data)
                    dict_A['work_order_no'].append(getattr(plan_data, f'work_order_no'))
                    dict_A['prod_date'].append(i)
                    dict_A['QTY TARGET'].append(getattr(plan_data, f'daily_int'))

                    # daily_fields = [f'd{i}_int' for i in range(1, 16)]
                target_data = pd.DataFrame(dict_A)
                # 初始化新的列來儲存分配的 SN 和分配數量
                target_data['ALLOCATED_SN'] = [[] for _ in range(len(target_data))]
                target_data['ALLOCATED_QTY_FROM_SN'] = [[] for _ in range(len(target_data))]
                target_data['REMAINING_TARGET'] = target_data['QTY TARGET']  # 暫時用來追蹤每個DAY剩餘的需求

                po_data = pd.DataFrame.from_records(
                    weekplan_detail.objects.filter(weekplan_master_id=master_id).order_by('priority_int').values(
                        "id", "weekplan_master_id", "weekplan_master__group_text__name", "weekplan_master__style_text",
                        "weekplan_master__ogroup_text", "priority_int", "size_text", "col_text", "qty_int",
                        "weekplan_master__opoqty_int"
                    ))
                setattr(plan_data, 'closed_bool', True)

                plan_data.save()
                # 初始化 DataFrame B 的剩餘數量
                po_data['REMAINING_QTY'] = po_data['qty_int']
                # 進行分配 #############################################################
                planed = assign_orders(target_data, po_data, start_date, holiday_data)
                # ############## ######################################################
                # 去掉不必要的欄位
                planed = planed.fillna(0)
                planed = pd.merge(planed, po_data, left_on=['SN'], right_on=['priority_int'], how='left')
                planed.rename(columns={"weekplan_master__ogroup_text": 'GROUP',
                                       "weekplan_master__style_text": 'STYLE',
                                       "weekplan_master__opoqty_int": 'PC',
                                       }, inplace=True)

                planed = planed[
                    ['weekplan_master_id', 'work_order_no', 'prod_date', 'col_text', 'size_text', 'priority_int', 'SN',
                     'QTY', ]]

                # planed = pd.pivot_table(planed, index=['work_order_no', 'GROUP', 'STYLE', 'PC', 'SN',
                #                                        'col_text', 'size_text'], columns=['prod_date'], values=['qty_int'],
                #                         aggfunc='sum')

                work_order_object = work_order.objects.filter(work_order_no=work_order_no).first()
                work_order_df = pd.DataFrame([{
                    'work_order_no': work_order_object.work_order_no,
                    'mpo_text': work_order_object.mpo_text
                }])
                # planed.reset_index(inplace=True)
                # planed.columns = [''.join(col).strip().replace('qty_int', '') for col in planed.columns.values]
                planed = pd.merge(planed, work_order_df[['work_order_no', 'mpo_text']], on=['work_order_no'], how='left')
                planed = planed.fillna(0)

                planed.rename(columns={'SN': 'priority_int', 'QTY': 'qty_int'}, inplace=True)
                # 在實例中，這裏要加上id

                planed = planed[['weekplan_master_id', 'col_text', 'size_text', 'priority_int', 'qty_int', 'prod_date']]
                print(planed,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
                weeklyplaned_detail.objects.bulk_create(
                    weeklyplaned_detail(**vals) for vals in planed.to_dict('records')
                )

            return JsonResponse(
                {'status': 'success', 'message': f'已經發送 {len(valid_ids)} 筆排單 '})
        except json.JSONDecodeError as e:
            logger.error(f"JSON decode error: {str(e)}")
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON format'}, status=400)
        except Exception as e:
            logger.error(f"Unexpected error: {str(e)}", exc_info=True)
            return JsonResponse({'status': 'error', 'message': f'Server error: {str(e)}'}, status=500)
    logger.warning("Invalid request method")
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)


def json_pcmaster(request, status=0):  # 派工的主表，返加的是JSON,取已經排入 CLOSED_BOOL=True,可加參數並統一
    if request.method == 'GET':
        # 先不要改
        masters = weekplan_master.objects.filter(closed_bool=status, start_date__gte=datetime.date.today()).values(
            'id', 'work_order_no', 'group_text__dept_text', 'group_text__name', 'style_text', 'start_date',
            'colorlist_text', 'sizelist_text',
            'poqty_int', 'opoqty_int'
        )
        result = []
        for master in masters:
            master_data = {
                'id': master['id'],
                'work_order_no': master['work_order_no'],
                'dept_text': master['group_text__dept_text'],
                'group_text': master['group_text__name'],
                'style_text': master['style_text'],
                'start_date': master['start_date'].strftime('%Y-%m-%d'),  # 為了序列貨
                'poqty_int': master['poqty_int'],
                'opoqty_int': master['opoqty_int'],
                'colorlist': master['colorlist_text'],
                'sizelist': master['sizelist_text']
            }
            result.append(master_data)
        # logger.info(f"Retrieved {len(result)} open PO_MASTER records")
        return JsonResponse(result, safe=False)
    else:
        logger.error(f"Invalid request method: {request.method}")
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)


def json_wkplandetail(request):  # 計劃明細表，返加的是JSON
    pomaster_id = request.GET.get('pomaster_id')
    if not pomaster_id:
        return JsonResponse([], safe=False)

    plans = weeklyplaned_detail.objects.filter(weekplan_master=pomaster_id).values(
        'priority_int', 'col_text', 'size_text', 'qty_int', 'prod_date'
    )
    result = []
    for plan in plans:
        plan_data = {
            'SN': plan['priority_int'],
            'DATE': plan['prod_date'].strftime('%Y-%m-%d'),
            'COL': plan['col_text'],
            'SIZE': plan['size_text'],
            'QTY': plan['qty_int'],
        }
        result.append(plan_data)
    return JsonResponse(result, safe=False)


def weeklyplan_rpt(request):
    if request.method == 'POST':
        # try:
        array_data = json.loads(request.body.decode('utf-8'))
        valid_ids = [int(s) for s in array_data]
        # ids_str = request.POST.get('ids', '[]')
        # ids = json.loads(ids_str)
        # valid_ids = [int(id) for id in ids if isinstance(id, (int, str)) and str(id).isdigit() and int(id) > 0]
        if not valid_ids:
            return JsonResponse({'status': 'error', 'message': 'No valid records selected'}, status=400)

        planed = pd.DataFrame.from_records(
            weeklyplaned_detail.objects.filter(weekplan_master_id__in=valid_ids).order_by('priority_int').values(
                "id", "weekplan_master_id", "weekplan_master__group_text__dept_text",
                "weekplan_master__group_text__name", "weekplan_master__style_text",
                "weekplan_master__work_order_no", "weekplan_master__opoqty_int",
                "priority_int", "size_text", "col_text", "qty_int", "prod_date",
            ))

        work_order_no_list = planed['weekplan_master__work_order_no'].unique()
        work_order_df = pd.DataFrame.from_records(
            work_order.objects.filter(work_order_no__in=work_order_no_list).values('work_order_no',
                                                                                   'mpo_text').distinct())
        planed.rename(columns={'weekplan_master__work_order_no': 'work_order_no', }, inplace=True)

        planed = pd.merge(planed, work_order_df[['work_order_no', 'mpo_text']], on=['work_order_no'], how='left')
        planed = planed.fillna(0)
        planed.rename(columns={'weekplan_master__group_text__name': 'GROUP',
                               "weekplan_master__group_text__dept_text": 'FTY',
                               'weekplan_master__style_text': 'STYLE',
                               'work_order_no': 'WD',
                               'weekplan_master__opoqty_int': 'PO_QTY',
                               'priority_int': 'SN',
                               'size_text': 'SIZE',
                               'col_text': 'COL',
                               'qty_int': 'MT',
                               'prod_date': 'PROD_DATE',
                               'mpo_text': 'MPO'
                               }, inplace=True)

        planed = planed.fillna(0)

        planed['DATE'] = planed['PROD_DATE'].apply(lambda s: '{:%m-%d}'.format(s))
        planed = pd.pivot_table(planed, index=['GROUP', 'STYLE', 'MPO', 'PO_QTY', 'SN',
                                               'COL', 'SIZE'], columns=['DATE'], values=['MT'],
                                aggfunc=[np.sum], fill_value=0).reset_index()
        planed.columns = [''.join(col).strip().replace('sum', '').replace('MT', '') for col in
                          planed.columns.values]
        planed_display = planed.copy()
        planed_display['GROUP'] = np.where(
            planed_display['GROUP'] == planed_display['GROUP'].shift(1),
            '',
            planed_display['GROUP']
        )
        planed_display['STYLE'] = np.where(
            (planed_display['GROUP'] == '') & (planed_display['STYLE'] == planed_display['STYLE'].shift(1)),
            '',
            planed_display['STYLE']
        )
        planed_display['MPO'] = np.where(
            (planed_display['STYLE'] == '') & (planed_display['MPO'] == planed_display['MPO'].shift(1)),
            '',
            planed_display['MPO']
        )
        planed_display['PO_QTY'] = np.where(
            (planed_display['MPO'] == '') & (planed_display['PO_QTY'] == planed_display['PO_QTY'].shift(1)),
            '',
            planed_display['PO_QTY']
        )
        planed_display['COL'] = np.where(
            (planed_display['PO_QTY'] == '') & (planed_display['COL'] == planed_display['COL'].shift(1)),
            '',
            planed_display['COL']
        )

        FILENAME = os.path.join(settings.MEDIA_ROOT, 'files/' + 'weeklyplan_temp.xlsx')
        writer = pd.ExcelWriter(FILENAME, engine='openpyxl')
        planed_display.drop(columns=['SN'], inplace=True)
        planed_display.to_excel(writer, sheet_name='plan', index=False)
        writer.close()

        response = StreamingHttpResponse(readFile(FILENAME))
        response['Content-Type'] = 'application/octet-stream'
        outputname = 'weeklyplan.xlsx'
        response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)

        return response

    # except json.JSONDecodeError as e:
    #     return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)
    # except Exception as e:
    #     # 5. 错误时返回 JSON 但标记状态码（前端需兼容）
    #     return JsonResponse(
    #         {'status': 'error', 'message': str(e)},
    #         status=500,
    #         content_type='application/json'  # 明确指定类型
    #     )


def weeklyplanexcel(request):  # 進入周計劃
    if request.method == "POST":
        try:
            form = Gen_DATE_FT_Form(request.POST)
            if form.is_valid():
                start = form.cleaned_data['start_date']
                end = form.cleaned_data['end_date']
                fty = form.cleaned_data['fty_choice']

            planed = pd.DataFrame.from_records(
                weeklyplaned_detail.objects.filter(weekplan_master__group_text__dept_text=fty, prod_date__gte=start,
                                                   prod_date__lte=end).order_by('priority_int').values(
                    "id", "weekplan_master_id", "weekplan_master__group_text__dept_text",
                    "weekplan_master__group_text__name", "weekplan_master__style_text",
                    "weekplan_master__work_order_no", "weekplan_master__opoqty_int",
                    "priority_int", "size_text", "col_text", "qty_int", "prod_date",
                ))

            if len(planed) > 0:
                work_order_no_list = planed['weekplan_master__work_order_no'].unique()
                work_order_df = pd.DataFrame.from_records(
                    work_order.objects.filter(work_order_no__in=work_order_no_list).values('work_order_no',
                                                                                           'mpo_text').distinct())
                planed.rename(columns={'weekplan_master__work_order_no': 'work_order_no', }, inplace=True)

                planed = pd.merge(planed, work_order_df[['work_order_no', 'mpo_text']], on=['work_order_no'],
                                  how='left')
                planed = planed.fillna(0)
                planed.rename(columns={'weekplan_master__group_text__name': 'GROUP',
                                       "weekplan_master__group_text__dept_text": 'FTY',
                                       'weekplan_master__style_text': 'STYLE',
                                       'work_order_no': 'WD',
                                       'weekplan_master__opoqty_int': 'PO_QTY',
                                       'priority_int': 'SN',
                                       'size_text': 'SIZE',
                                       'col_text': 'COL',
                                       'qty_int': 'MT',
                                       'prod_date': 'PROD_DATE',
                                       'mpo_text': 'MPO'
                                       }, inplace=True)

                planed = planed.fillna(0)

                planed['DATE'] = planed['PROD_DATE'].apply(lambda s: '{:%m-%d}'.format(s))
                planed = pd.pivot_table(planed, index=['GROUP', 'STYLE', 'MPO', 'PO_QTY', 'SN',
                                                       'COL', 'SIZE'], columns=['DATE'], values=['MT'],
                                        aggfunc=[np.sum], fill_value=0).reset_index()
                planed.columns = [''.join(col).strip().replace('sum', '').replace('MT', '') for col in
                                  planed.columns.values]
                planed_excel = planed.copy()
                planed_excel['GROUP'] = np.where(
                    planed_excel['GROUP'] == planed_excel['GROUP'].shift(1),
                    '',
                    planed_excel['GROUP']
                )
                planed_excel['STYLE'] = np.where(
                    (planed_excel['GROUP'] == '') & (planed_excel['STYLE'] == planed_excel['STYLE'].shift(1)),
                    '',
                    planed_excel['STYLE']
                )
                planed_excel['MPO'] = np.where(
                    (planed_excel['STYLE'] == '') & (planed_excel['MPO'] == planed_excel['MPO'].shift(1)),
                    '',
                    planed_excel['MPO']
                )
                planed_excel['PO_QTY'] = np.where(
                    (planed_excel['MPO'] == '') & (planed_excel['PO_QTY'] == planed_excel['PO_QTY'].shift(1)),
                    '',
                    planed_excel['PO_QTY']
                )
                planed_excel['COL'] = np.where(
                    (planed_excel['PO_QTY'] == '') & (planed_excel['COL'] == planed_excel['COL'].shift(1)),
                    '',
                    planed_excel['COL']
                )

                FILENAME = os.path.join(settings.MEDIA_ROOT, 'files/' + 'weeklyplan_xlsxtemp.xlsx')
                writer = pd.ExcelWriter(FILENAME, engine='openpyxl')
                planed_excel.drop(columns=['SN'], inplace=True)
                planed_excel.to_excel(writer, sheet_name='plan', index=False)
                writer.close()

                response = StreamingHttpResponse(readFile(FILENAME))
                response['Content-Type'] = 'application/octet-stream'
                outputname = 'weeklyplan_' + fty + '.xlsx'
                response['Content-Disposition'] = 'attachment;filename="{0}"'.format(outputname)
                return response
            else:
                return JsonResponse(
                    {'status': 'error', 'message': 'No data found for the selected criteria'},
                    status=404
                )

        except json.JSONDecodeError as e:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON data'}, status=400)

        except Exception as e:
            # 5. 错误时返回 JSON 但标记状态码（前端需兼容）
            return JsonResponse(
                {'status': 'error', 'message': str(e)},
                status=500,
                content_type='application/json'  # 明确指定类型
            )

    else:
        form = Gen_DATE_FT_Form()

    # Check for success message in session
    # success_message = None
    # if request.session.get('download_success'):
    #     success_message = request.session.get('download_message')
    #     # Clear the session variables
    #     del request.session['download_success']
    #     if 'download_message' in request.session:
    #         del request.session['download_message']
    #
    # context = {
    #     'form': form,
    #     'success_message': success_message,
    # }
    context = {'form': form, }
    return render(request, 'weekplan/weeklyplanexcel.html', context)
