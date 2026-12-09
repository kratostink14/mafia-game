import random
from collections import Counter
from time import monotonic

from src.roles.roles import MIN_PLAYERS, TEAM_MAFIA, assign_roles


PHASE_SECONDS = {
    "doctor": 20,
    "mafia": 45,
    "sheriff": 20,
    "discussion": 60,
    "voting": 30,
}
NIGHT_COMMANDS = {"doctor": "/heal", "mafia": "/kill", "sheriff": "/check"}
HELP = (
    "/players — список игроков; /start — старт от ведущего; "
    "/heal ID — защита; /kill ID — цель мафии; /check ID — проверка; "
    "/vote ID — голос; /skip — пропуск; /quit — выход."
)


class Game:
    """Состояние игры меняет только поток, обрабатывающий очередь событий."""

    def __init__(self, send, time_scale=1):
        self.send = send
        self.time_scale = time_scale
        self.players = {}
        self.roles = {}
        self.alive = set()
        self.host = None
        self.mafia_leader = None
        self.phase = "lobby"
        self.deadline = None
        self.round = 0
        self.protected = None
        self.mafia_target = None
        self.votes = {}

    def broadcast(self, text, recipients=None, kind="system"):
        for player_id in self.players if recipients is None else recipients:
            self.send(player_id, text, kind)

    def label(self, player_id):
        return f"#{player_id} {self.players[player_id]}"

    def status(self):
        if self.host is None:
            return "Лобби пусто."
        ready = ""
        if self.phase == "lobby" and len(self.players) >= MIN_PLAYERS:
            ready = " Ведущий может ввести /start."
        return (
            f"Подключено игроков: {len(self.players)}. Минимум: {MIN_PLAYERS}. "
            f"Ведущий — {self.label(self.host)}.{ready}"
        )

    def join(self, player_id, username):
        self.players[player_id] = username
        if self.host is None:
            self.host = player_id
        self.send(player_id, f"Привет, {self.label(player_id)}! {HELP}")
        if self.phase != "lobby":
            self.send(player_id, "Партия уже идёт. Ты зритель до следующей игры.")
        self.broadcast(f"{self.label(player_id)} вошёл. {self.status()}")

    def leave(self, player_id):
        if player_id not in self.players:
            return
        name = self.label(player_id)
        del self.players[player_id]
        was_alive = player_id in self.alive
        self.alive.discard(player_id)
        self.votes.pop(player_id, None)
        if self.host == player_id:
            self.host = min(self.players, default=None)
        if self.mafia_leader == player_id:
            self.mafia_leader = min(self.mafia_ids(), default=None)

        self.broadcast(f"{name} отключился. {self.status()}")
        if not was_alive or self.finish_if_won():
            return
        if self.phase in {"doctor", "sheriff"} and self.actor() is None:
            self.advance()
        elif self.phase == "mafia":
            self.prompt_night()
        elif self.phase == "voting" and self.alive.issubset(self.votes):
            self.advance()

    def mafia_ids(self):
        return {pid for pid in self.alive if self.roles[pid].team == TEAM_MAFIA}

    def start(self, player_id):
        if self.phase != "lobby":
            self.send(player_id, "Партия уже идёт.")
            return
        if player_id != self.host:
            self.send(player_id, "Начать игру может только ведущий.")
            return
        if len(self.players) < MIN_PLAYERS:
            self.send(player_id, f"Нужно минимум {MIN_PLAYERS} игроков.")
            return

        self.roles = assign_roles(self.players)
        self.alive = set(self.roles)
        mafia = sorted(self.mafia_ids())
        self.mafia_leader = random.choice(mafia)
        self.round = 1
        for pid, role in self.roles.items():
            text = f"Твоя роль — {role.name}. {role.description}."
            if role.team == TEAM_MAFIA:
                text += f" Состав мафии — {self.format_ids(mafia)}. "
                text += f"Лидер — {self.label(self.mafia_leader)}."
            self.send(pid, text, "role")
        self.broadcast("Игра началась!")
        self.enter("doctor")

    def format_ids(self, ids):
        return ", ".join(self.label(pid) for pid in sorted(ids)) or "нет"

    def actor(self):
        if self.phase == "mafia":
            return self.mafia_leader
        return next(
            (pid for pid in self.alive if self.roles[pid].name == self.phase),
            None,
        )

    def targets(self, player_id):
        if self.phase == "mafia":
            return self.alive - self.mafia_ids()
        if self.phase == "sheriff":
            return self.alive - {player_id}
        return self.alive

    def prompt_night(self):
        actor = self.actor()
        if actor is not None:
            command = NIGHT_COMMANDS[self.phase]
            self.send(actor, f"Введи {command} ID. Цели — {self.format_ids(self.targets(actor))}.")

    def enter(self, phase):
        self.phase = phase
        seconds = PHASE_SECONDS[phase] * self.time_scale
        self.deadline = monotonic() + seconds
        if phase == "doctor":
            self.protected = None
            self.mafia_target = None
            self.broadcast(f"Ночь {self.round}.")
        if phase in NIGHT_COMMANDS:
            if self.actor() is None:
                self.advance()
                return
            self.broadcast(f"Ночная фаза — {phase}. Время — {seconds:g} с.")
            if phase == "mafia":
                self.broadcast("Открыт закрытый чат мафии.", self.mafia_ids())
            self.prompt_night()
        elif phase == "discussion":
            self.broadcast(f"День {self.round}. Обсуждение — {seconds:g} с.")
        else:
            self.votes.clear()
            self.broadcast(
                f"Голосование — {seconds:g} с. Введи /vote ID или /skip. "
                f"Игроки — {self.format_ids(self.alive)}."
            )

    def advance(self):
        if self.phase == "doctor":
            self.enter("mafia")
        elif self.phase == "mafia":
            self.enter("sheriff")
        elif self.phase == "sheriff":
            target = self.mafia_target
            if target in self.alive and target != self.protected:
                self.alive.remove(target)
                self.broadcast(f"Утро. Ночью выбыл {self.label(target)}.")
            else:
                self.broadcast("Утро. Ночью никто не выбыл.")
            if not self.finish_if_won():
                self.enter("discussion")
        elif self.phase == "discussion":
            self.enter("voting")
        elif self.phase == "voting":
            self.finish_vote()

    def expire(self):
        if self.deadline is not None and monotonic() >= self.deadline:
            self.advance()

    def night_action(self, player_id, command, args):
        if NIGHT_COMMANDS.get(self.phase) != command or player_id != self.actor():
            self.send(player_id, "Эта команда сейчас тебе недоступна.")
            return
        target = self.read_target(args)
        if target not in self.targets(player_id):
            self.send(player_id, f"Укажи допустимую цель: {command} ID.")
            return
        if self.phase == "doctor":
            self.protected = target
        elif self.phase == "mafia":
            self.mafia_target = target
        else:
            result = "мафия" if target in self.mafia_ids() else "не мафия"
            self.send(player_id, f"Проверка: {self.label(target)} — {result}.")
        self.send(player_id, "Действие принято.")
        self.advance()

    @staticmethod
    def read_target(args):
        if len(args) == 1 and len(args[0]) <= 12 and args[0].isascii() and args[0].isdigit():
            return int(args[0])
        return None

    def vote(self, player_id, command, args):
        if self.phase != "voting" or player_id not in self.alive:
            self.send(player_id, "Голосовать могут живые игроки во время голосования.")
            return
        target = self.read_target(args)
        if (command == "/vote" and target not in self.alive) or (command == "/skip" and args):
            self.send(player_id, "Введи /vote ID живого игрока или /skip.")
            return
        self.votes[player_id] = target
        choice = self.label(target) if target is not None else "пропуск"
        self.send(player_id, f"Голос принят — {choice}.")
        if self.alive.issubset(self.votes):
            self.advance()

    def finish_vote(self):
        counts = Counter()
        for pid in self.alive:
            target = self.votes.get(pid)
            counts[target if target in self.alive else None] += 1
        top = counts.most_common()
        if not top or top[0][0] is None or (len(top) > 1 and top[0][1] == top[1][1]):
            self.broadcast("Итог голосования — никто не выбыл.")
        else:
            target = top[0][0]
            self.alive.remove(target)
            self.broadcast(f"Выбыл {self.label(target)}. Роль — {self.roles[target].name}.")
        if not self.finish_if_won():
            self.round += 1
            self.enter("doctor")

    def finish_if_won(self):
        mafia_count = len(self.mafia_ids())
        if mafia_count == 0:
            winner = "Город победил!"
        elif mafia_count >= len(self.alive) - mafia_count:
            winner = "Мафия победила!"
        else:
            return False
        roles = ", ".join(
            f"{self.label(pid)} — {role.name}"
            for pid, role in self.roles.items()
            if pid in self.players
        )
        self.broadcast(f"{winner} Роли: {roles}")
        self.phase = "lobby"
        self.deadline = None
        self.roles.clear()
        self.alive.clear()
        self.votes.clear()
        self.mafia_leader = None
        self.broadcast(f"Возврат в лобби. {self.status()}")
        return True

    def handle(self, player_id, text):
        if player_id not in self.players or not text:
            return
        if text.startswith("/"):
            command, *args = text.split()
            if command == "/start" and not args:
                self.start(player_id)
            elif command == "/players" and not args:
                listing = self.players if self.phase == "lobby" else self.alive
                self.send(player_id, self.status() + " Игроки — " + self.format_ids(listing))
            elif command == "/help" and not args:
                self.send(player_id, HELP)
            elif command in NIGHT_COMMANDS.values():
                self.night_action(player_id, command, args)
            elif command in {"/vote", "/skip"}:
                self.vote(player_id, command, args)
            else:
                self.send(player_id, "Неизвестная команда. Список — /help.")
        elif self.phase == "lobby":
            self.broadcast(f"{self.label(player_id)}: {text}", kind="chat")
        elif self.phase == "mafia" and player_id in self.mafia_ids():
            self.broadcast(f"[Мафия] {self.label(player_id)}: {text}", self.mafia_ids(), "chat")
        elif self.phase in {"discussion", "voting"} and player_id in self.alive:
            self.broadcast(f"{self.label(player_id)}: {text}", kind="chat")
        else:
            self.send(player_id, "Чат сейчас тебе недоступен.")
