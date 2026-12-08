# EmojiCorpus_Analyzer_1

EmojiCorpus_Analyzer_1 is a local Streamlit workbench for searching and
analysing emoji in Chinese social-media corpora. It supports concordance,
thread context, frequency, position, structure, collocation, tokenization,
and co-occurrence networks. Unicode emoji and platform-native emoji are
indexed separately.

The public repository contains a privacy-screened demonstration sample of
200 Weibo texts and 200 RedNote texts. The texts are paired by total formal
emoji count and are intended to demonstrate the software, not to represent
either platform or its users.

## 中文说明

本仓库提供本地运行的中文社交媒体 emoji 语料分析工具，以及经过再次隐私筛查的
微博、小红书演示样本各 200 条。公开样本仅用于展示检索和分析流程，不是平台代表性
样本，不应被用于用户画像、身份推断或联系原作者。

## Interface preview

### Corpus import

![Corpus import screen](docs/images/app-home.png)

### Corpus overview

![Corpus overview using the 200-text public Weibo demonstration sample](docs/images/corpus-overview.png)

### Emoji frequency

![Emoji frequency analysis using the 200-text public Weibo demonstration sample](docs/images/emoji-frequency.png)

## Repository contents

- `app/`: analyzer application, synthetic examples, tests, and import guide.
- `datasets/`: paired public demonstration records, profiles, required PNG
  assets, and a checksum manifest.
- `tools/build_public_sample.py`: maintainer utility for rebuilding the
  privacy-screened public demonstration sample from non-public source
  collections.
- `PRIVACY.md`: release safeguards and the process for reporting residual
  identifying information.

The full source corpora are not distributed. The associated paper is available
as [arXiv:2612.07075](https://arxiv.org/abs/2612.07075).

## Install and run

Python 3.11 is the tested version.

```sh
cd app
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8506
```

In **Corpus Manager → Import a corpus**, select one of these pairs:

- `../datasets/weibo/records.jsonl` and `../datasets/weibo/profile.json`
- `../datasets/rednote/records.jsonl` and `../datasets/rednote/profile.json`

Indexes and tokenization data stay on the local computer. On macOS the default
location is `~/Library/Application Support/EmojiCorpus_Analyzer_1`; set
`ECA_DATA_HOME` to choose another location.

## Tests

```sh
cd app
python -m pip install -r requirements-dev.txt
python -m pytest
```

Verify the published data, checksums, privacy patterns, profile mappings, PNG
assets, and paired emoji counts:

```sh
python -m pip install -r tools/requirements.txt
python tools/verify_release.py
```

## Data scope and privacy

The public files contain local sequential IDs, `role=post`, and text. Source
user IDs, post IDs, timestamps, and structured location fields are not
included. A second release-time filter masks detected URLs, email addresses,
account identifiers, access tokens, identity-number patterns, phone numbers,
street addresses, and account mentions. Automated masking cannot guarantee
complete anonymization; see `PRIVACY.md` and `datasets/README.md` before use.

## Citation

Use of this software requires citation of the associated paper:

> Chuyue Zheng, Xiaodong Yang, and Bingkun Yu (2026). *EmojiCorpusAnalyzer
> (ECA): An Index and Retrieval Workbench for Emoji in Chinese Social-Media
> Corpora.* [arXiv:2612.07075](https://arxiv.org/abs/2612.07075).

```bibtex
@misc{zheng2026emojicorpusanalyzer,
  author        = {Chuyue Zheng and Xiaodong Yang and Bingkun Yu},
  title         = {EmojiCorpusAnalyzer (ECA): An Index and Retrieval Workbench for Emoji in Chinese Social-Media Corpora},
  year          = {2026},
  eprint        = {2612.07075},
  archivePrefix = {arXiv},
  primaryClass  = {cs.IR},
  url           = {https://arxiv.org/abs/2612.07075}
}
```

GitHub-compatible citation metadata is also provided in `CITATION.cff`.

## License

Prior written approval is not required. The software may be used only for
non-commercial academic research, non-commercial research analysis, and
teaching. Every permitted use must cite the paper above. Commercial use is
prohibited. See `LICENSE` for the complete terms.

The DLUT Chinese Emotion Ontology is not bundled. The application only provides
a local importer; obtain the resource from its official page and follow its
research-and-teaching terms and citation requirements.

## Security

The application is designed for local use and binds to `127.0.0.1` in the
documented command. Do not expose it directly to the public internet. Import
limits are applied to uploaded lexicon archives and tables. See `SECURITY.md`.
