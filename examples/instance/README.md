# My Regex

A private Regex instance: your settings, change entries and topic maps. The engine is [khubli/regex](https://github.com/khubli/regex); this repository only holds what is yours, and its workflows run the engine's GitHub Action.

Copy this folder into a new **private** repository and follow the engine's [setup guide](https://github.com/khubli/regex/blob/main/docs/setup.md).

| Path | What |
| --- | --- |
| `regex.toml` | Settings: the baselines, the nightly reader, your site |
| `entries/` | Change entries, AI-drafted by the reader or written by you |
| `topics/` | Topic maps: which product and topic each baseline paragraph belongs to |
| `provisional/` | Written by the reader, corrected by you: an RBI amendment's old and new text until RBI publishes its updated version. The regulator's text, so keep this repository private |
| `summaries/` | Written by the reader, corrected by you: Regex's rule summary of each product, by topic |
| `seen.json` | Written by the reader: every circular it has listed and what it did with it |
| `originals.sha256` | Written by setup and the reader: the originals in your R2 bucket, with their hashes |
| `versions.toml` | Written by the reader: RBI's updated versions of the baseline, with the entries each carries |
| `.github/workflows/` | `setup` (once), `nightly`, `deploy`, `check` |

Downloaded originals go to `raw/`, which is never committed: regulator documents stay in your own R2 bucket.
