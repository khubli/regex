"""Circulars a person downloads and drops into the instance's private R2 bucket, for a source the reader
does not fetch itself.

NPCI refuses GitHub's runners (403, even for robots.txt, since 29 Nov 2026) and asks automated
clients not to crawl it. So an instance can set `[reader.npci] inbox = "inbox/npci/"`: the owner
downloads each new circular in a browser and uploads it under that prefix (the Cloudflare dashboard
takes a drag and drop), and the nightly reader lists the prefix instead of NPCI's site, drafts each
file it has not seen, and keeps it with the other originals. Nothing is fetched from NPCI.

Talks to Cloudflare's REST API with the token and account the action already has for R2 and D1
(CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID). Only lists and reads; never deletes.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.cloudflare.com/client/v4/accounts/%s/r2/buckets/%s/objects"


class InboxError(RuntimeError):
    pass


def _credentials():
    token, account = os.environ.get("CLOUDFLARE_API_TOKEN"), os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if not token or not account:
        raise InboxError("the inbox needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID")
    return token, account


def _get(url, token, opener):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise InboxError("R2 answered %d for %s" % (e.code, url.split("/r2/")[-1]))
    except (urllib.error.URLError, TimeoutError) as e:
        raise InboxError("R2 did not answer: %s" % e)


def list_objects(bucket, prefix, *, opener=None, page_size=1000):
    """Every object under prefix: [{"key", "size", "last_modified"}], in key order."""
    token, account = _credentials()
    out, cursor = [], None
    while True:
        q = {"prefix": prefix, "per_page": page_size}
        if cursor:
            q["cursor"] = cursor
        body = _get("%s?%s" % (API % (account, bucket), urllib.parse.urlencode(q)), token, opener)
        try:
            d = json.loads(body)
        except ValueError:
            raise InboxError("R2's object list is not JSON")
        if not d.get("success") or not isinstance(d.get("result"), list):
            raise InboxError("R2's object list failed: %s" % (d.get("errors") or "no result")[:200])
        out += [{"key": o["key"], "size": o.get("size"), "last_modified": o.get("last_modified")}
                for o in d["result"] if isinstance(o, dict) and isinstance(o.get("key"), str)]
        info = d.get("result_info") or {}
        cursor = info.get("cursor")
        if not info.get("is_truncated") or not cursor:
            return sorted(out, key=lambda o: o["key"])


def get_object(bucket, key, *, opener=None):
    token, account = _credentials()
    return _get("%s/%s" % (API % (account, bucket), urllib.parse.quote(key, safe="")), token, opener)
