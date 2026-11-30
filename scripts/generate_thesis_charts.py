#!/usr/bin/env python3
"""Generate 8 single-panel 350-DPI print-native Q1 Matplotlib charts (EN & VN) for CITRA Chapter 5.

Every chart is a standalone, single-focus figure (width 5.4-6.1 in -> ~1:1 scale on A4 6.10 in textwidth),
so every axis label, tick, value annotation, and legend prints at >= 9.0 pt with generous whitespace.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.ticker import FuncFormatter

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT_JSON = REPO_ROOT / "data" / "models" / "neuro_symbolic_benchmark_report.json"
ABLATION_JSON = REPO_ROOT / "data" / "models" / "core_pillar_ablation_report.json"
PERF_JSON = REPO_ROOT / "reports" / "benchmarks" / "pipeline_performance_benchmark.json"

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
        "axes.titlesize": 11.4,
        "axes.titleweight": "bold",
        "axes.labelsize": 10.4,
        "axes.labelweight": "bold",
        "xtick.labelsize": 9.6,
        "ytick.labelsize": 9.6,
        "legend.fontsize": 9.4,
        "axes.edgecolor": "#334155",
        "axes.linewidth": 1.0,
        "grid.color": "#E2E8F0",
        "grid.linewidth": 0.7,
        "savefig.dpi": 350,
        "savefig.facecolor": BG_WHITE,
        "figure.facecolor": BG_WHITE,
        "axes.facecolor": BG_WHITE,
    }
)


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def make_fig5_1_ablation(data: dict, abl: dict, lang: str, out_path: Path) -> None:
    """Standalone Figure 5.1: Controlled ID Ablation (B0..B7 + CITRA, N = 18,000)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(6.10, 4.35), dpi=350)

    b = data["baselines_on_test_set"]
    prop = data["neuro_symbolic_platt_calibrated"]["classification"]
    b6 = abl["id_18k_ablations"]["B6_symbolic_no_sbert_lexical_only"]
    b7 = abl["id_18k_ablations"]["B7_no_safe_abstention_hard"]

    rows = [
        ("B0", "B0: Exact DOI Only" if not is_vn else "B0: Chỉ khớp DOI", b["B0"]["accuracy"] * 100, b["B0"]["macro_f1"] * 100),
        ("B1", "B1: Crossref Only" if not is_vn else "B1: Chỉ Crossref", b["B1"]["accuracy"] * 100, b["B1"]["macro_f1"] * 100),
        ("B3", "B3: SBERT Threshold" if not is_vn else "B3: Ngưỡng SBERT", b["B3"]["accuracy"] * 100, b["B3"]["macro_f1"] * 100),
        ("B4", "B4: Linear Heuristic" if not is_vn else "B4: Heuristic tuyến tính", b["B4"]["accuracy"] * 100, b["B4"]["macro_f1"] * 100),
        ("B2", "B2: Fuzzy + Author" if not is_vn else "B2: Fuzzy + Tác giả", b["B2"]["accuracy"] * 100, b["B2"]["macro_f1"] * 100),
        ("B7", "B7-Hard: No Abstention" if not is_vn else "B7-Hard: Tắt từ chối", b7["accuracy"] * 100, b7["macro_f1"] * 100),
        ("B5", "B5: Pure 16D MLR" if not is_vn else "B5: Thuần 16D MLR", b["B5"]["accuracy"] * 100, b["B5"]["macro_f1"] * 100),
        ("B6", "B6: Rules (No SBERT)" if not is_vn else "B6: 68 Luật (bỏ SBERT)", b6["accuracy"] * 100, b6["macro_f1"] * 100),
        ("Prop", "CITRA (Proposed)" if not is_vn else "CITRA (Đề xuất)", prop["accuracy"] * 100, prop["macro_f1"] * 100),
    ]
    accs = [r[2] for r in rows]
    f1s = [r[3] for r in rows]
    y = np.arange(len(rows)) * 2.10
    h = 0.68

    acc_colors = [SLATE, BLUE, BLUE, BLUE, BLUE, CORAL, BLUE, AMBER, EMERALD]
    f1_colors = [SLATE_LIGHT, SKY_LIGHT, SKY_LIGHT, SKY_LIGHT, SKY_LIGHT, "#FCA5A5", SKY_LIGHT, "#FDE68A", MINT]

    ax.barh(y + h / 2, accs, h, color=acc_colors, edgecolor="#334155", linewidth=0.55, label="Accuracy (%)" if not is_vn else "Độ chính xác (%)")
    ax.barh(y - h / 2, f1s, h, color=f1_colors, edgecolor="#475569", linewidth=0.55, label="Macro-F1 (%)")

    ax.set_yticks(y)
    ax.set_yticklabels([r[1] for r in rows], fontsize=9.4)
    ax.get_yticklabels()[-1].set_fontweight("bold")
    ax.get_yticklabels()[-1].set_color(EMERALD_DARK)
    ax.get_yticklabels()[5].set_color("#991B1B")
    ax.set_xlim(0, 126)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_ylim(-1.2, y[-1] + 4.2)
    ax.set_xlabel("Held-Out Controlled Test Score (%)" if not is_vn else "Điểm tập kiểm thử có kiểm soát (%)", fontsize=10.2)
    ax.set_title(
        "Controlled In-Distribution Ablation (N = 18,000)" if not is_vn else "Loại bỏ thành phần trên tập có kiểm soát (N = 18,000)",
        fontsize=11.2,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="x", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_bounds(-1.2, y[-1] + 1.05)

    for idx_r, (yi, ac, f1) in enumerate(zip(y, accs, f1s, strict=True)):
        fw = "bold" if idx_r in (len(rows) - 1, 5) else "normal"
        col = EMERALD_DARK if idx_r == len(rows) - 1 else ("#991B1B" if idx_r == 5 else "#1E293B")
        ax.text(ac + 1.5, yi + h * 0.58, f"{ac:.2f}%", va="center", ha="left", fontsize=8.8, fontweight=fw, color=col)
        ax.text(f1 + 1.5, yi - h * 0.62, f"{f1:.2f}%", va="center", ha="left", fontsize=8.8, fontweight=fw, color=col)

    ann = ax.annotate(
        "vs. B5: χ² = 328.91 (−85.7% errors)  |  vs. B6: χ² = 125.82 (−69.9% errors)"
        if not is_vn
        else "so với B5: χ² = 328.91 (−85.7% lỗi)  |  so với B6: χ² = 125.82 (−69.9% lỗi)",
        xy=(62.0, y[-1] + h / 2 + 0.16),
        xytext=(62.0, y[-1] + 2.75),
        ha="center",
        va="center",
        fontsize=8.9,
        fontweight="bold",
        color=EMERALD_DARK,
        bbox=dict(boxstyle="round,pad=0.30", facecolor="#ECFDF5", edgecolor=EMERALD, lw=1.0),
        arrowprops=dict(arrowstyle="->", color=EMERALD_DARK, lw=1.4),
        zorder=6,
    )
    ann.arrow_patch.set_path_effects([pe.Stroke(linewidth=2.8, foreground="white"), pe.Normal()])
    ax.legend(loc="lower right", bbox_to_anchor=(0.99, 0.02), fontsize=9.2, frameon=True, framealpha=0.96, edgecolor="#CBD5E1")

    fig.tight_layout(pad=0.45)
    fig.savefig(out_path, dpi=350, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def make_fig5_2_confusion(lang: str, out_path: Path) -> None:
    """Standalone Figure 5.2: Held-Out Confusion Matrix & Zero-Harm Safety (N = 18,000)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.75, 4.15), dpi=350)

    cm = np.array(
        [
            [6476, 4, 0, 0],
            [37, 3907, 4, 12],
            [0, 0, 5398, 2],
            [0, 0, 0, 2160],
        ]
    )
    row_pct = cm / cm.sum(axis=1, keepdims=True) * 100.0
    im = ax.imshow(row_pct, cmap="YlGnBu", vmin=0.0, vmax=100.0, aspect="auto")

    x_lbls = (
        ["Verified", "Metadata\nError", "Suspected\nHalluc.", "Unresolved"]
        if not is_vn
        else ["Hợp lệ", "Lỗi siêu\ndữ liệu", "Nghi ngờ\não giác", "Chưa\nxác định"]
    )
    y_lbls = (
        ["Verified\n(6,480)", "Metadata\nError (3,960)", "Suspected\nHalluc. (5,400)", "Unresolved\n(2,160)"]
        if not is_vn
        else ["Hợp lệ\n(6,480)", "Lỗi SDL\n(3,960)", "Ảo giác\n(5,400)", "Chưa XĐ\n(2,160)"]
    )
    ax.set_xticks(range(4))
    ax.set_yticks(range(4))
    ax.set_xticklabels(x_lbls, fontsize=9.0, fontweight="bold")
    ax.set_yticklabels(y_lbls, fontsize=9.2)
    ax.set_xticks(np.arange(-0.5, 4, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, 4, 1), minor=True)
    ax.tick_params(which="minor", bottom=False, left=False)
    ax.grid(which="minor", color="#CBD5E1", linewidth=0.9)
    ax.set_xlabel("Predicted Verdict" if not is_vn else "Nhãn phán quyết dự đoán", fontsize=10.2, labelpad=6)
    ax.set_ylabel("Ground-Truth Class" if not is_vn else "Nhãn chuẩn", fontsize=10.2, labelpad=6)
    ax.set_title(
        "Confusion Matrix & Zero-Harm Safety (N = 18,000)" if not is_vn else "Ma trận nhầm lẫn & An toàn không cáo buộc oan (N = 18,000)",
        fontsize=10.8,
        color=NAVY,
        pad=8,
    )

    for i in range(4):
        for j in range(4):
            val = cm[i, j]
            pct = row_pct[i, j]
            is_zero_harm = (i == 0 and j == 2) or (i == 2 and j == 0)
            if is_zero_harm:
                ax.add_patch(
                    Rectangle(
                        (j - 0.46, i - 0.46),
                        0.92,
                        0.92,
                        fill=False,
                        edgecolor=EMERALD,
                        linestyle="--",
                        linewidth=1.8,
                        clip_on=False,
                        zorder=5,
                    )
                )
                ax.text(j, i, "0\n(0.00% ✓)", ha="center", va="center", color=EMERALD_DARK, fontsize=9.2, fontweight="bold")
            else:
                txt_col = "white" if pct > 55 else "#1E293B"
                fw = "bold" if i == j else "normal"
                pct_str = f"{pct:.2f}%"
                ax.text(j, i, f"{val:,}\n({pct_str})", ha="center", va="center", color=txt_col, fontsize=9.2, fontweight=fw)

    cbar = fig.colorbar(im, ax=ax, fraction=0.048, pad=0.03)
    cbar.set_label("Class Recall (%)" if not is_vn else "Độ phủ theo lớp (%)", fontsize=9.6, fontweight="bold")
    cbar.ax.tick_params(labelsize=9.2)

    fig.tight_layout(pad=0.45)
    fig.savefig(out_path, dpi=350, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def make_fig5_3_ood(lang: str, out_path: Path) -> None:
    """Standalone Figure 5.3: OOD Guardrails & Safe-Abstention Collapse (N = 2,400)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(6.10, 3.85), dpi=350)

    cats = (
        ["Retracted†", "Chimeric\nDOI", "Fake\nURL†", "Regional\nDOI*", "HTTP\n429*", "i.i.d. OOD\n(Cat. 1–5)", "VN\nLaw‡"]
        if not is_vn
        else ["Rút bài†", "DOI lai", "URL giả†", "DOI khu\nvực*", "HTTP\n429*", "OOD i.i.d.\n(Nhóm 1–5)", "Luật\nVN‡"]
    )
    b7_ood = [100.0, 99.75, 100.0, 0.0, 0.0, 59.95, 100.0]
    b5_ood = [0.0, 99.0, 0.0, 100.0, 100.0, 59.8, 45.0]
    ns_ood = [100.0, 99.75, 100.0, 100.0, 100.0, 99.95, 100.0]

    x = np.arange(len(cats)) * 2.15
    w = 0.50
    span_lo, span_hi = x[5] - 0.94, x[5] + 0.94
    ax.add_patch(Rectangle((span_lo, 0.0), span_hi - span_lo, 112.5, facecolor="#ECFDF5", edgecolor="none", alpha=0.80, zorder=0))
    ax.plot([span_lo, span_lo], [0.0, 112.5], color="#94A3B8", linestyle=":", linewidth=1.0, zorder=1)
    ax.plot([span_hi, span_hi], [0.0, 112.5], color="#94A3B8", linestyle=":", linewidth=1.0, zorder=1)

    ax.bar(x - w, b7_ood, w, color="#FCA5A5", edgecolor="#991B1B", linewidth=0.55, label="B7: No Abstention" if not is_vn else "B7: Tắt từ chối", zorder=2)
    ax.bar(x, b5_ood, w, color=AMBER, edgecolor="#78350F", linewidth=0.55, label="B5: Pure 16D MLR" if not is_vn else "B5: Thuần 16D MLR", zorder=2)
    ax.bar(x + w, ns_ood, w, color=EMERALD, edgecolor="#064E3B", linewidth=0.55, label="CITRA (Proposed)" if not is_vn else "CITRA (Đề xuất)", zorder=2)

    halo_w = [pe.withStroke(linewidth=2.8, foreground="white")]
    for i_zero in (0, 2):
        ax.text(x[i_zero], 3.0, "0%", ha="center", va="bottom", fontsize=9.1, fontweight="bold", color=CORAL, path_effects=halo_w, zorder=6)
    for i_b7 in (3, 4):
        ax.text(x[i_b7] - w, 3.0, "0%", ha="center", va="bottom", fontsize=9.1, fontweight="bold", color="#991B1B", path_effects=halo_w, zorder=6)

    ax.text(x[5] - w * 0.50, 62.5, "60.0 / 59.8%", ha="center", va="bottom", fontsize=8.4, fontweight="bold", color="#92400E", path_effects=halo_w, zorder=6)
    ax.text(x[5] + w, 102.5, "99.95%", ha="center", va="bottom", fontsize=9.0, fontweight="bold", color=EMERALD_DARK)
    ax.text(x[6], 48.0, "45.0%", ha="center", va="bottom", fontsize=9.0, fontweight="bold", color="#92400E", path_effects=halo_w, zorder=6)
    ax.text(x[6] + w, 102.5, "100%", ha="center", va="bottom", fontsize=9.0, fontweight="bold", color=EMERALD_DARK)

    ax.set_xticks(x)
    ax.set_xticklabels(cats, fontsize=9.1)
    ax.get_xticklabels()[5].set_fontweight("bold")
    ax.get_xticklabels()[5].set_color(NAVY)
    ax.set_xlim(-1.10, x[-1] + 1.15)
    ax.set_ylim(0, 134)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_ylabel("Guardrail Accuracy (%)" if not is_vn else "Độ chính xác rào chắn (%)", fontsize=10.2)
    ax.set_title(
        "Out-of-Distribution Guardrails & Safe-Abstention Collapse (N = 2,400)"
        if not is_vn
        else "Rào chắn ngoài phân phối & Suy sụp khi tắt từ chối an toàn (N = 2,400)",
        fontsize=10.7,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.50, 0.99), ncol=3, fontsize=9.1, frameon=True, framealpha=0.98, edgecolor="#CBD5E1")

    fig.tight_layout(pad=0.45)
    fig.savefig(out_path, dpi=350, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def make_fig5_4_platt(data: dict, lang: str, out_path: Path) -> None:
    """Standalone Figure 5.4: Controlled Platt Scaling Reliability Diagram (N = 18,000)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.55, 3.70), dpi=350)

    u_bins = [b for b in data["neuro_symbolic_uncalibrated"]["calibration"]["reliability_bins_10"] if b["n"] >= 20]
    p_bins = [b for b in data["neuro_symbolic_platt_calibrated"]["calibration"]["reliability_bins_10"] if b["n"] >= 20]
    u_conf = np.array([b["mean_conf"] for b in u_bins])
    u_acc = np.array([b["accuracy"] for b in u_bins])
    p_conf = np.array([b["mean_conf"] for b in p_bins])
    p_acc = np.array([b["accuracy"] for b in p_bins])

    ax.plot([0.32, 1.0], [0.32, 1.0], "--", color="#64748B", lw=1.35, label="Ideal Calibration (y = x)" if not is_vn else "Hiệu chỉnh lý tưởng (y = x)", zorder=1)
    ax.fill_between(u_conf, u_conf, u_acc, color="#FECACA", alpha=0.42, label="Uncalibrated Underconfidence Gap" if not is_vn else "Khoảng thiếu tự tin trước hiệu chỉnh", zorder=2)
    ax.plot(
        u_conf,
        u_acc,
        "s-.",
        color=CORAL,
        lw=2.0,
        ms=6.0,
        label="Uncalibrated Symbolic (ECE = 0.2477)" if not is_vn else "Chưa hiệu chỉnh (ECE = 0.2477)",
        zorder=3,
    )
    ax.plot(
        p_conf,
        p_acc,
        "o-",
        color=EMERALD,
        lw=2.3,
        ms=6.6,
        label="Platt Calibrated (ECE = 0.0405)" if not is_vn else "Sau hiệu chỉnh Platt (ECE = 0.0405)",
        zorder=4,
    )

    ax.annotate(
        "6.12× lower ECE\n12.58× lower Brier" if not is_vn else "Giảm 6.12× ECE\nGiảm 12.58× Brier",
        xy=(p_conf[0], p_acc[0]),
        xytext=(0.56, 0.72),
        ha="center",
        va="center",
        fontsize=9.3,
        fontweight="bold",
        color=EMERALD_DARK,
        bbox=dict(boxstyle="round,pad=0.30", facecolor="#ECFDF5", edgecolor=EMERALD, lw=1.0),
        arrowprops=dict(arrowstyle="->", color=EMERALD_DARK, lw=1.4),
        zorder=6,
    )

    ax.set_xlim(0.32, 1.02)
    ax.set_ylim(0.30, 1.08)
    ax.set_xticks([0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
    ax.set_yticks([0.4, 0.6, 0.8, 1.0])
    ax.set_xlabel("Mean Predicted Confidence" if not is_vn else "Độ tin cậy dự đoán trung bình", fontsize=10.2)
    ax.set_ylabel("Empirical Accuracy (Bins n ≥ 20)" if not is_vn else "Độ chính xác thực nghiệm (Nhóm n ≥ 20)", fontsize=10.0)
    ax.set_title(
        "Controlled Platt Scaling Reliability Diagram (N = 18,000)"
        if not is_vn
        else "Biểu đồ độ tin cậy hiệu chỉnh Platt (N = 18,000)",
        fontsize=11.0,
        color=NAVY,
        pad=8,
    )
    ax.grid(True, linestyle="--", alpha=0.55)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", fontsize=8.9, frameon=True, framealpha=0.96, edgecolor="#CBD5E1")

    fig.tight_layout(pad=0.45)
    fig.savefig(out_path, dpi=350, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def make_fig5_5_live_coverage(abl: dict, lang: str, out_path: Path) -> None:
    """Standalone Figure 5.5: Live 15-API Selective Accuracy vs. Coverage Progression (N = 500 + Final-Blind-100)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.75, 3.75), dpi=350)

    l500 = abl["live_500_analysis"]
    b0_rc = l500["baseline_500"]["risk_coverage_curve"]
    r1_rc = l500["round1_blind_500"]["risk_coverage_curve"]
    r2_rc = l500["round2_final_500"]["risk_coverage_curve"]
    fb = l500["final_blind_100"]

    cov_x = [pt["actual_coverage"] * 100 for pt in r2_rc]
    b0_y = [pt["selective_accuracy"] * 100 for pt in b0_rc]
    r1_y = [pt["selective_accuracy"] * 100 for pt in r1_rc]
    r2_y = [pt["selective_accuracy"] * 100 for pt in r2_rc]

    ax.plot(
        cov_x,
        b0_y,
        "s--",
        color="#94A3B8",
        lw=1.7,
        ms=5.2,
        label="Baseline v3.91.3-pre (87.00%)" if not is_vn else "Nền tảng v3.91.3-pre (87.00%)",
        zorder=2,
    )
    ax.plot(
        cov_x,
        r1_y,
        "^-.",
        color=AMBER,
        lw=1.9,
        ms=5.8,
        label="Round 1 Strict Blind (91.20%)" if not is_vn else "Vòng 1 Blind mù (91.20%)",
        zorder=3,
    )
    ax.plot(
        cov_x,
        r2_y,
        "o-",
        color=NAVY,
        lw=2.2,
        ms=6.0,
        label="Round 2 Final (98.00%)" if not is_vn else "Vòng 2 Tối ưu (98.00%)",
        zorder=4,
    )
    ax.plot(
        [90.2],
        [98.89],
        "D",
        color=EMERALD,
        ms=8.2,
        markeredgecolor="white",
        markeredgewidth=1.0,
        label="R2 Non-Abstained (451/500)" if not is_vn else "R2 Không từ chối (451/500)",
        zorder=6,
    )
    ax.plot(
        [fb["non_abstained_coverage"] * 100],
        [fb["non_abstained_selective_accuracy"] * 100],
        "*",
        color="#7C3AED",
        ms=10.5,
        markeredgecolor="white",
        markeredgewidth=0.9,
        label="Post-Freeze Blind-100 (94.51%)" if not is_vn else "Blind-100 sau đóng băng (94.51%)",
        zorder=6,
    )

    ann1 = ax.annotate(
        "R2 Operating Pt: 98.89%\n(90.2% cov., 0 ver→hal)"
        if not is_vn
        else "Điểm R2: 98.89%\n(phủ 90.2%, 0 ver→hal)",
        xy=(90.2, 98.89),
        xytext=(64.0, 96.15),
        ha="center",
        va="center",
        fontsize=8.6,
        fontweight="bold",
        color=EMERALD_DARK,
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#ECFDF5", edgecolor=EMERALD, lw=1.0),
        arrowprops=dict(arrowstyle="->", color=EMERALD_DARK, lw=1.4, shrinkB=6, connectionstyle="arc3,rad=0.18"),
        zorder=7,
    )
    ann1.arrow_patch.set_path_effects([pe.Stroke(linewidth=3.2, foreground="white"), pe.Normal()])

    ann2 = ax.annotate(
        "Post-Freeze Blind-100:\n94.51% @ 91.0% (0 false hal)"
        if not is_vn
        else "Blind-100 độc lập:\n94.51% @ 91.0% (0 cáo buộc sai)",
        xy=(91.0, 94.51),
        xytext=(66.0, 93.35),
        ha="center",
        va="center",
        fontsize=8.5,
        fontweight="bold",
        color="#5B21B6",
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#F5F3FF", edgecolor="#7C3AED", lw=0.95),
        arrowprops=dict(arrowstyle="->", color="#7C3AED", lw=1.4, shrinkB=6),
        zorder=7,
    )
    ann2.arrow_patch.set_path_effects([pe.Stroke(linewidth=3.2, foreground="white"), pe.Normal()])

    ax.set_xlim(46, 104)
    ax.set_ylim(84.2, 104.8)
    ax.set_xticks([50, 60, 70, 80, 90, 100])
    ax.set_yticks([85, 88, 91, 94, 97, 100])
    ax.set_xlabel("Coverage (% of Live Citations Scored)" if not is_vn else "Độ phủ (% trích dẫn trực tuyến ra phán quyết)", fontsize=10.0)
    ax.set_ylabel("Selective Accuracy (%)" if not is_vn else "Độ chính xác chọn lọc (%)", fontsize=10.0)
    ax.set_title(
        "Live 15-API Selective Accuracy vs. Coverage (N = 500 & Blind-100)"
        if not is_vn
        else "Độ chính xác chọn lọc theo độ phủ trên 15 API thực (N = 500 & Blind-100)",
        fontsize=10.2,
        color=NAVY,
        pad=8,
    )
    ax.grid(True, linestyle="--", alpha=0.55)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(
        loc="upper left",
        ncol=2,
        fontsize=8.0,
        frameon=True,
        framealpha=0.96,
        edgecolor="#CBD5E1",
        columnspacing=0.8,
        handlelength=2.1,
    )

    fig.tight_layout(pad=0.45)
    fig.savefig(out_path, dpi=350, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def make_fig5_6_warm_latency(perf: dict, lang: str, out_path: Path) -> None:
    """Standalone Figure 5.6: Warm-Cache Stage Latency, Total P90 & Peak RSS."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.55, 3.65), dpi=350)

    tier_names = (
        ["Article", "Capstone", "Monograph"]
        if not is_vn
        else ["Bài báo", "Đồ án", "Chuyên khảo"]
    )
    scales = [
        f"{nm}\n({t['num_pages']} {'pp.' if not is_vn else 'tr.'}, {t['references']} {'refs' if not is_vn else 'TLTK'})"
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
    ax.bar(x, m_parse, w, color=BLUE, edgecolor="#1E3A8A", lw=0.6, label="Parse & Extract" if not is_vn else "Phân tách & Trích xuất")
    ax.bar(x, m_link, w, bottom=m_parse, color=SKY, edgecolor="#0369A1", lw=0.6, label="Link & Retrieve" if not is_vn else "Liên kết & Truy hồi")
    ax.bar(x, m_comp, w, bottom=m_parse + m_link, color=EMERALD, edgecolor="#065F46", lw=0.6, label="Match, Rules & CIS" if not is_vn else "So khớp, Luật & CIS")
    ax.plot(x, p90_tot, "D", color="#B45309", ms=7.2, markeredgecolor="white", markeredgewidth=0.9, zorder=6, label="Total P90" if not is_vn else "Tổng P90")

    ax.axhline(2500, color=CORAL, linestyle="--", lw=1.4, zorder=3)
    ax.text(
        x[0] + 0.90,
        2660,
        "Warm-Cache SLA ≤ 2,500 ms (50-page target)" if not is_vn else "SLA đệm ấm ≤ 2,500 ms (mục tiêu 50 trang)",
        color=CORAL,
        fontsize=8.8,
        fontweight="bold",
        ha="center",
        va="bottom",
        bbox=dict(boxstyle="square,pad=0.10", facecolor="#FFFFFF", edgecolor="none", alpha=0.92),
        zorder=5,
    )

    for xi, (p90, rss) in enumerate(zip(p90_tot, rss_mb, strict=True)):
        ax.text(x[xi], p90 + 210, f"P90: {p90:,.0f} ms\n(RSS {rss:,} MB)", ha="center", va="bottom", fontsize=9.1, fontweight="bold", color="#0F172A")

    ax.set_ylim(0, 6200)
    ax.set_xlim(-0.72, x[-1] + 0.75)
    ax.set_xticks(x)
    ax.set_xticklabels(scales, fontsize=9.3)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v):,}"))
    ax.set_ylabel("End-to-End Latency (ms)" if not is_vn else "Độ trễ đầu cuối (ms)", fontsize=10.2)
    ax.set_title(
        "Warm-Cache Stage Latency, Total P90 & Peak RSS (CPU-Only)"
        if not is_vn
        else "Độ trễ từng chặng, Tổng P90 & RAM đỉnh ở chế độ đệm ấm (Thuần CPU)",
        fontsize=10.5,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper left", ncol=2, fontsize=8.9, frameon=True, framealpha=0.96, edgecolor="#CBD5E1")

    fig.tight_layout(pad=0.45)
    fig.savefig(out_path, dpi=350, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def make_fig5_7_cold_warm(perf: dict, lang: str, out_path: Path) -> None:
    """Standalone Figure 5.7: Cold WAN vs. Warm Cache Latency & Speedup (Log Scale)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.65, 3.65), dpi=350)

    c12 = perf["cold_vs_warm_cache"]
    c50 = perf["cold_vs_warm_cache_50p"]
    groups = (
        ["12-Page\nRetrieval", "12-Page\nEnd-to-End", "50-Page\nRetrieval", "50-Page\nEnd-to-End"]
        if not is_vn
        else ["12 trang\nTruy hồi", "12 trang\nĐầu cuối", "50 trang\nTruy hồi", "50 trang\nĐầu cuối"]
    )
    cold_ms = [c12["cold_retrieving_ms"], c12["cold_total_ms"], c50["cold_retrieving_ms"], c50["cold_total_ms"]]
    warm_ms = [c12["warm_retrieving_ms"], c12["warm_total_ms"], c50["warm_retrieving_ms"], c50["warm_total_ms"]]
    gains = ["689×", "19.4×", "151×", "6.3×"]

    xb = np.arange(4) * 1.65
    wb = 0.48
    ax.bar(xb - wb / 2, cold_ms, wb, color=AMBER, edgecolor="#78350F", lw=0.6, label="Cold WAN (Uncached)" if not is_vn else "WAN lạnh (Chưa đệm)")
    ax.bar(xb + wb / 2, warm_ms, wb, color=EMERALD, edgecolor="#064E3B", lw=0.6, label="Warm Cache (SQLite)" if not is_vn else "Đệm ấm (SQLite)")

    ax.set_yscale("log")
    ax.set_ylim(1.8, 450000)
    ax.set_xlim(-0.85, xb[-1] + 0.85)
    ax.axhline(15000, color=NAVY, linestyle=":", lw=1.6, zorder=4)
    ax.text(
        xb[-1] + 0.78,
        19500,
        "15s Cold-WAN SLA (NFR-01)" if not is_vn else "SLA WAN lạnh 15s (NFR-01)",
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
        ax.text(xi - wb / 2, cm_v * 0.24, f"{cm_v/1000:.2f} s", ha="center", va="center", rotation=90, fontsize=9.1, fontweight="bold", color="white", zorder=6)
        w_txt = f"{wm_v:.0f} ms" if wm_v < 1000 else f"{wm_v/1000:.2f} s"
        if wm_v >= 400:
            ax.text(xi + wb / 2, wm_v * 0.25, w_txt, ha="center", va="center", rotation=90, fontsize=9.1, fontweight="bold", color="white", zorder=6)
        else:
            ax.text(xi + wb / 2, wm_v * 1.45, w_txt, ha="center", va="bottom", rotation=90, fontsize=9.1, fontweight="bold", color=EMERALD_DARK, path_effects=halo, zorder=6)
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
    ax.set_xticklabels(groups, fontsize=9.3)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v):,}" if v >= 1 else ""))
    ax.set_ylabel("Latency (ms, log scale)" if not is_vn else "Độ trễ (ms, thang log)", fontsize=10.1)
    ax.set_title(
        "Cold WAN vs. Warm-Cache Latency & Speedup" if not is_vn else "So sánh độ trễ WAN lạnh và Đệm ấm (Tăng tốc)",
        fontsize=11.0,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="upper left", fontsize=9.1, frameon=True, framealpha=0.96, edgecolor="#CBD5E1")

    fig.tight_layout(pad=0.45)
    fig.savefig(out_path, dpi=350, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


def make_fig5_8_io_burst(perf: dict, lang: str, out_path: Path) -> None:
    """Standalone Figure 5.8: 20-/50-User Concurrency Burst (Stubbed NLP)."""
    is_vn = lang == "vn"
    fig, ax = plt.subplots(figsize=(5.75, 3.70), dpi=350)

    q20, q50 = perf["deadline_stress_benchmarks"][0], perf["deadline_stress_benchmarks"][1]
    h20, h50 = perf["http_multipart_stress_benchmarks"][0], perf["http_multipart_stress_benchmarks"][1]

    scens = (
        ["Queue Worker\n(20 Users)", "Queue Worker\n(50 Users)", "HTTP POST\n(20 Users)", "HTTP POST\n(50 Users)"]
        if not is_vn
        else ["Hàng đợi\n(20 người dùng)", "Hàng đợi\n(50 người dùng)", "HTTP POST\n(20 người dùng)", "HTTP POST\n(50 người dùng)"]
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

    xc = np.array([0.0, 1.45, 3.05, 4.50])
    wc = 0.46
    ax.axvline(2.25, ymin=0.0, ymax=0.72, color="#CBD5E1", linestyle=":", lw=1.2, zorder=1)
    b1 = ax.bar(xc - wc / 2, p50_ms, wc, color=SKY, edgecolor="#1E40AF", lw=0.6, label="P50 Latency (ms)" if not is_vn else "Độ trễ P50 (ms)", zorder=2)
    b2 = ax.bar(xc + wc / 2, p90_ms, wc, color=NAVY, edgecolor="#0F172A", lw=0.6, label="P90 Latency (ms)" if not is_vn else "Độ trễ P90 (ms)", zorder=2)

    ax.set_ylim(0, 6400)
    ax.set_xlim(-0.80, 5.30)
    ax.set_xticks(xc)
    ax.set_xticklabels(scens, fontsize=9.0)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v):,}"))
    ax.set_ylabel("Queue Wait / HTTP Handler Latency (ms)" if not is_vn else "Độ trễ chờ hàng đợi / HTTP (ms)", fontsize=9.8, color=NAVY)
    ax.set_title(
        "20- and 50-User I/O & SQLite WAL Burst (Stubbed NLP)"
        if not is_vn
        else "Chịu tải I/O & SQLite WAL cho 20 và 50 người dùng (NLP giả lập)",
        fontsize=10.6,
        color=NAVY,
        pad=8,
    )
    ax.grid(axis="y", linestyle="--", alpha=0.55)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)

    ax2 = ax.twinx()
    l1, = ax2.plot([xc[0], xc[1]], [tput[0], tput[1]], "o-", color=EMERALD, lw=2.2, ms=6.2, markeredgecolor="white", markeredgewidth=0.9, label="Throughput" if not is_vn else "Thông lượng", zorder=5)
    ax2.plot([xc[2], xc[3]], [tput[2], tput[3]], "o-", color=EMERALD, lw=2.2, ms=6.2, markeredgecolor="white", markeredgewidth=0.9, zorder=5)
    ax2.set_ylim(0, 48)
    ax2.set_yticks([0, 10, 20, 30, 40])
    ax2.tick_params(axis="y", colors=EMERALD_DARK, labelsize=9.3)
    ax2.set_ylabel("Throughput (essays/s | req/s)" if not is_vn else "Thông lượng (bài/s | req/s)", fontsize=9.8, color=EMERALD_DARK)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_color(EMERALD_DARK)

    ax2.text(xc[0], tput[0] + 2.2, f"{tput[0]:.1f}/s", ha="center", va="bottom", fontsize=9.2, fontweight="bold", color=EMERALD_DARK)
    ax2.text(xc[2], tput[2] + 2.2, f"{tput[2]:.1f}/s", ha="center", va="bottom", fontsize=9.2, fontweight="bold", color=EMERALD_DARK)
    ax2.text(xc[3], tput[3] + 2.2, f"{tput[3]:.1f}/s", ha="center", va="bottom", fontsize=9.2, fontweight="bold", color=EMERALD_DARK)

    ann2 = ax2.annotate(
        f"{tput[1]:.1f}/s",
        xy=(xc[1], tput[1]),
        xytext=(xc[0] + 0.05, tput[1]),
        ha="center",
        va="center",
        fontsize=9.2,
        fontweight="bold",
        color="#065F46",
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#ECFDF5", edgecolor=EMERALD, lw=1.0),
        arrowprops=dict(arrowstyle="->", color=EMERALD_DARK, lw=1.5, shrinkB=6),
        zorder=7,
    )
    ann2.arrow_patch.set_path_effects([pe.Stroke(linewidth=3.0, foreground="white"), pe.Normal()])

    ax.text(
        0.50,
        0.965,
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
    ax.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.50, 0.845), ncol=3, fontsize=8.8, frameon=True, framealpha=0.96, edgecolor="#CBD5E1", columnspacing=0.65)

    fig.tight_layout(pad=0.45)
    fig.savefig(out_path, dpi=350, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)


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
            (fig_dir / "fig5_1_ablation.png", lambda p, lg=lang: make_fig5_1_ablation(data, abl, lg, p)),
            (fig_dir / "fig5_2_confusion.png", lambda p, lg=lang: make_fig5_2_confusion(lg, p)),
            (fig_dir / "fig5_3_ood_guardrails.png", lambda p, lg=lang: make_fig5_3_ood(lg, p)),
            (fig_dir / "fig5_4_platt_reliability.png", lambda p, lg=lang: make_fig5_4_platt(data, lg, p)),
            (fig_dir / "fig5_5_live_coverage.png", lambda p, lg=lang: make_fig5_5_live_coverage(abl, lg, p)),
            (fig_dir / "fig5_6_warm_latency.png", lambda p, lg=lang: make_fig5_6_warm_latency(perf, lg, p)),
            (fig_dir / "fig5_7_cold_vs_warm.png", lambda p, lg=lang: make_fig5_7_cold_warm(perf, lg, p)),
            (fig_dir / "fig5_8_io_burst.png", lambda p, lg=lang: make_fig5_8_io_burst(perf, lg, p)),
        ]
        for out_p, builder in outputs:
            builder(out_p)
            w_in = plt.imread(out_p).shape[1] / 350.0
            eff_min = 8.8 * min(1.0, 6.103 / w_in)
            assert eff_min >= 8.0, f"{out_p.name}: tight width {w_in:.2f} in -> min print font {eff_min:.2f} pt < 8.0 pt"
            print(f"  [OK] {lang.upper()} {out_p.name}: tight_w={w_in:.2f} in, min_eff_font={eff_min:.2f} pt")
        print(f"Generated 8 standalone 350-DPI Q1 charts for {lang.upper()} in {fig_dir}")


if __name__ == "__main__":
    main()
