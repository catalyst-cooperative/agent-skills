<!-- markdownlint-disable MD013 -->

# Reading the eCFR

Each FERC chart of accounts is defined in a part of 18 C.F.R.:
[Part 101](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-C/part-101) (Form 1),
[Part 201](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-F/part-201) (Form 2),
[Part 352](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-Q/part-352) (Form 6) and
[Part 367](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-U/part-367) (Form 60).
Look an account up in its form's account file first; see [FERC Charts of Accounts](./ferc-accounts-general.md).

## Reading the CFR without loading it

Parts 101 and 201 are each about 650 KB of text, Part 352 about 165 KB, Part 367 about 290 KB.
Fetch only the text of the account you need:

```bash
python scripts/fetch_ferc_account.py 1 182.3      # Form 1, Part 101
python scripts/fetch_ferc_account.py 6 19-5       # Form 6, Part 352
python scripts/fetch_ferc_account.py 60 930.2     # Form 60, one eCFR section
python scripts/fetch_ferc_account.py 2 489.2 --date 2025-06-30   # historical edition
```

For Parts 101, 201, and 352 the script downloads the part and prints only the text under the account's heading.
Where several accounts share a text (Form 6 `102, 152 Right of way.`), any of the numbers finds it.
For Part 367 it reads `cfr_cite` from `ferc60_accounts.json` and fetches that one section.
Use `--date` to read the edition that applied when older data was reported, since FERC adds, drops and reuses account numbers.
The eCFR has these four parts from January 3, 2017, and nothing earlier.
The script uses only the Python standard library and needs network access to `www.ecfr.gov`.

### The eCFR versioner API

The script is a thin wrapper over the eCFR API, which you can call directly:

```bash
# Latest date with current text for title 18 (the "up_to_date_as_of" field)
curl -s --compressed https://www.ecfr.gov/api/versioner/v1/titles.json

# One whole part as XML (pipe to a file; never into context)
curl -s --compressed -o part101.xml \
    "https://www.ecfr.gov/api/versioner/v1/full/2026-12-10/title-18.xml?part=101"

# One section of a part (Form 60 accounts, § 141.51 for Form 714,
# or § 35.10b for the FERC EQR with part=35&section=35.10b)
curl -s --compressed \
    "https://www.ecfr.gov/api/versioner/v1/full/2026-12-10/title-18.xml?part=367&section=367.9302"
```

Notes:

- The API refuses requests that do not accept compression: use `curl --compressed`, or send `Accept-Encoding: gzip`.
- The date must not be later than `up_to_date_as_of`, or the API returns an error naming the latest date.
- Parts 101, 201, and 352 list accounts in `<EXTRACT>` blocks and as `<HD5>` headings followed by the account's text; Part 367 has one `<DIV8 TYPE="SECTION">` per account.
- `https://www.ecfr.gov/current/title-18/section-NNN.NNN` opens one section in a browser (for example `section-367.9302` or `section-141.51`).
