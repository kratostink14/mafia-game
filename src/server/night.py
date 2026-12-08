# Логика ночи: очередь ролей, ночные команды и их последствия.
#
# Как это работает:
#   night() идёт по ролям (доктор -> шериф -> мафия). Для каждой роли
#   ask_role() отправляет запрос и ждёт threading.Event.
#   Ответы читает НЕ night(), а поток handle_player игрока: он вызывает
#   handle_night_command(), которая записывает голос и будит night().
import threading
from collections import Counter

from src.protocol import send_message
from src.server.state import clients, clients_lock

NIGHT_TURN_TIMEOUT = 60  # секунд на ход одной роли

NIGHT_COMMANDS = {
    "/heal": "doctor",
    "/check": "sheriff",
    "/kill": "mafia",
}

night_lock = threading.Lock()
# None, если сейчас не ночной ход. Иначе:
# {"role": "mafia", "event": Event, "voters": {pid, ...}, "votes": {pid: target}}
current_turn = None

doctor_heal_counter = 0


# ---------- последствия действий (вызывать под clients_lock) ----------

def healing(player_id):
    global doctor_heal_counter
    if clients[player_id]["role"].name == "doctor":
        if doctor_heal_counter == 0:
            clients[player_id]["immune"] = True
            doctor_heal_counter += 1
            return None
        else:
            doctor_heal_counter -= 1
            return "Doctor can't be healed twice"
    clients[player_id]["immune"] = True
    return None


def killing(player_id):
    if clients[player_id]["immune"]:
        clients[player_id]["immune"] = False
    else:
        clients[player_id]["alive"] = False


def checking(player_id):
    if clients[player_id]["role"].name == "mafia":
        return "mafia"
    else:
        return "civilian"


# ---------- очередь ходов ----------

def get_night_role():
    """Чья сейчас ночная очередь, или None, если ночного хода нет."""
    with night_lock:
        return current_turn["role"] if current_turn else None


def send_to(player_id, text):
    with clients_lock:
        player = clients.get(player_id)
        if player is None:
            return
        conn, send_lock = player["conn"], player["send_lock"]
    try:
        with send_lock:
            send_message(conn, {"type": "system", "text": text})
    except OSError as e:
        print(f"Cannot send to player {player_id}: {e}")


def ask_role(role_name, pids, prompt, timeout=NIGHT_TURN_TIMEOUT):
    """Просит игроков роли выбрать цель и ждёт, пока проголосуют все
    (или пройдёт timeout). Возвращает id цели или None."""
    global current_turn

    event = threading.Event()
    with night_lock:
        current_turn = {
            "role": role_name,
            "event": event,
            "voters": set(pids),
            "votes": {},
        }

    with clients_lock:
        players_list = ", ".join(
            f"{pid}: {p['username']}"
            for pid, p in clients.items()
            if p["alive"] and p["username"] is not None
        )

    for pid in pids:
        send_to(pid, f"{prompt} Players: {players_list}")

    event.wait(timeout=timeout)  # handle_night_command вызовет event.set()

    with night_lock:
        votes = current_turn["votes"]
        current_turn = None

    if not votes:
        return None
    # Больше всего голосов; при ничьей — тот, за кого проголосовали раньше.
    target, _ = Counter(votes.values()).most_common(1)[0]
    return target


def night():
    night_players = {
        "doctor": None,
        "sheriff": None,
        "mafia": [],
    }
    with clients_lock:
        for pid, player in clients.items():
            player["immune"] = False  # лечение действует только одну ночь
            if player["role"] is None or not player["alive"]:
                continue
            role_name = player["role"].name
            if role_name not in night_players:
                continue
            if isinstance(night_players[role_name], list):
                night_players[role_name].append(pid)
            else:
                night_players[role_name] = pid

    # 1. Доктор
    doctor = night_players["doctor"]
    if doctor is not None:
        target = ask_role("doctor", [doctor], 'Night. Write "/heal ID".')
        if target is not None:
            with clients_lock:
                error = healing(target) if target in clients else None
            if error:
                send_to(doctor, error)

    # 2. Шериф
    sheriff = night_players["sheriff"]
    if sheriff is not None:
        target = ask_role("sheriff", [sheriff], 'Night. Write "/check ID".')
        if target is not None:
            with clients_lock:
                result = checking(target) if target in clients else None
            if result is not None:
                send_to(sheriff, f"Player {target} is {result}")

    # 3. Мафия: обсуждают в своём чате, потом каждый голосует /kill
    mafia = night_players["mafia"]
    if mafia:
        target = ask_role(
            "mafia",
            mafia,
            'Night. Discuss in mafia chat, then each of you write "/kill ID".',
        )
        if target is not None:
            with clients_lock:
                if target in clients:
                    killing(target)


# ---------- обработка команд из handle_player ----------

def handle_night_command(player_id, text):
    """Вызывается из потока игрока. Возвращает ответ для этого игрока."""
    parts = text.split()
    command = parts[0]
    role_needed = NIGHT_COMMANDS.get(command)

    if len(parts) != 2 or not parts[1].isdigit():
        return f"Usage: {command} ID"
    target = int(parts[1])

    with clients_lock:
        role = clients[player_id]["role"]
        alive = clients[player_id]["alive"]
        target_ok = target in clients and clients[target]["alive"]

    if not target_ok:
        return "No such alive player"

    with night_lock:
        if (
            current_turn is None
            or current_turn["role"] != role_needed
            or role is None
            or role.name != role_needed
            or not alive
        ):
            return "It's not your turn"

        current_turn["votes"][player_id] = target  # можно переголосовать
        if set(current_turn["votes"]) >= current_turn["voters"]:
            current_turn["event"].set()  # проголосовали все — будим night()

    return "Accepted"
