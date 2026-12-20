# Public demonstration data

## Selection and public fields

The original release on 4 December 2026 sampled 200 pairs from two
private collections. Each pair has the same number of formal emoji.
Sampling was proportional within strata defined by that count, using
seed `20261204`. The sample supports testing of ECA and cannot support
estimates of platform prevalence.

Each JSONL record has a sequential local `id`, a `role` of `post` and
a `text` field. The release omits platform user IDs, post IDs, timestamps,
structured location data and the mapping back to source rows.

## Privacy review

On 20 December 2026 the team screened the same 400 texts again. The first
release had already masked mentions with `@用户` and other detected
identifiers with `〈＊〉`. The additional review covered contact details
split by emoji, account references, bylines, names in self-introductions
and specific addresses, including shop units on a separate line.

ECA identifies Unicode emoji and the declared platform forms before
masking. A temporary copy with the emoji spans marked allows the detector
to match across them. Only the sensitive characters outside those spans
are replaced in the released text. Each mask occupies one Unicode code
point and has the same UTF-8 width as the original character. The mask for
a one-byte character is `X`, so masked digits still count as accompanying
text in ECA. The mask for a three-byte character is `＊`. The manifest lists
the full mapping. Treat these strings as placeholders in lexical analyses.

The review preserved record order, raw emoji forms, offsets, sequences
and sentence and punctuation positions. The manifest records the current
pass and previous edit counts separately. Edit counts refer to matches
that changed text. A single match can span multiple groups of characters.

## Rechecking a release

Install the dependencies from `tools/requirements.txt` and run the
following commands from the repository root. Use a fresh output directory.

```sh
python tools/build_public_sample.py --source-root . --rescreen --output /tmp/eca-reviewed
python tools/verify_release.py --datasets /tmp/eca-reviewed --baseline datasets
```

The first command screens the existing sample in order. Omit `--rescreen`
only when drawing a new sample from private collections. The baseline
argument points to the previous datasets directory. It enables direct
comparison with the previous version, in addition to checking the current
manifest. Review flagged passages privately. Do not post original text in
issues or logs. See the [privacy guidance](PRIVACY.md).
