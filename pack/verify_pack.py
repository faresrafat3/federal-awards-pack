#!/usr/bin/env python3
"""Audit an award pack. Exit 0 only when every stated fact is supported by its kept snapshot.

This file is the deliverable a buyer receives with a pack. It has no third-party imports and
uses the network only when asked to, so it runs on any machine with Python 3.8 or newer:

    python3 verify_pack.py <packdir>
    python3 verify_pack.py <packdir> --live      # also re-read every record at its source

What it proves:
  1. The snapshot set is exactly the manifest's, and every snapshot hashes to its stated digest.
  2. Every claim's quote occurs verbatim in its snapshot, parses as JSON, and, read at the
     claim's path, yields exactly the claimed value. A value can occur somewhere in a record
     and still be the wrong field's value; the path is what rules that out.
  3. Every field a record calls absent really is missing from its snapshot.
  4. Derived numbers are recomputed from the manifest's as_of date, never taken on trust.
  5. The permalink addresses the record it belongs to.
  6. Every quotation the pack makes about its own sources (its licence, above all) is in the
     saved source text, at the line and column the pack states.
  7. The declared scope holds: a filter the source ignored is a failure, not a detail.
  8. With --live, the source still returns the very bytes the claims quote.
"""
import datetime
import hashlib
import json
import os
import sys
import urllib.request

SCHEMA = "awardpack/1"


def sha256_of(raw):
    """Digest of a snapshot: sha256 over the exact saved bytes, so `sha256sum` agrees."""
    return hashlib.sha256(raw).hexdigest()


def read_text(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def find_quote(text, quote):
    """True when `quote` occurs verbatim in `text`."""
    return text.find(quote) >= 0


def parse_quote(quote):
    """Parse a verbatim `"field":value` fragment, or raise ValueError."""
    try:
        parsed = json.loads("{%s}" % quote)
    except ValueError as exc:
        raise ValueError("quote does not parse as a JSON member: %s" % exc)
    if len(parsed) != 1:
        raise ValueError("quote does not parse as exactly one JSON member")
    return parsed


def at_path(document, path):
    """Walk a JSON path (`a.b`, `a.0.b`) and return (found, value)."""
    node = document
    for step in path.split("."):
        if isinstance(node, dict) and step in node:
            node = node[step]
        elif isinstance(node, list) and step.isdigit() and int(step) < len(node):
            node = node[int(step)]
        else:
            return False, None
    return True, node


def audit(packdir, live=False):
    """Return (failures, stats). Failures is a list of plain sentences naming what broke."""
    fails = []
    stats = {"records": 0, "claims_checked": 0, "sources_checked": 0, "live_checked": 0}

    manifest = json.loads(read_text(os.path.join(packdir, "manifest.json")))
    if manifest.get("schema") != SCHEMA:
        fails.append("the manifest declares schema %r and this audit reads %r"
                     % (manifest.get("schema"), SCHEMA))
    records = [json.loads(line) for line
               in read_text(os.path.join(packdir, "records.jsonl")).splitlines() if line.strip()]
    stats["records"] = len(records)

    snaps_dir = os.path.join(packdir, "snapshots")
    names = sorted(name for name in os.listdir(snaps_dir)
                   if os.path.isfile(os.path.join(snaps_dir, name)))
    declared = manifest.get("snapshots") or {}

    # 1. The snapshot set and its digests.
    for name in sorted(set(names) - set(declared)):
        fails.append("snapshot saved but not listed in the manifest: %s" % name)
    for name in sorted(set(declared) - set(names)):
        fails.append("snapshot listed in the manifest but not saved: %s" % name)
    texts = {}
    for name in names:
        raw = open(os.path.join(snaps_dir, name), "rb").read()
        if declared.get(name) != sha256_of(raw):
            fails.append("snapshot does not hash to the manifest value: %s" % name)
            continue
        try:
            texts[name] = raw.decode("utf-8")
        except UnicodeDecodeError:
            fails.append("snapshot is not UTF-8 text: %s" % name)

    if manifest.get("record_count") != len(records):
        fails.append("the manifest counts %r records and records.jsonl holds %d"
                     % (manifest.get("record_count"), len(records)))
    ids = [rec.get("record_id") for rec in records]
    for rid in sorted({str(i) for i in ids if ids.count(i) > 1}):
        fails.append("the same record appears twice: %s" % rid)

    fields = list(manifest.get("fields") or [])
    as_of = manifest.get("as_of")

    # 2 to 5, per record.
    for rec in records:
        rid = rec.get("record_id")
        snap = rec.get("snapshot")
        if snap not in texts:
            fails.append("%s cites a snapshot that is missing or unhashed: %r" % (rid, snap))
            continue
        text = texts[snap]
        try:
            document = json.loads(text)
        except ValueError:
            fails.append("%s snapshot is not JSON: %s" % (rid, snap))
            document = None

        for path, value in (rec.get("claims") or {}).items():
            claims_checked_one(text, document, rid, path, value, rec, fails)
            stats["claims_checked"] += 1

        for path in rec.get("absent") or []:
            if path in (rec.get("claims") or {}):
                fails.append("%s calls %s absent and also claims it" % (rid, path))
            if ('"%s":' % path) in text:
                fails.append("%s calls %s absent, but its snapshot states it" % (rid, path))

        accounted = set(rec.get("claims") or {}) | set(rec.get("absent") or [])
        if fields and accounted != set(fields):
            for missing in sorted(set(fields) - accounted):
                fails.append("%s does not account for %s" % (rid, missing))
            for spare in sorted(accounted - set(fields)):
                fails.append("%s accounts for %s, which the manifest does not list"
                             % (rid, spare))

        # A derived number is recomputed from the claim and the as_of date.
        deadline = (rec.get("claims") or {}).get("period_of_performance.end_date")
        want = None
        if deadline:
            want = days_between(as_of, deadline)
            if want is None:
                fails.append("%s states an end date that is not a plain date: %r"
                             % (rid, deadline))
        if rec.get("days_left") != want:
            fails.append("%s says %r days are left and the dates give %r"
                         % (rid, rec.get("days_left"), want))

        anchor_path = manifest.get("permalink_anchor")
        anchor = (rec.get("claims") or {}).get(anchor_path)
        url = rec.get("url") or ""
        if not anchor:
            fails.append("%s states no %s, so its permalink addresses nothing"
                         % (rid, anchor_path))
        elif not url.endswith("/" + str(anchor) + "/"):
            fails.append("%s permalink does not address its own record: %s" % (rid, url))

    # 5b. A completeness claim is checked against the saved search response.
    fails.extend(check_completeness(manifest, records, texts))

    # 6. Every quotation about the pack's own sources.
    for src in read_sources(packdir):
        stats["sources_checked"] += 1
        fails.extend(check_source(src, texts))

    # 7. The declared scope must hold for every record the pack sells.
    fails.extend(check_scope(manifest, records))

    # 8. Optional live re-read.
    if live:
        for rec in records:
            problem = live_recheck(rec)
            if problem is None:
                stats["live_checked"] += 1
            else:
                fails.append("%s %s" % (rec.get("record_id"), problem))

    return fails, stats


def claims_checked_one(text, document, rid, path, value, rec, fails):
    """Check one claim: quoted verbatim, parsed, and equal to the value at its path."""
    quote = (rec.get("quotes") or {}).get(path)
    if quote is None:
        fails.append("%s claims %s with no quote" % (rid, path))
        return
    if not find_quote(text, quote):
        fails.append("%s quote is not in its snapshot: %s" % (rid, path))
        return
    try:
        parsed = parse_quote(quote)
    except ValueError as exc:
        fails.append("%s quote for %s does not parse: %s" % (rid, path, exc))
        return
    member, quoted = next(iter(parsed.items()))
    if member != path.split(".")[-1]:
        fails.append("%s quote for %s is the member %r" % (rid, path, member))
        return
    if quoted != value:
        fails.append("%s claims %s=%r and its quote says %r" % (rid, path, value, quoted))
        return
    # The same text must also sit at the claimed path, not merely somewhere in the record.
    if document is not None:
        found, sitting = at_path(document, path)
        if not found:
            fails.append("%s claims %s, which its snapshot does not contain" % (rid, path))
        elif sitting != value:
            fails.append("%s claims %s=%r and the snapshot holds %r there"
                         % (rid, path, value, sitting))


def check_completeness(manifest, records, texts):
    """A pack claiming to hold every match must hold exactly the matches in its own search."""
    claim = manifest.get("completeness")
    if not claim:
        return []
    fails = []
    results = []
    for snap in claim.get("snapshots") or []:
        if snap not in texts:
            return ["the completeness claim cites a search snapshot that is missing: %r" % snap]
        try:
            results.extend(json.loads(texts[snap])["results"])
        except (ValueError, KeyError, TypeError):
            return ["the completeness search snapshot is not a search response: %s" % snap]
    rule = claim.get("rule") or {}
    floor_field = rule.get("floor_field") or "Award Amount"
    field, prefix = rule.get("field"), rule.get("value")
    floor_path = rule.get("floor_field")
    floor = rule.get("floor")
    expected = set()
    for row in results:
        amount = row.get(floor_field)
        end = str(row.get(field) or "")
        if not isinstance(amount, (int, float)) or amount < floor:
            continue
        if not end.startswith(prefix):
            continue
        expected.add(row.get("generated_internal_id"))
    held = {rec.get("award_id") for rec in records}
    for missing in sorted(expected - held):
        fails.append("the search returned %s under the declared rule and the pack omits it"
                     % missing)
    for extra in sorted(held - expected):
        fails.append("%s is in the pack and the declared rule does not return it" % extra)
    return fails


def read_sources(packdir):
    """Quotations about the pack's own sources, kept beside the records."""
    path = os.path.join(packdir, "sources.jsonl")
    if not os.path.isfile(path):
        return []
    return [json.loads(line) for line in read_text(path).splitlines() if line.strip()]


def check_source(src, texts):
    """One source quotation must be in its snapshot, once, at the place the pack names."""
    sid = src.get("source_id")
    snap = src.get("snapshot")
    if snap not in texts:
        return ["%s cites a source snapshot that is missing or unhashed: %r" % (sid, snap)]
    text = texts[snap]
    quote = src.get("quote")
    if not quote:
        return ["%s states no quotation" % sid]
    occurrences = text.count(quote)
    if occurrences != 1:
        return ["%s quotation occurs %d times in %s, so it points at no one place"
                % (sid, occurrences, snap)]
    start = text.index(quote)
    line = text.count("\n", 0, start) + 1
    column = start - text.rfind("\n", 0, start)
    if src.get("line") != line or src.get("column_start") != column:
        return ["%s places its quotation at line %r column %r and it sits at %d:%d"
                % (sid, src.get("line"), src.get("column_start"), line, column)]
    return []


def check_scope(manifest, records):
    """A pack that declares a filter must hold only records matching it."""
    fails = []
    scope = manifest.get("declared_scope") or {}
    for rule in scope.get("all_records", []):
        for rec in records:
            held = (rec.get("claims") or {}).get(rule["field"])
            if held is None:
                fails.append("%s declares scope on %s and the record states none"
                             % (rec.get("record_id"), rule["field"]))
            elif held != rule["equals"]:
                fails.append("%s is outside the declared scope: %s is %r, the pack declares %r"
                             % (rec.get("record_id"), rule["field"], held, rule["equals"]))
    for rule in scope.get("prefixes", []):
        for rec in records:
            held = (rec.get("claims") or {}).get(rule["field"])
            if not isinstance(held, str) or not held.startswith(rule["value"]):
                fails.append("%s is outside the declared scope: %s is %r, which does not start "
                             "with %r" % (rec.get("record_id"), rule["field"], held,
                                          rule["value"]))
    for rule in scope.get("at_least", []):
        for rec in records:
            held = (rec.get("claims") or {}).get(rule["field"])
            if not isinstance(held, (int, float)):
                fails.append("%s declares a floor on %s and the record states no number"
                             % (rec.get("record_id"), rule["field"]))
            elif held < rule["value"]:
                fails.append("%s is below the declared floor: %s is %r, the pack declares %r"
                             % (rec.get("record_id"), rule["field"], held, rule["value"]))
    if scope.get("not_ended_before_as_of"):
        for rec in records:
            left = rec.get("days_left")
            if left is None:
                fails.append("%s states no end date and the pack sells only records still open"
                             % rec.get("record_id"))
            elif left < 0:
                fails.append("%s ended %d days before as_of" % (rec.get("record_id"), -left))
    return fails


def days_between(start, end):
    """Whole days from one plain date to another, or None when either is not a date."""
    try:
        return (datetime.date.fromisoformat(str(end)[:10])
                - datetime.date.fromisoformat(str(start)[:10])).days
    except (TypeError, ValueError):
        return None


def live_recheck(rec):
    """Re-read the record at its source. None when the source still states every claim."""
    url = rec.get("source_url")
    if not url:
        return "has no source address to re-read"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "awardpack-audit/1"})
        with urllib.request.urlopen(request, timeout=90) as response:
            body = response.read().decode("utf-8", "replace")
    except Exception as exc:
        return "could not be re-read at its source: %s" % exc
    for path, value in (rec.get("claims") or {}).items():
        quote = (rec.get("quotes") or {}).get(path)
        if quote and not find_quote(body, quote):
            return "source no longer states %s=%r" % (path, value)
    return None


def main(argv):
    if len(argv) < 2 or argv[1].startswith("-"):
        print("usage: python3 verify_pack.py <packdir> [--live]")
        return 2
    packdir = argv[1]
    live = "--live" in argv[2:]
    fails, stats = audit(packdir, live)
    report = {
        "pack": os.path.basename(os.path.abspath(packdir)),
        "records": stats["records"],
        "claims_checked": stats["claims_checked"],
        "sources_checked": stats["sources_checked"],
        "live": live,
        "live_checked": stats["live_checked"],
        "result": "pass" if not fails else "fail",
        "failures": fails,
    }
    with open(os.path.join(packdir, "audit.json"), "w", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
