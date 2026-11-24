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
