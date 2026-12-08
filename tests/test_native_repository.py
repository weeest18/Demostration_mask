import unittest
from unittest.mock import patch

from garda_stand import dialects, model


class FakeDb:
    def __init__(self, rows_by_table, primary_keys=None, columns_by_table=None):
        self.rows_by_table = rows_by_table
        self.primary_keys = primary_keys or {}
        self.columns_by_table = columns_by_table or {}
        self.closed = False

    def tables(self):
        return [{"name": name, "rows": len(rows), "comment": model.TABLES[name]["comment"]}
                for name, rows in self.rows_by_table.items()]

    def columns(self, table):
        if table not in self.rows_by_table:
            raise ValueError(f"table not found: {table}")
        if table in self.columns_by_table:
            return self.columns_by_table[table]
        return [{"name": name, "type": getattr(generator, "sql", "text"), "comment": ""}
                for name, generator in model.TABLES[table]["cols"]]

    def primary_key(self, table):
        return self.primary_keys.get(table, [])

    def norm(self, name):
        return name

    def pii_catalog(self):
        return getattr(self, "catalog", {})

    def filtered_page(self, table, columns, key_columns, filters=(), search_fields=(), query=None, after=None, n=25, order_by=None):
        if table not in self.rows_by_table:
            raise ValueError(f"table not found: {table}")
        if getattr(self, "fail_table", None) == table:
            raise TimeoutError("simulated query timeout")
        rows = list(self.rows_by_table[table])
        for column, value in filters:
            rows = [row for row in rows if row.get(column) == value]
        if query:
            needle = str(query).casefold()
            rows = [row for row in rows if any(needle in str(row.get(field, "")).casefold() for field in search_fields)]
        sorting = tuple(order_by or tuple((column, "ASC") for column in key_columns))
        for column, direction in reversed(sorting):
            rows.sort(key=lambda row: row[column], reverse=direction == "DESC")
        if after is not None:
            cursor = tuple(after)
            def is_after(row):
                values = tuple(row[column] for column, _ in sorting)
                for value, bound, (_, direction) in zip(values, cursor, sorting):
                    if value == bound:
                        continue
                    return value < bound if direction == "DESC" else value > bound
                return False
            rows = [row for row in rows if is_after(row)]
        return columns, [tuple(row.get(column) for column in columns) for row in rows[:n]]

    def page(self, table, columns, key_columns, after, n):
        return self.filtered_page(table, columns, key_columns, after=after, n=n)

    def by_keys(self, table, columns, key_columns, keys):
        if table not in self.rows_by_table:
            raise ValueError(f"table not found: {table}")
        wanted = {tuple(key) for key in keys}
        rows = [row for row in self.rows_by_table[table]
                if tuple(row[column] for column in key_columns) in wanted]
        return columns, [tuple(row.get(column) for column in columns) for row in rows]

    def close(self):
        self.closed = True


def ecommerce_db(orders=None, items=None, products=None, carts=None, cart_items=None, extra_tables=None, missing_tables=()):
    rows = {
        "shop_orders": orders or [],
        "shop_order_items": items or [],
        "products": products or [],
        "carts": carts or [],
        "cart_items": cart_items or [],
    }
    rows.update(extra_tables or {})
    for table in missing_tables:
        rows.pop(table, None)
    return FakeDb(rows)


class FilteredPageSqlTests(unittest.TestCase):
    def test_descending_overview_sort_uses_business_date_then_id(self):
        for kind in dialects.DIALECTS:
            with self.subTest(dialect=kind):
                db = dialects.Db(kind, None, "sample", "sample", kind)
                captured = {}
                db.q = lambda sql, params=None: captured.update(sql=sql, params=params) or (["created_at", "id"], [])
                db.filtered_page(
                    "sales_orders", ["created_at", "id"], ["id"],
                    order_by=(("created_at", "DESC"), ("id", "DESC")), n=5)
                normalized = captured["sql"].upper()
                self.assertRegex(normalized, r"ORDER BY .*CREATED_AT.*DESC.*ID.*DESC")
                self.assertRegex(normalized, r"LIMIT 5|FETCH FIRST 5 ROWS|TOP \(5\)")

    def test_descending_composite_cursor_uses_less_than_lexicographically(self):
        db = dialects.Db("postgresql", None, "public", "test", "pg")
        captured = {}
        db.q = lambda sql, params=None: captured.update(sql=sql, params=params) or ([], [])
        db.filtered_page("sales_orders", ["created_at", "id"], ["created_at", "id"],
                         after=("2026-01-02", 7), order_by=(("created_at", "DESC"), ("id", "DESC")), n=5)
        self.assertIn('"created_at" < %s', captured["sql"])
        self.assertIn('"created_at" = %s AND "id" < %s', captured["sql"])
        self.assertEqual(captured["params"], ["2026-01-02", "2026-01-02", 7])

    def test_mixed_sort_directions_use_direction_specific_cursor_comparators(self):
        db = dialects.Db("postgresql", None, "public", "test", "pg")
        captured = {}
        db.q = lambda sql, params=None: captured.update(sql=sql, params=params) or ([], [])
        db.filtered_page("records", ["date", "id"], ["date", "id"], after=("2026-01-02", 7),
                         order_by=(("date", "DESC"), ("id", "ASC")), n=5)
        self.assertIn('"date" < %s', captured["sql"])
        self.assertIn('"date" = %s AND "id" > %s', captured["sql"])

    def test_rejects_bad_sort_direction_and_cursor_arity_before_query(self):
        db = dialects.Db("postgresql", None, "public", "test", "pg")
        db.q = lambda *args, **kwargs: self.fail("query must not run")
        with self.assertRaisesRegex(ValueError, "направление сортировки"):
            db.filtered_page("records", ["id"], ["id"], order_by=(("id", "DOWN"),))
        with self.assertRaisesRegex(ValueError, "Курсор"):
            db.filtered_page("records", ["date", "id"], ["date", "id"], after=("2026-01-01",),
                             order_by=(("date", "DESC"), ("id", "DESC")))

    def test_search_filter_and_cursor_are_parameterized_on_all_six_dialects(self):
        attack = "%' OR 1=1 --"
        for kind in dialects.DIALECTS:
            with self.subTest(dialect=kind):
                db = dialects.Db(kind, None, "sample", "sample", kind)
                captured = {}
                db.q = lambda sql, params=None: captured.update(sql=sql, params=params) or (["id", "name"], [])

                db.filtered_page(
                    "records",
                    ["id", "name"],
                    ["id"],
                    filters=(("tenant_id", "tenant-7"),),
                    search_fields=("name",),
                    query=attack,
                    after=(4,),
                    n=10,
                )

                self.assertNotIn(attack, captured["sql"])
                self.assertIn("ORDER BY", captured["sql"])
                params = captured["params"]
                values = list(params.values()) if isinstance(params, dict) else list(params)
                self.assertIn("tenant-7", values)
                self.assertIn(f"%{attack}%", values)
                self.assertIn(4, values)


class OracleMetadataNormalizationTests(unittest.TestCase):
    def test_oracle_identifier_quoting_uses_dictionary_case(self):
        db = dialects.Db("oracle", None, "OWNER", "DB", "oracle")
        self.assertEqual(db.qi("shop_orders"), '"SHOP_ORDERS"')

    def test_oracle_table_listing_normalizes_names_to_model_case(self):
        db = dialects.Db("oracle", None, "OWNER", "DB", "oracle")
        db.q = lambda sql, params=None: (["TABLE_NAME", "NUM_ROWS", "COMMENTS"], [("SHOP_ORDERS", 7, "orders")])
        self.assertEqual(db.tables()[0]["name"], "shop_orders")

    def test_oracle_column_and_primary_key_metadata_normalize_identifiers(self):
        db = dialects.Db("oracle", None, "OWNER", "DB", "oracle")
        calls = []

        def query(sql, params=None):
            calls.append((sql, params))
            if "all_constraints" in sql:
                return ["COLUMN_NAME"], [("ID",)]
            return ["COLUMN_NAME", "DATA_TYPE", "COMMENTS"], [("ID", "NUMBER", ""), ("CUSTOMER_ID", "NUMBER", "")]

        db.q = query
        self.assertEqual(db.primary_key("shop_orders"), ["id"])
        columns = db.columns("shop_orders")
        self.assertEqual([column["name"] for column in columns], ["id", "customer_id"])
        self.assertEqual(calls[0][1], ("OWNER", "SHOP_ORDERS"))
        self.assertEqual(calls[1][1], ("OWNER", "SHOP_ORDERS"))


class RepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global repository
        from garda_stand_native.demo import repository

    def run_with_dbs(self, original, masked, operation):
        with patch.object(repository.db_access, "open_connection", side_effect=lambda theme, side: {
            "original": original,
            "masked": masked,
        }[side]):
            return operation()

    def test_repository_maps_driver_column_names_to_model_names(self):
        row = {"id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
               "items_total": 10, "discount": 0, "total": 10, "comment": "source"}
        db = ecommerce_db(orders=[row])
        original_filtered = db.filtered_page
        original_by_keys = db.by_keys
        db.filtered_page = lambda table, columns, key_columns, **kwargs: (
            [column.upper() for column in columns], original_filtered(table, columns, key_columns, **kwargs)[1])
        db.by_keys = lambda table, columns, key_columns, keys: (
            [column.upper() for column in columns], original_by_keys(table, columns, key_columns, keys)[1])

        page = self.run_with_dbs(db, db, lambda: repository.list_entity_rows(
            "ecommerce", "original", "shop_orders", query="", after=None, limit=10))
        record = self.run_with_dbs(db, db, lambda: repository.get_table_record("ecommerce", "original", "shop_orders", (1,)))

        self.assertIn("id", page["rows"][0])
        self.assertNotIn("ID", page["rows"][0])
        self.assertIn("id", record["values"])
        self.assertNotIn("ID", record["values"])

    def test_entity_page_uses_cursor_and_returns_empty_state(self):
        rows = [
            {"id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
             "items_total": 10, "discount": 0, "total": 10, "comment": "alpha"},
            {"id": 2, "customer_id": 20, "created_at": "2026-01-02", "status_id": 2,
             "items_total": 20, "discount": 0, "total": 20, "comment": "beta"},
            {"id": 3, "customer_id": 30, "created_at": "2026-01-03", "status_id": 3,
             "items_total": 30, "discount": 0, "total": 30, "comment": "gamma"},
        ]
        db = ecommerce_db(orders=rows)
        first = self.run_with_dbs(db, db, lambda: repository.list_entity_rows(
            "ecommerce", "original", "shop_orders", query="", after=None, limit=2))
        second = self.run_with_dbs(db, db, lambda: repository.list_entity_rows(
            "ecommerce", "original", "shop_orders", query="", after=first["next"], limit=2))

        self.assertEqual([row["id"] for row in first["rows"]], [1, 2])
        self.assertEqual(first["next"], [2])
        self.assertEqual([row["id"] for row in second["rows"]], [3])
        self.assertIsNone(second["next"])

    def test_entity_search_uses_registered_fields(self):
        rows = [
            {"id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
             "items_total": 10, "discount": 0, "total": 10, "comment": "Вызвать Анну"},
            {"id": 2, "customer_id": 20, "created_at": "2026-01-02", "status_id": 2,
             "items_total": 20, "discount": 0, "total": 20, "comment": "Оставить у двери"},
        ]
        db = ecommerce_db(orders=rows)
        page = self.run_with_dbs(db, db, lambda: repository.list_entity_rows(
            "ecommerce", "original", "shop_orders", query="10", after=None, limit=10))
        self.assertEqual([row["id"] for row in page["rows"]], [1])

    def test_pii_categories_are_available_to_existing_native_table_renderer(self):
        row = {"id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
               "items_total": 10, "discount": 0, "total": 10, "comment": "value"}
        db = ecommerce_db(orders=[row])
        db.catalog = {"shop_orders": {"comment": ("Свободный текст", "")}}
        page = self.run_with_dbs(db, db, lambda: repository.get_table_page(
            "ecommerce", "original", "shop_orders", after=None, limit=10))
        comment_column = next(column for column in page["columns"] if column["name"] == "comment")
        self.assertEqual(comment_column["pii"], "Свободный текст")

    def test_related_rows_support_forward_and_reverse_navigation(self):
        order = {"id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
                 "items_total": 10, "discount": 0, "total": 10, "comment": ""}
        item = {"id": 9, "order_id": 1, "product_id": 4, "seller_id": 2, "qty": 1, "price": 10, "amount": 10}
        db = ecommerce_db(orders=[order], items=[item])
        forward = self.run_with_dbs(db, db, lambda: repository.list_related(
            "ecommerce", "original", "orders-items", "source-to-target", (1,), after=None, limit=10))
        reverse = self.run_with_dbs(db, db, lambda: repository.list_related(
            "ecommerce", "original", "orders-items", "target-to-source", (1,), after=None, limit=10))

        self.assertEqual([row["id"] for row in forward["rows"]], [9])
        self.assertEqual([row["id"] for row in reverse["rows"]], [1])

    def test_optional_relationship_without_value_returns_empty_page(self):
        order = {"id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
                 "pickup_point_id": None, "items_total": 10, "discount": 0, "total": 10, "comment": ""}
        db = ecommerce_db(orders=[order])
        page = self.run_with_dbs(db, db, lambda: repository.list_related(
            "ecommerce", "original", "orders-pickup-points", "source-to-target", (None,), after=None, limit=10))
        self.assertEqual(page["rows"], [])
        self.assertIsNone(page["next"])

    def test_production_overview_returns_eight_bounded_recent_sections(self):
        dates = {
            "customers": "registered_at", "employees": "hire_date", "vehicles": "produced_at",
            "sales_orders": "created_at", "service_orders": "opened_at", "production_orders": "start_date",
            "purchase_orders": "created_at", "support_tickets": "created_at",
        }
        rows = {}
        for table, date_column in dates.items():
            rows[table] = [{"id": index, date_column: f"2026-01-{index:02d}"} for index in range(1, 7)]
        db = FakeDb(rows)
        overview = self.run_with_dbs(db, db, lambda: repository.get_theme_overview("manufacturing", "original"))

        self.assertEqual(len(overview["sections"]), 8)
        for section in overview["sections"]:
            self.assertEqual(len(section["rows"]), 5)
            self.assertEqual([row["id"] for row in section["rows"]], [6, 5, 4, 3, 2])
            self.assertIsNone(section["error"])

    def test_overview_can_reload_exactly_one_failed_or_selected_section(self):
        rows = {
            "customers": [{"id": 1, "registered_at": "2026-01-01"}],
            "employees": [{"id": 1, "hire_date": "2026-01-01"}],
        }
        db = FakeDb(rows)
        overview = self.run_with_dbs(db, db, lambda: repository.get_theme_overview(
            "manufacturing", "original", section_key="employees"))
        self.assertEqual([section["key"] for section in overview["sections"]], ["employees"])

    def test_production_overview_tie_breaks_equal_dates_by_id_desc(self):
        rows = [{"id": index, "registered_at": "2026-01-01"} for index in range(1, 7)]
        db = FakeDb({"customers": rows})
        overview = self.run_with_dbs(db, db, lambda: repository.get_theme_overview("manufacturing", "masked"))
        customers = next(section for section in overview["sections"] if section["key"] == "customers")
        self.assertEqual([row["id"] for row in customers["rows"]], [6, 5, 4, 3, 2])

    def test_overview_keeps_other_sections_when_one_query_fails(self):
        rows = {
            "customers": [{"id": 1, "registered_at": "2026-01-01"}],
            "employees": [{"id": 1, "hire_date": "2026-01-01"}],
            "vehicles": [{"id": 1, "produced_at": "2026-01-01"}],
            "sales_orders": [{"id": 1, "created_at": "2026-01-01"}],
            "service_orders": [{"id": 1, "opened_at": "2026-01-01"}],
            "production_orders": [{"id": 1, "start_date": "2026-01-01"}],
            "purchase_orders": [{"id": 1, "created_at": "2026-01-01"}],
            "support_tickets": [{"id": 1, "created_at": "2026-01-01"}],
        }
        db = FakeDb(rows)
        db.fail_table = "employees"
        overview = self.run_with_dbs(db, db, lambda: repository.get_theme_overview("manufacturing", "original"))
        sections = {section["key"]: section for section in overview["sections"]}
        self.assertIn("ожидания", sections["employees"]["error"].lower())
        self.assertEqual(sections["customers"]["rows"][0]["id"], 1)
        self.assertEqual(sections["vehicles"]["rows"][0]["id"], 1)

    def test_keyless_manual_table_disables_row_paging(self):
        table = "shop_orders"
        db = ecommerce_db(orders=[])
        db.columns_by_table[table] = [{"name": "comment", "type": "text", "comment": ""}]
        with self.assertRaisesRegex(repository.UnsupportedTable, "stable key"):
            self.run_with_dbs(db, db, lambda: repository.get_table_page(
                "ecommerce", "original", table, after=None, limit=10))

    def test_unregistered_table_identifier_is_rejected(self):
        db = ecommerce_db(products=[])
        with self.assertRaisesRegex(ValueError, "unknown table"):
            self.run_with_dbs(db, db, lambda: repository.get_table_page(
                "ecommerce", "original", "products; DROP TABLE products", after=None, limit=10))

    def test_compare_reports_missing_row_on_masked_side(self):
        original = ecommerce_db(orders=[{
            "id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
            "items_total": 10, "discount": 0, "total": 10, "comment": "source",
        }])
        masked = ecommerce_db(orders=[])
        result = self.run_with_dbs(original, masked, lambda: repository.compare_record("ecommerce", "shop_orders", (1,)))

        self.assertIsNotNone(result["original"])
        self.assertIsNone(result["masked"])
        self.assertEqual(result["missing"], "masked")

    def test_compare_disables_table_with_incompatible_schema(self):
        row = {"id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
               "items_total": 10, "discount": 0, "total": 10, "comment": "source"}
        original = ecommerce_db(orders=[row])
        masked = ecommerce_db(orders=[row])
        masked.columns_by_table["shop_orders"] = [{"name": "id", "type": "bigint", "comment": ""}]
        result = self.run_with_dbs(original, masked, lambda: repository.compare_record("ecommerce", "shop_orders", (1,)))

        self.assertEqual(result["status"], "incompatible")
        self.assertIn("comment", result["schema_mismatch"]["masked"]["missing_columns"])

    def test_missing_table_on_masked_side_does_not_hide_original(self):
        row = {"id": 1, "customer_id": 10, "created_at": "2026-01-01", "status_id": 1,
               "items_total": 10, "discount": 0, "total": 10, "comment": "source"}
        original = ecommerce_db(orders=[row])
        masked = ecommerce_db(missing_tables=("shop_orders",))
        result = self.run_with_dbs(original, masked, lambda: repository.compare_record("ecommerce", "shop_orders", (1,)))

        self.assertIsNotNone(result["original"])
        self.assertIsNone(result["masked"])
        self.assertIn("masked", result["errors"])

    def test_database_secrets_are_redacted_from_comparison_errors(self):
        original = ecommerce_db(orders=[])

        def connect(theme, side):
            if side == "masked":
                raise RuntimeError("password=do-not-return user=readonly")
            return original

        with patch.object(repository.db_access, "open_connection", side_effect=connect):
            result = repository.compare_record("ecommerce", "shop_orders", (1,))
        self.assertNotIn("do-not-return", repr(result))
        self.assertNotIn("readonly", repr(result))


if __name__ == "__main__":
    unittest.main()
