# Regex

Regex ("regulator explorer") turns Indian financial-regulator circulars into change entries a developer can act on: what a circular amends, what changed, who must act, by when, and what it means for a system.

This repo is the engine. It contains no regulator content; whoever runs it fetches circulars into their own private storage.

Status: planning and spikes complete; the first build step (loading baselines by paragraph) is in `job/`. Start with `CLAUDE.md`, then `docs/`.

## Running the job code

```
pip install -r job/requirements.txt
cd job
python -m unittest                      # tests, against the invented samples
python -m regex_job.load --source rbi --file ../samples/meridia-lantern-directions.html --dry-run
python ../samples/make_tidepay_pdf.py    # writes the invented PDF sample (not committed)
python -m regex_job.load --source npci --file ../samples/tidepay-consolidated-circular.pdf \
    --db /tmp/regex.sqlite --schema ../schema/0001_baselines.sql
```

`load` parses one baseline document into numbered paragraphs, runs the parser's checks, and only then writes `document`, `paragraph` and `paragraph_version` rows. `samples/` holds invented documents only; this repo carries no regulator content.
