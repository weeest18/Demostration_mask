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


if __name__ == "__main__":
    unittest.main()
