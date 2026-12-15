# Harness для OpenCode v1

Harness запускает OpenCode 1.19.6 с общей конфигурацией команды. Модель по умолчанию — DeepSeek V4.1 Flash 1214 через OpenRouter. Команда `harness` передаёт аргументы OpenCode и работает из текущего каталога проекта.

## Запуск

Нужны Linux с Bash и OpenCode 1.19.6 в `PATH`. Для запросов к модели подключи ключ командой `opencode auth login --provider openrouter` или задай `OPENROUTER_API_KEY` в окружении.

Если OpenCode сообщает `Model not found` для DeepSeek V4.1 Flash 1214, обнови каталог командой `opencode models openrouter --refresh`.

Для разработки можно запустить `/путь/к/harness/bin/harness` из любого проекта. Для постоянной установки запусти из этого репозитория:

```bash
./install.sh
```

Установщик копирует выпуск в `${XDG_DATA_HOME:-$HOME/.local/share}/harness/releases` и добавляет команду `harness` в `~/.local/bin`. Если этого каталога нет в `PATH`, добавь его или запускай `~/.local/bin/harness` напрямую. Каталог для команды можно переопределить через `HARNESS_BIN_DIR`.

Для выпуска изменений увеличь версию в `VERSION` и снова запусти установщик. Повторная установка уже имеющейся версии активирует сохранённую копию. Для отката запусти `install.sh` из исходников нужной предыдущей версии.

## Конфигурация

- `config/agents/` содержит папки команд. OpenCode использует идентификаторы вида `<команда>/<роль>`. В метаданных агента указываются `description`, `mode` и права.
- `config/skills/<название>/SKILL.md` — инструкция для повторяемой процедуры.
- `config/opencode.jsonc` задаёт основного агента и модель. Подключения MCP добавляются в `mcp`, секреты передаются через окружение или OAuth.

Описания в поле `description` и инструкции в Markdown-файлах агентов и скилов пишутся на английском.

Правила написания промптов для DeepSeek V4.1 Flash 1214, пример передачи задачи и ссылки на источники собраны в [руководстве по промптингу](docs/deepseek-prompting.md).

Для проверки из рабочего проекта используй `harness debug config`, `harness agent list`, `harness debug skill` и `harness mcp list`.

## Скилы для C++ и Python

Кодер и ревьюер загружают базовый скил для языка изменения и подключают специализированный, когда этого требует задача. Подробные материалы лежат в `references/` внутри каждого скила и устанавливаются вместе с ним. Соглашения проекта имеют приоритет над общими рекомендациями.

| Скил | Когда загружается |
| --- | --- |
| [`cpp-coding`](config/skills/cpp-coding/SKILL.md) | Реализация и ревью C++. Соглашения, заголовки, ошибки и проверки по LLVM. |
| [`cpp-ownership`](config/skills/cpp-ownership/SKILL.md) | Владение, время жизни и инвалидирование по C++ Core Guidelines и Abseil. |
| [`llvm-development`](config/skills/llvm-development/SKILL.md) | Работа в llvm-project и с LLVM API. Контракты LLVM, IR и проходы, сборка, lit и FileCheck. Этот скил также доступен тестеру. |
| [`python-coding`](config/skills/python-coding/SKILL.md) | Реализация и ревью Python. Обработка ошибок и регрессионные тесты по PEP 8, Google, CPython и Django. |
| [`python-api`](config/skills/python-api/SKILL.md) | Публичные интерфейсы, типизация и docstrings по PEP 8, PEP 257, Google и Django. |

## Инженерная команда

При запуске `harness` диалог ведёт основной агент `engineering/orchestrator`. Он читает проект, уточняет задачу и вызывает шесть специалистов из своей команды. Его список разрешённых инструментов исключает правку файлов, терминал и инструменты MCP. За изменения в проекте отвечает кодер.

### Разобрать идею с Grill Me

В обычном `harness` или в `harness task-create` напиши `grill me: хочу добавить экспорт отчётов`. [Скил `grill-me`](config/skills/grill-me/SKILL.md) поднимает по одному нерешённому вопросу за раз и даёт рекомендацию с обоснованием. Обычный оркестратор использует согласованные решения для плана, а Task Creator переносит их в Markdown задачи.

### Подготовить задачу и запустить автономно

Из каталога рабочего проекта запусти `harness task-create`. Обсуди задачу с `engineering/task-creator`. Он сохранит Markdown в `tasks/` в корне репозитория и вернёт путь. В файле будут цель, границы работы, критерии приёмки и проверки.

Передай полученный файл автономному оркестратору из того же проекта.

```bash
harness task-run tasks/<название-задачи>.md
```

`engineering/autonomous-orchestrator` получает файл в отдельном неинтерактивном запуске. Он делегирует реализацию кодеру, проверяет результат через тестера и ревьюера и возвращает статус с результатами проверок. Если решение пользователя требуется для завершения, оркестратор выполняет доступную часть и указывает блокер в отчёте.

### Субагенты

| Subagent | Responsibility |
| --- | --- |
| `engineering/coder` | Implements changes, writes tests where needed, and fixes defects. |
| `engineering/tester` | Runs tests and builds, reports failures and unverified scenarios. |
| `engineering/reviewer` | Independently reviews changes and reports concrete defects. |
| `engineering/explorer` | Finds entry points, related files, and existing solutions. |
| `engineering/product-manager` | Clarifies the user scenario, scope, and acceptance criteria. |
| `engineering/tech-lead` | Designs the solution and plans implementation and verification. |
