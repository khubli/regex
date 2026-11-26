# Regex

Regex ("regulator explorer") turns Indian financial-regulator circulars into change entries a developer can act on: what a circular amends, what changed, who must act, by when, and what it means for a system.

This repo is the engine. It contains no regulator content; whoever runs it fetches circulars into their own private storage.

Status: planning and spikes complete; loading baselines by paragraph and entering amendments from published versions are in `job/`; the three screens are in `app/`. Start with `CLAUDE.md`, then `docs/`.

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

```
python ../samples/make_meridia_versions.py /tmp/meridia    # the invented page's earlier versions
python -m regex_job.load --source rbi --file /tmp/meridia/meridia-v0-as-issued.html \
    --db /tmp/regex.sqlite --schema ../schema/0001_baselines.sql
python -m regex_job.amend --db /tmp/regex.sqlite --schema ../schema/0002_changes.sql \
    --entry ../samples/entries/meridia-jars-amendment-2031.toml \
    --source rbi --file /tmp/meridia/meridia-v1-june-01-2031.html
```

`amend` enters hand-written change entries and applies the regulator's next published version: the paragraphs that differ must be exactly the ones the entry names, and each gets a new dated version linked to the entry.

`load` parses one baseline document into numbered paragraphs, runs the parser's checks, and only then writes `document`, `paragraph` and `paragraph_version` rows. `samples/` holds invented documents only; this repo carries no regulator content.

## Running the app

```
cd app
npm install
npm test                 # builds the demo database from samples/ and checks the screens
npm run db:local         # loads the demo database into a local D1
npm run dev -- --var DEMO_TODAY:2031-08-01   # http://localhost:8787 , dated so the samples' amendments are in force
```

The demo data is invented and dated 2031, so without `DEMO_TODAY` the Meridia rules show as not yet in force.
