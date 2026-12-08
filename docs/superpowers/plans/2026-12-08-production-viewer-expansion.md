# Production Viewer Expansion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Вернуть информативный обзор производства и добавить сгруппированные бизнес-разделы по основным процессам, сохранив полный raw-table browser для всех 119 таблиц.

**Architecture:** Расширить существующий `ThemeDefinition` реестром группированных корневых сущностей, сквозными проверенными связями и конфигурацией последних записей. Добавить сортируемый bounded-read в общий dialect `Db` и частичный overview repository/API; подключить их к существующему UI-паттерну без CSS-изменений. Общий список таблиц, pair switching, read-only ограничения и остальные три тематики остаются неизменными.

**Tech Stack:** Python 3.12, `unittest`, текущие dialect adapters для шести СУБД, stdlib HTTP API, vanilla JavaScript в `garda_stand_native/demo/static/index.html`.

**Spec:** `docs/superpowers/specs/2026-12-08-production-viewer-expansion-design.md`

## Global Constraints

- Реализовать production-сущности в группах: «Рабочие места», «Автомобили и продажи», «Сервис», «Производство», «Снабжение и склад», «Поддержка».
- Overview production содержит ровно 8 блоков максимум по 5 строк: `customers`, `employees`, `vehicles`, `sales_orders`, `service_orders`, `production_orders`, `purchase_orders`, `support_tickets`.
- В каждой секции используются указанные в спецификации business sort field DESC с `id DESC` tie-breaker; overview загружает только 5 строк, не всю таблицу.
- Все 119 production tables остаются в raw-table browser; справочные таблицы не становятся самостоятельными пунктами бизнес-навигации.
- Relations задаются явно по source/target columns, cardinality и optionality, проверяются против `model.TABLES`; не угадывать по названиям полей.
- Сохранять связи только при наличии прямого/вычисленного по модели соответствия. Для операций сборки и проверок качества проходить через автомобиль, а не создавать ложное прямое отношение.
- Read-only, параметризованные значения, allow-listed identifiers, PII labels, безопасные ошибки и селектор source/masked остаются включёнными.
- Не менять CSS/style block, существующие компоненты, генератор, Dockerfile/Compose/GHCR workflow и поведение Finance/Bank/E-commerce.
- Тесты БД реальные не запускать без пользователя; автоматизировать фейковыми адаптерами и оставить live validation пользователю.

## Review Focus

- В overview sort key отсутствует/переименован в schema → registry build должен отвергнуть определение до SQL. (Задача 1)
- Несколько записей имеют одинаковую дату → порядок результата остаётся детерминированным по `id DESC`. (Задачи 2–3)
- Одна overview table пуста, отсутствует или запрос падает → остальные блоки сохраняются, ошибка изолирована этой секцией. (Задача 3)
- Relationship имеет nullable FK или является только косвенным → `NULL` даёт пустое состояние, косвенная связь ведёт через общую сущность, не фальшивый edge. (Задача 1)
- Переключение БД во время overview/entity page → остаётся та же тема/страница; UI не показывает rows предыдущей стороны после смены active connection. (Задача 5)

---

### Task 1: Registry групп и расширение production entities/relations

**Files:**
- Modify: `garda_stand_native/demo/theme_registry.py`
- Test: `tests/test_native_theme_registry.py`
- Reference: `garda_stand/model.py`

**Interfaces:**
- Add `group_key` and `group_label` to `EntityDefinition`.
- Add immutable `OverviewSectionDefinition(key, label, entity_key, sort_columns, list_columns, limit=5)` and `overview_sections` to `ThemeDefinition`.
- Sort keys are explicit ordered tuples: `((business_date_column, "DESC"), ("id", "DESC"))`.
- Existing `build_registry(...)` validates entity `group_key`, list/search fields, overview `entity_key`, `sort_columns`, and `list_columns` against generator `TABLES`/columns.

- [x] **Step 1: Add failing registry tests** asserting exact production root entities and groups:
  - `customers`, `employees` in «Рабочие места».
  - `vehicles`, `sales_orders`, `dealers` in «Автомобили и продажи».
  - `service_orders`, `service_appointments`, `service_centers` in «Сервис».
  - `production_orders`, `production_batches`, `production_lines` in «Производство».
  - `suppliers`, `purchase_orders`, `parts`, `warehouses`, `inventory`, `inventory_movements` in «Снабжение и склад».
  - `support_tickets`, `call_center_calls`, `mobile_app_users` in «Поддержка».
- [x] **Step 2: Add failing overview tests** for the exact eight overview records, `limit == 5`, and sort fields:
  - customers `registered_at DESC, id DESC`;
  - employees `hire_date DESC, id DESC`;
  - vehicles `produced_at DESC, id DESC`;
  - sales orders `created_at DESC, id DESC`;
  - service orders `opened_at DESC, id DESC`;
  - production orders `start_date DESC, id DESC`;
  - purchase orders `created_at DESC, id DESC`;
  - support tickets `created_at DESC, id DESC`.
- [x] **Step 3: Test key relationship paths and truthful graph edges**: customer→sales order→sales items→vehicle; sales order→sales contract→payments; customer/vehicle→service order→works/parts/status history; production order→batches→line; line→assembly operations→vehicle→quality inspections→defects; supplier→purchase order→items→parts; parts/warehouse→inventory/movements; support ticket→messages. Test that service appointment→service order and assembly operations→quality inspections are not declared as direct links.
- [x] **Step 4: Run `python -m unittest tests.test_native_theme_registry -v`** and confirm the new cases fail against the current three-entity registry.
- [x] **Step 5: Extend the production registry** with the specified groups, actual generator list/search fields, explicit verified relationships, and the eight overview section definitions. Leave Finance/Bank/E-commerce definitions unchanged.
- [x] **Step 6: Run `python -m unittest tests.test_native_theme_registry -v`** and confirm registry, field, sort-key and relationship tests pass.

### Task 2: Stable descending bounded reads for overview

**Files:**
- Modify: `garda_stand/dialects.py`
- Test: `tests/test_native_repository.py`
- Use: existing `Db.filtered_page(...)` and six-dialect bind/identifier helpers.

**Interfaces:**
- Extend `Db.filtered_page(self, t, cols, key_cols, filters=(), search_fields=(), query=None, after=None, n=25, order_by=None)`; default `order_by=None` preserves the existing ascending primary-key behavior byte-for-byte where practical.
- `order_by` is a validated tuple of `(column, "ASC" | "DESC")`; values remain bound parameters, identifiers are quoted by the dialect.
- When a cursor is supplied, use lexicographic predicates with the correct comparator for each ordering direction; invalid cursor arity or direction raises `ValueError` before execution.

- [x] **Step 1: Add failing dialect tests** for sort columns ordered `created_at DESC, id DESC`, duplicate timestamp tie-break by id, per-column ASC/DESC lexicographic cursor parameters, invalid direction, invalid cursor arity, injection-like identifier rejection by the caller/registry, and bound filter values. Run these against all six dialect branches using captured SQL.
- [x] **Step 2: Run `python -m unittest tests.test_native_repository.FilteredPageSqlTests -v`** and confirm the tests fail before implementation.
- [x] **Step 3: Implement order-aware `filtered_page`** with a backward-compatible default sort; validate directions against the allowed enum and keep all data values bound.
- [x] **Step 4: Run `python -m unittest tests.test_native_repository.FilteredPageSqlTests -v`** and confirm all six dialect SQL cases pass.

### Task 3: Partial production overview repository and API

**Files:**
- Modify: `garda_stand_native/demo/repository.py`
- Modify: `garda_stand_native/demo/server.py`
- Tests: `tests/test_native_repository.py`, `tests/test_native_api.py`

**Interfaces:**
- Add `get_theme_overview(theme_key: str, side: str, section_key: str | None = None) -> dict` returning `{"theme": ..., "sections": [{"key", "label", "entity_key", "table", "columns", "rows", "error"}]}`. Production sections execute independently; use `filtered_page(..., order_by=section.sort_columns, n=5)` for each. If `section_key` is provided, load only that configured section; reject unknown keys.
- Add API `GET /api/overview?theme=manufacturing&side=original|masked[&section=<key>]`; whole-theme configuration error is a client/gateway failure, one section query error stays inside that section.
- Other themes return an empty section list plus connection/theme metadata; their existing overview view is preserved.

- [ ] **Step 1: Add failing repository tests** for each of the 8 exact sections, 5-row limit, descending date then descending id, empty section, missing table, a simulated timeout for one section while other sections still return, independent source/masked results, and one-section retry selection.
- [ ] **Step 2: Run the targeted `RepositoryTests` for overview** and confirm they fail because `get_theme_overview` is absent.
- [ ] **Step 3: Implement `get_theme_overview`** reading each section only via validated registry fields and bounded reads; sanitize error text and keep individual section statuses.
- [ ] **Step 4: Add failing API tests** for selected theme/side, invalid theme/side, per-section error preservation, and absence of any secret/database exception string in JSON.
- [ ] **Step 5: Run the targeted overview API tests** and confirm the route is missing.
- [ ] **Step 6: Add `overview` API route** with parameter validation and repository call; run its targeted tests to green.

### Task 4: Grouped production navigation and informative overview UI

**Files:**
- Modify: `garda_stand_native/demo/static/index.html`
- Test: existing backend registry/API suite; manual browser checklist documented for user.

**Interfaces:**
- `drawNav` groups entities using `group_key/group_label`; entities without a group use the existing general entities group.
- Production `PAGES.overview` calls `/api/overview?theme=manufacturing&side=<active>` and renders its eight independent sections using `dataTable`, `loading`, `errorBox`, existing class names, and a “Все записи” link to `#/entities/<entity_key>`.
- Each entity list/card remains on current API routes; only the entity nav metadata and production overview contents change.

- [x] **Step 1: Build a manual browser checklist** for the 8 overview panels, all six groups, search and pagination for each root, representative relationship paths, switching original/masked on overview/list/card, and empty/section-error retry. Browser/database live acceptance is performed by the user on their configured pairs.
- [x] **Step 2: Capture the current `<style>` block SHA-256** and store it in the ledger before editing UI code.
- [x] **Step 3: Update `drawNav`** to group entities in registry order while leaving the common «Данные» group and all-table browser available.
- [x] **Step 4: Update production `PAGES.overview`** to request/render partial sections, expose per-section retry, and navigate to the correct entity on both row click and «Все записи». Keep non-production overview behavior intact.
- [x] **Step 5: Verify source switching increments UI request token before old responses can paint; preserve production theme and current route.**
- [x] **Step 6: Extract inline JavaScript to a temporary file and run `node --check`; confirm CSS hash exactly matches the baseline.**

### Task 5: Compatibility, full verification, and handoff

**Files:**
- Modify: `garda_stand_native/README.md` — document the restored production groups and overview behavior.
- Tests: `tests/test_native_theme_registry.py`, `tests/test_native_repository.py`, `tests/test_native_api.py`.

- [x] **Step 1: Add regression assertions** that all 119 manufacturing tables remain in `list_theme_tables`, and Finance/Bank/E-commerce registry entries remain unchanged.
- [x] **Step 2: Run `python -m unittest discover -s tests -v`** and confirm the full suite passes.
- [x] **Step 3: Compile changed Python modules** with `python -m py_compile` and run `node --check` on the extracted UI script.
- [x] **Step 4: Check the `<style>` checksum against Task 4 baseline**, confirm no DB credentials/config are staged, and verify Dockerfile/Compose/workflow files are untouched.
- [x] **Step 5: Update README** with the new production overview/groups; clearly state that the user should run the live production test-pair checklist because no database credentials are accessed during this implementation.
