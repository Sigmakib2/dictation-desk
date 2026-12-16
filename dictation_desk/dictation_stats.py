"""Local word counts and frequency summaries for saved transcripts."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from unicodedata import category, normalize


COMMON_WORDS = frozenset("""
    a an the and or but so to of for in on at by from as with that this these
    those it its is am are was were be been being i me my you your he him his
    she her we us our they them their have has had do does did can could will
    would should there then than if not what which who when where how just
    আর ও এবং অথবা কিন্তু যে এই ওই সেই এটা সেটা এর যার যা আমি আমার আমাকে
    তুমি আপনার আপনি তোমার আমরা আমাদের তারা তাদের সে তার তিনি এটা একটি
    এক কি কী না হয় ছিল আছে হলো হই এবং থেকে জন্য সঙ্গে ওর
""".split())


def word_tokens(text):
    """Count letter and digit runs, keeping Unicode marks and internal apostrophes."""
    text = normalize("NFC", text.casefold()).replace("’", "'")
    token = []
    for index, char in enumerate(text):
        kind = category(char)[0]
        if kind in "LN" or (kind == "M" and token):
            token.append(char)
        elif char == "'" and token and index + 1 < len(text) and category(text[index + 1]).startswith("L"):
            token.append(char)
        elif token:
            yield "".join(token)
            token.clear()
    if token:
        yield "".join(token)


@dataclass(frozen=True)
class WordFrequency:
    word: str
    occurrences: int
    recordings: int


@dataclass(frozen=True)
class WordBucket:
    start: date
    end: date
    words: int


@dataclass(frozen=True)
class DictationStats:
    total_words: int
    recording_count: int
    interval: str
    buckets: tuple[WordBucket, ...]
    frequent_words: tuple[WordFrequency, ...]


def chart_period(day, interval):
    if interval == "day":
        return day, day + timedelta(days=1)
    if interval == "week":
        monday = day - timedelta(days=day.weekday())
        return monday, monday + timedelta(days=7)
    if interval == "month":
        first = day.replace(day=1)
        following = (first + timedelta(days=32)).replace(day=1)
        return first, following
    if interval == "quarter":
        first = day.replace(month=((day.month - 1) // 3) * 3 + 1, day=1)
        next_month = first.month + 3
        following = date(first.year + (next_month > 12), (next_month - 1) % 12 + 1, 1)
        return first, following
    return date(day.year, 1, 1), date(day.year + 1, 1, 1)


def summarize(recordings, *, days=7, include_common=False, today=None):
    today = today or date.today()
    start = today - timedelta(days=days - 1) if days else None
    frequency = Counter()
    across_recordings = Counter()
    daily = Counter()
    recording_count = 0
    for recording in recordings:
        if not recording.transcript:
            continue
        day = datetime.fromtimestamp(recording.recorded_at).date()
        if day > today or (start is not None and day < start):
            continue
        tokens = Counter(word_tokens(recording.transcript))
        if not tokens:
            continue
        recording_count += 1
        daily[day] += tokens.total()
        frequency.update(tokens)
        across_recordings.update(tokens.keys())

    oldest = start or min(daily, default=today)
    span = (today - oldest).days + 1
    if span <= 7:
        interval = "day"
    elif span <= 70:
        interval = "week"
    elif span <= 366:
        interval = "month"
    elif span <= 1096:
        interval = "quarter"
    else:
        interval = "year"

    grouped = Counter()
    for day, count in daily.items():
        period_start, _ = chart_period(day, interval)
        grouped[period_start] += count
    buckets = []
    current, following = chart_period(oldest, interval)
    while current <= today:
        buckets.append(WordBucket(max(current, oldest), min(following - timedelta(days=1), today), grouped[current]))
        current, following = chart_period(following, interval)

    ranked = sorted(
        (word for word, count in frequency.items()
         if count >= 2 and (include_common or word not in COMMON_WORDS)),
        key=lambda word: (-frequency[word], -across_recordings[word], word),
    )
    words = tuple(WordFrequency(word, frequency[word], across_recordings[word]) for word in ranked[:12])
    return DictationStats(daily.total(), recording_count, interval, tuple(buckets), words)
