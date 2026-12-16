#!/usr/bin/env python3
"""Check the published copy, over the network, the way a visitor receives it.

Fetch the live page, the live `award-pack.zip` and the standalone `pack/verify_pack.py`,
unpack the archive, and run the downloaded check against the downloaded pack. The point is
that nothing is trusted from this working copy: every byte comes from the public address.

    python3 live_check.py
    python3 live_check.py --base https://example.test/pack/

It prints one JSON report and exits 0 only when the page, the archive, the standalone check
and the audit it runs all hold. Set LIVE_BASE to point it somewhere else.
"""
import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

DEFAULT_BASE = "https://faresrafat3.github.io/federal-awards-pack/"
TIMEOUT = 60


def base_url():
    return os.environ.get("LIVE_BASE", DEFAULT_BASE)


def fetch(url):
    """GET `url` and return (status, content_type, body). A 404 is a value, not an exception."""
    request = urllib.request.Request(url, headers={"User-Agent": "federal-awards-pack live check"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), b""


def safe_members(archive):
    """Members a visitor can unpack without writing outside the folder they chose."""
    for info in archive.infolist():
        name = info.filename
        if name.startswith("/") or ".." in name.replace("\\", "/").split("/"):
            raise ValueError("archive member escapes the target folder: %s" % name)
        yield info


def unpack(archive_bytes, target):
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        archive.extractall(target, members=list(safe_members(archive)))
    return target


def run_verifier(packdir):
    """Run the downloaded check in the downloaded pack and return (exit code, report)."""
    result = subprocess.run(
        [sys.executable, "verify_pack.py", "."],
        cwd=packdir,
        capture_output=True,
        text=True,
    )
    report = None
    written = os.path.join(packdir, "audit.json")
    if os.path.exists(written):
        with open(written, "r", encoding="utf-8") as handle:
            try:
                report = json.load(handle)
            except ValueError:
                report = None
    return result.returncode, report, result.stdout, result.stderr


REQUIRED = (
    "page_status",
    "page_has_archive_link",
    "archive_status",
    "verifier_status",
    "verifier_matches_archive",
    "verifier_exit",
    "audit_result",
)


def live_journey(url=None):
    """Fetch the page, the archive and the check, then audit the unpacked download."""
    page_url = url or base_url()
    base = page_url if page_url.endswith("/") else page_url + "/"
    evidence = {"page": page_url}

    status, _, body = fetch(base)
    evidence["page_status"] = status
    evidence["page_has_archive_link"] = b"award-pack.zip" in body

    status, _, archive_bytes = fetch(base + "award-pack.zip")
    evidence["archive_status"] = status
    evidence["archive_bytes"] = len(archive_bytes)

    status, _, standalone = fetch(base + "pack/verify_pack.py")
    evidence["verifier_status"] = status

    # A download that did not arrive is a failure to report, not an exception: the check runs
    # against whatever is published, and a 404 or a partial file must show as one.
    if evidence["archive_status"] != 200 or evidence["verifier_status"] != 200:
        return evidence

    try:
        with tempfile.TemporaryDirectory(prefix="live-pack-") as tmp:
            packdir = os.path.join(tmp, "pack")
            os.makedirs(packdir)
            unpack(archive_bytes, packdir)
            with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
                inside = archive.read("verify_pack.py")
            evidence["verifier_matches_archive"] = standalone == inside
            code, report, _, _ = run_verifier(packdir)
            evidence["verifier_exit"] = code
            evidence["audit_result"] = (report or {}).get("result")
            evidence["records"] = (report or {}).get("records")
    except (zipfile.BadZipFile, ValueError) as exc:
        evidence["error"] = "%s: %s" % (type(exc).__name__, exc)
    return evidence


def passed(evidence):
    """True only when every step of the journey happened and the downloaded audit passed."""
    return all(
        step in evidence for step in REQUIRED
    ) and (
        evidence["page_status"] == 200
        and evidence["page_has_archive_link"]
        and evidence["verifier_matches_archive"]
        and evidence["verifier_exit"] == 0
        and evidence["audit_result"] == "pass"
    )


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=None, help="address the pack is served at")
    args = parser.parse_args(argv)
    evidence = live_journey(args.base)
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0 if passed(evidence) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
