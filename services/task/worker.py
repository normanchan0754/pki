from pki.models import TaskProgress
import traceback,socket,time
from django.utils import timezone
from django.db import connections, close_old_connections
from pki.models import TaskProgress
from pki.services.task.service  import TaskService
from pki.core.context import create_context
from pki.scheduler import Scheduler
from django.db import transaction
from .progress import Progress


class Worker:
    def __init__(self):
        self.scheduler = Scheduler()

    def run(self):
        # from pki.mqtt_service import start_mqtt
        # start_mqtt()
        print("=" * 60)
        print("WORKER STARTED")
        print("=" * 60)
        last_heartbeat = 0
        while True:
            try:
                print("get_next_task() 5s",timezone.now())
                task = self.get_next_task()
                if task:
                    print(f"task is :{task}")
                    self.execute(task)
                print("self.scheduler.run()")
                self.scheduler.run()
                time.sleep(5)
            except KeyboardInterrupt:
                print("Worker Stopped")
                break
            except Exception as ex:
                print("=" * 60)
                print("WORKER ERROR")
                print(ex)
                if "Server has gone away" in str(ex):
                    print("MySQL disconnected. Skip and continue.")
                    # 關閉失效的資料庫連線
                    from django.db import connections
                    connections.close_all()
                    time.sleep(5)
                    continue
                self.recover(ex)
                print("=" * 60)
                time.sleep(3)

    def recover(self, ex):
        print("=" * 60)
        print("WORKER RECOVER")
        print(type(ex).__name__)
        print(ex)
        print("=" * 60)
        time.sleep(5)

    def execute(self, task):
        print("=" * 60)
        print(f"Task:  ({task})")
        print(f"Execute Task #{task.id} ({task.cmd})")
        progress = Progress.attach(task)

        data = {
            "task": task.id,
            "cmd": task.cmd,
            **task.data,
        }

        context = {
            "task": task,
            "progress": progress,
        }

        try:
            TaskService.execute(data, context)
            progress.finish()

        except Exception as ex:
            progress.fail(ex)

        # try:
        #     progress = Progress.attach(task)
        #
        #     data = {
        #         "task": task.id,
        #         "cmd": task.cmd,
        #         **task.data,
        #     }
        #
        #     context = {
        #         "task": task,
        #         "progress": progress,
        #     }
        #
        #     TaskService.execute(data, context)
        #
        #     TaskService.success(task)
        #
        # except Exception as ex:
        #     print(ex)
        #     TaskService.failed(task, ex)

    def get_next_task(self):
        # print("get_next_task() begin")
        with transaction.atomic():
            task = (
                TaskProgress.objects
                .select_for_update(skip_locked=True)
                .filter(
                    status="PENDING",
                    schedule_time__lte=timezone.now(),
                )
                .order_by(
                    "-priority",
                    "started_at",
                )
                .first()
            )

            if task is None:
                return None
            print(f'task={task.id}, {task.task},cmd={task.cmd}, priority={task.priority} ready to execute')
            TaskService.start(
                task,
                worker=socket.gethostname(),
            )

            return task

        # return (
        #     TaskProgress.objects
        #     .filter(
        #         status="PENDING",
        #         schedule_time__lte=timezone.now(),
        #     )
        #     .order_by(
        #         "-priority",
        #         "started_at",
        #     )
        #     .first()
        # )