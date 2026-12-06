# report/task.py

from pki.services.report.service import get_report

def send_report_execute(data, context):
    # 开始进入这里
    # print("data =", data)
    # print("context =", context)

    report = data["report"]
    progress = context["progress"]
    progress.log(f"Sending {report}...")
    progress.update(message=f"Sending {report}...")
    get_report().send(report, progress=progress)
    progress.update(message="Completed")