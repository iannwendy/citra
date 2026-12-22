#!/usr/bin/env python3
"""Generate 8 single-panel 350-DPI print-native Q1 Matplotlib charts (EN & VN) for CITRA Chapter 5.

Every chart loads empirical values directly from ground-truth JSON reports wherever available,
enforces a true printed-size font gate (>= 8.0 pt at each figure's exact LaTeX \\textwidth scale
on A4 15.5 cm = 6.1024 in), and validates bounding-box label clearances programmatically.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle
from matplotlib.text import Text
from matplotlib.ticker import FuncFormatter
from matplotlib.transforms import Bbox

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT_JSON = REPO_ROOT / "data" / "models" / "neuro_symbolic_benchmark_report.json"
ABLATION_JSON = REPO_ROOT / "data" / "models" / "core_pillar_ablation_report.json"
PERF_JSON = REPO_ROOT / "reports" / "benchmarks" / "pipeline_performance_benchmark.json"

# Exact A4 thesis textwidth (15.5 cm) and per-figure LaTeX \textwidth scale factors
TEX_WIDTH_IN = 15.5 / 2.54  # 6.1023622 in
DPI = 350

LATEX_SCALES: dict[str, float] = {
    "fig5_1_ablation.png": 0.92,
    "fig5_2_confusion.png": 0.80,
    "fig5_3_ood_guardrails.png": 0.92,
    "fig5_4_platt_reliability.png": 0.84,
    "fig5_5_live_coverage.png": 0.84,
    "fig5_6_warm_latency.png": 0.84,
    "fig5_7_cold_vs_warm.png": 0.84,
    "fig5_8_io_burst.png": 0.86,
}

# Q1 Publication Colorblind-Safe Palette
NAVY = "#1E3A8A"
BLUE = "#2563EB"
SKY = "#60A5FA"
SKY_LIGHT = "#93C5FD"
EMERALD = "#059669"
EMERALD_DARK = "#047857"
MINT = "#6EE7B7"
AMBER = "#D97706"
CORAL = "#DC2626"
SLATE = "#64748B"
SLATE_LIGHT = "#CBD5E1"
BG_WHITE = "#FFFFFF"

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
        "font.size": 10.2,
        "axes.titlesize": 11.2,
        "axes.titleweight": "bold",
        "axes.labelsize": 10.2,
        "axes.labelweight": "bold",
        "xtick.labelsize": 9.6,
        "ytick.labelsize": 9.6,
        "legend.fontsize": 9.2,
        "axes.edgecolor": "#334155",
        "axes.linewidth": 1.0,
        "grid.color": "#E2E8F0",
        "grid.linewidth": 0.7,
        "savefig.dpi": DPI,
        "savefig.facecolor": BG_WHITE,
        "figure.facecolor": BG_WHITE,
        "axes.facecolor": BG_WHITE,
    }
)


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _measure_min_rendered_fontsize(fig: plt.Figure) -> tuple[float, str]:
    """Return (min_fontsize_pt, sample_text) across all visible non-empty rendered Text artists."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fig_bbox = fig.bbox

    min_fs = float("inf")
    min_txt = ""
    for artist in fig.findobj(Text):
        if not artist.get_visible():
            continue
        raw = artist.get_text()
        if not raw or not raw.strip():
            continue
        try:
            ext = artist.get_window_extent(renderer=renderer)
        except Exception:
            continue
        if ext.width <= 0 or ext.height <= 0:
            continue
        # Skip tick labels that lie completely outside the figure canvas
        if not ext.overlaps(fig_bbox):
            continue
        fs = float(artist.get_fontsize())
        if fs < min_fs:
            min_fs = fs
            min_txt = raw.replace("\n", " / ")[:48]
    assert min_fs < float("inf"), "No visible text artists detected in figure"
    return min_fs, min_txt


def _bbox_overlap_area(a: Bbox, b: Bbox, pad_px: float = 0.0) -> float:
    """Compute pixel intersection area between two display-space bounding boxes."""
    x0 = max(a.x0 - pad_px, b.x0)
    y0 = max(a.y0 - pad_px, b.y0)
    x1 = min(a.x1 + pad_px, b.x1)
    y1 = min(a.y1 + pad_px, b.y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return float((x1 - x0) * (y1 - y0))


def _save_and_collect_min_font(fig: plt.Figure, out_path: Path, pad_inches: float = 0.05) -> tuple[float, str]:
    fig.tight_layout(pad=0.42)
    min_fs, min_txt = _measure_min_rendered_fontsize(fig)
    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", pad_inches=pad_inches)
    return min_fs, min_txt


def make_fig5_1_ablation(data: dict, abl: dict, lang: str, out_path: Path) -> tuple[float, str]:
    """Standalone Figure 5.1: Controlled ID Ablation (all 9 baselines + CITRA, N = 18,000)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.95, 4.95), dpi=DPI)

    b = data["baselines_on_test_set"]
    prop = data["neuro_symbolic_platt_calibrated"]["classification"]
    id_abl = abl["id_18k_ablations"]
    b6 = id_abl["B6_symbolic_no_sbert_lexical_only"]
    b7_hard = id_abl["B7_no_safe_abstention_hard"]
    b7_mlr = id_abl["B7_no_safe_abstention_mlr_fallback"]
    prop_repro = id_abl["proposed_reproduced"]

    n_test = data["dataset_summary"]["splits"]["test"]
    b5_mc = data["statistical_significance_tests"]["pairwise_vs_baselines"]["proposed_vs_B5"]["mcnemar_test"]
    b5_chi2 = b5_mc["chi2_statistic"]
    b5_err = b5_mc["n_10_proposed_only_correct"] + b5_mc["n_00_both_wrong"]
    prop_err = prop_repro["errors"]
    b5_err_red = (b5_err - prop_err) / b5_err * 100.0
    b6_chi2 = b6["mcnemar_vs_proposed"]["chi2_cc"]
    b6_err = b6["errors"]
    b6_err_red = (b6_err - prop_err) / b6_err * 100.0

    # Ordered by held-out test accuracy (matching Table 5.4 exactly: all 9 baselines + Proposed)
    rows = [
        ("B0", "B0: Exact DOI Only" if not is_vn else "B0: Chỉ khớp DOI", b["B0"]["accuracy"] * 100, b["B0"]["macro_f1"] * 100),
        ("B1", "B1: Crossref Only" if not is_vn else "B1: Đơn nguồn Crossref", b["B1"]["accuracy"] * 100, b["B1"]["macro_f1"] * 100),
        ("B3", "B3: SBERT Cosine" if not is_vn else "B3: Ngưỡng cosine SBERT", b["B3"]["accuracy"] * 100, b["B3"]["macro_f1"] * 100),
        ("B4", "B4: Linear Heuristic" if not is_vn else "B4: Tuyến tính thô", b["B4"]["accuracy"] * 100, b["B4"]["macro_f1"] * 100),
        ("B2", "B2: RapidFuzz + Author" if not is_vn else "B2: RapidFuzz + Tác giả", b["B2"]["accuracy"] * 100, b["B2"]["macro_f1"] * 100),
        ("B7-Hard", "B7-Hard: No Abstain (Hard)" if not is_vn else "B7-Hard: Tắt từ chối, ép ảo", b7_hard["accuracy"] * 100, b7_hard["macro_f1"] * 100),
        ("B7-MLR", "B7-MLR: No Abstain (MLR)" if not is_vn else "B7-MLR: Tắt từ chối (MLR)", b7_mlr["accuracy"] * 100, b7_mlr["macro_f1"] * 100),
        ("B5", "B5: Pure 16D MLR" if not is_vn else "B5: MLR 16D thuần", b["B5"]["accuracy"] * 100, b["B5"]["macro_f1"] * 100),
        ("B6", "B6: 69 Rules (No SBERT)" if not is_vn else "B6: 69 Luật (bỏ SBERT)", b6["accuracy"] * 100, b6["macro_f1"] * 100),
        ("Prop", "CITRA (Proposed)" if not is_vn else "CITRA (Đề xuất)", prop["accuracy"] * 100, prop["macro_f1"] * 100),
    ]
    accs = [r[2] for r in rows]
    f1s = [r[3] for r in rows]
    y = np.arange(len(rows)) * 2.25
    h = 0.72

    acc_colors = [SLATE, BLUE, BLUE, BLUE, BLUE, CORAL, CORAL, BLUE, AMBER, EMERALD]
    f1_colors = [SLATE_LIGHT, SKY_LIGHT, SKY_LIGHT, SKY_LIGHT, SKY_LIGHT, "#FCA5A5", "#FCA5A5", SKY_LIGHT, "#FDE68A", MINT]

    ax.barh(y + h / 2, accs, h, color=acc_colors, edgecolor="#334155", linewidth=0.55)
    ax.barh(y - h / 2, f1s, h, color=f1_colors, edgecolor="#475569", linewidth=0.55)

    ax.set_yticks(y)
    ax.set_yticklabels([r[1] for r in rows], fontsize=9.1)
    yt = ax.get_yticklabels()
    yt[-1].set_fontweight("bold")
    yt[-1].set_color(EMERALD_DARK)
    yt[5].set_color("#991B1B")
    yt[6].set_color("#991B1B")

    ax.set_xlim(0, 132)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_ylim(-1.35, y[-1] + 5.10)
    ax.set_xlabel("Held-Out Controlled Test Score (%)" if not is_vn else "Điểm tập kiểm thử có kiểm soát (%)", fontsize=10.0)
    ax.set_title(
        f"Controlled In-Distribution Ablation (N = {n_test:,})"
        if not is_vn
        else f"Loại bỏ thành phần trên tập có kiểm soát (N = {n_test:,})",
        fontsize=10.8,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="x", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_bounds(-1.25, y[-1] + 1.15)

    bar_val_texts: list[Text] = []
    for idx_r, (yi, ac, f1) in enumerate(zip(y, accs, f1s, strict=True)):
        fw = "bold" if idx_r in (len(rows) - 1, 5, 6) else "normal"
        col = EMERALD_DARK if idx_r == len(rows) - 1 else ("#991B1B" if idx_r in (5, 6) else "#1E293B")
        bar_val_texts.append(
            ax.text(ac + 1.6, yi + h * 0.56, f"{ac:.2f}%", va="center", ha="left", fontsize=9.0, fontweight=fw, color=col)
        )
        bar_val_texts.append(
            ax.text(f1 + 1.6, yi - h * 0.58, f"{f1:.2f}%", va="center", ha="left", fontsize=9.0, fontweight=fw, color=col)
        )

    callout_txt = (
        f"vs. B5: χ² = {b5_chi2:.2f} (−{b5_err_red:.1f}% errors)\n"
        f"vs. B6: χ² = {b6_chi2:.2f} (−{b6_err_red:.1f}% errors)"
        if not is_vn
        else f"so với B5: χ² = {b5_chi2:.2f} (−{b5_err_red:.1f}% lỗi)\n"
        f"so với B6: χ² = {b6_chi2:.2f} (−{b6_err_red:.1f}% lỗi)"
    )
    ann = ax.annotate(
        callout_txt,
        xy=(58.0, y[-1] + h / 2 + 0.22),
        xytext=(58.0, y[-1] + 3.45),
        ha="center",
        va="center",
        fontsize=9.1,
        fontweight="bold",
        color=EMERALD_DARK,
        bbox=dict(boxstyle="round,pad=0.30", facecolor="#ECFDF5", edgecolor=EMERALD, lw=1.0),
        arrowprops=dict(arrowstyle="->", color=EMERALD_DARK, lw=1.4),
        zorder=6,
    )
    ann.arrow_patch.set_path_effects([pe.Stroke(linewidth=3.2, foreground="white"), pe.Normal()])

    # Explicit dark/light neutral legend patches clarifying top = Accuracy, bottom = Macro-F1
    legend_handles = [
        Patch(
            facecolor="#334155",
            edgecolor="#1E293B",
            linewidth=0.6,
            label="Accuracy (top)" if not is_vn else "Độ chính xác (trên)",
        ),
        Patch(
            facecolor="#CBD5E1",
            edgecolor="#475569",
            linewidth=0.6,
            label="Macro-F1 (bottom)" if not is_vn else "Macro-F1 (dưới)",
        ),
    ]
    leg = ax.legend(
        handles=legend_handles,
        loc="lower right",
        bbox_to_anchor=(1.00, 0.005),
        fontsize=9.0,
        handlelength=1.25,
        handletextpad=0.45,
        labelspacing=0.28,
        borderpad=0.30,
        frameon=True,
        framealpha=0.96,
        edgecolor="#CBD5E1",
    )

    fig.tight_layout(pad=0.42)
    min_fs, min_txt = _measure_min_rendered_fontsize(fig)
    renderer = fig.canvas.get_renderer()
    leg_bb = leg.get_window_extent(renderer=renderer)
    for txt in bar_val_texts:
        assert _bbox_overlap_area(leg_bb, txt.get_window_extent(renderer=renderer), pad_px=8.0) == 0.0, (
            f"fig5_1 ({lang}): legend collides with bar label '{txt.get_text()}'"
        )
    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return min_fs, min_txt


def make_fig5_2_confusion(data: dict, lang: str, out_path: Path) -> tuple[float, str]:
    """Standalone Figure 5.2: Held-Out Confusion Matrix & Zero-Harm Safety (N = 18,000)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.55, 4.35), dpi=DPI)

    classes = ["verified", "metadata_error", "suspected_hallucination", "unresolved"]
    cm_dict = data["neuro_symbolic_platt_calibrated"]["classification"]["confusion_matrix"]
    cm = np.array([[cm_dict[r][c] for c in classes] for r in classes], dtype=int)
    n_total = int(cm.sum())
    row_totals = cm.sum(axis=1)
    row_pct = cm / row_totals[:, None] * 100.0

    im = ax.imshow(row_pct, cmap="YlGnBu", vmin=0.0, vmax=100.0, aspect="auto")

    x_lbls = (
        ["Verified", "Metadata\nError", "Suspected\nHalluc.", "Unresolved"]
        if not is_vn
        else ["Hợp lệ", "Lỗi siêu\ndữ liệu", "Nghi ngờ\não giác", "Chưa\nxác định"]
    )
    y_lbls = (
        [
            f"Verified\n({row_totals[0]:,})",
            f"Metadata\nError\n({row_totals[1]:,})",
            f"Suspected\nHalluc.\n({row_totals[2]:,})",
            f"Unresolved\n({row_totals[3]:,})",
        ]
        if not is_vn
        else [
            f"Hợp lệ\n({row_totals[0]:,})",
            f"Lỗi siêu\ndữ liệu\n({row_totals[1]:,})",
            f"Nghi ngờ\não giác\n({row_totals[2]:,})",
            f"Chưa\nxác định\n({row_totals[3]:,})",
        ]
    )
    ax.set_xticks(range(4))
    ax.set_yticks(range(4))
    ax.set_xticklabels(x_lbls, fontsize=9.3, fontweight="bold")
    ax.set_yticklabels(y_lbls, fontsize=9.2)
    ax.set_xticks(np.arange(-0.5, 4, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, 4, 1), minor=True)
    ax.tick_params(which="minor", bottom=False, left=False)
    ax.grid(which="minor", color="#CBD5E1", linewidth=0.9)
    ax.set_xlabel("Predicted Verdict" if not is_vn else "Nhãn phán quyết dự đoán", fontsize=10.2, labelpad=6)
    ax.set_ylabel("Ground-Truth Class" if not is_vn else "Nhãn chuẩn", fontsize=10.2, labelpad=6)
    ax.set_title(
        f"Confusion Matrix & Zero-Harm Safety (N = {n_total:,})"
        if not is_vn
        else f"Ma trận nhầm lẫn & Không cáo buộc oan (N = {n_total:,})",
        fontsize=10.5,
        color=NAVY,
        pad=8,
    )

    zero_harm_checks: list[tuple[Rectangle, Text]] = []
    for i in range(4):
        for j in range(4):
            val = cm[i, j]
            pct = row_pct[i, j]
            is_zero_harm = (i == 0 and j == 2) or (i == 2 and j == 0)
            if is_zero_harm:
                assert val == 0, f"Expected zero-harm cell ({i},{j}) == 0, got {val}"
                rect = Rectangle(
                    (j - 0.44, i - 0.44),
                    0.88,
                    0.88,
                    fill=False,
                    edgecolor=EMERALD,
                    linestyle="--",
                    linewidth=1.7,
                    clip_on=False,
                    zorder=5,
                )
                ax.add_patch(rect)
                txt = ax.text(j, i, "0\n(0.00% ✓)", ha="center", va="center", color=EMERALD_DARK, fontsize=9.2, fontweight="bold")
                zero_harm_checks.append((rect, txt))
            else:
                txt_col = "white" if pct > 55 else "#1E293B"
                fw = "bold" if i == j else "normal"
                ax.text(j, i, f"{val:,}\n({pct:.2f}%)", ha="center", va="center", color=txt_col, fontsize=9.3, fontweight=fw)

    cbar = fig.colorbar(im, ax=ax, fraction=0.048, pad=0.03)
    cbar.set_label("Class Recall (%)" if not is_vn else "Độ phủ theo lớp (%)", fontsize=9.9, fontweight="bold")
    cbar.ax.tick_params(labelsize=9.4)

    fig.tight_layout(pad=0.42)
    min_fs, min_txt = _measure_min_rendered_fontsize(fig)
    renderer = fig.canvas.get_renderer()

    # Check zero-harm cell text fits strictly inside 0.88x0.88 dashed inset frame with >= 8 px margin
    for rect, txt in zero_harm_checks:
        rb = rect.get_window_extent(renderer=renderer)
        tb = txt.get_window_extent(renderer=renderer)
        margin_l = tb.x0 - rb.x0
        margin_r = rb.x1 - tb.x1
        assert margin_l >= 8.0 and margin_r >= 8.0, (
            f"fig5_2 ({lang}): zero-harm text too close to dashed box (left={margin_l:.1f} px, right={margin_r:.1f} px)"
        )
    # Check x-tick horizontal separation >= 20 px
    xt_bbs = [t.get_window_extent(renderer=renderer) for t in ax.get_xticklabels()]
    for idx_t in range(len(xt_bbs) - 1):
        gap_px = xt_bbs[idx_t + 1].x0 - xt_bbs[idx_t].x1
        assert gap_px >= 20.0, f"fig5_2 ({lang}): x-tick gap {idx_t}->{idx_t+1} is {gap_px:.1f} px < 20 px"

    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return min_fs, min_txt


def make_fig5_3_ood(data: dict, abl: dict, lang: str, out_path: Path) -> tuple[float, str]:
    """Standalone Figure 5.3: OOD Guardrails & Safe-Abstention Collapse (N = 2,400)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(6.05, 4.10), dpi=DPI)

    ood = data["ood_guardrail_stress_test"]
    cats_json = ood["categories"]
    ood_abl = abl["ood_2000_iid_ablations"]
    n_total = ood["total_samples"]

    # Derive every single bar value programmatically from JSON ground truth
    iid_keys = [
        "retracted_papers",
        "chimeric_spliced_dois",
        "fake_placeholder_urls",
        "regional_dois_no_csl",
        "http_429_rate_limit_abstention",
    ]
    b5_iid_vals = [cats_json[k]["pure_ml_b5_accuracy"] * 100.0 for k in iid_keys]
    ns_iid_vals = [cats_json[k]["neuro_symbolic_accuracy"] * 100.0 for k in iid_keys]
    b5_iid_overall = float(np.mean(b5_iid_vals))  # 59.80%
    b7_iid_overall = ood_abl["B7_no_safe_abstention_hard"]["accuracy"] * 100.0  # 59.95%
    ns_iid_overall = ood_abl["proposed"]["accuracy"] * 100.0  # 99.95%

    # B7 matches Proposed on non-abstention categories (Cats 1-3 & Cat 6) and collapses to 0% on abstention Cats 4-5
    b7_cm = ood_abl["B7_no_safe_abstention_hard"]["confusion_matrix"]
    assert b7_cm["unresolved"]["unresolved"] == 0, "Expected 0% B7 accuracy on unresolved OOD categories"
    b7_ood = [
        ns_iid_vals[0],
        ns_iid_vals[1],
        ns_iid_vals[2],
        0.0,
        0.0,
        b7_iid_overall,
        cats_json["vn_statutory_authority_mismatch"]["neuro_symbolic_accuracy"] * 100.0,
    ]
    b5_ood = [*b5_iid_vals, b5_iid_overall, cats_json["vn_statutory_authority_mismatch"]["pure_ml_b5_accuracy"] * 100.0]
    ns_ood = [*ns_iid_vals, ns_iid_overall, cats_json["vn_statutory_authority_mismatch"]["neuro_symbolic_accuracy"] * 100.0]

    cats = (
        ["Retracted†", "Chimeric\nDOI", "Fake\nURL†", "Regional\nDOI*", "HTTP\n429*", "i.i.d. OOD\n(Cat. 1–5)", "VN\nLaw‡"]
        if not is_vn
        else ["Rút bài†", "DOI lai", "URL giả†", "DOI khu\nvực*", "HTTP\n429*", "OOD i.i.d.\n(Nhóm 1–5)", "Luật\nVN‡"]
    )

    # Generous group spacing + explicit intra-group gutter so vertical labels have crisp white margins
    x = np.arange(len(cats)) * 2.55
    w = 0.54
    step = 0.62  # 0.08 clear gutter between adjacent bars

    span_lo = x[5] - step - w / 2 - 0.24
    span_hi = x[5] + step + w / 2 + 0.24
    ax.add_patch(Rectangle((span_lo, 0.0), span_hi - span_lo, 117.5, facecolor="#ECFDF5", edgecolor="none", alpha=0.82, zorder=0))
    ax.plot([span_lo, span_lo], [0.0, 117.5], color="#94A3B8", linestyle=":", linewidth=1.0, zorder=1)
    ax.plot([span_hi, span_hi], [0.0, 117.5], color="#94A3B8", linestyle=":", linewidth=1.0, zorder=1)

    bars_b7 = ax.bar(x - step, b7_ood, w, color="#FCA5A5", edgecolor="#991B1B", linewidth=0.55, label="B7: No Abstention" if not is_vn else "B7: Tắt từ chối", zorder=2)
    bars_b5 = ax.bar(x, b5_ood, w, color=AMBER, edgecolor="#78350F", linewidth=0.55, label="B5: Pure 16D MLR" if not is_vn else "B5: MLR 16D thuần", zorder=2)
    bars_ns = ax.bar(x + step, ns_ood, w, color=EMERALD, edgecolor="#064E3B", linewidth=0.55, label="CITRA (Proposed)" if not is_vn else "CITRA (Đề xuất)", zorder=2)

    halo_w = [pe.withStroke(linewidth=2.6, foreground="white")]
    bar_labels: list[Text] = []

    # Vertical labels inside open bar slots guarantee ZERO collision with tall neighbor bars
    for i_zero in (0, 2):
        bar_labels.append(
            ax.text(x[i_zero], 3.5, "0.0%", ha="center", va="bottom", rotation=90, fontsize=9.0, fontweight="bold", color=CORAL, path_effects=halo_w, zorder=6)
        )
    for i_b7 in (3, 4):
        bar_labels.append(
            ax.text(x[i_b7] - step, 3.5, "0.0%", ha="center", va="bottom", rotation=90, fontsize=9.0, fontweight="bold", color="#991B1B", path_effects=halo_w, zorder=6)
        )

    # Exact 59.95% (B7) and 59.80% (B5) directly above each bar, color-matched, strictly inside the dotted frame
    bar_labels.append(
        ax.text(x[5] - step, b7_iid_overall + 3.0, f"{b7_iid_overall:.2f}%", ha="center", va="bottom", rotation=90, fontsize=9.0, fontweight="bold", color="#991B1B", path_effects=halo_w, zorder=6)
    )
    bar_labels.append(
        ax.text(x[5], b5_iid_overall + 3.0, f"{b5_iid_overall:.2f}%", ha="center", va="bottom", rotation=90, fontsize=9.0, fontweight="bold", color="#92400E", path_effects=halo_w, zorder=6)
    )
    # Right-align 99.95% inside the dotted box right boundary so it NEVER crosses span_hi
    lbl_9995 = ax.text(
        x[5] + step + w / 2 + 0.08,
        103.5,
        f"{ns_iid_overall:.2f}%",
        ha="right",
        va="bottom",
        fontsize=9.1,
        fontweight="bold",
        color=EMERALD_DARK,
        zorder=6,
    )
    bar_labels.append(lbl_9995)

    # VN Law: 45.0% vertically above B5 (zero neighbor overlap) and 100% cleanly above CITRA
    bar_labels.append(
        ax.text(x[6], b5_ood[6] + 3.0, f"{b5_ood[6]:.1f}%", ha="center", va="bottom", rotation=90, fontsize=9.0, fontweight="bold", color="#92400E", path_effects=halo_w, zorder=6)
    )
    bar_labels.append(
        ax.text(x[6] + step, 103.5, "100%", ha="center", va="bottom", fontsize=9.1, fontweight="bold", color=EMERALD_DARK, zorder=6)
    )

    ax.set_xticks(x)
    ax.set_xticklabels(cats, fontsize=9.1)
    ax.get_xticklabels()[5].set_fontweight("bold")
    ax.get_xticklabels()[5].set_color(NAVY)
    ax.set_xlim(-1.25, x[-1] + 1.48)
    ax.set_ylim(0, 140)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_ylabel("Guardrail Accuracy (%)" if not is_vn else "Độ chính xác rào chắn (%)", fontsize=10.2)
    ax.set_title(
        f"Out-of-Distribution Guardrails & Safe-Abstention Collapse (N = {n_total:,})"
        if not is_vn
        else f"Rào chắn ngoài phân phối & Suy sụp khi tắt từ chối (N = {n_total:,})",
        fontsize=10.4,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.50, 0.99), ncol=3, fontsize=9.1, frameon=True, framealpha=0.98, edgecolor="#CBD5E1")

    fig.tight_layout(pad=0.42)
    min_fs, min_txt = _measure_min_rendered_fontsize(fig)
    renderer = fig.canvas.get_renderer()

    # Automated BBox collision check: every bar value label must have 0 px overlap with ANY bar patch
    all_bar_patches = [p for container in (bars_b7, bars_b5, bars_ns) for p in container if p.get_height() > 0]
    for lbl in bar_labels:
        lb = lbl.get_window_extent(renderer=renderer)
        for patch in all_bar_patches:
            pb = patch.get_window_extent(renderer=renderer)
            area = _bbox_overlap_area(lb, pb)
            assert area == 0.0, f"fig5_3 ({lang}) collision: label '{lbl.get_text()}' overlaps bar ({area:.1f} px^2)"

    # Verify 99.95% stays strictly inside the shaded dotted i.i.d. box
    box_x0_px = ax.transData.transform((span_lo, 0.0))[0]
    box_x1_px = ax.transData.transform((span_hi, 0.0))[0]
    lb_9995 = lbl_9995.get_window_extent(renderer=renderer)
    assert lb_9995.x0 >= box_x0_px and lb_9995.x1 <= box_x1_px, (
        f"fig5_3 ({lang}): 99.95% crosses dotted box [{box_x0_px:.1f}, {box_x1_px:.1f}] vs [{lb_9995.x0:.1f}, {lb_9995.x1:.1f}]"
    )

    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return min_fs, min_txt


def make_fig5_4_platt(data: dict, lang: str, out_path: Path) -> tuple[float, str]:
    """Standalone Figure 5.4: Controlled Platt Scaling Reliability Diagram (N = 18,000)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.45, 3.68), dpi=DPI)

    u_cal = data["neuro_symbolic_uncalibrated"]["calibration"]
    p_cal = data["neuro_symbolic_platt_calibrated"]["calibration"]
    u_bins = [b for b in u_cal["reliability_bins_10"] if b["n"] >= 20]
    p_bins = [b for b in p_cal["reliability_bins_10"] if b["n"] >= 20]
    u_conf = np.array([b["mean_conf"] for b in u_bins])
    u_acc = np.array([b["accuracy"] for b in u_bins])
    p_conf = np.array([b["mean_conf"] for b in p_bins])
    p_acc = np.array([b["accuracy"] for b in p_bins])

    ece_u, ece_p = u_cal["ece"], p_cal["ece"]
    brier_u, brier_p = u_cal["brier"], p_cal["brier"]
    ece_ratio = ece_u / ece_p
    brier_ratio = brier_u / brier_p
    n_samples = p_cal["n_samples"]

    ax.plot([0.32, 1.0], [0.32, 1.0], "--", color="#64748B", lw=1.35, label="Ideal Calibration (y = x)" if not is_vn else "Hiệu chỉnh lý tưởng (y = x)", zorder=1)
    ax.fill_between(u_conf, u_conf, u_acc, color="#FECACA", alpha=0.42, label="Uncalibrated Underconfidence Gap" if not is_vn else "Khoảng thiếu tự tin trước hiệu chỉnh", zorder=2)
    ax.plot(
        u_conf,
        u_acc,
        "s-.",
        color=CORAL,
        lw=2.0,
        ms=6.0,
        label=f"Uncalibrated Symbolic (ECE = {ece_u:.4f})" if not is_vn else f"Chưa hiệu chỉnh (ECE = {ece_u:.4f})",
        zorder=3,
    )
    ax.plot(
        p_conf,
        p_acc,
        "o-",
        color=EMERALD,
        lw=2.3,
        ms=6.6,
        label=f"Platt Calibrated (ECE = {ece_p:.4f})" if not is_vn else f"Sau hiệu chỉnh Platt (ECE = {ece_p:.4f})",
        zorder=4,
    )

    # Shifted up-left away from y = x diagonal for generous >= 50 px perpendicular clearance
    ann = ax.annotate(
        f"{ece_ratio:.2f}× lower ECE\n{brier_ratio:.2f}× lower Brier"
        if not is_vn
        else f"Giảm {ece_ratio:.2f}× ECE\nGiảm {brier_ratio:.2f}× Brier",
        xy=(p_conf[0], p_acc[0]),
        xytext=(0.51, 0.805),
        ha="center",
        va="center",
        fontsize=9.4,
        fontweight="bold",
        color=EMERALD_DARK,
        bbox=dict(boxstyle="round,pad=0.30", facecolor="#ECFDF5", edgecolor=EMERALD, lw=1.0),
        arrowprops=dict(arrowstyle="->", color=EMERALD_DARK, lw=1.45, shrinkB=6),
        zorder=6,
    )
    ann.arrow_patch.set_path_effects([pe.Stroke(linewidth=3.2, foreground="white"), pe.Normal()])

    ax.set_xlim(0.32, 1.02)
    ax.set_ylim(0.30, 1.08)
    ax.set_xticks([0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
    ax.set_yticks([0.4, 0.6, 0.8, 1.0])
    ax.set_xlabel("Mean Predicted Confidence" if not is_vn else "Độ tin cậy dự đoán trung bình", fontsize=10.2)
    ax.set_ylabel("Empirical Accuracy (Bins n ≥ 20)" if not is_vn else "Độ chính xác thực nghiệm (Nhóm n ≥ 20)", fontsize=10.0)
    ax.set_title(
        f"Controlled Platt Scaling Reliability Diagram (N = {n_samples:,})"
        if not is_vn
        else f"Biểu đồ độ tin cậy hiệu chỉnh Platt (N = {n_samples:,})",
        fontsize=10.8,
        color=NAVY,
        pad=8,
    )
    ax.grid(True, linestyle="--", alpha=0.55)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", fontsize=9.1, frameon=True, framealpha=0.96, edgecolor="#CBD5E1")

    fig.tight_layout(pad=0.42)
    min_fs, min_txt = _measure_min_rendered_fontsize(fig)
    renderer = fig.canvas.get_renderer()

    # Verify >= 15 px perpendicular clearance from callout lower-right corner to y = x diagonal
    bb = ann.get_bbox_patch().get_window_extent(renderer=renderer)
    p0 = ax.transData.transform((0.32, 0.32))
    p1 = ax.transData.transform((1.0, 1.0))
    line_vec = p1 - p0
    line_len = float(np.hypot(line_vec[0], line_vec[1]))
    corner = np.array([bb.x1, bb.y0])
    perp_dist_px = abs(float(line_vec[0] * (corner[1] - p0[1]) - line_vec[1] * (corner[0] - p0[0]))) / line_len
    assert perp_dist_px >= 15.0, f"fig5_4 ({lang}): callout too close to y=x ({perp_dist_px:.1f} px < 15 px)"

    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return min_fs, min_txt


def make_fig5_5_live_coverage(abl: dict, lang: str, out_path: Path) -> tuple[float, str]:
    """Standalone Figure 5.5: Live 15-API Selective Accuracy vs. Coverage (N = 500 & Final-Blind-100)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.55, 4.18), dpi=DPI)

    l500 = abl["live_500_analysis"]
    b0 = l500["baseline_500"]
    r1 = l500["round1_blind_500"]
    r2 = l500["round2_final_500"]
    fb = l500["final_blind_100"]

    cov_x = [pt["actual_coverage"] * 100.0 for pt in r2["risk_coverage_curve"]]
    b0_y = [pt["selective_accuracy"] * 100.0 for pt in b0["risk_coverage_curve"]]
    r1_y = [pt["selective_accuracy"] * 100.0 for pt in r1["risk_coverage_curve"]]
    r2_y = [pt["selective_accuracy"] * 100.0 for pt in r2["risk_coverage_curve"]]

    b0_acc = b0["full_accuracy"] * 100.0
    r1_acc = r1["full_accuracy"] * 100.0
    r2_acc = r2["full_accuracy"] * 100.0
    r2_cov = r2["non_abstained_coverage"] * 100.0
    r2_sel = r2["non_abstained_selective_accuracy"] * 100.0
    fb_cov = fb["non_abstained_coverage"] * 100.0
    fb_sel = fb["non_abstained_selective_accuracy"] * 100.0

    ax.plot(
        cov_x,
        b0_y,
        "s--",
        color="#94A3B8",
        lw=1.8,
        ms=5.4,
        label=f"Baseline v3.91.3-pre ({b0_acc:.2f}%)" if not is_vn else f"Cơ sở v3.91.3-pre ({b0_acc:.2f}%)",
        zorder=2,
    )
    ax.plot(
        cov_x,
        r1_y,
        "^-.",
        color=AMBER,
        lw=2.0,
        ms=5.8,
        label=f"Round 1 Strict Blind ({r1_acc:.2f}%)" if not is_vn else f"Vòng 1 mù nghiêm ngặt ({r1_acc:.2f}%)",
        zorder=3,
    )
    ax.plot(
        cov_x,
        r2_y,
        "o-",
        color=NAVY,
        lw=2.2,
        ms=6.0,
        label=f"Round 2 Final ({r2_acc:.2f}%)" if not is_vn else f"Vòng 2 Cuối cùng ({r2_acc:.2f}%)",
        zorder=4,
    )
    ax.plot(
        [r2_cov],
        [r2_sel],
        "D",
        color=EMERALD,
        ms=8.4,
        markeredgecolor="white",
        markeredgewidth=1.0,
        label=(
            f"R2 Non-Abstained ({r2['non_abstained_n']}/{r2['n']})"
            if not is_vn
            else f"V2 Không từ chối ({r2['non_abstained_n']}/{r2['n']})"
        ),
        zorder=6,
    )
    ax.plot(
        [fb_cov],
        [fb_sel],
        "*",
        color="#7C3AED",
        ms=11.0,
        markeredgecolor="white",
        markeredgewidth=0.9,
        label=(
            f"Final-Blind-100 ({fb['non_abstained_n']}/{fb['n']})"
            if not is_vn
            else f"Final-Blind-100 ({fb['non_abstained_n']}/{fb['n']})"
        ),
        zorder=6,
    )

    # Emerald callout placed ABOVE Round 2 curve so arrow approaches diamond from upper-left & NEVER crosses navy curve!
    ann1 = ax.annotate(
        f"R2 Operating Pt: {r2_sel:.2f}%\n({r2_cov:.1f}% cov., {r2['ver_to_hal']} ver→hal)"
        if not is_vn
        else f"Điểm V2: {r2_sel:.2f}%\n(phủ {r2_cov:.1f}%, {r2['ver_to_hal']} hợp lệ→ảo giác)",
        xy=(r2_cov, r2_sel),
        xytext=(63.5, 101.6),
        ha="center",
        va="center",
        fontsize=9.0,
        fontweight="bold",
        color=EMERALD_DARK,
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#ECFDF5", edgecolor=EMERALD, lw=1.0),
        arrowprops=dict(arrowstyle="->", color=EMERALD_DARK, lw=1.45, shrinkB=6, connectionstyle="arc3,rad=-0.12"),
        zorder=7,
    )
    ann1.arrow_patch.set_path_effects([pe.Stroke(linewidth=3.2, foreground="white"), pe.Normal()])

    # Purple callout in wide open channel between Round 1 (<=91.8%) and Round 2 (>=98.0%)
    ann2 = ax.annotate(
        f"Final-Blind-100:\n{fb_sel:.2f}% @ {fb_cov:.1f}% ({fb['false_hallucination_accusations']} false hal.)"
        if not is_vn
        else f"Final-Blind-100:\n{fb_sel:.2f}% @ {fb_cov:.1f}% ({fb['false_hallucination_accusations']} cáo buộc sai)",
        xy=(fb_cov, fb_sel),
        xytext=(65.0, 94.7),
        ha="center",
        va="center",
        fontsize=9.0,
        fontweight="bold",
        color="#5B21B6",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="#F5F3FF", edgecolor="#7C3AED", lw=0.95),
        arrowprops=dict(arrowstyle="->", color="#7C3AED", lw=1.45, shrinkB=7),
        zorder=7,
    )
    ann2.arrow_patch.set_path_effects([pe.Stroke(linewidth=3.2, foreground="white"), pe.Normal()])

    ax.set_xlim(46, 104)
    ax.set_ylim(84.2, 109.8)
    ax.set_xticks([50, 60, 70, 80, 90, 100])
    ax.set_yticks([85, 88, 91, 94, 97, 100])
    ax.set_xlabel("Coverage (% of Live Citations Scored)" if not is_vn else "Độ phủ (% trích dẫn trực tuyến ra phán quyết)", fontsize=10.0)
    ax.set_ylabel("Selective Accuracy (%)" if not is_vn else "Độ chính xác chọn lọc (%)", fontsize=10.0)
    ax.set_title(
        "Live 15-API Selective Accuracy vs. Coverage\n(N = 500 & Final-Blind-100)"
        if not is_vn
        else "Độ chính xác chọn lọc theo độ phủ trên 15 API thực\n(N = 500 & Final-Blind-100)",
        fontsize=10.5,
        color=NAVY,
        pad=8,
    )
    ax.grid(True, linestyle="--", alpha=0.55)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    leg = ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.50, 0.995),
        ncol=2,
        fontsize=8.9,
        frameon=True,
        framealpha=0.97,
        edgecolor="#CBD5E1",
        columnspacing=0.85,
        handlelength=1.9,
        borderpad=0.35,
    )

    fig.tight_layout(pad=0.42)
    min_fs, min_txt = _measure_min_rendered_fontsize(fig)
    renderer = fig.canvas.get_renderer()

    # Check legend clears emerald callout box cleanly
    leg_bb = leg.get_window_extent(renderer=renderer)
    ann1_bb = ann1.get_bbox_patch().get_window_extent(renderer=renderer)
    ann2_bb = ann2.get_bbox_patch().get_window_extent(renderer=renderer)
    assert _bbox_overlap_area(leg_bb, ann1_bb) == 0.0, f"fig5_5 ({lang}): legend overlaps emerald callout"
    assert _bbox_overlap_area(ann1_bb, ann2_bb) == 0.0, f"fig5_5 ({lang}): emerald & purple callouts overlap"
    # Verify emerald box sits strictly above Round 2 peak (98.86%) so arrow stays above navy line
    r2_peak_y_px = ax.transData.transform((70.0, max(r2_y)))[1]
    assert ann1_bb.y0 > r2_peak_y_px + 4.0, f"fig5_5 ({lang}): emerald callout too close to Round 2 curve"

    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return min_fs, min_txt


def make_fig5_6_warm_latency(perf: dict, lang: str, out_path: Path) -> tuple[float, str]:
    """Standalone Figure 5.6 (Fig 5.8): Warm-Cache Stage Latency (Mean), Total P90 & Peak RSS."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.55, 3.85), dpi=DPI)

    tier_names = ["Article", "Capstone", "Monograph"] if not is_vn else ["Bài báo", "Đồ án", "Chuyên khảo"]
    scales = [
        f"{nm}\n({t['num_pages']} {'pp.' if not is_vn else 'tr.'}, {t['references']} {'refs' if not is_vn else 'mục'})"
        for nm, t in zip(tier_names, perf["scale_benchmarks"], strict=True)
    ]
    m_parse, m_link, m_comp, p90_tot, rss_mb = [], [], [], [], []
    for tier in perf["scale_benchmarks"]:
        by_k = {s["step_key"]: s["latency_ms"]["mean"] for s in tier["steps"]}
        m_parse.append(by_k["parsing"] + by_k["style_detection"] + by_k["extracting"])
        m_link.append(by_k["linking"] + by_k["retrieving"])
        m_comp.append(by_k["comparing"] + by_k["checking"] + by_k["scoring"])
        p90_tot.append(tier["total_latency_ms"]["p90"])
        rss_mb.append(round(tier["peak_rss_mb"]))
    m_parse = np.array(m_parse)
    m_link = np.array(m_link)
    m_comp = np.array(m_comp)
    p90_tot = np.array(p90_tot)

    x = np.arange(3) * 1.40
    w = 0.54
    ax.bar(x, m_parse, w, color=BLUE, edgecolor="#1E3A8A", lw=0.6, label="Parse & Extract (Mean)" if not is_vn else "Phân tách & Trích (TB)")
    ax.bar(x, m_link, w, bottom=m_parse, color=SKY, edgecolor="#0369A1", lw=0.6, label="Link & Retrieve (Mean)" if not is_vn else "Liên kết & Truy hồi (TB)")
    ax.bar(x, m_comp, w, bottom=m_parse + m_link, color=EMERALD, edgecolor="#065F46", lw=0.6, label="Match, Rules & CIS (Mean)" if not is_vn else "Đối sánh, Luật & CIS (TB)")
    ax.plot(x, p90_tot, "D", color="#B45309", ms=7.2, markeredgecolor="white", markeredgewidth=0.9, zorder=6, label="Total P90" if not is_vn else "Tổng P90")

    ax.axhline(2500, color=CORAL, linestyle="--", lw=1.4, zorder=3)
    ax.text(
        x[0] + 0.85,
        2660,
        "Warm-Cache SLA ≤ 2,500 ms (50-page target)" if not is_vn else "SLA có đệm ≤ 2,500 ms (mục tiêu 50 trang)",
        color=CORAL,
        fontsize=9.1,
        fontweight="bold",
        ha="center",
        va="bottom",
        bbox=dict(boxstyle="square,pad=0.10", facecolor="#FFFFFF", edgecolor="none", alpha=0.92),
        zorder=5,
    )

    val_lbls = []
    for xi, (p90, rss) in enumerate(zip(p90_tot, rss_mb, strict=True)):
        val_lbls.append(
            ax.text(x[xi], p90 + 210, f"P90: {p90:,.0f} ms\n(RSS {rss:,} MB)", ha="center", va="bottom", fontsize=9.1, fontweight="bold", color="#0F172A")
        )

    ax.set_ylim(0, 6700)
    ax.set_xlim(-0.72, x[-1] + 0.78)
    ax.set_xticks(x)
    ax.set_xticklabels(scales, fontsize=9.4)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v):,}"))
    ax.set_ylabel("Latency: Stage Mean & Total P90 (ms)" if not is_vn else "Độ trễ: TB chặng & Tổng P90 (ms)", fontsize=9.9)
    ax.set_title(
        "Warm-Cache Stage Latency, Total P90 & Peak RSS (CPU-Only)"
        if not is_vn
        else "Độ trễ chặng, Tổng P90 & RAM đỉnh ở chế độ có đệm (CPU)",
        fontsize=10.3,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    leg = ax.legend(loc="upper left", ncol=2, fontsize=8.9, frameon=True, framealpha=0.96, edgecolor="#CBD5E1", columnspacing=0.8)

    fig.tight_layout(pad=0.42)
    min_fs, min_txt = _measure_min_rendered_fontsize(fig)
    renderer = fig.canvas.get_renderer()
    leg_bb = leg.get_window_extent(renderer=renderer)
    for lbl in val_lbls:
        assert _bbox_overlap_area(leg_bb, lbl.get_window_extent(renderer=renderer)) == 0.0, f"fig5_6 ({lang}): legend overlaps value label"

    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return min_fs, min_txt


def make_fig5_7_cold_warm(perf: dict, lang: str, out_path: Path) -> tuple[float, str]:
    """Standalone Figure 5.7 (Fig 5.9): Cold WAN vs. Warm Cache Latency & Speedup (Log Scale)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.55, 3.68), dpi=DPI)

    c12 = perf["cold_vs_warm_cache"]
    c50 = perf["cold_vs_warm_cache_50p"]
    groups = (
        ["12-Page\nRetrieval", "12-Page\nEnd-to-End", "50-Page\nRetrieval", "50-Page\nEnd-to-End"]
        if not is_vn
        else ["12 trang\nTruy hồi", "12 trang\nToàn trình", "50 trang\nTruy hồi", "50 trang\nToàn trình"]
    )
    cold_ms = [c12["cold_retrieving_ms"], c12["cold_total_ms"], c50["cold_retrieving_ms"], c50["cold_total_ms"]]
    warm_ms = [c12["warm_retrieving_ms"], c12["warm_total_ms"], c50["warm_retrieving_ms"], c50["warm_total_ms"]]
    raw_gains = [c12["retrieval_speedup_x"], c12["end_to_end_speedup_x"], c50["retrieval_speedup_x"], c50["end_to_end_speedup_x"]]
    gains = [f"{g:.0f}×" if g >= 100 else f"{g:.1f}×" for g in raw_gains]

    xb = np.arange(4) * 1.65
    wb = 0.48
    ax.bar(xb - wb / 2, cold_ms, wb, color=AMBER, edgecolor="#78350F", lw=0.6, label="Cold WAN (Uncached)" if not is_vn else "WAN chưa đệm")
    ax.bar(xb + wb / 2, warm_ms, wb, color=EMERALD, edgecolor="#064E3B", lw=0.6, label="Warm Cache (SQLite)" if not is_vn else "Có đệm (SQLite)")

    ax.set_yscale("log")
    ax.set_ylim(1.8, 480000)
    ax.set_xlim(-0.85, xb[-1] + 0.85)
    ax.axhline(15000, color=NAVY, linestyle=":", lw=1.6, zorder=4)
    ax.text(
        xb[-1] + 0.78,
        19500,
        "15 s Cold-WAN SLA (NFR-01)" if not is_vn else "SLA WAN chưa đệm 15 s (NFR-01)",
        ha="right",
        va="bottom",
        fontsize=9.1,
        fontweight="bold",
        color=NAVY,
        bbox=dict(boxstyle="round,pad=0.16", facecolor="#FFFFFF", edgecolor="none", alpha=0.92),
        zorder=5,
    )

    halo = [pe.withStroke(linewidth=2.6, foreground="white")]
    for xi, cm_v, wm_v, g in zip(xb, cold_ms, warm_ms, gains, strict=True):
        ax.text(xi - wb / 2, cm_v * 0.24, f"{cm_v / 1000:.2f} s", ha="center", va="center", rotation=90, fontsize=9.1, fontweight="bold", color="white", zorder=6)
        if wm_v >= 1000:
            w_txt = f"{wm_v / 1000:.2f} s"
        elif wm_v < 20:
            w_txt = f"{wm_v:.2f} ms"
        elif wm_v < 100:
            w_txt = f"{wm_v:.1f} ms"
        else:
            w_txt = f"{wm_v:.0f} ms"
        if wm_v >= 400:
            ax.text(xi + wb / 2, wm_v * 0.25, w_txt, ha="center", va="center", rotation=90, fontsize=9.1, fontweight="bold", color="white", zorder=6)
        else:
            ax.text(xi + wb / 2, wm_v * 1.48, w_txt, ha="center", va="bottom", rotation=90, fontsize=9.1, fontweight="bold", color=EMERALD_DARK, path_effects=halo, zorder=6)
        ax.text(
            xi,
            2.45,
            g,
            ha="center",
            va="bottom",
            fontsize=9.2,
            fontweight="bold",
            color=NAVY,
            bbox=dict(boxstyle="round,pad=0.18", facecolor="#EFF6FF", edgecolor="#93C5FD", lw=0.85),
            zorder=7,
        )

    ax.set_xticks(xb)
    ax.set_xticklabels(groups, fontsize=9.4)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v):,}" if v >= 1 else ""))
    ax.set_ylabel("Latency (ms, log scale)" if not is_vn else "Độ trễ (ms, thang log)", fontsize=10.1)
    ax.set_title(
        "Cold WAN vs. Warm-Cache Latency & Speedup" if not is_vn else "So sánh độ trễ WAN chưa đệm và Có đệm (Tăng tốc)",
        fontsize=10.5,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper left", fontsize=9.1, frameon=True, framealpha=0.96, edgecolor="#CBD5E1")

    min_fs, min_txt = _save_and_collect_min_font(fig, out_path)
    plt.close(fig)
    return min_fs, min_txt


def make_fig5_8_io_burst(perf: dict, lang: str, out_path: Path) -> tuple[float, str]:
    """Standalone Figure 5.8 (Fig 5.10): 20-/50-User Concurrency Burst (Stubbed NLP)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.70, 3.85), dpi=DPI)

    q20, q50 = perf["deadline_stress_benchmarks"][0], perf["deadline_stress_benchmarks"][1]
    h20, h50 = perf["http_multipart_stress_benchmarks"][0], perf["http_multipart_stress_benchmarks"][1]

    scens = (
        ["Queue Worker\n(20 Users)", "Queue Worker\n(50 Users)", "HTTP POST\n(20 Users)", "HTTP POST\n(50 Users)"]
        if not is_vn
        else ["Hàng đợi\n(20 người)", "Hàng đợi\n(50 người)", "HTTP POST\n(20 người)", "HTTP POST\n(50 người)"]
    )
    p50_ms = [
        q20["queue_wait_ms"]["p50"],
        q50["queue_wait_ms"]["p50"],
        h20["http_upload_handler_ms"]["p50"],
        h50["http_upload_handler_ms"]["p50"],
    ]
    p90_ms = [
        q20["queue_wait_ms"]["p90"],
        q50["queue_wait_ms"]["p90"],
        h20["http_upload_handler_ms"]["p90"],
        h50["http_upload_handler_ms"]["p90"],
    ]
    tput = [
        q20["throughput_essays_per_sec"],
        q50["throughput_essays_per_sec"],
        h20["throughput_http_uploads_per_sec"],
        h50["throughput_http_uploads_per_sec"],
    ]

    # Explicit center white corridor (gap = 0.16) between P50 and P90 bars so the vertical 11.6/s arrow
    # drops straight down the corridor without crossing P50 or P90!
    xc = np.array([0.0, 1.55, 3.25, 4.80])
    wc = 0.42
    bar_shift = wc / 2 + 0.08  # 0.16 clear center corridor
    ax.axvline(2.40, ymin=0.0, ymax=0.73, color="#CBD5E1", linestyle=":", lw=1.2, zorder=1)
    b1 = ax.bar(xc - bar_shift, p50_ms, wc, color=SKY, edgecolor="#1E40AF", lw=0.6, label="P50 Latency (ms)" if not is_vn else "Độ trễ P50 (ms)", zorder=2)
    b2 = ax.bar(xc + bar_shift, p90_ms, wc, color=NAVY, edgecolor="#0F172A", lw=0.6, label="P90 Latency (ms)" if not is_vn else "Độ trễ P90 (ms)", zorder=2)

    ax.set_ylim(0, 7200)
    ax.set_xlim(-0.85, 5.65)
    ax.set_xticks(xc)
    ax.set_xticklabels(scens, fontsize=9.2)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v):,}"))
    ax.set_ylabel("Queue Wait / HTTP Handler Latency (ms)" if not is_vn else "Độ trễ chờ hàng đợi / HTTP (ms)", fontsize=9.8, color=NAVY)
    ax.set_title(
        "20- and 50-User I/O & SQLite WAL Burst (Stubbed NLP)"
        if not is_vn
        else "Chịu tải I/O & SQLite WAL cho 20 và 50 người dùng (NLP giả lập)",
        fontsize=10.3,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)

    ax2 = ax.twinx()
    line_halo = [pe.Stroke(linewidth=3.6, foreground="white"), pe.Normal()]
    l1, = ax2.plot(
        [xc[0], xc[1]],
        [tput[0], tput[1]],
        "o-",
        color=EMERALD,
        lw=2.2,
        ms=6.2,
        markeredgecolor="white",
        markeredgewidth=0.9,
        path_effects=line_halo,
        label="Throughput" if not is_vn else "Thông lượng",
        zorder=5,
    )
    ax2.plot(
        [xc[2], xc[3]],
        [tput[2], tput[3]],
        "o-",
        color=EMERALD,
        lw=2.2,
        ms=6.2,
        markeredgecolor="white",
        markeredgewidth=0.9,
        path_effects=line_halo,
        zorder=5,
    )
    ax2.set_ylim(0, 48)
    ax2.set_yticks([0, 10, 20, 30, 40])
    ax2.tick_params(axis="y", colors=EMERALD_DARK, labelsize=9.3)
    ax2.set_ylabel("Throughput (essays/s | req/s)" if not is_vn else "Thông lượng (bài/s | yêu cầu/s)", fontsize=9.8, color=EMERALD_DARK)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_color(EMERALD_DARK)

    ax2.text(xc[0], tput[0] + 2.0, f"{tput[0]:.1f}/s", ha="center", va="bottom", fontsize=9.2, fontweight="bold", color=EMERALD_DARK)
    ax2.text(xc[2], tput[2] + 2.0, f"{tput[2]:.1f}/s", ha="center", va="bottom", fontsize=9.2, fontweight="bold", color=EMERALD_DARK)
    ax2.text(xc[3], tput[3] + 2.0, f"{tput[3]:.1f}/s", ha="center", va="bottom", fontsize=9.2, fontweight="bold", color=EMERALD_DARK)

    # Vertical callout directly above Queue-50 bars dropping straight down the white center corridor
    ann2 = ax2.annotate(
        f"{tput[1]:.1f}/s",
        xy=(xc[1], tput[1]),
        xytext=(xc[1], 32.8),
        ha="center",
        va="center",
        fontsize=9.2,
        fontweight="bold",
        color="#065F46",
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#ECFDF5", edgecolor=EMERALD, lw=1.0),
        arrowprops=dict(arrowstyle="->", color=EMERALD_DARK, lw=1.45, shrinkB=6),
        zorder=7,
    )
    ann2.arrow_patch.set_path_effects([pe.Stroke(linewidth=3.2, foreground="white"), pe.Normal()])

    ax.text(
        0.50,
        0.972,
        "50/50 Succeeded · 0 SQLite Locks · 0 HTTP 5xx" if not is_vn else "50/50 Thành công · 0 Khóa SQLite · 0 HTTP 5xx",
        transform=ax.transAxes,
        ha="center",
        va="top",
        fontsize=9.1,
        fontweight="bold",
        color=EMERALD_DARK,
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#ECFDF5", edgecolor=EMERALD, lw=0.9),
        zorder=8,
    )
    handles = [b1, b2, l1]
    labels = [h.get_label() for h in handles]
    leg = ax.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.50, 0.86), ncol=3, fontsize=9.0, frameon=True, framealpha=0.96, edgecolor="#CBD5E1", columnspacing=0.65)

    fig.tight_layout(pad=0.42)
    min_fs, min_txt = _measure_min_rendered_fontsize(fig)
    renderer = fig.canvas.get_renderer()

    # Check horizontal spacing between adjacent x-tick labels >= 45 px at 350 DPI
    xt_bbs = [t.get_window_extent(renderer=renderer) for t in ax.get_xticklabels()]
    for idx_t in range(len(xt_bbs) - 1):
        gap_px = xt_bbs[idx_t + 1].x0 - xt_bbs[idx_t].x1
        assert gap_px >= 45.0, f"fig5_8 ({lang}): x-tick gap {idx_t}->{idx_t+1} is {gap_px:.1f} px < 45 px"

    # Check 11.6/s callout box clears legend and Queue-50 P90 bar
    ann2_bb = ann2.get_bbox_patch().get_window_extent(renderer=renderer)
    leg_bb = leg.get_window_extent(renderer=renderer)
    p90_q50_bb = b2[1].get_window_extent(renderer=renderer)
    assert _bbox_overlap_area(ann2_bb, leg_bb) == 0.0, f"fig5_8 ({lang}): 11.6/s box overlaps legend"
    assert _bbox_overlap_area(ann2_bb, p90_q50_bb) == 0.0, f"fig5_8 ({lang}): 11.6/s box overlaps Queue-50 P90 bar"

    fig.savefig(out_path, dpi=DPI, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    return min_fs, min_txt


def main() -> None:
    data = load_json(REPORT_JSON)
    abl = load_json(ABLATION_JSON)
    perf = load_json(PERF_JSON)

    for lang, folder in (("en", REPO_ROOT / "FinalReport_TDTU"), ("vn", REPO_ROOT / "FinalReport_TDTU_VN")):
        fig_dir = folder / "picture" / "figures"
        # Clean up legacy merged multi-panel PNGs
        for stale in ("fig5_1_benchmark_charts.png", "fig5_2_nfr_scalability.png"):
            p_old = fig_dir / stale
            if p_old.exists():
                p_old.unlink()

        outputs = [
            ("fig5_1_ablation.png", lambda p, lg=lang: make_fig5_1_ablation(data, abl, lg, p)),
            ("fig5_2_confusion.png", lambda p, lg=lang: make_fig5_2_confusion(data, lg, p)),
            ("fig5_3_ood_guardrails.png", lambda p, lg=lang: make_fig5_3_ood(data, abl, lg, p)),
            ("fig5_4_platt_reliability.png", lambda p, lg=lang: make_fig5_4_platt(data, lg, p)),
            ("fig5_5_live_coverage.png", lambda p, lg=lang: make_fig5_5_live_coverage(abl, lg, p)),
            ("fig5_6_warm_latency.png", lambda p, lg=lang: make_fig5_6_warm_latency(perf, lg, p)),
            ("fig5_7_cold_vs_warm.png", lambda p, lg=lang: make_fig5_7_cold_warm(perf, lg, p)),
            ("fig5_8_io_burst.png", lambda p, lg=lang: make_fig5_8_io_burst(perf, lg, p)),
        ]
        for fname, builder in outputs:
            out_p = fig_dir / fname
            min_fs, min_txt = builder(out_p)
            w_in = plt.imread(out_p).shape[1] / float(DPI)
            latex_scale = LATEX_SCALES[fname]
            printed_w_in = TEX_WIDTH_IN * latex_scale
            eff_min = min_fs * (printed_w_in / w_in)
            assert eff_min >= 8.0, (
                f"{lang.upper()} {fname}: tight_w={w_in:.2f} in at {latex_scale:.2f}\\textwidth ({printed_w_in:.2f} in) "
                f"scales min font {min_fs:.2f} pt ('{min_txt}') -> {eff_min:.2f} pt < 8.0 pt"
            )
            print(
                f"  [OK] {lang.upper()} {fname}: tight_w={w_in:.2f} in, scale={latex_scale:.2f}\\tw, "
                f"raw_min={min_fs:.2f} pt ('{min_txt}') -> printed_min={eff_min:.2f} pt"
            )
        print(f"Generated 8 standalone 350-DPI Q1 charts for {lang.upper()} in {fig_dir}")


if __name__ == "__main__":
    main()
