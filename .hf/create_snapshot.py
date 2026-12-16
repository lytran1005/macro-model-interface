"""Create a one-commit Hugging Face deployment branch from a Git revision."""

import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from generate_egeda_inputs import EGEDA_CSV, generate_egeda_inputs

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_REF = "refs/heads/hf-deploy"
UNUSED_WORKBOOK = "results/data/custom_population_manually_consolidated.xlsx"
MAX_BLOB_BYTES = 10 * 1024 * 1024


def git(*args, env=None, data=None, stdout=subprocess.PIPE):
    result = subprocess.run(
        ["git", "-C", str(PROJECT_ROOT), *args],
        env=env, input=data, stdout=stdout, stderr=subprocess.PIPE, check=True,
    )
    return result.stdout.decode().strip() if result.stdout is not None else ""


def validate_snapshot(tree):
    empty_tree = git("hash-object", "-t", "tree", "-w", "--stdin", data=b"")
    changes = git("diff-tree", "--no-renames", "-r", "--numstat", "-z", empty_tree, tree)
    problems = []
    for entry in changes.rstrip("\0").split("\0"):
        if entry.startswith("-\t-\t"):
            path = entry.split("\t", 2)[2]
            problems.append(f"Binary file: {path}")
    entries = git("ls-tree", "-r", "-l", "-z", tree)
    for entry in entries.rstrip("\0").split("\0"):
        info, path = entry.split("\t", 1)
        _, kind, _, size = info.split()
        if kind != "blob":
            problems.append(f"Unsupported Git tree entry: {path} ({kind})")
        elif int(size) > MAX_BLOB_BYTES:
            problems.append(f"File exceeds 10 MiB: {path}")
        if Path(path).suffix.lower() in {".xls", ".xlsx", ".xlsm", ".xlsb"}:
            problems.append(f"Excel workbook: {path}")

    if problems:
        raise ValueError("Snapshot validation failed.\n" + "\n".join(problems))


def prepare_snapshot(source):
    with TemporaryDirectory(prefix="hf-snapshot-") as directory:
        temporary = Path(directory)
        env = dict(os.environ, GIT_INDEX_FILE=str(temporary / "index"))
        git("read-tree", source, env=env)
        git("update-index", "--force-remove", "--", UNUSED_WORKBOOK, env=env)

        full_csv = temporary / "full-egeda.csv"
        extract_csv = temporary / "model-egeda.csv"
        with full_csv.open("wb") as output:
            git("cat-file", "blob", f"{source}:{EGEDA_CSV}", stdout=output)
        rows = generate_egeda_inputs(full_csv, extract_csv)
        blob = git("hash-object", "-w", "--stdin", data=extract_csv.read_bytes())
        git("update-index", "--cacheinfo", f"100644,{blob},{EGEDA_CSV}", env=env)
        return git("write-tree", env=env), rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="main", help="Committed Git revision to snapshot")
    parser.add_argument("--update", action="store_true", help="Replace the existing hf-deploy branch")
    options = parser.parse_args()

    try:
        source = git("rev-parse", "--verify", "--end-of-options", f"{options.source}^{{commit}}")
        previous = git("for-each-ref", "--format=%(objectname)", SNAPSHOT_REF)
        if previous and not options.update:
            raise ValueError("hf-deploy already exists. Use --update to replace it.")
        if f"branch {SNAPSHOT_REF}" in git("worktree", "list", "--porcelain").splitlines():
            raise ValueError("Switch away from hf-deploy in every worktree before replacing it.")

        tree, rows = prepare_snapshot(source)
        validate_snapshot(tree)
        message = f"Snapshot app for Hugging Face Spaces\n\nSource-Commit: {source}\n"
        snapshot = git("commit-tree", tree, data=message.encode())
        git("update-ref", SNAPSHOT_REF, snapshot, previous or "0" * len(source))
    except subprocess.CalledProcessError as error:
        parser.exit(1, error.stderr.decode())
    except ValueError as error:
        parser.exit(1, f"{error}\n")

    print(f"hf-deploy now points to {snapshot[:12]} (source {source[:12]}, {rows} EGEDA rows)")


if __name__ == "__main__":
    main()
