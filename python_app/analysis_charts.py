"""Kriz ve performans grafiklerinde kullanılan sunum yardımcıları."""
from matplotlib.ticker import FuncFormatter, MaxNLocator


def number(value, digits=0):
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def difference(first, second):
    if first == second:
        return "%0,00"
    if not first:
        return "—"
    delta = (second - first) * 100 / first
    if abs(delta) < .005:
        return "+%<0,01" if delta > 0 else "−%<0,01"
    return ("+" if delta > 0 else "−") + "%" + number(abs(delta), 2)


def crisis_chart(figure, labels, first, second, theme):
    figure.clear()
    figure.set_facecolor(theme["chart_fig"])
    text = theme["chart_text"]
    rows = (("Toplam Öncelik Puanı", "kurtarilan_saf_puan"),
            ("İncelenen Kavşak Sayısı", "toplam_taranan_dugum"))
    axes = figure.subplots(2, 1)
    figure.subplots_adjust(left=.065, right=.935, bottom=.105, top=.86, hspace=.98)
    for ax, (title, key) in zip(axes, rows):
        values = [first[key], second[key]]
        ax.set_facecolor(theme["chart_ax"])
        ax.set_ylim(0, max(1, *values) * 1.36)
        ax.set_xlim(-.64, 1.64)
        ax.set_yticks([])
        ax.set_xticks([0, 1], labels)
        ax.tick_params(axis="x", length=0, pad=3, labelsize=9, colors=text)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.spines["bottom"].set_visible(True)
        ax.spines["bottom"].set_color(theme["border"])
        ax.set_title(title, loc="left", color=text, fontsize=10, weight="bold", pad=8)
        ax.set_title(difference(*values), loc="right", color=text, fontsize=10, weight="bold", pad=8)
        bars = ax.bar([0, 1], values, width=.62, color=["#ec927b", "#9674d2"])
        ax.bar_label(bars, labels=[number(x) for x in values], padding=2,
                     fontsize=9, color=text, weight="bold")


def annotate_bars(ax, digits, color, *, rotate=False):
    """Sütun değerlerine boşluk bırakır. Dar gruplarda etiketleri dik yazar."""
    ax.margins(y=.38 if rotate else .20)
    for bars in ax.containers:
        labels = [number(x, digits) for x in bars.datavalues]
        ax.bar_label(bars, labels=labels, fontsize=8, color=color, padding=3,
                     rotation=90 if rotate else 0)
    if ax.get_yscale() == "linear":
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: number(x, 1 if digits else 0)))


def performance_rows(p):
    suite = p["suite"]
    names = {"sort": ("Merge", "Heap"), "search": ("Doğrusal", "İkili"),
             "dispatch": ("Greedy", "Knapsack"), "route": ("Dijkstra", "A*")}
    a, b = names[suite]
    unit = "MiB" if suite == "sort" else "KiB"
    headers = ["Rota" if suite == "route" else "Kayıt", f"{a} (ms)", f"{b} (ms)", "Süre farkı",
               f"{a} ({unit})", f"{b} ({unit})"]
    if suite == "search":
        headers.extend(["Sırala + ara (ms)", "Kopya (KiB)"])
    rows = []
    for i, (x, y) in enumerate(zip(p["series_a"], p["series_b"])):
        label = p["labels"][i] if suite == "route" else number(p["xs"][i])
        row = [label, number(x, 5), number(y, 5), difference(x, y),
               number(p["memory_a"][i], 2), number(p["memory_b"][i], 2)]
        if suite == "search":
            row.extend([number(p["series_full"][i], 5), number(p["copy_kib"][i], 2)])
        rows.append(row)
    return headers, rows
