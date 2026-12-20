# Public Demonstration Datasets

The sample was released on 4 December 2026 and screened again on 20 December 2026.

> **Restricted data.** The software's MIT License excludes this directory.
> You may use these samples locally for non-commercial demonstration,
> testing and evaluation of ECA. Other uses, including independent research,
> publication, redistribution and AI model training, fine-tuning or evaluation,
> require [prior written permission](DATA_LICENSE.md#requesting-permission).
> Commercial use is prohibited. Read the [Restricted Data License](DATA_LICENSE.md)
> and the [privacy guidance](../PRIVACY.md) before using these files.

This folder contains 200 Weibo texts and 200 RedNote texts selected as paired,
privacy-screened demonstration inputs for EmojiCorpus_Analyzer_1. The sample is
not representative of either platform.

| Platform | Records | Profile | PNG assets |
| --- | ---: | --- | ---: |
| Weibo | 200 | `weibo/profile.json` | 100 |
| RedNote | 200 | `rednote/profile.json` | 28 |

Each JSONL row contains only a newly assigned local `id`, `role=post`, and
`text`. Load a records file together with the profile in the same folder.

The [manifest](manifest.json) gives the sampling method, seed, aggregate
distribution of emoji counts, masking counts, inventory sizes and checksums.
The release omits the mapping to source rows. A separate digest covers
the form, class and start and end offsets of every formal emoji in record order.

The second review kept all 400 records in place. Existing `@用户` and `〈＊〉`
markers remain. New masks use repeated `X` or `＊` characters of the same
encoded width as the replaced text. These placeholders can affect word
frequencies and should be excluded from lexical analyses.

See the [masking rules](../Corpus_Cleaning_and_Masking_Rules.md),
[builder](../tools/build_public_sample.py) and [verifier](../tools/verify_release.py).

The two sides were sampled using the same parent-row positions and retain equal
total formal emoji counts at each paired position. This construction supports a
software consistency demonstration; it does not support platform prevalence or
population-level comparison.
