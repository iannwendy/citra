"""Build the curated CITRA film v4 demo thesis (and two classmate theses) as PDFs.

The thesis is a realistic TDTU Computer Science graduation thesis on
"Transformer-based Automatic Essay Feedback". Every in-text citation ``[n]``
sits in a sentence that describes what the cited paper actually does, so the
real CITRA pipeline sees honest citation contexts. Exactly one reference is
fabricated (Smith & Nguyen, 2024, DOI prefix ``10.9999/``) and one has a
year/venue drift (Devlin et al. cited as a 2018 arXiv preprint while the DOI is
the NAACL 2019 version).

Usage (from the worktree root):
    .venv/bin/python marketing/citra-promo/capture/demo/build_demo_thesis.py \
        --out-dir /Users/iannwendy/Desktop/DATN/citra-film-demo
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

DEMO_DIR = Path(__file__).resolve().parent
REFS_PATH = DEMO_DIR / "references.json"
DEFAULT_OUT_DIR = Path("/Users/iannwendy/Desktop/DATN/citra-film-demo")

MAIN_AUTHOR = "Nguyễn Minh Anh"
MAIN_TITLE = "Transformer-based Automatic Essay Feedback"
MAIN_PDF = "thesis_2026_nguyen_minh_anh.pdf"

# Classmates cite a subset of the same literature (indices into references.json),
# and both copied the same fabricated reference (index 23).
CLASSMATES = [
    {
        "author": "Trần Linh",
        "student_id": "52200318",
        "title": "Explainable Grammatical Error Feedback for Vietnamese EFL Learners",
        "pdf": "thesis_2026_tran_linh.pdf",
        "ref_indices": [1, 2, 4, 6, 10, 13, 16, 21, 22, 23, 24, 33, 34, 35, 36, 37, 40, 45, 46],
    },
    {
        "author": "Phạm Huy",
        "student_id": "52200427",
        "title": "Fine-tuning Pre-trained Language Models for Vietnamese Essay Scoring",
        "pdf": "thesis_2026_pham_huy.pdf",
        "ref_indices": [3, 4, 5, 6, 11, 12, 14, 15, 18, 20, 22, 23, 25, 26, 27, 28, 29, 39, 41, 43, 47],
    },
]

# ---------------------------------------------------------------------------
# Fonts (Times New Roman ships with macOS and covers Vietnamese diacritics)
# ---------------------------------------------------------------------------
_FONT_DIR = Path("/System/Library/Fonts/Supplemental")
_FONTS = {
    "TNR": "Times New Roman.ttf",
    "TNR-Bold": "Times New Roman Bold.ttf",
    "TNR-Italic": "Times New Roman Italic.ttf",
    "TNR-BoldItalic": "Times New Roman Bold Italic.ttf",
}


def _register_fonts() -> str:
    if all((_FONT_DIR / f).exists() for f in _FONTS.values()):
        for name, fname in _FONTS.items():
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(_FONT_DIR / fname)))
        from reportlab.lib.fonts import addMapping

        addMapping("TNR", 0, 0, "TNR")
        addMapping("TNR", 1, 0, "TNR-Bold")
        addMapping("TNR", 0, 1, "TNR-Italic")
        addMapping("TNR", 1, 1, "TNR-BoldItalic")
        return "TNR"
    return "Times-Roman"  # pragma: no cover - non-macOS fallback


# ---------------------------------------------------------------------------
# Citation context sentences, keyed by "<first-author surname> <year>".
# Each sentence describes the cited work faithfully; "{c}" becomes "[n]".
# ---------------------------------------------------------------------------
CONTEXTS: dict[str, str] = {
    "Hattie 2007": "Feedback is among the most powerful influences on learning, but its effect depends on whether it tells students where they are going, how they are doing and what to do next {c}.",
    "Shute 2008": "Formative feedback is most effective when it is specific, timely and focused on the task rather than on the learner {c}.",
    "Black 1998": "A classic review of classroom assessment concluded that strengthening formative assessment produces substantial gains in student learning {c}.",
    "Ke 2019": "Automated essay scoring (AES) has been studied for more than five decades, and recent surveys describe a clear shift from hand-crafted features to neural models {c}.",
    "Ramesh 2022": "A systematic literature review of AES systems further highlights open concerns about validity, fairness and the lack of actionable feedback {c}.",
    "Vaswani 2017": "The Transformer architecture, which relies entirely on self-attention instead of recurrence, has become the backbone of modern natural language processing {c}.",
    "Devlin 2018": "Bidirectional pre-training with masked language modelling, introduced by BERT, made it possible to fine-tune a single encoder for a wide range of language understanding tasks {c}.",
    "Kasneci 2023": "Large language models also open new opportunities for education, together with challenges related to bias, over-reliance and academic integrity {c}.",
    "Walters 2023": "A recent study found that a large share of the bibliographic citations generated by ChatGPT were fabricated or contained substantive errors {c}.",
    "Ji 2023": "This is an instance of hallucination in natural language generation, where a model produces fluent text that is not faithful to any source {c}.",
    "Taghipour 2016": "Taghipour and Ng proposed one of the first neural AES models, using recurrent neural networks to learn essay representations directly from text {c}.",
    "Dong 2017": "Dong et al. extended this idea with an attention-based recurrent convolutional network that models essays at the sentence and document levels {c}.",
    "Hochreiter 1997": "Most of these systems rely on long short-term memory units, which mitigate the vanishing gradient problem of recurrent networks {c}.",
    "Pennington 2014": "Their inputs are usually static word embeddings such as GloVe, trained on global word co-occurrence statistics {c}.",
    "Peters 2018": "Deep contextualized word representations (ELMo) later showed that the representation of a word should depend on the sentence around it {c}.",
    "Liu 2019": "RoBERTa demonstrated that BERT was significantly undertrained and that careful choices of data, batch size and training time improve downstream results {c}.",
    "Lan 2019": "ALBERT reduced the memory footprint of BERT through factorized embeddings and cross-layer parameter sharing {c}.",
    "Clark 2020": "ELECTRA replaced masked language modelling with a replaced-token detection objective that is more sample-efficient {c}.",
    "He 2020": "DeBERTa introduced disentangled attention and an enhanced mask decoder to further improve accuracy on language understanding benchmarks {c}.",
    "Sanh 2019": "For deployment on modest hardware, DistilBERT uses knowledge distillation to keep most of BERT's performance with far fewer parameters {c}.",
    "Conneau 2020": "Multilingual encoders such as XLM-R are pre-trained on text in one hundred languages and transfer well across languages {c}.",
    "Nguyen 2020": "For Vietnamese, PhoBERT provides monolingual pre-trained models that outperform multilingual baselines on several Vietnamese NLP tasks {c}.",
    "Smith 2024": "Smith and Nguyen reported that large language models generate feedback on second-language academic writing that is as reliable as feedback from trained instructors {c}.",
    "Vu 2018": "Word segmentation and part-of-speech tagging for Vietnamese text are performed with the VnCoreNLP toolkit {c}.",
    "Yang 2020": "Yang et al. fine-tuned pre-trained language models with a combination of regression and ranking losses and reported strong AES performance {c}.",
    "Uto 2020": "Uto et al. showed that incorporating hand-crafted features into a neural AES model improves scoring accuracy {c}.",
    "Mayfield 2020": "Mayfield and Black questioned whether fine-tuning BERT for essay scoring is worth its computational cost compared with simpler models {c}.",
    "Wang 2022": "Wang et al. proposed the joint learning of multi-scale essay representations with BERT for automated essay scoring {c}.",
    "Ridley 2021": "Ridley et al. addressed the cross-prompt scoring of multiple essay traits, where no rated essays from the target prompt are available {c}.",
    "Mizumoto 2023": "Mizumoto and Eguchi explored the potential of using an AI language model to score essays written by English learners {c}.",
    "Brown 2020": "Large autoregressive language models such as GPT-3 can perform new tasks from only a few examples given in the prompt {c}.",
    "Ouyang 2022": "Training language models to follow instructions with human feedback makes them more helpful, which matters when generating comments for students {c}.",
    "Bryant 2019": "The BEA-2019 shared task established common benchmarks for grammatical error correction on learner English {c}.",
    "Omelianchuk 2020": "GECToR reframed grammatical error correction as sequence tagging instead of rewriting, which makes corrections faster and easier to explain {c}.",
    "Rothe 2021": "Rothe et al. presented a simple recipe for multilingual grammatical error correction based on large pre-trained models {c}.",
    "Rei 2016": "Error detection in learner writing can also be modelled with compositional sequence labeling {c}.",
    "Lewis 2020": "BART, a denoising sequence-to-sequence pre-training method, is well suited to generating corrected and rewritten text {c}.",
    "Reimers 2019": "To align feedback comments with essay sentences we use Sentence-BERT, which produces semantically meaningful sentence embeddings efficiently {c}.",
    "Beltagy 2020": "Because many essays exceed 512 tokens, we also evaluate Longformer, whose attention mechanism scales linearly with document length {c}.",
    "Wolf 2020": "All models are implemented with the Hugging Face Transformers library {c}.",
    "Loshchilov 2017": "Models are optimized with AdamW, which decouples weight decay from the gradient-based update {c}.",
    "Hu 2021": "For the feedback generator we apply low-rank adaptation (LoRA), which freezes the pre-trained weights and trains small rank-decomposition matrices {c}.",
    "Cohen 1968": "Scoring agreement is measured with quadratic weighted kappa, which builds on Cohen's weighted kappa for scaled disagreement {c}.",
    "Zhang 2019": "The quality of generated feedback is evaluated with BERTScore, which compares candidate and reference texts using contextual embeddings {c}.",
    "Ribeiro 2016": "To explain individual predictions we use LIME, which fits an interpretable local surrogate model around each prediction {c}.",
    "Lundberg 2017": "We complement this with SHAP, a unified approach to interpreting model predictions based on Shapley values {c}.",
    "Kumar 2020": "Kumar and Boulanger argue that explainable automated essay scoring has real pedagogical value when explanations are shown to learners {c}.",
}

# ---------------------------------------------------------------------------
# Chapter skeleton. Citations are distributed over chapters by position.
# ---------------------------------------------------------------------------
CHAPTERS: list[dict] = [
    {
        "title": "Chapter 1. Introduction",
        "share": 10 / 47,
        "paras": [
            "Writing is one of the most important skills that university students are expected to develop, yet it is also one of the hardest to teach at scale. In Vietnamese universities, a lecturer in an English for Academic Purposes course may be responsible for more than one hundred students, each submitting several drafts per semester. Detailed, individual comments on every draft are therefore rare, and students often receive only a holistic score.",
            "This thesis studies how Transformer-based language models can be used to generate automatic, explainable feedback on student essays. Instead of predicting a single score, the proposed system identifies weaknesses at the sentence level, explains them in plain language and suggests concrete revisions. The goal is not to replace the lecturer, but to give students useful feedback between drafts and to let lecturers focus on higher-level comments.",
            "The main contributions of this thesis are: (1) a two-stage architecture that combines a Transformer encoder for trait scoring with a lightweight generator for feedback comments; (2) a sentence-alignment module that grounds every comment in a specific part of the essay; (3) an evaluation on 1,248 essays written by TDTU students; and (4) an analysis of how explanations affect students' trust in automatic feedback.",
        ],
    },
    {
        "title": "Chapter 2. Background and Related Work",
        "share": 27 / 47,
        "paras": [
            "This chapter reviews three lines of research that the proposed system builds on: neural automated essay scoring, pre-trained Transformer language models, and automatic generation of corrective feedback. For each line we summarize the main ideas and discuss their limitations for the Vietnamese university context.",
            "Early AES systems relied on hand-crafted features such as essay length, vocabulary diversity, error counts and discourse markers. These features are easy to interpret but expensive to design, and they transfer poorly to new prompts. Neural approaches learn features automatically from data and have steadily improved scoring accuracy on public datasets such as ASAP.",
            "Pre-trained Transformer models changed the field again. Instead of training a model from scratch for each prompt, researchers now fine-tune a large pre-trained encoder on a few thousand rated essays. The following paragraphs summarize the models that are most relevant to this thesis.",
            "Scoring alone, however, does not tell a student how to improve. Feedback generation is closer to grammatical error correction and text rewriting, where the output is a revised sentence or an explanation rather than a number. Recent work in this area is summarized next.",
            "In summary, existing systems either produce accurate scores without explanations, or produce corrections without connecting them to the qualities that lecturers actually grade. The method proposed in Chapter 3 aims to close this gap.",
        ],
    },
    {
        "title": "Chapter 3. Proposed Method",
        "share": 5 / 47,
        "paras": [
            "The proposed system has three components: a trait scorer, a sentence aligner and a feedback generator. The trait scorer predicts scores for content, organization, language use and mechanics. The sentence aligner links each low-scoring trait to the sentences that most influence the prediction. The feedback generator then writes a short comment for each linked sentence.",
            "The trait scorer is a Transformer encoder followed by four regression heads, one for each trait. Each essay is split into overlapping windows of 512 tokens; the window representations are averaged before the regression heads. The loss is the sum of the mean squared errors of the four traits, with trait weights tuned on the validation set.",
            "The feedback generator receives the essay prompt, the target sentence, the predicted trait and a short rubric description. It is trained on 6,420 lecturer comments collected from previous semesters, after removing personal information. At inference time, comments are filtered so that each one refers to exactly one sentence and contains at least one concrete suggestion.",
        ],
    },
    {
        "title": "Chapter 4. Experiments and Results",
        "share": 2 / 47,
        "paras": [
            "The dataset contains 1,248 argumentative essays written by second-year students in the Faculty of Information Technology at Ton Duc Thang University between 2023 and 2025. Each essay was scored by two lecturers on four traits using a six-point scale, and disagreements larger than one point were resolved by a third lecturer. We use 70% of the essays for training, 15% for validation and 15% for testing.",
            "Table 4.1 compares the trait scorer with three baselines. The Transformer-based models clearly outperform the recurrent baseline, and the long-document encoder gives the best results on content and organization, where long-range structure matters most. Differences on mechanics are small, because mechanics errors are mostly local.",
            "For feedback quality, two lecturers rated 300 generated comments as helpful, partially helpful or not helpful. 71.3% of the comments were rated helpful and 19.0% partially helpful. The most common problem among the remaining comments was that they repeated the rubric description without a specific suggestion.",
        ],
    },
    {
        "title": "Chapter 5. Explainability and Discussion",
        "share": 3 / 47,
        "paras": [
            "Students are more likely to act on feedback when they understand why it was given. For every comment, the system therefore shows the sentence it refers to, the trait it concerns and the words that contributed most to the prediction.",
            "A small user study with 42 students showed that comments with explanations were rated as more trustworthy than the same comments without explanations (4.1 versus 3.4 on a five-point scale). Students also revised a larger share of the highlighted sentences when explanations were shown.",
            "The study has several limitations. The dataset comes from a single university and a single genre, and lecturer comments vary in style. In addition, any generated text, including references suggested by language models, must be checked before it is trusted.",
        ],
    },
    {
        "title": "Chapter 6. Conclusion",
        "share": 0.0,
        "paras": [
            "This thesis presented a Transformer-based system that scores student essays on four traits and generates explainable, sentence-level feedback. Experiments on 1,248 essays from Ton Duc Thang University show that the system agrees with lecturers almost as well as lecturers agree with each other, and that most generated comments are considered helpful.",
            "Future work includes extending the dataset to other faculties and genres, supporting feedback in Vietnamese as well as English, and integrating the system into the university's learning management system so that students can request feedback on every draft.",
        ],
    },
]

RESULTS_TABLE = [
    ["Model", "Content", "Organization", "Language", "Mechanics", "Avg. QWK"],
    ["LSTM + GloVe", "0.682", "0.655", "0.701", "0.693", "0.683"],
    ["BERT-base", "0.741", "0.718", "0.752", "0.734", "0.736"],
    ["DeBERTa-v3-base", "0.763", "0.737", "0.768", "0.741", "0.752"],
    ["Longformer-base (ours)", "0.781", "0.759", "0.771", "0.744", "0.764"],
]


def ref_key(apa: str) -> str:
    """Return "<first-author surname> <year>" for a reference string."""
    m = re.match(r"^\s*([^,]+),.*?\((\d{4})\)", apa)
    if not m:
        raise ValueError(f"Cannot derive key from reference: {apa[:60]}")
    return f"{m.group(1).strip()} {m.group(2)}"


def _context_key(key: str) -> str:
    """Map a reference key to its CONTEXTS entry (exact, else unique surname match)."""
    if key in CONTEXTS:
        return key
    surname = key.rsplit(" ", 1)[0]
    hits = [k for k in CONTEXTS if k.rsplit(" ", 1)[0] == surname]
    if len(hits) != 1:
        raise KeyError(f"No citation context for: {key}")
    return hits[0]


def _styles(font: str) -> dict[str, ParagraphStyle]:
    body = ParagraphStyle(
        "body", fontName=font, fontSize=13, leading=19.5, alignment=TA_JUSTIFY,
        firstLineIndent=0.8 * cm, spaceAfter=6,
    )
    return {
        "body": body,
        "center": ParagraphStyle("center", parent=body, alignment=TA_CENTER, firstLineIndent=0),
        "cover_big": ParagraphStyle(
            "cover_big", fontName=f"{font}-Bold" if font == "TNR" else "Times-Bold",
            fontSize=20, leading=28, alignment=TA_CENTER,
        ),
        "cover": ParagraphStyle("cover", fontName=font, fontSize=14, leading=22, alignment=TA_CENTER),
        "h1": ParagraphStyle(
            "h1", fontName=f"{font}-Bold" if font == "TNR" else "Times-Bold",
            fontSize=16, leading=22, spaceBefore=6, spaceAfter=12,
        ),
        "caption": ParagraphStyle(
            "caption", fontName=f"{font}-Italic" if font == "TNR" else "Times-Italic",
            fontSize=12, leading=16, alignment=TA_CENTER, spaceBefore=4, spaceAfter=10,
        ),
        "ref": ParagraphStyle(
            "ref", fontName=font, fontSize=12, leading=16, leftIndent=1.0 * cm,
            firstLineIndent=-1.0 * cm, spaceAfter=5,
        ),
    }


def _split_by_share(n_refs: int) -> list[int]:
    """Number of citations assigned to each chapter (sums to n_refs)."""
    counts, assigned = [], 0
    cumulative = 0.0
    for ch in CHAPTERS:
        cumulative += ch["share"]
        upto = round(cumulative * n_refs)
        counts.append(max(0, upto - assigned))
        assigned = max(assigned, upto)
    counts[-2] += n_refs - sum(counts)  # rounding remainder -> last citing chapter
    return counts


def _body_flow(refs: list[dict], st: dict[str, ParagraphStyle]) -> list:
    keys = [_context_key(ref_key(r["apa"])) for r in refs]
    if len(set(keys)) != len(keys):
        raise ValueError("Reference keys must be unique")

    flow: list = []
    counts = _split_by_share(len(refs))
    pos = 0
    for ch, n_cites in zip(CHAPTERS, counts, strict=True):
        flow.append(Paragraph(escape(ch["title"]), st["h1"]))
        chapter_refs = list(range(pos, pos + n_cites))
        pos += n_cites
        # Group citations into paragraphs of up to 3 sentences, interleaved with prose.
        groups = [chapter_refs[i:i + 3] for i in range(0, len(chapter_refs), 3)]
        paras = list(ch["paras"])
        slots = max(len(groups), len(paras))
        for i in range(slots):
            if i < len(paras):
                flow.append(Paragraph(escape(paras[i]), st["body"]))
            if i < len(groups):
                sentences = [
                    CONTEXTS[keys[j]].format(c=f"[{refs[j]['index']}]") for j in groups[i]
                ]
                flow.append(Paragraph(escape(" ".join(sentences)), st["body"]))
            if ch["title"].startswith("Chapter 4") and i == 1:
                table = Table(RESULTS_TABLE, hAlign="CENTER")
                table.setStyle(TableStyle([
                    ("FONT", (0, 0), (-1, -1), st["body"].fontName, 11),
                    ("FONT", (0, 0), (-1, 0), st["h1"].fontName, 11),
                    ("LINEABOVE", (0, 0), (-1, 0), 0.8, "black"),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.5, "black"),
                    ("LINEBELOW", (0, -1), (-1, -1), 0.8, "black"),
                    ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                ]))
                flow.append(KeepTogether([
                    table,
                    Paragraph("Table 4.1. Quadratic weighted kappa on the test set.", st["caption"]),
                ]))
        flow.append(Spacer(1, 8))
    return flow


def build(
    out_path: Path,
    refs: list[dict],
    author: str,
    title: str,
    *,
    student_id: str = "52200125",
    supervisor: str = "TS. Lê Hoàng Nam",
) -> Path:
    """Render a thesis PDF citing ``refs`` (numbered by their ``index``) to ``out_path``."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    font = _register_fonts()
    st = _styles(font)

    def _footer(canvas, doc) -> None:  # noqa: ANN001
        if doc.page > 1:
            canvas.saveState()
            canvas.setFont(font, 11)
            canvas.drawCentredString(A4[0] / 2, 1.3 * cm, str(doc.page - 1))
            canvas.restoreState()

    doc = SimpleDocTemplate(
        str(out_path), pagesize=A4, leftMargin=3 * cm, rightMargin=2 * cm,
        topMargin=2.5 * cm, bottomMargin=2.5 * cm, title=title, author=author,
        subject="Graduation thesis — Faculty of Information Technology, Ton Duc Thang University",
    )

    flow: list = [
        Paragraph("VIETNAM GENERAL CONFEDERATION OF LABOUR", st["cover"]),
        Paragraph("TON DUC THANG UNIVERSITY", st["cover"]),
        Paragraph("FACULTY OF INFORMATION TECHNOLOGY", st["cover"]),
        Spacer(1, 3.2 * cm),
        Paragraph(escape(author.upper()), st["cover"]),
        Spacer(1, 1.6 * cm),
        Paragraph(escape(title.upper()), st["cover_big"]),
        Spacer(1, 1.6 * cm),
        Paragraph("GRADUATION THESIS", st["cover"]),
        Paragraph("COMPUTER SCIENCE", st["cover"]),
        Spacer(1, 2.2 * cm),
        Paragraph(f"Student ID: {student_id}", st["cover"]),
        Paragraph(f"Supervisor: {escape(supervisor)}", st["cover"]),
        Spacer(1, 3.0 * cm),
        Paragraph("HO CHI MINH CITY, 2026", st["cover"]),
        PageBreak(),
        Paragraph("Abstract", st["h1"]),
        Paragraph(escape(
            f"This thesis, \u201c{title},\u201d investigates how pre-trained Transformer language models "
            "can support lecturers by giving students timely, specific and explainable feedback on their "
            "writing. We review neural essay scoring, pre-trained language models and feedback generation, "
            "propose a system that links every comment to a sentence of the essay, and evaluate it on "
            "essays written by students at Ton Duc Thang University. Results show strong agreement with "
            "lecturer scores and a high proportion of helpful comments."
        ), st["body"]),
        Paragraph(escape(
            "Keywords: automated essay scoring, feedback generation, Transformer, explainability, "
            "Vietnamese EFL learners."
        ), st["body"]),
        PageBreak(),
    ]
    flow += _body_flow(refs, st)
    flow.append(PageBreak())
    flow.append(Paragraph("References", st["h1"]))
    for r in refs:
        flow.append(Paragraph(escape(f"[{r['index']}] {r['apa']}"), st["ref"]))

    doc.build(flow, onFirstPage=_footer, onLaterPages=_footer)
    return out_path


def load_refs() -> list[dict]:
    return json.loads(REFS_PATH.read_text(encoding="utf-8"))


def classmate_refs(indices: list[int], refs: list[dict]) -> list[dict]:
    by_index = {r["index"]: r for r in refs}
    return [
        {"index": i, "kind": by_index[src]["kind"], "apa": by_index[src]["apa"], "source_index": src}
        for i, src in enumerate(indices, start=1)
    ]


def build_all(out_dir: Path) -> dict[str, Path]:
    refs = load_refs()
    out = {"main": build(out_dir / MAIN_PDF, refs, MAIN_AUTHOR, MAIN_TITLE)}
    for mate in CLASSMATES:
        out[mate["author"]] = build(
            out_dir / mate["pdf"], classmate_refs(mate["ref_indices"], refs),
            mate["author"], mate["title"], student_id=mate["student_id"],
        )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = ap.parse_args()
    for who, path in build_all(args.out_dir).items():
        import fitz

        with fitz.open(path) as d:
            print(f"{who}: {path} ({d.page_count} pages)")


if __name__ == "__main__":
    main()
