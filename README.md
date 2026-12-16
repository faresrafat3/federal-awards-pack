# United States federal contracts ending in 2027

A free, audited pack of every contract in the United States government's public award database
that ends in calendar year 2027 and carries at least five hundred million dollars in
obligations, read on 2026-12-16, together with the check that decides whether its figures hold.

The page is published at https://faresrafat3.github.io/federal-awards-pack/

## Download it

- `award-pack.zip` — the whole pack in one file
- `pack/` — the same files one by one, `verify_pack.py` among them
- `index.html` — the summary page

## Run the check

```
python3 verify_pack.py .
```

It prints a JSON report and writes `audit.json`. It exits 0 when every claim holds. Nothing to
install; Python 3.8 or newer is enough. Add `--live` to re-read the government's own records
over the network as well.

## Why the figures can be trusted

Every figure in the pack is a word-for-word quotation from a saved copy of the government's own
record, sealed with a sha256 fingerprint in `manifest.json`. The check re-reads only those saved
bytes: it confirms each fingerprint, that each quotation appears verbatim at the field the pack
claims, that fields called absent really are absent, that derived numbers recompute, and that the
search that produced the pack was complete.

## Licence

United States federal award records are works of the United States government, which carry no
copyright inside the United States. The two quotations in `sources.jsonl`, with their saved pages,
are the basis for that statement and are checked by the same audit as everything else. The page,
the documentation and `verify_pack.py` are the publisher's own work.

## What the pack does not claim

It does not say these contracts will be recompeted, extended or allowed to lapse; it says when
they end and how much is obligated. It does not include options, subawards or awards from agencies
that report elsewhere. Figures are as published on the as-of date, and every record carries its
own address so you can read the current one.
