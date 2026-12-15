"""GTK dashboard for local dictation statistics."""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango

from dictation_stats import summarize


CSS = b"""
.dictation-dashboard .metric {
    border: 1px solid alpha(@theme_fg_color, 0.16);
    border-radius: 10px;
    padding: 12px 15px;
}
.dictation-dashboard .metric-value { font-size: 25px; font-weight: bold; }
.dictation-dashboard .section-title { font-size: 16px; font-weight: bold; }
.dictation-dashboard progressbar.vertical trough {
    min-width: 14px;
    border: none;
    border-radius: 4px;
    background-color: alpha(@theme_fg_color, 0.10);
}
.dictation-dashboard progressbar.vertical progress {
    min-width: 14px;
    border: none;
    border-radius: 4px;
    background-image: none;
    background-color: @theme_selected_bg_color;
}
"""


def text_label(text="", *, align=0, style=None):
    label = Gtk.Label(label=text, xalign=align)
    if style:
        label.get_style_context().add_class(style)
    return label


def metric(title):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    box.get_style_context().add_class("metric")
    value = text_label(style="metric-value")
    box.pack_start(text_label(title, style="dim-label"), False, False, 0)
    box.pack_start(value, False, False, 0)
    return box, value


class Dashboard(Gtk.ScrolledWindow):
    def __init__(self):
        super().__init__()
        self.recordings = ()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=20)
        content.get_style_context().add_class("dictation-dashboard")
        self.add(content)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        header.pack_start(text_label("Dictation activity", style="section-title"), True, True, 0)
        self.range_picker = Gtk.ComboBoxText()
        for value, title in (("7", "Last 7 days"), ("30", "Last 30 days"), ("0", "All time")):
            self.range_picker.append(value, title)
        self.range_picker.set_active_id("7")
        header.pack_end(self.range_picker, False, False, 0)
        content.pack_start(header, False, False, 0)

        metrics = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, homogeneous=True)
        for title, field in (
            ("Words dictated", "total"), ("Transcribed recordings", "count"), ("Avg. words per recording", "average"),
        ):
            box, value = metric(title)
            setattr(self, field, value)
            metrics.pack_start(box, True, True, 0)
        content.pack_start(metrics, False, False, 0)

        breakdown = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24, homogeneous=True)
        content.pack_start(breakdown, False, False, 0)
        chart_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        words_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        breakdown.pack_start(chart_section, True, True, 0)
        breakdown.pack_start(words_section, True, True, 0)

        self.chart_title = text_label(style="section-title")
        chart_section.pack_start(self.chart_title, False, False, 0)
        self.chart = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
        chart_section.pack_start(self.chart, False, False, 0)

        words_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        words_header.pack_start(text_label("Most-used words", style="section-title"), True, True, 0)
        self.include_common = Gtk.CheckButton(label="Include common words")
        words_header.pack_end(self.include_common, False, False, 0)
        words_section.pack_start(words_header, False, False, 0)

        self.word_rows = Gtk.ListStore(str, int, int)
        self.word_table = Gtk.TreeView(model=self.word_rows, enable_search=False)
        for index, heading in enumerate(("Word", "Uses", "Recordings")):
            renderer = Gtk.CellRendererText(xalign=0 if index == 0 else 1, ypad=5)
            column = Gtk.TreeViewColumn(heading, renderer, text=index)
            if index == 0:
                renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
                column.set_expand(True)
            else:
                column.set_alignment(1)
                column.set_min_width(75)
            self.word_table.append_column(column)
        self.word_table.get_selection().set_mode(Gtk.SelectionMode.NONE)
        self.word_scroll = Gtk.ScrolledWindow()
        self.word_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.word_scroll.set_min_content_height(215)
        self.word_scroll.set_no_show_all(True)
        self.word_scroll.add(self.word_table)
        self.word_table.show()
        words_section.pack_start(self.word_scroll, False, False, 0)
        self.empty_words = text_label(style="dim-label")
        self.empty_words.set_no_show_all(True)
        words_section.pack_start(self.empty_words, False, False, 0)
        content.pack_start(text_label("Counts come from your saved transcripts.", style="dim-label"), False, False, 0)

        self.range_picker.connect("changed", self.refresh)
        self.include_common.connect("toggled", self.refresh)
        self.refresh()

    def set_recordings(self, recordings):
        self.recordings = recordings
        self.refresh()

    def refresh(self, *_args):
        stats = summarize(
            self.recordings, days=int(self.range_picker.get_active_id()),
            include_common=self.include_common.get_active(),
        )
        self.total.set_text(f"{stats.total_words:,}")
        self.count.set_text(f"{stats.recording_count:,}")
        average = f"{stats.total_words / stats.recording_count:,.1f}" if stats.recording_count else "—"
        self.average.set_text(average)
        self.chart_title.set_text(f"Words by {stats.interval}")
        self.update_chart(stats)
        self.word_rows.clear()
        for entry in stats.frequent_words:
            self.word_rows.append((entry.word, entry.occurrences, entry.recordings))
        self.word_scroll.set_visible(bool(stats.frequent_words))
        self.empty_words.set_text("No repeated words in this period.")
        self.empty_words.set_visible(not stats.frequent_words)

    def update_chart(self, stats):
        for child in self.chart.get_children():
            self.chart.remove(child)
        if not stats.total_words:
            empty = text_label("No transcript words in this period.", style="dim-label")
            self.chart.pack_start(empty, True, True, 0)
            empty.show()
            return

        peak = max(bucket.words for bucket in stats.buckets)
        for index, bucket in enumerate(stats.buckets):
            group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            self.chart.pack_start(group, True, True, 0)
            label = text_label(f"{bucket.words:,}", align=0.5, style="dim-label")
            label.set_ellipsize(Pango.EllipsizeMode.END)
            group.pack_start(label, False, False, 0)
            bar = Gtk.ProgressBar(orientation=Gtk.Orientation.VERTICAL, inverted=True)
            bar.set_halign(Gtk.Align.CENTER)
            bar.set_size_request(14, 142)
            bar.set_fraction(bucket.words / peak)
            bar.get_accessible().set_name(f"{bucket.words:,} words")
            group.pack_start(bar, False, False, 0)
            date_format = {"month": "%b", "quarter": "%b %y", "year": "%Y"}.get(stats.interval, "%b %-d")
            tick = bucket.start.strftime(date_format) if len(stats.buckets) <= 8 or index % 2 == 0 else ""
            date_label = text_label(tick, align=0.5)
            date_label.set_ellipsize(Pango.EllipsizeMode.END)
            group.pack_start(date_label, False, False, 0)
            dates = bucket.start.strftime("%b %-d, %Y")
            if bucket.start != bucket.end:
                dates += f" – {bucket.end.strftime('%b %-d, %Y')}"
            group.set_tooltip_text(f"{dates} · {bucket.words:,} words")
        self.chart.show_all()
