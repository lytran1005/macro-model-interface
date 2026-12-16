"""Extract the EGEDA population and GDP flows used by the model."""

import argparse
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

EGEDA_CSV = "results/data/00APEC_2026_preliminary_1211_ind.csv"
MODEL_FLOWS = {
    "50 Population (millions)",
    "62 GDP, PPP (constant 2021 USD), billion",
}


def generate_egeda_inputs(source: Path, destination: Path) -> int:
    """Write the model's two flows while preserving the source's numeric text."""
    with source.open(encoding="utf-8-sig", newline="") as source_file:
        reader = csv.DictReader(source_file)
        source_columns = reader.fieldnames or []
        years = [column for column in source_columns if column.isdecimal()]
        if not {"economy", "flows"}.issubset(source_columns) or not years:
            raise ValueError(f"{source} must contain economy, flows, and year columns.")

        columns = ["economy", "flows", *years]
        selected_rows = [row for row in reader if row["flows"] in MODEL_FLOWS]

    missing_flows = MODEL_FLOWS - {row["flows"] for row in selected_rows}
    if missing_flows:
        raise ValueError(f"{source} is missing model flows: {', '.join(sorted(missing_flows))}.")

    with TemporaryDirectory(dir=destination.parent) as directory:
        temporary_path = Path(directory) / destination.name
        with temporary_path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, columns, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            writer.writerows(selected_rows)
        temporary_path.replace(destination)
    return len(selected_rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Full EGEDA export")
    parser.add_argument("destination", type=Path, help="CSV extract to write")
    args = parser.parse_args()
    if args.source.resolve() == args.destination.resolve():
        parser.error("Choose a destination different from the source export.")
    print(f"Wrote {generate_egeda_inputs(args.source, args.destination)} rows to {args.destination}")
