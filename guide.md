# GUIDE: команда `/start` и раздача ролей

Этот файл пошагово объясняет код, который отвечает за старт игры:

- хост пишет `/start`;
- сервер проверяет, можно ли начинать;
- собирается и перемешивается колода ролей;
- каждому игроку лично отправляется его роль;
- `/start` не попадает в общий чат.

Главная мысль: **роли раздаёт сервер, а клиент только отправляет `/start` как обычное сообщение и печатает то, что ему пришло.**

---

## 1. Какие файлы участвуют

| Файл | Ответственность |
|---|---|
| `src/protocol.py` | Отправка и приём JSON-сообщений через сокет |
| `src/roles/roles.py` | Классы ролей и функции раздачи |
| `src/server/server.py` | Подключения, лобби, обработка `/start`, отправка ролей |
| `src/client/client.py` | Ввод сообщений и печать ответов сервера |

Клиент для этой фичи менять не пришлось: он уже умеет отправлять текст на сервер и печатать `message["text"]`.

---

## 2. Как общаются клиент и сервер

Каждое сообщение — это JSON-объект, заканчивающийся переводом строки:

```text
{"type": "chat", "text": "/start"}\n
```

`src/protocol.py`:

```python
def send_message(conn, message):
    text = json.dumps(message, ensure_ascii=False)
    data = (text + "\n").encode("utf-8")
    conn.sendall(data)

def receive_message(reader):
    data = reader.readline()
    if not data:
        return None
    return json.loads(data.decode("utf-8"))
```

Типы сообщений, которые важны для этой фичи:

| Направление | `type` | Что означает |
|---|---|---|
| Сервер → клиент | `username_request` | «Введи ник» |
| Клиент → сервер | `username` | Игрок ввёл ник |
| Клиент → сервер | `chat` | Обычное сообщение, в том числе `/start` |
| Сервер → клиент | `role` | Личное сообщение с ролью |
| Сервер → клиент | `system` | Системное уведомление или ошибка |

---

## 3. `roles.py`: роли и раздача

### 3.1 Константы

```python
MIN_PLAYERS = 5
TEAM_TOWN = "town"
TEAM_MAFIA = "mafia"
```

- `MIN_PLAYERS` — минимальное количество игроков.
- `TEAM_TOWN` — команда мирных.
- `TEAM_MAFIA` — команда мафии.

Важно: `MIN_PLAYERS` есть и в `roles.py`, и в `server.py`. Сейчас оба равны 5. Если менять минимум, менять нужно в двух местах.

### 3.2 Классы ролей

```python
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
```

Что означают поля:

| Поле | Смысл |
|---|---|
| `name` | Название роли для сообщения игроку |
| `team` | Команда: `town` или `mafia` |
| `night_action` | Что роль делает ночью: `kill`, `check`, `heal` или `None` |
| `description` | Текст-подсказка для игрока |

`Civilian` ничего не переопределяет, поэтому у мирного:

- `name = "civilian"`;
- `team = "town"`;
- `night_action = None`;
- `description = "You have no night action"`.

### 3.3 Класс и экземпляр: зачем скобки

```python
Mafia      # это класс
Mafia()    # это инстанс класса (объект)
```

В колоду мы кладём именно объекты:

```python
roles = [Mafia(), Sheriff(), Doctor(), Civilian()]
```

Скобки означают «создай объект этого класса». Без скобок в списке лежал бы сам класс, а не роль.

Для нас важно, что у каждого объекта есть поля `name`, `team`, `night_action`, `description`.

### 3.4 `build_roles`: собираем колоду

```python
def build_roles(player_count, rng=random):
    if player_count < MIN_PLAYERS:
        raise ValueError("Not enough players")

    mafia_count = max(1, player_count // 4)

    roles = [Mafia() for _ in range(mafia_count)]
    roles += [Sheriff(), Doctor()]
    roles += [Civilian() for _ in range(player_count - len(roles))]

    rng.shuffle(roles)
    return roles
```

Разберём на примере 5 игроков.

Шаг 1. Проверка:

```python
if player_count < MIN_PLAYERS:
```

Если игроков меньше 5, функция выбрасывает `ValueError`. Сервер тоже проверяет минимум, но эта проверка защищает функцию от неправильного вызова.

Шаг 2. Сколько мафии:

```python
mafia_count = max(1, player_count // 4)
```

`//` — целочисленное деление, остаток отбрасывается.

| Игроков | `player_count // 4` | Мафий |
|---|---|---|
| 5 | 1 | 1 |
| 6 | 1 | 1 |
| 7 | 1 | 1 |
| 8 | 2 | 2 |
| 11 | 2 | 2 |
| 12 | 3 | 3 |

`max(1, ...)` гарантирует, что мафия будет хотя бы одна.

Шаг 3. Создаём мафию:

```python
roles = [Mafia() for _ in range(mafia_count)]
```

Для 5 игроков это `[Mafia()]` — список из одного объекта мафии.

Шаг 4. Добавляем шерифа и доктора:

```python
roles += [Sheriff(), Doctor()]
```

Получается:

```python
[Mafia(), Sheriff(), Doctor()]
```

Шаг 5. Добавляем мирных до нужного количества:

```python
roles += [Civilian() for _ in range(player_count - len(roles))]
```

Для 5 игроков: `5 - 3 = 2`, значит добавляем двух мирных:

```python
[Mafia(), Sheriff(), Doctor(), Civilian(), Civilian()]
```

Шаг 6. Перемешиваем:

```python
rng.shuffle(roles)
```

`shuffle` перемешивает список **на месте** и возвращает `None`. Нельзя писать `roles = rng.shuffle(roles)` — в `roles` окажется `None`.

После перемешивания порядок может стать, например, таким:

```python
[Civilian(), Mafia(), Civilian(), Doctor(), Sheriff()]
```

Шаг 7. Возвращаем колоду.

Для 8 игроков:

```text
мафий: 8 // 4 = 2
шериф: 1
доктор: 1
мирных: 8 - 4 = 4

колода: [Mafia, Mafia, Sheriff, Doctor, Civilian, Civilian, Civilian, Civilian]
после shuffle: порядок случайный
```

### 3.5 `assign_roles`: раздаём роли игрокам

```python
def assign_roles(player_ids, rng=random):
    player_ids = list(player_ids)
    roles = build_roles(len(player_ids), rng)
    return dict(zip(player_ids, roles))
```

`player_ids` — список ID игроков. Например:

```python
[1, 2, 3, 4, 5]
```

`build_roles` строит колоду такого же размера:

```python
[Civilian(), Mafia(), Civilian(), Doctor(), Sheriff()]
```

`zip` соединяет элементы по порядку:

```text
(1, Civilian())
(2, Mafia())
(3, Civilian())
(4, Doctor())
(5, Sheriff())
```

`dict(...)` превращает пары в словарь:

```python
{
    1: Civilian(),
    2: Mafia(),
    3: Civilian(),
    4: Doctor(),
    5: Sheriff(),
}
```

Это и есть результат раздачи: ключ — ID игрока, значение — объект роли.

Почему раздача случайная? Потому что колода была перемешана `shuffle`. ID игроков идут в фиксированном порядке, а роли в случайном.

Параметр `rng=random` нужен для тестов. По умолчанию используется модуль `random`, но в тесте можно передать `random.Random(123)` и получить повторяемый результат.

---

## 4. `server.py`: основные структуры

### 4.1 Глобальные переменные

```python
clients = {}
clients_lock = threading.Lock()

host_id = None
game_started = False
MIN_PLAYERS = 5
```

| Переменная | Что хранит |
|---|---|
| `clients` | Всех подключённых игроков |
| `clients_lock` | Замок для безопасной работы с `clients` |
| `host_id` | ID хоста |
| `game_started` | Началась ли игра |
| `MIN_PLAYERS` | Минимум игроков |

### 4.2 `clients`: главный словарь сервера

`clients` — это словарь:

```python
clients = {
    player_id: { данные игрока },
    ...
}
```

Ключ — числовой ID игрока. Значение — вложенный словарь с данными.

Создаётся запись в `create_new_client`:

```python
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
```

Что лежит внутри:

| Поле | Что это | Когда заполняется |
|---|---|---|
| `conn` | Сокет игрока | Сразу при подключении |
| `addr` | Адрес игрока | Сразу при подключении |
| `send_lock` | Замок для отправки этому игроку | Сразу при подключении |
| `username` | Ник | После ввода ника |
| `role` | Объект роли | После `/start` |
| `alive` | Жив ли игрок | Изначально `True` |
| `actions` | Заготовка для действий | Сразу при подключении |

Пример состояния до `/start`:

```python
clients = {
    1: {
        "conn": <socket>,
        "addr": ("127.0.0.1", 50123),
        "send_lock": <lock>,
        "username": "Alice",
        "role": None,
        "alive": True,
        "actions": {...},
    },
    2: {
        "conn": <socket>,
        "addr": ("127.0.0.1", 50124),
        "send_lock": <lock>,
        "username": "Bob",
        "role": None,
        "alive": True,
        "actions": {...},
    },
}
```

После `/start` поле `role` у каждого станет объектом:

```python
1: "role": Civilian()
2: "role": Mafia()
```

### 4.3 `host_id`

```python
if host_id is None:
    host_id = player_id
```

Первый игрок, который ввёл ник, становится хостом. Дальше `host_id` меняется только если хост отключился — это уже в блоке `finally`.

### 4.4 `game_started`

```python
game_started = False
```

Флаг нужен, чтобы игру нельзя было начать дважды. После успешного `/start` он становится `True`.

---

## 5. Регистрация игрока

При подключении сервер создаёт поток `handle_player` и сразу просит ник:

```python
username = ask_username_and_get_it(conn, reader)
```

После ввода ника под `clients_lock`:

```python
clients[player_id]["username"] = username

if host_id is None:
    host_id = player_id
```

То есть:

1. В запись игрока кладётся ник.
2. Если хоста ещё нет, этот игрок становится хостом.
3. `role` пока остаётся `None`.

---

## 6. Цикл чтения сообщений

Дальше каждый поток игрока крутится в бесконечном цикле:

```python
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
        continue
```

Что проверяется:

- сообщение вообще пришло;
- это словарь;
- тип — `chat`;
- текст — строка;
- строка не пустая.

Клиент отправляет `/start` именно как `chat`:

```python
send_message(client, {
    "type": "chat",
    "text": message,
})
```

Поэтому сервер ловит `/start` как обычный текст. Клиент менять не нужно.

---

## 7. Обработка `/start` построчно

### 7.1 Начало блока

```python
if text.strip() == "/start":
    error_text = None
    role_targets = {}
```

`text.strip()` убирает пробелы по краям, поэтому `"  /start  "` тоже сработает.

Две переменные:

- `error_text` — текст ошибки или `None`, если ошибки нет;
- `role_targets` — будущий снимок данных для отправки ролей.

Они создаются заранее, чтобы точно существовать после блока `with`.

### 7.2 Вход под общий замок

```python
with clients_lock:
    active = []
    for pid, player in clients.items():
        if player["username"] is not None:
            active.append(pid)
```

`clients_lock` нужен, потому что `clients` общий для всех потоков. Пока один поток читает или меняет словарь, остальные ждут.

`active` — список ID игроков, которые уже ввели ник.

Пример:

```python
active = [1, 2, 3, 4, 5]
```

Игроки без ника сюда не попадают.

### 7.3 Проверки

```python
if player_id != host_id:
    error_text = "Not host"
elif game_started:
    error_text = "Game has already started yet"
elif len(active) < MIN_PLAYERS:
    error_text = "Not enough players to start"
else:
    ...
```

Проверки идут по порядку:

1. Кто отправил `/start`? Если это не хост — ошибка.
2. Игра уже началась? Если да — ошибка.
3. Игроков меньше 5? Если да — ошибка.
4. Иначе всё хорошо, можно раздавать роли.

`len(active)` — актуальное количество игроков с ником. Нельзя использовать старое значение `player_count`, которое считалось при входе конкретного игрока.

### 7.4 Раздача ролей

```python
else:
    game_started = True
    roles = assign_roles(active)

    for pid, role in roles.items():
        clients[pid]["role"] = role
```

Что происходит:

1. Ставим `game_started = True`, чтобы повторный `/start` не сработал.
2. Вызываем `assign_roles(active)`.
3. Получаем словарь `roles`:

```python
{
    1: Civilian(),
    2: Mafia(),
    3: Sheriff(),
    4: Doctor(),
    5: Civilian(),
}
```

4. Каждому игроку записываем его роль в `clients`:

```python
clients[1]["role"] = Civilian()
clients[2]["role"] = Mafia()
...
```

Теперь сервер помнит роли. Это пригодится дальше для ночных действий и голосования.

### 7.5 Снимок `role_targets`

```python
for pid in active:
    role_targets[pid] = {
        "conn": clients[pid]["conn"],
        "send_lock": clients[pid]["send_lock"],
        "username": clients[pid]["username"],
        "role": roles[pid],
    }
```

`role_targets` — вложенный словарь:

```python
{
    1: {
        "conn": <socket игрока 1>,
        "send_lock": <lock игрока 1>,
        "username": "Alice",
        "role": Civilian(),
    },
    2: {
        "conn": <socket игрока 2>,
        "send_lock": <lock игрока 2>,
        "username": "Bob",
        "role": Mafia(),
    },
}
```

Зачем нужен снимок:

- после выхода из `with clients_lock` игрок может отключиться;
- если потом обращаться к `clients[pid]`, можно получить `KeyError`;
- в снимке уже лежат `conn`, `send_lock`, ник и роль, поэтому отправку можно делать безопасно и ловить `OSError`.

### 7.6 Отправка ошибки

```python
if error_text is not None:
    with player_send_lock:
        send_message(player_conn, {
            "type": "system",
            "text": error_text,
        })
    continue
```

Если была ошибка, она отправляется только тому, кто написал `/start`.

`player_conn` и `player_send_lock` — соединение и замок этого игрока, сохранённые при регистрации.

`continue` означает: перейти к следующему сообщению и не рассылать `/start` в общий чат.

### 7.7 Отправка ролей

```python
for pid, target in role_targets.items():
    role = target["role"]
    role_text = f"Your role: {role.name}. {role.description}"
```

Идём по каждому игроку из снимка. Берём его роль и собираем текст:

```text
Your role: mafia. Choose a player to kill each night
```

### 7.8 Союзники мафии

```python
if role.team == TEAM_MAFIA:
    teammates = []
    for other_pid, other in role_targets.items():
        if other_pid != pid and other["role"].team == TEAM_MAFIA:
            teammates.append(other["username"])

    if teammates:
        role_text += f"Your mafia teammate: {', '.join(teammates)}."
```

Если роль мафии:

1. Идём по всем игрокам из снимка.
2. Пропускаем себя: `other_pid != pid`.
3. Проверяем команду: `other["role"].team == TEAM_MAFIA`.
4. Добавляем ник союзника.

Для 5 игроков мафия одна, поэтому список союзников пустой и текст не меняется.

Для 8 игроков мафий две, и каждая увидит ник второй.

### 7.9 Приватная отправка

```python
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
```

Каждый игрок получает **только своё** сообщение. В общий чат роли не уходят.

`send_lock` нужен, чтобы два потока не писали в один сокет одновременно. `try/except OSError` защищает от отключившегося игрока.

### 7.10 Публичное объявление

```python
for pid, target in role_targets.items():
    try:
        with target["send_lock"]:
            send_message(target["conn"], {
                "type": "system",
                "text": "Roles have been assigned. Game begins"
            })
    except OSError as e:
        print(f"Can't send announcement to player {pid}: {e}")
```

Это сообщение одинаковое для всех и не раскрывает роли.

### 7.11 Почему в конце `continue`

```python
continue
```

Без него код ниже разослал бы `/start` как обычное сообщение чата. `continue` перескакивает к следующей итерации `while True`, поэтому команда в чат не попадает.

---

## 8. Как выглядят структуры после `/start`

До `/start`:

```python
active = []
roles = не существует
role_targets = {}
clients[1]["role"] = None
clients[2]["role"] = None
```

После успешного `/start` для 5 игроков:

```python
active = [1, 2, 3, 4, 5]

roles = {
    1: Civilian(),
    2: Mafia(),
    3: Sheriff(),
    4: Doctor(),
    5: Civilian(),
}

clients[1]["role"] = Civilian()
clients[2]["role"] = Mafia()
clients[3]["role"] = Sheriff()
clients[4]["role"] = Doctor()
clients[5]["role"] = Civilian()

role_targets = {
    1: {"conn": ..., "send_lock": ..., "username": "Alice", "role": Civilian()},
    2: {"conn": ..., "send_lock": ..., "username": "Bob",   "role": Mafia()},
    3: {"conn": ..., "send_lock": ..., "username": "Carol", "role": Sheriff()},
    4: {"conn": ..., "send_lock": ..., "username": "Dave",  "role": Doctor()},
    5: {"conn": ..., "send_lock": ..., "username": "Eve",   "role": Civilian()},
}
```

---

## 9. Полная трассировка на 5 игроках

Игроки:

| ID | Ник | Кто |
|---|---|---|
| 1 | Alice | хост |
| 2 | Bob | игрок |
| 3 | Carol | игрок |
| 4 | Dave | игрок |
| 5 | Eve | игрок |

1. Alice пишет `/start`.
2. Сервер берёт `clients_lock`.
3. Собирает `active = [1, 2, 3, 4, 5]`.
4. Проверяет: Alice — хост, игра не начата, игроков 5.
5. Ставит `game_started = True`.
6. `assign_roles` возвращает, например:

```python
{
    1: Civilian(),
    2: Mafia(),
    3: Sheriff(),
    4: Doctor(),
    5: Civilian(),
}
```

7. Записывает роли в `clients`.
8. Строит `role_targets`.
9. Отпускает `clients_lock`.
10. Alice получает:

```text
Your role: civilian. You have no night action
```

11. Bob получает:

```text
Your role: mafia. Choose a player to kill each night
```

12. Carol получает:

```text
Your role: sheriff. Check one player each night
```

13. Dave получает:

```text
Your role: doctor. Save one player each night
```

14. Eve получает:

```text
Your role: civilian. You have no night action
```

15. Все получают:

```text
Roles have been assigned. Game begins
```

16. `/start` в общий чат не попадает.

---

## 10. Клиентская сторона

В `client.py` нет отдельной обработки `/start`. Клиент отправляет всё как `chat`:

```python
send_message(client, {
    "type": "chat",
    "text": message,
})
```

А приём сообщений выглядит так:

```python
while True:
    message = receive_message(reader)

    if message is None:
        print("Server disconnected.")
        break

    print(message["text"])
```

Поэтому роль печатается автоматически: сервер прислал `{"type": "role", "text": "Your role: ..."}`, клиент взял `message["text"]` и вывел его.

Клиентский код понадобится позже, когда появятся отдельные команды вроде `/vote` и ночных действий.

---

## 11. Два замка: `clients_lock` и `send_lock`

### `clients_lock`

Защищает общий словарь `clients`.

Зачем:

- потоки игроков работают одновременно;
- один поток может перебирать `clients`, а другой в это время добавлять или удалять игрока;
- без замка возможна ошибка «dictionary changed size during iteration».

Правило: под `clients_lock` только читаем или меняем данные, но **не отправляем сообщения**.

### `send_lock`

У каждого игрока свой замок для отправки.

Зачем:

- несколько потоков могут отправлять сообщения одному и тому же игроку;
- без замка байты двух сообщений могут перемешаться.

Правило: перед `send_message` в сокет игрока захватываем именно его `send_lock`.

### Почему отправка ролей вынесена из `clients_lock`

Сеть может тормозить. Если держать глобальный `clients_lock` во время `send_message`, все остальные потоки игроков будут ждать. Поэтому:

1. под `clients_lock` быстро собрали снимок;
2. отпустили его;
3. отправили сообщения с `send_lock` конкретного игрока.

---

## 12. Как запустить и проверить

Из корня проекта:

```bash
python -m src.server.server
```

В пяти отдельных терминалах:

```bash
python -m src.client.client
```

Сценарии для проверки:

1. 5 игроков, хост пишет `/start` — каждый получает роль.
2. Не-хост пишет `/start` — получает `Not host`.
3. 4 игрока, хост пишет `/start` — получает `Not enough players to start`.
4. Повторный `/start` — получает `Game has already started yet`.
5. `/start` не появляется в общем чате.
6. Для 8 игроков у каждой мафии в сообщении есть ник союзника.

---

## 13. Частые ошибки

| Ошибка | В чём проблема |
|---|---|
| `client[pid]` вместо `clients[pid]` | Опечатка в имени словаря, `NameError` |
| `role_target` вместо `role_targets` | Опечатка, `NameError` |
| `role.desciption` | Опечатка в имени поля, `AttributeError` |
| `Mafia` вместо `Mafia()` | В список кладётся класс, а не объект роли |
| `roles = rng.shuffle(roles)` | `shuffle` возвращает `None`, колода теряется |
| Отправка внутри `with clients_lock` | Блокирует остальные потоки на время сети |
| `player_count` вместо `len(active)` | Старое количество игроков, хост не сможет начать игру |
| `recipient_id` в `except` | Переменная не определена, `NameError` при ошибке отправки |

---

## 14. Что дальше

Сейчас после `/start` игра только раздаёт роли и объявляет начало. Следующие шаги, которые будет делать команда:

1. Ночная фаза: мафия выбирает жертву, доктор лечит, шериф проверяет.
2. Утро: объявление результатов ночи.
3. Голосование: изгнание игрока.
4. Проверка победы: мафия или город.
5. Рестарт игры.

Для этого уже есть основа:

- `clients[pid]["role"]` — роль игрока;
- `role.team` — команда;
- `role.night_action` — тип ночного действия;
- `clients[pid]["alive"]` — жив ли игрок.
