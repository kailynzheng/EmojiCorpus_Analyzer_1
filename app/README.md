# EmojiCorpus_Analyzer_1

EmojiCorpus_Analyzer_1 is a local workbench for emoji search, concordance, thread context, frequency, structure, collocation, and co-occurrence analysis. It counts Unicode emoji and platform-native emoji separately.

## Run the analyzer

Use Python 3.11 or later. From this `app/` directory, run:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8506
```

In **Corpus Manager → Import a corpus**, enter a local UTF-8 CSV or JSONL records file and its JSON platform profile. The same import form works for Weibo, RedNote, and other platforms. The two buttons under **Try with synthetic data** load constructed examples. See the [common input format and image mapping guide](IMPORT_FORMAT.md).

Native platform exports with different fields must first be converted to normalized records. `demo/` contains constructed examples of source export fields. **Open an existing DuckDB corpus** opens a compatible analyzer database in read-only mode.

On macOS, indexes and tokenization data are stored by default in `~/Library/Application Support/EmojiCorpus_Analyzer_1`. Set `ECA_DATA_HOME` to use another local directory. The [privacy-screened 200-record-per-platform demonstration datasets](../datasets/README.md), platform profiles, and required PNG images are in `../datasets/`; each profile maps native emoji labels to its image files.

Prior written approval is not required. The software may be used only for
non-commercial academic research, non-commercial research analysis, or
teaching. Every permitted use must cite the associated paper,
[arXiv:2612.07075](https://arxiv.org/abs/2612.07075). Commercial use is
prohibited. See the repository-root `LICENSE` file for the complete terms and
the root [citation section](../README.md#citation) for the formatted reference.
