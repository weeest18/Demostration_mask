"""Reviewed business navigation metadata for generated database themes."""

from dataclasses import dataclass
from typing import Literal, Mapping

from garda_stand import model


Cardinality = Literal["one-to-one", "one-to-many", "many-to-one", "many-to-many"]
Direction = Literal["source-to-target", "target-to-source"]

PRODUCTION_GROUP_LABELS = {
    "workplaces": "Рабочие места",
    "vehicles-sales": "Автомобили и продажи",
    "service": "Сервис",
    "production": "Производство",
    "procurement": "Снабжение и склад",
    "support": "Поддержка",
}


@dataclass(frozen=True)
class EntityDefinition:
    key: str
    table_name: str
    label: str
    list_columns: tuple[str, ...]
    search_fields: tuple[str, ...]
    group_key: str = "entities"
    group_label: str = "Сущности"


@dataclass(frozen=True)
class RelationshipDefinition:
    key: str
    label: str
    source_table: str
    source_columns: tuple[str, ...]
    target_table: str
    target_columns: tuple[str, ...]
    cardinality: Cardinality
    optional: bool = False
    directions: tuple[Direction, ...] = ("source-to-target", "target-to-source")


@dataclass(frozen=True)
class OverviewSectionDefinition:
    key: str
    label: str
    entity_key: str
    sort_columns: tuple[tuple[str, str], ...]
    list_columns: tuple[str, ...]
    limit: int = 5


@dataclass(frozen=True)
class ThemeDefinition:
    key: str
    label: str
    description: str
    table_names: tuple[str, ...]
    entities: tuple[EntityDefinition, ...]
    relationships: tuple[RelationshipDefinition, ...]
    overview_sections: tuple[OverviewSectionDefinition, ...] = ()


def _entity(table_name: str, list_columns: tuple[str, ...], search_fields: tuple[str, ...] = (),
            group_key: str = "entities", group_label: str = "Сущности") -> EntityDefinition:
    table = model.TABLES[table_name]
    return EntityDefinition(
        key=table_name,
        table_name=table_name,
        label=table["comment"],
        list_columns=list_columns,
        search_fields=search_fields,
        group_key=group_key,
        group_label=group_label,
    )


def _relation(
    key: str,
    label: str,
    source_table: str,
    source_columns: tuple[str, ...],
    target_table: str,
    target_columns: tuple[str, ...],
    cardinality: Cardinality,
    optional: bool = False,
) -> RelationshipDefinition:
    return RelationshipDefinition(
        key=key,
        label=label,
        source_table=source_table,
        source_columns=source_columns,
        target_table=target_table,
        target_columns=target_columns,
        cardinality=cardinality,
        optional=optional,
    )


def _theme(
    key: str,
    entities: tuple[EntityDefinition, ...],
    relationships: tuple[RelationshipDefinition, ...],
    overview_sections: tuple[OverviewSectionDefinition, ...] = (),
) -> ThemeDefinition:
    label, description = model.THEMES[key]
    tables = tuple(name for name, spec in model.TABLES.items() if spec["theme"] == key)
    return ThemeDefinition(key, label, description, tables, entities, relationships, overview_sections)


def build_registry(definitions: tuple[ThemeDefinition, ...] | list[ThemeDefinition]) -> dict[str, ThemeDefinition]:
    """Validate and index theme definitions against the generator's schema model."""
    registry: dict[str, ThemeDefinition] = {}
    for theme in definitions:
        if theme.key in registry:
            raise ValueError(f"duplicate theme key: {theme.key}")
        if theme.key not in model.THEMES:
            raise ValueError(f"unknown theme key: {theme.key}")

        expected_tables = tuple(name for name, spec in model.TABLES.items() if spec["theme"] == theme.key)
        if theme.table_names != expected_tables:
            raise ValueError(f"theme table list does not match generator model: {theme.key}")

        entity_keys: set[str] = set()
        group_labels: dict[str, str] = {}
        allowed_groups = set(PRODUCTION_GROUP_LABELS) if theme.key == "manufacturing" else {"entities"}
        for entity in theme.entities:
            if entity.key in entity_keys:
                raise ValueError(f"duplicate entity key: {theme.key}.{entity.key}")
            entity_keys.add(entity.key)
            if entity.group_key not in allowed_groups or not entity.group_label:
                raise ValueError(f"unknown entity group: {theme.key}.{entity.key}")
            if theme.key == "manufacturing" and entity.group_label != PRODUCTION_GROUP_LABELS[entity.group_key]:
                raise ValueError(f"entity group label mismatch: {theme.key}.{entity.key}")
            previous_label = group_labels.setdefault(entity.group_key, entity.group_label)
            if previous_label != entity.group_label:
                raise ValueError(f"entity group label mismatch: {theme.key}.{entity.group_key}")
            if entity.table_name not in expected_tables:
                raise ValueError(f"unknown entity table: {theme.key}.{entity.table_name}")
            columns = {name for name, _ in model.TABLES[entity.table_name]["cols"]}
            if not set(entity.list_columns) <= columns:
                raise ValueError(f"unknown entity list column: {theme.key}.{entity.key}")
            if not set(entity.search_fields) <= columns:
                raise ValueError(f"unknown entity search column: {theme.key}.{entity.key}")

        overview_keys: set[str] = set()
        for section in theme.overview_sections:
            if section.key in overview_keys:
                raise ValueError(f"duplicate overview section key: {theme.key}.{section.key}")
            overview_keys.add(section.key)
            if section.entity_key not in entity_keys:
                raise ValueError(f"unknown overview entity: {theme.key}.{section.entity_key}")
            entity = next(item for item in theme.entities if item.key == section.entity_key)
            if not 1 <= section.limit <= 100:
                raise ValueError(f"invalid overview section limit: {theme.key}.{section.key}")
            if not section.sort_columns:
                raise ValueError(f"overview section needs sort columns: {theme.key}.{section.key}")
            columns = {name for name, _ in model.TABLES[entity.table_name]["cols"]}
            if not set(section.list_columns) <= columns:
                raise ValueError(f"unknown overview list column: {theme.key}.{section.key}")
            if any(column not in columns for column, _ in section.sort_columns):
                raise ValueError(f"unknown overview sort column: {theme.key}.{section.key}")
            if any(direction not in ("ASC", "DESC") for _, direction in section.sort_columns):
                raise ValueError(f"invalid overview sort direction: {theme.key}.{section.key}")

        relation_keys: set[str] = set()
        for relation in theme.relationships:
            if relation.key in relation_keys:
                raise ValueError(f"duplicate relationship key: {theme.key}.{relation.key}")
            relation_keys.add(relation.key)
            if relation.source_table not in expected_tables:
                raise ValueError(f"unknown relationship source table: {theme.key}.{relation.source_table}")
            if relation.target_table not in expected_tables:
                raise ValueError(f"unknown relationship target table: {theme.key}.{relation.target_table}")
            if not relation.source_columns or len(relation.source_columns) != len(relation.target_columns):
                raise ValueError(f"invalid relationship key columns: {theme.key}.{relation.key}")
            source_columns = {name for name, _ in model.TABLES[relation.source_table]["cols"]}
            target_columns = {name for name, _ in model.TABLES[relation.target_table]["cols"]}
            if not set(relation.source_columns) <= source_columns:
                raise ValueError(f"unknown source column: {theme.key}.{relation.key}")
            if not set(relation.target_columns) <= target_columns:
                raise ValueError(f"unknown target column: {theme.key}.{relation.key}")

        registry[theme.key] = theme

    return registry


_DEFINITIONS = (
    _theme(
        "manufacturing",
        entities=(
            _entity("customers", ("id", "last_name", "first_name", "middle_name", "city", "phone", "registered_at"), ("last_name", "phone", "email"), "workplaces", "Рабочие места"),
            _entity("employees", ("id", "last_name", "first_name", "middle_name", "department_id", "position_id", "hire_date"), ("last_name", "phone", "email"), "workplaces", "Рабочие места"),
            _entity("vehicles", ("id", "vin", "model_id", "trim_id", "production_year", "status"), ("vin",), "vehicles-sales", "Автомобили и продажи"),
            _entity("sales_orders", ("id", "customer_id", "dealer_id", "status_id", "created_at", "total"), ("id", "customer_id"), "vehicles-sales", "Автомобили и продажи"),
            _entity("dealers", ("id", "name", "inn", "city", "phone", "email"), ("name", "inn", "city"), "vehicles-sales", "Автомобили и продажи"),
            _entity("service_orders", ("id", "customer_id", "vehicle_id", "center_id", "status_id", "opened_at", "total_cost"), ("customer_id", "vehicle_id", "status_id"), "service", "Сервис"),
            _entity("service_appointments", ("id", "customer_id", "vehicle_id", "center_id", "scheduled_at", "phone"), ("customer_id", "vehicle_id"), "service", "Сервис"),
            _entity("service_centers", ("id", "name", "dealer_id", "city", "address", "phone"), ("name", "city"), "service", "Сервис"),
            _entity("production_orders", ("id", "plant_id", "model_id", "qty", "start_date", "end_date", "status"), ("plant_id", "model_id", "status"), "production", "Производство"),
            _entity("production_batches", ("id", "order_id", "line_id", "produced_at", "qty"), ("order_id", "line_id"), "production", "Производство"),
            _entity("production_lines", ("id", "plant_id", "name", "capacity_per_day"), ("plant_id", "name"), "production", "Производство"),
            _entity("suppliers", ("id", "name", "inn", "country_id", "phone", "email", "address"), ("name", "inn", "email"), "procurement", "Снабжение и склад"),
            _entity("purchase_orders", ("id", "supplier_id", "created_by", "created_at", "total", "status"), ("supplier_id", "created_by", "status"), "procurement", "Снабжение и склад"),
            _entity("parts", ("id", "sku", "name", "category_id", "supplier_id", "price"), ("sku", "name"), "procurement", "Снабжение и склад"),
            _entity("warehouses", ("id", "plant_id", "name", "city"), ("name", "city"), "procurement", "Снабжение и склад"),
            _entity("inventory", ("id", "warehouse_id", "part_id", "qty", "updated_at"), ("warehouse_id", "part_id"), "procurement", "Снабжение и склад"),
            _entity("inventory_movements", ("id", "part_id", "warehouse_id", "qty_delta", "ts", "employee_id", "doc_no"), ("part_id", "warehouse_id", "doc_no"), "procurement", "Снабжение и склад"),
            _entity("support_tickets", ("id", "customer_id", "category_id", "created_at", "channel", "subject", "status"), ("customer_id", "subject", "status"), "support", "Поддержка"),
            _entity("call_center_calls", ("id", "customer_id", "agent_id", "started_at", "duration_s", "transcript"), ("customer_id", "agent_id"), "support", "Поддержка"),
            _entity("mobile_app_users", ("id", "customer_id", "login", "email", "phone", "registered_at"), ("customer_id", "login", "email"), "support", "Поддержка"),
        ),
        relationships=(
            _relation("customers-passports", "Паспорт", "customers", ("id",), "customer_passports", ("customer_id",), "one-to-one"),
            _relation("customers-addresses", "Адреса", "customers", ("id",), "customer_addresses", ("customer_id",), "one-to-many"),
            _relation("customers-contacts", "Контакты", "customers", ("id",), "customer_contacts", ("customer_id",), "one-to-many"),
            _relation("customers-sales-orders", "Заказы на продажу", "customers", ("id",), "sales_orders", ("customer_id",), "one-to-many"),
            _relation("customers-sales-contracts", "Договоры купли-продажи", "customers", ("id",), "sales_contracts", ("customer_id",), "one-to-many"),
            _relation("customers-service-orders", "Заказ-наряды", "customers", ("id",), "service_orders", ("customer_id",), "one-to-many"),
            _relation("customers-service-appointments", "Записи на сервис", "customers", ("id",), "service_appointments", ("customer_id",), "one-to-many"),
            _relation("customers-support-tickets", "Обращения поддержки", "customers", ("id",), "support_tickets", ("customer_id",), "one-to-many"),
            _relation("customers-calls", "Звонки", "customers", ("id",), "call_center_calls", ("customer_id",), "one-to-many"),
            _relation("customers-mobile-app-users", "Мобильное приложение", "customers", ("id",), "mobile_app_users", ("customer_id",), "one-to-one"),
            _relation("employees-passports", "Паспорт", "employees", ("id",), "employee_passports", ("employee_id",), "one-to-one"),
            _relation("employees-payroll", "Расчётные листки", "employees", ("id",), "employee_payroll", ("employee_id",), "one-to-many"),
            _relation("employees-timesheets", "Табели", "employees", ("id",), "employee_timesheets", ("employee_id",), "one-to-many"),
            _relation("employees-shifts", "Назначения смен", "employees", ("id",), "shift_assignments", ("employee_id",), "one-to-many"),
            _relation("employees-service-works", "Работы механика", "employees", ("id",), "service_order_works", ("mechanic_id",), "one-to-many"),
            _relation("employees-purchase-orders", "Созданные закупки", "employees", ("id",), "purchase_orders", ("created_by",), "one-to-many"),
            _relation("employees-support-calls", "Звонки колл-центра", "employees", ("id",), "call_center_calls", ("agent_id",), "one-to-many"),
            _relation("employees-it-users", "Учётная запись ИТ", "employees", ("id",), "it_users", ("employee_id",), "one-to-one"),
            _relation("employees-accidents", "Несчастные случаи", "employees", ("id",), "work_accidents", ("employee_id",), "one-to-many"),
            _relation("vehicles-options", "Опции автомобиля", "vehicles", ("id",), "vehicle_options", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-sales-items", "Позиции продаж", "vehicles", ("id",), "sales_order_items", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-registrations", "Регистрационные данные", "vehicles", ("id",), "vehicle_registrations", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-insurance", "Страховые полисы", "vehicles", ("id",), "insurance_policies", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-warranty", "Гарантийные обращения", "vehicles", ("id",), "warranty_claims", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-service-orders", "Заказ-наряды", "vehicles", ("id",), "service_orders", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-appointments", "Записи на сервис", "vehicles", ("id",), "service_appointments", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-assembly-operations", "Операции сборки", "vehicles", ("id",), "assembly_operations", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-quality-inspections", "Контроль качества", "vehicles", ("id",), "quality_inspections", ("vehicle_id",), "one-to-many"),
            _relation("vehicles-shipments", "Состав отгрузок", "vehicles", ("id",), "shipment_items", ("vehicle_id",), "one-to-many", optional=True),
            _relation("vehicles-telematics", "Телематика", "vehicles", ("id",), "telematics_events", ("vehicle_id",), "one-to-many"),
            _relation("sales-orders-items", "Позиции заказа", "sales_orders", ("id",), "sales_order_items", ("order_id",), "one-to-many"),
            _relation("sales-items-vehicle", "Автомобиль", "sales_order_items", ("vehicle_id",), "vehicles", ("id",), "many-to-one"),
            _relation("sales-orders-customer", "Покупатель", "sales_orders", ("customer_id",), "customers", ("id",), "many-to-one"),
            _relation("sales-orders-dealer", "Дилер", "sales_orders", ("dealer_id",), "dealers", ("id",), "many-to-one"),
            _relation("sales-orders-contracts", "Договор", "sales_orders", ("id",), "sales_contracts", ("order_id",), "one-to-one"),
            _relation("contracts-payments", "Платежи", "sales_contracts", ("id",), "payments", ("contract_id",), "one-to-many"),
            _relation("dealers-employees", "Сотрудники дилера", "dealers", ("id",), "dealer_employees", ("dealer_id",), "one-to-many"),
            _relation("dealers-contracts", "Договоры дилера", "dealers", ("id",), "dealer_contracts", ("dealer_id",), "one-to-many"),
            _relation("dealers-service-centers", "Сервисные центры", "dealers", ("id",), "service_centers", ("dealer_id",), "one-to-many"),
            _relation("dealers-sales-orders", "Заказы продаж", "dealers", ("id",), "sales_orders", ("dealer_id",), "one-to-many"),
            _relation("dealers-shipments", "Отгрузки дилеру", "dealers", ("id",), "shipments", ("dealer_id",), "one-to-many"),
            _relation("service-centers-orders", "Заказ-наряды", "service_centers", ("id",), "service_orders", ("center_id",), "one-to-many"),
            _relation("service-centers-appointments", "Записи на сервис", "service_centers", ("id",), "service_appointments", ("center_id",), "one-to-many"),
            _relation("service-orders-works", "Работы", "service_orders", ("id",), "service_order_works", ("order_id",), "one-to-many"),
            _relation("service-orders-parts", "Запчасти", "service_orders", ("id",), "service_order_parts", ("order_id",), "one-to-many"),
            _relation("service-orders-history", "История статусов", "service_orders", ("id",), "service_order_status_history", ("order_id",), "one-to-many"),
            _relation("service-orders-diagnostics", "Диагностика", "service_orders", ("id",), "diagnostics_reports", ("order_id",), "one-to-many", optional=True),
            _relation("diagnostics-orders", "Заказ-наряд", "diagnostics_reports", ("order_id",), "service_orders", ("id",), "many-to-one", optional=True),
            _relation("status-history-old-status", "Предыдущий статус", "service_order_status_history", ("old_status_id",), "order_statuses", ("id",), "many-to-one", optional=True),
            _relation("shipment-items-vehicles", "Автомобиль в отгрузке", "shipment_items", ("vehicle_id",), "vehicles", ("id",), "many-to-one", optional=True),
            _relation("shipment-items-parts", "Деталь в отгрузке", "shipment_items", ("part_id",), "parts", ("id",), "many-to-one", optional=True),
            _relation("shipments-items", "Состав отгрузки", "shipments", ("id",), "shipment_items", ("shipment_id",), "one-to-many"),
            _relation("service-parts-part", "Деталь", "service_order_parts", ("part_id",), "parts", ("id",), "many-to-one"),
            _relation("production-orders-batches", "Партии", "production_orders", ("id",), "production_batches", ("order_id",), "one-to-many"),
            _relation("production-orders-plant", "Завод", "production_orders", ("plant_id",), "plants", ("id",), "many-to-one"),
            _relation("production-orders-model", "Модель автомобиля", "production_orders", ("model_id",), "vehicle_models", ("id",), "many-to-one"),
            _relation("production-batches-lines", "Производственная линия", "production_batches", ("line_id",), "production_lines", ("id",), "many-to-one"),
            _relation("production-lines-equipment", "Оборудование", "production_lines", ("id",), "equipment", ("line_id",), "one-to-many"),
            _relation("production-lines-shifts", "Смены", "production_lines", ("id",), "shifts", ("line_id",), "one-to-many"),
            _relation("production-lines-operations", "Сборочные операции", "production_lines", ("id",), "assembly_operations", ("line_id",), "one-to-many"),
            _relation("equipment-maintenance", "Обслуживание", "equipment", ("id",), "maintenance_logs", ("equipment_id",), "one-to-many"),
            _relation("equipment-readings", "Показания датчиков", "equipment", ("id",), "line_sensor_readings", ("equipment_id",), "one-to-many"),
            _relation("shifts-assignments", "Сотрудники смены", "shifts", ("id",), "shift_assignments", ("shift_id",), "one-to-many"),
            _relation("operations-vehicles", "Автомобиль", "assembly_operations", ("vehicle_id",), "vehicles", ("id",), "many-to-one"),
            _relation("inspections-vehicles", "Автомобиль", "quality_inspections", ("vehicle_id",), "vehicles", ("id",), "many-to-one"),
            _relation("inspections-defects", "Дефекты", "quality_inspections", ("id",), "defects", ("inspection_id",), "one-to-many"),
            _relation("suppliers-contacts", "Контакты", "suppliers", ("id",), "supplier_contacts", ("supplier_id",), "one-to-many"),
            _relation("suppliers-contracts", "Договоры", "suppliers", ("id",), "supplier_contracts", ("supplier_id",), "one-to-many"),
            _relation("suppliers-parts", "Номенклатура", "suppliers", ("id",), "parts", ("supplier_id",), "one-to-many"),
            _relation("suppliers-purchase-orders", "Заказы поставщикам", "suppliers", ("id",), "purchase_orders", ("supplier_id",), "one-to-many"),
            _relation("purchase-orders-items", "Позиции закупки", "purchase_orders", ("id",), "purchase_order_items", ("po_id",), "one-to-many"),
            _relation("purchase-items-parts", "Деталь", "purchase_order_items", ("part_id",), "parts", ("id",), "many-to-one"),
            _relation("parts-inventory", "Остатки", "parts", ("id",), "inventory", ("part_id",), "one-to-many"),
            _relation("parts-movements", "Движения склада", "parts", ("id",), "inventory_movements", ("part_id",), "one-to-many"),
            _relation("parts-bom", "Спецификации", "parts", ("id",), "bill_of_materials", ("part_id",), "one-to-many"),
            _relation("parts-shipment-items", "Отгрузки", "parts", ("id",), "shipment_items", ("part_id",), "one-to-many", optional=True),
            _relation("warehouses-inventory", "Остатки", "warehouses", ("id",), "inventory", ("warehouse_id",), "one-to-many"),
            _relation("warehouses-movements", "Движения", "warehouses", ("id",), "inventory_movements", ("warehouse_id",), "one-to-many"),
            _relation("warehouses-shipments", "Отгрузки", "warehouses", ("id",), "shipments", ("warehouse_id",), "one-to-many"),
            _relation("tickets-messages", "Сообщения", "support_tickets", ("id",), "ticket_messages", ("ticket_id",), "one-to-many"),
            _relation("mobile-users-sessions", "Сессии", "mobile_app_users", ("id",), "mobile_app_sessions", ("user_id",), "one-to-many"),
            _relation("mobile-users-customer", "Клиент", "mobile_app_users", ("customer_id",), "customers", ("id",), "many-to-one"),
            _relation("it-users-access-logs", "Журнал доступа", "it_users", ("id",), "access_logs", ("user_id",), "one-to-many"),
        ),
        overview_sections=(
            OverviewSectionDefinition("customers", "Клиенты", "customers", (("registered_at", "DESC"), ("id", "DESC")),
                                      ("id", "last_name", "first_name", "middle_name", "city", "phone")),
            OverviewSectionDefinition("employees", "Сотрудники", "employees", (("hire_date", "DESC"), ("id", "DESC")),
                                      ("id", "last_name", "first_name", "middle_name", "department_id", "position_id", "hire_date")),
            OverviewSectionDefinition("vehicles", "Автомобили", "vehicles", (("produced_at", "DESC"), ("id", "DESC")),
                                      ("id", "vin", "model_id", "trim_id", "production_year", "status")),
            OverviewSectionDefinition("sales_orders", "Продажи", "sales_orders", (("created_at", "DESC"), ("id", "DESC")),
                                      ("id", "customer_id", "dealer_id", "status_id", "total")),
            OverviewSectionDefinition("service_orders", "Сервис", "service_orders", (("opened_at", "DESC"), ("id", "DESC")),
                                      ("id", "customer_id", "vehicle_id", "status_id", "total_cost")),
            OverviewSectionDefinition("production_orders", "Производство", "production_orders", (("start_date", "DESC"), ("id", "DESC")),
                                      ("id", "plant_id", "model_id", "qty", "status")),
            OverviewSectionDefinition("purchase_orders", "Закупки", "purchase_orders", (("created_at", "DESC"), ("id", "DESC")),
                                      ("id", "supplier_id", "created_by", "total", "status")),
            OverviewSectionDefinition("support_tickets", "Поддержка", "support_tickets", (("created_at", "DESC"), ("id", "DESC")),
                                      ("id", "customer_id", "subject", "channel", "status")),
        ),
    ),
    _theme(
        "finance",
        entities=(
            _entity("fin_clients", ("id", "last_name", "first_name", "phone", "email", "risk_profile"), ("last_name", "phone", "email")),
            _entity("brokerage_accounts", ("id", "client_id", "contract_no", "account_code", "opened_at", "status"), ("client_id", "account_code")),
            _entity("trade_orders", ("id", "brokerage_account_id", "security_id", "side", "qty", "price", "ts", "status"), ("brokerage_account_id", "security_id")),
        ),
        relationships=(
            _relation("fin-clients-brokerage-accounts", "Брокерские счета", "fin_clients", ("id",), "brokerage_accounts", ("client_id",), "one-to-many"),
            _relation("brokerage-accounts-trade-orders", "Поручения на сделки", "brokerage_accounts", ("id",), "trade_orders", ("brokerage_account_id",), "one-to-many"),
            _relation("trade-orders-securities", "Ценная бумага", "trade_orders", ("security_id",), "securities", ("id",), "many-to-one"),
        ),
    ),
    _theme(
        "bank",
        entities=(
            _entity("bank_clients", ("id", "last_name", "first_name", "phone", "email", "segment", "risk_level"), ("last_name", "phone", "email")),
            _entity("bank_accounts", ("id", "client_id", "account_no", "currency", "balance", "status"), ("client_id", "account_no")),
            _entity("bank_cards", ("id", "account_id", "card_no", "expiry", "payment_system", "status"), ("account_id", "card_no")),
            _entity("card_transactions", ("id", "card_id", "ts", "amount", "currency", "merchant", "status"), ("card_id", "merchant")),
        ),
        relationships=(
            _relation("bank-clients-accounts", "Счета клиента", "bank_clients", ("id",), "bank_accounts", ("client_id",), "one-to-many"),
            _relation("bank-accounts-cards", "Карты счёта", "bank_accounts", ("id",), "bank_cards", ("account_id",), "one-to-many"),
            _relation("bank-cards-transactions", "Операции по карте", "bank_cards", ("id",), "card_transactions", ("card_id",), "one-to-many"),
        ),
    ),
    _theme(
        "ecommerce",
        entities=(
            _entity("shop_customers", ("id", "last_name", "first_name", "phone", "email", "city", "loyalty_level"), ("last_name", "phone", "email")),
            _entity("products", ("id", "sku", "name", "brand", "price", "category_id"), ("sku", "name", "brand")),
            _entity("carts", ("id", "customer_id", "created_at", "items_count", "total", "abandoned"), ("customer_id",)),
            _entity("cart_items", ("id", "cart_id", "product_id", "qty", "price"), ("cart_id", "product_id")),
            _entity("shop_orders", ("id", "customer_id", "created_at", "status_id", "items_total", "discount", "total"), ("customer_id", "status_id")),
            _entity("shop_order_items", ("id", "order_id", "product_id", "seller_id", "qty", "price", "amount"), ("order_id", "product_id")),
        ),
        relationships=(
            _relation("carts-customers", "Покупатель", "carts", ("customer_id",), "shop_customers", ("id",), "many-to-one"),
            _relation("carts-items", "Позиции корзины", "carts", ("id",), "cart_items", ("cart_id",), "one-to-many"),
            _relation("cart-items-products", "Товар", "cart_items", ("product_id",), "products", ("id",), "many-to-one"),
            _relation("orders-items", "Позиции заказа", "shop_orders", ("id",), "shop_order_items", ("order_id",), "one-to-many"),
            _relation("order-items-products", "Товар", "shop_order_items", ("product_id",), "products", ("id",), "many-to-one"),
            _relation("orders-customers", "Покупатель", "shop_orders", ("customer_id",), "shop_customers", ("id",), "many-to-one"),
            _relation("orders-pickup-points", "Пункт выдачи", "shop_orders", ("pickup_point_id",), "pickup_points", ("id",), "many-to-one", optional=True),
        ),
    ),
)

_REGISTRY: Mapping[str, ThemeDefinition] = build_registry(_DEFINITIONS)


def list_themes() -> tuple[ThemeDefinition, ...]:
    return tuple(_REGISTRY.values())


def get_theme(theme_key: str) -> ThemeDefinition:
    try:
        return _REGISTRY[theme_key]
    except KeyError:
        raise KeyError(f"unknown theme: {theme_key}") from None


def list_theme_tables(theme_key: str) -> tuple[str, ...]:
    return get_theme(theme_key).table_names


def list_entities(theme_key: str) -> tuple[EntityDefinition, ...]:
    return get_theme(theme_key).entities


def get_entity(theme_key: str, entity_key: str) -> EntityDefinition:
    theme = get_theme(theme_key)
    for entity in theme.entities:
        if entity.key == entity_key:
            return entity
    raise KeyError(f"unknown entity: {theme_key}.{entity_key}")
