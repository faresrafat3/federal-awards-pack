# United States federal contracts ending in 2027

This is the pack, its evidence, and the check that decides whether either may be sold.

## What you received

```
manifest.json     what the pack claims, the query behind it, and a fingerprint per saved file
records.jsonl     one line per contract: the figures, a quotation of each, and its address
sources.jsonl     the licence quotations and where each sits in its saved page
snapshots/        the bytes every claim was read from, exactly as they arrived
verify_pack.py    the check, a single file with no dependencies
audit.json        the result of running the check on this copy
index.html        a one-page summary of the pack and the audit
```

## Run the check

```
python3 verify_pack.py .
```

It prints a JSON report and writes `audit.json`. It exits 0 when every claim holds.

To re-read the government's own records live as well, which needs a network connection:

```
python3 verify_pack.py . --live
```

Nothing needs installing. Python 3.8 or newer is enough.

## What the check proves

For every record:

1. **The saved file is the one that was sealed.** Its sha256 digest equals the value in
   `manifest.json`. You can confirm this separately with `sha256sum snapshots/<name>`.
2. **The quotation is in the file.** It appears word for word, and it parses as JSON.
3. **The quotation is the field it claims to be.** The value sits at the path the record
   names, so a value that appears somewhere in a record but belongs to another field fails.
4. **Absent means absent.** A field the record calls unavailable is really not in the file.
5. **Derived numbers recompute.** Days remaining is arithmetic on the record's own end date
   and the pack's as-of date, never a number taken on trust.
6. **The link goes to the record.** The permalink ends with the record's own identifier.
7. **Completeness holds.** Every award the saved search returned under the declared rule is
   in the pack, and no award outside that rule is.

For the pack as a whole:

8. **The licence is quoted, not asserted.** Each licence quotation is in its saved page, once,
   at the line and column the pack states.
9. **The declared scope holds.** No record sits outside the filter the pack advertises.

## What the pack does not claim

- It does not say these contracts will be recompeted, extended or allowed to lapse. It says
  when they end and how much is obligated.
- It does not include options, subawards, task orders beneath other vehicles, or awards from
  agencies that report elsewhere.
- It says nothing about a recipient's performance, solvency or suitability.
- Figures are as published on the as-of date in `manifest.json`. Later modifications by the
  agency are not reflected, which is why every record carries its own address.

## Licence

United States federal award records are works of the United States government, which carry no
copyright inside the United States. The two quotations in `sources.jsonl`, with their saved
pages, are the basis for that statement and are checked by the same audit as everything else.

The page in `index.html`, this text, and `verify_pack.py` are the publisher's own work.
