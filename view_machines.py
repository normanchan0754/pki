from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.forms import modelformset_factory
from django import forms
from .models import PO_erp, Group, mc_parts, mc_parts_detail, mc_model, Holiday, mc_list, \
    mc_plan,mcpo_master,mcpo_detail,weekplan_master,weeklyplaned_detail,Style_fty_ERP,mcpo_plan
from django.urls import reverse
from django.db import transaction
import json
import logging
import datetime
import pandas as pd
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Sum
from .machineaps import APS_MACHINE
import numpy as np
from .myunit import *
from django.utils import timezone
logger = logging.getLogger(__name__)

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

class PoMasterForm(forms.ModelForm):
    class Meta:
        model = mcpo_master
        fields = ['mcpo_master','type_text','earlyday_int','ie_int']

        widgets = {
            'type_text': forms.TextInput(attrs={'readonly': 'readonly'}),
        }
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['earlyday_int'].initial = 0
        self.fields['mcpo_master'].queryset = weekplan_master.objects.filter(
            closed_bool=True,start_date__gte=datetime.date.today()).order_by('work_order_no')

    def clean(self):
        cleaned_data = super().clean()
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        if commit:
            instance.save()
        return instance

def po_master_create(request,typetext='MAY TUI'):
    if request.method == 'POST':
        form = PoMasterForm(request.POST)
        if form.is_valid():
            po_master_instance = form.save(commit=False)
            po_master_instance.type_text = typetext
            po_master_instance.save()

            mcpo_masterid = po_master_instance.mcpo_master_id
            master_data = weekplan_master.objects.get(id=mcpo_masterid)  # object
            style = getattr(master_data, f'style_text')

            style_data = Style_fty_ERP.objects.filter(style_text=style).first()  # object
            ftystyle = getattr(style_data, f'ftystyle_text')

            detailobj = weeklyplaned_detail.objects.filter(weekplan_master=mcpo_masterid).values()
            for index, row in enumerate(detailobj):
                # detail = mc_parts_detail.objects.filter(part_id=styleid, size_text=row['size_text']).select_related(
                #     'model_text').first()
                detail = mc_parts_detail.objects.filter(part__style_text=ftystyle, size_text=row['size_text']).select_related(
                    'model_text').first()
                model = detail.model_text.name_text if detail and detail.model_text else ''

                mcpo_detail.objects.create(
                    mcpo_master_id=po_master_instance.id,
                    col_text=row['col_text'],
                    size_text=row['size_text'],
                    model_text=model,
                    qty_int=row['qty_int'],
                    prod_date=row['prod_date'],
                    priority_int=row['id']
                )

            return redirect('pkiapp:mcpo_master_update', pk=po_master_instance.pk)
    else:
        form = PoMasterForm(initial={'type_text':typetext})
    return render(request, 'MC/mcpo_master_create.html', {
        'form': form,
        'action': 'Create'
    })

class PoDetailForm(forms.ModelForm):
    size_text = forms.CharField(required=False, label='Size', widget=forms.TextInput(attrs={'readonly': 'readonly'}))
    model_text = forms.CharField(required=False, label='Model', )
    model_text_hidden = forms.CharField(widget=forms.HiddenInput(), required=False)
    qty_int = forms.IntegerField(min_value=0, required=True, label='Quantity')
    priority_int = forms.IntegerField(widget=forms.HiddenInput(), required=False)

    class Meta:
        model = mcpo_detail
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

def po_master_update(request, pk):
    po_master_instance = get_object_or_404(mcpo_master, pk=pk)
    typetext = po_master_instance.type_text
    PoDetailFormSet = modelformset_factory(mcpo_detail, form=PoDetailForm, extra=0, can_delete=False)

    if request.method == 'POST':
        form = PoMasterForm(request.POST, instance=po_master_instance)
        formset = PoDetailFormSet(request.POST,
                                  queryset=mcpo_detail.objects.filter(mcpo_master=po_master_instance).order_by(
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
                        # logger.debug(
                        #     f"Updated mcpo_detail ID={detail.id}, Size={detail.size_text}, Model={detail.model_text}, Qty={detail.qty_int}, Priority={detail.priority_int}")

                # Calculate poqty_int AFTER saving mcpo_details
                po_master_instance.poqty_int = sum(detail.qty_int for detail in po_master_instance.mcpo_details.all())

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

            return redirect('pkiapp:mcpo_master_list',typetext=typetext)
        else:
            logger.error(f"Form errors: {form.errors}, Formset errors: {formset.errors}, {formset.non_form_errors()}")
    else:
        form = PoMasterForm(instance=po_master_instance)
        formset = PoDetailFormSet(
            queryset=mcpo_detail.objects.filter(mcpo_master=po_master_instance).order_by('priority_int'))

    return render(request, 'MC/mcpo_master_update.html', {
        'form': form,
        'formset': formset,
        'po_master': po_master_instance,
        'action': 'Update'
    })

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

def po_master_list(request,typetext='MAY TUI'):
    po_masters = mcpo_master.objects.filter(closed_bool=False,type_text=typetext)
    #print(po_masters,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
    return render(request, 'MC/mcpo_master_list.html', {'po_masters': po_masters,'type_text':typetext})

def po_master_data(request):  # 已排的主表,共用不行，要分开
    type_text = request.GET.get('type_text')
    if request.method == 'GET':
        masters = mcpo_master.objects.filter(closed_bool=True).values(
            'id', 'type_text','earlyday_int','mcpo_master__start_date','mcpo_master__ogroup_text','mcpo_master__style_text','mcpo_master__poqty_int',
        )
        result = []
        for master in masters:
            sizes = mcpo_detail.objects.filter(mcpo_master_id=master['id']).order_by('priority_int').values_list(
                'size_text', flat=True
            )
            size_text = '/'.join(sizes)
            master_data = {
                'id': master['id'],
                'group_text': master['mcpo_master__ogroup_text'],
                'style_text': master['mcpo_master__style_text'],
                'start_date': master['mcpo_master__start_date'].strftime('%Y-%m-%d'),
                'earlyday_int': master['earlyday_int'],
                'poqty_int': master['mcpo_master__poqty_int'],
                'size_text': size_text
            }
            result.append(master_data)
        #logger.info(f"Retrieved {len(result)} open PO_MASTER records")
        return JsonResponse(result, safe=False)
    else:
        logger.error(f"Invalid request method: {request.method}")
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)

def po_plan_data(request):
    pomaster_id = request.GET.get('pomaster_id')
    if not pomaster_id:
        return JsonResponse([], safe=False)

    plans = mcpo_plan.objects.filter(pomaster_id=pomaster_id).values(
        'task_id', 'group_text', 'style_text', 'size_text', 'model_text',
        'qty_int', 'prod_date', 'mc_text', 'prod_date',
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
            'prod_date': plan['prod_date'].strftime('%Y-%m-%d'),
            'due_date': plan['due_date'].strftime('%Y-%m-%d'),
            'hours_float': '{:.1f}'.format(plan['hours_float'])
        }
        result.append(plan_data)
    return JsonResponse(result, safe=False)

@csrf_exempt
def mcpomaster_sendback(request, master_id):
    try:
        master = mcpo_master.objects.get(id=master_id)
        mcpo_plan.objects.filter(pomaster_id=master_id).delete()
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

@csrf_exempt
def po_master_delete(request, master_id):  # 刪除排的計劃
    try:
        master = mcpo_master.objects.get(id=master_id)
        master.delete()
        return JsonResponse({'message': '刪除成功'})
    except mcpo_master.DoesNotExist:
        return JsonResponse({'error': '主表記錄不存在'}, status=404)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)

def json_mcmaster(request, status=0):  # 派工的主表，返加的是JSON,取已經排入 CLOSED_BOOL=True,可加參數並統一
    if request.method == 'GET':
        # 先不要改
        masters = mcpo_master.objects.filter(closed_bool=status).values(
            'id', 'type_text','mcpo_master__start_date','mcpo_master__ogroup_text','mcpo_master__style_text','mcpo_master__poqty_int',
        )

        result = []
        for master in masters:
            master_data = {
                'pk': master['id'],
                'type_text': master['type_text'],
                'group': master['mcpo_master__ogroup_text'],
                'style': master['mcpo_master__style_text'],
                'start_date': master['mcpo_master__start_date'],
                'po_quantity': master['mcpo_master__poqty_int'],
            }
            result.append(master_data)

        # logger.info(f"Retrieved {len(result)} open PO_MASTER records")
        return JsonResponse(result, safe=False)
    else:
        logger.error(f"Invalid request method: {request.method}")
        return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=400)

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
            po_masters = mcpo_master.objects.filter(id__in=valid_ids)
            if len(po_masters) != len(valid_ids):
                invalid_ids = set(valid_ids) - set(mcpo_masters.values_list('id', flat=True))
                logger.warning(f"Invalid IDs: {invalid_ids}")
                return JsonResponse({'status': 'error', 'message': f'Invalid IDs: {invalid_ids}'}, status=400)

            task_data = pd.DataFrame.from_records(
                mcpo_detail.objects.filter(mcpo_master_id__in=po_masters).order_by('priority_int').values(
                    "id", "mcpo_master_id", "mcpo_master__mcpo_master__ogroup_text", "mcpo_master__mcpo_master__style_text",
                    "priority_int", "size_text", "model_text", "qty_int","prod_date"
                ))
            task_data.rename(columns={
                "id": 'PK', "mcpo_master_id": 'parent_id', "mcpo_master__mcpo_master__ogroup_text": 'GROUP',
                "mcpo_master__mcpo_master__style_text": 'STYLE', "priority_int": 'priority', "size_text": 'SIZE',
                "model_text": 'MODEL', "qty_int": 'QTY',"prod_date":'PROD_DATE'
            }, inplace=True)

            po_data = pd.DataFrame.from_records(
                mcpo_master.objects.filter(pk__in=po_masters).values(
                    "id", "type_text","mcpo_master__ogroup_text", "mcpo_master__style_text", "mcpo_master__start_date",  "earlyday_int",
                    "ie_int",
                ))
            po_data.rename(columns={
                "id": 'PK', "mcpo_master__ogroup_text": 'GROUP', "mcpo_master__style_text": 'STYLE',
                "mcpo_master__start_date": 'START DATE', "end_date": 'DUE DATE',  "ie_int": 'TAKT',
                "earlyday_int":'EARLYDAY_INT'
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
            print(po_data)
            # po_plan_df, mc_plan_df, po_plan_late_df = APS_MACHINE(
            #     HOLIDAYS=holiday_data, DAILY_HOURS=9, MOLD_CHANGE_HOURS=4, PODATA=po_data, TASKDATA=task_data,
            #     MCDATA=machines_data, MCPLAN=machines_plan
            # )
            # 已经没有LATE_DF
            po_plan_df, mc_plan_df = APS_MACHINE(
                HOLIDAYS=holiday_data, DAILY_HOURS=9, MOLD_CHANGE_HOURS=4, PODATA=po_data, TASKDATA=task_data,
                MCDATA=machines_data, MCPLAN=machines_plan
            )

            po_plan_df.info()
            # if po_plan_late_df.size >0:
            #     return JsonResponse({'status': 'error', 'message': f'產能不足'}, status=400)
            # else:
            # 要看能不能排得下，再確定是否SAVE

            # po_plan_df.rename(columns={
            #     "Task ID": "task_id", "parent_id": "pomaster_id", "PK": "podetail_id", "GROUP": "group_text",
            #     "STYLE": "style_text", "SIZE": "size_text", "MODEL": "model_text", "QTY": "qty_int",
            #     "Date": "prod_date", "Start Time": "start_date", "End Time": "end_date",
            #     "DUE DATE": "due_date", "Assigned Machines": "mc_text", "Hours Used": "hours_float"
            # }, inplace=True)

            po_plan_df.rename(columns={
                "Task ID": "task_id", "parent_id": "pomaster_id", "PK": "podetail_id","GROUP":"group_text",
                "STYLE": "style_text", "SIZE": "size_text", "MODEL": "model_text", "QTY": "qty_int",
                "Date": "prod_date","PROD_DATE":"due_date",
                "Assigned Machines": "mc_text", "Hours Used": "hours_float"
            }, inplace=True)

            po_plan_df["type_text"]=typetext
            po_plan_column_names = [field.name for field in mcpo_plan._meta.fields if field.name != 'id']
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


            mcpo_plan.objects.bulk_create(
                mcpo_plan(**vals) for vals in po_plan_df.to_dict('records')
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
                {'status': 'success', 'message': f'已經發送 {len(valid_ids)} 筆排單 '})
        except json.JSONDecodeError as e:
            logger.error(f"JSON decode error: {str(e)}")
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON format'}, status=400)
        except Exception as e:
            logger.error(f"Unexpected error: {str(e)}", exc_info=True)
            return JsonResponse({'status': 'error', 'message': f'Server error: {str(e)}'}, status=500)
    logger.warning("Invalid request method")
    return JsonResponse({'status': 'error', 'message': 'Invalid request method'}, status=405)


def PLAN(request,typetext='MAY TUI'):
    return render(request, 'MC/po_plan_implementation.html',{'type_text':typetext})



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

def json_mcplanlist(request, start, end):
    df = pd.DataFrame.from_records(
        mc_plan.objects.filter(prod_date__gte=start ).values('mc_text', 'prod_date', 'task_id',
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
                            aggfunc=np.sum,fill_value=0)
    df.reset_index(inplace=True)
    df.columns = [''.join(col).strip().replace('hours_float', '') for col in df.columns.values]
    #df["hours_float"].fillna(0,inplace=True)
    #df["idle_float"].fillna(0,inplace=True)
    # df = df.stack(level=0)
    # df.index.names = ['mc','model', 'hours']



    df = build_formatters(df,1)
    df.info()
    df.columns = ['#' + str(df.columns[i]) for i in range(0, df.columns.size)]
    # 為了json的無序
    data = df.to_dict('records')
    return JsonResponse(data, safe=False, json_dumps_params={'sort_keys': False, 'ensure_ascii': False, })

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