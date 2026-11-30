#!/usr/bin/env python3
"""Statistical evaluation & Before-vs-After comparison for the N=500 Live 15-API Benchmark.

Computes exact metrics across:
  - Combined Live Benchmark (N = 500)
  - Diagnostic v1 Split (N = 120: E2E-001..E2E-120)
  - Blind Held-Out Wild v2 Split (N = 380: E2E-121..E2E-500)

Includes:
  - 5-class & 4-class Accuracy, Macro-Precision, Macro-Recall, Macro-F1, Per-Class breakdown
  - Exact 95% Wilson confidence intervals
  - Continuity-corrected McNemar's test + Paired Bootstrap (B=2,000) for Before vs. After
  - Live ECE, Brier Score, Selective Risk-Coverage Curve, Symbolic Non-Abstained Accuracy,
    and No-Abstain Counterfactual false-accusation audit
  - Per-domain (6 domains) and per-style (7 styles) breakdowns
  - `--blind-summary-only` mode to prevent peeking at individual Blind-380 errors prior to optimization.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from scipy import stats as scipy_stats

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from integrity_checker.logic.calibration import CalibrationCalculator  # noqa: E402

CANONICAL_5: tuple[str, ...] = (
    "verified",
    "metadata_error",
    "suspected_hallucination",
    "unresolved",
    "resource",
)
SCHOLARLY_4: tuple[str, ...] = (
    "verified",
    "metadata_error",
    "suspected_hallucination",
    "unresolved",
)


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float, float]:
    if n <= 0:
        return 0.0, 0.0, 0.0
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return round(p, 6), round(max(0.0, center - half), 6), round(min(1.0, center + half), 6)


def compute_metrics(y_true: list[str], y_pred: list[str], labels: tuple[str, ...]) -> dict[str, Any]:
    n = len(y_true)
    correct = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == p)
    acc, lo, hi = wilson_ci(correct, n)
    cm = {t: {p: 0 for p in labels} for t in labels}
    for t, p in zip(y_true, y_pred, strict=True):
        if t in cm and p in cm[t]:
            cm[t][p] += 1
    per_class: dict[str, dict[str, Any]] = {}
    for lbl in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lbl and p == lbl)
        fp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t != lbl and p == lbl)
        fn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lbl and p != lbl)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        sup = sum(1 for t in y_true if t == lbl)
        per_class[lbl] = {
            "precision": round(prec, 6),
            "recall": round(rec, 6),
            "f1": round(f1, 6),
            "support": sup,
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
    active = [lbl for lbl in labels if per_class[lbl]["support"] > 0 or (per_class[lbl]["tp"] + per_class[lbl]["fp"]) > 0]
    mp = sum(per_class[lbl]["precision"] for lbl in active) / len(active) if active else 0.0
    mr = sum(per_class[lbl]["recall"] for lbl in active) / len(active) if active else 0.0
    mf1 = sum(per_class[lbl]["f1"] for lbl in active) / len(active) if active else 0.0
    ver_to_hal = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == "verified" and p == "suspected_hallucination")
    hal_to_ver = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == "suspected_hallucination" and p == "verified")
    false_hal = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t != "suspected_hallucination" and p == "suspected_hallucination")
    return {
        "n": n,
        "correct": correct,
        "errors": n - correct,
        "accuracy": acc,
        "accuracy_ci95": [lo, hi],
        "macro_precision": round(mp, 6),
        "macro_recall": round(mr, 6),
        "macro_f1": round(mf1, 6),
        "ver_to_hal": ver_to_hal,
        "hal_to_ver": hal_to_ver,
        "false_hallucination_accusations": false_hal,
        "per_class": per_class,
        "confusion_matrix": cm,
    }


def _force_no_abstain_pred(pred: str, meta: dict[str, Any]) -> str:
    if pred != "unresolved":
        return pred
    # Mirror B7 hard non-abstaining counterfactual: unresolved without candidate -> hallucination
    succ = meta.get("sources_succeeded") or []
    return "metadata_error" if succ else "suspected_hallucination"


def analyze_single_run(
    dataset: list[dict[str, Any]],
    pred_payload: dict[str, Any],
    *,
    split_filter: str | None = None,
) -> dict[str, Any]:
    preds_map = pred_payload["predictions"]
    confs_map = pred_payload["confidences"]
    meta_map = pred_payload["metadata"]

    subset = [x for x in dataset if split_filter is None or x.get("split") == split_filter]
    ids = [x["id"] for x in subset]
    y_true = [x["expected_label"] for x in subset]
    y_pred = [preds_map[cid] for cid in ids]
    confs = [float(confs_map[cid]) for cid in ids]
    metas = [meta_map[cid] for cid in ids]

    m5 = compute_metrics(y_true, y_pred, CANONICAL_5)
    sch_idx = [i for i, t in enumerate(y_true) if t != "resource"]
    m4 = compute_metrics([y_true[i] for i in sch_idx], [y_pred[i] for i in sch_idx], SCHOLARLY_4)

    # Calibration
    cal_pairs = [(c, 1 if t == p else 0) for c, t, p in zip(confs, y_true, y_pred, strict=True)]
    cal = CalibrationCalculator.compute(cal_pairs).to_dict()

    # Non-abstained selective accuracy & risk-coverage curve
    non_abs_idx = [i for i, p in enumerate(y_pred) if p != "unresolved"]
    abs_idx = [i for i, p in enumerate(y_pred) if p == "unresolved"]
    non_abs_correct = sum(1 for i in non_abs_idx if y_true[i] == y_pred[i])
    non_abs_acc, na_lo, na_hi = wilson_ci(non_abs_correct, len(non_abs_idx))
    non_abs_cov = round(len(non_abs_idx) / len(ids), 6) if ids else 0.0

    # Spearman rho within non-abstained verdicts
    if len(non_abs_idx) >= 3:
        na_confs = [confs[i] for i in non_abs_idx]
        na_ok = [1 if y_true[i] == y_pred[i] else 0 for i in non_abs_idx]
        rho_res = scipy_stats.spearmanr(na_confs, na_ok)
        na_spearman = round(float(rho_res.statistic), 4) if not math.isnan(float(rho_res.statistic)) else 0.0
    else:
        na_spearman = 0.0

    # Risk-coverage curve (sorted by confidence descending, tie-broken deterministically by id)
    order = sorted(range(len(ids)), key=lambda i: (-confs[i], ids[i]))
    rc_curve = []
    targets = [0.50, 0.70, 0.80, 0.85, non_abs_cov, 0.90, 0.95, 1.00]
    seen_k: set[int] = set()
    for tc in sorted(set(round(t, 4) for t in targets)):
        k = max(1, min(len(ids), int(round(tc * len(ids)))))
        if k in seen_k:
            continue
        seen_k.add(k)
        top = order[:k]
        ok = sum(1 for i in top if y_true[i] == y_pred[i])
        v2h = sum(1 for i in top if y_true[i] == "verified" and y_pred[i] == "suspected_hallucination")
        rc_curve.append({
            "target_coverage": round(tc, 4),
            "n": k,
            "actual_coverage": round(k / len(ids), 4),
            "selective_accuracy": round(ok / k, 4),
            "selective_risk": round(1.0 - ok / k, 4),
            "min_confidence": round(confs[top[-1]], 4),
            "ver_to_hal": v2h,
        })

    # No-abstain counterfactual
    y_no_abs = [_force_no_abstain_pred(p, m) for p, m in zip(y_pred, metas, strict=True)]
    m5_no_abs = compute_metrics(y_true, y_no_abs, CANONICAL_5)
    m4_no_abs = compute_metrics([y_true[i] for i in sch_idx], [y_no_abs[i] for i in sch_idx], SCHOLARLY_4)

    # Per-domain & per-style
    per_domain = {}
    for d in sorted({x["domain"] for x in subset}):
        di = [i for i, x in enumerate(subset) if x["domain"] == d]
        dm = compute_metrics([y_true[i] for i in di], [y_pred[i] for i in di], CANONICAL_5)
        per_domain[d] = {
            "n": dm["n"], "correct": dm["correct"], "accuracy": dm["accuracy"],
            "accuracy_ci95": dm["accuracy_ci95"], "macro_f1": dm["macro_f1"],
        }

    per_style = {}
    for s in sorted({x["style"] for x in subset}):
        si = [i for i, x in enumerate(subset) if x["style"] == s]
        sm = compute_metrics([y_true[i] for i in si], [y_pred[i] for i in si], CANONICAL_5)
        per_style[s] = {
            "n": sm["n"], "correct": sm["correct"], "accuracy": sm["accuracy"],
            "accuracy_ci95": sm["accuracy_ci95"], "macro_f1": sm["macro_f1"],
        }

    # Infrastructure telemetry
    cr_429 = sum(1 for m in metas if "429" in str((m.get("sources_failed") or {}).get("crossref", "")))
    cr_open = sum(1 for m in metas if "circuit_open" in str((m.get("sources_failed") or {}).get("crossref", "")))
    abs_rules = Counter("+".join(metas[i].get("triggered_rules") or []) for i in abs_idx)
    abs_gt = Counter(y_true[i] for i in abs_idx)
    err_subtypes = Counter(
        f"{subset[i]['error_subtype']} ({y_true[i]}->{y_pred[i]})"
        for i in range(len(ids))
        if y_true[i] != y_pred[i]
    )

    return {
        "split": split_filter or "all",
        "metrics_5class": m5,
        "metrics_4class_scholarly": m4,
        "calibration": {
            "ece": round(float(cal["ece"]), 4),
            "brier": round(float(cal.get("brier", cal.get("brier_score", 0.0))), 4),
        },
        "selective_abstention": {
            "abstained_n": len(abs_idx),
            "non_abstained_n": len(non_abs_idx),
            "non_abstained_coverage": non_abs_cov,
            "non_abstained_correct": non_abs_correct,
            "non_abstained_selective_accuracy": non_abs_acc,
            "non_abstained_selective_accuracy_ci95": [na_lo, na_hi],
            "non_abstained_spearman_rho": na_spearman,
            "abstained_by_ground_truth": dict(abs_gt),
            "abstained_by_rules": dict(abs_rules),
            "risk_coverage_curve": rc_curve,
        },
        "no_abstain_counterfactual": {
            "accuracy": m5_no_abs["accuracy"],
            "correct": m5_no_abs["correct"],
            "accuracy_drop_pp": round((m5_no_abs["accuracy"] - m5["accuracy"]) * 100.0, 2),
            "macro_f1_5class": m5_no_abs["macro_f1"],
            "macro_f1_5class_drop_pp": round((m5_no_abs["macro_f1"] - m5["macro_f1"]) * 100.0, 2),
            "macro_f1_4class": m4_no_abs["macro_f1"],
            "macro_f1_4class_drop_pp": round((m4_no_abs["macro_f1"] - m4["macro_f1"]) * 100.0, 2),
            "false_hallucination_before": m5["false_hallucination_accusations"],
            "false_hallucination_after": m5_no_abs["false_hallucination_accusations"],
            "false_hallucination_increase": (
                m5_no_abs["false_hallucination_accusations"] - m5["false_hallucination_accusations"]
            ),
            "legitimate_vn_laws_branded_hallucination": sum(
                1
                for i in range(len(ids))
                if subset[i]["domain"] == "Vietnamese Legal Statutes"
                and y_true[i] == "resource"
                and y_no_abs[i] == "suspected_hallucination"
            ),
        },
        "infra_telemetry": {
            "crossref_429_count": cr_429,
            "crossref_circuit_open_count": cr_open,
        },
        "per_domain": per_domain,
        "per_style": per_style,
        "error_subtype_summary": dict(err_subtypes.most_common()),
    }


def compare_before_after(
    dataset: list[dict[str, Any]],
    before_payload: dict[str, Any],
    after_payload: dict[str, Any],
    *,
    split_filter: str | None = None,
    n_boot: int = 2000,
) -> dict[str, Any]:
    subset = [x for x in dataset if split_filter is None or x.get("split") == split_filter]
    ids = [x["id"] for x in subset]
    yt = [x["expected_label"] for x in subset]
    pb = [before_payload["predictions"][cid] for cid in ids]
    pa = [after_payload["predictions"][cid] for cid in ids]

    n11 = sum(1 for g, a, b in zip(yt, pa, pb, strict=True) if a == g and b == g)
    n10 = sum(1 for g, a, b in zip(yt, pa, pb, strict=True) if a == g and b != g)  # fixed
    n01 = sum(1 for g, a, b in zip(yt, pa, pb, strict=True) if a != g and b == g)  # regressed
    n00 = sum(1 for g, a, b in zip(yt, pa, pb, strict=True) if a != g and b != g)

    n_disc = n10 + n01
    if n_disc == 0:
        chi2_cc, p_chi2, p_exact = 0.0, 1.0, 1.0
    else:
        chi2_cc = ((abs(n10 - n01) - 1.0) ** 2) / n_disc if abs(n10 - n01) >= 1 else 0.0
        p_chi2 = float(scipy_stats.chi2.sf(chi2_cc, df=1))
        p_exact = float(scipy_stats.binomtest(n10, n_disc, 0.5).pvalue)

    rng = random.Random(42)
    n = len(ids)
    d_accs: list[float] = []
    d_f1s: list[float] = []
    for _ in range(n_boot):
        idxs = [rng.randrange(n) for _ in range(n)]
        bt = [yt[i] for i in idxs]
        bb = [pb[i] for i in idxs]
        ba = [pa[i] for i in idxs]
        mb = compute_metrics(bt, bb, CANONICAL_5)
        ma = compute_metrics(bt, ba, CANONICAL_5)
        d_accs.append(ma["accuracy"] - mb["accuracy"])
        d_f1s.append(ma["macro_f1"] - mb["macro_f1"])
    d_accs.sort()
    d_f1s.sort()
    lo_i = int(0.025 * n_boot)
    hi_i = int(0.975 * n_boot)
    p_boot_acc = (sum(1 for d in d_accs if d <= 0.0) + 1.0) / (n_boot + 1.0)
    p_boot_f1 = (sum(1 for d in d_f1s if d <= 0.0) + 1.0) / (n_boot + 1.0)

    mb_full = compute_metrics(yt, pb, CANONICAL_5)
    ma_full = compute_metrics(yt, pa, CANONICAL_5)
    return {
        "split": split_filter or "all",
        "n": n,
        "before_accuracy": mb_full["accuracy"],
        "after_accuracy": ma_full["accuracy"],
        "delta_accuracy_pp": round((ma_full["accuracy"] - mb_full["accuracy"]) * 100.0, 2),
        "delta_accuracy_ci95_pp": [round(d_accs[lo_i] * 100.0, 2), round(d_accs[hi_i] * 100.0, 2)],
        "before_macro_f1": mb_full["macro_f1"],
        "after_macro_f1": ma_full["macro_f1"],
        "delta_macro_f1_pp": round((ma_full["macro_f1"] - mb_full["macro_f1"]) * 100.0, 2),
        "delta_macro_f1_ci95_pp": [round(d_f1s[lo_i] * 100.0, 2), round(d_f1s[hi_i] * 100.0, 2)],
        "mcnemar": {
            "n11_both_correct": n11,
            "n10_fixed": n10,
            "n01_regressed": n01,
            "n00_both_wrong": n00,
            "chi2_cc": round(chi2_cc, 4),
            "p_value_chi2": p_chi2,
            "p_value_exact_binomial": p_exact,
        },
        "paired_bootstrap": {
            "n_boot": n_boot,
            "one_sided_p_acc": round(p_boot_acc, 6),
            "one_sided_p_f1": round(p_boot_f1, 6),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=REPO_ROOT / "data/essays/end_to_end_live_500_benchmark.json")
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--blind-summary-only", action="store_true")
    args = parser.parse_args()

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    before_p = json.loads(args.before.read_text(encoding="utf-8"))
    report: dict[str, Any] = {
        "before": {
            "all_500": analyze_single_run(dataset, before_p, split_filter=None),
            "diagnostic_120": analyze_single_run(dataset, before_p, split_filter="diagnostic_v1"),
            "blind_380": analyze_single_run(dataset, before_p, split_filter="blind_heldout_v2"),
        }
    }
    if args.blind_summary_only:
        # Strip per-subtype error breakdown on blind_380 & all_500 to guarantee zero peaking!
        for k in ("all_500", "blind_380"):
            report["before"][k].pop("error_subtype_summary", None)

    if args.after is not None:
        after_p = json.loads(args.after.read_text(encoding="utf-8"))
        report["after"] = {
            "all_500": analyze_single_run(dataset, after_p, split_filter=None),
            "diagnostic_120": analyze_single_run(dataset, after_p, split_filter="diagnostic_v1"),
            "blind_380": analyze_single_run(dataset, after_p, split_filter="blind_heldout_v2"),
        }
        report["comparison"] = {
            "all_500": compare_before_after(dataset, before_p, after_p, split_filter=None),
            "diagnostic_120": compare_before_after(dataset, before_p, after_p, split_filter="diagnostic_v1"),
            "blind_380": compare_before_after(dataset, before_p, after_p, split_filter="blind_heldout_v2"),
        }

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    for stage in ("before", "after"):
        if stage not in report:
            continue
        print(f"\n==================== {stage.upper()} ====================")
        for sp_name, data in report[stage].items():
            m5 = data["metrics_5class"]
            sel = data["selective_abstention"]
            cal = data["calibration"]
            inf = data["infra_telemetry"]
            print(
                f"  [{sp_name:14s}] Acc={m5['accuracy']*100:6.2f}% "
                f"95%CI=[{m5['accuracy_ci95'][0]*100:5.2f}%,{m5['accuracy_ci95'][1]*100:5.2f}%] "
                f"({m5['correct']}/{m5['n']}) | Macro-F1={m5['macro_f1']*100:6.2f}% | "
                f"SelAcc={sel['non_abstained_selective_accuracy']*100:6.2f}%@{sel['non_abstained_coverage']*100:5.1f}% | "
                f"ECE={cal['ece']:.4f} Brier={cal['brier']:.4f} | "
                f"ver->hal={m5['ver_to_hal']} false_hal={m5['false_hallucination_accusations']} | "
                f"CR_429={inf['crossref_429_count']} CR_open={inf['crossref_circuit_open_count']}"
            )
    if "comparison" in report:
        print("\n==================== BEFORE vs AFTER ====================")
        for sp_name, cmp in report["comparison"].items():
            mc = cmp["mcnemar"]
            print(
                f"  [{sp_name:14s}] dAcc={cmp['delta_accuracy_pp']:+.2f} pp {cmp['delta_accuracy_ci95_pp']} | "
                f"dF1={cmp['delta_macro_f1_pp']:+.2f} pp {cmp['delta_macro_f1_ci95_pp']} | "
                f"fixed={mc['n10_fixed']} regressed={mc['n01_regressed']} | "
                f"McNemar chi2={mc['chi2_cc']:.2f} p={mc['p_value_exact_binomial']:.3e}"
            )


if __name__ == "__main__":
    main()
