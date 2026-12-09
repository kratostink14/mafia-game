# Логика ночи: очередь ролей, ночные команды и их последствия.
#
# Как это работает:
#   night() идёт по ролям (доктор -> шериф -> мафия). Для каждой роли
#   ask_role() отправляет запрос и ждёт threading.Event.
#   Ответы читает НЕ night(), а поток handle_player игрока: он вызывает
#   handle_night_command(), которая записывает голос и будит night().
#   night() возвращает id убитого игрока (или None) — дальше этим
#   занимается игровой цикл в game.py.
import threading
from collections import Counter

from src.server.state import clients, clients_lock
from src.server.messaging import send_to, broadcast, alive_players_text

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

# Сколько раз доктор уже лечил себя за игру (можно только один раз)
doctor_self_heals = 0


def reset_night_state():
    """Вызывается в начале каждой новой игры."""
    global doctor_self_heals, current_turn
    doctor_self_heals = 0
    with night_lock:
        current_turn = None


# ---------- последствия действий (вызывать под clients_lock) ----------

def healing(player_id):
    global doctor_self_heals
    if clients[player_id]["role"].name == "doctor":
        if doctor_self_heals >= 1:
            return "Doctor can heal himself only once per game"
        doctor_self_heals += 1
    clients[player_id]["immune"] = True
    return None


def killing(player_id):
    """Возвращает True, если игрок умер (его не вылечили)."""
    if clients[player_id]["immune"]:
        clients[player_id]["immune"] = False
        return False
    clients[player_id]["alive"] = False
    return True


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


def ask_role(role_name, pids, prompt, timeout=None):
    """Просит игроков роли выбрать цель и ждёт, пока проголосуют все
    (или пройдёт timeout). Возвращает id цели или None."""
    global current_turn
    if timeout is None:
        timeout = NIGHT_TURN_TIMEOUT

    event = threading.Event()
    with night_lock:
        current_turn = {
            "role": role_name,
            "event": event,
            "voters": set(pids),
            "votes": {},
        }

    players_list = alive_players_text()
    for pid in pids:
        send_to(pid, f"{prompt} You have {timeout} seconds. Players: {players_list}")

    event.wait(timeout=timeout)  # handle_night_command вызовет event.set()

    with night_lock:
        votes = current_turn["votes"]
        current_turn = None

    if not votes:
        for pid in pids:
            send_to(pid, "Time is up. You did nothing this night.")
        return None
    # Больше всего голосов; при ничьей — тот, за кого проголосовали раньше.
    target, _ = Counter(votes.values()).most_common(1)[0]
    return target


def night():
    """Проводит одну ночь. Возвращает id убитого или None."""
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
        broadcast("The doctor wakes up...")
        target = ask_role("doctor", [doctor], 'Night. Write "/heal ID".')
        if target is not None:
            with clients_lock:
                error = healing(target) if target in clients else None
            if error:
                send_to(doctor, error)

    # 2. Шериф
    sheriff = night_players["sheriff"]
    if sheriff is not None:
        broadcast("The sheriff wakes up...")
        target = ask_role("sheriff", [sheriff], 'Night. Write "/check ID".')
        if target is not None:
            with clients_lock:
                result = checking(target) if target in clients else None
            if result is not None:
                send_to(sheriff, f"Player {target} is {result}")

    # 3. Мафия: обсуждают в своём чате, потом каждый голосует /kill
    killed = None
    mafia = night_players["mafia"]
    if mafia:
        broadcast("The mafia wakes up...")
        target = ask_role(
            "mafia",
            mafia,
            'Night. Discuss in mafia chat, then each of you write "/kill ID".',
        )
        if target is not None:
            with clients_lock:
                if target in clients and killing(target):
                    killed = target

    return killed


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
        target_ok = target in clients and clients[target]["alive"] \
            and clients[target]["role"] is not None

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


def player_left(player_id):
    """Игрок отключился: не ждём его голоса до конца таймера."""
    with night_lock:
        if current_turn is None or player_id not in current_turn["voters"]:
            return
        current_turn["voters"].discard(player_id)
        current_turn["votes"].pop(player_id, None)
        if set(current_turn["votes"]) >= current_turn["voters"]:
            current_turn["event"].set()
