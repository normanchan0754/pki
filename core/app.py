# pki/core/app.py

class App:
    _mqtt = None

    @classmethod
    def mqtt(cls):
        if cls._mqtt is None:
            from pki.mqtt_service import start_mqtt   # ← 移到这里
            cls._mqtt = start_mqtt()
        return cls._mqtt