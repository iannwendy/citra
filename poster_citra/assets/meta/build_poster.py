#!/usr/bin/env python3
import re
import sys
from pathlib import Path


def replace_section_inner(doc: str, sec: str, new_inner: str) -> str:
    m = re.search(rf'(<div\b[^>]*\bdata-section="{re.escape(sec)}"[^>]*>)', doc)
    if not m:
        raise ValueError(f"section not found: {sec}")
    start = m.start()
    open_end = m.end()
    i, depth = start, 0
    while i < len(doc):
        o, c = doc.find("<div", i), doc.find("</div>", i)
        if c == -1:
            raise ValueError(f"unclosed section: {sec}")
        if o != -1 and o < c:
            depth += 1
            i = o + 4
        else:
            depth -= 1
            if depth == 0:
                return doc[:open_end] + "\n" + new_inner + "\n      " + doc[c:]
            i = c + len("</div>")
    raise ValueError(f"could not close section: {sec}")


target = Path(sys.argv[1])
html = target.read_text(encoding="utf-8")

# Drop unused contribution from PLAYLIST
html = re.sub(r'"contribution"\s*,?\s*', "", html)

# Col 0: Problem (FULL) + Motivation (FULL, reflowed tail to clear widow with same height)
html = replace_section_inner(
    html,
    "problem",
    """        <h2>Problem <button class="listen-btn" data-section="problem">Listen</button></h2>
        <div class="p-banner">
          <span class="tag">Core Gap</span>
          <span>LLMs fabricate <strong>non-existent papers, retracted articles, and chimeric DOIs</strong>.</span>
        </div>
        <p>Stylometric detectors never query registries, while pure ML matchers miss provenance rules and misflag HTTP 429 outages as fraud.</p>""",
)

html = replace_section_inner(
    html,
    "motivation",
    """        <h2>Motivation <button class="listen-btn" data-section="motivation">Listen</button></h2>
        <div class="p-vs">
          <div class="side bad"><h4>Stylometry</h4><p>Bypassed by paraphrase; zero DB checks.</p></div>
          <div class="sep">vs.</div>
          <div class="side good"><h4>CITRA (Ours)</h4><p>15 APIs + 68 rules + 429 abstention.</p></div>
        </div>
        <p><strong>Zero-harm grading:</strong> Separate confirmed refutation from transient API rate limits using transparent, auditable rule traces.</p>
        <figure><img src="assets/figures/figure1.png" alt="Verification paradigm comparison"><figcaption>Figure 2.1: Surface stylometry vs. CITRA grounded neuro-symbolic verification.</figcaption></figure>""",
)

# Col 1: Method — FULL (98.4%) & figure2 w=92.7% OK
html = replace_section_inner(
    html,
    "method",
    """        <h2>Method <button class="listen-btn" data-section="method">Listen</button></h2>
        <div class="p-steps">
          <div class="step"><strong>Extract &amp; Link:</strong> Parse PDF/DOCX/BibTeX/RIS via GROBID 0.9.1 (2-col PyMuPDF fallback) across <strong>12 styles</strong>; run 7-method bidirectional linking.</div>
          <div class="step"><strong>Retrieve &amp; Match:</strong> Query a <strong>129,137-paper FTS5</strong> index + <strong>15 live APIs</strong> (Crossref, OpenAlex, S2, arXiv, Retraction Watch, VN laws); compute 16D lexical + SBERT/ONNX VI&harr;EN features.</div>
          <div class="step"><strong>Verify &amp; Grade:</strong> Fuse <strong>68 priority rules</strong> with 16D MLR ($C=0.25$, $\\alpha \\in \\{0.72, 0.90\\}$), apply Platt calibration ($a=1.891, b=1.139$), abstain on $[0.40, 0.60]$ or HTTP 429, and score 5-part CIS.</div>
        </div>
        <div class="p-eq">
          $$p_{\\text{blend}} = \\alpha C_{\\text{sym}} + (1 - \\alpha) P_{\\text{ML}}(y_{\\text{sym}} \\mid \\mathbf{x})$$
          $$P_{\\text{cal}} = \\operatorname{clip}\\!\\left(\\sigma\\!\\left(a \\ln\\tfrac{\\tilde{p}}{1-\\tilde{p}} + b\\right), 0.01, 0.99\\right)$$
          <span class="where">CIS $= 100(0.35 s_{\\text{ver}} + 0.25 s_{\\text{meta}} + 0.25 s_{\\text{link}} + 0.10 s_{\\text{fmt}} + 0.05 s_{\\text{id}})$; absence cap $\\le 0.88$.</span>
        </div>
        <figure class="method-figure"><img src="assets/figures/figure2.png" alt="CITRA 8-layer architecture"><figcaption>Figure 4.1: Eight-layer CITRA (v3.90.7) software architecture and graceful degradation contracts.</figcaption></figure>""",
)

# Col 2: Dataset & Scale (FULL) + Key Results (tightened <p> by ~110px to clear -128px spillage)
html = replace_section_inner(
    html,
    "dataset-benchmark",
    """        <h2>Dataset &amp; Scale <button class="listen-btn" data-section="dataset-benchmark">Listen</button></h2>
        <div class="p-chips">
          <span>120K Disjoint Bench</span><span>84K/18K/18K</span>
          <span class="alt">2.4K OOD</span><span class="alt">310 PDFs</span>
          <span class="muted">12 Styles</span><span class="muted">129K FTS5</span>
        </div>
        <div class="p-stat-strip">
          <div class="cell"><div class="v">19.4&times;</div><div class="l">Cache speedup</div></div>
          <div class="cell"><div class="v">485ms</div><div class="l">Article latency</div></div>
          <div class="cell"><div class="v">50/50</div><div class="l">Burst SLA</div></div>
        </div>
        <p><strong>100%</strong> bib detection on 60-PDF 12-style and 30-PDF VN legal corpora (legal links 46.4% &rarr; <strong>96.9%</strong>); 2,898+ unit/E2E tests pass.</p>""",
)

html = replace_section_inner(
    html,
    "key-result",
    """        <h2>Key Results <button class="listen-btn" data-section="key-result">Listen</button></h2>
        <table class="p-table">
          <tr><th>Method</th><th>ID Acc</th><th>F1</th><th>OOD</th></tr>
          <tr><td>B4: Linear Heuristic</td><td>80.53%</td><td>63.14%</td><td>4.17%</td></tr>
          <tr><td>B5: Pure 16D MLR</td><td>97.70%</td><td>97.63%</td><td>57.33%</td></tr>
          <tr class="best"><td>CITRA (Proposed)</td><td>99.67%</td><td>99.65%</td><td>99.96%</td></tr>
        </table>
        <figure><img src="assets/figures/figure3.png" alt="Quantitative benchmark plots"><figcaption>Figure 5.1: (a) ID ablation, (b) zero-harm matrix, (c) OOD guardrails, (d) Platt curve.</figcaption></figure>
        <p style="margin-top: 6pt;"><strong>&minus;85.7% errors</strong> vs. pure ML ($p &lt; 10^{-72}$); <strong>0 / 6,480</strong> false accusations.</p>""",
)

# Col 3: Ablation Study + Headline Numbers + Takeaway + Scan to Read (tightened ~280px total, zero widows)
html = replace_section_inner(
    html,
    "ablation-study",
    """        <h2>Ablation Study <button class="listen-btn" data-section="ablation-study">Listen</button></h2>
        <table class="p-table">
          <tr><th>Variant</th><th>ID / ECE</th><th>OOD</th></tr>
          <tr><td>&minus; Rules (B5)</td><td>97.70% Acc</td><td>57.33%</td></tr>
          <tr><td>&minus; Platt Calib.</td><td>0.2477 ECE</td><td>&mdash;</td></tr>
          <tr class="best"><td>Full CITRA</td><td>99.67% / .0405</td><td>99.96%</td></tr>
        </table>
        <p style="margin-top: 6pt;">Guardrails lift retracted/fake-URL OOD to <strong>100%</strong>; Platt cuts ECE <strong>83.6%</strong>.</p>""",
)

html = html.replace(
    """          </div>
        </div>
      </div>
      <div class="section grow" data-section="takeaway">""",
    """          </div>
        </div>
        <p style="font-size: 24pt; color: var(--muted); margin-top: 8pt;">120K disjoint citations &middot; 2.4K OOD cases &middot; 310 real PDFs.</p>
      </div>
      <div class="section grow" data-section="takeaway">""",
    1,
)

html = replace_section_inner(
    html,
    "takeaway",
    """        <h2>Takeaway <button class="listen-btn" data-section="takeaway">Listen</button></h2>
        <div class="p-callout-primary">Symbolic provenance rules + Platt-calibrated matching deliver auditable, zero-false-accusation verification.</div>
        <p>Separating refutation from HTTP 429 abstention and exporting repaired <code>.docx</code> manuscripts keeps instructors in control.</p>""",
)

html = html.replace("<h2>Scan to Read</h2>", "<h2>Code &amp; Demo</h2>")
html = html.replace(
    '<div class="section" data-section="scan-to-read">',
    '<div class="section" data-section="scan-to-read" style="padding: 20pt 28pt 14pt 28pt;">',
    1,
)

SUBS = {
    "{{TITLE}}": "CITRA: Neuro-Symbolic Citation Integrity &amp; Source Hallucination Detection",
    "{{AUTHORS}}": "Nguyen Bao Minh<sup>1</sup>, Tran Gia Thanh<sup>1</sup>, M.Sc. Vo Thi Kim Anh<sup>1</sup>",
    "{{AUTHOR_LEGEND}}": '<div class="institutes-line"><sup>1</sup> Ton Duc Thang University &mdash; Faculty of Information Technology &nbsp;&middot;&nbsp; Software Engineering Graduation Project</div>',
    "{{VENUE_NAME}}": "TDTU",
    "{{VENUE_YEAR}}": "2026",
    "{{VENUE_LOGO}}": "",
    "{{CONTACT}}": "github.com/iannwendy/citra<br>Email: iannwendii@gmail.com",
    "{{LOGO_1}}": "assets/logos/ton-duc-thang-university-faculty-of-information-technology.jpg",
    "{{LOGO_2}}": "",
    "{{LOGO_3}}": "",
    "{{LOGO_4}}": "",
    "{{LOGO_5}}": "",
    "{{LOGO_6}}": "",
    "{{QR_PAPER}}": "assets/qr/paper.png",
    "{{QR_CODE}}": "",
    "{{HERO_VAL}}": "99.67%",
    "{{HERO_LABEL}}": "Held-Out ID Accuracy (N=18K)",
    "{{HERO_NOTE}}": "&minus;85.7% errors vs. pure ML",
    "{{STAT_2_VAL}}": "99.96%",
    "{{STAT_2_LBL}}": "OOD Guardrails",
    "{{STAT_3_VAL}}": "0 / 6.48K",
    "{{STAT_3_LBL}}": "False Accusations",
    "{{STAT_4_VAL}}": "0.0405",
    "{{STAT_4_LBL}}": "Platt ECE",
    "{{CONTRIBUTION_1}}": "",
    "{{CONTRIBUTION_2}}": "",
    "{{CONTRIBUTION_3}}": "",
}

for token, value in SUBS.items():
    if token in html:
        html = html.replace(token, value)

leftover = sorted(set(re.findall(r"\{\{[A-Z0-9_]+\}\}", html)))
if leftover:
    sys.exit(f"unreplaced placeholders remain: {leftover}")

target.write_text(html, encoding="utf-8")
print(f"Built {target} ({len(html)} bytes)")
