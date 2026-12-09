# Общее состояние сервера. Его импортируют server.py, night.py, day.py и game.py,
# поэтому циклического импорта между ними нет.
#
# Важно: переменные, которые ПЕРЕПРИСВАИВАЮТСЯ (host_id, game_started,
# next_player_id, phase, day_number), меняйте через модуль: state.host_id = ...
# `from state import host_id` даст только локальную копию.
import threading

clients = {}
clients_lock = threading.Lock()

host_id = None
game_started = False
MIN_PLAYERS = 5

next_player_id = 0

# Фаза игры: "lobby" (ожидание /start), "night" или "day"
PHASE_LOBBY = "lobby"
PHASE_NIGHT = "night"
PHASE_DAY = "day"
phase = PHASE_LOBBY

day_number = 0  # номер текущего круга (ночь N -> день N)
