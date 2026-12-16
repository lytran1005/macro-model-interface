# Hugging Face deployment tools

Use this folder to publish a one-commit snapshot of the Streamlit app to a
Hugging Face Docker Space. The snapshot contains no source repository history.
Run the commands below from the repository root.

## Generate a deployment snapshot

Commit your app changes first. The script snapshots `main` by default and
records the source commit in the snapshot message. It reads the full EGEDA CSV
from that commit, extracts the population and GDP PPP flows, and puts the
extract at the same path in `hf-deploy` so the model can read it. It omits the
unused population workbook and rejects any remaining Excel files, binary
files, or files over 10 MiB. The source branch and working files stay intact.

```bash
python .hf/create_snapshot.py
```

Use `--update` to replace an existing `hf-deploy` branch or `--source <ref>`
to choose another committed revision. `generate_egeda_inputs.py` also accepts
an input path and a separate output path if you need to generate the extract
independently of a deployment.

## Push the snapshot to the Space

With `hf-aperc` configured as the Space remote, push a first deployment with:

```bash
git push hf-aperc hf-deploy:main
```

To replace the Space's existing `main` with a new snapshot, fetch it first:

```bash
git fetch hf-aperc
git push --force-with-lease hf-aperc hf-deploy:main
```

Hugging Face builds the root `Dockerfile` from the pushed snapshot.
