import json


def handle(topic, payload, context):

    print("=" * 60)
    print("TEST HANDLER")
    print("Topic :", topic)

    try:
        data = json.loads(payload)
        print("Payload :", json.dumps(data, indent=2, ensure_ascii=False))
    except Exception:
        print("Payload :", payload)

    print("=" * 60)