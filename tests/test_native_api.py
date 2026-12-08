import io
import json
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from garda_stand_native.demo import repository, server


EXAMPLE_CONFIG = Path("garda_stand_native/demo/connections.example.json")


class FakeDb:
    def __init__(self, fail_query=None):
        self.fail_query = fail_query
        self.closed = False

    def q(self, sql, params=None):
        if self.fail_query:
            raise self.fail_query
        return ["1"], [(1,)]

    def close(self):
        self.closed = True


class NativeApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with EXAMPLE_CONFIG.open(encoding="utf-8") as file:
            server.configure_theme_config(json.load(file))

    def test_themes_route_returns_all_four_themes(self):
        result = server.ROUTES["themes"]({})
        self.assertEqual({theme["key"] for theme in result}, {"manufacturing", "finance", "bank", "ecommerce"})

    def test_entities_route_returns_selected_theme_entities(self):
        result = server.ROUTES["entities"]({"theme": "ecommerce"})
        self.assertTrue(result)
        self.assertTrue(all(item["table_name"] in {"shop_orders", "shop_order_items", "products", "carts", "cart_items", "shop_customers"}
                            for item in result))

    def test_production_entities_include_sidebar_group_metadata(self):
        entities = server.ROUTES["entities"]({"theme": "manufacturing"})
        groups = {(item["group_key"], item["group_label"]) for item in entities}
        self.assertEqual(groups, {
            ("workplaces", "Рабочие места"), ("vehicles-sales", "Автомобили и продажи"),
            ("service", "Сервис"), ("production", "Производство"),
            ("procurement", "Снабжение и склад"), ("support", "Поддержка"),
        })

    def test_relationships_route_returns_explicit_theme_metadata(self):
        result = server.ROUTES["relationships"]({"theme": "ecommerce"})
        self.assertTrue(result)
        self.assertTrue(all({"source_table", "source_columns", "target_table", "target_columns", "cardinality", "optional", "directions"} <= set(item)
                            for item in result))
        self.assertTrue(any(item["source_table"] == "shop_orders" and item["target_table"] == "shop_order_items"
                            for item in result))

    def test_unknown_theme_returns_client_error(self):
        with self.assertRaises(server.ApiError) as raised:
            server.ROUTES["entities"]({"theme": "unknown"})
        self.assertEqual(raised.exception.status, 400)

    def test_unknown_entity_returns_client_error(self):
        with self.assertRaises(server.ApiError) as raised:
            server.ROUTES["entity-rows"]({"theme": "ecommerce", "side": "original", "entity": "missing"})
        self.assertEqual(raised.exception.status, 400)

    def test_malformed_record_key_is_a_client_error(self):
        with patch.object(repository, "get_entity_record", side_effect=ValueError("record key does not match table key")):
            with self.assertRaises(server.ApiError) as raised:
                server.ROUTES["entity-record"]({"theme": "ecommerce", "side": "original", "entity": "shop_orders", "key": "[1,2]"})
        self.assertEqual(raised.exception.status, 400)

    def test_entity_record_missing_on_selected_side_returns_explicit_not_found(self):
        with patch.object(repository, "get_entity_record", return_value=None):
            with self.assertRaises(server.ApiError) as raised:
                server.ROUTES["entity-record"]({"theme": "ecommerce", "side": "masked", "entity": "shop_orders", "key": "[123]"})
        self.assertEqual(raised.exception.status, 404)
        self.assertIn("Запись не найдена", raised.exception.msg)

    def test_compare_key_arity_is_rejected_before_connection(self):
        class MetadataDb:
            def tables(self):
                return [{"name": "shop_orders", "rows": 1, "comment": ""}]

            def columns(self, table):
                return [{"name": "id", "type": "bigint", "comment": ""}]

            def primary_key(self, table):
                return ["id"]

            def norm(self, name):
                return name

            def pii_catalog(self):
                return {}

            def by_keys(self, table, columns, key_columns, keys):
                return columns, []

            def close(self):
                pass

        with patch.object(server.db_access, "open_connection", return_value=MetadataDb()) as connect:
            with self.assertRaises(server.ApiError) as raised:
                server.ROUTES["compare"]({"theme": "ecommerce", "entity": "shop_orders", "key": "[1,2]"})
        self.assertEqual(raised.exception.status, 400)
        connect.assert_not_called()

    def test_table_missing_returns_not_found(self):
        with patch.object(repository, "get_table_page", side_effect=repository.MissingTable("table is missing")):
            with self.assertRaises(server.ApiError) as raised:
                server.ROUTES["table-page"]({"theme": "ecommerce", "side": "masked", "table": "products"})
        self.assertEqual(raised.exception.status, 404)

    def test_production_overview_route_validates_theme_side_and_preserves_partial_sections(self):
        expected = {"theme": "manufacturing", "side": "original", "sections": [
            {"key": "customers", "rows": [{"id": 7}], "error": None},
            {"key": "employees", "rows": [], "error": "Не удалось получить данные из базы"},
        ]}
        with patch.object(repository, "get_theme_overview", return_value=expected) as overview:
            actual = server.ROUTES["overview"]({"theme": "manufacturing", "side": "original"})
        overview.assert_called_once_with("manufacturing", "original", None)
        self.assertEqual(actual, expected)

        with patch.object(repository, "get_theme_overview") as overview:
            with self.assertRaises(server.ApiError) as raised:
                server.ROUTES["overview"]({"theme": "manufacturing", "side": "other"})
        self.assertEqual(raised.exception.status, 400)
        overview.assert_not_called()

    def test_overview_api_can_retry_one_section_without_reloading_all(self):
        expected = {"theme": "manufacturing", "side": "original", "sections": [{"key": "employees", "rows": [], "error": None}]}
        with patch.object(repository, "get_theme_overview", return_value=expected) as get_overview:
            result = server.ROUTES["overview"]({"theme": "manufacturing", "side": "original", "section": "employees"})
        get_overview.assert_called_once_with("manufacturing", "original", "employees")
        self.assertEqual([section["key"] for section in result["sections"]], ["employees"])

    def test_connections_report_partial_failure_without_secrets(self):
        good = FakeDb()
        bad = FakeDb(RuntimeError("password=do-not-return"))
        with patch.object(server.db_access, "open_connection", side_effect=lambda theme, side: good if side == "original" else bad):
            result = server.ROUTES["connections"]({"theme": "ecommerce"})
        statuses = {item["side"]: item for item in result["connections"]}
        self.assertTrue(statuses["original"]["ok"])
        self.assertFalse(statuses["masked"]["ok"])
        self.assertNotIn("do-not-return", json.dumps(result))
        self.assertTrue(good.closed)
        self.assertTrue(bad.closed)

    def test_missing_secret_status_is_clear_without_revealing_variable_name(self):
        error = ValueError("missing secret environment variable: DB_PASSWORD_ECOMMERCE_ORIGINAL")
        with patch.object(server.db_access, "open_connection", side_effect=error):
            result = server.ROUTES["connections"]({"theme": "ecommerce"})
        self.assertIn("секрет", result["connections"][0]["error"].lower())
        self.assertNotIn("DB_PASSWORD_ECOMMERCE_ORIGINAL", json.dumps(result))

    def test_unexpected_api_error_does_not_expose_exception_details(self):
        message = server.short_error(RuntimeError("password=do-not-return user=readonly"))
        self.assertNotIn("do-not-return", message)
        self.assertNotIn("readonly", message)

    def test_server_error_log_does_not_include_exception_message(self):
        output = io.StringIO()
        with redirect_stderr(output):
            server.log_api_exception("/api/table-page", RuntimeError("password=do-not-log"))
        self.assertIn("RuntimeError", output.getvalue())
        self.assertNotIn("do-not-log", output.getvalue())

    def test_theme_api_exposes_no_database_mutation_routes(self):
        forbidden = {"insert", "update", "delete", "write", "execute-sql"}
        self.assertTrue(forbidden.isdisjoint(server.ROUTES))
        self.assertTrue(all(statement.lstrip().upper().startswith("SELECT") for _, statement in server.CALLABLE.values()))

    def test_ui_renders_database_values_as_text_nodes(self):
        source = Path("garda_stand_native/demo/static/index.html").read_text(encoding="utf-8")
        self.assertIn("document.createTextNode(String(c))", source)
        self.assertNotIn("innerHTML", source)
        self.assertNotIn("insertAdjacentHTML", source)

    def test_configuration_rejects_mixed_dialect_pair(self):
        with EXAMPLE_CONFIG.open(encoding="utf-8") as file:
            payload = json.load(file)
        payload["themes"]["ecommerce"]["masked"]["dialect"] = "clickhouse"
        with self.assertRaisesRegex(ValueError, "same dialect"):
            server.configure_theme_config(payload)


if __name__ == "__main__":
    unittest.main()
