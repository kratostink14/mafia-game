import socket
import threading

from prompt_toolkit import PromptSession
from prompt_toolkit.patch_stdout import patch_stdout

from protocol import receive_message, send_message


HOST = "127.0.0.1"
PORT = 12345


def receive_messages(reader):
    try:
        while True:
            message = receive_message(reader)
            if message is None:
                break
            text = message.get("text")
            if isinstance(text, str):
                print(text)
    except (OSError, ValueError) as error:
        print(f"Ошибка чтения: {error}")
    finally:
        print("Соединение закрыто.")


def play():
    with socket.create_connection((HOST, PORT)) as client:
        with client.makefile("rb") as reader:
            request = receive_message(reader)
            if request is None or request.get("type") != "username_request":
                raise ValueError("Сервер не запросил имя игрока.")
            username = ""
            while not username:
                entered = input(request["text"]).strip()
                if 1 <= len(entered) <= 32 and entered.isprintable():
                    username = entered
                else:
                    print("Введи имя от 1 до 32 печатных символов.")
            send_message(client, {"type": "username", "text": username})

            session = PromptSession(erase_when_done=True)
            receiver = threading.Thread(target=receive_messages, args=(reader,))
            with patch_stdout():
                receiver.start()
                try:
                    while receiver.is_alive():
                        text = session.prompt("> ").strip()
                        if text == "/quit" or not receiver.is_alive():
                            break
                        if len(text) > 500:
                            print("Максимум 500 символов.")
                        elif text:
                            send_message(client, {"type": "chat", "text": text})
                finally:
                    try:
                        client.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    receiver.join()


if __name__ == "__main__":
    try:
        play()
    except (EOFError, KeyboardInterrupt):
        pass
    except (OSError, ValueError) as error:
        print(f"Ошибка: {error}")
