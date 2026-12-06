def execute(data, context):
    from pki.progress import Progress
    from pki.models.models_base import Basedata
    from pki.sunrise import gensunrisehour
    task_id = data["task"]
    with Progress(
            task=task_id,
            module="HANGINGLINES_IMPORT",
            total=100,
            message="Starting..."
    ) as progress:

        try:
            HANGINGLINES = Basedata.objects.filter(myname__startswith='SUN', para1='WORKLINE')  # 鏈接的串
        except Basedata.DoesNotExist:
            progress.log("Error", level="ERROR")

        try:
            for LINE in HANGINGLINES:
                link = LINE.mydesc
                fac = LINE.myname.replace('SUN', '')
                result = gensunrisehour(link, fac)
                progress.log(f"完成{fac}吊挂线数据导入")

        except Exception as e:
            progress.log("Error", level="ERROR")
            raise Exception(f"請求異常: {str(e)}")

        progress.log("所有任務執行完畢。")