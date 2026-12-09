# Запуск сервера или клиента игры "Мафия".
#
# Использование (из корня проекта):
#   .\run.ps1 server    # запустить сервер
#   .\run.ps1 client    # запустить клиента
#
# Если PowerShell пишет, что выполнение скриптов запрещено:
#   powershell -ExecutionPolicy Bypass -File .\run.ps1 server

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("server", "client")]
    [string]$Target,
    [string]$Address = "127.0.0.1",
    [int]$Port = 12345
)

$ErrorActionPreference = "Stop"

# Работаем из папки, где лежит скрипт (корень проекта),
# чтобы импорты вида `from src.protocol import ...` находились.
Set-Location $PSScriptRoot

# 1. Создать виртуальное окружение, если его ещё нет
if (-not (Test-Path ".\venv\Scripts\Activate.ps1")) {
    Write-Host "Creating virtual environment..."
    python -m venv venv
}

# 2. Активировать его
. .\venv\Scripts\Activate.ps1

# 3. Поставить зависимости (если уже стоят, pip ничего не скачает)
if (Test-Path ".\requirements.txt") {
    python -m pip install -q -r .\requirements.txt
}

# 4. Запустить как модуль: python -m src.server.server / src.client.client
Write-Host "Starting $Target..."
python -m "src.$Target.$Target" --host $Address --port $Port
