import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pyarrow as pa
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core


class PopulationUITests(unittest.TestCase):
    def chart_values(self, app):
        chart = app.get("vega_lite_chart")[0]
        arrow_data = chart.proto.datasets[0].data.data
        return pa.ipc.open_stream(arrow_data).read_all().to_pandas()

    def apec_map_data(self, app):
        chart = app.get("vega_lite_chart")[0]
        for dataset in chart.proto.datasets:
            try:
                data = pa.ipc.open_stream(dataset.data.data).read_all().to_pandas()
            except pa.ArrowInvalid:
                continue
            if {"economy_code", "value", "Indicator", "Year", "Value"} <= set(
                data.columns
            ):
                return data
        self.fail("APEC map data was not found in the chart datasets")

    def ranking_markdown_values(self, app, economy_count):
        markdown_values = [element.value for element in app.markdown]
        heading = "##### Ranking Changes (2025–2060)"
        start = markdown_values.index(heading) + 1
        return markdown_values[start:start + 4 * economy_count]

    def app_with_population(
        self, view, custom, economy_code=None, data_source="uploaded",
        population_view=None, low_missing_year=None, partial_upload=False,
    ):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        requested_codes = None
        if view == "📈 Economy Comparison" and economy_code is not None:
            requested_codes = (
                list(economy_code)
                if isinstance(economy_code, (list, tuple, set))
                else [economy_code]
            )
        elif view == "👥 Population Scenarios" and economy_code is not None:
            requested_codes = (
                list(economy_code)
                if isinstance(economy_code, (list, tuple, set))
                else [economy_code]
            )
        elif economy_code is not None or partial_upload:
            if economy_code is None:
                economy_code = "01_AUS"
            if isinstance(economy_code, (list, tuple, set)):
                data = data[data["economy_code"].isin(economy_code)].copy()
            else:
                data = data[data["economy_code"] == economy_code].copy()
        if custom:
            data["population_1jan_custom"] = data["population_1jan"]
        if low_missing_year is not None:
            data.loc[
                data["year"] == low_missing_year, "population_1jan_low"
            ] = None
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = data
        app.session_state["data_label"] = "uploaded test data"
        app.session_state["active_view"] = view
        app.session_state["data_source"] = data_source
        if population_view is not None:
            app.session_state["population_view"] = population_view
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        if requested_codes and view == "📈 Economy Comparison":
            economy_select = next(
                element
                for element in app.multiselect
                if element.label == "Select Economies to display"
            )
            economy_select.set_value(requested_codes).run(timeout=120)
            self.assertFalse(app.exception, [element.value for element in app.exception])
        elif (
            requested_codes
            and view == "👥 Population Scenarios"
            and population_view == "By Economy"
        ):
            economy_select = next(
                element for element in app.selectbox if element.label == "Economy"
            )
            economy_names = (
                data.drop_duplicates("economy_code")
                .set_index("economy_code")["economy"]
                .to_dict()
            )
            requested_code = requested_codes[0]
            economy_select.set_value(
                f"{economy_names[requested_code]} ({requested_code})"
            ).run(timeout=120)
            self.assertFalse(app.exception, [element.value for element in app.exception])
        return app

    def app_with_view(self, view, data=None, data_source="uploaded"):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        if data is not None:
            app.session_state["df_wide"] = data
            app.session_state["data_label"] = "uploaded test data"
        app.session_state["active_view"] = view
        app.session_state["data_source"] = data_source
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        return app

    def file_uploader(self, app, label):
        return next(
            element for element in app.get("file_uploader")
            if element.label == label
        )

    def test_model_csv_upload_errors_are_reported(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
        self.assertFalse(app.exception, [element.value for element in app.exception])

        invalid_files = [
            ("empty.csv", b"", "No columns to parse"),
            ("invalid-utf8.csv", b"\xff\xfe\xfa", "codec can't decode"),
        ]
        for filename, content, expected_message in invalid_files:
            with self.subTest(filename=filename):
                self.file_uploader(app, "Upload Model Input Data CSV").set_value(
                    (filename, content, "text/csv")
                ).run(timeout=120)
                self.assertFalse(
                    app.exception, [element.value for element in app.exception]
                )
                self.assertTrue(
                    any(expected_message in item.value for item in app.error)
                )
                self.assertEqual(app.get("vega_lite_chart"), [])

    def test_model_csv_upload_switches_dataset_without_reusing_results(self):
        app = self.app_with_view("🌏 APEC Overview")
        sample_path = ROOT / "sample_wide_input.csv"
        sample = pd.read_csv(sample_path)

        self.file_uploader(app, "Upload Model Input Data CSV").set_value(
            ("sample_wide_input.csv", sample_path.read_bytes(), "text/csv")
        )
        app.session_state["active_view"] = "🌏 APEC Overview"
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(app.get("vega_lite_chart"))

        partial = sample[sample["economy_code"].isin(["01_AUS", "18_CT"])]
        self.file_uploader(app, "Upload Model Input Data CSV").set_value(
            (
                "partial_wide_input.csv",
                partial.to_csv(index=False).encode("utf-8"),
                "text/csv",
            )
        )
        app.session_state["active_view"] = "🌏 APEC Overview"
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(
            any("Missing economies" in item.value for item in app.warning)
        )
        self.assertEqual(app.get("vega_lite_chart"), [])
        self.assertEqual(app.dataframe, [])
        self.assertFalse(
            {
                "⬇️ Download Combined Results (Long Format CSV)",
                "⬇️ Download Combined Results (Wide Format CSV)",
                "⬇️ Download LEAP Input CSV",
            }
            & {item.label for item in app.get("download_button")}
        )

        invalid = sample.copy()
        invalid.loc[
            invalid["economy_code"].eq("01_AUS")
            & invalid["year"].eq(2025),
            "population_1jan",
        ] = 0
        self.file_uploader(app, "Upload Model Input Data CSV").set_value(
            (
                "invalid_population.csv",
                invalid.to_csv(index=False).encode("utf-8"),
                "text/csv",
            )
        )
        app.session_state["active_view"] = "🌏 APEC Overview"
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(
            any("01_AUS 2025 population_1jan" in item.value for item in app.error)
        )
        self.assertEqual(app.get("vega_lite_chart"), [])
        self.assertEqual(app.dataframe, [])

        self.file_uploader(app, "Upload Model Input Data CSV").set_value(
            ("malformed.csv", b'"unterminated\n1,2\n', "text/csv")
        )
        app.session_state["active_view"] = "🌏 APEC Overview"
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(
            any("Could not read uploaded model input" in item.value for item in app.error)
        )
        self.assertEqual(app.get("vega_lite_chart"), [])
        self.assertFalse(
            any(
                item.label in {
                    "⬇️ Download Combined Results (Long Format CSV)",
                    "⬇️ Download Combined Results (Wide Format CSV)",
                    "⬇️ Download LEAP Input CSV",
                }
                for item in app.get("download_button")
            )
        )

    def test_uploaded_custom_population_and_invalid_gdp_across_views(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        australia = data["economy_code"].eq("01_AUS")
        data["population_1jan_custom"] = float("nan")
        data.loc[australia, "population_1jan_custom"] = data.loc[
            australia, "population_1jan"
        ]
        future = australia & data["year"].ge(2026)
        data.loc[future, "population_1jan_custom"] *= 1.1
        app = self.app_with_view("👥 Population Scenarios")
        self.file_uploader(app, "Upload Model Input Data CSV").set_value(
            ("custom.csv", data.to_csv(index=False).encode(), "text/csv")
        )
        app.session_state["population_view"] = "By Economy"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertFalse(app.warning, [item.value for item in app.warning])
        self.assertEqual(len(app.get("vega_lite_chart")), 2)
        next(item for item in app.selectbox if item.label == "Scenarios").set_value(
            "Custom"
        ).run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertFalse(app.warning, [item.value for item in app.warning])

        uploaded = app.session_state["df_wide"]
        custom, errors = core.run_uploaded_population_scenario(
            uploaded, "Custom", core.load_gdp_model_parameters(), economy="01_AUS"
        )
        self.assertEqual(errors, [])
        custom_gdp = custom.loc[
            custom["variable"].eq("real_GDP") & custom["year"].eq(2060), "value"
        ].iloc[0]
        custom_population = data.loc[future & data["year"].eq(2060), "population_1jan_custom"].iloc[0]
        population_chart = self.chart_values(app)
        plotted_population = population_chart.loc[
            population_chart["year"].eq(2060), "value"
        ].iloc[0]
        self.assertAlmostEqual(plotted_population, custom_population)
        gdp_chart = app.get("vega_lite_chart")[1]
        gdp_data = pa.ipc.open_stream(gdp_chart.proto.datasets[0].data.data).read_all().to_pandas()
        self.assertAlmostEqual(
            gdp_data.loc[gdp_data["year"].eq(2060), "value"].iloc[0], custom_gdp
        )

        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        next(item for item in app.radio if item.label == "Population Scenario").set_value(
            "Custom"
        )
        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        deep_gdp = self.chart_values(app)
        self.assertAlmostEqual(
            deep_gdp.loc[deep_gdp["year"].eq(2060), "value"].iloc[0], custom_gdp
        )

        default, _, errors = core.run_analysis(
            core.wide_to_long(uploaded), core.load_gdp_model_parameters()
        )
        self.assertEqual(errors, [])
        default_gdp = default.loc[
            default["economy_code"].eq("01_AUS")
            & default["variable"].eq("real_GDP")
            & default["year"].eq(2060), "value"
        ].iloc[0]
        app.session_state["active_view"] = "📈 Economy Comparison"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        chart = self.chart_values(app)
        self.assertAlmostEqual(
            chart.loc[chart["year"].eq(2060) & chart["series"].eq("01_AUS"), "plot_value"].iloc[0],
            default_gdp,
        )
        app.session_state["active_view"] = "🌏 APEC Overview"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertTrue(app.get("vega_lite_chart"))
        map_data = self.apec_map_data(app)
        default_population = default.loc[
            default["economy_code"].eq("01_AUS")
            & default["variable"].eq("population")
            & default["year"].eq(2025), "value"
        ].iloc[0]
        self.assertAlmostEqual(
            map_data.loc[map_data["economy_code"].eq("01_AUS"), "value"].iloc[0],
            default_population / 1000,
        )
        app.session_state["active_view"] = "📋 Combined Results & Export"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        table = app.dataframe[0].value
        self.assertAlmostEqual(
            table.loc[
                table["economy_code"].eq("01_AUS") & table["year"].eq(2060)
                & table["variable"].eq("real_GDP"), "value"
            ].iloc[0], default_gdp,
        )

        data.loc[australia & data["year"].eq(2026), "Real GDP PPP 2021 USD"] = 0
        self.file_uploader(app, "Upload Model Input Data CSV").set_value(
            ("invalid-gdp.csv", data.to_csv(index=False).encode(), "text/csv")
        )
        for view in [
            "👥 Population Scenarios", "🔍 Economy Deep Dive",
            "📈 Economy Comparison", "🌏 APEC Overview",
            "📋 Combined Results & Export",
        ]:
            with self.subTest(view=view):
                app.session_state["active_view"] = view
                app.run(timeout=120)
                self.assertFalse(app.exception, [item.value for item in app.exception])
                self.assertTrue(any("01_AUS 2026" in item.value for item in app.error))
                self.assertEqual(app.get("vega_lite_chart"), [])
                self.assertEqual(app.dataframe, [])
                self.assertNotIn(
                    "⬇️ Download Combined Results (Long Format CSV)",
                    {item.label for item in app.get("download_button")},
                )

        data.loc[australia & data["year"].eq(2026), "Real GDP PPP 2021 USD"] = 1_800_000
        data.loc[australia & data["year"].eq(2027), "Real GDP PPP 2021 USD"] = float("nan")
        data.loc[australia & data["year"].eq(2028), "Real GDP PPP 2021 USD"] = 1_900_000
        self.file_uploader(app, "Upload Model Input Data CSV").set_value(
            ("gapped-gdp.csv", data.to_csv(index=False).encode(), "text/csv")
        )
        app.session_state["active_view"] = "👥 Population Scenarios"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertTrue(any("continuous annual values" in item.value for item in app.markdown))
        self.assertTrue(any("complete results" in item.value for item in app.warning))
        self.assertEqual(app.get("vega_lite_chart"), [])
        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        economy = next(item for item in app.selectbox if item.label == "Choose Economy")
        self.assertNotIn("01_AUS", economy.options)
        self.assertTrue(any("continuous annual values" in item.value for item in app.markdown))

    def test_global_parameter_csv_upload_errors_and_valid_upload(self):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
        self.assertNotIn("params", app.session_state)
        invalid_files = [
            ("empty-parameters.csv", b"", "No columns to parse"),
            (
                "malformed-parameters.csv",
                b'"unterminated\n1,2\n',
                "EOF inside string",
            ),
            ("invalid-utf8-parameters.csv", b"\xff\xfe\xfa", "codec can't decode"),
        ]
        for filename, content, expected_message in invalid_files:
            with self.subTest(filename=filename):
                self.file_uploader(app, "Upload Custom Parameters CSV").set_value(
                    (filename, content, "text/csv")
                ).run(timeout=120)
                self.assertFalse(
                    app.exception, [element.value for element in app.exception]
                )
                self.assertTrue(
                    any(
                        "Invalid CSV uploaded. The application has reverted to "
                        "backend default parameters. Please check the file and upload "
                        "a valid CSV to apply custom global parameters." in item.value
                        and expected_message in item.value
                        for item in app.error
                    )
                )
                self.assertNotIn("params", app.session_state)

        valid_parameters = (
            ROOT / "config" / "gdp_model_parameters.csv"
        ).read_bytes()
        self.file_uploader(app, "Upload Custom Parameters CSV").set_value(
            ("valid-parameters.csv", valid_parameters, "text/csv")
        ).run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(
            any("Custom parameters loaded for all 21" in item.value
                for item in app.success)
        )
        self.assertEqual(app.session_state["params"], core.load_gdp_model_parameters())
        self.file_uploader(app, "Upload Custom Parameters CSV").set_value(None).run(timeout=120)
        self.assertNotIn("params", app.session_state)

    def test_deep_dive_reset_restores_backend_defaults(self):
        sample = pd.read_csv(ROOT / "sample_wide_input.csv")
        app = self.app_with_view(
            "🔍 Economy Deep Dive",
            sample[sample["economy_code"].eq("01_AUS")].copy(),
        )
        defaults = core.load_gdp_model_parameters()["01_AUS"]

        alpha = app.number_input(key="deep_dive_01_AUS_alpha_bounded")
        alpha.set_value(0.45)
        next(item for item in app.button if item.label == "Run Model").click().run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"]["alpha"], 0.45
        )

        app.button(key="deep_dive_reset_params_01_AUS").click().run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"], defaults
        )
        self.assertEqual(
            app.number_input(key="deep_dive_01_AUS_alpha_bounded").value,
            defaults["alpha"],
        )
        self.assertNotIn("params", app.session_state)

    def test_deep_dive_reset_uses_global_upload_before_initialization(self):
        sample = pd.read_csv(ROOT / "sample_wide_input.csv")
        app = self.app_with_view(
            "📖 Model Methodology",
            sample[sample["economy_code"].eq("01_AUS")].copy(),
        )
        uploaded = pd.read_csv(ROOT / "config" / "gdp_model_parameters.csv")
        uploaded.loc[uploaded["economy_code"].eq("01_AUS"), "alpha"] = 0.35
        self.file_uploader(app, "Upload Custom Parameters CSV").set_value(
            ("global.csv", uploaded.to_csv(index=False).encode(), "text/csv")
        ).run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        baseline = {
            code: values.copy()
            for code, values in app.session_state["params"].items()
        }
        self.assertEqual(len(baseline), 21)

        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"], baseline["01_AUS"]
        )
        app.number_input(key="deep_dive_01_AUS_alpha_bounded").set_value(0.45)
        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        next(item for item in app.button if item.label == "Run Model").click().run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"]["alpha"], 0.45
        )
        self.assertEqual(app.session_state["params"], baseline)

        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.button(key="deep_dive_reset_params_01_AUS").click().run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"], baseline["01_AUS"]
        )
        self.assertEqual(app.number_input(key="deep_dive_01_AUS_alpha_bounded").value, 0.35)
        self.assertEqual(app.session_state["params"], baseline)

    def test_deep_dive_reset_uses_latest_valid_global_upload_per_economy(self):
        sample = pd.read_csv(ROOT / "sample_wide_input.csv")
        app = self.app_with_view(
            "🔍 Economy Deep Dive",
            sample[sample["economy_code"].isin(["01_AUS", "03_CDA"])].copy(),
        )
        app.number_input(key="deep_dive_01_AUS_alpha_bounded").set_value(0.45)
        next(item for item in app.button if item.label == "Run Model").click().run(timeout=120)
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"]["alpha"], 0.45
        )

        template = pd.read_csv(ROOT / "config" / "gdp_model_parameters.csv")
        for filename, aus_alpha, cda_alpha in [
            ("global-a.csv", 0.35, 0.45),
            ("global-b.csv", 0.3, 0.5),
        ]:
            uploaded = template.copy()
            uploaded.loc[uploaded["economy_code"].eq("01_AUS"), "alpha"] = aus_alpha
            uploaded.loc[uploaded["economy_code"].eq("03_CDA"), "alpha"] = cda_alpha
            self.file_uploader(app, "Upload Custom Parameters CSV").set_value(
                (filename, uploaded.to_csv(index=False).encode(), "text/csv")
            ).run(timeout=120)
            self.assertFalse(app.exception, [item.value for item in app.exception])
            self.assertEqual(app.session_state["params"]["01_AUS"]["alpha"], aus_alpha)
            self.assertEqual(
                app.session_state["deep_dive_applied_params_01_AUS"]["alpha"], 0.45
            )
            if filename == "global-a.csv":
                first_baseline = {
                    code: values.copy()
                    for code, values in app.session_state["params"].items()
                }
                app.button(key="deep_dive_reset_params_01_AUS").click().run(timeout=120)
                self.assertFalse(app.exception, [item.value for item in app.exception])
                self.assertEqual(
                    app.session_state["deep_dive_applied_params_01_AUS"],
                    first_baseline["01_AUS"],
                )
                self.assertEqual(app.session_state["params"], first_baseline)
                app.number_input(key="deep_dive_01_AUS_alpha_bounded").set_value(0.45)
                next(item for item in app.button if item.label == "Run Model").click().run(timeout=120)
                self.assertEqual(
                    app.session_state["deep_dive_applied_params_01_AUS"]["alpha"], 0.45
                )

        baseline = {
            code: values.copy()
            for code, values in app.session_state["params"].items()
        }
        self.file_uploader(app, "Upload Custom Parameters CSV").set_value(
            ("invalid.csv", b"economy_code,alpha\n01_AUS,0.4\n", "text/csv")
        ).run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertTrue(
            any(
                "Invalid CSV uploaded. The application has reverted to "
                "backend default parameters. Please check the file and upload "
                "a valid CSV to apply custom global parameters." in item.value
                for item in app.error
            )
        )
        self.assertNotIn("params", app.session_state)
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"]["alpha"], 0.45
        )
        self.assertEqual(app.number_input(key="deep_dive_01_AUS_alpha_bounded").value, 0.45)

        app.button(key="deep_dive_reset_params_01_AUS").click().run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        defaults = core.load_gdp_model_parameters()
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"], defaults["01_AUS"]
        )
        self.assertEqual(app.number_input(key="deep_dive_01_AUS_alpha_bounded").value, 0.4)
        self.assertNotIn("params", app.session_state)

        self.file_uploader(app, "Upload Custom Parameters CSV").set_value(
            ("global-retry.csv", uploaded.to_csv(index=False).encode(), "text/csv")
        ).run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(app.session_state["params"], baseline)
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"], defaults["01_AUS"]
        )
        app.button(key="deep_dive_reset_params_01_AUS").click().run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(
            app.session_state["deep_dive_applied_params_01_AUS"], baseline["01_AUS"]
        )
        self.assertEqual(app.number_input(key="deep_dive_01_AUS_alpha_bounded").value, 0.3)
        self.assertEqual(app.session_state["params"], baseline)

        next(item for item in app.selectbox if item.label == "Choose Economy").set_value(
            "03_CDA"
        ).run(timeout=120)
        app.number_input(key="deep_dive_03_CDA_alpha_bounded").set_value(0.35)
        next(item for item in app.button if item.label == "Run Model").click().run(timeout=120)
        self.assertEqual(
            app.session_state["deep_dive_applied_params_03_CDA"]["alpha"], 0.35
        )
        self.assertEqual(app.session_state["params"], baseline)
        app.button(key="deep_dive_reset_params_03_CDA").click().run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(
            app.session_state["deep_dive_applied_params_03_CDA"], baseline["03_CDA"]
        )
        self.assertEqual(app.number_input(key="deep_dive_03_CDA_alpha_bounded").value, 0.5)
        self.assertEqual(app.session_state["params"], baseline)

    def test_deep_dive_parameter_csv_upload_errors_and_valid_upload(self):
        sample = pd.read_csv(ROOT / "sample_wide_input.csv")
        app = self.app_with_view(
            "🔍 Economy Deep Dive",
            sample[sample["economy_code"].eq("01_AUS")].copy(),
        )

        invalid_files = [
            ("empty-australia.csv", b"", "No columns to parse"),
            (
                "malformed-australia.csv",
                b'"unterminated\n1,2\n',
                "EOF inside string",
            ),
            ("invalid-utf8-australia.csv", b"\xff\xfe\xfa", "codec can't decode"),
        ]
        for filename, content, expected_message in invalid_files:
            with self.subTest(filename=filename):
                self.file_uploader(app, "Upload Parameters CSV").set_value(
                    (filename, content, "text/csv")
                )
                app.run(timeout=120)
                self.assertFalse(
                    app.exception, [element.value for element in app.exception]
                )
                self.assertTrue(
                    any(
                        "Could not load parameters" in item.value
                        and expected_message in item.value
                        for item in app.error
                    )
                )
                self.assertTrue(app.get("vega_lite_chart"))

        valid_parameters = pd.read_csv(
            ROOT / "config" / "gdp_model_parameters.csv"
        )
        valid_parameters = valid_parameters[
            valid_parameters["economy_code"].eq("01_AUS")
        ]
        self.file_uploader(app, "Upload Parameters CSV").set_value(
            (
                "australia-parameters.csv",
                valid_parameters.to_csv(index=False).encode("utf-8"),
                "text/csv",
            )
        )
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(
            any("Parameters loaded successfully for 01_AUS" in item.value
                for item in app.success)
        )

    def test_full_results_and_leap_export_sections(self):
        app = self.app_with_population(
            "📋 Combined Results & Export", False, economy_code=None
        )
        self.assertIn("#### Full Model Results", {item.value for item in app.markdown})
        self.assertIn("#### LEAP Modelling Input", {item.value for item in app.markdown})
        self.assertIn(
            "Download the prepared macroeconomic projections in the format "
            "required by the LEAP modelling team.",
            {item.value for item in app.caption},
        )

        download_labels = {item.label for item in app.get("download_button")}
        self.assertTrue(
            {
                "⬇️ Download Combined Results (Long Format CSV)",
                "⬇️ Download Combined Results (Wide Format CSV)",
                "⬇️ Download LEAP Input CSV",
            }.issubset(download_labels)
        )

        economy_filter = next(
            item for item in app.multiselect if item.label == "Filter by Economy"
        )
        variable_filter = next(
            item for item in app.multiselect if item.label == "Filter by Variable"
        )
        economy_filter.set_value(["01_AUS"])
        variable_filter.set_value(["population"]).run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertEqual(
            set(app.dataframe[0].value["economy_code"]),
            {"01_AUS"},
        )
        self.assertEqual(
            set(app.dataframe[0].value["variable"]),
            {"population"},
        )
        self.assertIn(
            "⬇️ Download LEAP Input CSV",
            {item.label for item in app.get("download_button")},
        )

    def test_leap_export_ui_blocks_incomplete_results(self):
        app = self.app_with_population(
            "📋 Combined Results & Export", False, economy_code="01_AUS"
        )
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertTrue(
            any("Missing economies" in item.value for item in app.warning)
        )
        self.assertNotIn(
            "⬇️ Download LEAP Input CSV",
            {item.label for item in app.get("download_button")},
        )

    def test_partial_dataset_blocks_all_apec_wide_tabs_but_not_deep_dive(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        partial = data[data["economy_code"].isin(["01_AUS", "18_CT"])].copy()
        app = self.app_with_view("🔍 Economy Deep Dive", partial)
        self.assertTrue(app.get("vega_lite_chart"))

        apec_wide_views = [
            "👥 Population Scenarios",
            "📈 Economy Comparison",
            "🌏 APEC Overview",
            "📋 Combined Results & Export",
        ]
        result_downloads = {
            "⬇️ Download Combined Results (Long Format CSV)",
            "⬇️ Download Combined Results (Wide Format CSV)",
            "⬇️ Download LEAP Input CSV",
        }
        for view in apec_wide_views:
            with self.subTest(view=view):
                app.session_state["active_view"] = view
                app.run(timeout=120)
                self.assertFalse(
                    app.exception, [element.value for element in app.exception]
                )
                self.assertTrue(
                    any(
                        "complete results for all 21 APEC economies" in item.value
                        and "Missing economies" in item.value
                        for item in app.warning
                    )
                )
                self.assertEqual(app.get("vega_lite_chart"), [])
                self.assertEqual(app.dataframe, [])
                self.assertFalse(
                    result_downloads
                    & {item.label for item in app.get("download_button")}
                )

        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(app.get("vega_lite_chart"))
        self.assertTrue(
            any("Loaded dataset includes 2 of 21" in item.value for item in app.caption)
        )

    def test_deep_dive_resets_selection_and_blocks_invalid_replacement(self):
        complete = pd.read_csv(ROOT / "sample_wide_input.csv")
        app = self.app_with_view("🔍 Economy Deep Dive", complete)

        economy_select = next(
            item for item in app.selectbox if item.label == "Choose Economy"
        )
        economy_select.set_value("01_AUS").run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])

        partial = complete[complete["economy_code"].eq("18_CT")].copy()
        app.session_state["df_wide"] = partial
        app.session_state["data_label"] = "partial Chinese Taipei data"
        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertEqual(app.session_state["deep_dive_econ"], "18_CT")
        economy_select = next(
            item for item in app.selectbox if item.label == "Choose Economy"
        )
        self.assertEqual(economy_select.value, "18_CT")
        self.assertEqual(economy_select.options, ["18_CT"])
        self.assertTrue(app.get("vega_lite_chart"))

        selected_parameters = pd.read_csv(
            ROOT / "config" / "gdp_model_parameters.csv"
        )
        selected_parameters = selected_parameters[
            selected_parameters["economy_code"].eq("18_CT")
        ]
        self.file_uploader(app, "Upload Parameters CSV").set_value(
            (
                "chinese-taipei-parameters.csv",
                selected_parameters.to_csv(index=False).encode("utf-8"),
                "text/csv",
            )
        )
        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(
            any(
                "Parameters loaded successfully for 18_CT" in item.value
                for item in app.success
            )
        )

        invalid = partial.copy()
        invalid.loc[invalid["year"].eq(2025), "population_1jan"] = 0
        app.session_state["df_wide"] = invalid
        app.session_state["data_label"] = "invalid Chinese Taipei data"
        app.session_state["active_view"] = "🔍 Economy Deep Dive"
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(
            any(
                "18_CT 2025 population_1jan" in item.value
                for item in app.error
            )
        )
        self.assertEqual(app.get("vega_lite_chart"), [])
        self.assertEqual(app.dataframe, [])

    def test_methodology_is_accessible_without_model_execution(self):
        complete = pd.read_csv(ROOT / "sample_wide_input.csv")
        # Ensure this complete input cannot hit a cached model result.
        unique_row = complete["economy_code"].eq("01_AUS") & complete["year"].eq(1990)
        complete.loc[unique_row, "population_1jan"] += 0.125
        invalid = complete.copy()
        invalid.loc[
            invalid["economy_code"].eq("01_AUS")
            & invalid["year"].eq(2025),
            "population_1jan",
        ] = 0
        partial = complete[complete["economy_code"].eq("01_AUS")].copy()

        def assert_methodology(app):
            self.assertFalse(
                app.exception, [element.value for element in app.exception]
            )
            self.assertIn(
                "APERC Solow-Swan Macroeconomic Model Methodology",
                {element.value for element in app.subheader},
            )
            self.assertEqual(app.get("vega_lite_chart"), [])

        with patch.object(
            core,
            "run_analysis",
            side_effect=AssertionError("Model calculation was triggered"),
        ) as run_analysis:
            app = self.app_with_view("📖 Model Methodology", complete)
            assert_methodology(app)
            run_analysis.assert_not_called()

            app.session_state["df_wide"] = invalid
            app.session_state["active_view"] = "📖 Model Methodology"
            app.run(timeout=120)
            assert_methodology(app)
            self.assertTrue(
                any(
                    "01_AUS 2025 population_1jan" in item.value
                    for item in app.error
                )
            )
            run_analysis.assert_not_called()

            app.session_state["df_wide"] = partial
            app.session_state["active_view"] = "📖 Model Methodology"
            app.run(timeout=120)
            assert_methodology(app)
            run_analysis.assert_not_called()

            del app.session_state["df_wide"]
            app.session_state["active_view"] = "📖 Model Methodology"
            app.run(timeout=120)
            assert_methodology(app)
            self.assertTrue(
                any("No model dataset is loaded" in item.value for item in app.error)
            )
            run_analysis.assert_not_called()

    def test_methodology_is_accessible_without_data_or_valid_input(self):
        app = self.app_with_view("📖 Model Methodology")
        self.assertIn(
            "APERC Solow-Swan Macroeconomic Model Methodology",
            {element.value for element in app.subheader},
        )
        self.assertTrue(
            any("No model dataset is loaded" in item.value for item in app.error)
        )
        self.assertEqual(app.get("vega_lite_chart"), [])

        no_data_overview = self.app_with_view("🌏 APEC Overview")
        self.assertTrue(
            any("No model dataset is loaded" in item.value
                for item in no_data_overview.error)
        )
        self.assertEqual(no_data_overview.get("vega_lite_chart"), [])

        invalid = pd.read_csv(ROOT / "sample_wide_input.csv")
        invalid.loc[
            invalid["economy_code"].eq("01_AUS")
            & invalid["year"].eq(2025),
            "population_1jan",
        ] = 0
        invalid_methodology = self.app_with_view("📖 Model Methodology", invalid)
        self.assertTrue(
            any("01_AUS 2025 population_1jan" in item.value
                for item in invalid_methodology.error)
        )
        self.assertIn(
            "APERC Solow-Swan Macroeconomic Model Methodology",
            {element.value for element in invalid_methodology.subheader},
        )
        self.assertEqual(invalid_methodology.get("vega_lite_chart"), [])

        invalid_overview = self.app_with_view("🌏 APEC Overview", invalid)
        self.assertTrue(
            any("01_AUS 2025 population_1jan" in item.value
                for item in invalid_overview.error)
        )
        self.assertEqual(invalid_overview.get("vega_lite_chart"), [])

        partial = pd.read_csv(ROOT / "sample_wide_input.csv")
        partial = partial[partial["economy_code"].eq("01_AUS")].copy()
        partial_methodology = self.app_with_view("📖 Model Methodology", partial)
        self.assertIn(
            "APERC Solow-Swan Macroeconomic Model Methodology",
            {element.value for element in partial_methodology.subheader},
        )
        self.assertFalse(
            any("01_AUS" in item.value for item in partial_methodology.error)
        )
        self.assertEqual(partial_methodology.get("vega_lite_chart"), [])

        partial_overview = self.app_with_view("🌏 APEC Overview", partial)
        self.assertTrue(
            any("Missing economies" in item.value
                for item in partial_overview.warning)
        )
        self.assertEqual(partial_overview.get("vega_lite_chart"), [])

    def test_data_configuration_summary_tracks_active_dataset(self):
        app = self.app_with_population(
            "🌏 APEC Overview", False, economy_code=None, data_source="bundled"
        )

        bundled_captions = [item.value for item in app.sidebar.caption]
        self.assertIn("**Data loaded:** Bundled sample", bundled_captions)
        self.assertTrue(any(
            "Population:** Configured historical and projection sources; "
            "the 2024–2025 boundary is unadjusted"
            in caption
            for caption in bundled_captions
        ))
        self.assertTrue(any(
            "Non-CT economies: prepared GDP through 2025; model-generated projections "
            "generally begin in 2026"
            in caption
            for caption in bundled_captions
        ))
        self.assertTrue(any(
            "Chinese Taipei: prepared GDP through 2031; model-generated projections generally "
            "begin in 2032"
            in caption
            for caption in bundled_captions
        ))
        self.assertTrue(any(
            "Additional researcher-provided GDP projections may extend the period "
            "before model-generated projections begin."
            in caption
            for caption in bundled_captions
        ))
        self.assertTrue(any(
            caption == "**Economies:** 21" for caption in bundled_captions
        ))
        self.assertFalse(any(
            "Available input years:" in caption for caption in bundled_captions
        ))
        self.assertIn("**Model horizon:** 1990–2060", bundled_captions)
        self.assertFalse(any("Rows:" in caption for caption in bundled_captions))

        uploaded_data = app.session_state["df_wide"]
        uploaded_data = uploaded_data[
            uploaded_data["economy_code"].isin(["01_AUS", "18_CT"])
        ].copy()
        app.session_state["df_wide"] = uploaded_data
        app.session_state["data_source"] = "uploaded"
        app.session_state["data_label"] = "researcher.csv"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])

        uploaded_captions = [item.value for item in app.sidebar.caption]
        self.assertIn(
            "**Data loaded:** Uploaded dataset — researcher.csv",
            uploaded_captions,
        )
        self.assertTrue(any(
            "Population:** Uses the population values provided in the uploaded dataset"
            in caption
            for caption in uploaded_captions
        ))
        self.assertTrue(any(
            "GDP data and projections:** Uses uploaded values. "
            "Model-generated projections begin after "
            "the available GDP data for each economy."
            in caption
            for caption in uploaded_captions
        ))
        self.assertFalse(any(
            "WDI" in caption or "IMF" in caption for caption in uploaded_captions
        ))
        self.assertTrue(any(
            caption == "**Economies:** 2" for caption in uploaded_captions
        ))
        self.assertFalse(any(
            "Available input years:" in caption for caption in uploaded_captions
        ))
        self.assertIn("**Model horizon:** 1990–2060", uploaded_captions)
        self.assertFalse(any("Rows:" in caption for caption in uploaded_captions))

    def test_bundled_population_tab_explains_unharmonised_boundary(self):
        app = self.app_with_population(
            "👥 Population Scenarios", False, data_source="bundled"
        )

        info = "\n".join(element.value for element in app.info)
        self.assertIn("Historical EGEDA values through 2024", info)
        self.assertIn("reference date", info)
        self.assertIn("not harmonised", info)
        self.assertIn("Canada and Singapore", info)
        self.assertIn("Chinese Taipei", info)
        self.assertIn("GDP-per-capita growth", info)

    def test_apec_map_scales_and_actual_tooltip_values_across_years(self):
        app = self.app_with_population(
            "🌏 APEC Overview", False, economy_code=None
        )
        expected_scales = {
            "Population": "sqrt",
            "Real GDP": "sqrt",
            "GDP per capita": "log",
        }
        expected_formats = {
            "Population": ",.1f",
            "Real GDP": ",.0f",
            "GDP per capita": ",.0f",
        }
        expected_legend_titles = {
            "Population": "Population (Millions)",
            "Real GDP": "Real GDP (Billion USD (2021 PPP))",
            "GDP per capita": "GDP per capita (USD (2021 PPP))",
        }
        scheme = {"name": "plasma", "extent": [0.0, 0.75]}

        for indicator, expected_scale in expected_scales.items():
            domain_2025 = None
            for year in [2025, 2060]:
                next(
                    element for element in app.radio
                    if element.label == "Indicator"
                ).set_value(indicator)
                next(
                    element for element in app.slider
                    if element.label == "Model year"
                ).set_value(year)
                app.run(timeout=120)
                self.assertFalse(app.exception, [e.value for e in app.exception])

                spec = json.loads(app.get("vega_lite_chart")[0].proto.spec)
                polygon_layer, marker_layer = spec["layer"][1:3]
                polygon_color = polygon_layer["encoding"]["color"]
                color_scale = polygon_color["scale"]
                self.assertEqual(color_scale["type"], expected_scale)
                self.assertEqual(color_scale["scheme"], scheme)
                self.assertEqual(
                    polygon_color["title"], expected_legend_titles[indicator]
                )
                self.assertEqual(
                    polygon_color["legend"]["format"], ",.0f"
                )
                self.assertEqual(polygon_color["field"], "value")
                if indicator == "GDP per capita":
                    self.assertEqual(
                        polygon_color["legend"]["values"],
                        [2000.0, 10000.0, 50000.0, 200000.0],
                    )
                    self.assertEqual(
                        polygon_color["legend"]["gradientLength"], 240
                    )
                    self.assertFalse(
                        polygon_color["legend"]["labelOverlap"]
                    )
                self.assertEqual(
                    marker_layer["encoding"]["color"]["scale"], color_scale
                )
                self.assertEqual(
                    marker_layer["encoding"]["color"]["legend"],
                    polygon_color["legend"],
                )
                self.assertEqual(
                    polygon_layer["mark"]["stroke"], "#475569"
                )
                self.assertEqual(spec["layer"][0]["mark"]["fill"], "#e6e9ec")
                self.assertEqual(
                    polygon_layer["encoding"]["tooltip"][-1]["field"], "Value"
                )
                self.assertEqual(
                    marker_layer["encoding"]["tooltip"][-1]["field"], "Value"
                )

                if year == 2025:
                    domain_2025 = color_scale["domain"]
                else:
                    self.assertEqual(color_scale["domain"], domain_2025)

                map_data = self.apec_map_data(app)
                self.assertEqual(set(map_data["Year"]), {str(year)})
                self.assertTrue(
                    all(
                        formatted == format(value, expected_formats[indicator])
                        for value, formatted in zip(map_data["value"], map_data["Value"])
                    )
                )
                if indicator == "GDP per capita":
                    self.assertGreater(color_scale["domain"][0], 0)
                    self.assertTrue(
                        map_data["value"].map(
                            lambda value: pd.notna(value) and value > 0
                        ).all()
                    )

    def test_apec_overview_rejects_invalid_population_before_rendering(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        economy_rows = data["economy_code"].eq("01_AUS")
        for year, value in [
            (2025, 0),
            (2030, -100),
            (2040, None),
            (2060, float("inf")),
        ]:
            data.loc[economy_rows & data["year"].eq(year), "population_1jan"] = value
        app = self.app_with_view("🌏 APEC Overview", data)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertTrue(
            any(
                "01_AUS 2025 population_1jan" in item.value
                for item in app.error
            )
        )
        self.assertEqual(app.get("vega_lite_chart"), [])

    def test_population_tab_options_and_default_line(self):
        app = self.app_with_population("👥 Population Scenarios", False)
        self.assertEqual(
            [element.label for element in app.sidebar.radio],
            ["View"],
        )
        self.assertEqual(
            [element.label for element in app.sidebar.selectbox],
            ["Economy", "Scenarios"],
        )
        self.assertEqual(
            [element.label for element in app.sidebar.number_input],
            ["From", "To"],
        )
        self.assertEqual([element.label for element in app.radio], ["View"])
        self.assertEqual(
            [element.label for element in app.selectbox],
            ["Start year", "End year", "Economy", "Scenarios"],
        )
        self.assertEqual(
            [element.label for element in app.number_input],
            ["From", "To"],
        )
        self.assertEqual(app.sidebar.radio[0].value, "Total")
        self.assertEqual(app.sidebar.selectbox[1].value, "All")
        self.assertTrue(app.sidebar.selectbox[0].disabled)

        select = next(
            element for element in app.sidebar.selectbox
            if element.label == "Scenarios"
        )
        self.assertIn("Selected", select.options)
        self.assertNotIn("Custom", select.options)
        charts = app.get("vega_lite_chart")
        self.assertGreaterEqual(len(charts), 2)
        for chart in charts[:2]:
            layers = json.loads(chart.proto.spec)["layer"]
            other, default = layers[:2]
            self.assertEqual(default["mark"], other["mark"])
            self.assertNotIn("strokeDash", default.get("encoding", {}))
            self.assertIn("#172b4d", default["encoding"]["color"]["scale"]["range"])
        app.session_state["df_wide"]["population_1jan_custom"] = (
            app.session_state["df_wide"]["population_1jan"]
        )
        app.run(timeout=120)
        self.assertFalse(app.exception)
        select = next(
            element for element in app.sidebar.selectbox
            if element.label == "Scenarios"
        )
        self.assertIn("Custom", select.options)

    def test_economy_comparison_offers_only_four_variables(self):
        app = self.app_with_population("📈 Economy Comparison", False)
        self.assertEqual(
            [element.label for element in app.sidebar.multiselect],
            ["Select Economies to display"],
        )
        self.assertEqual(
            app.sidebar.multiselect[0].value,
            sorted(app.session_state["df_wide"]["economy_code"].unique())[:6],
        )
        self.assertEqual(
            [element.label for element in app.sidebar.selectbox],
            ["Select Variable"],
        )
        self.assertEqual(
            [element.label for element in app.sidebar.radio],
            ["Display Mode"],
        )
        self.assertEqual(list(app.main.multiselect), [])
        self.assertEqual(list(app.main.selectbox), [])
        self.assertEqual(list(app.main.radio), [])

        variable_select = next(
            element for element in app.selectbox if element.label == "Select Variable"
        )
        option_labels = {
            option[1] if isinstance(option, tuple) else option
            for option in variable_select.options
        }
        expected_labels = {
            "Real GDP (Millions 2021 USD PPP)",
            "Annual Real GDP Growth Rate (%)",
            "GDP Per Capita (2021 USD PPP)",
            "Population (Thousands)",
        }
        self.assertEqual(option_labels, expected_labels)
        self.assertGreaterEqual(len(app.get("vega_lite_chart")), 1)
        self.assertTrue(
            any("Benchmark Year Values" in item.value for item in app.markdown)
        )
        display_mode = next(
            element for element in app.radio if element.label == "Display Mode"
        )
        self.assertEqual(display_mode.value, "Absolute")
        self.assertEqual(
            display_mode.options, ["Absolute", "Indexed (2025 = 100)"]
        )
        self.assertTrue(display_mode.proto.horizontal)
        self.assertFalse(display_mode.disabled)

        variable_select.set_value(
            ("gdp_growth", "Annual Real GDP Growth Rate (%)")
        ).run(timeout=120)
        self.assertFalse(app.exception)
        display_mode = next(
            element for element in app.radio if element.label == "Display Mode"
        )
        self.assertEqual(
            display_mode.options, ["Absolute", "Indexed (2025 = 100)"]
        )
        self.assertEqual(display_mode.value, "Absolute")
        self.assertTrue(display_mode.disabled)

    def test_indexed_comparison_transforms_only_the_chart(self):
        app = self.app_with_population(
            "📈 Economy Comparison",
            False,
            economy_code=["01_AUS", "02_BD"],
        )
        variable_options = {
            "real_GDP": (
                "Real GDP (Millions 2021 USD PPP)",
                "Real GDP Index (2025 = 100)",
            ),
            "GDP_per_capita": (
                "GDP Per Capita (2021 USD PPP)",
                "GDP per Capita Index (2025 = 100)",
            ),
            "population": (
                "Population (Thousands)",
                "Population Index (2025 = 100)",
            ),
        }

        for variable, (variable_label, indexed_title) in variable_options.items():
            variable_select = next(
                element
                for element in app.selectbox
                if element.label == "Select Variable"
            )
            variable_select.set_value((variable, variable_label)).run(timeout=120)
            self.assertFalse(app.exception)

            display_mode = next(
                element for element in app.radio if element.label == "Display Mode"
            )
            self.assertEqual(display_mode.value, "Absolute")
            self.assertFalse(display_mode.disabled)
            self.assertTrue(display_mode.proto.horizontal)
            absolute_values = self.chart_values(app)
            absolute_spec = json.loads(app.get("vega_lite_chart")[0].proto.spec)
            self.assertEqual(absolute_spec["title"], variable_label)
            self.assertEqual(
                absolute_spec["layer"][0]["encoding"]["y"]["title"],
                variable_label,
            )
            self.assertEqual(
                absolute_spec["layer"][2]["encoding"]["tooltip"][1]["title"],
                variable_label,
            )
            self.assertTrue(
                any(
                    item.value == f"{variable_label} (1990–2060)"
                    for item in app.caption
                )
            )
            benchmark_values = app.dataframe[0].value.copy()
            source_data = app.session_state["df_wide"].copy()

            display_mode.set_value("Indexed (2025 = 100)").run(timeout=120)
            self.assertFalse(app.exception)
            indexed_values = self.chart_values(app)
            spec = json.loads(app.get("vega_lite_chart")[0].proto.spec)

            self.assertEqual(spec["title"], indexed_title)
            self.assertEqual(
                spec["layer"][0]["encoding"]["y"]["title"],
                "Index (2025 = 100)",
            )
            tooltip = spec["layer"][2]["encoding"]["tooltip"]
            self.assertEqual(tooltip[1]["title"], "Index (2025 = 100)")
            self.assertTrue(
                any(
                    "indexed to each economy's 2025 value (= 100)" in item.value
                    for item in app.caption
                )
            )
            self.assertEqual(
                set(indexed_values["year"]), set(absolute_values["year"])
            )
            self.assertEqual(
                set(indexed_values["series"]), set(absolute_values["series"])
            )
            for economy_code in absolute_values["series"].unique():
                absolute_series = absolute_values[
                    absolute_values["series"] == economy_code
                ].set_index("year")["plot_value"]
                indexed_series = indexed_values[
                    indexed_values["series"] == economy_code
                ].set_index("year")["plot_value"]
                self.assertAlmostEqual(indexed_series.loc[2025], 100.0)
                self.assertAlmostEqual(
                    indexed_series.loc[2030],
                    absolute_series.loc[2030] / absolute_series.loc[2025] * 100,
                )

            pd.testing.assert_frame_equal(app.dataframe[0].value, benchmark_values)
            pd.testing.assert_frame_equal(app.session_state["df_wide"], source_data)

    def test_indexed_mode_requires_a_valid_2025_baseline(self):
        source_data = pd.read_csv(ROOT / "sample_wide_input.csv")
        baseline_row = (source_data["economy_code"] == "01_AUS") & (
            source_data["year"] == 2025
        )
        source_data.loc[baseline_row, "population_1jan"] = 0
        app = self.app_with_view("📈 Economy Comparison", source_data)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertTrue(
            any(
                "01_AUS 2025 population_1jan" in item.value
                for item in app.error
            )
        )
        self.assertEqual(app.get("vega_lite_chart"), [])

    def test_comparison_cagr_column_for_levels_and_growth(self):
        app = self.app_with_population(
            "📈 Economy Comparison",
            False,
            economy_code=["01_AUS", "02_BD"],
        )
        variable_options = {
            "real_GDP": "Real GDP (Millions 2021 USD PPP)",
            "GDP_per_capita": "GDP Per Capita (2021 USD PPP)",
            "population": "Population (Thousands)",
            "gdp_growth": "Annual Real GDP Growth Rate (%)",
        }
        cagr_column = "CAGR (2025–2060)"

        for variable, variable_label in variable_options.items():
            variable_select = next(
                element
                for element in app.selectbox
                if element.label == "Select Variable"
            )
            variable_select.set_value((variable, variable_label)).run(timeout=120)
            self.assertFalse(app.exception)

            table = app.dataframe[0].value
            chart_values = self.chart_values(app)
            self.assertEqual(table.columns[-1], cagr_column)
            for economy_code in ["01_AUS", "02_BD"]:
                if variable == "gdp_growth":
                    self.assertEqual(table.loc[economy_code, cagr_column], "—")
                else:
                    endpoints = chart_values[
                        (chart_values["series"] == economy_code)
                        & chart_values["year"].isin([2025, 2060])
                    ].set_index("year")["plot_value"]
                    expected = (
                        (endpoints.loc[2060] / endpoints.loc[2025]) ** (1 / 35)
                        - 1
                    ) * 100
                    self.assertEqual(
                        table.loc[economy_code, cagr_column],
                        f"{expected:.2f}%",
                    )

                for year in [1990, 2025, 2030, 2040, 2050, 2060]:
                    table_value = table.loc[economy_code, str(year)]
                    plotted_values = chart_values.loc[
                        (chart_values["series"] == economy_code)
                        & (chart_values["year"] == year),
                        "plot_value",
                    ]
                    if pd.isna(table_value):
                        self.assertTrue(plotted_values.empty)
                    else:
                        self.assertAlmostEqual(
                            table_value,
                            plotted_values.iloc[0],
                        )

    def test_invalid_population_endpoints_are_rejected_before_results(self):
        source_data = pd.read_csv(ROOT / "sample_wide_input.csv")
        end_year_row = (source_data["economy_code"] == "01_AUS") & (
            source_data["year"] == 2060
        )
        source_data.loc[end_year_row, "population_1jan"] = -1
        app = self.app_with_view("📈 Economy Comparison", source_data)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertTrue(
            any(
                "01_AUS 2060 population_1jan" in item.value
                for item in app.error
            )
        )
        self.assertEqual(app.get("vega_lite_chart"), [])

    def test_ranking_ties_movement_and_indexed_mode_independence(self):
        economy_codes = ["01_AUS", "02_BD", "03_CDA", "04_CHL"]
        app = self.app_with_population(
            "📈 Economy Comparison", False, economy_code=economy_codes
        )
        source_data = app.session_state["df_wide"]
        endpoints = {
            "01_AUS": (40, 20),
            "02_BD": (30, 40),
            "03_CDA": (20, 15),
            "04_CHL": (10, 15),
        }
        for economy_code, (start_value, end_value) in endpoints.items():
            for year, value in [(2025, start_value), (2060, end_value)]:
                source_data.loc[
                    (source_data["economy_code"] == economy_code)
                    & (source_data["year"] == year),
                    "population_1jan",
                ] = value

        variable_select = next(
            element for element in app.selectbox if element.label == "Select Variable"
        )
        variable_select.set_value(
            ("population", "Population (Thousands)")
        ).run(timeout=120)
        self.assertFalse(app.exception)
        ranking_values = self.ranking_markdown_values(app, 4)
        self.assertEqual(
            ranking_values,
            [
                "**#2**", "→", ":orange[**#1**]", ":green[↑ Up 1 position]",
                "**#1**", "→", ":blue[**#2**]", ":red[↓ Down 1 position]",
                "**#3**", "→", ":gray[**#3**]", ":gray[→ No change]",
                "**#4**", "→", ":gray[**#3**]", ":green[↑ Up 1 position]",
            ],
        )
        self.assertEqual(
            {element.value for element in app.text},
            {"Australia", "Brunei Darussalam", "Canada", "Chile"},
        )
        ranking_heading = next(
            element for element in app.markdown
            if element.value == "##### Ranking Changes (2025–2060)"
        )
        ranking_caption = (
            "Rankings compare each selected economy's relative position based on the "
            "selected indicator in 2025 and 2060. Positive movement indicates a rise "
            "in relative ranking among the selected economies, not necessarily faster "
            "growth or a larger absolute change in the indicator."
        )
        self.assertFalse(ranking_heading.proto.help)
        self.assertIn(ranking_caption, {element.value for element in app.caption})
        self.assertFalse(
            any(
                "selected economies' indicator values in 2025 and 2060"
                in element.value
                for element in app.caption
            )
        )

        benchmark_values = app.dataframe[0].value.copy()
        display_mode = next(
            element for element in app.radio if element.label == "Display Mode"
        )
        display_mode.set_value("Indexed (2025 = 100)").run(timeout=120)
        self.assertFalse(app.exception)
        self.assertEqual(self.ranking_markdown_values(app, 4), ranking_values)
        pd.testing.assert_frame_equal(app.dataframe[0].value, benchmark_values)

    def test_annual_growth_ranks_higher_raw_rates_first(self):
        economy_codes = ["01_AUS", "02_BD", "03_CDA"]
        app = self.app_with_population(
            "📈 Economy Comparison", False, economy_code=economy_codes
        )
        source_data = app.session_state["df_wide"]
        final_values = {
            "01_AUS": 90_000,
            "02_BD": 80_000,
            "03_CDA": 110_000,
        }
        for economy_code, final_value in final_values.items():
            projection_rows = (
                source_data["economy_code"].eq(economy_code)
                & source_data["year"].between(2026, 2060)
            )
            source_data.loc[
                projection_rows, "Real GDP PPP 2021 USD"
            ] = 100_000
            source_data.loc[
                source_data["economy_code"].eq(economy_code)
                & source_data["year"].eq(2060),
                "Real GDP PPP 2021 USD",
            ] = final_value

        variable_select = next(
            element for element in app.selectbox if element.label == "Select Variable"
        )
        variable_select.set_value(
            ("gdp_growth", "Annual Real GDP Growth Rate (%)")
        ).run(timeout=120)
        self.assertFalse(app.exception)

        chart_values = self.chart_values(app)
        final_growth = chart_values[chart_values["year"] == 2060].set_index(
            "series"
        )["plot_value"]
        self.assertLess(final_growth["01_AUS"], 0)
        self.assertLess(final_growth["02_BD"], final_growth["01_AUS"])
        self.assertGreater(final_growth["03_CDA"], 0)
        economy_names = (
            source_data.drop_duplicates("economy_code")
            .set_index("economy_code")["economy"]
            .to_dict()
        )
        expected_order = [
            economy_names[code]
            for code in final_growth.sort_values(ascending=False).index
        ]
        self.assertEqual([element.value for element in app.text], expected_order)
        ranking_values = self.ranking_markdown_values(app, 3)
        self.assertEqual(
            [ranking_values[index] for index in [2, 6, 10]],
            [":orange[**#1**]", ":blue[**#2**]", ":gray[**#3**]"],
        )

    def test_ranking_includes_all_selected_economies(self):
        app = self.app_with_population(
            "📈 Economy Comparison", False, economy_code=None
        )
        economy_select = next(
            element
            for element in app.multiselect
            if element.label == "Select Economies to display"
        )
        economy_select.set_value(economy_select.options).run(timeout=120)
        self.assertFalse(app.exception)

        selected_names = set(
            app.session_state["df_wide"]["economy"].dropna().unique()
        )
        self.assertEqual(set(element.value for element in app.text), selected_names)
        self.assertEqual(len(app.text), 21)
        self.assertEqual(len(self.ranking_markdown_values(app, 21)), 84)
        self.assertEqual(app.dataframe[0].value.shape[0], 21)

    def test_deep_dive_default_and_custom_options(self):
        app = self.app_with_population("🔍 Economy Deep Dive", False)
        radio = next(element for element in app.radio if element.label == "Population Scenario")
        self.assertIn("Selected", radio.options)
        self.assertNotIn("Custom", radio.options)
        radio.set_value("Default").run(timeout=120)
        self.assertFalse(app.exception)
        default_chart = json.loads(app.get("vega_lite_chart")[1].proto.spec)["layer"][0]
        self.assertEqual(
            default_chart["encoding"]["strokeDash"],
            {
                "condition": {"test": {"field": "series", "oneOf": ["Projection"]}, "value": [6, 4]},
                "value": [1, 0],
            },
        )
        self.assertEqual(default_chart["encoding"]["color"]["scale"]["range"], ["#172b4d", "#172b4d"])
        radio = next(element for element in app.radio if element.label == "Population Scenario")
        radio.set_value("Medium").run(timeout=120)
        self.assertFalse(app.exception)
        medium_chart = json.loads(app.get("vega_lite_chart")[1].proto.spec)["layer"][0]
        self.assertEqual(default_chart["encoding"]["strokeDash"], medium_chart["encoding"]["strokeDash"])
        app.session_state["df_wide"]["population_1jan_custom"] = (
            app.session_state["df_wide"]["population_1jan"]
        )
        app.run(timeout=120)
        self.assertFalse(app.exception)
        radio = next(element for element in app.radio if element.label == "Population Scenario")
        self.assertIn("Custom", radio.options)

    def test_deep_dive_hides_custom_when_medium_and_custom_are_blank(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        data = data[data["economy_code"].eq("01_AUS")].copy()
        data["population_1jan_custom"] = data["population_1jan"]
        app = self.app_with_view("🔍 Economy Deep Dive", data)
        radio = next(item for item in app.radio if item.label == "Population Scenario")
        radio.set_value("Custom").run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])

        loaded = app.session_state["df_wide"]
        missing = loaded["year"].eq(2040)
        loaded.loc[missing, ["population_1jan_medium", "population_1jan_custom"]] = None
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        radio = next(item for item in app.radio if item.label == "Population Scenario")
        self.assertNotIn("Custom", radio.options)
        self.assertEqual(radio.value, "Default")
        self.assertFalse(app.error, [item.value for item in app.error])

        loaded.loc[missing, "population_1jan_custom"] = loaded.loc[
            missing, "population_1jan"
        ]
        app.run(timeout=120)
        radio = next(item for item in app.radio if item.label == "Population Scenario")
        self.assertIn("Custom", radio.options)
        radio.set_value("Custom").run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        self.assertFalse(app.error, [item.value for item in app.error])

    def test_population_scenario_options_follow_selected_economy(self):
        data = pd.read_csv(ROOT / "sample_wide_input.csv")
        data["population_1jan_custom"] = float("nan")
        included = data["economy_code"].isin(["01_AUS", "04_CHL"])
        data.loc[included, "population_1jan_custom"] = data.loc[
            included, "population_1jan"
        ]
        data.loc[
            data["economy_code"].eq("04_CHL") & data["year"].eq(2040),
            "population_1jan_custom",
        ] = float("nan")
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        app.session_state["df_wide"] = data
        app.session_state["data_source"] = "uploaded"
        app.session_state["active_view"] = "👥 Population Scenarios"
        app.session_state["population_view"] = "By Economy"
        app.run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        scenario = next(item for item in app.selectbox if item.label == "Scenarios")
        self.assertIn("Custom", scenario.options)
        scenario.set_value("Custom").run(timeout=120)

        economy = next(item for item in app.selectbox if item.label == "Economy")
        economy.set_value("Chile (04_CHL)").run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        scenario = next(item for item in app.selectbox if item.label == "Scenarios")
        self.assertNotIn("Custom", scenario.options)
        self.assertEqual(scenario.value, "All")

        economy = next(item for item in app.selectbox if item.label == "Economy")
        economy.set_value("Australia (01_AUS)").run(timeout=120)
        self.assertFalse(app.exception, [item.value for item in app.exception])
        scenario = next(item for item in app.selectbox if item.label == "Scenarios")
        self.assertIn("Custom", scenario.options)

    def test_population_caption_is_concise_for_uploaded_data(self):
        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            population_view="By Economy",
        )
        self.assertNotIn(
            "The selected economy is shown for each selected scenario.",
            [element.value for element in app.caption],
        )
        caption = next(
            element.value
            for element in app.caption
            if "population values supplied in the uploaded dataset" in element.value
        )
        self.assertIn("uploaded dataset", caption)
        self.assertNotIn("EGEDA", caption)
        self.assertNotIn("UN DESA", caption)
        self.assertNotIn("Displayed data cover", caption)
        self.assertNotIn("1990–2060", caption)
        self.assertNotIn("For Australia", caption)
        self.assertNotIn("Refresh", caption)
        self.assertNotIn("separate Custom path", caption)

        app.session_state["df_wide"]["population_1jan_custom"] = (
            app.session_state["df_wide"]["population_1jan"]
        )
        app.run(timeout=120)
        caption = next(
            element.value
            for element in app.caption
            if "population values supplied in the uploaded dataset" in element.value
        )
        self.assertIn("separate Custom path is available", caption)
        self.assertIn("distinct from the sources used for Selected", caption)

    def test_population_tab_blocks_incomplete_official_apec_paths(self):
        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            low_missing_year=2000,
        )
        self.assertTrue(
            any(
                "APEC population scenarios are unavailable" in item.value
                and "Low" in item.value
                for item in app.error
            )
        )
        self.assertEqual(app.get("vega_lite_chart"), [])

    def test_bundled_population_caption_uses_economy_specific_selections(self):
        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            economy_code="01_AUS",
            data_source="bundled",
            population_view="By Economy",
        )
        caption = next(
            element.value
            for element in app.caption
            if "researcher-provided Custom projections" in element.value
        )
        self.assertEqual(
            caption,
            "Selected combines historical population data (EGEDA) through 2024 with "
            "researcher-provided Custom projections from 2025 onward.",
        )
        self.assertNotIn("For Australia", caption)
        self.assertNotIn("Displayed data", caption)
        self.assertNotIn("Refresh", caption)

        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            economy_code="05_PRC",
            data_source="bundled",
            population_view="By Economy",
        )
        caption = next(
            element.value
            for element in app.caption
            if "UN DESA Medium" in element.value
        )
        self.assertIn("UN DESA Medium projections from 2025 onward", caption)

        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            economy_code="16_RUS",
            data_source="bundled",
            population_view="By Economy",
        )
        caption = next(
            element.value
            for element in app.caption
            if "Selected combines historical population data (EGEDA)" in element.value
        )
        self.assertIn("historical population data (EGEDA) through 2024", caption)
        self.assertIn("researcher-provided Custom projections from 2025 onward", caption)
        self.assertNotIn("A separate Custom path", caption)

        selections = core.load_default_population_scenarios()
        selections["16_RUS"]["Historical to 2024"] = "Custom"
        with patch.object(core, "load_default_population_scenarios", return_value=selections):
            app.run(timeout=120)
            caption = next(
                element.value
                for element in app.caption
                if "Selected combines historical population data (researcher-provided Custom)" in element.value
            )
            self.assertIn("researcher-provided Custom projections from 2025 onward", caption)
            self.assertNotIn("A separate Custom path", caption)

    def test_total_population_caption_summarizes_sources_and_custom_coverage(self):
        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            economy_code=None,
            data_source="bundled",
            population_view="Total",
        )
        caption = next(
            element.value
            for element in app.caption
            if "Selected combines historical population data" in element.value
        )
        self.assertIn(
            "Aggregate population across the economies under the selected population scenarios.",
            [element.value for element in app.caption],
        )
        self.assertEqual(
            caption,
            "Selected combines historical population data (EGEDA) through 2024 "
            "with the selected projections (UN DESA High or Medium or Low, or researcher-provided Custom) "
            "from 2025 onward. Low, Medium and High share the same historical data and use their respective UN DESA projections.",
        )
        self.assertIn("EGEDA", caption)
        self.assertNotIn("researcher-provided Custom historical", caption)
        self.assertNotIn("Aggregate population", caption)
        self.assertNotIn("separate Custom total", caption)

        selections = core.load_default_population_scenarios()
        selections["16_RUS"]["Historical to 2024"] = "Custom"
        with patch.object(core, "load_default_population_scenarios", return_value=selections):
            app.run(timeout=120)
            caption = next(
                element.value for element in app.caption
                if "Selected combines historical population data" in element.value
            )
            self.assertIn("EGEDA", caption)
            self.assertIn("researcher-provided Custom", caption)
            self.assertIn("researcher-provided Custom", caption)

        data = app.session_state["df_wide"]
        first_economy = data["economy_code"].iloc[0]
        first_economy_rows = data["economy_code"] == first_economy
        data.loc[first_economy_rows, "population_1jan_custom"] = data.loc[
            first_economy_rows, "population_1jan"
        ]
        app.run(timeout=120)
        self.assertTrue(
            any("Custom is not shown in the total" in item.value for item in app.info)
        )
        scenario = next(item for item in app.selectbox if item.label == "Scenarios")
        self.assertNotIn("Custom", scenario.options)
        caption = next(
            element.value
            for element in app.caption
            if "Selected combines historical population data" in element.value
        )
        self.assertNotIn("separate Custom total", caption)

        app.session_state["df_wide"]["population_1jan_custom"] = app.session_state[
            "df_wide"
        ]["population_1jan"]
        app.run(timeout=120)
        scenario = next(item for item in app.selectbox if item.label == "Scenarios")
        self.assertIn("Custom", scenario.options)
        caption = next(
            element.value
            for element in app.caption
            if "Selected combines historical population data" in element.value
        )
        self.assertIn("separate Custom total is available", caption)
        self.assertIn("cover all economies represented", caption)

    def test_uploaded_total_population_caption_does_not_infer_sources(self):
        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            data_source="uploaded",
            population_view="Total",
        )
        caption = next(
            element.value
            for element in app.caption
            if "population values supplied in the uploaded dataset" in element.value
        )
        self.assertIn(
            "Aggregate population across the economies under the selected population scenarios.",
            [element.value for element in app.caption],
        )
        self.assertIn("uploaded dataset", caption)
        self.assertIn("underlying sources are not identified", caption)
        self.assertNotIn("EGEDA", caption)
        self.assertNotIn("UN DESA", caption)

    def test_gdp_sensitivity_captions_for_bundled_economies(self):
        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            economy_code="01_AUS",
            data_source="bundled",
            population_view="By Economy",
        )
        captions = [element.value for element in app.caption]
        self.assertIn(
            "GDP projections reflect the selected population scenario and other model inputs.",
            captions,
        )
        self.assertIn(
            "Real GDP paths for the selected economy under each population scenario.",
            captions,
        )
        bottom = next(
            caption for caption in captions if caption.startswith("Real GDP (Millions")
        )
        self.assertIn("prepared sample supplies GDP through the 2025 model anchor", bottom)
        self.assertIn("Researcher-supplied projections are retained through 2030", bottom)
        self.assertIn("remaining projections from 2031", bottom)

        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            economy_code="18_CT",
            data_source="bundled",
            population_view="By Economy",
        )
        bottom = next(
            element.value
            for element in app.caption
            if element.value.startswith("Real GDP (Millions")
        )
        self.assertIn("prepared sample supplies GDP through the 2031 model anchor", bottom)
        self.assertIn("projections from 2032", bottom)
        self.assertNotIn("Researcher-supplied projections are retained through", bottom)

    def test_gdp_sensitivity_aggregate_caption_summarizes_represented_economies(self):
        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            economy_code=["01_AUS", "18_CT"],
            data_source="bundled",
            population_view="Total",
        )
        captions = [element.value for element in app.caption]
        self.assertIn(
            "GDP projections reflect the selected population scenario and other model inputs.",
            captions,
        )
        self.assertIn(
            "Total real GDP across the economies represented in the loaded data under each selected population scenario.",
            captions,
        )
        bottom = next(
            caption for caption in captions if caption.startswith("Real GDP (Millions")
        )
        self.assertIn("Historical GDP data", bottom)
        self.assertIn("near-term projections (IMF)", bottom)
        self.assertIn("2026 for non-CT economies and 2032 for CT", bottom)

    def test_uploaded_gdp_sensitivity_caption_tracks_supplied_projection_end(self):
        app = self.app_with_population(
            "👥 Population Scenarios",
            False,
            economy_code="01_AUS",
            data_source="uploaded",
            population_view="By Economy",
        )
        data = app.session_state["df_wide"].copy()
        data.loc[data["economy_code"].eq("01_AUS") & data["year"].gt(2025), "Real GDP PPP 2021 USD"] = float("nan")
        app.session_state["df_wide"] = data
        app.run(timeout=120)
        bottom = next(
            element.value
            for element in app.caption
            if element.value.startswith("Real GDP (Millions")
        )
        # When viewing a single economy in "By Economy" mode, use single-economy wording
        self.assertIn("GDP data are sourced from the uploaded dataset through 2025", bottom)
        self.assertIn("Model-generated projections begin in 2026", bottom)
        self.assertNotIn("WDI", bottom)
        self.assertNotIn("IMF", bottom)

        data = app.session_state["df_wide"]
        data.loc[data["year"] == 2026, "Real GDP PPP 2021 USD"] = 1_800_000.0
        data.loc[data["year"] == 2027, "Real GDP PPP 2021 USD"] = 1_850_000.0
        app.run(timeout=120)
        bottom = next(
            element.value
            for element in app.caption
            if element.value.startswith("Real GDP (Millions")
        )
        self.assertIn("GDP data are sourced from the uploaded dataset through 2027", bottom)
        self.assertIn("Model-generated projections begin in 2028", bottom)

    def test_deep_dive_gdp_caption_tracks_economy_dataset_and_override_end(self):
        app = self.app_with_population(
            "🔍 Economy Deep Dive",
            False,
            economy_code=["01_AUS", "05_PRC", "18_CT"],
            data_source="bundled",
        )

        def trajectory_caption():
            return next(
                element.value
                for element in app.caption
                if element.value.startswith("Real GDP (Millions 2021 USD PPP)")
            )

        self.assertEqual(
            trajectory_caption(),
            "Real GDP (Millions 2021 USD PPP). Historical GDP data (EGEDA) are supplemented by "
            "researcher-provided projections through 2030. Model-generated projections begin in 2031.",
        )

        economy_picker = next(
            element for element in app.selectbox if element.label == "Choose Economy"
        )
        economy_picker.set_value("05_PRC").run(timeout=120)
        self.assertEqual(
            trajectory_caption(),
            "Real GDP (Millions 2021 USD PPP). Historical GDP data (EGEDA). "
            "Model-generated projections begin in 2026.",
        )

        economy_picker = next(
            element for element in app.selectbox if element.label == "Choose Economy"
        )
        economy_picker.set_value("18_CT").run(timeout=120)
        self.assertEqual(
            trajectory_caption(),
            "Real GDP (Millions 2021 USD PPP). Historical GDP data (EGEDA) and near-term projections (IMF) through 2031. "
            "Model-generated projections begin in 2032.",
        )

        data = app.session_state["df_wide"].copy()
        data.loc[data["economy_code"].eq("01_AUS") & data["year"].gt(2025), "Real GDP PPP 2021 USD"] = float("nan")
        app.session_state["df_wide"] = data
        app.session_state["data_source"] = "uploaded"
        app.run(timeout=120)
        self.assertEqual(
            trajectory_caption(),
            "Real GDP (Millions 2021 USD PPP). GDP data are sourced from the uploaded dataset through 2031. "
            "Model-generated projections begin in 2032.",
        )

        economy_picker = next(
            element for element in app.selectbox if element.label == "Choose Economy"
        )
        economy_picker.set_value("01_AUS").run(timeout=120)
        self.assertEqual(
            trajectory_caption(),
            "Real GDP (Millions 2021 USD PPP). GDP data are sourced from the uploaded dataset through 2025. "
            "Model-generated projections begin in 2026.",
        )

        data = app.session_state["df_wide"]
        australia = data["economy_code"] == "01_AUS"
        data.loc[australia & data["year"].eq(2026), "Real GDP PPP 2021 USD"] = (
            1_800_000.0
        )
        data.loc[australia & data["year"].eq(2027), "Real GDP PPP 2021 USD"] = (
            1_850_000.0
        )
        app.run(timeout=120)
        self.assertEqual(
            trajectory_caption(),
            "Real GDP (Millions 2021 USD PPP). GDP data are sourced from the uploaded dataset through 2027. "
            "Model-generated projections begin in 2028.",
        )

    def test_bundled_gdp_reload_refreshes_cached_results(self):
        app = self.app_with_population(
            "🔍 Economy Deep Dive", False, economy_code="01_AUS", data_source="bundled"
        )
        def plotted_2026():
            chart = self.chart_values(app)
            return chart.loc[
                chart.year.eq(2026) & chart.series.eq("10th Outlook projection"), "value"
            ].iloc[0]

        original = plotted_2026()
        data = app.session_state["df_wide"].copy()
        data.loc[data.year.eq(2026), "Real GDP PPP 2021 USD"] = 1234567.0
        app.session_state["df_wide"] = data
        app.run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertEqual(plotted_2026(), 1234567.0)

        next(button for button in app.sidebar.button if button.label == "Use Pipeline Sample Data").click().run(timeout=120)
        self.assertFalse(app.exception, [element.value for element in app.exception])
        self.assertEqual(plotted_2026(), original)


if __name__ == "__main__":
    unittest.main()
