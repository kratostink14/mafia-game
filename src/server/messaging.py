# Отправка сообщений игрокам. Используется ночью, днём и игровым циклом.
#
# Правило: эти функции берут clients_lock сами, поэтому НЕ вызывайте их,
# держа clients_lock, night_lock или day_lock (иначе можно получить deadlock).
from src.protocol import send_message
from src.server.state import clients, clients_lock


def send_to(player_id, text, msg_type="system"):
    with clients_lock:
        player = clients.get(player_id)
        if player is None:
            return
        conn, send_lock = player["conn"], player["send_lock"]
    try:
        with send_lock:
            send_message(conn, {"type": msg_type, "text": text})
    except OSError as e:
        print(f"Cannot send to player {player_id}: {e}")


def broadcast(text, msg_type="system", exclude=None):
    """Сообщение всем игрокам, которые ввели имя."""
    with clients_lock:
        recipients = [
            (pid, p["conn"], p["send_lock"])
            for pid, p in clients.items()
            if p["username"] is not None and pid != exclude
        ]
    for pid, conn, send_lock in recipients:
        try:
            with send_lock:
                send_message(conn, {"type": msg_type, "text": text})
        except OSError as e:
            print(f"Cannot send to player {pid}: {e}")


def player_name(player_id):
    """'3 (Bob)' — для сообщений. Вызывать БЕЗ clients_lock."""
    with clients_lock:
        player = clients.get(player_id)
        username = player["username"] if player else "left the game"
    return f"{player_id} ({username})"


def alive_players_text():
    """Список живых игроков вида '1: Alice, 3: Bob'."""
    with clients_lock:
        return ", ".join(
            f"{pid}: {p['username']}"
            for pid, p in clients.items()
            if p["alive"] and p["role"] is not None
        )
