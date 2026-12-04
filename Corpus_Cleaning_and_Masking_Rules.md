# Public Demonstration Data: Cleaning and Masking Rules

Release date: 2026-12-04.

## Source and sampling

The public release is derived from a non-public paired demonstration collection
of 5,000 Weibo posts and 5,000 RedNote notes. It selects 200 paired rows with a
fixed seed (`20261204`) using proportional stratified random sampling by the
total number of detected formal emoji occurrences. The same source-row indexes
are selected on both sides, preserving equal emoji totals within every pair.

The public sample is not representative of either platform. It is intended to
exercise retrieval and analysis functions across a range of emoji counts.

## Public record construction

Each record receives a new local sequential ID and contains only `id`,
`role=post`, and `text`. Source account IDs, source post IDs, timestamps, and
structured location fields are excluded.

Release-time masking is applied to:

- URLs and email addresses;
- labelled account IDs, access keys, and API-key-like values;
- national-ID-like and payment-card-like numbers;
- mobile, landline, and labelled telephone numbers;
- labelled addresses and street-level addresses; and
- visible account mentions, including handles beginning with symbols or emoji.

Contact, address, and numeric values are replaced with `〈＊〉`; account mentions
are replaced with `@用户`. Emoji forms and the surrounding non-matched text are
otherwise retained. Release checks verify record schema, paired emoji totals,
profile mappings, image format, and SHA-256 checksums.

The implementation is in `tools/build_public_sample.py`. The parent 5,000-record
dataset is not distributed.
