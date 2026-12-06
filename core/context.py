from django.utils import timezone
from .app import App


def create_context():
    return {
        "mqtt": App.mqtt(),
        "time": timezone.now(),
    }