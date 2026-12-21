from django.utils import timezone

from .log import write_log
from .erp_import import execute as erp_import_execute
from .vercel_import import execute as vercel_import_execute
from .hanginglines_import import execute as hanglines_import_execute
from .daily_update import execute as daily_update_execute
from pki.services.report.task import send_report_execute as wechat_import_execute
from pki.search.analysis.efficiency_risk import execute as efficiency_risk_execute
from pki.search.analysis.delivery_risk import execute as delivery_risk_execute
from pki.search.analysis.unplan_risk import execute as unplan_risk_execute
#from pki.search.analysis.backto_ogac import execute as backto_ogac_execute
from .exception_board import execute as exception_board_execute
from .data_clean import execute as data_clean_execute
from pki.models import TaskProgress
from datetime import timedelta


class TaskService:
    TASKS = {}

    @classmethod
    def register(cls, name, func):
        cls.TASKS[name] = func

    @classmethod
    def execute(cls, data, context):
        progress = context.get("progress")

        cmd = data.get("cmd")
        if progress:
            progress.log(f"Execute CMD : {cmd}")

        print(f"Execute CMD : {cmd}")
        # print(cls.TASKS)

        handler = cls.TASKS.get(cmd)
        data["task"] = context.get("task")
        data["progress"] = context.get("progress")
        if handler:
            return handler(data, context)

        raise Exception(f"Unknown command : {cmd}")

    @staticmethod
    def log(task, message, level="INFO"):
        return write_log(task, message, level)

    @classmethod
    def create(
            cls,
            *,
            cmd,
            task,
            module="",
            user=None,
            total=0,
            data=None,
            priority=5,
            schedule_time=None,
            retry=3,
    ):

        if schedule_time is None:
            schedule_time = timezone.now()

        return TaskProgress.objects.create(
            cmd=cmd,
            task=task,
            module=module,
            user=user,
            status="PENDING",
            total=total,
            priority=priority,
            schedule_time=schedule_time,
            data=data or {},
            retry_count=0,
            max_retry=retry,
        )

    @classmethod
    def start(cls, task, worker=""):

        task.status = "RUNNING"
        task.worker = worker
        task.picked_at = timezone.now()
        task.save(update_fields=[
            "status",
            "worker",
            "picked_at",
        ])

    @classmethod
    def success(cls, task):

        task.status = "SUCCESS"
        task.finished_at = timezone.now()
        task.save(update_fields=[
            "status",
            "finished_at",
        ])

    @classmethod
    # @staticmethod
    def failed(cls, task, ex):
        cls.log(task, str(ex), "ERROR")

        task.retry_count += 1

        if task.retry_count <= task.max_retry:
            # ★ 就放这里 ★
            cls.log(
                task,
                f"Retry {task.retry_count}/{task.max_retry} after 1 minute",
                "WARNING",
            )

            task.status = "PENDING"
            task.worker = ""
            task.message = f"Retry {task.retry_count}/{task.max_retry}"

            # 一分钟后重新执行
            task.schedule_time = timezone.now() + timedelta(minutes=1)

            task.save(update_fields=[
                "status",
                "worker",
                "retry_count",
                "message",
                "schedule_time",
            ])

            return

        task.status = "FAILED"
        task.message = str(ex)[:250]  # 截断
        task.finished_at = timezone.now()

        task.save(update_fields=[
            "status",
            "message",
            "finished_at",
            "retry_count",
        ])


def task_test(task, data, context):
    print("=" * 60)
    print("TASK TEST")
    print(task.id)
    print(data)
    print("=" * 60)

print("========== TASK REGISTER ==========")
print(TaskService.TASKS)
TaskService.register("TEST", task_test)
TaskService.register("ERP_IMPORT", erp_import_execute)
TaskService.register("VERCEL_IMPORT", vercel_import_execute, )
TaskService.register("HANGINGLINES_IMPORT", hanglines_import_execute, )
TaskService.register("WEBCHAT_DB", wechat_import_execute, )
TaskService.register("DAILY_IMPORT", daily_update_execute, )
TaskService.register("EFFICIENCY_RISK", efficiency_risk_execute, )
TaskService.register("DELIVERY_RISK", delivery_risk_execute, )
TaskService.register("UNPLAN_RISK", unplan_risk_execute, )
TaskService.register("DATA_CLEAN", data_clean_execute, )
TaskService.register("EXCEPTION_BOARD", exception_board_execute)
# TaskService.register("BACKTO_OGAC", backto_ogac_execute, )

