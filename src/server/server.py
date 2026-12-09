import argparse
import math
import socket
import threading
from itertools import count
from queue import Empty, Full, Queue
from time import monotonic

from src.protocol import receive_message, send_message
from src.server.game import Game


def disconnect(conn):
    try:
        conn.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def write_messages(conn, outgoing):
    try:
        while True:
            message = outgoing.get()
            if message is None:
                return
            send_message(conn, message)
    except (OSError, ValueError):
        disconnect(conn)


def read_player(player_id, conn, events):
    outgoing = Queue(maxsize=128)
    writer = None
    try:
        with conn.makefile("rb") as reader:
            send_message(conn, {"type": "username_request", "text": "Имя игрока: "})
            request = receive_message(reader)
            if request is None:
                return
            username = request.get("text")
            if request.get("type") != "username" or not isinstance(username, str):
                raise ValueError("Expected username")
            username = username.strip()
            if not 1 <= len(username) <= 32 or not username.isprintable():
                send_message(conn, {"type": "system", "text": "Имя должно содержать от 1 до 32 печатных символов."})
                return

            writer = threading.Thread(target=write_messages, args=(conn, outgoing), daemon=True)
            writer.start()
            events.put(("join", player_id, (username, conn, outgoing)))
            while True:
                message = receive_message(reader)
                if message is None:
                    break
                text = message.get("text")
                if message.get("type") != "chat" or not isinstance(text, str):
                    raise ValueError("Expected chat text")
                # Разрешаем обычный текст и пробелы. Управляющие символы
                # терминала не должны попадать в сообщения игроков.
                text = text.strip()
                if text and text.isprintable():
                    events.put(("text", player_id, text[:500]))
    except (OSError, ValueError) as error:
        print(f"Player #{player_id}: {error}")
    finally:
        events.put(("leave", player_id, None))
        disconnect(conn)
        if writer is not None:
            try:
                outgoing.put_nowait(None)
            except Full:
                pass  # Запись в отключённый сокет завершит поток.
        conn.close()


def accept_players(server, events):
    for player_id in count(1):
        try:
            conn, _ = server.accept()
        except OSError:
            return
        threading.Thread(
            target=read_player, args=(player_id, conn, events), daemon=True
        ).start()


def run_server(host, port, time_scale):
    events = Queue()
    connections = {}

    def send(player_id, text, kind="system"):
        conn, outgoing = connections[player_id]
        try:
            outgoing.put_nowait({"type": kind, "text": text})
        except Full:
            disconnect(conn)

    game = Game(send, time_scale)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((host, port))
        server.listen()
        print(f"Mafia server listening on {host}:{server.getsockname()[1]}", flush=True)
        threading.Thread(target=accept_players, args=(server, events), daemon=True).start()
        try:
            while True:
                game.expire()
                timeout = None
                if game.deadline is not None:
                    timeout = max(0, game.deadline - monotonic())
                try:
                    event, player_id, data = events.get(timeout=timeout)
                except Empty:
                    continue
                game.expire()
                if event == "join":
                    username, conn, outgoing = data
                    connections[player_id] = (conn, outgoing)
                    game.join(player_id, username)
                elif event == "leave":
                    connections.pop(player_id, None)
                    game.leave(player_id)
                else:
                    game.handle(player_id, data)
        except KeyboardInterrupt:
            print("\nServer stopped.")
        finally:
            for conn, _ in connections.values():
                disconnect(conn)


def main():
    parser = argparse.ArgumentParser(description="Mafia TCP server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=12345)
    parser.add_argument("--time-scale", type=float, default=1)
    args = parser.parse_args()
    if not math.isfinite(args.time_scale) or not 0 < args.time_scale <= 10:
        parser.error("--time-scale must be greater than 0 and at most 10")
    run_server(args.host, args.port, args.time_scale)


if __name__ == "__main__":
    main()
