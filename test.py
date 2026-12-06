import json
import socket
import ssl
import time

import paho.mqtt.client as mqtt

# ========= 修改这里 =========
HOST = "6e44fb5d35834dbba7f0d85fcc788152.s1.eu.hivemq.cloud"
PORT = 8883
USERNAME = "pkihivemq"
PASSWORD = "abcd.1234"
TOPIC = "factory/test"
# ===========================

client = mqtt.Client(
    mqtt.CallbackAPIVersion.VERSION2,
    client_id=f"test-{socket.gethostname()}",
)

client.username_pw_set(USERNAME, PASSWORD)

client.tls_set(
    tls_version=ssl.PROTOCOL_TLS_CLIENT,
    cert_reqs=ssl.CERT_REQUIRED,
)

client.enable_logger()


def on_connect(client, userdata, flags, reason_code, properties):
    print("CONNECTED:", reason_code)

    payload = {
        "time": time.strftime("%H:%M:%S"),
        "msg": "Hello MQTT",
    }

    # print("publish() returned")
    #
    # print("rc =", info.rc)
    #
    # print("waiting...")
    #
    # ok = info.wait_for_publish(timeout=5)
    #
    # print("wait result =", ok)
    #
    # print("published =", info.is_published())
    #
    # print("on_connect end")


def on_publish(client, userdata, mid, reason_code, properties):
    print("PUBLISHED mid =", mid)


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    print("=" * 60)
    print("DISCONNECT")
    print("flags      =", disconnect_flags)
    print("reason     =", reason_code)
    print("properties =", properties)
    print("=" * 60)


def on_log(client, userdata, level, buf):
    print("LOG:", buf)


client.on_connect = on_connect
client.on_disconnect = on_disconnect
client.on_publish = on_publish
client.on_log = on_log

print("Connecting...")
client.connect(HOST, PORT, keepalive=60)
client.loop_start()

time.sleep(5)

print("Publishing...")

info = client.publish(
    TOPIC,
    json.dumps({"msg": "Hello"}),
    qos=0,
)

print("rc =", info.rc)

while True:
    time.sleep(1)

# while True:
#     time.sleep(1)
# try:
#     while True:
#         time.sleep(1)
# except KeyboardInterrupt:
#     print("Exit...")
#     client.loop_stop()
#     client.disconnect()
