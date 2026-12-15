import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "macro_model"))

import core
import gdp_sources
import generate_samples


class GDPSampleIntegrationTests(unittest.TestCase):
    def test_initial_sample_and_reports(self):
        baseline = pd.read_csv(ROOT / "sample_wide_input.csv")
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            (directory / "sample_wide_input.csv").write_bytes(
                (ROOT / "sample_wide_input.csv").read_bytes()
            )
            provenance_path = directory / "provenance.csv"
            transitions_path = directory / "transitions.csv"
            with patch.object(generate_samples, "APP_DIR", directory), \
                 patch.object(generate_samples, "GDP_PROVENANCE_FILE", provenance_path), \
                 patch.object(generate_samples, "GDP_TRANSITIONS_FILE", transitions_path):
                written = generate_samples.refresh_streamlit_samples()
            self.assertEqual(written, ["sample_wide_input.csv", "provenance.csv", "transitions.csv"])
            generated = pd.read_csv(directory / "sample_wide_input.csv")
            provenance = pd.read_csv(provenance_path)
            transitions = pd.read_csv(transitions_path)

        core.validate_wide_model_input(generated)
        self.assertEqual(list(generated.columns), list(baseline.columns))
        self.assertEqual(len(generated), 21 * 71)
        pd.testing.assert_frame_equal(
            generated.drop(columns=core.GDP_VARIABLE),
            baseline.drop(columns=core.GDP_VARIABLE), check_exact=True,
        )
        selected, expected_transitions = gdp_sources.load_default_gdp()
        sample = generated.set_index(["economy_code", "year"])
        baseline = baseline.set_index(["economy_code", "year"])
        hist = selected.loc[selected.period != "projection_override"].set_index(["economy_code", "year"])
        self.assertEqual(len(hist), 762)
        np.testing.assert_allclose(
            sample.loc[hist.index, core.GDP_VARIABLE],
            baseline.loc[hist.index, core.GDP_VARIABLE],
            rtol=1e-12,
            atol=1e-12,
        )
        overrides = selected.loc[selected.period.eq("projection_override")].set_index(["economy_code", "year"])
        self.assertEqual(len(overrides), 11)
        np.testing.assert_allclose(sample.loc[overrides.index, core.GDP_VARIABLE], overrides["value"], rtol=1e-12)
        supplied = selected.set_index(["economy_code", "year"])
        self.assertTrue(sample.loc[~sample.index.isin(supplied.index), core.GDP_VARIABLE].isna().all())

        expected = selected.groupby(["economy_code", "economy", "period", "source"], sort=False, as_index=False).agg(
            start_year=("year", "min"), end_year=("year", "max"), observations=("year", "size")
        )
        pd.testing.assert_frame_equal(provenance, expected, check_dtype=False)
        pd.testing.assert_frame_equal(transitions, expected_transitions, check_dtype=False)

    def test_bundled_runtime_uses_embedded_values_without_reading_sources(self):
        sample = pd.read_csv(ROOT / "sample_wide_input.csv")
        sample = sample[sample.economy_code.isin(["01_AUS", "04_CHL"])].copy()
        params = core.load_gdp_model_parameters()
        expected = sample.loc[sample.year.gt(2025) & sample[core.GDP_VARIABLE].notna()]
        self.assertEqual(len(expected), 11)
        core.validate_wide_model_input(sample)
        read_csv = pd.read_csv

        def guarded_read_csv(path, *args, **kwargs):
            if Path(path).resolve() != ROOT / "config" / "economies.csv":
                raise AssertionError(f"runtime read a GDP source file: {path}")
            return read_csv(path, *args, **kwargs)

        with patch("pandas.read_csv", side_effect=guarded_read_csv):
            result, _, errors = core.run_analysis(core.wide_to_long(sample), params)
        self.assertEqual(errors, [])
        actual = result[result.variable.eq("real_GDP")].set_index(["economy_code", "year"])
        expected = expected.set_index(["economy_code", "year"])[core.GDP_VARIABLE]
        np.testing.assert_array_equal(actual.loc[expected.index, "value"], expected)

    def test_alternative_sources_flow_through_sample_and_reports(self):
        config = gdp_sources.load_default_gdp_scenarios()
        for row in config.values():
            row["historical_source"] = "WDI"
        config["01_AUS"]["historical_source"] = "EGEDA"
        config["01_AUS"]["projection_override"] = "None"
        config["18_CT"]["historical_source"] = "Custom"
        config["18_CT"]["projection_override"] = "Custom"
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            egeda_path = directory / "egeda.csv"
            egeda = pd.DataFrame([{
                "economy": "01AUS", "flows": gdp_sources.EGEDA_FLOW,
                **{year: 10 + year - 1990 for year in range(1990, 2025)},
            }])
            egeda.to_csv(egeda_path, index=False)
            custom_path = directory / "custom.csv"
            custom = pd.read_csv(
                ROOT / "results" / "data" / gdp_sources.SOURCE_FILES["Custom"]
            )
            mask = custom.economy_code.eq("18_CT") & (
                custom.year.between(1990, 2024) | custom.year.between(2032, 2034)
            )
            custom.loc[mask, "value"] = 10000 + custom.loc[mask, "year"]
            custom.to_csv(custom_path, index=False)
            files = {**gdp_sources.SOURCE_FILES, "EGEDA": egeda_path, "Custom": custom_path}
            with patch.object(gdp_sources, "SOURCE_FILES", files), \
                 patch.object(gdp_sources, "load_default_gdp_scenarios", return_value=config):
                sample, provenance, transitions = generate_samples._pipeline_sample_data(include_gdp_reports=True)

        data = sample.set_index(["economy_code", "year"])[core.GDP_VARIABLE]
        self.assertEqual(data["01_AUS", 1990], 10000)
        self.assertEqual(data["01_AUS", 2024], 44000)
        self.assertTrue(pd.isna(data["01_AUS", 2026]))
        self.assertEqual(data["18_CT", 1990], 11990)
        self.assertEqual(data["18_CT", 2024], 12024)
        self.assertEqual(data["18_CT", 2032], 12032)
        self.assertEqual(data["18_CT", 2034], 12034)
        self.assertTrue(pd.isna(data["18_CT", 2035]))
        for code, period, source, start, end in [
            ("01_AUS", "historical", "EGEDA", 1990, 2024),
            ("18_CT", "historical", "Custom", 1990, 2024),
            ("18_CT", "projection_override", "Custom", 2032, 2034),
        ]:
            row = provenance.loc[(provenance.economy_code == code) & (provenance.period == period)].iloc[0]
            self.assertEqual((row["source"], row["start_year"], row["end_year"]), (source, start, end))
        transition = transitions.loc[(transitions.economy_code == "18_CT") & (transitions.year == 2032)].iloc[0]
        self.assertEqual((transition["from_source"], transition["to_source"]), ("IMF", "Custom"))
        self.assertAlmostEqual(transition["boundary_growth_percent"], (data["18_CT", 2032] / data["18_CT", 2031] - 1) * 100)
        self.assertTrue(pd.isna(transition["incoming_growth_percent"]))
        subset = sample[sample.economy_code.isin(["01_AUS", "18_CT"])]
        result, inputs, errors = core.run_analysis(
            core.wide_to_long(subset), core.load_gdp_model_parameters()
        )
        self.assertEqual(errors, [])
        model_input = inputs["input_data"].set_index(["economy_code", "year"])
        self.assertEqual(model_input.loc[("01_AUS", 1990), "real_output"], 10000)
        self.assertEqual(model_input.loc[("18_CT", 2024), "real_output"], 12024)
        output = result[result.variable.eq("real_GDP")].set_index(["economy_code", "year"])
        self.assertEqual(output.loc[("01_AUS", 2024), "value"], 44000)
        self.assertEqual(output.loc[("18_CT", 2024), "value"], 12024)
        self.assertEqual(output.loc[("18_CT", 2032), "value"], 12032)
        initial = pd.read_csv(ROOT / "sample_wide_input.csv")
        initial_value = initial.loc[initial.economy_code.eq("01_AUS") & initial.year.eq(2026), core.GDP_VARIABLE].iloc[0]
        self.assertNotEqual(output.loc[("01_AUS", 2026), "value"], initial_value)

    def test_rejects_selected_gdp_beyond_sample_horizon(self):
        selected, transitions = gdp_sources.load_default_gdp()
        extra = selected.iloc[[0]].copy()
        extra["year"] = core.FINAL_YEAR + 1
        with patch.object(generate_samples, "load_default_gdp", return_value=(pd.concat([selected, extra]), transitions)):
            with self.assertRaisesRegex(ValueError, "exceed the sample horizon"):
                generate_samples._pipeline_sample_data()


class GDPSourceAvailabilityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.economies = pd.DataFrame({"economy_code": ["01_AUS"], "economy": ["Australia"]})
        self.config = {
            "01_AUS": dict(historical_source="WDI", historical_end_year=2024,
                           near_term_source="WDI", near_term_end_year=2025,
                           projection_override="None"),
        }
        for filename in gdp_sources.SOURCE_FILES.values():
            (self.root / filename).write_text("fixture", encoding="utf-8")
        self.sample_path = self.root / "sample_wide_input.csv"
        self.provenance_path = self.root / "provenance.csv"
        self.transitions_path = self.root / "transitions.csv"
        self.outputs = [self.sample_path, self.provenance_path, self.transitions_path]
        for path in self.outputs:
            path.write_bytes(b"existing valid output\n")
        self.gdp = pd.DataFrame({
            "economy_code": "01_AUS", "year": range(1990, 2028), "value": 1000.0,
        })

    @contextmanager
    def configured(self):
        with patch.object(generate_samples, "RESULTS_DATA_DIR", self.root), \
             patch.object(generate_samples, "APP_DIR", self.root), \
             patch.object(generate_samples, "GDP_PROVENANCE_FILE", self.provenance_path), \
             patch.object(generate_samples, "GDP_TRANSITIONS_FILE", self.transitions_path), \
             patch.object(gdp_sources, "load_economies", return_value=self.economies), \
             patch.object(gdp_sources, "load_default_gdp_scenarios", return_value=self.config), \
             patch.object(gdp_sources, "_read_source", return_value=self.gdp) as reader:
            yield reader

    def test_missing_selected_sources_raise_before_refresh_or_fallback(self):
        for choice in ["WDI", "IMF", "EGEDA", "Custom"]:
            with self.subTest(source=choice):
                self.config["01_AUS"].update(
                    historical_source=choice if choice != "Custom" else "WDI",
                    near_term_source="IMF" if choice == "IMF" else "WDI",
                    projection_override="Custom" if choice == "Custom" else "None",
                )
                path = self.root / gdp_sources.SOURCE_FILES[choice]
                path.unlink()
                try:
                    with self.configured():
                        for operation in [
                            generate_samples._pipeline_sample_data,
                            generate_samples.refresh_streamlit_samples,
                            generate_samples.make_sample_data,
                        ]:
                            with self.assertRaisesRegex(FileNotFoundError, f"Selected {choice} GDP source.*01_AUS"):
                                operation()
                    for output in self.outputs:
                        self.assertEqual(output.read_bytes(), b"existing valid output\n")
                finally:
                    path.write_text("fixture", encoding="utf-8")

    def test_unselected_gdp_files_are_not_required(self):
        self.config["01_AUS"].update(historical_source="IMF", near_term_source="IMF")
        for choice in ["WDI", "EGEDA", "Custom"]:
            (self.root / gdp_sources.SOURCE_FILES[choice]).unlink()
        pd.DataFrame([{
            "economy_code": "18_CT", "economy": "Chinese Taipei", "year": 1990,
            "variable": "Gross national savings", "value": 30,
        }]).to_csv(self.root / "IMF_to2031.csv", index=False)
        pd.DataFrame([{
            "economy_code": "01_AUS", "economy": "Australia", "year": 2023,
            "variable": "delta", "value": 0.05,
        }]).to_csv(self.root / "PWT_cap_labour_to2023.csv", index=False)
        for filename in core.POPULATION_SCENARIO_FILES.values():
            (self.root / filename).write_text("", encoding="utf-8")
        population = pd.DataFrame([
            {"economy_code": "01_AUS", "economy": "Australia", "year": year, "value": 1000}
            for year in range(1990, 2061)
        ])
        paths = pd.DataFrame([
            {"economy_code": "01_AUS", "year": year,
             **{column: 1000 for column in core.POPULATION_SCENARIO_COLUMNS.values()}}
            for year in range(1990, 2061)
        ])
        self.sample_path.unlink()
        with self.configured() as reader, \
             patch.object(generate_samples, "load_economies", return_value=self.economies), \
             patch.object(generate_samples, "load_default_population", return_value=population), \
             patch.object(generate_samples, "load_population_sensitivity_paths", return_value=paths):
            sample = generate_samples._pipeline_sample_data()
        self.assertEqual(len(sample), 71)
        self.assertEqual({call.args[0] for call in reader.call_args_list}, {"IMF"})
        self.assertEqual(sample.loc[sample.year.eq(2025), core.GDP_VARIABLE].iloc[0], 1000)

    def test_unselected_imf_gdp_file_is_still_required_for_savings(self):
        (self.root / gdp_sources.SOURCE_FILES["IMF"]).unlink()
        with self.configured() as reader:
            with self.assertRaisesRegex(FileNotFoundError, "Chinese Taipei historical savings source"):
                generate_samples.refresh_streamlit_samples()
        self.assertEqual({call.args[0] for call in reader.call_args_list}, {"WDI"})
        for output in self.outputs:
            self.assertEqual(output.read_bytes(), b"existing valid output\n")

    def test_explicit_synthetic_demo_does_not_read_configured_sources(self):
        with patch.object(generate_samples, "load_default_gdp", side_effect=AssertionError("unexpected source read")):
            sample = generate_samples.make_sample_data(synthetic=True)
        self.assertEqual(sample.economy_code.nunique(), 21)


if __name__ == "__main__":
    unittest.main()
