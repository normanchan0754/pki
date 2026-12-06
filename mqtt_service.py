import ssl
import json
import threading
import paho.mqtt.client as mqtt
from django.conf import settings
from django.utils import timezone
import socket
from .mqtt_handler import handle_message

class MQTTService:

    def __init__(self):

        self.lock = threading.Lock()
        self.connected = False

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"pro_worker-{socket.gethostname()}",
        )
        # self.client = mqtt.Client(
        #     callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        #     protocol=mqtt.MQTTv311,
        # )
        self.client.username_pw_set(
            settings.MQTT_USERNAME,
            settings.MQTT_PASSWORD,
        )

        self.client.tls_set(
            tls_version=ssl.PROTOCOL_TLS_CLIENT,
            cert_reqs=ssl.CERT_REQUIRED,
        )
        import logging

        logging.basicConfig(level=logging.DEBUG)

        self.client.enable_logger()

        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.connect()

    def connect(self):

        print("Connecting MQTT...")

        self.client.connect(
            settings.MQTT_HOST,
            settings.MQTT_PORT,
            keepalive=60,
        )
        # print("Before loop_start")
        self.client.reconnect_delay_set(
            min_delay=1,
            max_delay=60,
        )
        self.client.loop_start()
        # print("After loop_start")

        import time

        for i in range(50):
            # 要等它连接上............
            if self.connected:
                print("MQTT Ready")
                return

            time.sleep(0.1)

        raise RuntimeError("MQTT connect timeout")

    def disconnect(self):

        self.client.loop_stop()

        self.client.disconnect()

    def on_connect(
            self,
            client,
            userdata,
            flags,
            reason_code,
            properties,
    ):

        self.connected = True
        print("CONNECTED", id(self), reason_code)

        client.subscribe("factory/test/#",qos=0)
        client.subscribe("factory/task/#",qos=0)
        print("Subscribed: factory/test/#")

    def on_disconnect(
            self,
            client,
            userdata,
            disconnect_flags,
            reason_code,
            properties,
    ):

        self.connected = False

        print("=" * 60)
        print("MQTT DISCONNECTED")
        print("reason_code =", reason_code)
        print("disconnect_flags =", disconnect_flags)
        print("properties =", properties)
        print("is_connected =", client.is_connected())
        print("=" * 60)

        if reason_code != 0:
            print("Trying reconnect...")

    def publish(self, topic, payload, qos=0):
        # print("TOPIC :", topic)
        # print("PAYLOAD :", payload)

        if not self.connected:
            print("MQTT Not Connected")
            return False

        if isinstance(payload, dict):
            payload = json.dumps(payload, ensure_ascii=False)

        #print("JSON :", payload)

        info = self.client.publish(
            topic,
            payload,
            qos=settings.MQTT_QOS,
            retain=False,   # 要不要保留信息
        )
        # info.wait_for_publish(timeout=5)

        # print(
        #     "published =",
        #     info.is_published(),
        # )
        # print(
        #     "rc =", info.rc,
        #     "mid =", info.mid,
        #     "connected =", self.connected,
        #     "is_connected =", self.client.is_connected(),
        # )

        return info.rc == mqtt.MQTT_ERR_SUCCESS

    def publish_log(
            self,
            task_id,
            message,
            level="INFO",
    ):

        # print("Before publish:", self.connected, self.client.is_connected())

        topic = (
            f"{settings.MQTT_BASE_TOPIC}"
            f"/task/{task_id}/log"
        )

        payload = {
            "task": task_id,
            "time": timezone.now().strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        }

        result = self.publish(topic, payload)

        # print("After publish:", self.connected, self.client.is_connected())

        return result

    def publish_progress(
            self,
            task_id,
            current,
            total,
            percent,
            message="",
    ):

        topic = (
            f"{settings.MQTT_BASE_TOPIC}"
            f"/task/{task_id}/progress"
        )

        payload = {
            "task": task_id,
            "current": current,
            "total": total,
            "percent": percent,
            "message": message,
            "time": timezone.now().strftime("%H:%M:%S"),
        }

        return self.publish(topic, payload)

    def publish_status(
            self,
            task_id,
            status,
            message="",
    ):

        topic = (
            f"{settings.MQTT_BASE_TOPIC}"
            f"/task/{task_id}/status"
        )

        payload = {
            "task": task_id,
            "status": status,
            "message": message,
            "time": timezone.now().strftime("%H:%M:%S"),
        }

        return self.publish(topic, payload)
    def on_message(
            self,
            client,
            userdata,
            msg,
    ):
        handle_message(
            msg.topic,
            msg.payload.decode(),
        )

mqtt_service = None


def start_mqtt():
    global mqtt_service

    if mqtt_service is None:
        mqtt_service = MQTTService()

    return mqtt_service


def get_mqtt():
    return mqtt_service

#
# mqtt_service = MQTTService()
