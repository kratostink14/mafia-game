import json


def send_message(conn, message):
    text = json.dumps(message, ensure_ascii=False)
    data = (text + "\n").encode("utf-8")
    conn.sendall(data)


def receive_message(reader):
    data = reader.readline()

    if not data:
        return None

    return json.loads(data.decode("utf-8"))
