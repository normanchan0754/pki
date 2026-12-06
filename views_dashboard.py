from django.shortcuts import render
from django.http import HttpResponse
import json,os,datetime
import pandas as pd
import numpy as np
from .models.models_pki01 import PO_erp, PO_prog,VIEW_PO_prog
from .models.models_base import Style_fty
from .views import get_poprog_df
from .genrpt_poprog import showprog2
from django.http import JsonResponse
from django_pandas.io import read_frame
from .myunit import dict_diangoChange
from .forms import UpdateJsonForm
from django.conf import settings
from django.urls import resolve

def gen_prog(searchfield):
    sealist = PO_prog.objects.all().values_list('sea_text', flat=True)   #用season
    mytotal = pd.DataFrame(columns=['None'])

    df_posize = pd.DataFrame.from_records(PO_erp.objects.filter(season_text__in=sealist).values())
    df_posize = dict_diangoChange(df_posize, 'PO_erp', False)
    df_prog = pd.DataFrame.from_records(PO_prog.objects.all().values())
    df_prog = dict_diangoChange(df_prog, 'po_prog', False)

    if len(df_prog) > 0:  #call showprog2
        data_now = showprog2(df_posize, df_prog, searchfield)
        del_obj = VIEW_PO_prog.objects.filter(prog_text=searchfield)
        del_obj.delete()
        df_records = data_now.to_dict('records')
        # writer = pd.ExcelWriter('D:\\進度.xlsx', engine='openpyxl')
        # data_now.to_excel(writer, sheet_name='Price', index=True)
        # writer.close()
        model_instances = [VIEW_PO_prog(
            prog_text=record['項目'],
            cpo_text=record['CPO'],
            col_text=record['色組'],
            size_text=record['尺寸'],
            poitem_text=record['PO ITEM'],
            prog_int=record['完成數'],
        ) for record in df_records]
        VIEW_PO_prog.objects.bulk_create(model_instances, ignore_conflicts=True)
    return True

def gen_jonfile(fac,lt,searchfield):
    data_now = get_poprog_df(fac,lt,searchfield)
    filepath = os.path.join(settings.MEDIA_ROOT, 'json/')
    print('gen_jonfile')
    if len(data_now) > 0:
        mytotal = pd.pivot_table(data_now, index=['BUY'], columns=['工廠'], values=['欠數'],
                                 aggfunc=[np.sum],
                                 fill_value=0)
        mytotal.reset_index(inplace=True)
        mytotal.columns = [''.join(col).strip().replace('sum', '').replace('欠數', 'X') for col in mytotal.columns.values]
        # mytotal['CRD']=mytotal['CRD'].apply(lambda s: '{:%m-%d}'.format(s))
        # mytotal['TOTAL']=mytotal['A']+mytotal['B']+mytotal['C']
        # mytotal = mytotal[mytotal['TOTAL']!=0].head(5)
        # mytotal['A'] = mytotal['A'].apply(lambda x: format(x, ',.0f'))
        filename = filepath + searchfield + '.json'
        writejons(mytotal, filename)
    return True

def writejons(df,filename):
    data = df.to_json(orient='records',force_ascii=False,date_format='epoch')
    # print(data)
    # json.loads(df)
    with open(filename, 'w') as outfile:
        outfile.write(data)
        # json.dump(data, outfile,ensure_ascii=False)


def Update_json(request):  #創建到數據庫
    if request.method == "GET":
        obj = UpdateJsonForm()
        context = {'myform': obj}
        return render(request, 'updatejson.html', context=context)
    if request.method == "POST":
        method_ojb = UpdateJsonForm(request.POST)
        if method_ojb.is_valid():
            methodlist = []
            methodlist = method_ojb.cleaned_data["json_choice"]  #post 才有
            #print(methodlist)
            for method in methodlist:
                if method=="排程數":
                    df = gen_prog(method)  # 創建到數據庫
                    gen_jonfile('PKI', 45, method)
                elif method == "派工數F":
                    df = gen_prog(method)   # 創建到數據庫
                    gen_jonfile('PKI', 30, method)
                elif method == "QC數":
                    df = gen_prog(method)   # 創建到數據庫
                    gen_jonfile('PKI', 7, method)
                elif method == "入倉數":
                    df = gen_prog(method)   # 創建到數據庫
                    gen_jonfile('PKI', 7, method)

            gen_jonfile('PKI',90, '未包裝數')
            gen_jonfile('PKI', 90, '在制品數')
        OK = 1
        if OK:
            return HttpResponse('Success!')
        else:
            return HttpResponse('False!')

def Update_json2(request):
    if request.method == "GET":
        obj = UpdateJsonForm()
        context = {'myform': obj}
        return render(request, 'updatejson.html', context=context)
    if request.method == "POST":
        method_ojb = UpdateJsonForm(request.POST)
        filepath = os.path.join(settings.MEDIA_ROOT, 'json/')
        if method_ojb.is_valid():
            methodlist = method_ojb.cleaned_data["json_choice"]  #post 才有
            for method in methodlist:
                if method=="排程數":
                    df = gen_jonfile('PKI',45, method)
                elif method == "派工數F":
                    df = gen_jonfile('PKI',30, method)
                elif method == "QC數":
                    df = gen_jonfile('PKI',7, method)
                elif method == "入倉數":
                    df = gen_jonfile('PKI',7, method)
                elif method == "未包裝數":
                    df = gen_jonfile('PKI',90, method)
                elif method == "半成品數":
                    df = gen_jonfile('PKI',90, method)
                elif method == "成品數":
                    df = gen_jonfile('ALL',90, method)

                filename=filepath+method+'.json'
                writejons(df,filename)


        OK = 1
        if OK:
            return HttpResponse('Success!')
        else:
            return HttpResponse('False!')


def last5(request):
    test = testjson(request)
    data = {
        "name": "张三",
        "age": "25",
        "id": "19000347",
    }

    test = json.dumps(data,ensure_ascii=False)
    return render(request, "dailycmt2.html",{"norman":test})

def dailycmt2(request):
    current_url = resolve(request.path_info).url_name  # 是不是要來update的
    #datalist =  [{"id": 0,"name": "Item 0","price": "$0"},{"id": 1,"name": "Item 1","price": "$1"}]
    datalist = {"total": 2, "norman":"我的天啊","rows": [{"id": 0, "name": "Item 0", "price": "$0"}, {"id": 1, "name": "Item 1", "price": "$1"}]}
    return JsonResponse({'mystring':datalist},json_dumps_params={'ensure_ascii':False})   #這個可以傳給BOOTSTRAP-TABLE




def testjson(request):
     data={
         "name": "张三",
         "age": "25",
         "id": "19000347",
     }
     return JsonResponse(data,json_dumps_params={'ensure_ascii':False})