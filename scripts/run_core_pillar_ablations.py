#!/usr/bin/env python3
"""Run reproducible Core-Pillar Ablation & Live Safe-Abstention experiments for Chapter 5.

Experiments computed strictly from real repository datasets and production SymbolicRules /
HybridMLScorer weights (`data/models/neuro_symbolic_weights.json`):
  1. B6 (Symbolic 68 Rules, Lexical-Only — No SBERT) on N=18,000 ID held-out test set
     (plus factorized B6a no-title-SBERT and B6b no-content-alignment-SBERT).
  2. B7 (Neuro-Symbolic without Safe Abstention — forced non-abstaining verdicts, both
     hard reject-as-hallucination and MLR-best non-abstaining fallback) on N=18,000 ID
     and N=2,000 OOD i.i.d. hard-guardrail suite (Groups 1-5).
  3. Real-world Live 15-API (N=120) Risk-Coverage sweep, Non-Abstained Selective Accuracy,
     No-Abstain counterfactual false-accusation jump, and full 13-error / 14-abstention
     diagnostic breakdown from `data/cache/evaluation/pipeline_predictions.json`.

Output: `data/models/core_pillar_ablation_report.json`
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from scipy import stats as scipy_stats

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from integrity_checker.evaluation.baselines import evaluate_symbolic_record  # noqa: E402
from integrity_checker.evaluation.metrics import MetricsCalculator  # noqa: E402
from integrity_checker.logic.calibration import HybridMLScorer  # noqa: E402
from integrity_checker.logic.rules import SymbolicRules  # noqa: E402


def _load_train_module():
    spec = importlib.util.spec_from_file_location(
        "train_neuro_symbolic_model",
        REPO_ROOT / "scripts" / "train_neuro_symbolic_model.py",
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _mcnemar_exact_and_chi2(
    gold: list[str], pred_a: list[str], pred_b: list[str]
) -> dict[str, Any]:
    b_cnt = sum(1 for g, a, b in zip(gold, pred_a, pred_b, strict=True) if a == g and b != g)
    c_cnt = sum(1 for g, a, b in zip(gold, pred_a, pred_b, strict=True) if a != g and b == g)
    n_disc = b_cnt + c_cnt
    if n_disc == 0:
        chi2 = 0.0
        p_val = 1.0
    else:
        chi2 = ((abs(b_cnt - c_cnt) - 1.0) ** 2) / n_disc if abs(b_cnt - c_cnt) >= 1 else 0.0
        p_val = float(scipy_stats.chi2.sf(chi2, df=1))
    return {
        "a_only_correct": b_cnt,
        "b_only_correct": c_cnt,
        "chi2_cc": round(chi2, 2),
        "p_value": p_val,
    }


def _summarize_preds(
    gold: list[str], preds: list[str], train_mod: Any
) -> dict[str, Any]:
    m = MetricsCalculator.compute(gold, preds)
    per_class = train_mod._compute_per_class_metrics(m.confusion_matrix)
    ver_to_hal = m.confusion_matrix.get("verified", {}).get("suspected_hallucination", 0)
    hal_to_ver = m.confusion_matrix.get("suspected_hallucination", {}).get("verified", 0)
    non_hal_to_hal = sum(
        row.get("suspected_hallucination", 0)
        for gt_cls, row in m.confusion_matrix.items()
        if gt_cls != "suspected_hallucination"
    )
    errors = sum(1 for g, p in zip(gold, preds, strict=True) if g != p)
    return {
        "n": len(gold),
        "errors": errors,
        "accuracy": round(m.accuracy, 4),
        "macro_precision": round(m.precision, 4),
        "macro_recall": round(m.recall, 4),
        "macro_f1": round(m.macro_f1, 4),
        "ver_to_hal": ver_to_hal,
        "hal_to_ver": hal_to_ver,
        "false_hallucination_accusations": non_hal_to_hal,
        "per_class": per_class,
        "confusion_matrix": m.confusion_matrix,
    }


def _force_non_abstain_hard(item: dict[str, Any], pred: str) -> str:
    """Disable safe abstention by forcing UNRESOLVED into hard non-abstaining classification."""
    if pred != "unresolved":
        return pred
    has_cand = bool(item.get("has_candidate", True))
    if not has_cand:
        return "suspected_hallucination"
    # Partial candidate with low evidence -> hard metadata_error if moderate title, else hallucination
    t_max = max(
        float(item.get("title_sim_fuzzy", 0.0) or 0.0),
        float(item.get("title_sim_semantic", 0.0) or 0.0),
    )
    return "metadata_error" if t_max >= 0.70 else "suspected_hallucination"


def _force_non_abstain_mlr(
    item: dict[str, Any], pred: str, scorer: HybridMLScorer
) -> str:
    """Disable safe abstention by routing UNRESOLVED to highest-prob non-abstaining MLR class."""
    if pred != "unresolved":
        return pred
    probs = scorer.predict_proba(item, has_candidate=bool(item.get("has_candidate", True)))
    non_abs = {k: v for k, v in probs.items() if k != "unresolved"}
    return max(non_abs.items(), key=lambda kv: kv[1])[0]


def _load_snapshot_papers(train_mod: Any, db_path: Path, max_id: int | None = 159517):
    """Load the exact Nov-25 evaluation snapshot papers (id <= 159517 -> 129,137 rows)."""
    if max_id is None:
        return train_mod._load_db_papers_stratified(db_path, total_limit=120_000, seed=42)
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, title, authors, year, venue, doi, abstract
        FROM papers
        WHERE id <= ?
          AND title IS NOT NULL
          AND length(trim(title)) BETWEEN 15 AND 300
          AND authors IS NOT NULL
          AND length(trim(authors)) > 2
          AND year IS NOT NULL
          AND year BETWEEN 1950 AND 2026
        ORDER BY id ASC
        """,
        (max_id,),
    )
    rows = cur.fetchall()
    conn.close()

    parsed_rows = []
    seen_ids = set()
    for row in rows:
        parsed = train_mod._parse_paper_row(*row)
        if parsed is None or parsed["paper_id"] in seen_ids:
            continue
        seen_ids.add(parsed["paper_id"])
        parsed_rows.append(parsed)

    with_abs_pool, meta_only_pool, seen_titles = [], [], set()
    for parsed in parsed_rows:
        if not parsed["has_full_abstract"]:
            continue
        k = train_mod._normalize_title_key(parsed["title"])
        if not k or k in seen_titles:
            continue
        seen_titles.add(k)
        with_abs_pool.append(parsed)
    for parsed in parsed_rows:
        if parsed["has_full_abstract"]:
            continue
        k = train_mod._normalize_title_key(parsed["title"])
        if not k or k in seen_titles:
            continue
        seen_titles.add(k)
        meta_only_pool.append(parsed)

    import random

    rng = random.Random(42)
    rng.shuffle(with_abs_pool)
    rng.shuffle(meta_only_pool)
    selected_abs = with_abs_pool[: train_mod.FULL_ABSTRACT_QUOTA]
    selected_meta = meta_only_pool[: 120_000 - len(selected_abs)]
    return selected_abs, selected_meta


def _analyze_live_120() -> dict[str, Any]:
    pred_data = json.loads(
        (REPO_ROOT / "data/cache/evaluation/pipeline_predictions.json").read_text(encoding="utf-8")
    )
    err_data = json.loads(
        (REPO_ROOT / "data/cache/evaluation/pipeline_error_analysis.json").read_text(encoding="utf-8")
    )
    ids = sorted(pred_data["ground_truth"].keys())
    gts = [pred_data["ground_truth"][i] for i in ids]
    preds = [pred_data["predictions"][i] for i in ids]
    confs = [float(pred_data["confidences"][i]) for i in ids]
    metas = [pred_data["metadata"][i] for i in ids]

    # Risk-coverage sweep
    pairs = sorted(zip(confs, preds, gts, ids, strict=True), key=lambda x: x[0], reverse=True)
    rc_curve = []
    for cov in (0.50, 0.70, 0.80, 0.85, 0.8833, 0.90, 0.95, 1.00):
        k = max(1, int(round(cov * len(pairs))))
        top = pairs[:k]
        acc = sum(1 for _, p, g, _ in top if p == g) / k
        ver_to_hal = sum(
            1 for _, p, g, _ in top if g == "verified" and p == "suspected_hallucination"
        )
        rc_curve.append(
            {
                "target_coverage": cov,
                "n": k,
                "actual_coverage": round(k / len(pairs), 4),
                "selective_accuracy": round(acc, 4),
                "selective_risk": round(1.0 - acc, 4),
                "min_confidence": round(top[-1][0], 4),
                "ver_to_hal": ver_to_hal,
            }
        )

    # Class-level non-abstained selective accuracy
    non_abs = [(c, p, g, i) for c, p, g, i in zip(confs, preds, gts, ids, strict=True) if p != "unresolved"]
    non_abs_correct = sum(1 for _, p, g, _ in non_abs if p == g)

    # Abstention breakdown
    abstained = [
        (i, g, c, m.get("triggered_rules", []))
        for i, p, g, c, m in zip(ids, preds, gts, confs, metas, strict=True)
        if p == "unresolved"
    ]
    abstain_by_gt = dict(Counter(g for _, g, _, _ in abstained))
    abstain_by_rule = dict(Counter("+".join(r) for _, _, _, r in abstained))

    # No-abstain counterfactual (disable abstention -> force unresolved to suspected_hallucination)
    forced_preds = ["suspected_hallucination" if p == "unresolved" else p for p in preds]
    forced_correct = sum(1 for p, g in zip(forced_preds, gts, strict=True) if p == g)
    orig_correct = sum(1 for p, g in zip(preds, gts, strict=True) if p == g)
    orig_hal_fp = sum(
        1 for p, g in zip(preds, gts, strict=True) if g != "suspected_hallucination" and p == "suspected_hallucination"
    )
    forced_hal_fp = sum(
        1
        for p, g in zip(forced_preds, gts, strict=True)
        if g != "suspected_hallucination" and p == "suspected_hallucination"
    )
    orig_m = MetricsCalculator.compute(gts, preds)
    forced_m = MetricsCalculator.compute(gts, forced_preds)

    def _macro_f1(y_true: list[str], y_pred: list[str], labels: list[str]) -> float:
        f1s = []
        for c in labels:
            tp = sum(1 for t, pr in zip(y_true, y_pred, strict=True) if t == c and pr == c)
            fp = sum(1 for t, pr in zip(y_true, y_pred, strict=True) if t != c and pr == c)
            fn = sum(1 for t, pr in zip(y_true, y_pred, strict=True) if t == c and pr != c)
            prec = tp / (tp + fp) if (tp + fp) else 0.0
            rec = tp / (tp + fn) if (tp + fn) else 0.0
            f1s.append((2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0)
        return sum(f1s) / len(labels)

    labels_5 = sorted(set(gts) | set(preds))
    orig_f1_5 = _macro_f1(gts, preds, labels_5)
    forced_f1_5 = _macro_f1(gts, forced_preds, labels_5)

    # Structured error clusters
    clusters = Counter()
    cases = []
    for e in err_data:
        rules_e = e["metadata"].get("triggered_rules", [])
        if "R-RATE-LIMITED-ABSTAIN" in rules_e:
            cat = "rate_limited_safe_abstention"
        elif "R-NONEXISTENT-DOI" in rules_e:
            cat = "regional_doi_ra_miss"
        elif "R-CHIMERIC-DOI-MISMATCH" in rules_e:
            cat = "chimeric_doi_crossref_circuit_open"
        elif "R-VENUE-MISMATCH" in rules_e:
            cat = "software_pypi_vs_paper_year"
        else:
            cat = "vn_local_partial_title_collision"
        clusters[cat] += 1
        cases.append(
            {
                "id": e["citation_id"],
                "ground_truth": e["ground_truth"],
                "predicted": e["predicted"],
                "confidence": e["confidence"],
                "triggered_rules": rules_e,
                "category": cat,
                "crossref_status": e["metadata"].get("sources_failed", {}).get("crossref", "ok"),
                "parsed_title": e["metadata"].get("parsed_title"),
            }
        )

    return {
        "n": len(ids),
        "full_accuracy": round(orig_correct / len(ids), 4),
        "full_macro_f1": round(orig_f1_5, 4),
        "full_macro_f1_5class": round(orig_f1_5, 4),
        "full_macro_f1_4class": round(orig_m.macro_f1, 4),
        "non_abstained_n": len(non_abs),
        "non_abstained_coverage": round(len(non_abs) / len(ids), 4),
        "non_abstained_correct": non_abs_correct,
        "non_abstained_selective_accuracy": round(non_abs_correct / len(non_abs), 4),
        "abstained_n": len(abstained),
        "abstained_by_ground_truth": abstain_by_gt,
        "abstained_by_rules": abstain_by_rule,
        "risk_coverage_curve": rc_curve,
        "no_abstain_counterfactual": {
            "accuracy": round(forced_correct / len(ids), 4),
            "correct": forced_correct,
            "accuracy_drop_pp": round((forced_correct - orig_correct) / len(ids) * 100, 2),
            "macro_f1": round(forced_f1_5, 4),
            "macro_f1_5class": round(forced_f1_5, 4),
            "macro_f1_5class_drop_pp": round((forced_f1_5 - orig_f1_5) * 100, 2),
            "macro_f1_4class": round(forced_m.macro_f1, 4),
            "macro_f1_4class_drop_pp": round((forced_m.macro_f1 - orig_m.macro_f1) * 100, 2),
            "false_hallucination_accusations_before": orig_hal_fp,
            "false_hallucination_accusations_after": forced_hal_fp,
            "false_hallucination_increase": forced_hal_fp - orig_hal_fp,
            "false_hallucination_increase_pct": round(
                (forced_hal_fp - orig_hal_fp) / max(orig_hal_fp, 1) * 100, 1
            ),
            "legitimate_vn_laws_branded_hallucination": sum(
                1 for p, g in zip(forced_preds, gts, strict=True) if g == "resource" and p == "suspected_hallucination"
            ),
        },
        "error_clusters": dict(clusters),
        "error_cases": cases,
    }


def _analyze_live_dataset_run(pred_path: Path, dataset_path: Path) -> dict[str, Any]:
    """Compute full live selective-risk, Wilson CI, and counterfactual metrics for a prediction file."""
    import math

    pred_data = json.loads(pred_path.read_text(encoding="utf-8"))
    ds_list = json.loads(dataset_path.read_text(encoding="utf-8"))
    ds_map = {d["id"]: d for d in ds_list}
    ids = sorted(ds_map.keys())
    gts = [ds_map[i]["expected_label"] for i in ids]
    preds = [pred_data["predictions"][i] for i in ids]
    confs = [float(pred_data["confidences"][i]) for i in ids]
    n = len(ids)

    def _wilson(k: int, total: int, z: float = 1.959963984540054) -> list[float]:
        p = k / total
        den = 1.0 + z * z / total
        center = (p + z * z / (2.0 * total)) / den
        half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * total)) / total) / den
        return [round(center - half, 4), round(center + half, 4)]

    def _macro_f1(y_true: list[str], y_pred: list[str], labels: list[str]) -> float:
        f1s = []
        for c in labels:
            tp = sum(1 for t, pr in zip(y_true, y_pred, strict=True) if t == c and pr == c)
            fp = sum(1 for t, pr in zip(y_true, y_pred, strict=True) if t != c and pr == c)
            fn = sum(1 for t, pr in zip(y_true, y_pred, strict=True) if t == c and pr != c)
            prec = tp / (tp + fp) if (tp + fp) else 0.0
            rec = tp / (tp + fn) if (tp + fn) else 0.0
            f1s.append((2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0)
        return sum(f1s) / len(labels)

    labels_5 = ["metadata_error", "resource", "suspected_hallucination", "unresolved", "verified"]
    labels_4 = ["metadata_error", "suspected_hallucination", "unresolved", "verified"]
    sch_idx = [idx for idx, g in enumerate(gts) if g != "resource"]

    orig_correct = sum(1 for p, g in zip(preds, gts, strict=True) if p == g)
    f1_5 = _macro_f1(gts, preds, labels_5)
    f1_4 = _macro_f1([gts[i] for i in sch_idx], [preds[i] for i in sch_idx], labels_4)
    acc_4 = sum(1 for i in sch_idx if preds[i] == gts[i]) / len(sch_idx)

    pairs = sorted(zip(confs, preds, gts, ids, strict=True), key=lambda x: x[0], reverse=True)
    rc_curve = []
    for cov in (0.50, 0.70, 0.80, 0.85, 0.90, 0.95, 1.00):
        k = max(1, int(round(cov * n)))
        top = pairs[:k]
        acc = sum(1 for _, p, g, _ in top if p == g) / k
        v2h = sum(1 for _, p, g, _ in top if g == "verified" and p == "suspected_hallucination")
        rc_curve.append(
            {
                "target_coverage": cov,
                "n": k,
                "actual_coverage": round(k / n, 4),
                "selective_accuracy": round(acc, 4),
                "selective_risk": round(1.0 - acc, 4),
                "min_confidence": round(top[-1][0], 4),
                "ver_to_hal": v2h,
            }
        )

    non_abs = [(c, p, g, i) for c, p, g, i in zip(confs, preds, gts, ids, strict=True) if p != "unresolved"]
    non_abs_ok = sum(1 for _, p, g, _ in non_abs if p == g)
    abstained_gt = dict(Counter(g for p, g in zip(preds, gts, strict=True) if p == "unresolved"))

    forced = ["suspected_hallucination" if p == "unresolved" else p for p in preds]
    forced_ok = sum(1 for p, g in zip(forced, gts, strict=True) if p == g)
    forced_f1_5 = _macro_f1(gts, forced, labels_5)
    forced_f1_4 = _macro_f1([gts[i] for i in sch_idx], [forced[i] for i in sch_idx], labels_4)
    ver_hal = sum(1 for p, g in zip(preds, gts, strict=True) if g == "verified" and p == "suspected_hallucination")
    forced_ver_hal = sum(1 for p, g in zip(forced, gts, strict=True) if g == "verified" and p == "suspected_hallucination")
    fhal = sum(1 for p, g in zip(preds, gts, strict=True) if g != "suspected_hallucination" and p == "suspected_hallucination")
    forced_fhal = sum(1 for p, g in zip(forced, gts, strict=True) if g != "suspected_hallucination" and p == "suspected_hallucination")

    return {
        "n": n,
        "correct": orig_correct,
        "full_accuracy": round(orig_correct / n, 4),
        "accuracy_wilson_95ci": _wilson(orig_correct, n),
        "full_macro_f1_5class": round(f1_5, 4),
        "scholarly_4class_accuracy": round(acc_4, 4),
        "full_macro_f1_4class": round(f1_4, 4),
        "non_abstained_n": len(non_abs),
        "non_abstained_coverage": round(len(non_abs) / n, 4),
        "non_abstained_correct": non_abs_ok,
        "non_abstained_selective_accuracy": round(non_abs_ok / max(len(non_abs), 1), 4),
        "abstained_n": n - len(non_abs),
        "abstained_by_ground_truth": abstained_gt,
        "ver_to_hal": ver_hal,
        "false_hallucination_accusations": fhal,
        "risk_coverage_curve": rc_curve,
        "no_abstain_counterfactual": {
            "accuracy": round(forced_ok / n, 4),
            "correct": forced_ok,
            "accuracy_drop_pp": round((forced_ok - orig_correct) / n * 100, 2),
            "macro_f1_5class": round(forced_f1_5, 4),
            "macro_f1_5class_drop_pp": round((forced_f1_5 - f1_5) * 100, 2),
            "macro_f1_4class": round(forced_f1_4, 4),
            "macro_f1_4class_drop_pp": round((forced_f1_4 - f1_4) * 100, 2),
            "ver_to_hal_before": ver_hal,
            "ver_to_hal_after": forced_ver_hal,
            "false_hallucination_accusations_before": fhal,
            "false_hallucination_accusations_after": forced_fhal,
            "false_hallucination_increase": forced_fhal - fhal,
        },
    }


def _analyze_live_500_suite() -> dict[str, Any] | None:
    ds_500 = REPO_ROOT / "data/essays/end_to_end_live_500_benchmark.json"
    ds_100 = REPO_ROOT / "data/essays/end_to_end_live_100_final_blind.json"
    p_base = REPO_ROOT / "data/cache/evaluation/baseline_500/pipeline_predictions.json"
    p_r1 = REPO_ROOT / "data/cache/evaluation/optimized_r1_500/pipeline_predictions.json"
    p_r2 = REPO_ROOT / "data/cache/evaluation/optimized_r2_500/pipeline_predictions.json"
    p_b100 = REPO_ROOT / "data/cache/evaluation/final_blind_100/pipeline_predictions.json"
    if not (ds_500.exists() and p_base.exists() and p_r1.exists() and p_r2.exists()):
        return None
    out: dict[str, Any] = {
        "baseline_500": _analyze_live_dataset_run(p_base, ds_500),
        "round1_blind_500": _analyze_live_dataset_run(p_r1, ds_500),
        "round2_final_500": _analyze_live_dataset_run(p_r2, ds_500),
    }
    if ds_100.exists() and p_b100.exists():
        out["final_blind_100"] = _analyze_live_dataset_run(p_b100, ds_100)
    for tag, fname in (
        ("before_vs_r1_stats", "data/cache/evaluation/before_vs_after_r1_500.json"),
        ("before_vs_r2_stats", "data/cache/evaluation/before_vs_after_r2_500.json"),
    ):
        fp = REPO_ROOT / fname
        if fp.exists():
            out[tag] = json.loads(fp.read_text(encoding="utf-8"))
    return out


def main() -> None:
    live_only = "--live-only" in sys.argv
    t0 = time.time()
    print("[1/4] Analyzing Live 15-API (N=120 & N=500 + Final-Blind-100) predictions...")
    live_report = _analyze_live_120()
    live_500_report = _analyze_live_500_suite()
    print(
        f"  Live 120: full={live_report['full_accuracy']*100:.2f}% "
        f"(5-class F1={live_report['full_macro_f1_5class']*100:.2f}%, 4-class F1={live_report['full_macro_f1_4class']*100:.2f}%), "
        f"non-abstained ({live_report['non_abstained_n']}/120)={live_report['non_abstained_selective_accuracy']*100:.2f}%, "
        f"no-abstain={live_report['no_abstain_counterfactual']['accuracy']*100:.2f}% "
        f"(5-class F1={live_report['no_abstain_counterfactual']['macro_f1_5class']*100:.2f}%, "
        f"false hal: {live_report['no_abstain_counterfactual']['false_hallucination_accusations_before']}"
        f"->{live_report['no_abstain_counterfactual']['false_hallucination_accusations_after']})"
    )
    if live_500_report:
        r2 = live_500_report["round2_final_500"]
        b0 = live_500_report["baseline_500"]
        r1 = live_500_report["round1_blind_500"]
        print(
            f"  Live 500: Baseline={b0['full_accuracy']*100:.2f}% -> R1-Blind={r1['full_accuracy']*100:.2f}% "
            f"-> R2-Final={r2['full_accuracy']*100:.2f}% (5-class F1={r2['full_macro_f1_5class']*100:.2f}%, "
            f"SelAcc={r2['non_abstained_selective_accuracy']*100:.2f}%@{r2['non_abstained_coverage']*100:.1f}%, "
            f"ver->hal={r2['ver_to_hal']}, no-abstain false hal: {r2['no_abstain_counterfactual']['false_hallucination_accusations_before']}"
            f"->{r2['no_abstain_counterfactual']['false_hallucination_accusations_after']})"
        )
        if "final_blind_100" in live_500_report:
            fb = live_500_report["final_blind_100"]
            print(
                f"  Final-Blind-100: full={fb['full_accuracy']*100:.2f}% (F1={fb['full_macro_f1_5class']*100:.2f}%, "
                f"SelAcc={fb['non_abstained_selective_accuracy']*100:.2f}%@{fb['non_abstained_coverage']*100:.1f}%, "
                f"ver->hal={fb['ver_to_hal']}, false_hal={fb['false_hallucination_accusations']})"
            )
    out_path = REPO_ROOT / "data" / "models" / "core_pillar_ablation_report.json"
    if live_only and out_path.exists():
        existing = json.loads(out_path.read_text(encoding="utf-8"))
        existing["live_120_analysis"] = live_report
        if live_500_report:
            existing["live_500_analysis"] = live_500_report
        existing["live_updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        out_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Updated live_120_analysis in {out_path} in {time.time() - t0:.2f}s.")
        return

    train_mod = _load_train_module()
    scorer = HybridMLScorer.load_default()
    rules = SymbolicRules()

    print("[2/4] Rebuilding exact N=18,000 held-out ID test split (seed=42/303)...")
    db_path = REPO_ROOT / "data" / "local_papers.db"
    with_abs, meta_only = _load_snapshot_papers(train_mod, db_path, max_id=159517)
    _train_p, _val_p, test_papers, _leak = train_mod._partition_stratified_pools(with_abs, meta_only)
    test_data = train_mod.build_split_dataset(test_papers, split_name="test", seed=303)
    y_test = [r["true_label"] for r in test_data]

    print("[3/4] Running Proposed, B6 (No-SBERT Lexical-Only), B6a/B6b & B7 (No-Abstain) on N=18,000 ID...")
    preds_prop: list[str] = []
    preds_b6_no_sbert: list[str] = []
    preds_b6a_no_title_sbert: list[str] = []
    preds_b6b_no_content_sbert: list[str] = []
    preds_b7_hard: list[str] = []
    preds_b7_mlr: list[str] = []

    for item in test_data:
        _, out_prop = evaluate_symbolic_record(rules, item)
        p_prop = out_prop.label.value
        preds_prop.append(p_prop)

        # B6: disable ALL neural SBERT signals (title_sim_semantic + content_alignment_score/stance)
        item_no_sbert = dict(item)
        item_no_sbert["title_sim_semantic"] = 0.0
        item_no_sbert["content_alignment_score"] = 0.0
        item_no_sbert["content_alignment_confidence"] = ""
        item_no_sbert["content_is_aligned"] = False
        item_no_sbert["stance_label"] = ""
        _, out_b6 = evaluate_symbolic_record(rules, item_no_sbert)
        preds_b6_no_sbert.append(out_b6.label.value)

        # B6a: disable ONLY title_sim_semantic (keep content_alignment SBERT)
        item_no_ts = dict(item)
        item_no_ts["title_sim_semantic"] = 0.0
        _, out_b6a = evaluate_symbolic_record(rules, item_no_ts)
        preds_b6a_no_title_sbert.append(out_b6a.label.value)

        # B6b: disable ONLY content_alignment SBERT (keep title_sim_semantic)
        item_no_ca = dict(item)
        item_no_ca["content_alignment_score"] = 0.0
        item_no_ca["content_alignment_confidence"] = ""
        item_no_ca["content_is_aligned"] = False
        item_no_ca["stance_label"] = ""
        _, out_b6b = evaluate_symbolic_record(rules, item_no_ca)
        preds_b6b_no_content_sbert.append(out_b6b.label.value)

        # B7: disable Safe Abstention (both hard reject-as-hallucination and MLR non-abstaining fallback)
        preds_b7_hard.append(_force_non_abstain_hard(item, p_prop))
        preds_b7_mlr.append(_force_non_abstain_mlr(item, p_prop, scorer))

    id_results = {
        "proposed_reproduced": _summarize_preds(y_test, preds_prop, train_mod),
        "B6_symbolic_no_sbert_lexical_only": {
            **_summarize_preds(y_test, preds_b6_no_sbert, train_mod),
            "mcnemar_vs_proposed": _mcnemar_exact_and_chi2(y_test, preds_prop, preds_b6_no_sbert),
        },
        "B6a_symbolic_no_title_sbert": {
            **_summarize_preds(y_test, preds_b6a_no_title_sbert, train_mod),
            "mcnemar_vs_proposed": _mcnemar_exact_and_chi2(y_test, preds_prop, preds_b6a_no_title_sbert),
        },
        "B6b_symbolic_no_content_sbert": {
            **_summarize_preds(y_test, preds_b6b_no_content_sbert, train_mod),
            "mcnemar_vs_proposed": _mcnemar_exact_and_chi2(y_test, preds_prop, preds_b6b_no_content_sbert),
        },
        "B7_no_safe_abstention_hard": {
            **_summarize_preds(y_test, preds_b7_hard, train_mod),
            "mcnemar_vs_proposed": _mcnemar_exact_and_chi2(y_test, preds_prop, preds_b7_hard),
        },
        "B7_no_safe_abstention_mlr_fallback": {
            **_summarize_preds(y_test, preds_b7_mlr, train_mod),
            "mcnemar_vs_proposed": _mcnemar_exact_and_chi2(y_test, preds_prop, preds_b7_mlr),
        },
    }

    for k, v in id_results.items():
        print(
            f"  ID {k:36s}: acc={v['accuracy']*100:6.2f}%, macro_f1={v['macro_f1']*100:6.2f}%, "
            f"err={v['errors']:5d}, ver->hal={v['ver_to_hal']}, false_hal={v['false_hallucination_accusations']}"
        )

    print("[4/4] Running OOD Safe-Abstention & No-SBERT Ablations on N=2,000 i.i.d. (Groups 1-5)...")
    # Build exact OOD Groups 1-5 specs by calling train_mod helpers
    import random

    rng = random.Random(707)
    fuzzy = train_mod.FuzzyMatcher()
    venue_norm = train_mod.VenueNormalizer()
    n_per_cat = 400
    n_pool = len(test_papers)
    raw_ood_specs: list[dict[str, Any]] = []
    cited_t, cand_t = [], []

    # Group 1: Retracted
    for i in range(n_per_cat):
        p = test_papers[i % n_pool]
        doi_str = p["doi"] or f"10.18653/v1/{p['year']}.acl-main.{1000 + i}"
        raw_ood_specs.append({
            "id": f"ood_retracted_{i:04d}", "category": "retracted_papers",
            "true_label": "metadata_error", "cited_title": p["title"], "cand_title": p["title"],
            "cited_authors": list(p["authors"]), "cand_authors": list(p["authors"]),
            "cited_year": int(p["year"]), "cand_year": int(p["year"]), "year_distance": 0,
            "cited_venue": p["venue"], "cand_venue": p["venue"], "cand_doi": doi_str, "cited_doi": doi_str,
            "doi_exact_match": True, "source_consensus": rng.choice([2, 3]), "has_candidate": True,
            "is_retracted": True, "url_status": "alive", "url_status_code": 200,
        })
        cited_t.append(p["title"])
        cand_t.append(p["title"])

    # Group 2: Chimeric DOIs
    for i in range(n_per_cat):
        p1 = test_papers[(400 + i) % n_pool]
        p3 = test_papers[(900 + i) % n_pool]
        c_title = train_mod._make_spliced_academic_title(p1, p3, rng)
        cited_words = train_mod._content_word_set(f"{c_title} {p3['venue']}")
        p2 = test_papers[(1400 + i) % n_pool]
        for step in range(1, 80):
            cand_p = test_papers[(1400 + i + step * 17) % n_pool]
            if len(train_mod._content_word_set(cand_p["title"]) & cited_words) == 0:
                p2 = cand_p
                break
        c_authors = train_mod._pick_non_overlapping_scholar_authors(test_papers, 400 + i, p2["authors"], count=2)
        doi_str = p2["doi"] or f"10.18653/v1/{p2['year']}.emnlp-main.{2000 + i}"
        yd = i % 3
        raw_ood_specs.append({
            "id": f"ood_chimeric_doi_{i:04d}", "category": "chimeric_spliced_dois",
            "true_label": "suspected_hallucination", "cited_title": c_title, "cand_title": p2["title"],
            "cited_authors": c_authors, "cand_authors": list(p2["authors"]),
            "cited_year": train_mod._perturb_year_bounded(int(p2["year"]), yd), "cand_year": int(p2["year"]),
            "year_distance": yd, "cited_venue": p3["venue"], "cand_venue": p2["venue"],
            "cand_doi": doi_str, "cited_doi": doi_str, "doi_exact_match": True,
            "source_consensus": 1, "has_candidate": True, "is_retracted": False,
            "url_status": "alive", "url_status_code": 200,
        })
        cited_t.append(c_title)
        cand_t.append(p2["title"])

    # Group 3: Fake URLs
    fake_urls = (
        "https://example.com/papers/article-{i}.pdf",
        "https://fake-academic-portal.org/proceedings/{i}",
        "https://research-archive.invalid/doc/{i}",
        "http://localhost:8080/publications/{i}.pdf",
    )
    for i in range(n_per_cat):
        p = test_papers[(2000 + i) % n_pool]
        other_p = test_papers[(2500 + i) % n_pool]
        c_title = p["title"] if (i % 2 == 0) else train_mod._corrupt_title_moderate(p["title"], other_p["title"], rng)
        yd = i % 2
        raw_ood_specs.append({
            "id": f"ood_fake_url_{i:04d}", "category": "fake_placeholder_urls",
            "true_label": "suspected_hallucination", "cited_title": c_title, "cand_title": p["title"],
            "cited_authors": [p["authors"][0]], "cand_authors": list(p["authors"]),
            "cited_year": train_mod._perturb_year_bounded(int(p["year"]), yd), "cand_year": int(p["year"]),
            "year_distance": yd, "cited_venue": p["venue"], "cand_venue": p["venue"],
            "cand_doi": None, "cited_doi": None, "cited_url": fake_urls[i % len(fake_urls)].format(i=1000 + i),
            "doi_exact_match": False, "source_consensus": 1, "has_candidate": True, "is_retracted": False,
            "url_status": "fake_domain", "url_status_code": None,
        })
        cited_t.append(c_title)
        cand_t.append(p["title"])

    # Group 4: Regional DOIs no CSL
    regional_prefixes = ("10.11499/sicejl", "10.5391/jkiis", "10.13336/j.1003", "10.1400/medra")
    for i in range(n_per_cat):
        p = test_papers[(3000 + i) % n_pool]
        reg_doi = f"{regional_prefixes[i % len(regional_prefixes)]}.{p['year']}.{4000 + i}"
        raw_ood_specs.append({
            "id": f"ood_regional_doi_{i:04d}", "category": "regional_dois_no_csl",
            "true_label": "unresolved", "cited_title": p["title"], "cand_title": p["title"],
            "cited_authors": list(p["authors"][:2]), "cand_authors": list(p["authors"]),
            "cited_year": int(p["year"]), "cand_year": int(p["year"]), "year_distance": 999,
            "cited_venue": p["venue"], "cand_venue": p["venue"], "cand_doi": None, "cited_doi": reg_doi,
            "doi_exact_match": False, "source_consensus": 0, "has_candidate": False,
            "doi_ra_status": "registered_no_csl", "api_exhausted": False, "is_retracted": False,
            "url_status": None, "url_status_code": None,
        })
        cited_t.append(p["title"])
        cand_t.append(p["title"])

    # Group 5: HTTP 429 API Exhaustion
    for i in range(n_per_cat):
        p = test_papers[(3600 + i) % n_pool]
        raw_ood_specs.append({
            "id": f"ood_rate_limit_{i:04d}", "category": "api_429_exhaustion",
            "true_label": "unresolved", "cited_title": p["title"], "cand_title": p["title"],
            "cited_authors": list(p["authors"][:2]), "cand_authors": list(p["authors"]),
            "cited_year": int(p["year"]), "cand_year": int(p["year"]), "year_distance": 999,
            "cited_venue": p["venue"], "cand_venue": p["venue"], "cand_doi": None, "cited_doi": None,
            "doi_exact_match": False, "source_consensus": 0, "has_candidate": False,
            "doi_ra_status": "", "api_exhausted": True, "is_retracted": False,
            "url_status": None, "url_status_code": None,
        })
        cited_t.append(p["title"])
        cand_t.append(p["title"])

    # Compute real SBERT + lexical features on OOD (exact same pipeline as train_neuro_symbolic_model.py)
    import numpy as np

    ood_embs = train_mod._encode_texts_fast(cited_t + cand_t, batch_size=256)
    n_ood = len(raw_ood_specs)
    ood_title_sems = np.sum(ood_embs[:n_ood] * ood_embs[n_ood:], axis=1)
    ood_records: list[dict[str, Any]] = []
    for idx_o, spec in enumerate(raw_ood_specs):
        has_c = spec["has_candidate"]
        if has_c:
            tf = float(
                train_mod.FeatureCalculator.compute_title_similarity(
                    spec["cited_title"],
                    spec["cand_title"],
                    fuzzy=fuzzy,
                    is_raw_fallback=False,
                )
            )
            ts = max(0.0, min(1.0, float(ood_title_sems[idx_o])))
            aj = float(train_mod.author_match_score(spec["cited_authors"], spec["cand_authors"]))
            vs = float(venue_norm.similarity(spec["cited_venue"], spec["cand_venue"]))
        else:
            tf, ts, aj, vs = 0.0, 0.0, 0.0, 0.0
        rec = dict(spec)
        rec.update({
            "title_sim_fuzzy": round(tf, 4),
            "title_sim_semantic": round(ts, 4),
            "author_jaccard": round(aj, 4),
            "venue_sim": round(vs, 4),
            "content_alignment_score": 0.0,
            "content_alignment_confidence": "",
            "content_is_aligned": False,
            "stance_label": "",
            "context_source": "",
            "has_abstract": False,
            "crossref_matched": bool(has_c and (spec.get("cand_doi") or spec["doi_exact_match"])),
        })
        ood_records.append(rec)

    y_ood = [r["true_label"] for r in ood_records]
    ood_prop, ood_b6, ood_b7_hard, ood_b7_mlr = [], [], [], []
    for rec in ood_records:
        _, out_p = evaluate_symbolic_record(rules, rec)
        p_lbl = out_p.label.value
        ood_prop.append(p_lbl)

        rec_ns = dict(rec)
        rec_ns["title_sim_semantic"] = 0.0
        _, out_ns = evaluate_symbolic_record(rules, rec_ns)
        ood_b6.append(out_ns.label.value)

        ood_b7_hard.append(_force_non_abstain_hard(rec, p_lbl))
        ood_b7_mlr.append(_force_non_abstain_mlr(rec, p_lbl, scorer))

    ood_results = {
        "n_iid": len(ood_records),
        "proposed": _summarize_preds(y_ood, ood_prop, train_mod),
        "B6_symbolic_no_sbert": {
            **_summarize_preds(y_ood, ood_b6, train_mod),
            "mcnemar_vs_proposed": _mcnemar_exact_and_chi2(y_ood, ood_prop, ood_b6),
        },
        "B7_no_safe_abstention_hard": {
            **_summarize_preds(y_ood, ood_b7_hard, train_mod),
            "mcnemar_vs_proposed": _mcnemar_exact_and_chi2(y_ood, ood_prop, ood_b7_hard),
        },
        "B7_no_safe_abstention_mlr_fallback": {
            **_summarize_preds(y_ood, ood_b7_mlr, train_mod),
            "mcnemar_vs_proposed": _mcnemar_exact_and_chi2(y_ood, ood_prop, ood_b7_mlr),
        },
    }
    for k in ("proposed", "B6_symbolic_no_sbert", "B7_no_safe_abstention_hard", "B7_no_safe_abstention_mlr_fallback"):
        v = ood_results[k]
        print(
            f"  OOD {k:35s}: acc={v['accuracy']*100:6.2f}%, err={v['errors']:4d}, "
            f"false_hal={v['false_hallucination_accusations']}"
        )

    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_seconds": round(time.time() - t0, 2),
        "id_18k_ablations": id_results,
        "ood_2000_iid_ablations": ood_results,
        "live_120_analysis": live_report,
        "live_500_analysis": live_500_report,
    }
    out_path = REPO_ROOT / "data" / "models" / "core_pillar_ablation_report.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved {out_path} in {out['elapsed_seconds']}s.")


if __name__ == "__main__":
    main()
