# EmojiCorpus_Analyzer_1

EmojiCorpus_Analyzer_1 is a local Streamlit workbench for searching and
analysing emoji in Chinese social-media corpora. It supports concordance,
thread context, frequency, position, structure, collocation, tokenization,
and co-occurrence networks. Unicode emoji and platform-native emoji are
indexed separately.

The software and synthetic examples are available under the
[MIT License](LICENSE). The privacy-screened samples in
[`datasets/`](datasets/README.md) contain 200 Weibo texts and 200 RedNote
(Xiaohongshu) texts. A separate [Restricted Data License](datasets/DATA_LICENSE.md)
applies to these samples. The texts are paired by total formal emoji count
and do not represent either platform or its users.

## 中文说明

本仓库提供可在本地运行的中文社交媒体 emoji 语料分析工具。软件源代码、使用文档
及 [`app/demo/`](app/demo/) 中的合成示例采用 [MIT 许可证](LICENSE)。

[`datasets/`](datasets/README.md) 中的微博和小红书真实语料各 200 条，均经过隐私筛查。
样本按 emoji 总数配对，不能代表两个平台的整体情况。
这些语料及配套资源适用单独的[限制性数据使用协议](datasets/DATA_LICENSE.md)。
无需申请即可在本地用于 ECA 的非商业演示、测试和功能评估。如需使用样本开展独立研究、
发表研究成果、再分发语料、将其并入其他语料库或用于 AI 模型训练、微调和评估，
须事先[申请并取得研究团队的书面许可](datasets/DATA_LICENSE.md#requesting-permission)。
禁止将语料用于商业用途、用户画像、身份识别或联系原作者。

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

The full source corpora are not included in this repository. The associated
paper is available as [arXiv:2612.07075](https://arxiv.org/abs/2612.07075).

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
complete anonymization. Read the [privacy guidance](PRIVACY.md) and
[dataset notes](datasets/README.md) before use.

## Citation

If you use EmojiCorpusAnalyzer (ECA) in your research, please cite the
following paper.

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

### Software

The [MIT License](LICENSE) covers the ECA source code, software
documentation and synthetic examples in [`app/demo/`](app/demo/).
You may use, modify and distribute the software, including commercially,
under the terms of that license. Citation is optional for software use.

### Corpus data

The MIT License excludes [`datasets/`](datasets/README.md). You may use
the 400 public records and their accompanying resources locally for
non-commercial demonstration, testing and evaluation of ECA.

Independent research, publication of findings, redistribution, inclusion
in other datasets and AI model training, fine-tuning or evaluation require
prior written permission. Commercial use of the data is prohibited.
See the [Restricted Data License](datasets/DATA_LICENSE.md) for the
[request procedure](datasets/DATA_LICENSE.md#requesting-permission)
and citation requirements for approved research. The team considers
academic requests for the full corpora separately.

### Third-party materials

The original posts and platform emoji artwork remain subject to the
rights of their respective holders, including when shown in screenshots.

The DLUT Chinese Emotion Ontology is not bundled. The application only provides
a local importer; obtain the resource from its official page and follow its
research-and-teaching terms and citation requirements.

## Security

The application is designed for local use and binds to `127.0.0.1` in the
documented command. Do not expose it directly to the public internet. Import
limits are applied to uploaded lexicon archives and tables. See `SECURITY.md`.
