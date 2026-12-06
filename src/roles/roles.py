import random

MIN_PLAYERS = 5
TEAM_TOWN = "town"
TEAM_MAFIA = "mafia"

class Role:
    name = "civilian"
    team = TEAM_TOWN
    night_action = None
    description = "You have no night action"

class Civilian(Role):
    pass

class Mafia(Role):
    name = "mafia"
    team = TEAM_MAFIA
    night_action = "kill"
    description = "Choose a player to kill each night"

class Sheriff(Role):
    name = "sheriff"
    team = TEAM_TOWN
    night_action = "check"
    description = "Check one player each night"

class Doctor(Role):
    name = "doctor"
    team = TEAM_TOWN
    night_action = "heal"
    description = "Save one player each night"

def build_roles(player_count, rng=random):
    if player_count < MIN_PLAYERS:
        raise ValueError("Not enough players")

    """
    Подбор кол-ва мафии на кол-во игроков, // - целочисленное деление(9//4 = 2, а не 2.25)
    если игроков 5-6 мафия одна, 8-9 мафии две
    """
    mafia_count = max(1, player_count // 4)

    # с помощью генератора списка создется лист мафии
    roles = [Mafia() for _ in range(mafia_count)] 
    # в roles(список) добавлется по инстансу класс уникальных ролей 
    roles += [Sheriff(), Doctor()]
    # оставшееся кол-во игроков становятся мирными жителями 
    roles += [Civilian() for _ in range(player_count - len(roles))]

    # с помощью shuffle перемешиваем роли на месте, доки посмотрите для понимания shuffle 
    rng.shuffle(roles)
    return roles

def assign_roles(player_ids, rng=random): # rng здесь просто укороченный random
    player_ids = list(player_ids)
    roles = build_roles(len(player_ids), rng)
    return dict(zip(player_ids, roles))