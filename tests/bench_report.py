"""Compare two runs of tests/bench_live.py and draw them.

    python tests/bench_report.py before.json after.json    # or a.json,b.json --charts benchmarks --png DIR

The table needs numpy. The charts also need matplotlib, which Kin itself does
not use, so install it in a separate environment."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

COLORS = ("#257de0", "#f47230")     # Before, after
STAGES = ("#257de0", "#f47230", "#00b894", "#f2a600")
INK, SOFT, GRID = "#191919", "#666666", "#e7e7e7"


def load(paths):
    """One run, or several of them joined by commas."""
    runs = [json.loads(Path(path).read_text()) for path in paths.split(",")]
    data = runs[0]
    for more in runs[1:]:
        data["turns"] += more["turns"]
        data["memory"] += more["memory"][1:]
    data["load_seconds"] = float(np.median([run["load_seconds"] for run in runs]))
    for turn in data["turns"]:
        turn["case"] = turn["name"]
    return data


def values(run, key, scale=1, only=None):
    return [t[key] * scale for t in run["turns"] if t[key] is not None and (only is None or t["case"] == only)]


def stage_times(run, stage, language=None):
    return [1000 * (b - a) for t in run["turns"] for s, a, b, lang, _ in t["events"]
            if s == stage and (language is None or (lang == "en") == (language == "en"))]


def busy(run, stages, english=None):
    total = sum(b - a for t in run["turns"] for s, a, b, lang, _ in t["events"]
                if s in stages and (english is None or (lang == "en") == english))
    return 100 * total / sum(t["wall"] for t in run["turns"] if t["events"])


def summary(x):
    return f"{np.median(x):7.0f} {np.percentile(x, 90):7.0f} {np.percentile(x, 95):7.0f}  n={len(x)}" if x else "-"


def table(before, after):
    rows = [
        ("First translated sound, ms from first word", lambda r: values(r, "heard", 1000)),
        ("First piece arrives, ms from first word", lambda r: values(r, "first", 1000)),
        ("Last piece arrives, ms after last word", lambda r: values(r, "lag", 1000)),
        ("Translated speech ends, ms after last word", lambda r: values(r, "done", 1000)),
        ("Recognize English (GPU), ms", lambda r: stage_times(r, "recognize", "en")),
        ("Recognize ml/hi (Neural Engine), ms", lambda r: stage_times(r, "recognize", "ml")),
        ("Translate (GPU), ms", lambda r: stage_times(r, "translate")),
        ("Speak (CPU), ms", lambda r: stage_times(r, "speak")),
        ("Wait for the translator thread, ms", lambda r: stage_times(r, "queue")),
    ]
    print(f"{'':46}{'before: median  p90     p95':34}after: median  p90     p95")
    for name, get in rows:
        print(f"{name:46}{summary(get(before)):34}{summary(get(after))}")
    for name, get in (("Silence at the start of each piece, ms", lambda r: np.median(
                          [1000 * p[3] for t in r["turns"] for p in t["pieces"]])),
                      ("GPU busy, % of turn", lambda r: busy(r, ("translate",)) + busy(r, ("recognize",), True)),
                      ("Neural Engine busy, %", lambda r: busy(r, ("recognize",), False)),
                      ("Speech synthesis busy, %", lambda r: busy(r, ("speak",))),
                      ("Process CPU, % of one core", lambda r: 100 * sum(
                          t["cpu_seconds"] for t in r["turns"] if t["events"]) /
                          sum(t["wall"] for t in r["turns"] if t["events"])),
                      ("Translator attempts per turn", lambda r: len(stage_times(r, "recognize")) /
                          sum(1 for t in r["turns"] if t["events"])),
                      ("Memory footprint after run, MB", lambda r: max(m["footprint_mb"] for m in r["memory"])),
                      ("MLX peak, MB", lambda r: max(m["mlx_peak_mb"] for m in r["memory"])),
                      ("Model load and warm up, s", lambda r: r["load_seconds"])):
        print(f"{name:46}{get(before):<34.0f}{get(after):.0f}")
    print("\nPer case, median ms: first translated sound / translated speech ends after the speaker")
    for case in dict.fromkeys(t["case"] for t in before["turns"]):
        cells = []
        for run in (before, after):
            h, d = values(run, "heard", 1000, case), values(run, "done", 1000, case)
            cells.append((np.median(h), np.median(d), np.percentile(h, 90), np.percentile(d, 90)) if h else None)
        print(f"  {case:10}" + "".join(f"{c[0]:7.0f} /{c[1]:6.0f}  (p90 {c[2]:5.0f} /{c[3]:6.0f})   " if c else "-" for c in cells))


def charts(before, after, folder, png):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 10, "text.color": INK,
                         "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT,
                         "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.titlesize": 11, "axes.titlelocation": "left", "svg.fonttype": "none",
                         "legend.frameon": False})

    def save(figure, name):
        figure.savefig(Path(folder) / f"speed-{name}.svg", bbox_inches="tight")
        if png:
            figure.savefig(Path(png) / f"speed-{name}.png", dpi=130, bbox_inches="tight")
        plt.close(figure)

    cases = list(dict.fromkeys(t["case"] for t in before["turns"]))
    y = np.arange(len(cases))
    figure, axes = plt.subplots(1, 2, figsize=(12, 0.42 * len(cases) + 1.5), sharey=True)
    for axis, key, title in zip(axes, ("heard", "done"), (
            "First translated sound (s after the first word)", "Translation finished (s after the last word)")):
        for i, (run, label) in enumerate(((before, "before"), (after, "after"))):
            data = [values(run, key, 1, c) or [0] for c in cases]
            axis.barh(y + (i - 0.5) * 0.4, [np.median(d) for d in data], 0.36, color=COLORS[i], label=label)
            axis.plot([np.percentile(d, 90) for d in data], y + (i - 0.5) * 0.4, "|", color=INK, ms=7)
        axis.set_title(title)
        axis.xaxis.grid(True, color=GRID)
        axis.set_axisbelow(True)
    axes[0].set_yticks(y, cases)
    axes[0].invert_yaxis()
    figure.legend(*axes[0].get_legend_handles_labels(), loc="upper right", ncols=2)
    figure.suptitle("Median of repeated runs, tick at the 90th percentile", x=0.01, ha="left", color=SOFT)
    save(figure, "before-after")

    figure, axes = plt.subplots(1, 4, figsize=(12, 3))
    for axis, (stage, language, title) in zip(axes, (
            ("recognize", "en", "Recognize English"), ("recognize", "ml", "Recognize ml / hi"),
            ("translate", None, "Translate"), ("speak", None, "Speak"))):
        data = [stage_times(run, stage, language) for run in (before, after)]
        for i, d in enumerate(data):
            axis.bar(i, np.median(d), 0.6, color=COLORS[i])
            axis.plot([i], [np.percentile(d, 90)], "_", color=INK, ms=16)
            axis.text(i, np.median(d) / 2, f"{np.median(d):.0f}", ha="center", color="white", fontweight="bold")
        axis.set_xticks((0, 1), ("before", "after"))
        axis.set_title(title + " (ms)")
        axis.yaxis.grid(True, color=GRID)
        axis.set_axisbelow(True)
    figure.suptitle("Time per stage: median, tick at the 90th percentile", x=0.01, ha="left", color=SOFT)
    figure.tight_layout()
    save(figure, "stages")

    figure, axes = plt.subplots(1, 2, figsize=(12, 3.8))
    for axis, key, title in zip(axes, ("heard", "done"), (
            "First translated sound (s after the first word)", "Translation finished (s after the last word)")):
        for i, (run, label) in enumerate(((before, "before"), (after, "after"))):
            d = np.sort(values(run, key))
            axis.step(d, 100 * np.arange(1, len(d) + 1) / len(d), where="post", color=COLORS[i], lw=2, label=label)
        axis.set_title(title)
        axis.set_ylabel("% of turns")
        axis.grid(True, color=GRID)
        axis.legend(loc="lower right")
    figure.tight_layout()
    save(figure, "distribution")

    shown = [c for c in ("en-exams", "ml-three", "en-three") if c in cases]
    figure, axes = plt.subplots(len(shown), 1, figsize=(12, 2.3 * len(shown)))
    names = ("recognize", "translate", "speak", "queue")
    for axis, case in zip(np.atleast_1d(axes), shown):
        end = 0
        for i, (run, label) in enumerate(((before, "before"), (after, "after"))):
            turns = sorted((t for t in run["turns"] if t["case"] == case and t["heard"] is not None),
                           key=lambda t: t["done"])
            turn = turns[len(turns) // 2]       # The median run
            for stage, a, b, _, _ in turn["events"]:
                if stage != "queue":
                    axis.barh(i + (names.index(stage) - 1) * 0.2, b - a, 0.18, left=a,
                              color=STAGES[names.index(stage)])
            at, length = turn["heard"], turn["length"]
            axis.plot([at], [i], "D", color=INK, ms=6)
            for piece in turn["pieces"]:
                axis.plot([piece[0]] * 2, [i - 0.4, i + 0.4], color=INK, lw=0.8)
            end = max(end, length + turn["done"], turn["pieces"][-1][0])
        axis.axvspan(0, length, color=GRID, alpha=0.5, zorder=0)
        axis.set_yticks((0, 1), ("before", "after"))
        axis.set_ylim(1.5, -0.5)
        axis.set_xlim(0, max(length, max(t["pieces"][-1][0] for r in (before, after)
                                         for t in r["turns"] if t["case"] == case)) + 0.4)
        axis.set_title(f"{case}: the speaker talks during the shaded time")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in STAGES[:3]]
    handles += [plt.Line2D([], [], color=INK, marker="|", ls=""), plt.Line2D([], [], color=INK, marker="D", ls="")]
    figure.legend(handles, ("recognize", "translate", "speak", "piece sent", "first sound heard"),
                  loc="lower center", ncols=5, bbox_to_anchor=(0.5, -0.04))
    figure.supxlabel("seconds from the first word", color=SOFT, fontsize=10)
    figure.tight_layout()
    save(figure, "waterfall")

    figure, axis = plt.subplots(figsize=(8, 3))
    for i, (run, label) in enumerate(((before, "before"), (after, "after"))):
        d = [m["footprint_mb"] / 1024 for m in run["memory"]]
        axis.plot(range(len(d)), d, color=COLORS[i], lw=2, marker="o", ms=8, label=label)
    axis.set_ylim(0)
    axis.set_xlabel("after loading, then after each pass over every case, run by run")
    axis.set_title("Process memory footprint (GB)")
    axis.yaxis.grid(True, color=GRID)
    axis.legend(loc="lower right")
    save(figure, "memory")

    # Where the wait after the last word goes, from the stages of each turn.
    figure, axis = plt.subplots(figsize=(10, 2.8))
    parts = ("noticing the pause", "recognize", "translate", "speak", "waiting and other")
    for i, run in enumerate((before, after)):
        collected = defaultdict(list)
        for t in run["turns"]:
            if not t["events"] or t["done"] is None:
                continue
            spoke, sent = t["length"], t["pieces"][-1][0]
            later = [e for e in t["events"] if e[1] >= spoke and e[0] != "queue" and e[1] < sent]
            if not later:
                continue
            first = min(e[1] for e in later)
            used = {s: sum(e[2] - e[1] for e in later if e[0] == s) for s in ("recognize", "translate", "speak")}
            collected[parts[0]].append(first - spoke)
            for s, v in used.items():
                collected[s].append(v)
            collected[parts[4]].append(max(0, sent - first - sum(used.values())))
        left = 0
        for j, part in enumerate(parts):
            width = 1000 * np.mean(collected[part])
            axis.barh(i, width - 3, 0.6, left=left, color=("#6a4ce2", *STAGES[:3], "#9c9c9c")[j],     # A stage keeps its colour
                      label=part if not i else None)
            if width > 25:
                axis.text(left + width / 2, i, f"{width:.0f}", ha="center", va="center", color="white", fontweight="bold")
            left += width
    axis.set_yticks((0, 1), ("before", "after"))
    axis.invert_yaxis()
    axis.set_title("Mean ms from the last word to the last piece sent (turns that still had work to do)")
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncols=5)
    save(figure, "after-speech")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--charts", help="Folder for SVG charts")
    parser.add_argument("--png", help="Folder for PNG copies")
    args = parser.parse_args()
    before, after = load(args.before), load(args.after)
    table(before, after)
    if args.charts:
        charts(before, after, args.charts, args.png)
