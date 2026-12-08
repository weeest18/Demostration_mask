"""Read-only queries for theme entities, generated tables, links, and comparisons."""

from contextlib import contextmanager
from typing import Any

from garda_stand_native.demo import db_access, theme_registry


MAX_TABLE_PAGE = 200
MAX_ENTITY_PAGE = 100


class RepositoryError(ValueError):
    pass


class MissingTable(RepositoryError):
    pass


class UnsupportedTable(RepositoryError):
    pass


def _safe_error(error: Exception) -> str:
    if isinstance(error, MissingTable):
        return "Таблица отсутствует в этой базе"
    if isinstance(error, UnsupportedTable):
        return str(error)
    name = type(error).__name__.lower()
    if "timeout" in name or name == "querycanceled":
        return "Превышено время ожидания ответа базы данных"
    if "operationalerror" in name or "interfaceerror" in name or "connection" in name:
        return "Не удалось подключиться к базе данных"
    if "missing secret environment variable" in str(error).lower():
        return "Не настроен секрет подключения к базе данных"
    return "Не удалось получить данные из базы"


def _limit(value: Any, maximum: int) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise ValueError("page limit must be an integer") from None
    if not 1 <= value <= maximum:
        raise ValueError(f"page limit must be between 1 and {maximum}")
    return value


def _key_tuple(value: Any, key_columns: tuple[str, ...]) -> tuple[Any, ...]:
    if isinstance(value, (tuple, list)):
        result = tuple(value)
    else:
        result = (value,)
    if len(result) != len(key_columns):
        raise ValueError("record key does not match table key")
    return result


def _theme_table_names(theme_key: str) -> set[str]:
    return set(theme_registry.list_theme_tables(theme_key))


def _read_table_metadata(db, theme_key: str, table: str) -> tuple[list[dict[str, Any]], tuple[str, ...]]:
    if table not in _theme_table_names(theme_key):
        raise ValueError(f"unknown table for theme {theme_key}: {table}")
    available = {item["name"] for item in db.tables()}
    if table not in available:
        raise MissingTable(f"table is missing: {table}")

    columns = db.columns(table)
    names = {column["name"] for column in columns}
    key_columns = tuple(db.primary_key(table))
    if not key_columns and "id" in names:
        key_columns = ("id",)
    if not key_columns:
        raise UnsupportedTable(f"table has no stable key: {table}")
    if not set(key_columns) <= names:
        raise UnsupportedTable(f"table key columns are missing: {table}")

    try:
        catalog = db.pii_catalog().get(db.norm(table), {})
    except Exception:
        catalog = {}
    result = []
    for column in columns:
        pii = catalog.get(db.norm(column["name"])) or catalog.get(column["name"])
        result.append({
            "name": column["name"],
            "type": column.get("type", ""),
            "comment": column.get("comment", ""),
            "pii": pii[0] if pii else None,
            "pii_category": pii[0] if pii else None,
            "pii_detail": pii[1] if pii else "",
        })
    return result, key_columns


def _row_dicts(columns: list[str], rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    return [dict(zip(columns, row)) for row in rows]


def _page(db, table: str, columns: list[str], key_columns: tuple[str, ...], rows: list[tuple[Any, ...]], limit: int,
          column_metadata: list[dict[str, Any]]) -> dict[str, Any]:
    values = _row_dicts(columns, rows)
    next_cursor = None
    if len(values) == limit:
        next_cursor = [values[-1][column] for column in key_columns]
    return {
        "table": table,
        "columns": column_metadata,
        "key_columns": list(key_columns),
        "rows": values,
        "next": next_cursor,
    }


@contextmanager
def _open(theme_key: str, side: str):
    db = db_access.open_connection(theme_key, side)
    try:
        yield db
    finally:
        db.close()


def list_entity_rows(theme_key: str, side: str, entity_key: str, query: str = "", after=None, limit: int = 25):
    entity = theme_registry.get_entity(theme_key, entity_key)
    limit = _limit(limit, MAX_ENTITY_PAGE)
    with _open(theme_key, side) as db:
        columns_meta, key_columns = _read_table_metadata(db, theme_key, entity.table_name)
        if query and not entity.search_fields:
            raise ValueError(f"search is not configured for entity: {entity_key}")
        selected = tuple(dict.fromkeys((*entity.list_columns, *key_columns)))
        _, rows = db.filtered_page(
            entity.table_name,
            selected,
            key_columns,
            search_fields=entity.search_fields,
            query=query or None,
            after=_key_tuple(after, key_columns) if after is not None else None,
            n=limit,
        )
        return _page(db, entity.table_name, list(selected), key_columns, rows, limit, columns_meta)


def _get_record(db, theme_key: str, table: str, key) -> dict[str, Any] | None:
    columns_meta, key_columns = _read_table_metadata(db, theme_key, table)
    names = [column["name"] for column in columns_meta]
    key_values = _key_tuple(key, key_columns)
    _, rows = db.by_keys(table, names, key_columns, [key_values])
    if not rows:
        return None
    return {
        "table": table,
        "key_columns": list(key_columns),
        "key": list(key_values),
        "columns": columns_meta,
        "values": dict(zip(names, rows[0])),
    }


def get_entity_record(theme_key: str, side: str, entity_key: str, key):
    entity = theme_registry.get_entity(theme_key, entity_key)
    with _open(theme_key, side) as db:
        return _get_record(db, theme_key, entity.table_name, key)


def list_related(theme_key: str, side: str, relationship_key: str, direction: str, source_key, after=None, limit: int = 25):
    theme = theme_registry.get_theme(theme_key)
    relation = next((item for item in theme.relationships if item.key == relationship_key), None)
    if relation is None:
        raise KeyError(f"unknown relationship: {theme_key}.{relationship_key}")
    if direction not in relation.directions:
        raise ValueError("relationship direction is not enabled")
    limit = _limit(limit, MAX_TABLE_PAGE)

    if direction == "source-to-target":
        filter_columns = relation.target_columns
        table = relation.target_table
        source_columns = relation.source_columns
    else:
        filter_columns = relation.source_columns
        table = relation.source_table
        source_columns = relation.target_columns
    values = _key_tuple(source_key, source_columns)
    if relation.optional and any(value is None for value in values):
        return {"table": table, "columns": [], "key_columns": [], "rows": [], "next": None}

    with _open(theme_key, side) as db:
        columns_meta, key_columns = _read_table_metadata(db, theme_key, table)
        names = [column["name"] for column in columns_meta]
        _, rows = db.filtered_page(
            table,
            names,
            key_columns,
            filters=tuple(zip(filter_columns, values)),
            after=_key_tuple(after, key_columns) if after is not None else None,
            n=limit,
        )
        return _page(db, table, names, key_columns, rows, limit, columns_meta)


def list_tables(theme_key: str, side: str) -> list[dict[str, Any]]:
    theme = theme_registry.get_theme(theme_key)
    with _open(theme_key, side) as db:
        discovered = {item["name"]: item for item in db.tables()}
        return [
            {
                "name": name,
                "comment": discovered[name].get("comment", "") if name in discovered else "",
                "rows": discovered[name].get("rows") if name in discovered else None,
                "available": name in discovered,
            }
            for name in theme.table_names
        ]


def get_table_page(theme_key: str, side: str, table: str, after=None, limit: int = 25):
    limit = _limit(limit, MAX_TABLE_PAGE)
    with _open(theme_key, side) as db:
        columns_meta, key_columns = _read_table_metadata(db, theme_key, table)
        names = [column["name"] for column in columns_meta]
        _, rows = db.page(
            table,
            names,
            key_columns,
            _key_tuple(after, key_columns) if after is not None else None,
            limit,
        )
        return _page(db, table, names, key_columns, rows, limit, columns_meta)


def get_table_record(theme_key: str, side: str, table: str, key):
    with _open(theme_key, side) as db:
        return _get_record(db, theme_key, table, key)


def _inspect_side(theme_key: str, side: str, table: str, key):
    try:
        with _open(theme_key, side) as db:
            columns_meta, key_columns = _read_table_metadata(db, theme_key, table)
            names = [column["name"] for column in columns_meta]
            key_values = _key_tuple(key, key_columns)
            _, rows = db.by_keys(table, names, key_columns, [key_values])
            record = None if not rows else {
                "table": table,
                "key_columns": list(key_columns),
                "key": list(key_values),
                "columns": columns_meta,
                "values": dict(zip(names, rows[0])),
            }
            return {"columns": columns_meta, "key_columns": key_columns, "names": names, "record": record}
    except Exception as error:
        return {"error": _safe_error(error)}


def compare_record(theme_key: str, entity_or_table: str, key):
    theme = theme_registry.get_theme(theme_key)
    try:
        table = theme_registry.get_entity(theme_key, entity_or_table).table_name
    except KeyError:
        if entity_or_table not in theme.table_names:
            raise ValueError(f"unknown table or entity for theme {theme_key}: {entity_or_table}") from None
        table = entity_or_table

    # Every generator-declared theme table has a stable logical id key.
    key_values = _key_tuple(key, ("id",))
    original = _inspect_side(theme_key, "original", table, key_values)
    masked = _inspect_side(theme_key, "masked", table, key_values)
    errors = {side: result["error"] for side, result in (("original", original), ("masked", masked)) if "error" in result}
    if errors:
        original_record = original.get("record")
        masked_record = masked.get("record")
        missing = "original" if "original" in errors else "masked" if "masked" in errors else None
        return {"status": "partial", "table": table, "original": original_record, "masked": masked_record,
                "missing": missing, "errors": errors}

    original_names, masked_names = set(original["names"]), set(masked["names"])
    schema_mismatch = {
        "original": {"missing_columns": sorted(masked_names - original_names)},
        "masked": {"missing_columns": sorted(original_names - masked_names)},
    }
    key_compatible = original["key_columns"] == masked["key_columns"]
    types_original = {column["name"]: column["type"].strip().lower() for column in original["columns"]}
    types_masked = {column["name"]: column["type"].strip().lower() for column in masked["columns"]}
    type_mismatch = {name: (types_original[name], types_masked[name]) for name in original_names & masked_names
                     if types_original[name] != types_masked[name]}
    if not key_compatible or schema_mismatch["original"]["missing_columns"] or schema_mismatch["masked"]["missing_columns"] or type_mismatch:
        schema_mismatch["type_mismatch"] = type_mismatch
        return {"status": "incompatible", "table": table, "original": None, "masked": None,
                "missing": None, "errors": {}, "schema_mismatch": schema_mismatch}

    original_record = original["record"]
    masked_record = masked["record"]
    missing = "original" if original_record is None else "masked" if masked_record is None else None
    changed = []
    if original_record is not None and masked_record is not None:
        changed = [name for name in original_record["values"] if original_record["values"][name] != masked_record["values"].get(name)]
    return {"status": "partial" if missing else "ok", "table": table, "original": original_record,
            "masked": masked_record, "missing": missing, "changed_columns": changed, "errors": {}}


def get_theme_overview(theme_key: str, side: str, section_key: str | None = None) -> dict[str, Any]:
    """Return independently bounded overview sections configured for a theme."""
    theme = theme_registry.get_theme(theme_key)
    definitions = theme.overview_sections
    if section_key is not None:
        definitions = tuple(section for section in definitions if section.key == section_key)
        if not definitions:
            raise ValueError(f"unknown overview section: {theme_key}.{section_key}")
    sections: list[dict[str, Any]] = []
    for definition in definitions:
        entity = theme_registry.get_entity(theme_key, definition.entity_key)
        table = entity.table_name
        result: dict[str, Any] = {
            "key": definition.key,
            "label": definition.label,
            "entity_key": entity.key,
            "table": table,
            "columns": [],
            "rows": [],
            "error": None,
        }
        try:
            with _open(theme_key, side) as db:
                columns_meta, key_columns = _read_table_metadata(db, theme_key, table)
                selected = tuple(dict.fromkeys((*definition.list_columns, *key_columns)))
                _, rows = db.filtered_page(
                    table,
                    selected,
                    key_columns,
                    n=definition.limit,
                    order_by=definition.sort_columns,
                )
                result["columns"] = [column for column in columns_meta if column["name"] in definition.list_columns]
                result["rows"] = _row_dicts(list(selected), rows)
        except Exception as error:
            result["error"] = _safe_error(error)
        sections.append(result)
    return {"theme": theme.key, "side": side, "sections": sections}
