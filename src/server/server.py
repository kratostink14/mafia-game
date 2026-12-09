# This imports from the python library
import socket
import threading
# This is from our file protocol.py, which contains the send_message and receive_message functions.
from src.protocol import send_message, receive_message
from src.roles.roles import assign_roles, TEAM_MAFIA
from src.server import state
from src.server.state import clients, clients_lock, MIN_PLAYERS
from src.server.messaging import alive_players_text
from src.server import night as night_module
from src.server import day as day_module
from src.server.night import handle_night_command, NIGHT_COMMANDS
from src.server.day import handle_day_command, DAY_COMMANDS
from src.server.game import run_game

HELP_TEXT = (
    "Commands:\n"
    "  /start        - start the game (host only, in the lobby)\n"
    "  /heal ID      - doctor, at night\n"
    "  /check ID     - sheriff, at night\n"
    "  /kill ID      - mafia, at night (mafia can chat with each other all night)\n"
    "  /ready        - day: you are ready to vote\n"
    "  /vote ID      - day: vote to kick a player (/vote skip to skip)\n"
    "  /players      - list alive players\n"
    "  /quit         - leave"
)


def create_new_client(player_id, conn, addr):
    # Добавляем игрока под общим lock.
    with clients_lock:
        clients[player_id] = {
            "conn": conn,
            "addr": addr,
            "send_lock": threading.Lock(),
            "username": None,
            "role": None,
            "alive": True,
            "immune": False,
        }

def recieve_chat_text(reader) -> str:
    message = receive_message(reader)

    if message is None:
        return None

    if not isinstance(message, dict):
        raise ValueError("Expected a JSON object")

    if message.get("type") != "chat":
        raise ValueError("Expected chat message")

    text = message.get("text")

    if not isinstance(text, str):
        raise ValueError("Expected text to be a string")

    return text.strip() # Ignore empty messages

def chatting(player_id: int, username: str, text: str, for_mafia: bool):
    with clients_lock:
        recipients = [
            (
                recipient_id,
                player["conn"],
                player["send_lock"],
                player["role"]
            )
            for recipient_id, player in clients.items()
            if player["username"] is not None
        ]

    for recipient_id, recipient_conn, send_lock, role in recipients:
        if recipient_id == player_id:
            reply = f"You said: {text}"
        elif for_mafia:
            if role is None or role.team != TEAM_MAFIA:
                continue                      # не мафии мафиозный чат не отправляем
            reply = f"[MAFIA] {player_id} ({username}): {text}"
        else:
            reply = f"Player {player_id} ({username}) says: {text}"


        try:
            with send_lock:
                send_message(recipient_conn, {
                    "type": "chat",
                    "text": reply,
                })
        except OSError as error:
            print(
                f"Cannot send to player {recipient_id}: {error}"
            )


def start_game(player_id, player_conn, player_send_lock):
    error_text = None
    role_targets = {}

    with clients_lock:
        active = []
        for pid, player in clients.items():
            if player["username"] is not None:
                active.append(pid)

        if player_id != state.host_id:
            error_text = "Not host"
        elif state.game_started:
            error_text = "Game has already started yet"
        elif len(active) < MIN_PLAYERS:
            error_text = "Not enough players to start"
        else:
            state.game_started = True
            roles = assign_roles(active)

            for pid, role in roles.items():
                clients[pid]["role"] = role

            for pid in active:
                role_targets[pid] = {
                    "conn": clients[pid]["conn"],
                    "send_lock": clients[pid]["send_lock"],
                    "username": clients[pid]["username"],
                    "role": roles[pid]
                }
    if error_text is not None:
        with player_send_lock:
            send_message(player_conn, {
                "type": "system",
                "text": error_text,
            })
        return
    for pid, target in role_targets.items():
        role = target["role"]
        role_text = f"Your role: {role.name}. {role.description}"
        if role.team == TEAM_MAFIA:
            teammates = []
            for other_pid, other in role_targets.items():
                if other_pid != pid and other["role"].team == TEAM_MAFIA:
                    teammates.append(other["username"])
            if teammates:
                role_text += f" Your mafia teammate: {', '.join(teammates)}."
        try:
            with target["send_lock"]:
                send_message(target["conn"], {
                    "type": "role",
                    "text": role_text,
                    "role": role.name,
                    "team": role.team,
                })
        except OSError as e:
            print(f"Cannot send role {pid}: {e}")
    for pid, target in role_targets.items():
        try:
            with target["send_lock"]:
                send_message(target["conn"], {
                    "type": "system",
                    "text": "Roles have been assigned. Game begins"
                })
        except OSError as e:
            print(f"Can't send announcement to player {pid}: {e}")

    # Игровой цикл в отдельном потоке: иначе поток хоста застрянет в ожидании
    # и не сможет читать его собственные команды.
    threading.Thread(target=run_game, daemon=True).start()




def ask_username_and_get_it(conn, reader) -> str:
    send_message(conn, {"type": "username_request", "text": "Please enter your username: "})
    message = receive_message(reader)

    if message is None:
        return None

    if not isinstance(message, dict):
        raise ValueError("Invalid message format: expected a dictionary.")

    if message.get("type") != "username":
        raise ValueError("Invalid message type: expected 'username'.")

    username = message.get("text")

    if not isinstance(username, str) or not username.strip():
        raise ValueError("Username must be a non-empty string")

    return username.strip()


def handle_player(player_id, conn):
    try:
        with conn.makefile("rb") as reader:
            username = ask_username_and_get_it(conn, reader)

            if username is None:
                return

            # Во время игры новых игроков не пускаем: у них не будет роли.
            with clients_lock:
                game_in_progress = state.game_started
            if game_in_progress:
                send_message(conn, {
                    "type": "system",
                    "text": "The game is already in progress. Try again later.",
                })
                return

            # Сохраняем имя под lock.
            with clients_lock:
                if state.game_started:  # /start успел пройти между проверками
                    raise ValueError("Game started while player was joining")
                clients[player_id]["username"] = username

                if state.host_id is None:
                    state.host_id = player_id

                is_host = player_id == state.host_id

                player_count = 0

                for player in clients.values():
                    if player["username"] is not None:
                        player_count += 1

                recipients = [
                    (
                        player["conn"],
                        player["send_lock"],
                    )
                    for player in clients.values()
                    if player["username"] is not None
                ]

                player_conn = clients[player_id]["conn"]
                player_send_lock = clients[player_id]["send_lock"]
                host_name = clients[state.host_id]["username"]

            text = (
                f"Welcome, {username}! Your ID: {player_id}. "
                f"Players: {player_count}. Minimum: {MIN_PLAYERS}."
            )

            if is_host:
                text += " You are the host."

            with player_send_lock:
                send_message(player_conn, {
                    "type": "system",
                    "text": text,
                })

            if player_count < MIN_PLAYERS:
                permission_text = f"Player {player_id} ({username}) has joined the game.\n Total players: {player_count}. Minimum: {MIN_PLAYERS}.\nWaiting for more players to join..."
            else:
                permission_text = f"Player {player_id} ({username}) has joined the game.\n Total players: {player_count}. Minimum: {MIN_PLAYERS}.\nYou can start the game, host need to type /start to begin."

            permission_text += f"\nCurrent host: {host_name}"

            for recipient_conn, send_lock in recipients:
                try:
                    if recipient_conn == player_conn:
                        continue  # Skip sending to the player who just joined

                    with send_lock:
                        send_message(recipient_conn, {
                            "type": "system",
                            "text": permission_text,
                        })
                except OSError as error:
                    print(f"Cannot send to player {player_conn}: {error}")

            while True:
                text = recieve_chat_text(reader=reader)

                if text is None:
                    break
                if not text:
                    continue

                print(f"Received from player {player_id}: {text}")

                # /start logic ULUGBEK
                if text == "/start":
                    start_game(player_id=player_id,
                        player_conn=player_conn,
                        player_send_lock=player_send_lock
                    )
                    continue

                command = text.split()[0]
                reply = None

                if command == "/help":
                    reply = HELP_TEXT
                elif command == "/players":
                    reply = f"Alive players: {alive_players_text() or 'game not started'}"
                elif command in NIGHT_COMMANDS:   # /heal, /check, /kill
                    reply = handle_night_command(player_id, text)
                elif command in DAY_COMMANDS:     # /ready, /vote
                    reply = handle_day_command(player_id, text)
                elif command.startswith("/"):
                    reply = "Unknown command. Type /help"

                if reply is not None:
                    with player_send_lock:
                        send_message(player_conn, {"type": "system", "text": reply})
                    continue

                # Обычное сообщение: в какой чат его отправить
                with clients_lock:
                    my_role = clients[player_id]["role"]
                    alive = clients[player_id]["alive"]
                    phase = state.phase

                in_game = my_role is not None and alive
                is_mafia = in_game and my_role.team == TEAM_MAFIA

                if phase == state.PHASE_LOBBY:
                    chatting(player_id, username, text, for_mafia=False)  # лобби
                elif not in_game:
                    reply = "You are out of the game. You can't talk."
                elif phase == state.PHASE_NIGHT and is_mafia:
                    chatting(player_id, username, text, for_mafia=True)   # чат мафии
                elif phase == state.PHASE_NIGHT:
                    reply = "It's night. You can't talk now."
                else:
                    chatting(player_id, username, text, for_mafia=False)  # общий чат днём

                if reply is not None:
                    with player_send_lock:
                        send_message(player_conn, {"type": "system", "text": reply})

    except (OSError, UnicodeError, ValueError) as error:
        print(f"Error handling player {player_id}: {error}")

    finally:
        # Удаляем игрока под тем же lock.
        with clients_lock:

            removed_player = clients.pop(player_id, None)

            available_players_ids = [
                current_id
                for current_id, player in clients.items()
                if player["username"] is not None
            ]

            if player_id == state.host_id:
                state.host_id = min(available_players_ids) if available_players_ids else None

            player_count = len(available_players_ids)

            players_in_the_lobby = [
                (clients[current_id]["conn"], clients[current_id]["send_lock"])
                for current_id in available_players_ids
            ]

            host_name = (
                clients[state.host_id]["username"]
                if state.host_id is not None
                else None
            )

        conn.close()
        print(f"Connection with player {player_id} closed.")

        # Если шла игра — не ждём голоса ушедшего игрока.
        night_module.player_left(player_id)
        day_module.player_left(player_id)

        if removed_player is not None and removed_player["username"] is not None:
            notification_text = f"{removed_player['username']} left.\n Total players: {player_count}. Minimum: {MIN_PLAYERS}."

            if host_name is not None:
                notification_text += f"\nCurrent host: {host_name}."

            for recipient_conn, send_lock in players_in_the_lobby:
                try:
                    with send_lock:
                        send_message(recipient_conn, {
                            "type": "system",
                            "text": notification_text,
                        })
                except OSError as error:
                    print(f"Cannot send to player: {error}")



def main():
    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind(("127.0.0.1", 12345))
    server_socket.listen()

    print("Server is listening on port 12345...")

    while True:
        conn, addr = server_socket.accept()

        print(conn, addr)

        state.next_player_id += 1
        player_id = state.next_player_id

        create_new_client(player_id, conn, addr)

        print(f"New client connected: {addr}, ID: {player_id}")

        thread = threading.Thread(
            target=handle_player,
            args=(player_id, conn),
        )
        thread.start()


if __name__ == "__main__":
    main()
