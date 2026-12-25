# Blank Forms and Filer Instructions

## Use this when

- Explaining what a column, code, row or schedule actually asks filers to report, when the descriptor does not say.
- Finding, choosing the edition of, and converting a source's blank form or filer instructions.

The jq examples assume `PKG=$(python scripts/fetch_descriptor.py --print-dir)/pudl_parquet_datapackage.json`.

Table and column descriptions in the descriptor summarize what data *contains*, but
they rarely explain what a filer was actually asked to report. For that, go to the
source: the blank form and filer instructions a respondent used to fill it out. These
define a code's exact scope, what a schedule line item is asking for, or how a term was
defined in a given filing year — context that's often impossible to infer from a column
name or description alone, and that changes as forms are revised over the years.

**Check for these whenever you're about to explain what something in the data means,**
not only when the user names the form and asks for it directly — most users won't know
these documents exist. If the source has a `documentation` page, look for a "Download
additional documentation" section on it before falling back to a description-only
answer.

### Finding them

Fetch the source's `.html.md` page and look at its "Download additional documentation" section.
Its links are relative to the page URL (for example `../_downloads/<hash>/<filename>`), so resolve them against the page URL to get a working link:

```bash
PAGE="$(jq -r '.sources[] | select(.name == "ferc1") | .documentation + ".md"' "$PKG")"
curl -s "$PAGE" | grep -n '_downloads/'
# Resolve a relative link against the page URL
python -c 'import sys, urllib.parse as u; print(u.urljoin(*sys.argv[1:]))' "$PAGE" "../_downloads/<hash>/<filename>"
```

Not every source has this section — most FERC forms and some EIA forms do; many
sources don't, and some don't have a
`documentation` page at all (the "no docs page yet" recipe in [Source metadata](./source-metadata.md) lists them). If a source has neither, say so rather than guessing
at or constructing a URL; point the user to the source agency's own page instead (the
`path` field on that source's `sources` record).

Python's `urllib` returns `403 Forbidden` fetching from `docs.catalyst.coop` with its default `User-Agent` string; override it with any other value.
`curl` and `requests` both work with their own defaults.

### Choosing an edition

Multiple editions accumulate over the years as a form is revised. **Prefer the newest
edition** — it's the most likely to describe current reporting practice — with one
twist: recent FERC forms are published as plain `.html`, while older editions (and most
EIA instructions) are PDFs. When a newer edition is easier to read (HTML) than an older
one (PDF), that's an extra reason to prefer it, not just its recency.

### Reading them

HTML editions are plain text — fetch and read them directly, same as any other web page.
PDFs and Word documents (`.docx`, occasionally used for cover memos or errata) need
converting to text first.
Download the file, then convert it with [markitdown](https://github.com/microsoft/markitdown).
Run it without installing anything into the user's environment; the `pdf` and `docx` extras are needed because the base package can't read those formats, and `--python 3.14` is the newest Python markitdown's dependencies support:

```bash
curl -s -o ferc1_blank_2019-12-31.pdf \
    "https://docs.catalyst.coop/pudl/en/nightly/_downloads/fd9ba713087c5c0be586ac51ba237731/ferc1_blank_2019-12-31.pdf"
uvx --python 3.14 --from "markitdown[pdf,docx]==0.1.10" markitdown ferc1_blank_2019-12-31.pdf > ferc1_blank_2019-12-31.md
```

If `markitdown` is already available, use it directly.
Add other extras (for example `xlsx`) the same way for other formats you run into.

These forms often run 50-100+ pages; skim the converted markdown or search it for the
schedule, line item, or term you need rather than reading it front to back.
