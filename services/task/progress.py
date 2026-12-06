from pki.services.task.service import TaskService
from django.utils import timezone
from pki.models import TaskProgress, TaskLog
from pki.current_user import get_current_user
# from .mqtt_service import mqtt_service


class Progress:
    def __init__(self, task, total=0, module="", user=None, message=""):
        if user is None:
            user = get_current_user()
        self.obj = TaskProgress.objects.create(
            task=task,
            module=module,
            user=user,
            total=total,
            message=message,
            status="RUNNING",
        )

    def log(self, message, level="INFO",publish=False,):

        TaskLog.objects.create(
            task=self.obj,
            message=message,
            level=level,
        )
        from pki.mqtt_service import get_mqtt
        mqtt = get_mqtt()
        # if mqtt :
        if publish:
            mqtt.publish_log(
                self.obj.id,
                message,
                level,
            )


    def info(self, message):
        self.log(message, "INFO")

    def warning(self, message):
        self.log(message, "WARNING")

    def error(self, message):
        self.log(message, "ERROR")


    @property
    def id(self):
        return self.obj.id

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):

        if exc_type is None:
            self.finish()
        else:
            self.fail(str(exc_val))

        return False

    def advance(self, step=1, message=None):

        self.obj.current += step

        if self.obj.total:
            self.obj.current = min(self.obj.current, self.obj.total)
            self.obj.percent = round(
                self.obj.current * 100 / self.obj.total,
                2,
            )

        update_fields = ["current", "percent"]

        if message is not None:
            self.obj.message = message
            update_fields.append("message")

        self.obj.save(update_fields=update_fields)
        from pki.mqtt_service import get_mqtt
        mqtt = get_mqtt()
        if mqtt:
            mqtt.publish_progress(
                task_id=self.obj.id,
                current=self.obj.current,
                total=self.obj.total,
                percent=self.obj.percent,
                message=self.obj.message,
            )
    def set_message(self, message):

        self.obj.message = message

        self.obj.save(update_fields=["message"])

    def finish(self, message="Finished"):

        self.obj.current = self.obj.total
        self.obj.percent = 100
        self.obj.status = "SUCCESS"
        self.obj.message = message
        self.obj.finished_at = timezone.now()

        self.obj.save(update_fields=[
            "current",
            "percent",
            "status",
            "message",
            "finished_at",
        ])
        from pki.mqtt_service import get_mqtt
        mqtt = get_mqtt()
        if mqtt:
            mqtt.publish_status(
                task_id=self.obj.id,
                status="SUCCESS",
                message=message,
            )

        self.log(message)

    def fail(self, message):

        self.obj.status = "FAILED"
        self.obj.message = str(message)
        self.obj.finished_at = timezone.now()

        self.obj.save(update_fields=[
            "status",
            "message",
            "finished_at",
        ])
        from pki.mqtt_service import get_mqtt
        mqtt = get_mqtt()
        if mqtt:
            mqtt.publish_status(
                task_id=self.obj.id,
                status="FAILED",
                message=str(message),
            )

        self.log(str(message), "ERROR")

    def print(self, message, level="INFO", save=True):

        #print(message)

        if save:
            self.log(message, level)
        else:
            self.set_message(message)

    ################ for mqtt ####################

    @classmethod
    def attach(cls, task_progress):
        obj = cls.__new__(cls)
        obj.obj = task_progress
        return obj

    def update(self, current=None, total=None, message=None):

        if total is not None:
            self.obj.total = total

        if current is not None:
            self.obj.current = current

        if self.obj.total:
            self.obj.percent = round(
                self.obj.current * 100 / self.obj.total,
                2,
            )

        if message is not None:
            self.obj.message = message

        self.obj.save()

        from pki.mqtt_service import get_mqtt
        mqtt = get_mqtt()
        if mqtt:
            mqtt.publish_progress(
                task_id=self.obj.id,
                current=self.obj.current,
                total=self.obj.total,
                percent=self.obj.percent,
                message=self.obj.message,
            )