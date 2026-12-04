# Privacy and Removal Requests

## Release safeguards

The public demonstration release:

- uses newly assigned sequential IDs;
- excludes source user IDs, post IDs, timestamps, and structured locations;
- masks detected URLs, emails, labelled accounts and access keys;
- masks mobile, landline, identity-number, and payment-card-like patterns;
- masks labelled and street-level addresses; and
- replaces detected account mentions with `@用户`.

The exact rules and release counts are recorded in `datasets/manifest.json`.
Natural-language anonymization is imperfect, so this repository does not claim
that every text is anonymous in every external-data environment.

## Reporting residual information or requesting removal

Open an issue in this repository without reproducing the sensitive text. State
the platform folder and local record ID, for example `rednote-00042`, and mark
the issue as a privacy or removal request. A maintainer should remove the record
and rebuild the paired release rather than publishing the sensitive value in a
discussion or commit message.

For a security vulnerability, use the private process described in
`SECURITY.md` instead of a public issue.
