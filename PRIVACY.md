# Privacy and Removal Requests

## Release safeguards

The public demonstration sample contains only new local record numbers,
the role `post` and screened text. Source account IDs, post IDs, timestamps,
structured locations and the source row mapping are excluded.

The [masking rules](Corpus_Cleaning_and_Masking_Rules.md) cover visible
mentions, account references, contact details, links, access keys,
identity and payment card numbers, and labelled or street addresses.
Additional checks cover numbers interrupted by emoji, self-introductions,
source credits and selected nickname patterns. The [manifest](datasets/manifest.json)
records aggregate edit counts and checksums.

The sample retains natural wording, topics, emoji, some place names
and references to public figures. Context or exact phrases can still
identify a source. Automated checks and human review cannot guarantee
anonymity. Do not try to identify or contact the original users.

## Reporting residual information or requesting removal

Open an issue in this repository without reproducing the sensitive text. State
the platform folder and local record ID, for example `rednote-00042`, and mark
the issue as a privacy or removal request. A maintainer should remove the record
and rebuild the paired release rather than publishing the sensitive value in a
discussion or commit message.

For a security vulnerability, use the private process described in
`SECURITY.md` instead of a public issue.
