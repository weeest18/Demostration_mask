import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from garda_stand import dialects
from garda_stand_native.demo import db_access


EXAMPLE_CONFIG = Path("garda_stand_native/demo/connections.example.json")
THEME_KEYS = ("manufacturing", "finance", "bank", "ecommerce")


def valid_payload():
    themes = {}
    for key in THEME_KEYS:
        themes[key] = {
            "label": key,
            "original": {"dialect": "postgresql", "database": f"{key}_original", "password_env": f"DB_{key.upper()}_ORIGINAL"},
            "masked": {"dialect": "postgresql", "database": f"{key}_masked", "password_env": f"DB_{key.upper()}_MASKED"},
        }
    return {"themes": themes}


class ThemeConnectionConfigTests(unittest.TestCase):
    def test_example_config_has_four_same_dialect_pairs_and_secret_references(self):
        configs = db_access.load_theme_connections(EXAMPLE_CONFIG)
        raw = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))

        self.assertEqual(set(configs), {"manufacturing", "finance", "bank", "ecommerce"})
        for pair in raw["themes"].values():
            self.assertNotIn("password", pair["original"])
            self.assertNotIn("password", pair["masked"])
        for pair in configs.values():
            self.assertEqual(pair.original.dialect, pair.masked.dialect)
            self.assertTrue(pair.original.password_env)
            self.assertTrue(pair.masked.password_env)
            self.assertFalse(hasattr(pair.original, "password"))

    def test_native_server_configures_theme_pairs(self):
        from garda_stand_native.demo import server

        pairs = server.configure_theme_config(valid_payload())

        self.assertEqual(set(pairs), set(THEME_KEYS))
        self.assertEqual(pairs["manufacturing"].original.dialect, "postgresql")

    def test_native_server_root_path_is_repository_root(self):
        from garda_stand_native.demo import server

        expected_root = Path(__file__).resolve().parents[1]
        self.assertEqual(Path(server.ROOT), expected_root)

    def test_rejects_theme_pair_with_missing_masked_side(self):
        payload = valid_payload()
        del payload["themes"]["manufacturing"]["masked"]
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "connections.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "masked"):
                db_access.load_theme_connections(path)

    def test_rejects_mixed_dialect_pair(self):
        payload = valid_payload()
        payload["themes"]["manufacturing"]["masked"]["dialect"] = "mysql"
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "connections.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "same dialect"):
                db_access.load_theme_connections(path)

    def test_rejects_unknown_dialect(self):
        payload = valid_payload()
        payload["themes"]["manufacturing"]["original"]["dialect"] = "unknown"
        payload["themes"]["manufacturing"]["masked"]["dialect"] = "unknown"
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "connections.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unknown database dialect"):
                db_access.load_theme_connections(path)

    def test_connection_sides_resolve_secrets_independently_and_use_viewer_timeouts(self):
        pairs = db_access.load_theme_connections(EXAMPLE_CONFIG)
        with patch.dict("os.environ", {pairs["manufacturing"].original.password_env: "original-secret"}, clear=True):
            with patch.object(db_access.dialects, "connect", return_value=SimpleNamespace(kind="postgresql", schema="auto", database="sample", label="test")) as connector:
                db_access.configure_theme_connections(pairs)
                opened = db_access.open_connection("manufacturing", "original")
                self.assertIsInstance(opened, db_access.ReadOnlyDb)
                kwargs = connector.call_args.kwargs
                self.assertEqual(kwargs["purpose"], "read")
                self.assertEqual(kwargs["timeout_ms"], 15000)
                self.assertEqual(kwargs["connect_timeout"], 5)
                self.assertEqual(connector.call_args.args[0]["password"], "original-secret")

                with self.assertRaisesRegex(ValueError, "missing secret"):
                    db_access.open_connection("manufacturing", "masked")
                self.assertEqual(connector.call_count, 1)

    def test_invalid_theme_or_side_is_rejected_before_connection(self):
        pairs = db_access.load_theme_connections(EXAMPLE_CONFIG)
        db_access.configure_theme_connections(pairs)
        with patch.object(db_access.dialects, "connect") as connector:
            with self.assertRaises(KeyError):
                db_access.open_connection("unknown", "original")
            with self.assertRaises(ValueError):
                db_access.open_connection("manufacturing", "other")
            connector.assert_not_called()


class DialectConnectTimeoutTests(unittest.TestCase):
    def test_postgresql_connect_timeout_is_overridable_without_changing_default(self):
        class FakeConnection:
            autocommit = False

        fake_driver = type("FakeDriver", (), {"connect": staticmethod(lambda **kwargs: FakeConnection())})
        config = {"dialect": "postgresql", "host": "db", "database": "sample", "user": "reader", "password": "secret"}
        with patch.object(dialects.importlib, "import_module", return_value=fake_driver):
            with patch.object(fake_driver, "connect", wraps=fake_driver.connect) as connect:
                dialects.connect(config, purpose="read", timeout_ms=15000, connect_timeout=5)
                self.assertEqual(connect.call_args.kwargs["connect_timeout"], 5)
                self.assertIn("statement_timeout=15000", connect.call_args.kwargs["options"])

            with patch.object(fake_driver, "connect", wraps=fake_driver.connect) as connect:
                dialects.connect(config, purpose="read")
                self.assertEqual(connect.call_args.kwargs["connect_timeout"], 8)


class ReadOnlyProxyTests(unittest.TestCase):
    def test_adapter_allows_select_and_blocks_write_sql(self):
        class RawDb:
            def __init__(self):
                self.executed = []
                self.kind = "postgresql"
                self.schema = "public"
                self.database = "sample"
                self.label = "test"

            def q(self, sql, params=None):
                self.executed.append(sql)
                return ["value"], [(1,)]

            def execute(self, sql):
                self.executed.append(sql)

            def close(self):
                pass

        raw = RawDb()
        db = db_access.ReadOnlyDb(raw)
        self.assertEqual(db.q("SELECT 1"), (["value"], [(1,)]))
        with self.assertRaises(PermissionError):
            db.q("DELETE FROM shop_orders")
        with self.assertRaises(PermissionError):
            db.q("SELECT * INTO OUTFILE '/tmp/leak' FROM shop_orders")
        with self.assertRaises(PermissionError):
            db.q("SELECT * FROM shop_orders FOR UPDATE")
        with self.assertRaises(PermissionError):
            db.execute("UPDATE shop_orders SET total = 0")
        self.assertEqual(raw.executed, ["SELECT 1"])
        self.assertFalse(hasattr(db, "conn"))


class DialectReadOnlyOptionTests(unittest.TestCase):
    def test_mysql_read_connections_use_read_only_transactions(self):
        class Cursor:
            def __init__(self, statements):
                self.statements = statements

            def execute(self, sql, params=None):
                self.statements.append(sql)

        class Connection:
            def __init__(self):
                self.statements = []

            def cursor(self):
                return Cursor(self.statements)

            def select_db(self, database):
                self.database = database

        connection = Connection()
        fake_driver = type("FakeDriver", (), {"connect": staticmethod(lambda **kwargs: connection)})
        config = {"dialect": "mysql", "host": "db", "database": "sample", "user": "reader", "password": "secret"}
        with patch.object(dialects.importlib, "import_module", return_value=fake_driver):
            dialects.connect(config, purpose="read", timeout_ms=15000, connect_timeout=5)
        self.assertTrue(any("TRANSACTION READ ONLY" in statement for statement in connection.statements))

    def test_mariadb_timeout_falls_back_to_server_limit_and_15_second_socket_bound(self):
        captured = {}

        class Cursor:
            def __init__(self, statements):
                self.statements = statements

            def execute(self, sql, params=None):
                self.statements.append(sql)
                if "max_execution_time" in sql:
                    raise RuntimeError("unknown MySQL variable")

            def close(self):
                pass

        class Connection:
            def __init__(self):
                self.statements = []

            def cursor(self):
                return Cursor(self.statements)

            def select_db(self, database):
                self.database = database

        connection = Connection()

        def connect(**kwargs):
            captured.update(kwargs)
            return connection

        fake_driver = type("FakeDriver", (), {"connect": staticmethod(connect)})
        config = {"dialect": "mysql", "host": "db", "database": "sample", "user": "reader", "password": "secret"}
        with patch.object(dialects.importlib, "import_module", return_value=fake_driver):
            dialects.connect(config, purpose="read", timeout_ms=15000, connect_timeout=5)

        self.assertEqual(captured["read_timeout"], 15)
        self.assertTrue(any("max_statement_time = 15" in statement for statement in connection.statements))

    def test_clickhouse_read_connections_set_readonly_setting(self):
        captured = {}
        fake_driver = type("FakeDriver", (), {"get_client": staticmethod(lambda **kwargs: captured.update(kwargs) or object())})
        config = {"dialect": "clickhouse", "host": "db", "database": "sample", "user": "reader", "password": "secret"}
        with patch.object(dialects.importlib, "import_module", return_value=fake_driver):
            dialects.connect(config, purpose="read", timeout_ms=15000, connect_timeout=5)
        self.assertEqual(captured["settings"]["readonly"], 1)


if __name__ == "__main__":
    unittest.main()
