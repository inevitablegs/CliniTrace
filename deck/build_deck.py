"""Build the CliniTrace TechFiesta deck from the official template.

python build_deck.py <template.pptx> <out_dir>
Writes CliniTrace_TechFiesta_6slides.pptx (submission-compliant) and
CliniTrace_TechFiesta_with_results.pptx (same + 2 results slides).
"""
import sys, os, copy
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.enum.dml import MSO_LINE
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.oxml.ns import qn
from lxml import etree

TEMPLATE, OUT = sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_URL = "https://clinitrace-demo-584632137470.asia-south1.run.app"
REPO_URL = "https://github.com/inevitablegs/CliniTrace"

NAVY, DARK, GREY, GOLD = "0B3B6E", "1F2937", "4B5563", "E6A817"
BLUE_F, GREEN, GREEN_F = "E8EEF6", "1E7B4A", "E3F4EA"
RED, RED_F, GOLD_F = "B03A2E", "FBE6E4", "FFF6DC"
TEAL, PURPLE = "2A8A87", "7C3AED"
FONT, SERIF = "Calibri", "Times New Roman"


def rgb(h):
    return RGBColor.from_string(h)


class P:
    """A paragraph: runs plus paragraph options."""
    def __init__(self, *runs, align=None, after=None, before=None, bullet=None, line=None):
        self.runs, self.align, self.after, self.before, self.bullet, self.line = runs, align, after, before, bullet, line


ALIGN = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}
ANCHOR = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}


def set_bullet(para, color):
    pPr = para._p.get_or_add_pPr()
    pPr.set("marL", str(int(Inches(0.17))))
    pPr.set("indent", str(-int(Inches(0.17))))
    for tag in ("a:buClr", "a:buFont", "a:buChar"):
        pass
    buClr = etree.SubElement(pPr, qn("a:buClr"))
    etree.SubElement(buClr, qn("a:srgbClr")).set("val", color)
    etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Arial")
    etree.SubElement(pPr, qn("a:buChar")).set("char", "\u2022")


def fill(tf, paras, size=12, color=DARK, bold=False, italic=False, align="l", anchor="t",
         font=FONT, margin=(0.08, 0.04), after=0):
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = Inches(margin[0])
    tf.margin_top = tf.margin_bottom = Inches(margin[1])
    tf.vertical_anchor = ANCHOR[anchor]
    if not isinstance(paras, (list, tuple)):
        paras = [paras]
    for i, p in enumerate(paras):
        if not isinstance(p, P):
            p = P(*(p if isinstance(p, (list, tuple)) else [p]))
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = ALIGN[p.align or align]
        para.space_after = Pt(p.after if p.after is not None else after)
        if p.before is not None:
            para.space_before = Pt(p.before)
        if p.line is not None:
            para.line_spacing = p.line
        if p.bullet:
            set_bullet(para, p.bullet)
        for r in p.runs:
            text, o = (r, {}) if isinstance(r, str) else r
            run = para.add_run()
            run.text = text
            f = run.font
            f.name = o.get("font", font)
            f.size = Pt(o.get("size", size))
            f.bold = o.get("bold", bold)
            f.italic = o.get("italic", italic)
            f.color.rgb = rgb(o.get("color", color))
            if o.get("link"):
                run.hyperlink.address = o["link"]
                f.underline = True


def tb(sl, x, y, w, h, paras, name=None, **kw):
    s = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    fill(s.text_frame, paras, **kw)
    if name:
        s.name = name
    return s


def box(sl, x, y, w, h, fillc=None, line=None, lw=1.25, kind=MSO_SHAPE.ROUNDED_RECTANGLE,
        radius=0.08, dash=False, paras=None, name=None, **kw):
    s = sl.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    if fillc:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fillc)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(lw)
        if dash:
            s.line.dash_style = MSO_LINE.DASH
    else:
        s.line.fill.background()
    if kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.shadow.inherit = False
    if paras is not None:
        kw.setdefault("anchor", "m")
        fill(s.text_frame, paras, **kw)
    if name:
        s.name = name
    return s


def arrow(sl, x1, y1, x2, y2, color="1F3B63", w=1.25):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    te = etree.SubElement(ln, qn("a:tailEnd"))
    te.set("type", "triangle"); te.set("w", "med"); te.set("len", "med")
    return c


def rule(sl, y=1.42):
    box(sl, 0.5, y, 12.33, 0.045, fillc=GOLD, kind=MSO_SHAPE.RECTANGLE, name="Header rule")


def remove(shape):
    el = shape._element
    el.getparent().remove(el)


def header(sl, title, sub=None, size=40):
    for sh in list(sl.shapes):
        if sh.name in ("Title 1", "TextBox 8"):
            remove(sh)
        elif sh.shape_type == 13:  # logos: smaller so the header rule clears them
            if sh.left < Inches(5):
                sh.left, sh.top, sh.width, sh.height = Inches(0.4), Inches(0.2), Inches(1.05), Inches(1.05)
            else:
                sh.left, sh.top, sh.width, sh.height = Inches(11.08), Inches(0.2), Inches(1.75), Inches(1.05)
    tb(sl, 1.6, 0.22 if sub else 0.3, 9.4, 0.8, P((title, {"font": SERIF, "bold": True, "size": size}), align="c"),
       anchor="m", name="Title", margin=(0, 0))
    if sub:
        tb(sl, 1.6, 0.95, 9.4, 0.36, P((sub, {"color": GREY}), align="c"), size=14, anchor="m", name="Subtitle")
    rule(sl)


def footer(sl, text):
    tb(sl, 0.5, 7.12, 12.33, 0.28, P(text, align="c"), size=10, italic=True, color=GREY, anchor="m", name="Footer")


def h2(sl, x, y, w, text, color=NAVY, size=19):
    return tb(sl, x, y, w, 0.4, P((text, {"bold": True})), size=size, color=color, anchor="m", margin=(0, 0))


def circle(sl, x, y, d, fillc, text, size=12, font=FONT):
    return box(sl, x, y, d, d, fillc=fillc, kind=MSO_SHAPE.OVAL,
               paras=P((text, {"bold": True, "color": "FFFFFF", "font": font}), align="c"),
               size=size, margin=(0, 0))


def picture(sl, path, x, y, w, border=NAVY, name=None):
    pic = sl.shapes.add_picture(path, Inches(x), Inches(y), width=Inches(w))
    pic.line.color.rgb = rgb(border)
    pic.line.width = Pt(1.25)
    if name:
        pic.name = name
    return pic


def stat(sl, x, y, w, h, big, label, color=NAVY, fillc=BLUE_F, line="9DB3D1", big_size=26, label_size=11):
    box(sl, x, y, w, h, fillc=fillc, line=line, lw=1, name=f"Stat {big}",
        paras=[P((big, {"bold": True, "size": big_size, "color": color}), align="c", after=2),
               P((label, {"size": label_size, "color": DARK}), align="c")], margin=(0.08, 0.04))


# ---------------------------------------------------------------- slides

def slide_title(sl):
    for sh in list(sl.shapes):
        if sh.name in ("TextBox 2", "TextBox 9"):
            remove(sh)
    tb(sl, 2.0, 2.85, 9.33, 0.75, P(("CLINITRACE", {"font": SERIF, "bold": True, "size": 44}), align="c"),
       anchor="m", margin=(0, 0), name="Idea title")
    tb(sl, 2.0, 3.55, 9.33, 0.45, P(("Source-Grounded Patient Summary Copilot", {"font": SERIF, "bold": True, "size": 24}), align="c"),
       anchor="m", margin=(0, 0), name="Idea subtitle")
    box(sl, 4.4, 4.12, 4.53, 0.045, fillc=GOLD, kind=MSO_SHAPE.RECTANGLE, name="Title rule")
    rows = [("Problem Statement ID: ", "HC-02"),
            ("Problem Statement Title: ", "Intelligent Clinical Documentation & Patient-Summary Copilot"),
            ("PS Domain: ", "Healthcare"),
            ("Team ID: ", "305"),
            ("Team Name (Registered on portal): ", "Hackathon-Club")]
    tb(sl, 1.0, 4.3, 11.33, 2.0,
       [P((a, {"bold": True}), b, align="c", after=4) for a, b in rows], size=18, font="Arial", name="Details")
    tb(sl, 1.0, 6.86, 11.33, 0.4,
       P(("Live demo:  ", {"bold": True, "color": NAVY}),
         (DEMO_URL, {"bold": True, "color": "1D4ED8", "link": DEMO_URL}),
         ("     Code:  ", {"bold": True, "color": NAVY}),
         (REPO_URL.replace("https://", ""), {"bold": True, "color": "1D4ED8", "link": REPO_URL}), align="c"),
       size=13, anchor="m", margin=(0, 0), name="Demo link")
    box(sl, 2.17, 6.38, 9.0, 0.4, fillc=GREEN_F, line=GREEN, lw=1, radius=0.5, name="Status pill",
        paras=P(("Working prototype built and evaluated: ", {"bold": True, "color": GREEN}),
                ("0 hallucinated statements in 615 shown, on 30 unseen synthetic patients", {"color": DARK}), align="c"),
        size=12)


def slide_idea(sl):
    header(sl, "CLINITRACE: SOURCE-GROUNDED PATIENT SUMMARY COPILOT",
           "TechFiesta 2027  |  Healthcare  |  HC-02: Intelligent Clinical Documentation & Patient-Summary Copilot", size=20)
    tb(sl, 0.5, 1.55, 12.3, 0.42, P(("Proposed Solution (Concept / Prototype / Implementation)", {"bold": True})),
       size=24, margin=(0, 0), anchor="m")
    h2(sl, 0.5, 1.98, 12.3, "1.  Detailed Breakdown of the Solution:  extract, verify, store, compose, verify, show", size=16)
    steps = [("Patient Sources", "FHIR, CSV labs, TXT / DOCX / PDF notes, photos and scans", NAVY, BLUE_F),
             ("L1 Ingestion", "Local or Vertex AI OCR; Evidence ID on every sentence and row", NAVY, BLUE_F),
             ("L3 Extraction", "Rules (+ optional LLM): meds, problems, allergies; negation-aware", NAVY, BLUE_F),
             ("L7 Verifier", "Facts checked before they are stored", GREEN, GREEN_F),
             ("L4 Fact Store", "SQLite: drug state, conflicts, timeline", NAVY, BLUE_F),
             ("L6 Composer", "Atomic cited claims: summary + Q&A", NAVY, BLUE_F),
             ("L7 Verifier", "Cited, exact, entailed, current, complete, OCR-clear", GREEN, GREEN_F),
             ("L9 Clinician UI", "Summary, source viewer, timeline, alerts, Q&A, upload", "C98A0B", GOLD_F)]
    x, y, w, h, step = 0.5, 2.42, 1.32, 1.12, 1.573
    for i, (t, d, c, f) in enumerate(steps):
        box(sl, x + i * step, y, w, h, fillc=f, line=c, lw=1.75, name=f"Pipeline {i+1}",
            paras=[P((t, {"bold": True, "color": c, "size": 12}), align="c", after=4), P(d, align="c")],
            size=9.5, anchor="t", margin=(0.06, 0.08))
        if i:
            arrow(sl, x + i * step - (step - w), y + h / 2, x + i * step, y + h / 2)
    tb(sl, 0.5, 3.56, 12.33, 0.26, P('Failed claims: rejected or flagged "needs review", logged, never shown as fact', align="c"),
       size=10.5, italic=True, color=GREEN, anchor="m", margin=(0, 0))
    pills = [("Missing-Info Alerts", "YAML rules, severity-ranked"),
             ("Audit Log + Role-Based Access", "hash-chained"),
             ("Evaluation Harness", "gold labels, error injection, ablation")]
    for i, (a, b) in enumerate(pills):
        box(sl, 0.5 + i * 4.16, 3.86, 4.0, 0.42, line=NAVY, lw=1.25, dash=True, radius=0.5, name=f"Pill {i+1}",
            paras=P((a + "   ", {"bold": True, "color": NAVY}), (b, {"color": GREY}), align="c"), size=11.5)

    h2(sl, 0.5, 4.4, 6.2, "2.  How the Solution Directly Solves the Problem", size=16)
    pairs = [("50+ pages to read", "2-minute structured summary + timeline"),
             ("AI invents facts (wrong dose)", "Composed only from verified facts"),
             ("Outdated facts, paper reports", "Currency check; OCR with per-line confidence"),
             ("Allergy or test left out", "Coverage check + missing-info alerts"),
             ("Doctors cannot trust it", "Every claim opens its exact source line")]
    for i, (a, b) in enumerate(pairs):
        yy = 4.84 + i * 0.45
        box(sl, 0.5, yy, 2.6, 0.38, fillc=RED_F, line=RED, lw=1, radius=0.12, name=f"Problem {i+1}",
            paras=P((a, {"bold": True, "color": "8B1E1E"}), align="c"), size=11)
        arrow(sl, 3.1, yy + 0.19, 3.42, yy + 0.19)
        box(sl, 3.42, yy, 3.28, 0.38, fillc=GREEN_F, line=GREEN, lw=1, radius=0.12, name=f"Solution {i+1}",
            paras=P((b, {"bold": True, "color": "14532D"}), align="c"), size=11)

    h2(sl, 6.95, 4.4, 5.9, "3.  Key Innovations and Unique Differentiators", size=16)
    items = [("Trust by construction: ", "extract, verify, then compose"),
             ("Atomic cited claims: ", "click a chip, see the highlighted source"),
             ("6-check verifier: ", "citation, exact entity, entailment (separate model), currency, coverage, OCR quality"),
             ("Abstains: ", 'says "Not documented" instead of guessing'),
             ("Reads paper too: ", "photos and scans via local OCR or Vertex AI; unclear lines held"),
             ("India-ready + private: ", "brand names (Glycomet to metformin), OD / BD / TDS; runs fully offline")]
    tb(sl, 6.95, 4.82, 5.9, 2.28, [P((a, {"bold": True, "color": NAVY}), b, bullet=GOLD, after=3) for a, b in items],
       size=12, margin=(0.02, 0.02), name="Innovations")
    footer(sl, "Decision-support tool: a clinician reviews every output. Prototype uses synthetic data from our own generator; no real patient data.")


def slide_tech(sl):
    header(sl, "TECHNICAL APPROACH", "CliniTrace: extract, verify, compose, verify, show")
    h2(sl, 0.5, 1.58, 4.4, "Technologies Involved")
    rows = [("Languages", "Python 3.12, TypeScript"),
            ("Backend", "FastAPI, Pydantic schemas, hash-chained audit log, role-based access"),
            ("Frontend", "Next.js 16 + React 19, Tailwind CSS"),
            ("AI / NLP", "Rules + own ConText-style negation; DeBERTa-v3 NLI (ONNX, CPU); Gemini 2.5 Flash optional, strict JSON"),
            ("OCR", "RapidOCR (PP-OCR, on CPU) or Vertex AI Gemini 3.5 Flash (online); both live in the demo"),
            ("Data", "Own synthetic generator; FHIR / CSV / notes; SQLite fact store + BM25; YAML alert rules"),
            ("Hardware", "Standard laptop, CPU only; fully offline mode (rules + local OCR)")]
    for i, (a, b) in enumerate(rows):
        yy = 2.02 + i * 0.715
        box(sl, 0.5, yy, 1.18, 0.64, fillc=NAVY, radius=0.06, name=f"Tech label {i+1}",
            paras=P((a, {"bold": True, "color": "FFFFFF"}), align="c"), size=12.5)
        box(sl, 1.74, yy, 3.0, 0.64, fillc=BLUE_F, line="9DB3D1", lw=1, radius=0.06, name=f"Tech value {i+1}",
            paras=P(b), size=10.5, margin=(0.1, 0.03))

    h2(sl, 5.0, 1.58, 7.8, "Implementation Methodology")
    tb(sl, 5.0, 1.98, 7.8, 0.3, P(("Architecture: process flow", {"bold": True})), size=12, color=GREY, margin=(0, 0))
    steps = [("Ingest", "Notes, PDFs, photos, FHIR, CSV; OCR; Evidence IDs", NAVY, BLUE_F),
             ("Extract", "Rules (+ LLM), JSON output", NAVY, BLUE_F),
             ("Verify facts", "Checks before storing", GREEN, GREEN_F),
             ("Fact store", "SQLite + BM25 index", NAVY, BLUE_F),
             ("Compose", "Template or LLM: atomic cited claims", NAVY, BLUE_F),
             ("Verify claims", "6 checks incl. NLI model", GREEN, GREEN_F),
             ("Clinician UI", "FastAPI + Next.js", "C98A0B", GOLD_F)]
    x, y, w, h, step = 5.0, 2.32, 1.0, 1.08, 1.138
    for i, (t, d, c, f) in enumerate(steps):
        box(sl, x + i * step, y, w, h, fillc=f, line=c, lw=1.5, name=f"Flow {i+1}",
            paras=[P((t, {"bold": True, "color": c, "size": 11}), align="c", after=3), P(d, align="c")],
            size=9, anchor="t", margin=(0.04, 0.07))
        if i:
            arrow(sl, x + i * step - (step - w), y + h / 2, x + i * step, y + h / 2)

    tb(sl, 5.0, 3.56, 3.3, 0.3, P(("Development workflow: build, measure, fix", {"bold": True})), size=12, color=GREY, margin=(0, 0))
    wf = ["Generator gives ground-truth facts",
          "Noisy Indian-style notes",
          "Build layers, working MVP first",
          "Benchmark: 2,482 injected errors",
          "Fix, rerun; TEST scored once"]
    for i, t in enumerate(wf):
        yy = 3.92 + i * 0.6
        box(sl, 5.0, yy, 3.3, 0.5, fillc="FFFFFF", line=NAVY, lw=1, radius=0.12, name=f"Workflow {i+1}",
            paras=P(t), size=11, margin=(0.5, 0.02))
        circle(sl, 5.08, yy + 0.08, 0.34, GOLD, str(i + 1), size=12)

    tb(sl, 8.5, 3.56, 4.33, 0.3, P(("Working prototype (real screenshot)", {"bold": True})), size=12, color=GREY, margin=(0, 0))
    picture(sl, os.path.join(HERE, "n06_chip_source_crop.png"), 8.5, 3.92, 4.33, name="Prototype screenshot")
    tb(sl, 8.5, 6.42, 4.33, 0.62,
       [P("Uploaded scan: the source viewer (right) highlights the cited line and shows its OCR confidence.", after=2),
        P(("Live demo: ", {"bold": True, "italic": False, "color": NAVY}),
          (DEMO_URL.replace("https://", ""), {"italic": False, "color": "1D4ED8", "link": DEMO_URL, "size": 9.5}), after=1),
        P(("Code: ", {"bold": True, "italic": False, "color": NAVY}),
          (REPO_URL.replace("https://", ""), {"italic": False, "color": "1D4ED8", "link": REPO_URL, "size": 9.5}))],
       size=10, italic=True, color=GREY, margin=(0, 0))
    footer(sl, "Screenshot on synthetic data. The live demo offers local and Vertex AI OCR (rate-limited); hosted AI is used only with synthetic or de-identified records.")


def slide_feas(sl):
    header(sl, "FEASIBILITY AND VIABILITY")
    box(sl, 0.5, 1.68, 4.15, 4.35, fillc="EEF3FA", line=NAVY, lw=1.75, radius=0.04, name="Feasibility panel")
    tb(sl, 0.7, 1.78, 3.8, 0.38, P(("Feasibility Analysis", {"bold": True})), size=17, color=NAVY, margin=(0, 0))
    tb(sl, 0.7, 2.14, 3.8, 0.26, P("Built, running and measured, not just planned"), size=11, italic=True, color=GREY, margin=(0, 0))
    items = [("Technical", "Built: FastAPI, Next.js, ONNX NLI on CPU; 0.03 s per patient"),
             ("Data", "Own synthetic generator; labels known by construction; no real patient data"),
             ("Resources", "6-member team; one laptop; LLM and Vertex AI optional"),
             ("Scalability", "Per-document extraction, per-patient index; swappable models; FHIR in"),
             ("Practicability", "Works on notes, PDFs and phone photos; Indian brands and OD / BD / TDS")]
    for i, (a, b) in enumerate(items):
        yy = 2.5 + i * 0.7
        circle(sl, 0.7, yy + 0.06, 0.3, "2E8B57", "\u2713", size=13, font="Segoe UI Symbol")
        tb(sl, 1.12, yy, 3.45, 0.68, [P((a, {"bold": True, "color": NAVY})), P(b)], size=11.5, margin=(0, 0))

    h2(sl, 4.9, 1.65, 3.2, "Challenges & Risks", color=RED, size=17)
    h2(sl, 8.3, 1.65, 4.5, "Mitigation Strategies", color=GREEN, size=17)
    risks = [("No real clinical data", "Synthetic data, clearly stated; held-out TEST set scored once"),
             ("Synthetic notes too clean", "Typos, abbreviations, squashed spacing in 30% of lines"),
             ("LLM output not stable", "Strict JSON, full sentences, retries; LLM claims re-verified"),
             ("Verifier rejects true facts", "Held claims shown for review; false holds measured: 1.5%"),
             ("OCR misreads a drug or dose", "Per-line confidence; weak lines held; review beside original"),
             ("API cost, limits, venue Wi-Fi", "Fully offline mode: rules + local OCR + CPU NLI; no API needed")]
    for i, (a, b) in enumerate(risks):
        yy = 2.1 + i * 0.66
        box(sl, 4.9, yy, 3.05, 0.56, fillc=RED_F, line=RED, lw=1, radius=0.06, name=f"Risk {i+1}",
            paras=P((a, {"bold": True, "color": "8B1E1E"}), align="c"), size=11.5)
        arrow(sl, 7.95, yy + 0.28, 8.3, yy + 0.28)
        box(sl, 8.3, yy, 4.53, 0.56, fillc=GREEN_F, line=GREEN, lw=1, radius=0.06, name=f"Mitigation {i+1}",
            paras=P(b), size=11, margin=(0.1, 0.02))

    h2(sl, 0.5, 6.1, 9, "Staged build: all three phases built and evaluated", size=15)
    phases = [("Phase 1  \u2713", "Vertical slice: extraction, verifier checks 1-3, dashboard + source viewer"),
              ("Phase 2  \u2713", "Currency + coverage checks, timeline, Q&A with abstention, error injection"),
              ("Phase 3  \u2713", "Held-out TEST set, ablation, RBAC + audit log, offline mode, upload + OCR")]
    for i, (a, b) in enumerate(phases):
        xx = 0.5 + i * 4.2
        box(sl, xx, 6.47, 3.93, 0.6, fillc=GOLD_F, line="D9A21B", lw=1.25, radius=0.08, name=f"Phase {i+1}",
            paras=[P((a, {"bold": True, "color": NAVY, "font": "Segoe UI Symbol" if False else FONT})), P(b)],
            size=10.5, margin=(0.1, 0.03))
        if i:
            arrow(sl, xx - 0.27, 6.77, xx, 6.77)


def results_strip(sl, y=5.62):
    tb(sl, 0.5, y, 12.33, 0.3,
       P(("Measured on 30 unseen synthetic patients ", {"bold": True, "color": NAVY}),
         ("(held-out TEST set, 126 notes, 30% line noise)", {"color": GREY})), size=13, margin=(0, 0), anchor="m")
    tiles = [("0 / 615", "hallucinated statements shown (95% CI 0-0.6%)"),
             ("1.00", "fact-extraction F1 (1,092 mentions)"),
             ("54 / 54", "planted safety alerts found; 0 false"),
             ("99.8%", "of 2,482 injected errors caught"),
             ("1.5%", "correct claims held for review")]
    w = (12.33 - 4 * 0.15) / 5
    for i, (a, b) in enumerate(tiles):
        stat(sl, 0.5 + i * (w + 0.15), y + 0.36, w, 0.98, a, b, big_size=24, label_size=10.5)


def slide_impact(sl):
    header(sl, "IMPACT AND BENEFITS", "CliniTrace: every summary statement traceable to the medical record")
    h2(sl, 0.5, 1.58, 6, "Impact on Target Audience")
    aud = [("Doctors", "30-sec / 2-min / full summary views; click any statement to see its highlighted source line", NAVY),
           ("Nurses and ward staff", "SBAR handover: current meds, allergies, recent changes and open alerts on one screen; add a photo of a paper report", "2C6FB7"),
           ("Admins and quality reviewers", "Hash-chained audit log and evaluation dashboard: what the AI said, what evidence it used, how often it was wrong", "5B5FB5"),
           ("Patients (indirect)", "Lower risk of a missed allergy, a stopped drug still listed as current, or a forgotten pending test", GREEN)]
    for i, (a, b, c) in enumerate(aud):
        yy = 2.0 + i * 0.89
        box(sl, 0.5, yy, 6.0, 0.8, fillc="EEF3FA", line=c, lw=1.25, radius=0.06, name=f"Audience {i+1}",
            paras=[P((a, {"bold": True, "color": c, "size": 13.5}), after=1), P(b)], size=11, margin=(0.15, 0.04))

    h2(sl, 6.85, 1.58, 6, "Key Benefits")
    ben = [("Social", RED, ["Fewer missed allergies, stopped drugs and pending tests", "Every statement checkable at its source", 'Says "Not documented" instead of guessing']),
           ("Economic", GREEN, ["Less chart-review time (to be measured in a pilot)", "Open-source stack on a laptop CPU", "Works on records hospitals already hold"]),
           ("Environmental", TEAL, ["Digital handover replaces printed summaries", "Small CPU models; LLM optional", "Fully offline mode, no GPU"]),
           ("Community", PURPLE, ["Built for Indian OPD notes: brands, OD / BD / TDS", "FHIR in: a path to ABDM", "Open and auditable; Hindi / Marathi next"])]
    w, h = 2.92, 1.67
    for i, (t, c, bl) in enumerate(ben):
        xx = 6.85 + (i % 2) * (w + 0.09)
        yy = 2.0 + (i // 2) * (h + 0.1)
        box(sl, xx, yy, w, h, fillc="FFFFFF", line=c, lw=1.5, radius=0.04, kind=MSO_SHAPE.RECTANGLE, name=f"Benefit {t}")
        box(sl, xx, yy, w, 0.36, fillc=c, kind=MSO_SHAPE.RECTANGLE, name=f"Benefit {t} head",
            paras=P((t, {"bold": True, "color": "FFFFFF"}), align="c"), size=13)
        tb(sl, xx + 0.05, yy + 0.42, w - 0.1, h - 0.46, [P(b, bullet=c, after=3) for b in bl], size=10.5, margin=(0.06, 0))
    results_strip(sl)
    footer(sl, "Decision-support tool: a clinician reviews every output. Synthetic data only; no clinical validation or review-time study yet.")


def slide_refs(sl):
    header(sl, "RESEARCH AND REFERENCES", "Research that shaped the design, and every dataset and open-source tool we credit")
    h2(sl, 0.5, 1.58, 4.6, "Research Work and References", size=17)
    h2(sl, 5.35, 1.58, 3.0, "How it shapes CliniTrace", color=GREEN, size=17)
    refs = [("Maynez et al., ACL 2020. ", "On Faithfulness and Factuality in Abstractive Summarization", "aclanthology.org/2020.acl-main.173",
             "Summarizers hallucinate; entailment tracks faithfulness. Basis for the NLI check."),
            ("Lewis et al., NeurIPS 2020. ", "Retrieval-Augmented Generation for Knowledge-Intensive NLP", "arxiv.org/abs/2005.11401",
             "Answer from retrieved evidence. Basis for per-patient BM25 retrieval in Q&A."),
            ("Harkema et al., J Biomed Inform 2009. ", "ConText: negation, experiencer and temporal status", "pmc.ncbi.nlm.nih.gov/articles/PMC2757457",
             "Negated, historical and family mentions. Basis for our own assertion rules."),
            ("He et al., ICLR 2023. ", "DeBERTaV3: improving DeBERTa with ELECTRA-style pre-training", "arxiv.org/abs/2111.09543",
             "The NLI model family in the verifier (nli-deberta-v3-xsmall, ONNX, CPU)."),
            ("Du et al., 2020. ", "PP-OCR: A Practical Ultra Lightweight OCR System", "arxiv.org/abs/2009.09941",
             "Models behind local OCR (RapidOCR runs PP-OCR on CPU)."),
            ("Wilson, JASA 1927. ", "Probable inference, the law of succession, and statistical inference", "doi.org/10.1080/01621459.1927.10502953",
             "Wilson 95% confidence intervals on every reported rate.")]
    for i, (a, b, link, how) in enumerate(refs):
        yy = 2.02 + i * 0.81
        box(sl, 0.5, yy, 4.6, 0.72, fillc="EEF3FA", line=NAVY, lw=1.25, radius=0.06, name=f"Ref {i+1}",
            paras=[P((a, {"bold": True, "color": NAVY}), (b, {"bold": True})),
                   P((link, {"size": 9.5, "color": "1D4ED8", "link": "https://" + link}))],
            size=10.5, margin=(0.12, 0.03))
        arrow(sl, 5.1, yy + 0.36, 5.35, yy + 0.36)
        box(sl, 5.35, yy, 2.95, 0.72, fillc=GREEN_F, line=GREEN, lw=1.25, radius=0.06, name=f"How {i+1}",
            paras=P(how), size=10, color="374151", margin=(0.1, 0.03))

    def panel(y, h, title, c, paras, name):
        box(sl, 8.55, y, 4.28, h, fillc="FFFFFF", line=c, lw=1.5, kind=MSO_SHAPE.RECTANGLE, name=name)
        box(sl, 8.55, y, 4.28, 0.36, fillc=c, kind=MSO_SHAPE.RECTANGLE, name=name + " head",
            paras=P((title, {"bold": True, "color": "FFFFFF"}), align="c"), size=13.5)
        tb(sl, 8.62, y + 0.4, 4.14, h - 0.44, paras, size=10.5, margin=(0.06, 0.02), name=name + " body")

    panel(2.02, 1.72, "Datasets (credited)", NAVY,
          [P(("Own synthetic generator: ", {"bold": True, "color": NAVY}), "every patient, note, lab and label; no real patient data. dev 5, dev-noisy 30, held-out TEST 30 patients.", after=3),
           P(("Synthea (MITRE): ", {"bold": True, "color": NAVY}), "FHIR format our loader accepts (Apache-2.0). ",
             ("github.com/synthetichealth/synthea", {"color": "1D4ED8", "link": "https://github.com/synthetichealth/synthea"}), after=3),
           P(("Sample uploads: ", {"bold": True, "color": NAVY}), "rendered synthetic documents (fictional patient).")],
          "Datasets")
    panel(3.88, 1.72, "Open-source tools (used)", GREEN,
          [P("FastAPI, Pydantic, Uvicorn; Next.js / React, Tailwind CSS; SQLite; ONNX Runtime + nli-deberta-v3-xsmall; RapidOCR (PP-OCR), PyMuPDF, OpenCV, Pillow; pypdf, python-docx", after=3),
           P(("Optional cloud: ", {"bold": True, "color": GREEN}), "Gemini API (summaries), Vertex AI (OCR), synthetic data only")],
          "Tools")
    panel(5.74, 1.0, "Standards and context", PURPLE,
          [P("HL7 FHIR, SNOMED CT / ICD-10 / RxNorm subsets, ABDM, DPDP Act 2023: context for future work. No compliance is claimed.")],
          "Standards")
    footer(sl, "Open-source components and datasets are credited as the hackathon rules require. Licences to be re-checked before any release.")


def slide_results(sl):
    header(sl, "RESULTS ON UNSEEN PATIENTS",
           "Held-out TEST set: 30 synthetic patients, 126 notes, 30% line noise, new seed, scored once")
    h2(sl, 0.5, 1.58, 5.2, "Headline numbers", size=17)
    tiles = [("0 / 615", "hallucinated statements shown\n95% CI 0-0.6%"),
             ("1.000", "fact-extraction F1\n1,092 mentions"),
             ("54 / 54", "planted safety alerts found\n0 false alerts"),
             ("0.8%", "omission: must-show items missing\n2 of 246"),
             ("1.5%", "correct claims held for review\n9 of 612"),
             ("0.03 s", "per patient; same input,\nsame output")]
    w, h = 2.55, 1.42
    for i, (a, b) in enumerate(tiles):
        xx = 0.5 + (i % 2) * (w + 0.15)
        yy = 2.02 + (i // 2) * (h + 0.15)
        box(sl, xx, yy, w, h, fillc=BLUE_F, line="9DB3D1", lw=1, name=f"Stat {i+1}",
            paras=[P((a, {"bold": True, "size": 30, "color": NAVY}), align="c", after=2)] +
                  [P((ln, {"size": 11}), align="c") for ln in b.split("\n")], margin=(0.06, 0.04))
    tb(sl, 0.5, 6.73, 5.25, 0.32, P(("Q&A, strict score: ", {"bold": True, "color": NAVY}), "178 / 204 = 87.3% (CI 82.0-91.2%)"),
       size=12, margin=(0, 0), anchor="m")

    h2(sl, 6.05, 1.58, 6.8, "The verifier earns its place: 2,482 injected errors", size=17)
    cats = ["All error types (2,482)", "Wrong drug", "Fabricated allergy", "Missing citation", "Wrong citation",
            "Negation flip", "Stopped drug shown as current", "Wrong frequency"]
    full = [0.9976, 1.0, 1.0, 1.0, 0.99, 1.0, 1.0, 1.0]
    nli = [0.792, 0.319, 0.60, 0.677, 0.69, 0.796, 0.881, 0.933]
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series("Full verifier (6 checks)", full)
    cd.add_series("NLI model alone", nli)
    gf = sl.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(6.05), Inches(2.0), Inches(6.78), Inches(4.25), cd)
    gf.name = "Error injection chart"
    ch = gf.chart
    ch.font.name = FONT
    ch.font.size = Pt(11)
    ch.font.color.rgb = rgb(DARK)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.TOP
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(11)
    ca = ch.category_axis
    ca.reverse_order = True
    ca.format.line.color.rgb = rgb("9CA3AF")
    ca.has_major_gridlines = False
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale, va.major_unit = 0, 1.13, 0.25
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = rgb("E5E7EB")
    va.tick_labels.number_format = '0%'
    va.tick_labels.number_format_is_linked = False
    va.format.line.fill.background()
    va.visible = False
    plot = ch.plots[0]
    plot.gap_width = 45
    plot.overlap = -5
    for s, c in zip(plot.series, (NAVY, GOLD)):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = rgb(c)
        s.invert_if_negative = False
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = '0.0%'
    dl.number_format_is_linked = False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(10)
    dl.font.color.rgb = rgb(DARK)
    box(sl, 6.05, 6.36, 6.78, 0.7, fillc=GOLD_F, line="D9A21B", lw=1.25, radius=0.08, name="Chart takeaway",
        paras=P(("An NLI model alone misses 2 in 3 wrong-drug errors. ", {"bold": True, "color": NAVY}),
                "The rule checks (citation, exact entity, numbers, dates, currency) catch them; NLI adds the last bit on wrong citations."),
        size=11, margin=(0.14, 0.04))
    footer(sl, "Scores are an upper bound: TEST comes from the same generator family as the dev sets. Method and all tables: RESULTS.md.")


def slide_limits(sl):
    header(sl, "OCR, LLM AND HONEST LIMITS",
           "Paper records, an optional LLM, and what we corrected after an external review")
    h2(sl, 0.5, 1.58, 6.3, "Photos and scans: OCR with a human check", size=17)
    picture(sl, os.path.join(HERE, "n13_review_local_crop.png"), 0.5, 2.0, 6.3, name="OCR review screenshot")
    # 1425x818 crop at 6.3in wide -> 3.62in tall: ends ~5.62
    box(sl, 0.5, 5.78, 6.3, 1.27, fillc=BLUE_F, line="9DB3D1", lw=1, radius=0.05, name="OCR facts",
        paras=[P(("Local OCR (RapidOCR, CPU): ", {"bold": True, "color": NAVY}), "most lines 97-100% confidence, 1-3 s per file.", after=3),
               P(("Handwriting test: ", {"bold": True, "color": RED}), 'local OCR read "Glycomet" as "Glycome+" at 100% confidence; Vertex AI (Gemini 3.5 Flash) read it correctly (try it in the live demo).', after=3),
               P(("So: ", {"bold": True, "color": NAVY}), "every line keeps its confidence, weak lines hold the claim, and the transcript is reviewed beside the original.")],
        size=10.5, anchor="t", margin=(0.14, 0.06))

    def card(y, h, title, c, fc, paras, name):
        box(sl, 7.1, y, 5.73, h, fillc=fc, line=c, lw=1.25, radius=0.04, name=name,
            paras=[P((title, {"bold": True, "color": c, "size": 14}), after=4)] + paras,
            size=12, anchor="t", margin=(0.16, 0.08))

    card(1.62, 1.72, "Q&A: corrected after an external review", RED, RED_F,
         [P("First reported 202 / 204. A stricter scorer showed denied problems were answered \"Not documented\".", bullet=RED, after=2),
          P(("Official strict score: 178 / 204 = 87.3% ", {"bold": True}), "(CI 82.0-91.2%).", bullet=RED, after=2),
          P("Fixed with regression tests: 239 / 240 on TEST, but no longer a held-out result.", bullet=RED)],
         "Q&A card")
    card(3.46, 1.38, "LLM summaries (Gemini 2.5 Flash, optional)", NAVY, BLUE_F,
         [P("0 hallucinations in 178 verified claims: a small sample, not a rate.", bullet=NAVY, after=2),
          P("Fragments like \"Type 2 DM\" made the verifier hold ~45% of correct claims; full-sentence claims fixed it.", bullet=NAVY)],
         "LLM card")
    card(4.96, 2.1, "Limits we state up front", "8A6100", GOLD_F,
         [P("Synthetic data from one generator family: scores are an upper bound.", bullet="C98A0B", after=2),
          P("No clinical validation and no review-time study with clinicians yet.", bullet="C98A0B", after=2),
          P("OCR tested only on rendered synthetic documents.", bullet="C98A0B", after=2),
          P("Extractor and grader share one drug lexicon.", bullet="C98A0B", after=2),
          P("Gemini returned HTTP 503 errors: LLM figures cover only 11 patients.", bullet="C98A0B")],
         "Limits card")
    footer(sl, "Live demo: local and Vertex AI OCR, Vertex capped at 5 files per visitor per hour. Online calls use synthetic records only and are audit-logged.")


def duplicate_blank(prs, src_idx):
    """Add a slide that copies the logos of slide src_idx (pictures share the image parts)."""
    src = prs.slides[src_idx]
    new = prs.slides.add_slide(src.slide_layout)
    for sh in list(new.shapes):
        remove(sh)
    for sh in src.shapes:
        if sh.shape_type == 13:  # picture
            el = copy.deepcopy(sh._element)
            rid = el.xpath(".//a:blip/@r:embed")[0]
            part = src.part.related_part(rid)
            new_rid = new.part.relate_to(part, src.part.rels[rid].reltype)
            el.xpath(".//a:blip")[0].set(qn("r:embed"), new_rid)
            new.shapes._spTree.append(el)
    return new


def move_slide(prs, old, new):
    lst = prs.slides._sldIdLst
    el = list(lst)[old]
    lst.remove(el)
    lst.insert(new, el)


def build(with_results, out_path):
    prs = Presentation(TEMPLATE)
    # drop the "Important instructions" slide
    lst = prs.slides._sldIdLst
    last = list(lst)[6]
    prs.part.drop_rel(last.rId)
    lst.remove(last)
    s = prs.slides
    slide_title(s[0]); slide_idea(s[1]); slide_tech(s[2]); slide_feas(s[3]); slide_impact(s[4]); slide_refs(s[5])
    if with_results:
        r1 = duplicate_blank(prs, 4); slide_results(r1)
        r2 = duplicate_blank(prs, 4); slide_limits(r2)
        move_slide(prs, 6, 5)
        move_slide(prs, 7, 6)
    prs.save(out_path)
    print("wrote", out_path)


os.makedirs(OUT, exist_ok=True)
build(False, os.path.join(OUT, "CliniTrace_TechFiesta_6slides.pptx"))
build(True, os.path.join(OUT, "CliniTrace_TechFiesta_with_results.pptx"))
