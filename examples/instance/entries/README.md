# Entries

Change entries, one TOML file per circular, in `rbi/`, `npci/` and `sebi/`. The nightly reader writes AI-drafted ones here, labelled `review_state = "ai_drafted"`; you can write your own too. The format is in the engine's `job/regex_job/entry.py`, and its `samples/entries/` has invented examples.

To correct an AI draft, edit it and set `review_state = "corrected"`. To take a circular out, delete its file: it stays in `seen.json`, so it is not drafted again.
