"""Regenerate the portfolio TV validation chart from its versioned summary.

Run from any directory: python scripts/plot_tv_validation.py
The summary records hashes of the original notebook-20 aggregate outputs.
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator
import numpy as np


ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / "docs/results/tv-validation.json"
    summary = json.loads(source.read_text(encoding="utf-8"))
    models = summary["models"]
    rows = np.arange(len(models))
    colors = ["#777d85", "#777d85", "#777d85", "#777d85", "#802b47"]
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "svg.fonttype": "none",
        "svg.hashsalt": "midnight-theater-tv-validation",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
    })
    figure, axes = plt.subplots(1, 2, figsize=(11, 5.3), sharey=True,
                               gridspec_kw={"width_ratios": [1.2, 1]})
    figure.subplots_adjust(left=.27, right=.96, bottom=.25, top=.72, wspace=.27)
    figure.suptitle("TV recommendations: retrieval and catalog breadth",
                   x=.04, y=.96, ha="left", fontsize=16, fontweight="bold", color="#32252b")
    figure.text(.04, .89,
                f"{summary['users']:,} validation users | {summary['series_candidates']:,} eligible series",
                color="#555b64", fontsize=10)
    for index, (model, color) in enumerate(zip(models, colors)):
        difference = model["recall_difference"] * 100
        low = model["difference_lower_95"] * 100
        high = model["difference_upper_95"] * 100
        axes[0].errorbar(difference, index,
                         xerr=[[max(0., difference - low)], [max(0., high - difference)]],
                         fmt="o", color=color, capsize=4, markersize=6, linewidth=1.7)
        coverage = model["catalog_coverage"] * 100
        axes[1].barh(index, coverage, height=.45, color=color)
        axes[1].text(coverage + .6, index,
                     f"{coverage:.1f}% ({model['distinct_recommended_titles']})",
                     va="center", fontsize=9, color="#32373e")
    axes[0].axvline(0, color="#adb2b7", linewidth=1, linestyle="--", zorder=0)
    axes[0].set_yticks(rows, [model["label"] for model in models])
    axes[0].tick_params(axis="y", length=0, pad=12)
    axes[0].set_xlim(-2.8, 2.8)
    axes[0].xaxis.set_major_locator(MultipleLocator(1))
    axes[0].set_title("Recall change vs. app policy", loc="left", pad=18, fontsize=11)
    axes[0].set_xlabel("Percentage points; paired 95% interval", labelpad=10)
    axes[1].set_xlim(0, 45)
    axes[1].tick_params(axis="y", length=0)
    axes[1].set_title("Catalog recommended at least once", loc="left", pad=18, fontsize=11)
    axes[1].set_xlabel("Coverage (%); distinct title count in parentheses", labelpad=10)
    axes[0].invert_yaxis()
    for axis in axes:
        axis.set_axisbelow(True)
        axis.grid(axis="x", color="#e8eaec", linewidth=.7)
        axis.spines["bottom"].set_color("#b9bec3")
    figure.text(.04, .10,
                "The app control uses series-only profiles. Model selection reused validation; intervals are descriptive.",
                fontsize=9, color="#555b64")
    figure.text(.04, .055,
                "The CF candidate has broader coverage and higher mean recall; its paired interval still includes zero.",
                fontsize=9, color="#555b64")
    output = ROOT / "docs/images/tv-validation.svg"
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output, metadata={"Date": None, "Description": summary["interval_note"]})
    plt.close(figure)
    print(output)


if __name__ == "__main__":
    main()
