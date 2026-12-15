# Default GDP source configuration

`default_gdp_scenario.csv` specifies one row per economy in `economies.csv`.
Historical GDP starts in 1990 and ends at `historical_end_year`; choose
`EGEDA`, `WDI`, `IMF`, or `Custom`. Near-term GDP starts the next year;
choose `WDI` or `IMF`. Its end year must remain 2025 (2031 for Chinese Taipei),
the model's existing anchor. The historical end must precede that anchor.

Set `projection_override` to `Custom` for a continuous sequence of additional
annual GDP values starting immediately after the anchor, or `None` to ignore
custom projections. Selected historical and near-term years must be complete;
selected values must be finite and positive, without duplicate economy-years.
The custom source is `results/data/custom_gdp_overrides.csv`.
It supports both historical values and projections, including Chinese Taipei.
Unselected custom periods are ignored. Missing selected data is an error.

The custom CSV requires `economy_code`, `variable`, `year`, and `value`.
The existing file also contains `economy`, `percent`, and `source` metadata;
these are optional for GDP selection. Use the exact variable name
`Real GDP PPP 2021 USD`, integer years, and values in millions of constant
2021 USD PPP. For example:

```csv
economy_code,economy,variable,year,value,percent,source
01_AUS,Australia,Real GDP PPP 2021 USD,2024,1700000,,Custom
01_AUS,Australia,Real GDP PPP 2021 USD,2026,1750000,,Custom
01_AUS,Australia,Real GDP PPP 2021 USD,2027,1800000,,Custom
```

These illustrative rows are not a complete historical series: if Custom history
is selected, every year from 1990 through the configured historical end year
must be supplied. Selected projections must start immediately after the fixed
anchor and continue without gaps through the last supplied year.

The default historical source is EGEDA through 2024 for all economies, using
`results/data/00APEC_2026_preliminary_1211_ind.csv` and the flow
`62 GDP, PPP (constant 2021 USD), billion`. WDI, IMF and custom GDP are in
millions of constant 2021 USD PPP; the EGEDA GDP flow is converted from
billions to millions. No source linking, rebasing, interpolation or other
adjustment is applied.

`gdp_sources.load_default_gdp()` returns two dataframes: annual GDP with
economy, year, value, source and period provenance; and transitions at each
period boundary. Transition growth is the percentage change between selected
values. Incoming-source growth uses its previous-year value when that value
is unique, finite and positive; otherwise it is missing. Both rates are
informational, without warning thresholds or automatic adjustments.

Refreshing the bundled sample with
`generate_samples.refresh_streamlit_samples()` uses these selections and writes
`results/gdp_source_provenance.csv` (one row per selected period, with year
range and observation count) and `results/gdp_source_transitions.csv` (one
row per boundary). These are optional generated audit outputs, not runtime
inputs or unique archival records; the selected source files and configuration
are sufficient to recreate them. They are intentionally ignored by Git and
the refresh command writes them again when needed. GDP beyond the sample's
2060 horizon is rejected.

From the project directory, refresh with:

```powershell
python -c "import generate_samples; print(generate_samples.refresh_streamlit_samples())"
```

The IMF GDP file is also required independently for Chinese Taipei historical
savings, even when IMF GDP is not selected.

The app reads all GDP values from the loaded wide CSV. Changes to this
configuration or source data take effect in the bundled model after refreshing
and reloading the sample. Uploaded data are independent of these settings.
