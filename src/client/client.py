# This imports from the python library
import socket, threading
from prompt_toolkit import PromptSession
from prompt_toolkit.patch_stdout import patch_stdout
# This is from our file protocol.py, which contains the send_message and receive_message functions.
from src.protocol import send_message, receive_message


client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

client.connect(("127.0.0.1", 12345))
# client.connect(("192.168.19.225", 12345))
print("CONNECTED")

reader = client.makefile("rb")

username_message = receive_message(reader)

if (
    not isinstance(username_message, dict)
    or username_message.get("type") != "username_request"
):
    print("Failed to receive username request from server.")
    reader.close()
    client.close()
    raise SystemExit("Invalid registration request or connection closed")


username = ""

while not username:
    username = input(username_message["text"]).strip()

send_message(client, {
    "type": "username",
    "text": username,
})

def receive_messages():
    try:
        while True:
            message = receive_message(reader)

            if message is None:
                print("Server disconnected.")
                break

            print(message["text"])

    except (OSError, UnicodeError, ValueError) as error:
        print(f"Error receiving message: {error}")
        

thread = threading.Thread(target=receive_messages)

session = PromptSession(erase_when_done=True)

try:
    with patch_stdout():
        thread.start()

        while True:
            message = session.prompt("Your message: ")

            if not message:
                continue

            if message == "/quit":
                break

            send_message(client, {
                "type": "chat",
                "text": message,
            })
except Exception as error:
    print(f"Error sending message: {error}")
finally:
    try:
        client.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass

    thread.join()
    reader.close()
    client.close()

    print("Connection closed.")

