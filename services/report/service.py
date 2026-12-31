from pathlib import Path

from .report_config import REPORTS
from pki.services.capture.dashboard import DashboardCapture
from pki.services.wechat.wechat_service import get_wechat
from pki.services.zalo.zalo_service import get_zalo
from urllib.parse import urlencode
from django.urls import reverse


HOST = "http://172.22.80.222:8000/"
# HOST = "http://127.0.0.1:8000/"
class ReportService:

    def __init__(self):

        self.capture = DashboardCapture()
        # self.wechat = get_wechat()
        self.zalo = get_zalo()
        self.output = Path("D:/Report")
        self.output.mkdir(exist_ok=True)

    def send(self, report_name, progress=None):
        report = REPORTS[report_name]

        url = HOST + reverse(
            report.url_name,
            kwargs=report.url_kwargs or None,
        )

        if report.query:
            url += "?" + urlencode(report.query)

        print(f'Sending report to {url}')
        # if progress:
        #     progress.log(f'Sending report to {url}')

        try:
            # if progress:
            #     progress.log(f'opening  {url}')
            self.capture.open(url)
            filename = self.output / report.filename
            # if progress:
            #     progress.log(f'capturing  {url} to {filename}')

            self.capture.capture(
                selector=report.selector,
                filename=str(filename),
                wait=report.wait,
            )

        finally:
            # if progress:
            #     progress.log(f'close capture')
            self.capture.close()


        # self.wechat.send_text(
        #     report.group,
        #     report.title,
        # )
        #
        # self.wechat.send_image(
        #     report.group,
        #     str(filename),
        # )
        # if progress:
        #     progress.log(f'sending image  {filename} to ZALO {report.group}')


        # if progress:
        #     progress.log(f'sending text  {report.title} to ZALO {report.group}')
        # self.zalo.send_text(
        #     report.group,
        #     report.title,
        # )
        # self.zalo.send_image(
        #     report.group,
        #     str(filename),
        # )
        # self.zalo.send_txt_and_image(
        #     report.group,
        #     report.title,
        #     str(filename),
        # )

        self.zalo.send_checked(
            report.group,
            report.title,
            str(filename),
        )
_report = None


def get_report():
    print("get_report(): Getting report...")
    global _report
    if _report is None:
        print("get_report():Creating ReportService...")
        _report = ReportService()
        print("get_report():ReportService created.")

    return _report