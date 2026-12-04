# Security Policy

EmojiCorpus_Analyzer_1 is a local research application. Run it on a trusted
computer, bind it to `127.0.0.1`, and do not expose the Streamlit service
directly to the public internet.

Only import corpora and lexicons from sources you trust. The application limits
uploaded file size, archive member count, decompressed table size, compression
ratio, row count, and column count, but file parsers can still contain defects.

To report a vulnerability, use GitHub's private vulnerability reporting feature
under the repository's **Security** tab if it is enabled. Do not include private
corpus text, credentials, or exploit data in a public issue.

Supported releases are the current default branch only.
