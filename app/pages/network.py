from __future__ import annotations

import networkx as nx
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils.analysis import collocations_from_token_rows
from utils.database import active_corpus, platform_forms, query_df
from utils.lexicon_registry import (
    FILTER_MODES,
    all_annotation_columns,
    annotate_frame as annotate_lexicons,
    availability as lexicon_availability,
    categories as lexicon_categories,
    category_label as lexicon_category_label,
    filter_frame as filter_lexicons,
    label as lexicon_label,
    matched_by_any,
    method_note as lexicon_method_note,
    present_frame as present_lexicons,
)
from utils.tokenization import PositionTokenizer
from utils.tokenization_store import active_version, tokenize_rows_cached
from utils.ui import method_note, page_header, require_database, show_platform_forms
from utils.ui_labels import collocation_table


page_header("Co-occurrence Networks", "Explore shared sentences, texts, topics, and token windows.")
if not require_database():
    st.stop()

corpus = active_corpus()
class_names = {"unicode": "Unicode emoji", corpus.native_class: corpus.native_label, "both": "Both classes"}


def graph_figure(edges: pd.DataFrame, max_nodes: int) -> go.Figure:
    graph = nx.Graph()
    for row in edges.to_dict("records"):
        source = str(row["source"])
        target = str(row["target"])
        source_type = row.get("source_type", "Emoji")
        target_type = row.get("target_type", "Emoji")
        graph.add_node(source, node_type=source_type)
        graph.add_node(
            target,
            node_type=target_type,
            sentiment_categories=row.get("sentiment_categories"),
            sentiment_strength=row.get("sentiment_strength"),
            sentiment_polarities=row.get("sentiment_polarities"),
            sentiment_pos=row.get("sentiment_pos"),
        )
        graph.add_edge(source, target, weight=float(row["weight"]), source_type=source_type, target_type=target_type)
    if len(graph) > max_nodes:
        ranked = sorted(graph.degree(weight="weight"), key=lambda item: item[1], reverse=True)[:max_nodes]
        graph = graph.subgraph([node for node, _ in ranked]).copy()
    if not graph:
        return go.Figure()
    positions = nx.spring_layout(graph, seed=42, weight="weight")
    edge_groups: dict[int, tuple[list[float | None], list[float | None]]] = {}
    max_weight = max((float(data.get("weight", 1)) for _, _, data in graph.edges(data=True)), default=1.0)
    for source, target in graph.edges():
        x0, y0 = positions[source]
        x1, y1 = positions[target]
        weight = float(graph[source][target].get("weight", 1))
        width = max(1, min(5, round(1 + 4 * weight / max_weight)))
        xs, ys = edge_groups.setdefault(width, ([], []))
        xs.extend([x0, x1, None]); ys.extend([y0, y1, None])
    edge_traces = [
        go.Scatter(x=xs, y=ys, mode="lines", line=dict(width=width, color="#C9B9A3"), hoverinfo="skip", showlegend=False)
        for width, (xs, ys) in sorted(edge_groups.items())
    ]
    node_x, node_y, labels, sizes, colors = [], [], [], [], []
    palette = {"Unicode emoji": "#D96B20", "Platform emoji": "#C49A35", "Word": "#6E7E56", "Han character": "#6E7E56", "Lexicon match": "#7A637F", "Topic": "#7A637F", "Emoji": "#D96B20"}
    weighted = dict(graph.degree(weight="weight"))
    hover_labels: list[str] = []
    def present(value: object) -> bool:
        return value is not None and bool(pd.notna(value)) and str(value).strip() not in {"", "nan"}

    for node in graph.nodes():
        x, y = positions[node]
        node_x.append(x); node_y.append(y); labels.append(node)
        sizes.append(12 + min(30, weighted.get(node, 1) ** .35 * 3))
        node_type = graph.nodes[node].get("node_type", "Emoji")
        colors.append(palette.get(node_type, "#756B5F"))
        details = [f"{node}", f"Category {node_type}", f"Weighted degree {weighted.get(node, 0):,.0f}"]
        attributes = graph.nodes[node]
        if present(attributes.get("sentiment_categories")):
            details.append(f"Emotion categories {attributes['sentiment_categories']}")
        if present(attributes.get("sentiment_strength")):
            details.append(f"Highest intensity {attributes['sentiment_strength']:g}")
        if present(attributes.get("sentiment_polarities")):
            details.append(f"Polarity {attributes['sentiment_polarities']}")
        if present(attributes.get("sentiment_pos")):
            details.append(f"Part of speech {attributes['sentiment_pos']}")
        hover_labels.append("<br>".join(details))
    node_trace = go.Scatter(
        x=node_x, y=node_y, mode="markers+text", text=labels, textposition="top center",
        hovertext=hover_labels,
        hoverinfo="text", marker=dict(size=sizes, color=colors, line=dict(width=1, color="#FFFDF9")),
    )
    figure = go.Figure([*edge_traces, node_trace])
    figure.update_layout(
        showlegend=False,
        margin=dict(l=10, r=10, t=10, b=10),
        xaxis=dict(visible=False, fixedrange=False),
        yaxis=dict(visible=False, fixedrange=False),
        height=650,
        plot_bgcolor="#FFFDF9",
        dragmode="pan",
        uirevision="wec-network",
    )
    return figure


mode = st.radio("Network type", ["Emoji–emoji", "Emoji–word", "Emoji–topic"], horizontal=True)
max_nodes = st.slider("Maximum nodes", 10, 100, 50, 5)
min_edge = st.number_input("Minimum edge weight", min_value=1, max_value=10_000, value=1 if corpus.synthetic else 5)

edges = pd.DataFrame()
method = ""
word_network_run = False
result_lexicons: list[str] = []
if mode == "Emoji–emoji":
    c1, c2 = st.columns(2)
    cls = c1.selectbox("Emoji classes", list(class_names), index=2 if corpus.synthetic else 0,
                       format_func=class_names.__getitem__)
    unit_label = c2.selectbox("Counting unit", ["Sentence", "Text"])
    classes = ["unicode", corpus.native_class] if cls == "both" else [cls]
    unit_join = "a.text_id=b.text_id AND a.sentence_index=b.sentence_index" if unit_label == "Sentence" else "a.text_id=b.text_id"
    unit_columns = "text_id, sentence_index" if unit_label == "Sentence" else "text_id"
    edges = query_df(f"""
        WITH occ AS (
          SELECT DISTINCT eo.{unit_columns.replace(', ', ', eo.')}, et.emoji_id, et.raw_form,
                 CASE et.emoji_class WHEN 'unicode' THEN 'Unicode emoji' ELSE 'Platform emoji' END node_type
          FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
          WHERE et.is_formal AND et.emoji_class IN (SELECT UNNEST(?::VARCHAR[]))
        )
        SELECT a.raw_form AS "source", b.raw_form AS "target", count(*) AS weight,
               min(a.node_type) source_type, min(b.node_type) target_type
        FROM occ a JOIN occ b ON {unit_join} AND a.emoji_id<b.emoji_id
        GROUP BY a.raw_form,b.raw_form HAVING count(*)>=?
        ORDER BY weight DESC LIMIT 3000
    """, [classes, min_edge])
    method = f"Each edge counts units containing both forms. A form counts once per unit. The selected unit is {unit_label.lower()}."
elif mode == "Emoji–topic":
    c1, c2 = st.columns(2)
    cls = c1.selectbox("Emoji classes", list(class_names), format_func=class_names.__getitem__)
    topic_scope = c2.selectbox("Topic scope", ["Topics in this text", "Original post topics"])
    classes = ["unicode", corpus.native_class] if cls == "both" else [cls]
    if topic_scope == "Topics in this text":
        topic_join = "tt.text_id=eo.text_id"
    else:
        topic_join = "tt.text_id=(SELECT text_id FROM core.posts p WHERE p.post_key=t.post_key)"
    edges = query_df(f"""
        SELECT et.raw_form AS "source", '#' || tp.topic_text || '#' AS "target",
               count(DISTINCT eo.text_id) weight,
               CASE et.emoji_class WHEN 'unicode' THEN 'Unicode emoji' ELSE 'Platform emoji' END source_type,
               'Topic' target_type
        FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
        JOIN analysis.corpus_texts t USING(text_id)
        JOIN ling.text_topics tt ON {topic_join}
        JOIN ling.topics tp USING(topic_id)
        WHERE et.is_formal AND et.emoji_class IN (SELECT UNNEST(?::VARCHAR[]))
        GROUP BY et.raw_form,tp.topic_text,et.emoji_class HAVING count(DISTINCT eo.text_id)>=?
        ORDER BY weight DESC LIMIT 3000
    """, [classes, min_edge])
    method = f"Each edge counts texts containing the emoji and a matching topic in the selected scope. "
else:
    options = query_df("""
        SELECT et.raw_form, et.emoji_class, count(*) n
        FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
        WHERE et.is_formal GROUP BY et.raw_form,et.emoji_class ORDER BY n DESC
    """)
    if options.empty:
        st.info("No indexed emoji are available for this network.")
        st.stop()
    labels = [f"{row.raw_form} · {class_names[row.emoji_class]}" for row in options.itertuples()]
    version = active_version()
    version_id = str(version["version_id"])
    tokenizer_name = str(version["tokenizer_name"])
    dictionary_text = str(version["dictionary_text"] or "")
    stopwords_text = str(version["stopwords_text"] or "")
    verified_platform = platform_forms()
    lexicon_state = lexicon_availability()
    available_lexicons = [key for key, ready in lexicon_state.items() if ready]
    st.caption(f"Active tokenizer `{version_id}` · {tokenizer_name}")
    with st.form("word_network_form"):
        c1, c2, c3 = st.columns(3)
        selected_label = c1.selectbox("Target emoji", labels)
        left_window = c2.slider("Left window", 1, 20, 5)
        right_window = c3.slider("Right window", 1, 20, 5)
        d1, d2, d3 = st.columns(3)
        mode_label = d1.selectbox("Analysis unit", ["Word", "Character (grapheme)"])
        apply_stopwords = d2.checkbox(
            f"Use stopword list ({len([line for line in stopwords_text.splitlines() if line.strip()])} entries)",
            value=True,
        )
        include_emoji_nodes = d3.checkbox("Include emoji as neighbors", value=False)
        selected_lexicons = st.multiselect(
            "Research lexicons",
            available_lexicons,
            default=available_lexicons,
            format_func=lexicon_label,
            help="Lexicon entries are matched to complete tokens after segmentation.",
        )
        lexicon_filter_mode = st.selectbox(
            "Lexicon filter",
            FILTER_MODES,
            disabled=not selected_lexicons,
        )
        category_filters: dict[str, list[str]] = {}
        if selected_lexicons:
            lexicon_columns = st.columns(len(selected_lexicons))
            for column, lexicon_key in zip(lexicon_columns, selected_lexicons):
                category_filters[lexicon_key] = column.multiselect(
                    f"{lexicon_label(lexicon_key)} categories",
                    lexicon_categories(lexicon_key),
                    format_func=lambda code, key=lexicon_key: lexicon_category_label(key, code),
                    help="Optional. Category selections apply when a lexicon match is required.",
                )
        run = st.form_submit_button("Build network", type="primary", width="stretch")
    method_note(
        f"The window spans {left_window} positions on the left and {right_window} on the right. "
        "Windows stay within sentences. Stopwords, punctuation, and excluded emoji still occupy positions."
    )
    if run:
        word_network_run = True
        selected_row = options.iloc[labels.index(selected_label)]
        if selected_row.emoji_class == corpus.native_class:
            show_platform_forms([selected_row.raw_form], limit=1)
        target, cls = selected_row.raw_form, selected_row.emoji_class
        token_mode = "word" if mode_label.startswith("Word") else "character"
        tokenizer = PositionTokenizer(tokenizer_name, dictionary_text, stopwords_text, verified_platform)
        blocked = tokenizer.stopwords if apply_stopwords else set()
        with st.spinner("Counting co-occurrences in the selected token windows…"):
            occurrences = query_df("""
                SELECT t.text_id,t.content_display,eo.char_start,eo.char_end
                FROM ling.emoji_occurrences eo JOIN ling.emoji_types et USING(emoji_id)
                JOIN analysis.corpus_texts t USING(text_id)
                WHERE et.raw_form=? AND et.emoji_class=?
            """, [target, cls])
            unique_texts = occurrences[["text_id", "content_display"]].drop_duplicates("text_id")
            token_rows = tokenize_rows_cached(
                tokenizer, version_id,
                [(int(row.text_id), str(row.content_display or "")) for row in unique_texts.itertuples(index=False)],
                token_mode, include_topics=False,
                # Keep interactive network construction fast; full persistent
                # caches are generated explicitly from the management page.
                persist=False,
            )
            colloc = collocations_from_token_rows(
                occurrences, token_rows, left_window, right_window,
                None, None, blocked, include_emoji_nodes,
            )
            colloc = collocation_table(colloc)
            colloc = colloc[colloc["Collocate"] != target].nlargest(3000, "Co-occurrences")
            colloc = annotate_lexicons(colloc, "Collocate", selected_lexicons)
            colloc = filter_lexicons(colloc, selected_lexicons, lexicon_filter_mode, category_filters)
            lexicon_matches = matched_by_any(colloc, selected_lexicons)
            edges = pd.DataFrame({
                "source": target,
                "target": colloc["Collocate"],
                "weight": colloc["Co-occurrences"],
                "source_type": "Unicode emoji" if cls == "unicode" else "Platform emoji",
                "target_type": [
                    "Lexicon match" if matched else node_type
                    for matched, node_type in zip(lexicon_matches, colloc["Category"])
                ],
            })
            for annotation_column in all_annotation_columns():
                edges[annotation_column] = (
                    colloc[annotation_column].to_numpy()
                    if annotation_column in colloc.columns else None
                )
            st.session_state.wec_word_network_result = {
                "edges": edges,
                "version_id": version_id,
                "selected_lexicons": list(selected_lexicons),
                "method": (
                    f"The {mode_label.lower()} window spans {left_window} positions on the left and {right_window} on the right. "
                    "Edge weights count repeated co-occurrences in those windows. "
                    "Stopword filtering preserves window distances. "
                    + lexicon_method_note(selected_lexicons, lexicon_filter_mode)
                ),
            }
        result_lexicons = list(selected_lexicons)
        method = st.session_state.wec_word_network_result["method"]
    elif (
        "wec_word_network_result" in st.session_state
        and st.session_state.wec_word_network_result.get("version_id") == version_id
    ):
        saved = st.session_state.wec_word_network_result
        edges = saved["edges"]
        method = saved["method"]
        result_lexicons = list(saved.get("selected_lexicons", []))
        word_network_run = True

if not edges.empty:
    edges = edges[edges["weight"] >= min_edge].copy()

if not edges.empty:
    graph = nx.Graph()
    for row in edges.itertuples():
        graph.add_node(str(row.source), node_type=row.source_type)
        graph.add_node(str(row.target), node_type=row.target_type)
        graph.add_edge(str(row.source), str(row.target), weight=float(row.weight))
    # graph_figure reconstructs edges, so carry node types in its source table.
    st.plotly_chart(
        graph_figure(edges, max_nodes),
        width="stretch",
        config={
            "scrollZoom": True,
            "displayModeBar": True,
            "displaylogo": False,
            "responsive": True,
            "modeBarButtonsToAdd": ["pan2d", "select2d", "lasso2d", "resetScale2d"],
        },
    )
    st.caption("Drag to pan, scroll to zoom, or double-click to reset the view.")
    display_edges = present_lexicons(edges.rename(columns={
        "source": "Source", "target": "Target", "weight": "Weight",
        "source_type": "Source category", "target_type": "Target category",
    }), result_lexicons)
    st.dataframe(display_edges, hide_index=True, width="stretch")
    st.download_button(
        "Download network edges (CSV)",
        display_edges.to_csv(index=False).encode("utf-8-sig"),
        file_name="eca_cooccurrence_edges.csv",
        mime="text/csv",
    )
    method_note(method + " Edges describe co-occurrence under the selected counting rule.")
elif mode != "Emoji–word" or word_network_run:
    st.info("No edges meet the minimum weight for the selected settings.")

