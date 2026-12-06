import json
from pki.services.task.service import TaskService

TASKS = {}


def task_test(data, context):

    print("=" * 60)
    print("EXECUTE TEST TASK")
    print(data)
    print("=" * 60)


TASKS["TEST"] = task_test


def handle(topic, payload, context):

    print("=" * 60)
    print("TASK HANDLER")
    print(topic)

    try:

        if topic.endswith("/progress"):
            return

        data = json.loads(payload)

        if "cmd" not in data:
            return

        TaskService.execute(data, context)

    except Exception as ex:
        print(ex)

    print("=" * 60)