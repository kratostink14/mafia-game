# Общее состояние сервера. Его импортируют и server.py, и night.py,
# поэтому циклического импорта между ними нет.
#
# Важно: переменные, которые ПЕРЕПРИСВАИВАЮТСЯ (host_id, game_started,
# next_player_id), меняйте через модуль: state.host_id = ...
# `from state import host_id` даст только локальную копию.
import threading

clients = {}
clients_lock = threading.Lock()

host_id = None
game_started = False
MIN_PLAYERS = 5

next_player_id = 0
