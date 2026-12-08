# Multi-theme Database Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Расширить `garda_stand_native/demo` до read-only просмотрщика исходных и замаскированных БД по четырём тематикам с переходами по связям и сравнением записей по одному ключу.

**Architecture:** Сохранить native demo как HTTP/UI-основу, но не использовать его PostgreSQL-only слой подключений для всех тематик. Для соединений, метаданных, чтения и keyset-пагинации адаптировать существующий `garda_stand/dialects.py`. Добавить реестр тем/сущностей/связей, слой чтения, тематические API-маршруты и функциональные изменения UI без изменения стилей.

**Tech Stack:** Python 3.12, стандартный `unittest`, существующие драйверы и адаптеры шести СУБД, vanilla JS и встроенные HTML/CSS native demo. Не добавлять UI-фреймворк и не менять CSS-правила, переменные, цвета, отступы, шрифты или стили компонентов.

**Spec:** `docs/superpowers/specs/2026-12-07-multi-theme-db-viewer-design.md`

## Global Constraints

- Темы: `manufacturing`, `finance`, `bank`, `ecommerce`.
- В MVP на тему ровно одна пара подключений; обе стороны пары используют одну СУБД, а разные темы могут использовать разные СУБД.
- Поддержать PostgreSQL, Greenplum, Oracle, Microsoft SQL Server, MySQL/MariaDB и ClickHouse, переиспользуя и адаптируя `garda_stand/dialects.py`, а не переписывая слой целиком.
- Все операции просмотрщика выполняются read-only; таймаут соединения — 5 секунд, выполнения read-запроса — 15 секунд.
- Для сгенерированных таблиц использовать объявленный PK, а при его отсутствии — заданный генератором уникальный `id`. Не выводить связи только из суффиксов имён колонок.
- Тестовые пары СУБД уже предоставляет пользователь; развёртывание серверов не входит в объём. Пользователь сам выполнит финальный ручной чек-лист для шести СУБД.
- Сохранить стили native demo. Не редактировать `<style>` в `garda_stand_native/demo/static/index.html`; использовать только имеющиеся классы и шаблоны разметки.
- Не коммитить учётные данные, секреты и локальные конфиги. Существующий standalone `checker` оставить отдельным сервисом.

## Review Focus

- Разные СУБД внутри одной пары → отклонить пару до SQL; остальные темы оставить доступными. (Задача 2)
- Одна сторона недоступна или таблица отсутствует на одной стороне → сохранить просмотр здоровой стороны и совместимых таблиц; статус сравнения показывать по стороне/таблице. (Задачи 2–4)
- У сгенерированной таблицы нет физического PK → использовать её модельный `id`; не требовать физический PK от ClickHouse. (Задачи 1–3)
- У candidate relationship неполное описание целевых колонок/кардинальности/nullable → разрешать переход только по проверенной записи реестра. (Задачи 1 и 3)
- Ввод поиска, ключ, таблица, курсор или текст БД содержит некорректные данные → валидация, параметры SQL, allow-list/quoting идентификаторов и HTML-экранирование. (Задачи 3–5)

---

### Task 1: Реестр тематик и связей

**Files:**
- Создать: `garda_stand_native/demo/theme_registry.py`
- Тест: `tests/test_native_theme_registry.py`
- Источники: `garda_stand/model.py`, `garda_stand_native/demo/server.py`

**Interfaces:**
- Реализовать записи `ThemeDefinition`, `EntityDefinition`, `RelationshipDefinition` и функции `build_registry(definitions)`, `list_themes() -> tuple[ThemeDefinition, ...]`, `get_theme(theme_key: str) -> ThemeDefinition`, `list_theme_tables(theme_key: str) -> tuple[str, ...]`, `list_entities(theme_key: str) -> tuple[EntityDefinition, ...]`, `get_entity(theme_key: str, entity_key: str) -> EntityDefinition`.
- `build_registry` отклоняет повторные ключи тем/сущностей и отношения с неизвестной таблицей или колонкой. Каждое отношение явно задаёт исходную таблицу/колонки, целевую таблицу/колонки, кардинальность, обязательность, подпись и направление. `Model.fks()` даёт кандидатов таблица→родительская таблица, но полное отношение фиксирует реестр.

- [x] **Шаг 1: Написать падающие `unittest`-кейсы** на четыре ключа тематик, неизвестную/дублированную тему, существование таблиц и колонок отношений, обязательные маршруты:
  - Производство: `sales_orders → sales_order_items → vehicles`.
  - Финансы: `fin_clients → brokerage_accounts → trade_orders`.
  - Банк: `bank_clients → bank_accounts → bank_cards → card_transactions`.
  - Интернет-магазин: `shop_orders → shop_order_items → products` и `carts → cart_items → products`.
- [x] **Шаг 2: Запустить `python -m unittest tests.test_native_theme_registry -v`** и убедиться, что тесты падают из-за отсутствующего реестра.
- [x] **Шаг 3: Реализовать реестр** по именам и связям, проверенным по модели генератора. Добавить основные карточки сущностей; полный список таблиц остаётся отдельной возможностью.
- [x] **Шаг 4: Повторить команду тестов** и убедиться, что реестр и валидация проходят.

### Task 2: Пары подключений по темам и адаптер СУБД

**Files:**
- Создать: `garda_stand_native/demo/db_access.py`
- Создать: `garda_stand_native/demo/connections.example.json` с четырьмя безопасными парами и только ссылками `password_env` на имена переменных окружения.
- Изменить: `garda_stand_native/demo/server.py` — загрузка подключений и путь импорта корневого пакета, чтобы `garda_stand.dialects` импортировался при поддерживаемом запуске native demo.
- Изменить: `garda_stand_native/requirements.txt` — добавить драйверы из `DIALECTS`: `psycopg2-binary`, `oracledb`, `pymssql`, `pymysql`, `clickhouse-connect`; PostgreSQL и Greenplum используют `psycopg2`.
- Изменить: `garda_stand/dialects.py` — добавить переопределяемый `connect_timeout` в `connect`, сохранив текущее значение по умолчанию для других потребителей.
- Тест: `tests/test_native_db_access.py` и тест вызова `dialects.connect` с заданным таймаутом.
- Переиспользовать: `garda_stand/dialects.py`: `connect`, `tables`, `primary_key`, `columns`, `page`, `by_keys`, каталог ПДн.

**Interfaces:**
- `load_theme_connections(path) -> dict[str, ThemeConnections]` проверяет наличие ровно одной исходной и одной замаскированной стороны каждой темы и равенство `dialect` внутри пары.
- `open_connection(theme_key: str, side: Literal['original', 'masked']) -> Db` разрешает секрет на сервере и открывает существующий адаптер с read-purpose.
- Проверка доступности выполняется независимо для каждой стороны; ни пароль, ни строка подключения не возвращаются браузеру.

- [x] **Шаг 1: Написать падающие тесты** для четырёх пар, отсутствующей стороны, неизвестной СУБД, несовпадения диалекта, независимого отказа одной стороны, скрытия секрета и таймаутов 5/15 секунд.
- [x] **Шаг 2: Запустить `python -m unittest tests.test_native_db_access -v`** и убедиться, что новые тесты падают.
- [x] **Шаг 3: Реализовать обёртку над существующим `garda_stand/dialects.py`**; не дублировать уже доступные SQL-метаданные и keyset-пагинацию. Читать пароли по `password_env` из окружения процесса, не помещать значения паролей в JSON/API/логи, передавать viewer-таймауты `connect_timeout=5` и `timeout_ms=15000`, использовать read-purpose с учётными записями только на чтение. Оставить прежний default `connect_timeout` для остальных вызовов генератора.
- [x] **Шаг 4: Повторить команду тестов** и убедиться, что адаптер проходит unit-тесты.

### Task 3: Read-only слой сущностей, таблиц, связей и сравнения

**Files:**
- Создать: `garda_stand_native/demo/repository.py`
- Тест: `tests/test_native_repository.py`
- Изменить: `garda_stand/dialects.py` — добавить параметризованный `filtered_page(...)` для поиска и точных фильтров со стабильной keyset-пагинацией по всем шести диалектам.
- Использовать: реестр из задачи 1 и `open_connection` из задачи 2.

**Interfaces:**
- `list_entity_rows(theme_key, side, entity_key, query, after, limit) -> Page`
- `get_entity_record(theme_key, side, entity_key, key) -> Record | None`
- `list_related(theme_key, side, relationship_key, direction, source_key, after, limit) -> Page`, where `direction` is `source-to-target` or `target-to-source`.
- `list_tables(theme_key, side) -> list[TableMetadata]`
- `get_table_page(theme_key, side, table, after, limit) -> Page`
- `get_table_record(theme_key, side, table, key) -> Record | None`
- `compare_record(theme_key, entity_or_table, key) -> PairComparison`

- [x] **Шаг 1: Написать падающие тесты** для `filtered_page` (фильтры/поиск/cursor параметризованы на всех диалектах) и репозитория с фейковыми адаптерами: границы страниц, пустая таблица, ключ отсутствует на одной стороне, таблица отсутствует с одной стороны, optional-связь без целевой строки, оба направления связи, запрещённое поле поиска, таблица без ключа, несовместимая схема и сравнение полей с одинаковым ключом.
- [x] **Шаг 2: Запустить `python -m unittest tests.test_native_repository -v`** и убедиться, что тесты падают.
- [x] **Шаг 3: Реализовать ограниченные read-only запросы** через dialect `page`/`by_keys`/`filtered_page`, зарегистрированные идентификаторы и параметризованные значения. Запрос связи строить только по колонкам из реестра. Сохранять частичные результаты и не блокировать здоровую БД из-за отказа второй стороны.
- [x] **Шаг 4: Повторить команду тестов** и убедиться, что репозиторий проходит тесты.

### Task 4: API native demo с поддержкой тем

**Files:**
- Изменить: `garda_stand_native/demo/server.py`
- Тест: `tests/test_native_api.py`
- Использовать: задачи 1–3.

**Interfaces:**
- Добавить API-ответы `themes`, `connections(theme)`, `entities(theme)`, `entity-rows(theme, side, entity, query, after, limit)`, `entity-record(theme, side, entity, key)`, `related(theme, side, relationship, key, after, limit)`, `tables(theme, side)`, `table-page(theme, side, table, after, limit)`, `table-record(theme, side, table, key)`, `compare(theme, entity-or-table, key)`.
- Сохранить существующий `@api` и обработку JSON/ошибок; ошибки валидации возвращать как ошибки клиента, отказ/таймаут подключения — соответствующими gateway/timeout статусами.

- [x] **Шаг 1: Написать падающие API-тесты** на корректную тему, неизвестную тему/таблицу/сущность, неверную арность ключа, смешанные диалекты, частичный отказ подключения, отсутствующую запись и отсутствие секретов в ошибке.
- [x] **Шаг 2: Запустить `python -m unittest tests.test_native_api -v`** и подтвердить падение новых тестов.
- [x] **Шаг 3: Добавить тематические API-обработчики**, которые проверяют все параметры до вызова репозитория; SQL в обработчиках не строить.
- [x] **Шаг 4: Повторить команду тестов** и убедиться, что новые маршруты проходят.
- [x] **Шаг 5: Запустить `python -m unittest discover -s tests -v`** и убедиться, что существующий `test_primary_keys.py` не регрессировал.

### Task 5: Функциональные изменения интерфейса без изменения стиля

**Files:**
- Изменить: `garda_stand_native/demo/server.py` — read-only metadata route `relationships(theme)`.
- Тест: `tests/test_native_api.py` — relationship metadata contract.
- Изменить: `garda_stand_native/demo/static/index.html`.
- Ручная проверка: подготовить браузерный чек-лист; пользователь прогоняет его на своих парах после внедрения, без передачи учётных данных в сессию.
- Использовать: API из задачи 4 и theme registry из задачи 1.

- [x] **Шаг 1: Написать падающий API-тест** на `relationships?theme=ecommerce`: возвращаются только отношения выбранной темы с source/target columns, cardinality, optionality, label и directions; неизвестная тема — клиентская ошибка.
- [x] **Шаг 2: Запустить `python -m unittest tests.test_native_api -v`** и убедиться, что тест падает на отсутствующем маршруте.
- [x] **Шаг 3: Добавить `relationships` API route** и пройти тест, затем подготовить ручной браузерный чек-лист для выбора темы/стороны, поиска, переходов, пагинации, not-found и частичного отказа.
- [x] **Шаг 4: Не менять существующий `<style>`-блок**; использовать только существующие CSS-классы и шаблоны создания DOM.
- [x] **Шаг 5: Добавить выбор темы и тематическую навигацию** в существующие `S`, `NAV`, `PAGES`, `drawNav`, `drawSwitch`, `mount`, `go`. При переключении source/masked сохранять тему, сущность/таблицу и ключ в маршруте.
- [x] **Шаг 6: Подключить списки/карточки сущностей и переходы по строкам связанных секций** к API через `h()`, `.put()`, `dataTable()` и существующие классы; не добавлять CSS-правила, новые токены, inline styles, отступы, шрифты или цвета.
- [x] **Шаг 7: Подключить raw table paging, открытие записи и сравнение по тому же ключу**, сохранив текущие визуальные шаблоны источника/замаскированной стороны.
- [x] **Шаг 8: Подготовить чек-лист ручного сценария** по одному маршруту отношений каждой темы на обеих сторонах; локально проверить diff, чтобы `<style>`-блок остался неизменным. Реальный проход по пользовательским тестовым БД выполняет пользователь.

### Task 6: Безопасность, совместимость и пользовательская приёмка

**Files:**
- Изменить: `garda_stand_native/demo/server.py`, `garda_stand_native/demo/repository.py` — sanitization error responses/logs.
- Изменить: `.gitignore` — исключить локальный `garda_stand_native/demo/connections.json`.
- Тесты: расширить `tests/test_native_db_access.py`, `tests/test_native_repository.py`, `tests/test_native_api.py`.
- Документация: обновить `garda_stand_native/README.md` — конфиг пар тем, имена secret env-переменных, локальная привязка и ручной чек-лист шести СУБД.

- [x] **Шаг 1: Добавить тесты** на read-purpose адаптера, отсутствие write/API SQL-маршрутов, SQL-параметры, allow-list/quoting идентификаторов, HTML-экранирование и отсутствие credentials/ПДн в API-ошибках/логах. В инструкции указать, что DB-учётки имеют только SELECT и права чтения метаданных.
- [x] **Шаг 2: Запустить `python -m unittest discover -s tests -v`** и убедиться, что автоматические тесты проходят.
- [x] **Шаг 3: Записать ручной чек-лист** для PostgreSQL, Greenplum, Oracle, Microsoft SQL Server, MySQL/MariaDB и ClickHouse на существующих парах пользователя; серверы СУБД не развёртывать.
- [x] **Шаг 4: Проверить**, что bind по умолчанию остаётся `127.0.0.1`, write-маршруты отсутствуют, а `<style>`-блок не изменён. Если адаптер не поддерживает операцию, показать явный статус вместо имитации поддержки.
