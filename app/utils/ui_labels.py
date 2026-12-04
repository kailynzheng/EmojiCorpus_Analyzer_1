"""English names for display. Underlying corpus values stay unchanged."""

from pandas import DataFrame

TEXT_ROLES = {
    "post": "Original post",
    "comment": "First-level comment",
    "reply": "Nested reply",
}
SENTENCE_POSITIONS = {
    "initial": "Sentence-initial",
    "medial": "Sentence-medial",
    "final": "Sentence-final",
    "standalone": "Standalone",
}
PUNCTUATION_POSITIONS = {
    "before": "Before punctuation",
    "after": "After punctuation",
    "between": "Between punctuation marks",
    "none": "No adjacent punctuation",
}
SEQUENCE_PATTERNS = {
    "single": "Single emoji",
    "same_repeat": "Same-form repeat",
    "mixed_sequence": "Mixed sequence",
    "cycle_repeat": "Repeated cycle",
}
COLLOCATION_COLUMNS = {
    "搭配项": "Collocate",
    "类型": "Category",
    "内部类型": "Token type",
    "共现次数": "Co-occurrences",
    "左侧次数": "Left count",
    "右侧次数": "Right count",
    "语料频数": "Corpus frequency",
    "MI": "MI",
    "LogDice": "LogDice",
    "t-score": "t-score",
}
COLLOCATION_CATEGORIES = {
    "词语": "Word",
    "汉字": "Han character",
    "Unicode Emoji": "Unicode emoji",
}
UNSPECIFIED_DOMAIN = "未提供"
SOURCE_DOMAINS = {
    "互联网": "Internet",
    "休闲": "Leisure",
    "体育": "Sports",
    "作品衍生": "Adaptations and spin-offs",
    "健康医疗": "Health and medicine",
    "其它": "Other",
    "军事": "Military",
    "剧集": "TV series",
    "动漫": "Animation and comics",
    "国内时政": "Domestic politics",
    "国际时政": "International politics",
    "幽默": "Humor",
    "情感": "Relationships and emotions",
    "教育": "Education",
    "数码": "Consumer technology",
    "旅游": "Travel",
    "时尚": "Fashion",
    UNSPECIFIED_DOMAIN: "Unspecified",
    "正能量": "Uplifting content",
    "母婴育儿": "Parenting and childcare",
    "民生新闻": "Daily life news",
    "汽车": "Automotive",
    "海外新闻": "Overseas news",
    "游戏": "Video games",
    "演出": "Live performances",
    "电影": "Film",
    "电竞": "Esports",
    "科学科普": "Science communication",
    "突发/灾害": "Breaking events and disasters",
    "综艺": "Variety shows",
    "网红": "Online influencers",
    "美妆": "Beauty",
    "美食": "Food",
    "舆论监督": "Public scrutiny",
    "艺人": "Entertainers",
    "议题讨论": "Issue discussions",
    "读书作家": "Books and authors",
    "财经": "Business and finance",
    "辟谣/通报": "Fact checks and official notices",
    "运动健身": "Exercise and fitness",
    "音乐": "Music",
}


def domain_label(name: str) -> str:
    return SOURCE_DOMAINS.get(name, name)


def collection_label(name: str) -> str:
    return "Unspecified" if name == UNSPECIFIED_DOMAIN else name


def collocation_table(frame: DataFrame) -> DataFrame:
    if frame.empty:
        return frame.rename(columns=COLLOCATION_COLUMNS).reindex(columns=list(COLLOCATION_COLUMNS.values()))
    return frame.rename(columns=COLLOCATION_COLUMNS).assign(
        Category=lambda renamed: renamed["Category"].replace(COLLOCATION_CATEGORIES)
    )
