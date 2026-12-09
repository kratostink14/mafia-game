import json


MAX_MESSAGE_BYTES = 64 * 1024


def send_message(conn, message):
    text = json.dumps(message, ensure_ascii=False)
    conn.sendall((text + "\n").encode("utf-8"))


def receive_message(reader):
    data = reader.readline(MAX_MESSAGE_BYTES + 1)
    if not data:
        return None
    if len(data) > MAX_MESSAGE_BYTES or not data.endswith(b"\n"):
        raise ValueError("Incomplete or oversized message")
    message = json.loads(data.decode("utf-8"))
    if not isinstance(message, dict):
        raise ValueError("Expected a JSON object")
    return message
