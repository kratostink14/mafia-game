import argparse
import socket
import threading

from prompt_toolkit import PromptSession
from prompt_toolkit.patch_stdout import patch_stdout

from src.protocol import receive_message, send_message


def receive_messages(reader, stopped):
    try:
        while True:
            message = receive_message(reader)
            if message is None:
                break
            text = message.get("text")
            if isinstance(text, str):
                print(text)
    except (OSError, ValueError) as error:
        if not stopped.is_set():
            print(f"Ошибка чтения: {error}")
    finally:
        if not stopped.is_set():
            stopped.set()
            print("Соединение закрыто. Нажми Enter для выхода.")


def play(host, port):
    with socket.create_connection((host, port)) as client:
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

            stopped = threading.Event()
            session = PromptSession(erase_when_done=True)
            receiver = threading.Thread(target=receive_messages, args=(reader, stopped))
            with patch_stdout():
                receiver.start()
                try:
                    while not stopped.is_set():
                        text = session.prompt("> ").strip()
                        if text == "/quit" or stopped.is_set():
                            break
                        if len(text) > 500:
                            print("Максимум 500 символов.")
                        elif text:
                            send_message(client, {"type": "chat", "text": text})
                finally:
                    stopped.set()
                    try:
                        client.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    receiver.join()


def main():
    parser = argparse.ArgumentParser(description="Mafia terminal client")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=12345)
    args = parser.parse_args()
    try:
        play(args.host, args.port)
    except (EOFError, KeyboardInterrupt):
        pass
    except (OSError, ValueError) as error:
        print(f"Ошибка: {error}")


if __name__ == "__main__":
    main()
