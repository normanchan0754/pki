#VERSION = "1.1"
#VERSION_DATE = "2025-05-08"
#VERSION_DESC = "Dynamic size_schedules with daily_allocations"
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.forms import modelformset_factory
from django import forms
from .models import PO_erp, po_master, po_detail, Group, mc_parts, mc_parts_detail, mc_model, Holiday, mc_list, po_plan, \
    mc_plan
from django.urls import reverse
from django.db import transaction
import json
import logging
import datetime
import pandas as pd
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Sum
from .MC_pocketAPS import APS_POCKET
import numpy as np
from .myunit import *
from django.utils import timezone

# 設置日誌
logger = logging.getLogger(__name__)


def print_model_fields(instance):
    """打印 Django 模型实例的所有非内部字段及其值。"""
    model_name = instance.__class__.__name__
    print(f"{model_name} 对象的字段:")
    for field in instance._meta.get_fields():
        if not field.is_relation:  # 排除关联字段
            try:
                value = getattr(instance, field.name)
                print(f"{field.name}: {value}")
            except AttributeError:
                print(f"{field.name}: (无法访问)")


class Gen_MON_Form(forms.Form):  # 工廠，月份，CMT選項
    # 要重新啟動
    type_choice = forms.ChoiceField(required=True)
    type_choice.label = '类型'
    mon1_choice = forms.ChoiceField(required=True)
    mon2_choice = forms.ChoiceField(required=True)
    mon1_choice.label = '開始月份'
    mon2_choice.label = '結束月份'
    showstyle = forms.BooleanField(required=False, initial=False)
    showstylelabel = '顯示款號'

    def __init__(self, *args, **kwargs):
        super(Gen_MON_Form, self).__init__(*args, **kwargs)
        self.fields['type_choice'].choices = (
            mc_list.objects.all().order_by('type_text').values_list(
                'type_text', 'type_text').distinct())
        self.fields['mon1_choice'].choices = (
            PO_erp.objects.filter(pocrd_date__gt=datetime.date.today(), ).order_by('crdmon_text').values_list(
                'crdmon_text', 'crdmon_text').distinct())
        self.fields['mon2_choice'].choices = (
            PO_erp.objects.filter(pocrd_date__gt=datetime.date.today(), ).order_by('-crdmon_text').values_list(
                'crdmon_text', 'crdmon_text').distinct())


class Gen_DATE_FT_Form(forms.Form):  # DATE FROM TO
    # 要重新啟動
    type_choice = forms.ChoiceField(required=True)
    type_choice.label = '类型'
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
        self.fields['type_choice'].choices = (
            mc_list.objects.all().order_by('type_text').values_list(
                'type_text', 'type_text').distinct())
        prod_dates = mc_plan.objects.values_list('prod_date', flat=True).distinct().order_by('prod_date')
        today = datetime.date.today()
        #start_date_choices = []
        #end_date_choices = []
        if prod_dates.exists():
            min_prod_date = prod_dates.first()
            max_prod_date = prod_dates.last()
            start_date = max(today, min_prod_date)
            end_date = max(today, max_prod_date)
            #start_date_choices.append((start_value.strftime('%Y-%m-%d'), start_value.strftime('%Y-%m-%d')))
            self.fields['start_date'].initial = start_date.strftime('%Y-%m-%d')
            self.fields['end_date'].initial = end_date.strftime('%Y-%m-%d')
        else:
            self.fields['start_date'].initial = today.strftime('%Y-%m-%d')
            self.fields['end_date'].initial = today.strftime('%Y-%m-%d')

        #
        #     # Calculate end_date: MAX(prod_date)
        #     max_prod_date = prod_dates.last()
        #     end_date_choices.append((max_prod_date.strftime('%Y-%m-%d'), max_prod_date.strftime('%Y-%m-%d')))
        # else:
        #     # Handle the case where mc_plan is empty
        #     start_date_choices.append((datetime.date.today().strftime('%Y-%m-%d'), datetime.date.today().strftime('%Y-%m-%d')))
        #     end_date_choices.append((datetime.date.today().strftime('%Y-%m-%d'), datetime.date.today().strftime('%Y-%m-%d')))
        # print(start_date_choices,end_date_choices,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
        # self.fields['start_date'].choices = start_date_choices
        # self.fields['end_date'].choices = end_date_choices

class PoMasterForm(forms.ModelForm):
    class Meta:
        model = po_master
        fields = ['type_text','group_text', 'style_text', 'start_date', 'end_date', 'earlyday_int', 'poqty_int', 'daily_int',
                  'ie_int']
        widgets = {
            'start_date': forms.TextInput(attrs={'class': 'flatpickr', 'placeholder': 'YYYY-MM-DD'}),
            'end_date': forms.TextInput(attrs={'placeholder': 'YYYY-MM-DD', 'readonly': 'readonly'}),
            # Make end_date readonly
            'type_text': forms.TextInput(attrs={'readonly': 'readonly'}),
            'poqty_int': forms.TextInput(attrs={'readonly': 'readonly'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['start_date'].input_formats = ['%Y/%m/%d', '%Y-%m-%d']
        self.fields['end_date'].input_formats = ['%Y/%m/%d', '%Y-%m-%d']
        self.fields['earlyday_int'].initial = 0
        self.fields['poqty_int'].required = False

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date') # No longer getting end_date from user
        if start_date and end_date and start_date > end_date: # Remove this validation
            raise forms.ValidationError("Start date must be before end date.")
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        # start_date = self.cleaned_data.get('start_date')
        # daily_int = self.cleaned_data.get('daily_int')
        # poqty_int = self.cleaned_data.get('poqty_int')
        #
        # if start_date and daily_int and poqty_int:
        #     holiday_data = pd.DataFrame.from_records(Holiday.objects.all().values())
        #     holiday_data.rename(columns={"hdate_date": 'Holiday'}, inplace=True)
        #     instance.end_date = self.calculate_end_date(start_date, daily_int, poqty_int,
        #                                                 holiday_data['Holiday'].tolist())
        if commit:
            instance.save()
        return instance

class PoDetailForm(forms.ModelForm):
    size_text = forms.CharField(required=False, label='Size', widget=forms.TextInput(attrs={'readonly': 'readonly'}))
    model_text = forms.CharField(required=False, label='Model', widget=forms.TextInput(attrs={'readonly': 'readonly'}))
    model_text_hidden = forms.CharField(widget=forms.HiddenInput(), required=False)
    qty_int = forms.IntegerField(min_value=0, required=True, label='Quantity')
    priority_int = forms.IntegerField(widget=forms.HiddenInput(), required=False)

    class Meta:
        model = po_detail
        fields = ['size_text', 'model_text', 'qty_int', 'priority_int']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.initial['model_text'] = self.instance.model_text
            self.initial['model_text_hidden'] = self.instance.model_text
            self.initial['priority_int'] = self.instance.priority_int

    def clean(self):
        cleaned_data = super().clean()
        qty = cleaned_data.get('qty_int')
        if qty is not None and qty < 0:
            raise forms.ValidationError("Quantity cannot be negative.")
        model_text_hidden = cleaned_data.get('model_text_hidden')
        if model_text_hidden:
            cleaned_data['model_text'] = model_text_hidden
        return cleaned_data


def json_mccapacity(request, start, end, showstyle=1):
    dfpo = pd.DataFrame.from_records(
        PO_erp.objects.filter(crdmon_text__gte=start, crdmon_text__lte=end, ).values('ftystyle_text', 'size_text',
                                                                                     'poqty_int', 'crdmon_text'))
    dfpart = pd.DataFrame.from_records(
        mc_parts_detail.objects.filter(part__used_bool=True, ).values('part__style_text', 'part__part', 'part__pcs_int',
                                                                      'part__ie_int', 'size_text',
                                                                      'model_text__name_text'))

    df = pd.merge(dfpo, dfpart,
                  left_on=['ftystyle_text', 'size_text'],
                  right_on=['part__style_text', 'size_text'],
                  how='left').fillna({'model_text__name_text': 'EMPTY', })
    df = df[df['model_text__name_text'] != 'EMPTY']
    df['partqty'] = df['poqty_int'] * df['part__pcs_int']
    if showstyle == 1:
        indexfields = ['ftystyle_text', 'part__part', 'model_text__name_text']
    else:
        indexfields = ['model_text__name_text']
    df = pd.pivot_table(df, index=indexfields,
                        columns=['crdmon_text'],
                        values=['partqty'],
                        aggfunc={'partqty': np.sum}, fill_value='0')
    df.reset_index(inplace=True)
    df.columns = [
        ' '.join(col).replace('partqty', '').strip() for col in df.columns.values]
    df.rename(columns={'model_text__name_text': 'model'}, inplace=True)
    df = build_formatters(df)
    df.columns = ['#' + df.columns[i] for i in
                  range(0, df.columns.size)]  # 為了json的無序
    data = df.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })


def mcpocket_capacity_list(request):
    dataurl = ''
    if request.method == "POST":
        form = Gen_MON_Form(request.POST)
        if form.is_valid():
            dataurl = reverse('pkiapp:jsonmccapacity',
                              kwargs={'start': form.cleaned_data["mon1_choice"],
                                      'end': form.cleaned_data["mon2_choice"],
                                      'showstyle': 1 if form.cleaned_data["showstyle"] else 0, })
    else:
        form = Gen_MON_Form()

    context = {'form': form, 'dataurl': dataurl}
    return render(request, 'MC/po_capacity_list.html', context)


def json_mcplanlist(request, start, end):
    df = pd.DataFrame.from_records(
        mc_plan.objects.filter(prod_date__gte=start, prod_date__lte=end, ).values('mc_text', 'prod_date', 'task_id',
                                                                                  'style_text', 'size_text', 'model_text', 'qty_int', ))
    df = build_formatters(df,1)
    df.columns = ['#' + df.columns[i] for i in
                  range(0, df.columns.size)]  # 為了json的無序
    data = df.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })

def json_mcplanlistTTL(request, start, end):
    df = pd.DataFrame.from_records(
        mc_plan.objects.filter(prod_date__gte=start, prod_date__lte=end, ).values('mc_text', 'model_text','prod_date', 'qty_int', 'hours_float', 'idle_float', ))

    df['prod_date']=df['prod_date'].apply(lambda s:'{:%m%d}'.format(s))
    # 转换列名
    # new_columns = []
    # for col in df.columns:
    #     if isinstance(col, datetime.date):  # 检查列名是否是 date 对象
    #         new_columns.append(col.strftime('%m%d'))
    #     else:
    #         new_columns.append(col)  # 非 date 类型的列名保持不变
    #
    # df.columns = new_columns
    # idle 不能单纯相加
    df = pd.pivot_table(df, index={ 'mc_text','model_text',},columns='prod_date',values={'hours_float',},
                            aggfunc=np.sum)

    df["hours_float"] = df["hours_float"].fillna(0)
    #df["idle_float"].fillna(0,inplace=True)
    df = df.stack(level=0)
    df.index.names = [ 'mc','model', 'hours']
    df.reset_index(inplace=True)

    df = build_formatters(df,1)
    df.info()
    df.columns = ['#' + str(df.columns[i]) for i in range(0, df.columns.size)]
    # 為了json的無序
    data = df.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })

def mcplan_list(request):
    dataurl = ''
    dataurlTTL = ''
    if request.method == "POST":
        form = Gen_DATE_FT_Form(request.POST)
        if form.is_valid():
            dataurl = reverse('pkiapp:json_mcplanlist',
                              kwargs={'start': form.cleaned_data["start_date"],
                                      'end': form.cleaned_data["end_date"], })
            dataurlTTL = reverse('pkiapp:json_mcplanlistTTL',
                              kwargs={'start': form.cleaned_data["start_date"],
                                      'end': form.cleaned_data["end_date"], })
    else:
        form = Gen_DATE_FT_Form()

    context = {'form': form, 'dataurl': dataurl,'dataurlTTL':dataurlTTL}
    return render(request, 'MC/po_mcplan_list.html', context)


def po_master_list(request,typetext='MAY TUI'):
    po_masters = po_master.objects.filter(closed_bool=False,type_text=typetext,start_date__gt=datetime.date.today())
    return render(request, 'MC/po_master_list.html', {'po_masters': po_masters,'type_text':typetext})


def po_master_create(request,typetext='MAY TUI'):
    if request.method == 'POST':
        form = PoMasterForm(request.POST)
        if form.is_valid():
            po_master_instance = form.save(commit=False)
            po_master_instance.type_text = typetext
            po_master_instance.poqty_int = 0
            po_master_instance.save()
            style_id = form.cleaned_data['style_text'].id
            sizes = mc_parts_detail.objects.filter(part_id=style_id).values_list('size_text', flat=True).distinct()
            logger.debug(f"Style ID: {style_id}, Sizes: {list(sizes)}")
            for index, size in enumerate(sizes):
                detail = mc_parts_detail.objects.filter(part_id=style_id, size_text=size).select_related(
                    'model_text').first()
                model = detail.model_text.name_text if detail and detail.model_text else ''
                logger.debug(f"Size: {size}, Model: {model}")
                po_detail_instance = po_detail.objects.create(
                    po_master=po_master_instance,
                    size_text=size,
                    model_text=model,
                    qty_int=0,
                    priority_int=index
                )
                logger.debug(
                    f"Created po_detail: Size={po_detail_instance.size_text}, Model={po_detail_instance.model_text}")
            return redirect('pkiapp:po_master_update', pk=po_master_instance.pk)
    else:
        form = PoMasterForm(initial={'poqty_int': 0,'type_text':typetext})
    return render(request, 'MC/po_master_create.html', {
        'form': form,
        'action': 'Create'
    })

def calculate_end_date(start_date, daily_int, total_qty, holidays):
    """Calculates the end date based on start date, daily quantity, and holidays."""
    if daily_int == 0:
        return start_date  # Or handle this case as you see fit

    days_to_complete = (total_qty + daily_int - 1) // daily_int  # Ceiling division
    current_date = start_date
    working_days_count = 0

    while working_days_count < days_to_complete:
        if current_date.weekday() < 6 and current_date not in holidays:  # 0-4 are Monday-Friday
            working_days_count += 1
        current_date += datetime.timedelta(days=1)
    return current_date
    #return current_date - datetime.timedelta(days=1)  # Subtract one day to get the final working day
def po_master_update(request, pk):
    po_master_instance = get_object_or_404(po_master, pk=pk)
    typetext = po_master_instance.type_text
    PoDetailFormSet = modelformset_factory(po_detail, form=PoDetailForm, extra=0, can_delete=False)

    if request.method == 'POST':
        form = PoMasterForm(request.POST, instance=po_master_instance)
        formset = PoDetailFormSet(request.POST,
                                  queryset=po_detail.objects.filter(po_master=po_master_instance).order_by(
                                      'priority_int'))

        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                po_master_instance = form.save()  # Save the po_master

                for detail_form in formset:
                    if detail_form.cleaned_data:
                        detail = detail_form.save(commit=False)
                        detail.po_master = po_master_instance
                        if detail_form.cleaned_data.get('model_text_hidden'):
                            detail.model_text = detail_form.cleaned_data['model_text_hidden']
                        if detail_form.cleaned_data.get('priority_int') is not None:
                            detail.priority_int = detail_form.cleaned_data['priority_int']
                        detail.save()
                        logger.debug(
                            f"Updated po_detail ID={detail.id}, Size={detail.size_text}, Model={detail.model_text}, Qty={detail.qty_int}, Priority={detail.priority_int}")

                # Calculate poqty_int AFTER saving po_details
                po_master_instance.poqty_int = sum(detail.qty_int for detail in po_master_instance.po_details.all())

                # Calculate end_date AFTER calculating poqty_int
                start_date = form.cleaned_data.get('start_date')
                daily_int = form.cleaned_data.get('daily_int')
                if start_date and daily_int and po_master_instance.poqty_int:
                    holiday_data = pd.DataFrame.from_records(Holiday.objects.all().values())
                    holiday_data.rename(columns={"hdate_date": 'Holiday'}, inplace=True)
                    po_master_instance.end_date = calculate_end_date(
                        start_date, daily_int, po_master_instance.poqty_int,
                        holiday_data['Holiday'].tolist()
                    )
                else:
                    po_master_instance.end_date = start_date # Or some default, or None

                po_master_instance.save()  # Save again with updated poqty_int and end_date
                logger.info(f"Updated po_master ID={po_master_instance.pk}, PO Quantity={po_master_instance.poqty_int}")

            return redirect('pkiapp:po_master_list',typetext=typetext)
        else:
            logger.error(f"Form errors: {form.errors}, Formset errors: {formset.errors}, {formset.non_form_errors()}")
    else:
        form = PoMasterForm(instance=po_master_instance)
        formset = PoDetailFormSet(
            queryset=po_detail.objects.filter(po_master=po_master_instance).order_by('priority_int'))

    return render(request, 'MC/po_master_update.html', {
        'form': form,
        'formset': formset,
        'po_master': po_master_instance,
        'action': 'Update'
    })

def PLAN(request,typetext='MAY TUI'):
    return render(request, 'MC/po_plan_implementation.html',{'type_text':typetext})


def po_master_delete(request, pk):
    po_master_instance = get_object_or_404(po_master, pk=pk)
    typetext = po_master_instance.type_text
    if request.method == 'POST':
        po_master_instance.delete()
        return redirect('pkiapp:po_master_list',typetext=typetext)
    return render(request, 'MC/po_master_delete.html', {'po_master': po_master_instance})


def reorder_detail(request):
    if request.method == 'POST':
        detail_id = request.POST.get('detail_id')
        direction = request.POST.get('direction')
        try:
            with transaction.atomic():
                detail = get_object_or_404(po_detail, id=detail_id)
                details = po_detail.objects.filter(po_master=detail.po_master).order_by('priority_int')
                details_list = list(details)
                current_index = next(i for i, d in enumerate(details_list) if d.id == detail.id)

                if direction == 'up' and current_index > 0:
                    details_list[current_index], details_list[current_index - 1] = details_list[current_index - 1], \
                                                                                   details_list[current_index]
                elif direction == 'down' and current_index < len(details_list) - 1:
                    details_list[current_index], details_list[current_index + 1] = details_list[current_index + 1], \
                                                                                   details_list[current_index]
                else:
                    return JsonResponse({'status': 'error', 'message': 'Cannot move further'})

                for index, d in enumerate(details_list):
                    d.priority_int = index
                    d.save()

                return JsonResponse({'status': 'success'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)})
    return JsonResponse({'status': 'error', 'message': 'Invalid request'})

# @csrf_exempt
def send_po_masters(request):  # 請求排單
    print('success!')
    if request.method == 'POST':
        try:
            ids_str = request.POST.get('ids', '[]')
            typetext = request.POST.get('typetext', 'MAY TUI')
            logger.debug(f"Raw ids string: {ids_str},type is MAY TUI")
            ids = json.loads(ids_str)
            logger.debug(f"Parsed ids: {ids}")
            valid_ids = [int(id) for id in ids if isinstance(id, (int, str)) and str(id).isdigit() and int(id) > 0]
            logger.debug(f"Valid IDs: {valid_ids}")
            if not valid_ids:
                logger.warning("No valid IDs provided")
                return JsonResponse({'status': 'error', 'message': 'No valid records selected'}, status=400)
            po_masters = po_master.objects.filter(id__in=valid_ids)
            if len(po_masters) != len(valid_ids):
                invalid_ids = set(valid_ids) - set(po_masters.values_list('id', flat=True))
                logger.warning(f"Invalid IDs: {invalid_ids}")
                return JsonResponse({'status': 'error', 'message': f'Invalid IDs: {invalid_ids}'}, status=400)

            task_data = pd.DataFrame.from_records(
                po_detail.objects.filter(po_master_id__in=po_masters).order_by('priority_int').values(
                    "id", "po_master_id", "po_master__group_text__name", "po_master__style_text__style_text",
                    "priority_int", "size_text", "model_text", "qty_int"
                ))
            task_data.rename(columns={
                "id": 'PK', "po_master_id": 'parent_id', "po_master__group_text__name": 'GROUP',
                "po_master__style_text__style_text": 'STYLE', "priority_int": 'priority', "size_text": 'SIZE',
                "model_text": 'MODEL', "qty_int": 'QTY'
            }, inplace=True)

            po_data = pd.DataFrame.from_records(
                po_master.objects.filter(pk__in=po_masters).values(
                    "id", "type_text","group_text__name", "style_text__style_text", "start_date", "end_date", "earlyday_int",
                    "ie_int", "daily_int"
                ))
            po_data.rename(columns={
                "id": 'PK', "group_text__name": 'GROUP', "style_text__style_text": 'STYLE',
                "start_date": 'START DATE', "end_date": 'DUE DATE', "earlyday_int": 'EARLYDAY_INT', "ie_int": 'TAKT',
                "daily_int": 'DAILY DEMAND'
            }, inplace=True)

            holiday_data = pd.DataFrame.from_records(Holiday.objects.all().values())
            holiday_data.rename(columns={"hdate_date": 'Holiday'}, inplace=True)

            machines_data = pd.DataFrame.from_records(
                mc_list.objects.filter(type_text=typetext).values('mc_name_text', 'model_text__name_text'))
            machines_data.rename(columns={"mc_name_text": 'Machine', "model_text__name_text": 'MODEL'}, inplace=True)

            expected_columns = [field.name for field in mc_plan._meta.fields]
            machines_plan = pd.DataFrame(columns=expected_columns)
            queryset = mc_plan.objects.filter(type_text=typetext,prod_date__gt=datetime.date.today()).values()
            if queryset:
                machines_plan = pd.DataFrame.from_records(queryset)
            # machines_plan = pd.DataFrame.from_records(
            #     mc_plan.objects.filter(prod_date__gt=datetime.date.today()).values())

            # 要修改SIZE 数量为0的数据
            task_data=task_data[task_data['QTY']>0]
            po_plan_df, mc_plan_df, po_plan_late_df = APS_POCKET(
                HOLIDAYS=holiday_data, DAILY_HOURS=9, MOLD_CHANGE_HOURS=4, PODATA=po_data, TASKDATA=task_data,
                MCDATA=machines_data, MCPLAN=machines_plan
            )
            # if po_plan_late_df.size >0:
            #     return JsonResponse({'status': 'error', 'message': f'產能不足'}, status=400)
            # else:
            # 要看能不能排得下，再確定是否SAVE

            po_plan_df.rename(columns={
                "Task ID": "task_id", "parent_id": "pomaster_id", "PK": "podetail_id", "GROUP": "group_text",
                "STYLE": "style_text", "SIZE": "size_text", "MODEL": "model_text", "QTY": "qty_int",
                "Date": "prod_date", "Start Time": "start_date", "End Time": "end_date",
                "DUE DATE": "due_date", "Assigned Machines": "mc_text", "Hours Used": "hours_float"
            }, inplace=True)

            po_plan_df["type_text"]=typetext
            po_plan_column_names = [field.name for field in po_plan._meta.fields if field.name != 'id']
            po_plan_df = po_plan_df[po_plan_column_names]

            # 檢查 po_plan_df 的欄位
            print("po_plan_df columns:", po_plan_df.columns.tolist())
            duplicated_columns = po_plan_df.columns[po_plan_df.columns.duplicated()].tolist()
            if duplicated_columns:
                print(f"警告：檢測到重複欄位：{duplicated_columns}")
                # 保留唯一欄位（根據需要選擇保留哪個）
                po_plan_df = po_plan_df.loc[:, ~po_plan_df.columns.duplicated()]
                print("已移除重複欄位，更新後的 columns:", po_plan_df.columns.tolist())

            date_columns = ['start_date','end_date']  # 若有其他日期欄位，如 'Date', 'Start Time'，可添加
            for col in date_columns:
                if col in po_plan_df.columns:
                    # 確保欄位是 datetime 類型
                    po_plan_df[col] = pd.to_datetime(po_plan_df[col], errors='coerce')
                    # 將 naive datetime 轉為 aware（假設 UTC）
                    po_plan_df[col] = po_plan_df[col].apply(
                        lambda x: timezone.make_aware(x, timezone=timezone.utc) if pd.notnull(x) and not x.tzinfo else x
                    )


            po_plan.objects.bulk_create(
                po_plan(**vals) for vals in po_plan_df.to_dict('records')
            )

            mc_plan_df.rename(columns={
                "Machine": "mc_text", "Date": "prod_date", "Task ID": "task_id",
                "parent_id": "pomaster_id", "GROUP": "group_text", "STYLE": "style_text", "SIZE": "size_text",
                "MODEL": "model_text", "QTY": "qty_int", "Hours Used": "hours_float", "Idle Hours": "idle_float"
            }, inplace=True)

            mc_plan_column_names = [field.name for field in mc_plan._meta.fields if field.name != 'id']
            # print(mc_plan_column_names)
            mc_plan_df['type_text']=typetext
            mc_plan_df = mc_plan_df[mc_plan_column_names]
            # print(mc_plan_df)
            mc_plan_df['pomaster_id'] = np.where(mc_plan_df['pomaster_id'] == '', np.nan, mc_plan_df['pomaster_id'])
            mc_plan_df['pomaster_id'] = mc_plan_df['pomaster_id'].fillna(0)
            mc_plan_df['podetail_id'] = np.where(mc_plan_df['podetail_id'] == '', np.nan, mc_plan_df['podetail_id'])
            mc_plan_df['podetail_id'] = mc_plan_df['podetail_id'].fillna(0)
            mc_plan_df = mc_plan_df[mc_plan_df['qty_int'] > 0]
            mc_plan.objects.bulk_create(
                mc_plan(**vals) for vals in mc_plan_df.to_dict('records')
            )

            # 已經排入
            po_masters.update(closed_bool=True)
            return JsonResponse(
                {'status': 'success', 'message': f'已經發送 {len(valid_ids)} 筆排單 ,{len(po_plan_late_df)} 筆數量沒有產能'})
        except json.JSONDecodeError as e:
            logger.error(f"JSON decode error: {str(e)}")
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON format'}, status=400)
        except Exception as e:
            logger.error(f"Unexpected error: {str(e)}", exc_info=True)
            return JsonResponse({'status': 'error', 'message': f'Server error: {str(e)}'}, status=500)
    logger.warning("Invalid request method")
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)


def po_master_data(request):  # 已排的主表
    type_text = request.GET.get('type_text')
    if request.method == 'GET':
        # 先不要改
        masters = po_master.objects.filter(closed_bool=True, end_date__gte=datetime.date.today()).values(
            'id', 'group_text__name', 'style_text__style_text', 'start_date', 'end_date', 'earlyday_int', 'poqty_int'
        )
        result = []
        for master in masters:
            sizes = po_detail.objects.filter(po_master_id=master['id']).order_by('priority_int').values_list(
                'size_text', flat=True
            )
            size_text = '/'.join(sizes)
            master_data = {
                'id': master['id'],
                'group_text': master['group_text__name'],
                'style_text': master['style_text__style_text'],
                'start_date': master['start_date'].strftime('%Y-%m-%d'),
                'end_date': master['end_date'].strftime('%Y-%m-%d'),
                'earlyday_int': master['earlyday_int'],
                'poqty_int': master['poqty_int'],
                'size_text': size_text
            }
            result.append(master_data)
        #logger.info(f"Retrieved {len(result)} open PO_MASTER records")
        return JsonResponse(result, safe=False)

    elif request.method == 'POST':
        detail_id = request.POST.get('detail_id')
        direction = request.POST.get('direction')
        if not detail_id or not direction:
            logger.error("Missing detail_id or direction in POST request")
            return JsonResponse({'status': 'error', 'message': 'Missing detail_id or direction'}, status=400)

        try:
            with transaction.atomic():
                current_detail = po_detail.objects.get(id=detail_id)
                current_priority = current_detail.priority_int
                po_master_id = current_detail.po_master_id
                details = po_detail.objects.filter(po_master_id=po_master_id).order_by('priority_int')

                if direction not in ['up', 'down']:
                    logger.error(f"Invalid direction: {direction}")
                    return JsonResponse({'status': 'error', 'message': 'Invalid direction'}, status=400)

                target_detail = None
                for i, detail in enumerate(details):
                    if detail.id == int(detail_id):
                        if direction == 'up' and i > 0:
                            target_detail = details[i - 1]
                        elif direction == 'down' and i < len(details) - 1:
                            target_detail = details[i + 1]
                        break

                if not target_detail:
                    logger.warning(f"Cannot move detail {detail_id} further in direction {direction}")
                    return JsonResponse({'status': 'error', 'message': 'Cannot move further'}, status=400)

                target_priority = target_detail.priority_int
                current_detail.priority_int = target_priority
                target_detail.priority_int = current_priority
                current_detail.save()
                target_detail.save()

                updated_details = po_detail.objects.filter(po_master_id=po_master_id).order_by('priority_int').values(
                    'id', 'size_text', 'model_text', 'qty_int', 'priority_int'
                )
                logger.info(f"Moved detail {detail_id} {direction} for PO Master {po_master_id}")
                return JsonResponse({
                    'status': 'success',
                    'message': 'Order updated successfully',
                    'items': list(updated_details)
                })

        except ObjectDoesNotExist:
            logger.error(f"Detail {detail_id} not found")
            return JsonResponse({'status': 'error', 'message': 'Detail not found'}, status=404)
        except Exception as e:
            logger.error(f"Error moving detail {detail_id}: {str(e)}")
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)

    else:
        logger.error(f"Invalid request method: {request.method}")
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)


def po_plan_data(request):
    pomaster_id = request.GET.get('pomaster_id')
    if not pomaster_id:
        return JsonResponse([], safe=False)

    plans = po_plan.objects.filter(pomaster_id=pomaster_id).values(
        'task_id', 'group_text', 'style_text', 'size_text', 'model_text',
        'qty_int', 'prod_date', 'mc_text', 'start_date', 'end_date',
        'due_date', 'hours_float'
    )
    result = []
    for plan in plans:
        plan_data = {
            'task_id': plan['task_id'],
            'group_text': plan['group_text'],
            'style_text': plan['style_text'],
            'size_text': plan['size_text'],
            'model_text': plan['model_text'],
            'qty_int': plan['qty_int'],
            'prod_date': plan['prod_date'].strftime('%Y-%m-%d'),
            'mc_text': plan['mc_text'],
            'start_date': plan['start_date'].strftime('%Y-%m-%d %H:%M:%S'),
            'end_date': plan['end_date'].strftime('%Y-%m-%d %H:%M:%S'),
            'due_date': plan['due_date'].strftime('%Y-%m-%d'),
            'hours_float': plan['hours_float']
        }
        result.append(plan_data)
    return JsonResponse(result, safe=False)


@csrf_exempt
def delete_master(request, master_id):
    try:
        master = po_master.objects.get(id=master_id)
        po_plan.objects.filter(pomaster_id=master_id).delete()
        # 對應的機器計劃也要刪除
        mc_plan.objects.filter(pomaster_id=master_id).delete()
        # 先不要改變
        master.closed_bool = False
        master.save()
        return JsonResponse({'message': '刪除成功'})
    except po_master.DoesNotExist:
        return JsonResponse({'error': '主表記錄不存在'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
