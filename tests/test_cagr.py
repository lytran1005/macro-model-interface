import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core

calculate_cagr = core.calculate_cagr
calculate_cagr_for_years = core.calculate_cagr_for_years


class CagrCalculationTests(unittest.TestCase):
    def test_existing_long_term_periods_are_unchanged(self):
        series = pd.Series(
            {2025: 100.0, 2040: 210.0, 2060: 390.0}
        )
        expected = {
            (2025, 2040): ((210 / 100) ** (1 / 15) - 1) * 100,
            (2040, 2060): ((390 / 210) ** (1 / 20) - 1) * 100,
            (2025, 2060): ((390 / 100) ** (1 / 35) - 1) * 100,
        }
        for (start_year, end_year), expected_percent in expected.items():
            with self.subTest(period=(start_year, end_year)):
                actual = calculate_cagr(
                    series.loc[start_year],
                    series.loc[end_year],
                    end_year - start_year,
                )
                self.assertAlmostEqual(actual * 100, expected_percent)

    def test_all_five_year_periods_use_endpoint_values(self):
        series = pd.Series({year: 100 * (1.05 ** (year - 2025)) for year in range(2025, 2061)})
        for start_year in range(2025, 2060, 5):
            end_year = start_year + 5
            actual = calculate_cagr(
                series.loc[start_year],
                series.loc[end_year],
                end_year - start_year,
            )
            self.assertAlmostEqual(actual, 0.05)

    def test_custom_period_matches_independent_formula(self):
        start_value = 1_250_000.0
        end_value = 2_450_000.0
        actual = calculate_cagr(start_value, end_value, 20)
        expected = ((end_value / start_value) ** (1 / 20) - 1)
        self.assertAlmostEqual(actual, expected)

    def test_invalid_endpoints_and_periods_return_nan(self):
        invalid_cases = [
            (100.0, 0.0, 5),
            (100.0, -20.0, 5),
            (0.0, 100.0, 5),
            (np.nan, 100.0, 5),
            (100.0, np.inf, 5),
            (100.0, 200.0, 0),
            (100.0, 200.0, -5),
        ]
        for start, end, years in invalid_cases:
            with self.subTest(start=start, end=end, years=years):
                self.assertTrue(np.isnan(calculate_cagr(start, end, years)))

    def test_negative_and_zero_cagr(self):
        self.assertAlmostEqual(
            calculate_cagr(200.0, 150.0, 10),
            ((150.0 / 200.0) ** 0.1 - 1),
        )
        self.assertAlmostEqual(calculate_cagr(200.0, 200.0, 10), 0.0)

    def test_missing_endpoint_year_returns_nan(self):
        series = pd.Series({2025: 100.0, 2035: 150.0})
        self.assertTrue(np.isnan(calculate_cagr_for_years(series, 2025, 2030)))
        self.assertAlmostEqual(
            calculate_cagr_for_years(series, 2025, 2035),
            (150.0 / 100.0) ** 0.1 - 1,
        )

    def test_deep_dive_widgets_and_profile_are_rendered(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        data = data[data["economy_code"].isin(["01_AUS", "18_CT"])].copy()
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = data
        app.session_state["data_label"] = "uploaded test data"
        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.session_state["data_source"] = "uploaded"
        app.run(timeout=120)

        self.assertFalse(app.exception, [element.value for element in app.exception])
        markdown = [element.value for element in app.markdown]
        self.assertTrue(
            any("GDP Compound Annual Growth Rate (CAGR)" in item for item in markdown)
        )
        self.assertTrue(
            any("Long-term growth summary" in item for item in markdown)
        )
        self.assertTrue(
            any("Five-year GDP growth profile" in item for item in markdown)
        )
        self.assertTrue(
            any("Custom-period CAGR" in item for item in markdown)
        )
        start_picker = next(
            element for element in app.selectbox if element.label == "Start year"
        )
        end_picker = next(
            element for element in app.selectbox if element.label == "End year"
        )
        self.assertIn("2030", [str(option) for option in start_picker.options])
        self.assertIn("2050", [str(option) for option in end_picker.options])

        profile_tables = app.get("dataframe")
        self.assertGreaterEqual(len(profile_tables), 1)
        profile_values = profile_tables[0].value
        self.assertEqual(
            list(profile_values.columns),
            [
                "2025–2030", "2030–2035", "2035–2040", "2040–2045",
                "2045–2050", "2050–2055", "2055–2060",
            ],
        )

    def test_custom_year_adjustment_and_economy_switch_preservation(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        data = data[data["economy_code"].isin(["01_AUS", "18_CT"])].copy()
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = data
        app.session_state["data_label"] = "uploaded test data"
        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.session_state["data_source"] = "uploaded"
        app.run(timeout=120)

        start_picker = next(
            element for element in app.selectbox if element.label == "Start year"
        )
        end_picker = next(
            element for element in app.selectbox if element.label == "End year"
        )
        start_picker.set_value(2010).run(timeout=120)
        end_picker = next(
            element for element in app.selectbox if element.label == "End year"
        )
        end_picker.set_value(2020).run(timeout=120)

        economy_picker = next(
            element for element in app.selectbox if element.label == "Choose Economy"
        )
        economy_picker.set_value("18_CT").run(timeout=120)
        start_picker = next(
            element for element in app.selectbox if element.label == "Start year"
        )
        end_picker = next(
            element for element in app.selectbox if element.label == "End year"
        )
        self.assertEqual(str(start_picker.value), "2010")
        self.assertEqual(str(end_picker.value), "2020")

        start_picker = next(
            element for element in app.selectbox if element.label == "Start year"
        )
        start_picker.set_value(2059).run(timeout=120)
        end_picker = next(
            element for element in app.selectbox if element.label == "End year"
        )
        self.assertEqual(str(end_picker.value), "2060")
        start_picker = next(
            element for element in app.selectbox if element.label == "Start year"
        )
        self.assertEqual(str(start_picker.value), "2059")

        historical_years = {
            str(option) for option in start_picker.options
        }
        self.assertIn("1990", historical_years)
        self.assertIn("2025", historical_years)
        self.assertIn("2032", historical_years)

    def test_population_cagr_ui_sections_custom_and_shared_keys(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        data["population_1jan_custom"] = data["population_1jan"]
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = data
        app.session_state["data_label"] = "uploaded test data"
        app.session_state["active_view"] = "👥 Population Scenarios"
        app.session_state["data_source"] = "uploaded"
        app.session_state["population_view"] = "By Economy"
        app.run(timeout=120)

        self.assertFalse(app.exception, [element.value for element in app.exception])
        markdown = [element.value for element in app.markdown]
        self.assertTrue(
            any("Population Compound Annual Growth Rate (CAGR)" in item for item in markdown)
        )
        self.assertTrue(
            any("Long-term growth summary" in item for item in markdown)
        )
        self.assertTrue(
            any("Five-year population growth profile" in item for item in markdown)
        )
        self.assertTrue(
            any("Custom-period CAGR" in item for item in markdown)
        )
        population_start = next(
            element for element in app.selectbox
            if element.label == "Start year"
        )
        population_end = next(
            element for element in app.selectbox
            if element.label == "End year"
        )
        self.assertIn("2030", [str(option) for option in population_start.options])
        self.assertIn("2050", [str(option) for option in population_end.options])

        cagr_tables = [
            element for element in app.dataframe
            if hasattr(element.value, "columns")
            and "Scenario" in list(element.value.columns)
        ]
        self.assertEqual(len(cagr_tables), 2)

        population_paths = core.population_scenarios_from_wide(data)
        australia = population_paths[
            population_paths["economy_code"].eq("01_AUS")
        ]
        long_table, profile_table = [element.value for element in cagr_tables]
        self.assertEqual(
            list(long_table.columns),
            ["Scenario", "2025–2040", "2040–2060", "2025–2060"],
        )
        self.assertEqual(
            list(profile_table.columns),
            [
                "Scenario", "2025–2030", "2030–2035", "2035–2040",
                "2040–2045", "2045–2050", "2050–2055", "2055–2060",
            ],
        )
        self.assertEqual(
            long_table["Scenario"].tolist(),
            ["High", "Medium", "Low", "Selected", "Custom"],
        )
        self.assertEqual(profile_table["Scenario"].tolist(), long_table["Scenario"].tolist())

        medium = australia[australia["scenario"].eq("Medium")].set_index("year")["value"]
        default = australia[australia["scenario"].eq("Default")].set_index("year")["value"]
        medium_cagr = (
            (medium.loc[2060] / medium.loc[2025]) ** (1 / 35) - 1
        ) * 100
        default_cagr = (
            (default.loc[2060] / default.loc[2025]) ** (1 / 35) - 1
        ) * 100
        medium_row = long_table[long_table["Scenario"].eq("Medium")].iloc[0]
        default_row = long_table[long_table["Scenario"].eq("Selected")].iloc[0]
        self.assertEqual(medium_row["2025–2060"], f"{medium_cagr:.2f}%")
        self.assertEqual(default_row["2025–2060"], f"{default_cagr:.2f}%")

    def test_population_cagr_custom_selection_adjustment_and_economy_preservation(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        data["population_1jan_custom"] = data["population_1jan"]
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = data
        app.session_state["data_label"] = "uploaded test data"
        app.session_state["active_view"] = "👥 Population Scenarios"
        app.session_state["data_source"] = "uploaded"
        app.session_state["population_view"] = "By Economy"
        app.run(timeout=120)

        start_picker = next(
            element for element in app.selectbox
            if element.label == "Start year"
        )
        end_picker = next(
            element for element in app.selectbox
            if element.label == "End year"
        )
        start_picker.set_value(2059).run(timeout=120)
        end_picker = next(
            element for element in app.selectbox
            if element.label == "End year"
        )
        self.assertEqual(str(end_picker.value), "2060")

        economy_picker = next(
            element for element in app.selectbox
            if element.label == "Economy"
        )
        economy_picker.set_value(
            next(option for option in economy_picker.options if option.endswith("(18_CT)"))
        ).run(timeout=120)

        start_picker = next(
            element for element in app.selectbox
            if element.label == "Start year"
        )
        end_picker = next(
            element for element in app.selectbox
            if element.label == "End year"
        )
        self.assertEqual(str(start_picker.value), "2059")
        self.assertEqual(str(end_picker.value), "2060")

    def test_population_and_gdp_cagr_session_keys_are_independent(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = data
        app.session_state["data_label"] = "uploaded test data"
        app.session_state["data_source"] = "uploaded"
        app.session_state["active_view"] = "👥 Population Scenarios"
        app.session_state["population_view"] = "By Economy"
        app.run(timeout=120)

        population_start = next(
            element for element in app.selectbox
            if element.label == "Start year"
        )
        population_end = next(
            element for element in app.selectbox
            if element.label == "End year"
        )
        population_start.set_value(2010).run(timeout=120)
        population_end = next(
            element for element in app.selectbox
            if element.label == "End year"
        )
        population_end.set_value(2020).run(timeout=120)
        self.assertEqual(app.session_state["population_cagr_start_year"], 2010)
        self.assertEqual(app.session_state["population_cagr_end_year"], 2020)

        deep_dive = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        deep_dive.session_state["df_wide"] = data
        deep_dive.session_state["data_label"] = "uploaded test data"
        deep_dive.session_state["data_source"] = "uploaded"
        deep_dive.session_state["active_view"] = "🔍 Economy Deep Dive"
        deep_dive.run(timeout=120)
        deep_start = next(
            element for element in deep_dive.selectbox
            if element.label == "Start year"
        )
        deep_end = next(
            element for element in deep_dive.selectbox
            if element.label == "End year"
        )
        deep_start.set_value(2059).run(timeout=120)
        deep_end = next(
            element for element in deep_dive.selectbox
            if element.label == "End year"
        )
        deep_end.set_value(2060).run(timeout=120)

        self.assertEqual(deep_dive.session_state["deep_dive_cagr_start_year"], 2059)
        self.assertEqual(deep_dive.session_state["deep_dive_cagr_end_year"], 2060)
        self.assertNotIn("population_cagr_start_year", deep_dive.session_state)

    def test_population_cagr_custom_eligible_excluded_and_incomplete(self):
        base = pd.read_csv(ROOT / "sample_wide_input.csv")
        base["population_1jan_custom"] = base["population_1jan"]
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = base
        app.session_state["data_label"] = "uploaded test data"
        app.session_state["data_source"] = "uploaded"
        app.session_state["active_view"] = "👥 Population Scenarios"
        app.session_state["population_view"] = "By Economy"
        app.run(timeout=120)

        cagr_tables = [
            element for element in app.dataframe
            if hasattr(element.value, "columns")
            and "Scenario" in list(element.value.columns)
        ]
        for table in cagr_tables:
            self.assertIn("Custom", table.value["Scenario"].tolist())
        self.assertTrue(
            any("Custom" in item for item in [element.value for element in app.markdown])
        )

        absent = base.copy()
        absent["population_1jan_custom"] = np.nan
        app.session_state["df_wide"] = absent
        app.session_state["population_view"] = "By Economy"
        app.run(timeout=120)
        cagr_tables = [
            element for element in app.dataframe
            if hasattr(element.value, "columns")
            and "Scenario" in list(element.value.columns)
        ]
        for table in cagr_tables:
            self.assertNotIn("Custom", table.value["Scenario"].tolist())

        incomplete = base.copy()
        incomplete.loc[
            incomplete["economy_code"].eq("01_AUS")
            & incomplete["year"].eq(2030),
            "population_1jan_custom",
        ] = 0
        app.session_state["df_wide"] = incomplete
        app.run(timeout=120)
        cagr_tables = [
            element for element in app.dataframe
            if hasattr(element.value, "columns")
            and "Scenario" in list(element.value.columns)
        ]
        for table in cagr_tables:
            self.assertNotIn("Custom", table.value["Scenario"].tolist())

    def test_aggregate_population_cagr_uses_endpoint_totals(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = data
        app.session_state["data_label"] = "uploaded test data"
        app.session_state["data_source"] = "uploaded"
        app.session_state["active_view"] = "👥 Population Scenarios"
        app.session_state["population_view"] = "Total"
        app.run(timeout=120)

        cagr_tables = [
            element for element in app.dataframe
            if hasattr(element.value, "columns")
            and "Scenario" in list(element.value.columns)
        ]
        self.assertEqual(len(cagr_tables), 2)
        long_table = cagr_tables[0].value

        paths = core.population_scenarios_from_wide(data)
        aggregate = paths[
            paths["scenario"].eq("Medium")
        ].groupby("year", as_index=True)["value"].sum()
        expected = (
            (aggregate.loc[2060] / aggregate.loc[2025]) ** (1 / 35) - 1
        ) * 100
        medium_row = long_table[long_table["Scenario"].eq("Medium")].iloc[0]
        self.assertEqual(medium_row["2025–2060"], f"{expected:.2f}%")

        economy_cagrs = []
        medium_paths = paths[paths["scenario"].eq("Medium")]
        for code in medium_paths["economy_code"].unique():
            economy = medium_paths[
                medium_paths["economy_code"].eq(code)
            ].set_index("year")["value"]
            economy_cagrs.append(
                (economy.loc[2060] / economy.loc[2025]) ** (1 / 35) - 1
            )
        arithmetic_average = sum(economy_cagrs) * 100 / len(economy_cagrs)
        self.assertNotEqual(medium_row["2025–2060"], f"{arithmetic_average:.2f}%")
