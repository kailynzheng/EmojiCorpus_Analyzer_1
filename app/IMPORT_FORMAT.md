# Corpus import format

## One format for every platform

Corpus Manager has one import form. Supply UTF-8 CSV or JSONL normalized records and a UTF-8 JSON platform profile. The same fields work for Weibo, RedNote, and other platforms. Native exports with different column names must be converted first.

### RedNote native export fields for conversion

| Input | Required fields | Analysis text and links |
| --- | --- | --- |
| Notes CSV | `title`, `desc` | One note per nonblank row, identified by the CSV record number |
| `notes.jsonl` in a paired folder | `note_id`, `title`, `desc` | One note per unique retained ID |
| `comments.jsonl` in the same folder | `comment_id`, `note_id`, `content`, `level`, `parent_comment_id` | Level 1 is a first-level comment. Level 2 is a reply, whose direct parent can be another reply in the same note |

These are source export fields, not the required fields of the common importer. Preserve note and comment links in normalized `id`, `post_id`, and `parent_id`. The original `desc`, `notes.jsonl`, and `comments.jsonl` markers remain unchanged.

For this export, put bracket labels ending in uppercase `R` in the profile
`native_emoji` list when the part before `R` is nonempty. Unicode uses a separate
sequence rule. The terminal `[话题]` in an inline `#topic[话题]#` is
kept in the text and excluded from bracket candidates. The topic index uses
the name without that marker. The rule describes this export representation
and its accepted matches. Other bracket strings can be inspected as candidates.

`search_word` and `source_keyword` describe the collection query in the
source export. A converter may copy those labels into normalized `domains`;
the common importer assigns local index keys.

See the [constructed CSV](demo/rednote_native.csv) and
[constructed JSONL notes](demo/rednote_native/notes.jsonl) with
[their comments](demo/rednote_native/comments.jsonl) for example inputs.

## Normalized records and profile

Corpus Manager takes two local files. The record data use UTF-8 CSV or JSONL,
and the platform profile uses UTF-8 JSON. For a complete working pair,
see [Weibo CSV](demo/weibo.csv) with [its profile](demo/weibo_profile.json)
or [RedNote JSONL](demo/rednote.jsonl) with [its profile](demo/rednote_profile.json).
The labels in these examples are invented.

### Platform profile

```json
{
  "schema_version": 1,
  "name": "My local corpus",
  "platform": "rednote",
  "platform_name": "RedNote",
  "native_emoji": ["[sample-token]"],
  "native_emoji_images": {"[sample-token]": "emoji_images/sample-token.png"},
  "synthetic": false
}
```

Set `platform` to a lowercase identifier made from letters, digits, and
separating hyphens. `platform_name` is the readout label. Supply the exact
bracketed emoji strings used in your input under `native_emoji`. Each is
one pair of square brackets around 1–40 characters. An empty array allows
analysis of Unicode emoji alone. `synthetic` is optional and defaults to
false. `native_emoji_images` is optional. Its keys must occur in `native_emoji`; each value is an image path relative to the profile file and inside that folder. PNG and GIF are recommended; WebP and JPEG are also accepted. Missing images leave the bracketed name visible. For `[笑哭R]`, put `笑哭R.png` or `笑哭R.gif` in `datasets/rednote/emoji_images/` and map that exact label to the file. The uppercase `R` is part of the source label.

### Records

| Field | Meaning |
| --- | --- |
| `id` | Required unique local string linking the records in this input |
| `text` | Required nonempty text. Spaces, emoji, punctuation, and line endings are retained |
| `role` | `post`, `comment`, or `reply`. A blank or omitted value defaults to `post` |
| `post_id` | ID of a comment or reply's original post, when available |
| `parent_id` | ID of a nested reply's direct comment, when available |
| `domains` | Optional labels for original posts, as a JSON array or pipe-separated CSV value |

Quote CSV fields containing commas, quotes, or line breaks. In JSONL, use
one object per line and JSON escapes within each string. Other fields are
ignored. Threads attach children where the references and recorded roles
agree. Records with unavailable links can still be searched and counted.
Topic matching uses inline `#topic#` markers.

Each index records a hash of the source bytes and its versioned import
recipe. During indexing, internal corpus IDs are assigned in input order.
Character offsets are zero-based and end-exclusive in the supplied text.
An unchanged source and profile reuse the same index. A changed input or
profile produces a separate index.

### Command line

```sh
python -m utils.corpus_import demo/weibo.csv demo/weibo_profile.json
```

The command prints the local index path. **Open an existing DuckDB corpus**
opens that same index in the interface. Prepared WEC databases can use that
read-only entry directly.
