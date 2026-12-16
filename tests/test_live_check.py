"""The published copy, checked the way a visitor receives it.

The ask: after the page is live, fetch the live address over the public network, download the
archive and the standalone check, unpack, run the downloaded check on the downloaded pack, and
confirm `"result": "pass"` with exit 0.

The live test fetches the public address, so it fails when nothing is published and when a
published copy is broken - which is the point of running a check after a release. The local
tests build a stand-in publication from the committed page and archive and serve it over HTTP,
so the journey is shown to reject a broken download on any machine.
"""
import functools
import http.server
import io
import json
import os
import shutil
import sys
import threading
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import live_check  # noqa: E402

PAGE = os.path.join(ROOT, "index.html")
ARCHIVE = os.path.join(ROOT, "award-pack.zip")
STANDALONE = os.path.join(ROOT, "pack", "verify_pack.py")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def served():
    """Serve a folder over HTTP on a free port; yield a function that starts one."""
    servers = []

    def _start(directory):
        handler = functools.partial(Quiet, directory=str(directory))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return "http://127.0.0.1:%d/" % server.server_address[1]

    yield _start
    for server in servers:
        server.shutdown()
        server.server_close()


def publish(directory, corrupt=None):
    """Lay out the published folder: page, archive, and the check served on its own."""
    os.makedirs(directory, exist_ok=True)
    shutil.copy(PAGE, os.path.join(directory, "index.html"))
    with open(ARCHIVE, "rb") as handle, zipfile.ZipFile(handle) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    if corrupt:
        entries = corrupt(entries)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for info, raw in entries:
            archive.writestr(info, raw)
    with open(os.path.join(directory, "award-pack.zip"), "wb") as handle:
        handle.write(buffer.getvalue())
    os.makedirs(os.path.join(directory, "pack"))
    shutil.copy(STANDALONE, os.path.join(directory, "pack", "verify_pack.py"))
    return directory


def change_one_claim(entries):
    """Raise one claimed obligation by a cent, leaving its quoted snapshot untouched."""
    changed = []
    for info, raw in entries:
        if info.filename == "records.jsonl":
            lines = raw.decode("utf-8").splitlines()
            first = json.loads(lines[0])
            first["claims"]["total_obligation"] = first["claims"]["total_obligation"] + 0.01
            lines[0] = json.dumps(first)
            raw = ("\n".join(lines) + "\n").encode("utf-8")
        changed.append((info, raw))
    return changed


def test_the_public_address_serves_a_pack_that_passes_its_own_check():
    """The released address, over the public network; the captain asked for this journey."""
    evidence = live_check.live_journey()

    assert evidence["page_status"] == 200
    assert evidence["page_has_archive_link"], "the live page does not link the archive"
    assert evidence["archive_status"] == 200
    assert evidence["verifier_status"] == 200
    assert evidence["verifier_matches_archive"], (
        "the standalone check differs from the one inside the archive"
    )
    assert (evidence["verifier_exit"], evidence["audit_result"]) == (0, "pass")


def test_the_journey_passes_on_a_faithful_publication(served, tmp_path):
    """The journey's own fixture: the committed page and archive, served, must pass."""
    url = served(publish(str(tmp_path / "site")))

    evidence = live_check.live_journey(url)

    assert (evidence["verifier_exit"], evidence["audit_result"]) == (0, "pass")
    assert evidence["verifier_matches_archive"] is True
    assert live_check.passed(evidence) is True


def test_the_journey_rejects_a_downloaded_pack_with_one_changed_claim(served, tmp_path):
    """A corrupted download must fail, so a live pass is not a check that cannot fail."""
    url = served(publish(str(tmp_path / "site"), corrupt=change_one_claim))

    evidence = live_check.live_journey(url)

    assert evidence["page_status"] == 200
    assert (evidence["verifier_exit"], evidence["audit_result"]) == (1, "fail")
    assert live_check.passed(evidence) is False


def test_the_journey_reports_a_missing_download_instead_of_raising(served, tmp_path):
    """Nothing published yet is a reported failure, not a crash."""
    site = publish(str(tmp_path / "site"))
    os.remove(os.path.join(site, "award-pack.zip"))

    evidence = live_check.live_journey(served(site))

    assert evidence["archive_status"] == 404
    assert "verifier_exit" not in evidence
    assert live_check.passed(evidence) is False
