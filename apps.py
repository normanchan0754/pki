import os
from django.apps import AppConfig

class PkiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'pki'

    #Reload Process 不启动 MQTT
    def ready(self):
        if os.environ.get("RUN_MAIN") != "true":
            return
        # from .mqtt_service import start_mqtt
        # start_mqtt()
