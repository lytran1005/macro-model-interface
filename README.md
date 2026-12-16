---
title: APERC Solow-Swan GDP Model
sdk: docker
app_port: 7860
---

# APERC Solow-Swan GDP Model — standalone interface

This project is a self-contained Streamlit front end for the APERC 10th Outlook
macro model. It runs independently of the original repository layout.

The app loads model-parameter defaults from the local `config` directory. The
bundled sample's population paths are prepared using the source selections in
`config/default_population_scenario.csv` and source files in `results/data/`.
Selected and sensitivity model runs use population columns from the currently
loaded wide CSV; uploaded population values are not replaced.

---

## 1. Project layout

- `app.py` — Streamlit UI
- `core.py` — model execution and data loading
- `generate_samples.py` — refreshes the bundled sample CSV from source data
- `macro_model/` — model helper modules
- `config/` — economy metadata, model parameters and default population selections
- `results/data/` — source data for preparing the bundled sample and model inputs
- `.streamlit/config.toml` — light theme configuration

---

## 2. Setup

Create and activate the conda environment (named `macro10-interface-env`):

```bash
conda env create -f envs/environment.yml
conda activate macro10-interface-env
streamlit run app.py
```

Dependencies are listed in `envs/environment.yml` (local conda setup) and
`requirements.txt` (pip, used by Docker and Streamlit Cloud). Keep them in sync.

The fresh pip environment validated on 2026-12-15 used Python 3.12.15,
Streamlit 1.68.0, pandas 3.1.2, NumPy 2.5.5, Altair 6.4.0, and openpyxl 3.1.5.
Dependency versions are unpinned, so later installs may resolve differently.
This validation did not independently test recreating the Conda environment.
The post-housekeeping regression suite also passed in the existing Conda
environment with Python 3.12.15, Streamlit 1.65.0,
pandas 3.0.6, NumPy 2.5.3, Altair 6.3.0, and openpyxl 3.1.5; the Conda
environment was not recreated for that run.

> **Deployment note:** deploy with pip, not conda. Keep `requirements.txt` in the
> repo root and do not put an `environment.yml` there. A root-level
> `environment.yml` made Streamlit Cloud builds much slower (conda solve), so the
> conda file lives in `envs/` where the deployment ignores it.

Run the test suite from the project root with:

```powershell
python -m unittest discover -s tests -v
```

Update an existing environment with
`conda env update -n macro10-interface-env -f envs/environment.yml --prune`.

### Docker and Hugging Face Spaces

Build and run the image from the project root:

```bash
docker build -t macro-model-interface .
docker run --rm -p 127.0.0.1:7860:7860 macro-model-interface
```

Open [http://localhost:7860](http://localhost:7860) and select **Use Pipeline
Sample Data** in the sidebar to check that the model runs.

### Run order

For normal use, start only the Streamlit app:

1. Install the project dependencies once.
2. From this project folder, run `python -m streamlit run app.py`.
3. `app.py` imports `core.py` and the helper modules under `macro_model/`;
   you do not need to run those files separately. The app reads the bundled
   `sample_wide_input.csv` or a CSV uploaded in the interface.

After changing `config/default_population_scenario.csv`,
`config/default_gdp_scenario.csv`, or the prepared source files in
`results/data/`, refresh the bundled sample from the project folder:

```powershell
python -c "import generate_samples; print(generate_samples.refresh_streamlit_samples())"
```

The refresh function rebuilds `sample_wide_input.csv` from the prepared source
files and reports the files written. It returns an empty list when its required
non-GDP CSVs are unavailable; missing selected GDP sources or the Chinese Taipei
historical savings source raise an error. Selected population sources that are
missing or invalid also raise an error. This standalone project does not run
upstream data-preparation scripts. To use the current sample without changing
its defaults, skip the refresh. Reload the sample in the app or restart the app
after a refresh; editing configuration alone does not update an already loaded
sample.
The refresh also writes optional GDP source provenance and transition reports
under `results/`. They are generated audit outputs, not runtime inputs, and are
intentionally excluded from version control; the refresh command recreates them.
The app derives its model inputs from the loaded wide CSV.

---

## 3. What is included

The project is intentionally packaged with the files needed for a local run:

- `config/` with economy codes, GDP model parameters and default population source selections
- `results/data/` with source data for regenerating the bundled sample
- `macro_model/` with the model implementation used by the app
- the bundled `sample_wide_input.csv` for offline/demo use when the prepared outputs are unavailable

### Population data

The bundled sample's default population sources are configured per economy in
[`default_population_scenario.csv`](./config/default_population_scenario.csv).
For source-file formats, year ranges, preparation steps and scenario details,
see the [configuration guide](./config/default_population_scenario.md).
The app uses the population columns in the loaded wide CSV: `population_1jan`
for the Selected population path (internally identified as Default) and the
Low/Medium/High columns for comparisons and sensitivity.
Uploads keep their own population values. The separate optional Custom scenario
uses `population_1jan_custom` when a complete valid path is available.
`population_1jan` is a compatibility/schema name for the selected annual
population input; it does not assert that historical values are dated 1 January
or that the historical and projection segments are harmonised.

The bundled population series joins historical EGEDA values through 2024 to
the configured 2025+ projection values as supplied; it is **not described as
fully harmonised**. The EGEDA file does not identify the historical reference
date, while UN DESA WPP 2024 uses 1 January dates. Published APEC population
documentation describes a midyear indicator, but this repository cannot verify
that it is the exact series in the EGEDA file; the Custom population file also
does not identify its reference date. In particular, interpret annual
population and GDP-per-capita growth across 2024–2025 cautiously for Canada,
Singapore and Chinese Taipei: some of the apparent change may be a source
boundary rather than demographic change. The historical source comparison
found that the major drops predated the December historical data update.
Its controlled runs changed historical values only and held future population
paths constant, so their small GDP sensitivity does not measure the effect of
the splice or the revised Custom projection paths. See the
[population source guide](./config/default_population_scenario.md) for the
observed transitions and interpretation.

### Uploaded model input

Provide one row per included economy and year from 1990 through 2060. Each
included economy must have a valid population path across that horizon and
historical GDP through the model's existing handoff year. Blank GDP projection
cells after the handoff are generated by the model; any supplied future GDP
path must be positive and continuous through its final supplied year.
Empty or whitespace-only future GDP cells are treated as blank. The optional
custom population column is in thousands and must have a complete positive,
finite 1990–2060 path for each economy where Custom is used, independently of
the Medium path. Entirely blank economies have no Custom scenario; partially
blank paths are not offered, and invalid supplied values are rejected.

Each valid wide-input upload replaces the currently active wide dataset; uploads
are not merged with previous uploads or the bundled sample. While an uploaded CSV remains selected, it takes priority over **Use
Pipeline Sample Data**. Remove the selected upload before loading the bundled
sample. Wide-input uploads are separate from the global **Upload Custom
Parameters CSV** workflow.

Economy Deep Dive accepts a subset of APEC economies and identifies that
coverage in the tab. Population Scenarios, Economy Comparison, APEC Overview,
and Combined Results & Export require all 21 economies and complete successful
model results. The static Model Methodology tab remains available independently
of dataset coverage.

### GDP projection inputs

The bundled sample contains the GDP values selected by
`config/default_gdp_scenario.csv` when the sample is refreshed. The optional
custom source is `results/data/custom_gdp_overrides.csv`; it is not read at
runtime. Configuration or source changes take effect after sample regeneration
and reloading the sample. See the [GDP configuration guide](./config/default_gdp_scenario.md)
for source choices, CSV format, and transition reports.

Both bundled and uploaded wide CSVs use their own finite, positive
`Real GDP PPP 2021 USD` values after the model anchor as supplied projections.
Uploaded data remain independent of the bundled configuration and source files.
The annual path must be continuous from
2026 for non-CT economies or 2032 for Chinese Taipei, through the final supplied
year. Capital and other model state continue evolving during supplied years, and
APERC model GDP resumes in the next year. With no future GDP values, the normal
2026 (non-CT) or 2032 (CT) model start is unchanged. GDP parameters still govern
model calculations during handoff years but do not alter supplied GDP values.
These handoff years are fixed by the current model for both bundled and uploaded
data; uploads do not need to identify WDI or IMF as their GDP source.

The app now resolves all paths relative to this project root instead of assuming the original repository structure.

---

## 4. Notes

### APEC Overview tab

Shows APEC-wide summary metrics and an interactive map of the 21 economies
(GDP per capita, Real GDP or Population, by model year). It appears after
Economy Comparison and uses the standard model results, like that tab; it does
not have a population-scenario selector. Population and population-dependent
results use `population_1jan` from the loaded CSV (displayed as Selected).
The Selected/Low/Medium/High/Custom choices are available in the Population
Scenarios and Economy Deep Dive workflows when their required columns and
Custom coverage are present. The overview uses the default model parameters,
not the Economy Deep Dive controls. The basemap is
`assets/world-110m.json` (Natural Earth-derived, via `world-atlas`); non-APEC land
is muted and borders are not drawn. Hong Kong, China; Singapore; and Brunei
Darussalam are too small to draw at this resolution and appear as point markers.

### Model parameter files

The global **Upload Custom Parameters CSV** requires exactly one valid row for
each of the 21 APEC economies. The downloadable template contains all configured
economy-specific values. Invalid or incomplete files are rejected and the active
global parameters revert to configured defaults. Removing the upload also
restores configured defaults.

In the Economy Deep Dive sidebar, upload a parameter CSV previously downloaded
from the app to restore settings. The file may include one or more economies;
only the currently selected economy's row is applied. A successful upload
updates that economy's controls and projection for the current app session
without changing `config/gdp_model_parameters.csv`. Use **Reset to Active
Global Parameters** to restore the economy's current global settings: the
uploaded values if the current file is valid, or configured defaults if no
file is uploaded or the file is invalid. Invalid uploads do not automatically
replace existing Deep Dive adjustments.

### Savings data

The bundled sample uses World Bank WDI gross national savings only for the 20
economies other than Chinese Taipei, through the 2025 jump-off year. Chinese
Taipei uses IMF gross national savings only, through its 2031 jump-off value;
WDI gaps are not filled with IMF observations. The accepted historical gaps
and full source policy are documented in the
[parameter guide](./config/gdp_model_parameters.md). Uploaded CSV savings
values are consumed as provided; the documented conditional PNG jump-off
fallback applies only when that anchor is missing.

This folder is intended to be portable and runnable from its own directory. The
project contains its own app, configuration, source data, and bundled sample.
