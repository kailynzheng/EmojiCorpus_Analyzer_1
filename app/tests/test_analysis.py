import pandas as pd

from utils.analysis import collocations_from_occurrences


def test_missing_cached_marginal_uses_observed_frequency():
    occurrences = pd.DataFrame([
        {"content_display": "[允悲]发花", "char_start": 0, "char_end": 4},
    ])
    result = collocations_from_occurrences(
        occurrences,
        corpus_texts=[],
        left_window=5,
        right_window=5,
        mode="word",
        include_topics=False,
        marginal_counts={},
        total_token_count=100,
    )
    row = result[result["搭配项"] == "发花"].iloc[0]
    assert row["共现次数"] == 1
    assert row["语料频数"] == 1
