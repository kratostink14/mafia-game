# Игровой цикл: ночь -> утро (объявление убитого) -> день (чат + голосование)
# -> исключение -> снова ночь. После каждой смерти проверяем победу.
#
# run_game() запускается в отдельном потоке из start_game() (server.py).
from src.roles.roles import TEAM_MAFIA, TEAM_TOWN
from src.server import state
from src.server.state import clients, clients_lock
from src.server import night as night_module
from src.server import day as day_module
from src.server.messaging import send_to, broadcast

# Показывать ли роль игрока, когда он умирает. Если False — роли
# раскрываются только в конце игры.
REVEAL_ROLE_ON_DEATH = False

WINNER_NOBODY = "nobody"


def alive_ids():
    with clients_lock:
        return [
            pid for pid, p in clients.items()
            if p["alive"] and p["role"] is not None
        ]


def check_winner():
    """TEAM_MAFIA, TEAM_TOWN, WINNER_NOBODY или None (игра продолжается)."""
    with clients_lock:
        mafia = town = 0
        for p in clients.values():
            if not p["alive"] or p["role"] is None:
                continue
            if p["role"].team == TEAM_MAFIA:
                mafia += 1
            else:
                town += 1

    if mafia == 0 and town == 0:
        return WINNER_NOBODY  # все разошлись
    if mafia == 0:
        return TEAM_TOWN
    if mafia >= town:
        return TEAM_MAFIA  # мафия не меньше мирных — мирные уже не перевесят
    return None


def death_text(player_id, reason):
    """reason: 'was killed tonight' / 'was kicked by the town'."""
    with clients_lock:
        player = clients.get(player_id)
        if player is None:
            return None
        text = f"Player {player_id} ({player['username']}) {reason}."
        if REVEAL_ROLE_ON_DEATH:
            text += f" Their role was: {player['role'].name}."
    return text


def kick(player_id, reason):
    """Объявляет смерть игрока. alive=False уже выставлен ночью/голосованием.
    Игрок остаётся на сервере и видит чат, но не может говорить и голосовать."""
    text = death_text(player_id, reason)
    if text is None:
        return
    broadcast(text)
    send_to(player_id, "You are out of the game. You can watch, but you can't talk or vote.")


def finish_game(winner):
    with clients_lock:
        roles_lines = [
            f"  {pid} ({p['username']}): {p['role'].name}"
            + ("" if p["alive"] else " (dead)")
            for pid, p in clients.items()
            if p["role"] is not None
        ]

    if winner == TEAM_MAFIA:
        title = "The MAFIA wins!"
    elif winner == TEAM_TOWN:
        title = "The TOWN wins! All the mafia are gone."
    else:
        title = "Game over. Nobody is left."

    broadcast(f"=== {title} ===\nRoles:\n" + "\n".join(roles_lines))

    # Сброс к лобби: можно играть ещё раз.
    with clients_lock:
        for p in clients.values():
            p["role"] = None
            p["alive"] = True
            p["immune"] = False
        state.game_started = False
        state.phase = state.PHASE_LOBBY
        state.day_number = 0

    broadcast("Back in the lobby. The host can type /start to play again.")


def run_game():
    night_module.reset_night_state()
    state.day_number = 0
    winner = None

    while winner is None:
        state.day_number += 1

        # ---------- Ночь ----------
        state.phase = state.PHASE_NIGHT
        broadcast(f"=== Night {state.day_number} ===\nThe town falls asleep...")
        killed = night_module.night()

        # ---------- Утро: итоги ночи и кик ----------
        state.phase = state.PHASE_DAY
        broadcast("The town wakes up.")
        if killed is not None:
            kick(killed, "was killed tonight")
        else:
            broadcast("Nobody died tonight.")

        winner = check_winner()
        if winner is not None:
            break

        # ---------- День: обсуждение и голосование ----------
        day_module.discussion(alive_ids(), state.day_number)

        winner = check_winner()  # кто-то мог отключиться во время обсуждения
        if winner is not None:
            break

        kicked = day_module.voting(alive_ids())
        if kicked is not None:
            kick(kicked, "was kicked by the town")

        winner = check_winner()

    finish_game(winner)
