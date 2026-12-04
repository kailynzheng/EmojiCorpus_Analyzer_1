# Public Demonstration Datasets

Release date: 2026-12-04.

This folder contains 200 Weibo texts and 200 RedNote texts selected as paired,
privacy-screened demonstration inputs for EmojiCorpus_Analyzer_1. The sample is
not representative of either platform.

| Platform | Records | Profile | PNG assets |
| --- | ---: | --- | ---: |
| Weibo | 200 | `weibo/profile.json` | 100 |
| RedNote | 200 | `rednote/profile.json` | 28 |

Each JSONL row contains only a newly assigned local `id`, `role=post`, and
`text`. Load a records file together with the profile in the same folder.

`manifest.json` records the deterministic sampling method, fixed seed, selected
parent-row positions, privacy edit counts, inventory sizes, asset counts, and
SHA-256 checksums. The release method is documented in
`../Corpus_Cleaning_and_Masking_Rules.md` and implemented in
`../tools/build_public_sample.py`.

The two sides were sampled using the same parent-row positions and retain equal
total formal emoji counts at each paired position. This construction supports a
software consistency demonstration; it does not support platform prevalence or
population-level comparison.

Before using the files, read `../PRIVACY.md` for the release safeguards,
limitations of automated masking, and the reporting process.
