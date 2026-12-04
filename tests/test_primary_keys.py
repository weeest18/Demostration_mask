import unittest

from garda_stand import dialects, server


class FakeSlot:
    def __init__(self, primary_key=None, rows=None):
        self.primary_key = primary_key or []
        self.rows = rows or []

    def cached(self, key, ttl, fn):
        return self.primary_key

    def run(self, fn):
        return fn(FakeDb(self.rows))


class FakeDb:
    def __init__(self, rows):
        self.rows = rows

    def by_keys(self, table, columns, key_columns, values):
        return columns, self.rows


class PrimaryKeyTests(unittest.TestCase):
    def setUp(self):
        self.slots = server.SLOTS.copy()

    def tearDown(self):
        server.SLOTS.clear()
        server.SLOTS.update(self.slots)

    def test_selects_named_primary_key_instead_of_id(self):
        cols = [{"name": "client_id", "a": "client_id", "b": "client_id"}]
        server.SLOTS.update({"a": FakeSlot(["client_id"]), "b": FakeSlot(["client_id"])})

        self.assertEqual(server.key_columns("clients", "clients", cols),
                         [{"a": "client_id", "b": "client_id"}])

    def test_supports_composite_primary_key(self):
        cols = [
            {"name": "tenant_id", "a": "tenant_id", "b": "tenant_id"},
            {"name": "client_id", "a": "client_id", "b": "client_id"},
        ]
        server.SLOTS.update({"a": FakeSlot(["tenant_id", "client_id"]),
                             "b": FakeSlot(["client_id", "tenant_id"])})

        self.assertEqual(server.key_columns("clients", "clients", cols),
                         [{"a": "tenant_id", "b": "tenant_id"},
                          {"a": "client_id", "b": "client_id"}])

    def test_falls_back_to_id_only_when_neither_table_declares_primary_key(self):
        cols = [{"name": "id", "a": "id", "b": "id"}]
        server.SLOTS.update({"a": FakeSlot(), "b": FakeSlot()})

        self.assertEqual(server.key_columns("clients", "clients", cols),
                         [{"a": "id", "b": "id"}])

    def test_rejects_different_primary_keys(self):
        cols = [{"name": "client_id", "a": "client_id", "b": "client_id"}]
        server.SLOTS.update({"a": FakeSlot(["client_id"]), "b": FakeSlot(["id"])})

        with self.assertRaisesRegex(server.ApiError, "не совпадают"):
            server.key_columns("clients", "clients", cols)

    def test_fetch_pair_matches_string_primary_key(self):
        server.SLOTS.update({
            "a": FakeSlot(rows=[("CLIENT-001", "Исходное ФИО")]),
            "b": FakeSlot(rows=[("CLIENT-001", "Замаскированное ФИО")]),
        })
        keys = [{"a": "client_id", "b": "client_id"}]
        cols = [
            {"name": "client_id", "a": "client_id", "b": "client_id"},
            {"name": "full_name", "a": "full_name", "b": "full_name"},
        ]

        actual, masked = server.fetch_pair("clients", "clients", cols, keys, [("CLIENT-001",)])

        self.assertEqual(actual[("CLIENT-001",)], ["CLIENT-001", "Исходное ФИО"])
        self.assertEqual(masked[("CLIENT-001",)], ["CLIENT-001", "Замаскированное ФИО"])

    def test_composite_key_page_uses_lexicographic_bound_parameters(self):
        db = dialects.Db("postgresql", None, "public", "test", "test")
        query = {}
        db.q = lambda sql, params=None: query.update(sql=sql, params=params) or ([], [])

        db.page("clients", ["tenant_id", "client_id"], ["tenant_id", "client_id"], ("TENANT-A", "C-001"), 50)

        self.assertIn('"tenant_id" > %s', query["sql"])
        self.assertIn('"tenant_id" = %s AND "client_id" > %s', query["sql"])
        self.assertEqual(query["params"], ["TENANT-A", "TENANT-A", "C-001"])

    def test_key_lookup_binds_string_and_composite_values(self):
        db = dialects.Db("postgresql", None, "public", "test", "test")
        query = {}
        db.q = lambda sql, params=None: query.update(sql=sql, params=params) or ([], [])

        db.by_keys("clients", ["tenant_id", "client_id"], ["tenant_id", "client_id"],
                   [("TENANT-A", "C-001")])

        self.assertIn('"tenant_id" = %s AND "client_id" = %s', query["sql"])
        self.assertEqual(query["params"], ["TENANT-A", "C-001"])

    def test_primary_key_metadata_supported_by_each_database(self):
        cases = {
            "postgresql": "indisprimary",
            "greenplum": "indisprimary",
            "mysql": "key_column_usage",
            "mssql": "is_primary_key",
            "oracle": "all_constraints",
            "clickhouse": "is_in_primary_key",
        }
        for kind, marker in cases.items():
            with self.subTest(dialect=kind):
                db = dialects.Db(kind, None, "public", "test", "test")
                query = {}
                db.q = lambda sql, params=None: query.update(sql=sql, params=params) or ([], [("client_id",)])

                self.assertEqual(db.primary_key("clients"), ["client_id"])
                self.assertIn(marker, query["sql"])

    def test_clickhouse_key_lookup_uses_named_parameters(self):
        db = dialects.Db("clickhouse", None, "default", "test", "test")
        query = {}
        db.q = lambda sql, params=None: query.update(sql=sql, params=params) or ([], [])

        db.by_keys("clients", ["client_id"], ["client_id"], [("C-001",)])

        self.assertIn("`client_id` = %(key0)s", query["sql"])
        self.assertEqual(query["params"], {"key0": "C-001"})


if __name__ == "__main__":
    unittest.main()
