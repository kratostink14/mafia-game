# This imports from the python library
import socket
import threading
# This is from our file protocol.py, which contains the send_message and receive_message functions.
from src.protocol import send_message, receive_message
from src.roles.roles import assign_roles, TEAM_MAFIA


clients = {}
clients_lock = threading.Lock()

host_id = None
game_started = False
MIN_PLAYERS = 5

next_player_id = 0


def chatting():
    pass


def voting():
    pass


def ask_username_and_get_it(conn, reader):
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
            "actions": {
                "chatting": chatting,
                "voting": voting,
            },
        }


def get_role():
    pass


def handle_player(player_id, conn):
    global host_id 
    global game_started

    try:
        with conn.makefile("rb") as reader:
            username = ask_username_and_get_it(conn, reader)

            if username is None:
                return

            # Сохраняем имя под lock.
            with clients_lock:
                clients[player_id]["username"] = username

                if host_id is None:
                    host_id = player_id

                is_host = player_id == host_id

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
                host_name = clients[host_id]["username"]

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
                    print(f"Cannot send to player {recipient_id}: {error}")

            while True:
                message = receive_message(reader)

                if message is None:
                    break

                if not isinstance(message, dict):
                    raise ValueError("Expected a JSON object")

                if message.get("type") != "chat":
                    raise ValueError("Expected chat message")

                text = message.get("text")

                if not isinstance(text, str):
                    raise ValueError("Expected text to be a string")                    

                if not text.strip():
                    continue  # Ignore empty messages

                # /start logic ULUGBEK
                if text.strip() == "/start":
                    error_text = None
                    role_targets = {}

                    with clients_lock:
                        active = []
                        for pid, player in clients.items():
                            if player["username"] is not None:
                                active.append(pid)

                        if player_id != host_id:
                            error_text = "Not host"
                        elif game_started:
                            error_text = "Game has already started yet"
                        elif len(active) < MIN_PLAYERS:
                            error_text = "Not enough players to start"
                        else:
                            game_started = True 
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
                        continue
                    for pid, target in role_targets.items():
                        role = target["role"]
                        role_text = f"Your role: {role.name}. {role.description}"
                        if role.team == TEAM_MAFIA:
                            teammates = []
                            for other_pid, other in role_targets.items():
                                if other_pid != pid and other["role"].team == TEAM_MAFIA:
                                    teammates.append(other["username"])
                            if teammates:
                                role_text += f"Your mafia teammate: {', '.join(teammates)}."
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
                    continue
        
                        
                with clients_lock:
                    recipients = [
                        (
                            recipient_id,
                            player["conn"],
                            player["send_lock"],
                        )
                        for recipient_id, player in clients.items()
                        if player["username"] is not None
                    ]

                for recipient_id, recipient_conn, send_lock in recipients:
                    if recipient_id == player_id:
                        reply = f"You said: {text}"
                    else:
                        reply = (
                            f"Player {player_id} ({username}) says: {text}"
                        )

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

                
                print(f"Received from player {player_id}: {message}")

                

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

            if player_id == host_id:
                host_id = min(available_players_ids) if available_players_ids else None

            player_count = len(available_players_ids)

            players_in_the_lobby = [
                (clients[current_id]["conn"], clients[current_id]["send_lock"])
                for current_id in available_players_ids
            ]

            host_name = (
                clients[host_id]["username"]
                if host_id is not None
                else None
            )

        conn.close()
        print(f"Connection with player {player_id} closed.")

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
    global next_player_id

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_socket.bind(("127.0.0.1", 12345))
    server_socket.listen()

    print("Server is listening on port 12345...")

    while True:
        conn, addr = server_socket.accept()

        print(conn, addr)

        next_player_id += 1
        player_id = next_player_id

        create_new_client(player_id, conn, addr)

        print(f"New client connected: {addr}, ID: {player_id}")

        thread = threading.Thread(
            target=handle_player,
            args=(player_id, conn),
        )
        thread.start()


if __name__ == "__main__":
    main()