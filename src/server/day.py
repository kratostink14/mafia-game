# Логика дня: обсуждение в общем чате и голосование за исключение.
#
# Как это работает (так же, как ночь):
#   run_stage() записывает текущий этап в current_stage и ждёт
#   threading.Event. Команды /ready и /vote читает поток handle_player
#   игрока и вызывает handle_day_command(), которая будит игровой цикл,
#   когда все живые игроки готовы / проголосовали.
#
#   1. Обсуждение: все живые пишут в общий чат. Закончится по таймеру
#      или когда все живые напишут /ready.
#   2. Голосование: каждый живой пишет "/vote ID" или "/vote skip".
#      Закончится по таймеру или когда проголосуют все.
#      Исключают игрока, у которого голосов строго больше, чем у любого
#      другого варианта (включая skip). Ничья — никого не исключают.
import threading
from collections import Counter

from src.server.state import clients, clients_lock
from src.server.messaging import send_to, broadcast, player_name, alive_players_text

DISCUSSION_TIMEOUT = 120  # секунд на обсуждение
VOTE_TIMEOUT = 60         # секунд на голосование

DAY_COMMANDS = ("/ready", "/vote")
SKIP = "skip"

STAGE_DISCUSSION = "discussion"
STAGE_VOTING = "voting"

day_lock = threading.Lock()
# None, если сейчас не день. Иначе:
# {"stage": "discussion"/"voting", "event": Event, "voters": {pid, ...},
#  "ready": {pid, ...}, "votes": {pid: target_id или SKIP}}
current_stage = None


def get_day_stage():
    with day_lock:
        return current_stage["stage"] if current_stage else None


def _everyone_done():
    """Вызывать под day_lock."""
    if current_stage["stage"] == STAGE_DISCUSSION:
        return current_stage["ready"] >= current_stage["voters"]
    return set(current_stage["votes"]) >= current_stage["voters"]


def run_stage(stage, voters, timeout):
    """Запускает этап дня и ждёт его окончания. Возвращает голоса."""
    global current_stage

    event = threading.Event()
    with day_lock:
        current_stage = {
            "stage": stage,
            "event": event,
            "voters": set(voters),
            "ready": set(),
            "votes": {},
        }

    event.wait(timeout=timeout)

    with day_lock:
        votes = current_stage["votes"]
        current_stage = None
    return votes


def discussion(alive_ids, day_number):
    broadcast(
        f"=== Day {day_number} ===\n"
        f"Discuss who is the mafia. You have {DISCUSSION_TIMEOUT} seconds.\n"
        f'Write "/ready" when you are ready to vote. '
        f"Voting starts when everyone alive is ready.\n"
        f"Alive players: {alive_players_text()}"
    )
    run_stage(STAGE_DISCUSSION, alive_ids, DISCUSSION_TIMEOUT)


def voting(alive_ids):
    """Проводит голосование. Возвращает id исключённого игрока или None."""
    broadcast(
        f"=== Voting ===\n"
        f'Write "/vote ID" to vote against a player, or "/vote skip". '
        f"You have {VOTE_TIMEOUT} seconds. You can change your vote.\n"
        f"Alive players: {alive_players_text()}"
    )
    votes = run_stage(STAGE_VOTING, alive_ids, VOTE_TIMEOUT)

    if not votes:
        broadcast("Nobody voted. Nobody is kicked.")
        return None

    tally = Counter(votes.values()).most_common()
    lines = []
    for target, count in tally:
        who = "skip" if target == SKIP else player_name(target)
        lines.append(f"  {who}: {count}")
    broadcast("Voting results:\n" + "\n".join(lines))

    top_target, top_count = tally[0]
    if len(tally) > 1 and tally[1][1] == top_count:
        broadcast("It's a tie. Nobody is kicked.")
        return None
    if top_target == SKIP:
        broadcast("The town decided to skip. Nobody is kicked.")
        return None

    with clients_lock:
        player = clients.get(top_target)
        if player is None or not player["alive"]:
            top_target = None  # успел отключиться
        else:
            player["alive"] = False

    return top_target


# ---------- обработка команд из handle_player ----------

def handle_day_command(player_id, text):
    """Вызывается из потока игрока. Возвращает ответ для этого игрока."""
    parts = text.split()
    command = parts[0]

    with clients_lock:
        me = clients[player_id]
        alive = me["alive"] and me["role"] is not None

    if not alive:
        return "Only alive players can do this"

    if command == "/ready":
        if len(parts) != 1:
            return "Usage: /ready"
        with day_lock:
            if current_stage is None or current_stage["stage"] != STAGE_DISCUSSION:
                return "You can use /ready only during the day discussion"
            current_stage["ready"].add(player_id)
            ready_count = len(current_stage["ready"])
            total = len(current_stage["voters"])
            if _everyone_done():
                current_stage["event"].set()
        broadcast(f"Player {player_name(player_id)} is ready to vote ({ready_count}/{total}).")
        return "Accepted"

    # /vote
    if len(parts) != 2:
        return "Usage: /vote ID  or  /vote skip"
    arg = parts[1].lower()
    if arg == SKIP:
        target = SKIP
    elif arg.isdigit():
        target = int(arg)
        with clients_lock:
            target_ok = target in clients and clients[target]["alive"] \
                and clients[target]["role"] is not None
        if not target_ok:
            return "No such alive player"
    else:
        return "Usage: /vote ID  or  /vote skip"

    with day_lock:
        if current_stage is None or current_stage["stage"] != STAGE_VOTING:
            return "Voting has not started yet"
        current_stage["votes"][player_id] = target  # можно переголосовать
        if _everyone_done():
            current_stage["event"].set()

    if target == SKIP:
        broadcast(f"Player {player_name(player_id)} votes to skip.")
    else:
        broadcast(f"Player {player_name(player_id)} votes against {player_name(target)}.")
    return "Accepted"


def player_left(player_id):
    """Игрок отключился: не ждём его голоса до конца таймера."""
    with day_lock:
        if current_stage is None or player_id not in current_stage["voters"]:
            return
        current_stage["voters"].discard(player_id)
        current_stage["ready"].discard(player_id)
        current_stage["votes"].pop(player_id, None)
        if _everyone_done():
            current_stage["event"].set()
