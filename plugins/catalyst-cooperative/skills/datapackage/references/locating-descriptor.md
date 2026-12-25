# Locating a Descriptor

## Use this when

- Finding or downloading a `datapackage.json`, and recording its base URL.
- Resolving a resource's `path` to a file you can open.
- Checking a downloaded file against the descriptor's `bytes` or `hash`.

## Finding the descriptor

Check in this order:

1. **User-provided path** — the user may have a local file or know the URL.
1. **Alongside the data files** — `datapackage.json` is conventionally placed in the
    same directory as the data files it describes.
1. **Published URL** — dataset publishers often host the descriptor at a stable HTTPS
    URL. Check the dataset's README or documentation.

**Multiple descriptor files**: the spec requires the filename `datapackage.json`, but
in practice a directory may contain several descriptors (e.g.
`pudl_parquet_datapackage.json`, `ferc1_xbrl_datapackage.json`) associated with
different datasets. Treat each as a separate package.

**Remote descriptors and path resolution**: if you download a remote `datapackage.json`,
store its original base URL. Resource `path` values may be relative (e.g.
`my_table.parquet`) and must be resolved against that base URL, not the local download
directory. For example, if the descriptor was at
`https://example.com/data/datapackage.json` and a resource has `path: my_table.parquet`, the full data URL is `https://example.com/data/my_table.parquet`.

```bash
# Download and record the base URL
BASE_URL="https://example.com/data"
curl -O "$BASE_URL/datapackage.json"
PKG=datapackage.json

# Resolve a resource path to its full URL
jq -r '.resources[] | select(.name == "my_table") | .path' "$PKG"
# → "my_table.parquet"  (prepend $BASE_URL/ to get the full URL)
```

**Version checking**: before using a descriptor, verify it matches the data you have.
If the descriptor contains hash or byte-size information for resources, check them:

```bash
# Look for hash or bytes fields on resources (non-standard but common)
jq '.resources[] | {name, hash, bytes}' "$PKG"
```

Store the local path in `PKG` for reuse in queries.

## Integrity fields

**Integrity fields**: real-world descriptors often include `bytes` (file size in bytes)
and `hash` (checksum) on each resource. The `hash` value is usually in
`algorithm:hex` format (e.g. `"md5:abc123..."` or `"sha256:def456..."`); if no prefix
is present, assume MD5. For small files, use these to verify a download. For large
files (hundreds of MB or more), hashing is slow — check `bytes` first as a quick
sanity check, and only verify the hash if you suspect corruption.

```bash
# Find which resources have hashes
jq '.resources[] | select(.hash != null) | {name, bytes, hash}' "$PKG"

# Check hash of a downloaded file (macOS — strip any "md5:" prefix before comparing)
md5 stations.csv

# Check hash (Linux)
md5sum stations.csv
```

## Confirming a resource's data path

```bash
# Data file path for a resource (may be a relative path or a URL)
jq -r '.resources[] | select(.name == "my_table") | .path' "$PKG"

# List resource names and their paths
jq -r '.resources[] | "\(.name)\t\(.path)"' "$PKG"
```

If the path is relative, prepend `$BASE_URL/` (recorded above). Then load — see
[Loading with DuckDB](./loading-with-duckdb.md).
