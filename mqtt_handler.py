from pki.core.context import create_context
from .handlers.test_handler import handle as test_handler
from .handlers.task_handler import handle as task_handler
#在mqtt_service 里也有设置 topic

HANDLERS = {
    "factory/test": test_handler,
    "factory/task": task_handler,
}

def handle_message(topic, payload):

    context = create_context()

    for prefix, handler in HANDLERS.items():
        if topic.startswith(prefix):
            return handler(topic, payload, context)

    print(f"Unknown topic: {topic}")