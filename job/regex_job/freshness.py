"""How fresh each regulator's circulars are: read nightly or added by hand, and whether its site answers.

The build writes one source_status row per source from regex.toml's [reader] and seen.json, so the
site can say "RBI read nightly · NPCI added by hand" without guessing. Ids and dates only.
"""


def how(reader_cfg, source):
    """'nightly' when the reader lists the source's site each night, 'by hand' when a person adds its circulars."""
    c = (reader_cfg or {}).get(source)
    if not isinstance(c, dict) or c.get("inbox"):
        return "by hand"
    return "nightly"


def write(con, reader_cfg, seen, built):
    """Replace source_status for every source in the database. `seen` is seen.json's content (or {})."""
    down = (seen or {}).get("sources") or {}
    con.execute("DELETE FROM source_status")
    out = {}
    for sid, name in con.execute("SELECT id, name FROM source ORDER BY id").fetchall():
        h = how(reader_cfg, name)
        since = (down.get(name) or {}).get("down_since") if h == "nightly" else None
        con.execute("INSERT INTO source_status (source_id, how, down_since, built) VALUES (?, ?, ?, ?)", (sid, h, since, built))
        out[name] = h if not since else "%s, down since %s" % (h, since)
    con.commit()
    return out
