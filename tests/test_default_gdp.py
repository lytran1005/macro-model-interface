import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "macro_model"))

import config_loaders
import core
import gdp_sources


class GDPConfigurationTests(unittest.TestCase):
    def test_initial_configuration_for_all_economies(self):
        config = config_loaders.load_default_gdp_scenarios()
        self.assertEqual(set(config), set(config_loaders.economy_codes()))
        self.assertEqual(len(config), 21)
        for code, row in config.items():
            ct = code == "18_CT"
            self.assertEqual(row, {
                "historical_source": "EGEDA",
                "historical_end_year": 2024,
                "near_term_source": "IMF" if ct else "WDI",
                "near_term_end_year": 2031 if ct else 2025,
                "projection_override": "Custom" if code in {"01_AUS", "04_CHL"} else "None",
            })

    def test_rejects_invalid_configurations(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            economies = pd.DataFrame({"economy_code": ["01_AUS", "18_CT"], "economy": ["Australia", "Chinese Taipei"]})
            economies.to_csv(directory / "economies.csv", index=False)
            valid = pd.DataFrame([
                ["01_AUS", "WDI", "2024", "WDI", "2025", "None"],
                ["18_CT", "IMF", "2024", "IMF", "2031", "Custom"],
            ], columns=["economy_code", "historical_source", "historical_end_year",
                        "near_term_source", "near_term_end_year", "projection_override"])
            path = directory / "default_gdp_scenario.csv"
            variants = [
                (pd.concat([valid, valid.iloc[[0]]]), "exactly one"),
                (valid.iloc[:1], "Missing"),
                (valid.assign(historical_source="bad"), "historical_source"),
                (valid.assign(near_term_source="EGEDA"), "near_term_source"),
                (valid.assign(projection_override="bad"), "projection_override"),
                (valid.assign(historical_end_year="2024.5"), "integer"),
                (valid.assign(near_term_end_year="2030"), "must be"),
                (valid.assign(historical_end_year="1989"), "historical_end_year"),
                (valid.assign(historical_end_year="2031"), "historical_end_year"),
                (valid.drop(columns="historical_source"), "missing columns"),
            ]
            with patch.object(config_loaders, "CONFIG_DIR", directory):
                valid.to_csv(path, index=False)
                self.assertEqual(config_loaders.load_default_gdp_scenarios()["18_CT"]["near_term_end_year"], 2031)
                for frame, message in variants:
                    with self.subTest(message=message):
                        frame.to_csv(path, index=False)
                        with self.assertRaisesRegex(ValueError, message):
                            config_loaders.load_default_gdp_scenarios()

    def test_initial_values_match_bundled_inputs_and_overrides(self):
        values, transitions = gdp_sources.load_default_gdp()
        sample = pd.read_csv(ROOT / "sample_wide_input.csv")
        selected = values[values["period"] != "projection_override"]
        expected = sample[["economy_code", "year", gdp_sources.GDP_VARIABLE]]
        joined = selected.merge(expected, on=["economy_code", "year"], validate="one_to_one", how="left")
        self.assertEqual(len(joined), 20 * 36 + 42)
        np.testing.assert_allclose(joined["value"], joined[gdp_sources.GDP_VARIABLE], rtol=1e-12)
        actual = values.loc[values["period"] == "projection_override", ["economy_code", "year", "value"]]
        custom = pd.read_csv(ROOT / "results" / "data" / gdp_sources.SOURCE_FILES["Custom"])
        expected = custom.loc[
            custom.economy_code.isin(["01_AUS", "04_CHL"])
            & custom.year.gt(2025) & custom.value.notna(),
            ["economy_code", "year", "value"],
        ]
        pd.testing.assert_frame_equal(
            actual.sort_values(["economy_code", "year"]).reset_index(drop=True),
            expected.sort_values(["economy_code", "year"]).reset_index(drop=True),
            check_dtype=False,
        )
        self.assertEqual(set(actual["economy_code"]), {"01_AUS", "04_CHL"})
        self.assertEqual(len(transitions), 23)


class GDPSourceSelectionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data_dir = Path(directory.name)
        self.economies = pd.DataFrame({
            "economy_code": ["01_AUS", "18_CT"], "economy": ["Australia", "Chinese Taipei"],
        })
        self.config = {
            "01_AUS": dict(historical_source="WDI", historical_end_year=2024,
                           near_term_source="WDI", near_term_end_year=2025, projection_override="None"),
            "18_CT": dict(historical_source="IMF", historical_end_year=2024,
                          near_term_source="IMF", near_term_end_year=2031, projection_override="None"),
        }
        for source in ["WDI", "IMF", "Custom"]:
            offset = 1000 if source == "Custom" else 0
            rows = [
                {"economy_code": code, "variable": gdp_sources.GDP_VARIABLE,
                 "year": year, "value": base + offset + year - 1990}
                for code, base in [("01_AUS", 100), ("18_CT", 200)]
                for year in range(1990, 2035)
            ]
            pd.DataFrame(rows).to_csv(self.data_dir / gdp_sources.SOURCE_FILES[source], index=False)
        egeda = pd.DataFrame([
            {"economy": code.replace("_", ""), "flows": gdp_sources.EGEDA_FLOW,
             **{year: base + year - 1990 for year in range(1990, 2025)}}
            for code, base in [("01_AUS", 1), ("18_CT", 2)]
        ])
        egeda.to_csv(self.data_dir / gdp_sources.SOURCE_FILES["EGEDA"], index=False)

    def load(self, codes=None):
        with patch.object(gdp_sources, "load_economies", return_value=self.economies), \
             patch.object(gdp_sources, "load_default_gdp_scenarios", return_value=self.config):
            return gdp_sources.load_default_gdp(codes, self.data_dir)

    def edit_source(self, source, edit):
        path = self.data_dir / gdp_sources.SOURCE_FILES[source]
        data = pd.read_csv(path)
        edit(data).to_csv(path, index=False)

    def test_egeda_conversion_and_transition_growth(self):
        self.config["01_AUS"]["historical_source"] = "EGEDA"
        values, transitions = self.load(["01_AUS"])
        indexed = values.set_index("year")
        self.assertEqual(indexed.loc[1990, "value"], 1000)
        self.assertEqual(indexed.loc[2024, "value"], 35000)
        self.assertEqual(indexed.loc[2025, "value"], 135)
        transition = transitions.iloc[0]
        self.assertAlmostEqual(transition["boundary_growth_percent"], (135 / 35000 - 1) * 100)
        self.assertAlmostEqual(transition["incoming_growth_percent"], (135 / 134 - 1) * 100)

    def test_egeda_csv_rejects_missing_and_duplicate_values(self):
        self.config["01_AUS"]["historical_source"] = "EGEDA"
        path = self.data_dir / gdp_sources.SOURCE_FILES["EGEDA"]
        original = pd.read_csv(path)
        data = original.copy()
        data.loc[data.economy.eq("01AUS"), "2000"] = np.nan
        data.to_csv(path, index=False)
        with self.assertRaisesRegex(ValueError, "01_AUS.*2000"):
            self.load(["01_AUS"])
        pd.concat([original, original[original.economy.eq("01AUS")]]).to_csv(path, index=False)
        with self.assertRaisesRegex(ValueError, "duplicate GDP years"):
            self.load(["01_AUS"])

    def test_custom_history_both_economies_and_ct_projection(self):
        for row in self.config.values():
            row["historical_source"] = "Custom"
        self.config["18_CT"]["projection_override"] = "Custom"
        values, transitions = self.load()
        indexed = values.set_index(["economy_code", "year"])
        self.assertEqual(indexed.loc[("01_AUS", 1990), "value"], 1100)
        self.assertEqual(indexed.loc[("18_CT", 2024), "value"], 1234)
        self.assertEqual(indexed.loc[("18_CT", 2032), "value"], 1242)
        self.assertEqual(indexed.loc[("18_CT", 2034), "value"], 1244)
        self.assertEqual(indexed.loc[("18_CT", 2032), "period"], "projection_override")
        transition = transitions[(transitions.economy_code == "18_CT") & (transitions.year == 2032)].iloc[0]
        self.assertAlmostEqual(transition["incoming_growth_percent"], (1242 / 1241 - 1) * 100)

    def test_configurable_historical_end_and_missing_selected_source(self):
        self.config["01_AUS"].update(historical_source="IMF", historical_end_year=2022)
        values, _ = self.load(["01_AUS"])
        self.assertEqual(values.loc[values.year == 2022, "source"].iloc[0], "IMF")
        self.assertEqual(values.loc[values.year == 2023, "source"].iloc[0], "WDI")
        self.config["18_CT"].update(historical_source="WDI")
        self.edit_source("WDI", lambda data: data[data.economy_code != "18_CT"])
        with self.assertRaisesRegex(ValueError, "18_CT.*1990"):
            self.load(["18_CT"])

    def test_missing_duplicate_and_invalid_values_fail(self):
        path = self.data_dir / gdp_sources.SOURCE_FILES["WDI"]
        original = pd.read_csv(path)
        mask = (original.economy_code == "01_AUS") & (original.year == 2000)
        for value in [None, 0, -1, float("inf"), "not-a-number"]:
            with self.subTest(value=value):
                data = original.copy()
                data["value"] = data["value"].astype(object)
                data.loc[mask, "value"] = value
                data.to_csv(path, index=False)
                with self.assertRaisesRegex(ValueError, "01_AUS.*2000"):
                    self.load(["01_AUS"])
        original.loc[~mask].to_csv(path, index=False)
        with self.assertRaisesRegex(ValueError, "01_AUS.*2000"):
            self.load(["01_AUS"])
        pd.concat([original, original.loc[mask]]).to_csv(path, index=False)
        with self.assertRaisesRegex(ValueError, "duplicate GDP years"):
            self.load(["01_AUS"])

    def test_custom_projections_must_exist_and_be_continuous(self):
        self.config["18_CT"]["projection_override"] = "Custom"
        path = self.data_dir / gdp_sources.SOURCE_FILES["Custom"]
        original = pd.read_csv(path)
        mask = original.economy_code.eq("18_CT")
        for years, message in [
            ([2032, 2033, 2034], "no eligible"),
            ([2032], "2032"),
            ([2033], "2033"),
        ]:
            with self.subTest(years=years):
                data = original.copy()
                data.loc[mask & data.year.isin(years), "value"] = np.nan
                data.to_csv(path, index=False)
                with self.assertRaisesRegex(ValueError, message):
                    self.load(["18_CT"])
        data = pd.concat([original, original[mask & original.year.eq(2032)]])
        data.to_csv(path, index=False)
        with self.assertRaisesRegex(ValueError, "duplicate GDP years"):
            self.load(["18_CT"])
        data = original.copy()
        data["value"] = data["value"].astype(object)
        data.loc[mask & data.year.eq(2034), "value"] = "NaN"
        data.to_csv(path, index=False)
        with self.assertRaisesRegex(ValueError, "2034"):
            self.load(["18_CT"])

    def test_unselected_custom_data_is_ignored(self):
        self.edit_source("Custom", lambda data: pd.concat([
            data.assign(value="invalid"),
            data.iloc[[0]].assign(value="invalid"),
        ]))
        values, _ = self.load()
        self.assertFalse(values["source"].eq("Custom").any())
        self.config["18_CT"]["historical_source"] = "Custom"
        self.edit_source("Custom", lambda data: data.assign(
            value=np.where(data.economy_code.eq("18_CT") & data.year.le(2024), 100, data.value)
        ))
        values, _ = self.load(["18_CT"])
        self.assertEqual(values.loc[values.year == 2024, "value"].iloc[0], 100)

    def test_transition_incoming_growth_absent_when_previous_value_unusable(self):
        self.config["01_AUS"]["projection_override"] = "Custom"
        self.edit_source("Custom", lambda data: data.loc[~(
            data.economy_code.eq("01_AUS") & data.year.eq(2025)
        )])
        _, transitions = self.load(["01_AUS"])
        self.assertTrue(pd.isna(transitions.loc[transitions.year == 2026, "incoming_growth_percent"].iloc[0]))


if __name__ == "__main__":
    unittest.main()
