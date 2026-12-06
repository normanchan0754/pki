# services/task/log.py

from pki.models import TaskLog


def write_log(task, message, level="INFO", publish=False):

    TaskLog.objects.create(
        task=task,
        message=message,
        level=level,
    )

    if publish:
        from pki.mqtt_service import get_mqtt
        mqtt = get_mqtt()
        if mqtt:
            mqtt.publish_log(
                task.id,
                message,
                level,
            )