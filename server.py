import socket
import threading
import time

from game import Game
from protocol import receive_message, send_message

HOST = "127.0.0.1"
PORT = 12345

connections = {}
game_lock = threading.Lock()


def send_to(player_id, text, kind="system"):
    # Игровые функции вызываются под game_lock, поэтому отправки идут по очереди.
    conn = connections[player_id]
    try:
        send_message(conn, {"type": kind, "text": text})
    except OSError:
        # Если игрок отключился, его обработчик сам уберёт его из игры.
        pass


game = Game(send_to)


def handle_player(player_id, conn):
    try:
        with conn.makefile("rb") as reader:
            send_message(conn, {"type": "username_request", "text": "Имя игрока: "})
            message = receive_message(reader)
            if message is None:
                return

            username = message.get("text")
            if message.get("type") != "username" or not isinstance(username, str):
                return
            username = username.strip()
            if not 1 <= len(username) <= 32 or not username.isprintable():
                send_message(conn, {"text": "Имя должно содержать от 1 до 32 печатных символов."})
                return

            with game_lock:
                connections[player_id] = conn
                game.join(player_id, username)

            while True:
                message = receive_message(reader)
                if message is None:
                    break
                text = message.get("text")
                if message.get("type") != "chat" or not isinstance(text, str):
                    continue
                text = text.strip()
                if text and text.isprintable() and len(text) <= 500:
                    with game_lock:
                        game.expire()
                        game.handle(player_id, text)

    except (OSError, ValueError) as error:
        print(f"Игрок #{player_id}: {error}")
    finally:
        with game_lock:
            connections.pop(player_id, None)
            game.leave(player_id)
        conn.close()


def check_timer():
    while True:
        time.sleep(0.1)
        with game_lock:
            game.expire()


def main():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((HOST, PORT))
        server.listen()
        print(f"Мафия запущена на {HOST}:{server.getsockname()[1]}", flush=True)

        threading.Thread(target=check_timer, daemon=True).start()
        player_id = 0
        while True:
            conn, _ = server.accept()
            player_id += 1
            threading.Thread(
                target=handle_player, args=(player_id, conn), daemon=True
            ).start()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
