"""Sample / template data generators for the Streamlit app.

The prepared sample combines configured default population and common history
with UN DESA sensitivity projections. Refresh preserves the existing optional
custom scenario column. make_sample_data() also supports explicit standalone
synthetic data for offline/demo use.
"""

from pathlib import Path
import numpy as np
import pandas as pd

from core import (
    WIDE_VARIABLE_COLUMNS,
    HISTORY_START_YEAR,
    LAST_PWT_YEAR,
    LAST_WDI_YEAR,
    LAST_IMF_YEAR,
    FINAL_YEAR,
    POPULATION_SCENARIO_COLUMNS,
    CUSTOM_POPULATION_COLUMN,
    POPULATION_SCENARIO_FILES,
    jump_off_year_for_economy,
    load_economies,
    load_default_population,
)
from population import load_population_sensitivity_paths
from gdp_sources import load_default_gdp

PROJECT_ROOT = Path(__file__).resolve().parent
APP_DIR = PROJECT_ROOT
CONFIG_DIR = PROJECT_ROOT / "config"
RESULTS_DATA_DIR = PROJECT_ROOT / "results" / "data"
GDP_PROVENANCE_FILE = PROJECT_ROOT / "results" / "gdp_source_provenance.csv"
GDP_TRANSITIONS_FILE = PROJECT_ROOT / "results" / "gdp_source_transitions.csv"
SAMPLE_WIDE_INPUT_FILE = "sample_wide_input.csv"


def _pipeline_sample_data(include_gdp_reports=False):
    """Build the sample wide CSV directly from the current pipeline outputs.

    Return None when non-GDP pipeline CSVs are unavailable. Selected GDP and
    Chinese Taipei savings source errors are raised before any files are written.
    Existing optional custom scenario values are preserved by economy and year.
    """
    gdp, transitions = load_default_gdp(data_dir=RESULTS_DATA_DIR)
    if (gdp["year"] > FINAL_YEAR).any():
        outside = gdp.loc[gdp["year"] > FINAL_YEAR, ["economy_code", "year"]]
        raise ValueError(f"Selected GDP years exceed the sample horizon {FINAL_YEAR}: {outside.to_dict('records')}.")

    imf_savings_path = RESULTS_DATA_DIR / "IMF_to2031.csv"
    if not imf_savings_path.is_file():
        raise FileNotFoundError(
            f"Chinese Taipei historical savings source not found: {imf_savings_path}"
        )
    required_files = [
        RESULTS_DATA_DIR / "PWT_cap_labour_to2023.csv",
        *[
            RESULTS_DATA_DIR / filename
            for filename in POPULATION_SCENARIO_FILES.values()
        ],
    ]
    if not all(path.exists() for path in required_files):
        return None

    economies = load_economies()
    pop = load_default_population()

    population_paths = load_population_sensitivity_paths(pop, RESULTS_DATA_DIR).set_index(
        ["economy_code", "year"]
    )

    pwt = pd.read_csv(RESULTS_DATA_DIR / "PWT_cap_labour_to2023.csv")
    pwt = pwt[pwt["variable"].isin(["output_to_kstock", "delta"])][["economy_code", "economy", "year", "variable", "value"]].copy()
    pwt["year"] = pd.to_numeric(pwt["year"], errors="coerce")

    # This file has legacy savings rows for other economies; only CT is approved.
    imf_history = pd.read_csv(imf_savings_path)
    imf_history = imf_history[
        (imf_history["economy_code"] == "18_CT")
        & (imf_history["variable"] == "Gross national savings")
        & imf_history["year"].between(HISTORY_START_YEAR, LAST_IMF_YEAR - 1)
        & imf_history["value"].notna()
    ][["economy_code", "economy", "year", "value"]].copy()

    savings_frames = [imf_history]
    for name in ["IMF_savings_2031.csv", "WDI_savings_2025.csv"]:
        path = RESULTS_DATA_DIR / name
        if not path.exists():
            continue
        frame = pd.read_csv(path)
        if name == "IMF_savings_2031.csv":
            frame = frame[
                (frame["economy_code"] == "18_CT")
                & (frame["year"] == LAST_IMF_YEAR)
            ]
        else:
            frame = frame[
                (frame["economy_code"] != "18_CT")
                & frame["year"].between(HISTORY_START_YEAR, LAST_WDI_YEAR)
            ]
        savings_frames.append(frame)
    savings = pd.concat(savings_frames, ignore_index=True) if savings_frames else pd.DataFrame(columns=["economy_code", "economy", "year", "variable", "value"])
    if "variable" not in savings.columns:
        savings["variable"] = "Gross national savings"

    nine = pd.DataFrame(columns=["economy_code", "economy", "year", "value"])
    nine_path = RESULTS_DATA_DIR / "GDP_9th.csv"
    if nine_path.exists():
        nine = pd.read_csv(nine_path)
        nine = nine[nine["variable"] == "real_GDP"][ ["economy_code", "economy", "year", "value"] ].copy()
        nine["year"] = pd.to_numeric(nine["year"], errors="coerce")
        nine = nine.rename(columns={"value": "9th Outlook"})

    rows = []
    for _, row in economies.iterrows():
        code = row["economy_code"]
        name = row["economy"]
        years = set(pop[pop["economy_code"] == code]["year"].tolist())
        years |= set(gdp[gdp["economy_code"] == code]["year"].tolist())
        years |= set(pwt[pwt["economy_code"] == code]["year"].tolist())
        years |= set(savings[savings["economy_code"] == code]["year"].tolist())
        years |= set(nine[nine["economy_code"] == code]["year"].tolist())
        for year in sorted(
            int(y) for y in years
            if pd.notna(y) and HISTORY_START_YEAR <= y <= FINAL_YEAR
        ):
            record = {"economy_code": code, "economy": name, "year": year}
            pop_row = pop[(pop["economy_code"] == code) & (pop["year"] == year)]
            if not pop_row.empty:
                record["population_1jan"] = float(pop_row["value"].iloc[0])
            if (code, year) in population_paths.index:
                for column in POPULATION_SCENARIO_COLUMNS.values():
                    record[column] = population_paths.at[(code, year), column]

            gdp_row = gdp[(gdp["economy_code"] == code) & (gdp["year"] == year)]
            if not gdp_row.empty:
                record["Real GDP PPP 2021 USD"] = float(gdp_row["value"].iloc[0])

            pwt_rows = pwt[(pwt["economy_code"] == code) & (pwt["year"] == year)]
            for _, pwt_row in pwt_rows.iterrows():
                record[pwt_row["variable"]] = float(pwt_row["value"])

            sav_rows = savings[(savings["economy_code"] == code) & (savings["year"] == year)]
            for _, sav_row in sav_rows.iterrows():
                if sav_row.get("variable") == "Gross national savings":
                    record[sav_row["variable"]] = float(sav_row["value"])

            nine_row = nine[(nine["economy_code"] == code) & (nine["year"] == year)]
            if not nine_row.empty:
                record["9th Outlook"] = float(nine_row["9th Outlook"].iloc[0])

            rows.append(record)

    if not rows:
        return None

    sample = pd.DataFrame(rows)
    existing_path = APP_DIR / SAMPLE_WIDE_INPUT_FILE
    if existing_path.exists():
        existing = pd.read_csv(existing_path)
        if "Gross national savings" in existing.columns:
            ct_after_cutoff = existing[
                (existing["economy_code"] == "18_CT")
                & (existing["year"] > LAST_IMF_YEAR)
                & existing["Gross national savings"].notna()
            ]
            if not ct_after_cutoff.empty:
                years = ", ".join(
                    str(int(year)) for year in sorted(ct_after_cutoff["year"].unique())
                )
                raise ValueError(
                    f"{existing_path} has Chinese Taipei savings values after "
                    f"the approved IMF cutoff: {years}."
                )
            existing_ct = existing[
                (existing["economy_code"] == "18_CT")
                & existing["year"].between(HISTORY_START_YEAR, LAST_IMF_YEAR)
                & existing["Gross national savings"].notna()
            ]
            approved_ct = savings[
                (savings["economy_code"] == "18_CT")
                & (savings["variable"] == "Gross national savings")
                & savings["year"].between(HISTORY_START_YEAR, LAST_IMF_YEAR)
                & savings["value"].notna()
            ]
            approved = approved_ct.set_index(["economy_code", "year"])["value"]
            mismatches = []
            for _, record in existing_ct.iterrows():
                key = (record["economy_code"], record["year"])
                if key not in approved.index or not np.isclose(
                    record["Gross national savings"],
                    approved.loc[key],
                    rtol=0,
                    atol=1e-12,
                ):
                    mismatches.append(key)
            if mismatches:
                details = ", ".join(f"{code} {year}" for code, year in mismatches)
                raise ValueError(
                    f"{existing_path} has Chinese Taipei savings values that do "
                    f"not match the approved IMF source: {details}."
                )
        if CUSTOM_POPULATION_COLUMN in existing.columns:
            custom = existing[["economy_code", "year", CUSTOM_POPULATION_COLUMN]]
            if custom.duplicated(["economy_code", "year"]).any():
                raise ValueError(f"{existing_path} has duplicate economy/year rows.")
            extra = custom[custom[CUSTOM_POPULATION_COLUMN].notna()].merge(
                sample[["economy_code", "year"]], on=["economy_code", "year"],
                how="left", indicator=True,
            )
            if (extra["_merge"] == "left_only").any():
                raise ValueError(f"{existing_path} has custom population rows outside the prepared sample.")
            sample = sample.merge(custom, on=["economy_code", "year"], how="left", validate="one_to_one")
    all_cols = (
        ["economy_code", "economy", "year"]
        + WIDE_VARIABLE_COLUMNS
        + list(POPULATION_SCENARIO_COLUMNS.values())
        + [CUSTOM_POPULATION_COLUMN]
        + (["9th Outlook"] if "9th Outlook" in sample.columns else [])
    )
    for column in all_cols:
        if column not in sample.columns:
            sample[column] = np.nan
    sample = sample[all_cols].copy()
    if include_gdp_reports:
        provenance = gdp.groupby(
            ["economy_code", "economy", "period", "source"], sort=False, as_index=False
        ).agg(start_year=("year", "min"), end_year=("year", "max"), observations=("year", "size"))
        return sample, provenance, transitions
    return sample


def make_sample_data(seed=7, include_9th=True, synthetic=False):
    """Return the current pipeline-backed sample when available.

    Set synthetic=True for standalone offline/demo data without configured sources.
    Otherwise, missing selected GDP sources are errors, while unavailable
    non-GDP pipeline CSVs retain the legacy synthetic fallback.
    """
    if not synthetic:
        pipeline_sample = _pipeline_sample_data()
        if pipeline_sample is not None:
            return pipeline_sample

    rng = np.random.default_rng(seed)
    frames = []
    economies = load_economies()

    for _, row in economies.iterrows():
        code, name = row["economy_code"], row["economy"]
        jump_off = jump_off_year_for_economy(code)

        pop_1990 = rng.uniform(400, 1_150_000)
        pop_growth0 = rng.uniform(0.006, 0.024)
        per_capita_1990 = rng.uniform(2_000, 38_000)
        gdp_growth = rng.uniform(0.02, 0.065)
        ratio = rng.uniform(0.22, 0.42)
        delta = rng.uniform(0.042, 0.068)
        sav = rng.uniform(0.19, 0.36)

        def pop(year):
            return pop_1990 * (1 + pop_growth0 * (1 - (year - 1990) / 130)) ** (year - 1990)

        rows = []
        for year in range(HISTORY_START_YEAR, FINAL_YEAR + 1):
            baseline_population = pop(year)
            years_after_history = max(year - LAST_PWT_YEAR, 0)
            projection_fraction = years_after_history / max(FINAL_YEAR - LAST_PWT_YEAR, 1)
            rows.append((code, name, "population_1jan", year, baseline_population))
            rows.append((
                code, name, POPULATION_SCENARIO_COLUMNS["Low"], year,
                baseline_population * (1 - 0.15 * projection_fraction),
            ))
            rows.append((
                code, name, POPULATION_SCENARIO_COLUMNS["Medium"], year,
                baseline_population,
            ))
            rows.append((
                code, name, POPULATION_SCENARIO_COLUMNS["High"], year,
                baseline_population * (1 + 0.15 * projection_fraction),
            ))

        for year in range(HISTORY_START_YEAR, jump_off + 1):
            gdp_pc = per_capita_1990 * (1 + gdp_growth) ** (year - 1990)
            gdp_millions = gdp_pc * pop(year) / 1000
            rows.append((code, name, "Real GDP PPP 2021 USD", year, gdp_millions))
            rows.append((code, name, "Gross national savings", year, sav * 100))

        for year in range(HISTORY_START_YEAR, LAST_PWT_YEAR + 1):
            rows.append((code, name, "output_to_kstock", year, ratio))
            rows.append((code, name, "delta", year, delta))

        if include_9th:
            for year in range(HISTORY_START_YEAR, FINAL_YEAR + 1):
                gdp_pc_9th = per_capita_1990 * (1 + gdp_growth * 0.95) ** (year - 1990)
                rows.append((code, name, "9th Outlook", year, gdp_pc_9th * pop(year) / 1000))

        frames.append(pd.DataFrame(rows, columns=["economy_code", "economy", "variable", "year", "value"]))

    long = pd.concat(frames, ignore_index=True)
    wide = long.pivot(index=["economy_code", "economy", "year"], columns="variable", values="value").reset_index()
    wide.columns.name = None
    all_cols = (
        WIDE_VARIABLE_COLUMNS
        + list(POPULATION_SCENARIO_COLUMNS.values())
        + [CUSTOM_POPULATION_COLUMN]
        + (["9th Outlook"] if include_9th else [])
    )
    cols = ["economy_code", "economy", "year"] + [v for v in all_cols if v in wide.columns]
    return wide[cols].copy()


def sample_params_csv():
    """Model parameters template pre-filled with the configured parameters
    from config/gdp_model_parameters.csv if present, or model defaults.

    ``cap_compare`` is intentionally omitted because it is fixed by the
    pipeline configuration and is not a user-editable app parameter.
    """
    default_csv = CONFIG_DIR / "gdp_model_parameters.csv"
    if default_csv.exists():
        return pd.read_csv(default_csv).drop(columns=["cap_compare"], errors="ignore")

    defaults = dict(
        lab_eff_periods=10, high_eff=0.015, low_eff=0.012, change_eff=0.002,
        high_sav=0.25, low_sav=0.22, change_sav=0.002, high_delta=0.046,
        low_delta=0.044, change_del=0.0005, alpha=0.4,
    )
    df = pd.DataFrame({"economy_code": load_economies()["economy_code"]})
    for key, value in defaults.items():
        df[key] = value
    df["notes"] = ""
    return df


def refresh_streamlit_samples():
    """Regenerate the Streamlit app's bundled sample CSV from pipeline outputs.

    Call this at the end of the main pipeline run so the sample files shipped
    with the app (used for demo/offline mode) stay in sync with the latest
    data. Returns an empty list if non-GDP pipeline CSVs are unavailable;
    selected GDP and required savings source errors are raised.
    """
    written = []

    prepared = _pipeline_sample_data(include_gdp_reports=True)
    if prepared is not None:
        wide_sample, provenance, transitions = prepared
        path = APP_DIR / SAMPLE_WIDE_INPUT_FILE
        wide_sample.to_csv(path, index=False)
        provenance.to_csv(GDP_PROVENANCE_FILE, index=False)
        transitions.to_csv(GDP_TRANSITIONS_FILE, index=False)
        written.extend([path.name, GDP_PROVENANCE_FILE.name, GDP_TRANSITIONS_FILE.name])

    return written
