"""Prepare configured GDP inputs and source transition information."""

import numpy as np
import pandas as pd

from config_loaders import load_default_gdp_scenarios, load_economies
from model import HISTORY_START_YEAR
from paths import RESULTS_DATA_DIR

GDP_VARIABLE = "Real GDP PPP 2021 USD"
SOURCE_FILES = {
    "WDI": "WDI_to2025.csv",
    "IMF": "IMF_to2031.csv",
    "Custom": "custom_gdp_overrides.csv",
    "EGEDA": "00APEC_preliminary_2026_1022_ind.xlsx",
}
EGEDA_FLOW = "62 GDP, PPP (constant 2021 USD), billion"
VALUE_COLUMNS = ["economy_code", "economy", "year", "variable", "value", "source", "period"]
TRANSITION_COLUMNS = [
    "economy_code", "year", "from_period", "to_period", "from_source", "to_source",
    "boundary_growth_percent", "incoming_growth_percent",
]


def _read_source(choice, path, economies):
    if choice == "EGEDA":
        data = pd.read_excel(path, sheet_name="in")
        required = {"economy", "flows"}
        missing = required - set(data.columns)
        if missing:
            raise ValueError(f"{path} is missing columns: {sorted(missing)}")
        data = data.loc[data["flows"] == EGEDA_FLOW].copy()
        code_map = {code.replace("_", ""): code for code in economies["economy_code"]}
        data["economy_code"] = data["economy"].map(code_map)
        data = data.melt(
            id_vars=["economy_code"],
            value_vars=[column for column in data.columns if str(column).isdigit()],
            var_name="year", value_name="value",
        )
        data["value"] = pd.to_numeric(data["value"], errors="coerce") * 1000
    else:
        data = pd.read_csv(path, keep_default_na=False)
        required = {"economy_code", "variable", "year", "value"}
        missing = required - set(data.columns)
        if missing:
            raise ValueError(f"{path} is missing columns: {sorted(missing)}")
        data = data.loc[data["variable"] == GDP_VARIABLE, ["economy_code", "year", "value"]].copy()
    data["year"] = pd.to_numeric(data["year"], errors="coerce")
    return data


def _segment(data, path, code, start, end):
    rows = data.loc[(data["economy_code"] == code) & data["year"].between(start, end)].copy()
    if (rows["year"] % 1 != 0).any():
        raise ValueError(f"{path} GDP years for {code} must be integers.")
    if rows["year"].duplicated().any():
        raise ValueError(f"{path} has duplicate GDP years for {code} ({start}-{end}).")
    rows = rows.set_index("year").reindex(range(start, end + 1))
    values = pd.to_numeric(rows["value"], errors="coerce")
    invalid = values.isna() | ~np.isfinite(values) | (values <= 0)
    if invalid.any():
        raise ValueError(f"{path} has missing or invalid GDP values for {code} in years {rows.index[invalid].tolist()}.")
    return values.rename("value").rename_axis("year").reset_index()


def _incoming_growth(data, code, year, current):
    previous = data.loc[(data["economy_code"] == code) & (data["year"] == year - 1), "value"]
    if len(previous) != 1:
        return np.nan
    value = pd.to_numeric(previous, errors="coerce").iloc[0]
    if pd.isna(value) or not np.isfinite(value) or value <= 0:
        return np.nan
    return (current / value - 1) * 100


def load_default_gdp(codes=None, data_dir=RESULTS_DATA_DIR):
    """Return (annual GDP provenance, period transitions) for configured economies."""
    selections = load_default_gdp_scenarios()
    economies = load_economies()
    names = economies.set_index("economy_code")["economy"].to_dict()
    selected = set(selections) if codes is None else set(codes)
    unknown = selected - set(selections)
    if unknown:
        raise ValueError(f"No default GDP configuration for economies: {sorted(unknown)}")
    cache = {}
    frames = []
    transitions = []
    for code in sorted(selected):
        config = selections[code]
        historical_end = config["historical_end_year"]
        anchor = config["near_term_end_year"]
        segments = [
            ("historical", config["historical_source"], HISTORY_START_YEAR, historical_end),
            ("near_term", config["near_term_source"], historical_end + 1, anchor),
        ]
        if config["projection_override"] == "Custom":
            segments.append(("projection_override", "Custom", anchor + 1, None))
        prior = None
        for period, choice, start, end in segments:
            path = data_dir / SOURCE_FILES[choice]
            if choice not in cache:
                if not path.is_file():
                    raise FileNotFoundError(
                        f"Selected {choice} GDP source for {code} not found: {path}"
                    )
                cache[choice] = _read_source(choice, path, economies)
            data = cache[choice]
            if end is None:
                custom = data.loc[data["economy_code"] == code]
                nonblank = custom["value"].notna() & custom["value"].astype(str).str.strip().ne("")
                supplied = custom.loc[nonblank]
                if supplied["year"].isna().any():
                    raise ValueError(f"{path} has nonblank GDP values with invalid years for {code}.")
                future = supplied.loc[supplied["year"] > anchor]
                if future.empty:
                    raise ValueError(f"{path} has no eligible custom GDP projections for {code} after {anchor}.")
                if (future["year"] % 1 != 0).any():
                    raise ValueError(f"{path} GDP years for {code} must be integers.")
                end = int(future["year"].max())
            rows = _segment(data, path, code, start, end)
            rows["economy_code"] = code
            rows["economy"] = names[code]
            rows["variable"] = GDP_VARIABLE
            rows["source"] = choice
            rows["period"] = period
            if prior is not None:
                first = rows.iloc[0]
                transitions.append({
                    "economy_code": code, "year": start,
                    "from_period": prior["period"], "to_period": period,
                    "from_source": prior["source"], "to_source": choice,
                    "boundary_growth_percent": (first["value"] / prior["value"] - 1) * 100,
                    "incoming_growth_percent": _incoming_growth(data, code, start, first["value"]),
                })
            prior = rows.iloc[-1]
            frames.append(rows[VALUE_COLUMNS])
    values = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=VALUE_COLUMNS)
    return values, pd.DataFrame(transitions, columns=TRANSITION_COLUMNS)
