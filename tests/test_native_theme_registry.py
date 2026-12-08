import copy
import unittest
from dataclasses import replace

from garda_stand import model
from garda_stand_native.demo import theme_registry


class ThemeRegistryTests(unittest.TestCase):
    def test_registered_themes_match_generator_themes(self):
        registered = {theme.key: theme for theme in theme_registry.list_themes()}

        self.assertEqual(set(registered), set(model.THEMES))
        for key, (label, description) in model.THEMES.items():
            self.assertEqual(registered[key].label, label)
            self.assertEqual(registered[key].description, description)

    def test_each_theme_exposes_exactly_its_generator_tables(self):
        for theme_key in model.THEMES:
            expected = tuple(name for name, spec in model.TABLES.items() if spec["theme"] == theme_key)
            self.assertEqual(theme_registry.list_theme_tables(theme_key), expected)

    def test_production_raw_browser_still_contains_all_119_tables(self):
        tables = theme_registry.list_theme_tables("manufacturing")
        self.assertEqual(len(tables), 119)
        self.assertEqual(set(tables), {name for name, spec in model.TABLES.items() if spec["theme"] == "manufacturing"})

    def test_entity_tables_and_fields_exist_in_generator_model(self):
        for theme in theme_registry.list_themes():
            for entity in theme_registry.list_entities(theme.key):
                self.assertIn(entity.table_name, model.TABLES)
                self.assertEqual(model.TABLES[entity.table_name]["theme"], theme.key)
                columns = {name for name, _ in model.TABLES[entity.table_name]["cols"]}
                self.assertTrue(set(entity.list_columns) <= columns)
                self.assertTrue(set(entity.search_fields) <= columns)

    def test_relationship_columns_exist_in_generator_model(self):
        for theme in theme_registry.list_themes():
            for relation in theme.relationships:
                self.assertEqual(model.TABLES[relation.source_table]["theme"], theme.key)
                self.assertEqual(model.TABLES[relation.target_table]["theme"], theme.key)
                source_columns = {name for name, _ in model.TABLES[relation.source_table]["cols"]}
                target_columns = {name for name, _ in model.TABLES[relation.target_table]["cols"]}
                self.assertTrue(set(relation.source_columns) <= source_columns)
                self.assertTrue(set(relation.target_columns) <= target_columns)
                self.assertEqual(len(relation.source_columns), len(relation.target_columns))

    def test_required_navigation_paths_are_registered(self):
        edges = {
            (relation.source_table, relation.target_table)
            for theme in theme_registry.list_themes()
            for relation in theme.relationships
        }
        self.assertTrue({
            ("sales_orders", "sales_order_items"),
            ("sales_order_items", "vehicles"),
            ("fin_clients", "brokerage_accounts"),
            ("brokerage_accounts", "trade_orders"),
            ("bank_clients", "bank_accounts"),
            ("bank_accounts", "bank_cards"),
            ("bank_cards", "card_transactions"),
            ("shop_orders", "shop_order_items"),
            ("shop_order_items", "products"),
            ("carts", "cart_items"),
            ("cart_items", "products"),
        } <= edges)

    def test_unknown_theme_and_entity_raise_key_error(self):
        with self.assertRaises(KeyError):
            theme_registry.get_theme("unknown")
        with self.assertRaises(KeyError):
            theme_registry.get_entity("ecommerce", "unknown")

    def test_build_registry_rejects_duplicate_theme_keys(self):
        theme = theme_registry.get_theme("ecommerce")
        with self.assertRaisesRegex(ValueError, "duplicate theme"):
            theme_registry.build_registry([theme, copy.deepcopy(theme)])

    def test_build_registry_rejects_relationship_to_unknown_column(self):
        theme = theme_registry.get_theme("ecommerce")
        relation = theme.relationships[0]
        invalid_relation = replace(relation, source_columns=("missing_column",))
        invalid_theme = replace(theme, relationships=(invalid_relation,))

        with self.assertRaisesRegex(ValueError, "unknown source column"):
            theme_registry.build_registry([invalid_theme])

    def test_manufacturing_exposes_all_curated_groups_and_roots(self):
        entities = theme_registry.list_entities("manufacturing")
        groups = {}
        for entity in entities:
            groups.setdefault(entity.group_key, set()).add(entity.key)

        self.assertEqual(groups, {
            "workplaces": {"customers", "employees"},
            "vehicles-sales": {"vehicles", "sales_orders", "dealers"},
            "service": {"service_orders", "service_appointments", "service_centers"},
            "production": {"production_orders", "production_batches", "production_lines"},
            "procurement": {"suppliers", "purchase_orders", "parts", "warehouses", "inventory", "inventory_movements"},
            "support": {"support_tickets", "call_center_calls", "mobile_app_users"},
        })
        self.assertTrue(all(entity.group_label for entity in entities))

    def test_manufacturing_overview_sections_have_exact_sort_and_list_fields(self):
        sections = {section.key: section for section in theme_registry.get_theme("manufacturing").overview_sections}
        self.assertEqual(set(sections), {
            "customers", "employees", "vehicles", "sales_orders", "service_orders",
            "production_orders", "purchase_orders", "support_tickets",
        })
        expected = {
            "customers": (("registered_at", "DESC"), ("id", "DESC")),
            "employees": (("hire_date", "DESC"), ("id", "DESC")),
            "vehicles": (("produced_at", "DESC"), ("id", "DESC")),
            "sales_orders": (("created_at", "DESC"), ("id", "DESC")),
            "service_orders": (("opened_at", "DESC"), ("id", "DESC")),
            "production_orders": (("start_date", "DESC"), ("id", "DESC")),
            "purchase_orders": (("created_at", "DESC"), ("id", "DESC")),
            "support_tickets": (("created_at", "DESC"), ("id", "DESC")),
        }
        for key, sort_columns in expected.items():
            self.assertEqual(sections[key].sort_columns, sort_columns)
            self.assertEqual(sections[key].limit, 5)

    def test_other_themes_keep_existing_entities_and_have_no_production_overview_sections(self):
        self.assertEqual({entity.key for entity in theme_registry.list_entities("finance")},
                         {"fin_clients", "brokerage_accounts", "trade_orders"})
        self.assertEqual({entity.key for entity in theme_registry.list_entities("bank")},
                         {"bank_clients", "bank_accounts", "bank_cards", "card_transactions"})
        self.assertEqual({entity.key for entity in theme_registry.list_entities("ecommerce")},
                         {"shop_customers", "products", "carts", "cart_items", "shop_orders", "shop_order_items"})
        self.assertFalse(theme_registry.get_theme("finance").overview_sections)
        self.assertFalse(theme_registry.get_theme("bank").overview_sections)
        self.assertFalse(theme_registry.get_theme("ecommerce").overview_sections)

    def test_registry_rejects_invalid_entity_group_and_overview_sort_column(self):
        theme = theme_registry.get_theme("manufacturing")
        invalid_entity = replace(theme.entities[0], group_key="")
        invalid_overview = replace(theme.overview_sections[0], sort_columns=(("missing_date", "DESC"), ("id", "DESC")))
        with self.assertRaisesRegex(ValueError, "unknown entity group"):
            theme_registry.build_registry([replace(theme, entities=(invalid_entity, *theme.entities[1:]))])
        with self.assertRaisesRegex(ValueError, "unknown overview sort column"):
            theme_registry.build_registry([replace(theme, overview_sections=(invalid_overview, *theme.overview_sections[1:]))])

    def test_registry_rejects_overview_entity_with_wrong_theme(self):
        theme = theme_registry.get_theme("manufacturing")
        invalid_overview = replace(theme.overview_sections[0], entity_key="shop_customers")
        with self.assertRaisesRegex(ValueError, "unknown overview entity"):
            theme_registry.build_registry([replace(theme, overview_sections=(invalid_overview, *theme.overview_sections[1:]))])

    def test_manufacturing_relationship_graph_has_verified_paths_not_false_direct_edges(self):
        edges = {(relation.source_table, relation.source_columns, relation.target_table, relation.target_columns)
                 for relation in theme_registry.get_theme("manufacturing").relationships}
        self.assertTrue({
            ("customers", ("id",), "sales_orders", ("customer_id",)),
            ("sales_orders", ("id",), "sales_order_items", ("order_id",)),
            ("sales_order_items", ("vehicle_id",), "vehicles", ("id",)),
            ("sales_orders", ("id",), "sales_contracts", ("order_id",)),
            ("sales_contracts", ("id",), "payments", ("contract_id",)),
            ("service_orders", ("id",), "service_order_works", ("order_id",)),
            ("service_orders", ("id",), "service_order_parts", ("order_id",)),
            ("production_orders", ("id",), "production_batches", ("order_id",)),
            ("production_batches", ("line_id",), "production_lines", ("id",)),
            ("quality_inspections", ("id",), "defects", ("inspection_id",)),
            ("suppliers", ("id",), "purchase_orders", ("supplier_id",)),
            ("purchase_orders", ("id",), "purchase_order_items", ("po_id",)),
            ("purchase_order_items", ("part_id",), "parts", ("id",)),
            ("support_tickets", ("id",), "ticket_messages", ("ticket_id",)),
        } <= edges)
        self.assertNotIn(("service_appointments", ("id",), "service_orders", ("appointment_id",)), edges)
        self.assertNotIn(("assembly_operations", ("id",), "quality_inspections", ("operation_id",)), edges)
        nullable = {relation.key: relation.optional for relation in theme_registry.get_theme("manufacturing").relationships}
        self.assertTrue(nullable["diagnostics-orders"])
        self.assertTrue(nullable["status-history-old-status"])
        self.assertTrue(nullable["shipment-items-vehicles"])
        self.assertTrue(nullable["shipment-items-parts"])


if __name__ == "__main__":
    unittest.main()
