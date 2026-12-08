"""Reviewed business navigation metadata for generated database themes."""

from dataclasses import dataclass
from typing import Literal, Mapping

from garda_stand import model


Cardinality = Literal["one-to-one", "one-to-many", "many-to-one", "many-to-many"]
Direction = Literal["source-to-target", "target-to-source"]


@dataclass(frozen=True)
class EntityDefinition:
    key: str
    table_name: str
    label: str
    list_columns: tuple[str, ...]
    search_fields: tuple[str, ...]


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
class ThemeDefinition:
    key: str
    label: str
    description: str
    table_names: tuple[str, ...]
    entities: tuple[EntityDefinition, ...]
    relationships: tuple[RelationshipDefinition, ...]


def _entity(table_name: str, list_columns: tuple[str, ...], search_fields: tuple[str, ...] = ()) -> EntityDefinition:
    table = model.TABLES[table_name]
    return EntityDefinition(
        key=table_name,
        table_name=table_name,
        label=table["comment"],
        list_columns=list_columns,
        search_fields=search_fields,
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
) -> ThemeDefinition:
    label, description = model.THEMES[key]
    tables = tuple(name for name, spec in model.TABLES.items() if spec["theme"] == key)
    return ThemeDefinition(key, label, description, tables, entities, relationships)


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
        for entity in theme.entities:
            if entity.key in entity_keys:
                raise ValueError(f"duplicate entity key: {theme.key}.{entity.key}")
            entity_keys.add(entity.key)
            if entity.table_name not in expected_tables:
                raise ValueError(f"unknown entity table: {theme.key}.{entity.table_name}")
            columns = {name for name, _ in model.TABLES[entity.table_name]["cols"]}
            if not set(entity.list_columns) <= columns:
                raise ValueError(f"unknown entity list column: {theme.key}.{entity.key}")
            if not set(entity.search_fields) <= columns:
                raise ValueError(f"unknown entity search column: {theme.key}.{entity.key}")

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
            _entity("sales_orders", ("id", "customer_id", "dealer_id", "status_id", "created_at", "total"), ("id", "customer_id")),
            _entity("sales_order_items", ("id", "order_id", "vehicle_id", "trim_id", "price", "discount"), ("order_id", "vehicle_id")),
            _entity("vehicles", ("id", "vin", "model_id", "trim_id", "color_id"), ("vin",)),
        ),
        relationships=(
            _relation("sales-orders-items", "Позиции заказа", "sales_orders", ("id",), "sales_order_items", ("order_id",), "one-to-many"),
            _relation("sales-items-vehicle", "Автомобиль", "sales_order_items", ("vehicle_id",), "vehicles", ("id",), "many-to-one"),
            _relation("sales-orders-customer", "Покупатель", "sales_orders", ("customer_id",), "customers", ("id",), "many-to-one"),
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
