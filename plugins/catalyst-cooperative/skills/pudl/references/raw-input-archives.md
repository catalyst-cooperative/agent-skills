# Raw Input Archives (Zenodo and the S3 Cache)

## Use this when

- The user wants to trace a value to the original agency file, verify a transformation, or reach years or fields PUDL has not processed.
- Resolving a raw archive's S3 path, or telling a concept DOI from a concrete DOI.
- Do not raise this with users who have not asked about provenance. Most users should use the processed PUDL outputs.

## What the archives are

PUDL republishes data from US government agencies.
Every raw input dataset is archived on Zenodo (CERN's research data platform) and mirrored to S3, for two reasons:

1. **Reproducibility.** Each PUDL release is built from a specific, citable Zenodo archive, and the DOI in the release metadata identifies exactly which raw data was used.
1. **Independent fallback.** If an agency removes or changes data on its website, the Zenodo archive remains accessible.

For agents, Zenodo is a provenance and permanence layer, not the place to explore raw metadata or files.
**Prefer the cached S3 copy**, which has the same `datapackage.json` and raw files.
Use `zenodo.org` only when the user wants a browser landing page or a citable DOI link, or needs a version that has been purged from the S3 cache.

## Where the archives live

```text
s3://pudl.catalyst.coop/zenodo/<dataset>/<concrete-doi-path>/datapackage.json
```

- `<dataset>` is the source's short code (`ferc1`, `eia923`, `epacems`, `phmsagas`, `ferccid`, ...), the `name` field in the descriptor's `sources` array (see [Source metadata](./source-metadata.md)).
- `<concrete-doi-path>` is the Zenodo **record DOI** with `/` replaced by `-`.
    For DOI `10.5281/zenodo.17091669` it is `10.5281-zenodo.17091669`, giving `s3://pudl.catalyst.coop/zenodo/ferc1/10.5281-zenodo.17091669/datapackage.json`.
- Zenodo community home: <https://zenodo.org/communities/catalyst-cooperative/records>.
- Each directory's `datapackage.json` is non-tabular: resources carry `bytes` and `hash` for integrity checks but no `schema`.
    Several DOI versions may coexist; the nightly build uses the one referenced in its `zenodo_doi` configuration.

## Concept DOI versus concrete DOI

- The `concept_doi` field in a `sources` record, and the DOI on a source's docs page, identify the dataset's whole archive lineage.
    Give it to users as the stable public citation link.
- The S3 path uses a **concrete DOI** for one specific archived version.
    It cannot be derived from the concept DOI. For example, a docs page may list concept DOI `10.5281/zenodo.18248545` while the cached directory is `10.5281-zenodo.18793102`.

List the dataset's S3 prefix and use whichever concrete-DOI directory matches the record you need; do not assume it matches the concept DOI.

```bash
aws s3 ls --no-sign-request s3://pudl.catalyst.coop/zenodo/ferc1/
```

To build a DOI link from a Zenodo record ID such as `19367768`, use `https://doi.org/10.5281/zenodo.<record_id>`.

Use the cached S3 `datapackage.json` to inspect source metadata, find file names and checksums, check licensing or provenance fields, or reach the raw files themselves.
