"""Readable native Durably company claim-risk report (v93).

v93.73 visual identity -- "Signal": replaces v93.72's "The Ledger" after direct user feedback
that its muted sage/ink palette read as "grey and dull" and that text throughout felt too
cramped. Crisp near-white background, deep indigo-navy ink, Manrope for headings/numbers/
labels (registered from fonts/, falling back to Helvetica-Bold if the font files are ever
unavailable -- see DISPLAY_BOLD/DISPLAY_MEDIUM/DISPLAY_REGULAR), and risk rendered as a solid,
vividly-coloured rounded pill (_RiskBadge) with white bold text -- a live signal rather than a
recorded verdict. Colour is bolder and more saturated throughout (coral-red/amber/emerald risk
colours, indigo-tinted "greys" instead of neutral ones), and spacing (paragraph leading, card
padding, inter-section gaps) is more generous to address the "stuck together" complaint.

The live /api/report/pdf endpoint calls build_company_report_pdf(data). Main body text is
9.6 pt; most reading content (claim cards, methodology) is 8.8 pt, and the appendix table is
8.0 pt to keep a many-row inventory manageable. Several secondary/chrome elements (card
labels, legal-basis badges, the footer) are intentionally smaller, down to 6.5 pt, and are
not covered by those figures.
The report's CORE narrative targets 2-4 pages, protected by reducing the amount of detail
rather than shrinking fonts (see the pagination note on build_company_report_pdf further
down); the full claim-inventory appendix is then always added IN FULL on top of that, so
a scan with many distinct findings can legitimately produce a longer PDF -- this is
expected, not a bug.
"""
from __future__ import annotations

import io
import re
from collections import Counter
from copy import deepcopy
from html import escape as _escape
from pathlib import Path
from urllib.parse import urlparse

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

PAGE_W, PAGE_H = A4
MARGIN_X = 13 * mm
MARGIN_TOP = 10 * mm
MARGIN_BOTTOM = 13 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X

# v93.73: "Signal" -- registers Manrope (SIL OFL, bundled under fonts/) for headings, scores
# and claim titles. Replaces v93.72's "The Ledger" (Roboto Slab, muted sage/ink palette) after
# direct user feedback that its low-saturation palette read as "grey and dull" rather than
# official -- Manrope's confident, geometric extra-bold weight carries a vivid, high-contrast
# palette (see the colour block below) much better than a slab serif suited to a muted one.
# Registration is wrapped in a try/except: a missing or unreadable font file (e.g. a deploy
# that didn't carry the fonts/ directory) must degrade to a built-in bold sans rather than take
# down report generation, since this runs on every /api/report/pdf request.
_FONT_DIR = Path(__file__).resolve().parent / "fonts"
try:
    pdfmetrics.registerFont(TTFont("Manrope-ExtraBold", str(_FONT_DIR / "Manrope-ExtraBold.ttf")))
    pdfmetrics.registerFont(TTFont("Manrope-Bold", str(_FONT_DIR / "Manrope-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("Manrope-Medium", str(_FONT_DIR / "Manrope-Medium.ttf")))
    DISPLAY_BOLD, DISPLAY_MEDIUM, DISPLAY_REGULAR = "Manrope-ExtraBold", "Manrope-Bold", "Manrope-Medium"
except Exception:
    DISPLAY_BOLD, DISPLAY_MEDIUM, DISPLAY_REGULAR = "Helvetica-Bold", "Helvetica-Bold", "Helvetica"

# v93.73: "Signal" -- replaces v93.72's "The Ledger" after direct, explicit user feedback that
# its muted sage/ink/brick palette read as "grey and dull", with a request to be bolder and
# more colourful. Crisp near-white paper, deep indigo-navy ink, and vivid, high-saturation
# risk colours (coral, amber, emerald) carried by solid rounded badges (see _RiskBadge) rather
# than a subdued stamp. Every colour below is reassigned in place (old names kept -- e.g.
# GREY_900 is the same ink as NAVY, GREY_500/700 are blue-tinted, not neutral, so text never
# reads as plain grey) so this is the single place the whole report's palette is defined.
NAVY = colors.HexColor("#1B2559")        # primary ink -- headings, numbers, strong text
TEAL_DARK = colors.HexColor("#3D4A80")   # indigo-blue -- eyebrow labels, card labels
GREEN = colors.HexColor("#0EA05F")       # Low risk (vivid emerald)
GREEN_SOFT = colors.HexColor("#E1F8ED")
AMBER = colors.HexColor("#E08A00")       # Medium risk (vivid amber)
AMBER_SOFT = colors.HexColor("#FFF1D6")
RED = colors.HexColor("#E5473B")         # High / Very high risk (vivid coral-red)
RED_SOFT = colors.HexColor("#FDE9E7")
BLUE_SOFT = colors.HexColor("#EEF1FC")   # panel tint (methodology, regulations)
GREY_900 = colors.HexColor("#1B2559")    # primary text -- same ink as NAVY
GREY_700 = colors.HexColor("#4A5578")    # secondary text -- indigo-tinted, not neutral grey
GREY_500 = colors.HexColor("#6B7398")    # tertiary text, source lines -- indigo-tinted
GREY_300 = colors.HexColor("#DBE0F2")    # rules and borders -- cool blue-lavender, not grey
GREY_100 = colors.HexColor("#F2F4FD")    # subtle panel tint
WHITE = colors.white
PAPER = colors.HexColor("#FDFDFF")       # page background -- crisp near-white, not tinted paper
LINE_DASH = colors.HexColor("#C3CAE8")   # dashed section dividers between findings
HIGHLIGHT_BG = "#FDE87A"                 # vivid highlighter-yellow mark background for a trigger phrase


def _style(name: str, **kwargs) -> ParagraphStyle:
    base = dict(fontName="Helvetica", fontSize=9.0, leading=11.3, textColor=GREY_700)
    base.update(kwargs)
    return ParagraphStyle(name, **base)


# v93.64/v93.71: bumped body/secondary sizes per explicit reviewer feedback that the report
# read as visually dense. v93.71 pushes the rest of the way to the reviewer's own suggested
# ranges ("~10-10.5 pt for running text, at least 8.5-9 pt for relevant explanations"): body
# to 10.0 pt (used for the page-1 opening conclusion), "small"/"quote" (claim cards,
# methodology -- most of the report's actual reading content) to 9.0 pt, and "source" (source
# lines, badges) to 8.0 pt, the low end of what the reviewer flagged as too small at 7.7-7.9.
# The appendix table ("table") is left at 8.0 pt -- it can hold up to hundreds of rows, so its
# size is a genuine space/legibility tradeoff, not an oversight. Chrome/label styles (badges,
# card labels, footer) are left as-is -- they're short, fixed-width UI text, not reading
# content.
# External review: that pass only ever tuned SIZE -- "source" still used GREY_500 (#6B7398),
# which at 8pt is below WCAG AA contrast against white (~4.4:1, needs 4.5:1) and reads as
# "barely visible" since this style carries substantive content throughout the report (legal
# basis, source citations, methodology notes, the "Also:"/"Why this example" lines on every
# claim card) -- not footnote-grade fine print. Darkened to GREY_700 (~7:1), leaving the
# inline <font color="#6B7398">label:</font> prefixes (e.g. "Source:", "Legal basis:") at the
# lighter shade so they still read as de-emphasised labels against the now-readable body text.
ST = {
    "brand": _style("brand", fontName=DISPLAY_BOLD, fontSize=8.0, leading=9.6, textColor=TEAL_DARK),
    "title": _style("title", fontName=DISPLAY_BOLD, fontSize=21.0, leading=22.5, textColor=NAVY),
    "subtitle": _style("subtitle", fontSize=9.2, leading=11.0, textColor=GREY_700),
    "meta": _style("meta", fontSize=8.0, leading=9.5, textColor=GREY_700, alignment=TA_RIGHT),
    "meta_b": _style("meta_b", fontName=DISPLAY_BOLD, fontSize=7.3, leading=8.7, textColor=GREY_500, alignment=TA_RIGHT),
    "section": _style("section", fontName=DISPLAY_BOLD, fontSize=11.5, leading=13.0, textColor=NAVY, spaceBefore=3, spaceAfter=3),
    "body": _style("body", fontSize=10.0, leading=12.6, textColor=GREY_700),
    "body_dark": _style("body_dark", fontSize=10.0, leading=12.6, textColor=GREY_900),
    "small": _style("small", fontSize=9.0, leading=11.2, textColor=GREY_700),
    "small_dark": _style("small_dark", fontSize=9.0, leading=11.2, textColor=GREY_900),
    "source": _style("source", fontSize=8.0, leading=9.6, textColor=GREY_700),
    "quote": _style("quote", fontSize=9.0, leading=11.4, textColor=GREY_900),
    "card_label": _style("card_label", fontName=DISPLAY_BOLD, fontSize=7.3, leading=8.6, textColor=TEAL_DARK),
    "card_num": _style("card_num", fontName=DISPLAY_BOLD, fontSize=19.0, leading=20.0, textColor=NAVY),
    "claim_title": _style("claim_title", fontName=DISPLAY_BOLD, fontSize=10.2, leading=12.2, textColor=NAVY),
    "claim_risk": _style("claim_risk", fontName=DISPLAY_BOLD, fontSize=8.5, leading=10.0, alignment=TA_RIGHT, wordWrap="LTR"),
    "claim_risk_badge": _style("claim_risk_badge", fontName=DISPLAY_BOLD, fontSize=8.2, leading=9.4, alignment=TA_CENTER, textColor=NAVY, wordWrap="LTR"),
    "table": _style("table", fontSize=8.0, leading=9.8, textColor=GREY_700),
    "table_dark": _style("table_dark", fontSize=8.0, leading=9.8, textColor=GREY_900),
    "table_head": _style("table_head", fontName=DISPLAY_BOLD, fontSize=8.0, leading=9.8, textColor=NAVY),
    "footer": _style("footer", fontName="Helvetica-Oblique", fontSize=6.5, leading=7.5, textColor=GREY_500),
}


class _RiskBadge(Flowable):
    """A solid, rounded-rectangle risk pill in the risk's own vivid colour, with bold white
    text -- "Signal"'s replacement for v93.72's neutral-ink _RiskStamp. Where a stamp read as
    a subdued, already-recorded verdict, a solid colour pill is a live signal: it carries the
    risk colour itself (not just a thin ink outline), matching the brief for a bolder, more
    colourful report. Sits inline at the left of a claim card's title row."""

    def __init__(self, label, fill_color, width=22 * mm, height=13 * mm):
        Flowable.__init__(self)
        words = clean_text(label).upper().split()
        self.lines = [" ".join(words)] if words else ["REVIEW"]
        if len(self.lines[0]) > 9 and len(words) > 1:
            self.lines = [words[0], " ".join(words[1:])]
        self.fill = fill_color
        self.width = width
        self.height = height

    def wrap(self, availWidth, availHeight):
        return (self.width, self.height)

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFillColor(self.fill)
        c.roundRect(0, 0, self.width, self.height, 3.2, stroke=0, fill=1)
        c.setFillColor(WHITE)
        font_size = 8.2 if len(self.lines) == 1 else 6.6
        c.setFont(DISPLAY_BOLD, font_size)
        line_gap = font_size + 1.2
        top = self.height / 2.0 + (len(self.lines) - 1) * line_gap / 2.0
        for i, line in enumerate(self.lines):
            c.drawCentredString(self.width / 2.0, top - i * line_gap - font_size * 0.32, line)
        c.restoreState()


def esc(value) -> str:
    return _escape(str(value if value is not None else ""), quote=False)


def clean_text(value) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace(chr(0x2011), "-")).strip()   # the PDF font has no non-breaking hyphen


_DANGLING_TRAIL_WORDS = {
    # English
    "and", "or", "the", "a", "an", "of", "in", "on", "at", "to", "is", "are",
    "with", "by", "for", "as", "that", "this", "not", "no", "its", "it's",
    # Dutch -- the scanner quotes NL website/claim text directly into this report, so an
    # excerpt truncated right after "...duurzame producten en" or "...leveranciers van"
    # needs the same dangling-word guard as the English case.
    "en", "of", "de", "het", "een", "van", "in", "op", "aan", "met", "voor",
    "door", "niet", "geen", "is", "zijn", "dat", "deze", "dit",
    # French -- likewise for FR-quoted excerpts.
    "et", "ou", "le", "la", "les", "de", "du", "des", "dans", "à", "en",
    "pour", "par", "avec", "ce", "cette", "n'est", "pas", "que", "qui",
}


def bounded_text(value, max_chars: int, suffix: str = "…") -> str:
    text = clean_text(value)
    if len(text) <= max_chars:
        return text
    # Reserve room for the suffix up front in every branch below, not just after the fact --
    # appending it to an already-full max_chars-length slice pushed the result past the
    # caller's budget by len(suffix), which matters for a fixed-width table column.
    budget = max(0, max_chars - len(suffix))
    cut = text[:budget].rsplit(" ", 1)[0].rstrip(" ,;:.")
    if not cut or len(cut) < budget * 0.6:
        # Either no space at all within the budget (e.g. a long URL/no-space token scraped
        # from an href/alt attribute), or the trailing word straddling the cutoff is so long
        # that dropping it whole would waste most of the budget -- e.g. "DOC - a-very-long-
        # filename-with-no-spaces.pdf" previously collapsed to just "DOC -." because the only
        # space in the whole string is right before that one long token. Hard-truncate the
        # token itself instead of discarding it outright.
        return text[:budget].rstrip() + suffix
    # Word-boundary truncation can still leave a dangling conjunction/article as the
    # final word (e.g. "...limitations and"), or end partway through an opened-but-
    # never-closed quotation (e.g. "...matching the “Absolute or purity environmental" --
    # the quote mark opened several words earlier, not just on the final word). Keep
    # backing up one word at a time rather than ship a fragment ending in "and." or a
    # dangling, unclosed quote.
    def _unclosed_quote(s):
        return (s.count("“") + s.count("”") + s.count('"')) % 2 == 1
    while cut:
        bare = cut.rsplit(" ", 1)[-1].strip("“”\"'").lower()
        if bare in _DANGLING_TRAIL_WORDS or _unclosed_quote(cut):
            cut = cut.rsplit(" ", 1)[0].rstrip(" ,;:.") if " " in cut else ""
        else:
            break
    if cut:
        return cut + suffix
    # Backing up word-by-word can exhaust the whole cut without ever reaching quote parity --
    # that happens when the unmatched mark sits early in the window, not near the cut point, so
    # trimming from the right never removes it. Falling back to a raw character slice of the
    # full value would reintroduce the exact fragment/dangling-word bug this function exists to
    # prevent, so instead strip quote characters outright from the in-budget prefix (a missing
    # quote mark is far less noticeable than a dangling unclosed one) and re-check for a
    # trailing dangling word once more.
    safe = text[:budget].rsplit(" ", 1)[0].rstrip(" ,;:.")
    safe = safe.replace("“", "").replace("”", "").replace('"', "").rstrip(" ,;:.")
    bare = safe.rsplit(" ", 1)[-1].strip("'").lower() if safe else ""
    if bare in _DANGLING_TRAIL_WORDS and " " in safe:
        safe = safe.rsplit(" ", 1)[0].rstrip(" ,;:.")
    return (safe or text[:budget].rstrip()) + suffix


def first_sentence(value, max_chars=190) -> str:
    text = clean_text(value)
    if not text:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", text)
    if parts and len(parts[0]) <= max_chars:
        return parts[0]
    return bounded_text(text, max_chars)


def _is_unassessed(text):
    return any(x in text for x in ("not assessed", "unassessed", "unknown", "not available", "n/a", "inconclusive"))


def risk_color(risk):
    text = str(risk or "").lower()
    if "high" in text:
        return RED
    if "medium" in text or "elev" in text or "mod" in text:
        return AMBER
    # v93.35: falling straight through to GREEN made an unassessed/unknown value ("Entity
    # context: Not assessed") render with the same colour as a genuine low-risk result --
    # visually indistinguishable from "we checked and it's fine". Grey reads as neutral/no
    # data, not as reassurance.
    if _is_unassessed(text):
        return GREY_500
    return GREEN


def risk_soft(risk):
    text = str(risk or "").lower()
    if "high" in text:
        return RED_SOFT
    if "medium" in text or "elev" in text or "mod" in text:
        return AMBER_SOFT
    if _is_unassessed(text):
        return GREY_100
    return GREEN_SOFT


def risk_rank(claim):
    # v93.61: "very" in risk alone treated "Very low" identically to "Very high" (both matched
    # the same substring check and got rank 4) -- confirmed live. "Very high"/"Very low" are
    # now told apart, and an unrecognised/unassessed value gets its own lowest rank instead of
    # silently collapsing to the same rank as a genuine "Low".
    risk = str(claim.get("risk_level") or claim.get("risk") or "").strip().lower()
    if "very" in risk and "low" in risk:
        return 0
    if "very" in risk and "high" in risk:
        return 4
    if "high" in risk:
        return 3
    if "medium" in risk or "elev" in risk or "moderate" in risk:
        return 2
    if "low" in risk:
        return 1
    return -1


def is_material(claim):
    typ = str(claim.get("claim_type") or claim.get("type") or "").lower()
    return not (typ.startswith("no material") or typ.startswith("no major"))


def claim_title(claim):
    return clean_text(claim.get("claim_type") or claim.get("type") or "Sustainability claim")


def claim_risk(claim):
    return clean_text(claim.get("risk_level") or claim.get("risk") or "Review")


def legal_basis_label(claim):
    # v93.34: this always re-derived a hardcoded label from legal_basis_category, diverging
    # from the backend's actual stored legal_basis_label ("Potentially Prohibited (EmpCo
    # Annex I)" / "Problematic, not automatically prohibited (case-by-case)") -- the same
    # divergence already fixed in the frontend's legalBasisBadgeLabel(). Prefer the stored
    # label; only fall back to a derived one when it is absent (e.g. an older cached result).
    # v93.35: the "no material claim retained" placeholder (_build_once's fallback `material`
    # dict when a scan has zero findings) has no legal_basis_category/label at all, so this
    # fell through to the "Problematic, not automatically prohibited (case-by-case)" default
    # -- a direct contradiction next to "No material claim signal retained" on the same card.
    # A claim that isn't material has no legal-basis category to report at all.
    if not is_material(claim):
        return "", None
    stored = clean_text(claim.get("legal_basis_label") or "")
    if stored:
        color = RED if str(claim.get("legal_basis_category") or "").lower() == "prohibited" else AMBER
        return stored, color
    if str(claim.get("legal_basis_category") or "").lower() == "prohibited":
        # v93.71: "EmpCo Annex I" is legally imprecise -- EmpCo amends the Unfair Commercial
        # Practices Directive; the new per-se-unfair practices sit in THAT directive's Annex I.
        return "Potentially Prohibited (UCPD Annex I, as amended by EmpCo)", RED
    return "Problematic, not automatically prohibited (case-by-case)", AMBER


def legal_basis_explanation_text(claim, max_chars=220):
    """External review (ChatGPT): the report showed a legal-basis CATEGORY badge ("Potentially
    Prohibited (UCPD Annex I, as amended by EmpCo)") but never the actual explanation of what
    that category means or which article it rests on -- app.py's classify_legal_basis() already
    computes a real, article-level explanation ('legal_basis_short', e.g. citing UCPD Article
    12(a)/(b) or Annex I as amended by EmpCo, with the automatic-vs-case-by-case distinction
    and, where relevant, the 27 September 2026 EmpCo application date) for exactly this purpose,
    but report_pdf.py never rendered it -- a reader saw the label, never the grounding. Returns
    "" for a non-material claim (no legal-basis category applies) or when the backend didn't
    supply one (an older cached result), so callers can omit the line entirely rather than show
    a blank "Legal basis:" prefix."""
    if not is_material(claim):
        return ""
    return bounded_text(claim.get("legal_basis_short") or "", max_chars)


# External review (ChatGPT): "leg kort uit wat de score meet en welke grenzen bij de
# risiconiveaus horen" -- app.py's level() bands scores into four equal 25-point tiers
# (0-24/25-49/50-74/75-100); the report never stated those bounds anywhere.
_SCORE_TIER_LEGEND = "Score bands: Low 0–24 · Medium 25–49 · High 50–74 · Very high 75–100."

# External code review, point 10: these two explanations (how scores are weighted, how
# findings are grouped/selected for the "Top finding"/"Additional findings" detail) used to be
# two full paragraphs on page 1, between the score cards and "What needs attention" -- "lange
# teksten over groepering, selectie... en scoreweging... onderbreekt het overzicht" (interrupts
# the overview). Page 1 now gets one short pointer each (see _build_once()); the full text
# moved here, into the METHODOLOGY card on the context page, for the reader who wants it.
_SCORE_WEIGHTING_METHODOLOGY_NOTE = (
    "Scores weight the wording of retained claims most heavily, then evidence gaps, external context and "
    "sector exposure; several findings of the same type raise the result but are capped so one repeated wording "
    "pattern cannot dominate it. The same quoted passage can appear under more than one claim category when it "
    "raises more than one distinct issue — this is not double-counted evidence of a single wording problem.")
_FINDING_SELECTION_METHODOLOGY_NOTE = (
    "Similar claims are grouped together; the highest-priority groups are shown in detail on page 1/2, each with "
    "the clearest example found — the most serious occurrence, preferring an exact, sourced quote when there's a "
    "choice. Every other retained finding still appears, with a short excerpt and its source, in the full list of "
    "findings at the end of this report.")


def score_relationship_text(data, max_chars=320):
    """External review (ChatGPT): "licht de verhouding tussen totaalscore, milieuscore en
    sociale score toe" -- the report showed three score cards side by side with no
    explanation of how they relate. app.py's why_score.global already states this exactly
    (a weighted combination of the green and social scores, calibrated so neither one
    automatically dominates); this only surfaces it. Falls back to a generic but still
    accurate sentence when the backend didn't supply one (an older cached result)."""
    raw = clean_text((data.get("why_score") or {}).get("global") or "")
    if raw:
        return bounded_text(raw, max_chars)
    return "The overall score is a weighted combination of the green and social scores below; neither one automatically dominates the result."


def claim_source(claim, max_name=None):
    source = clean_text(claim.get("source_label") or claim.get("source_url") or "Reviewed material")
    if source.startswith("http"):
        parsed = urlparse(source)
        filename = parsed.path.rsplit("/", 1)[-1]
        source = filename or parsed.netloc.replace("www.", "")
    if max_name:
        source = bounded_text(source, max_name)
    # a statement taken from a document of the parent/group company says so: it describes the group's policy
    issuer = clean_text(claim.get("source_group_issuer") or "")
    if issuer:
        source = f"{bounded_text(source, 60)} (group document, {issuer})"
    # the page of a PDF the wording was found on ("p. 12"), so the reader can go straight to it
    page = clean_text(claim.get("source_page") or "")
    if page:
        source = f"{source}, {page}"
    # v98.3: the same sentence is on more pages ("100% recyclable packaging." on three product pages): say so instead of "source unclear"
    also = claim.get("source_also_on") or []
    if isinstance(also, (list, tuple)) and also:
        source = f"{source} (+{len(also)} more page{'s' if len(also) != 1 else ''})"
    return source


def sources_line(occurrences, max_chars):
    """Up to two distinct sources joined by "; ", each with its PDF page, within max_chars: the source NAME is shortened to make room, so
    the page number ("p. 12") is never the part that gets cut off."""
    items = []
    for name_chars in (80, 60, 45, 35, 28, 22, 16):
        items = list(dict.fromkeys(claim_source(x, name_chars) for x in occurrences))[:2]
        line = "; ".join(items)
        if len(line) <= max_chars:
            return line
        if len(items) == 2 and len(items[0]) <= max_chars:
            return items[0]
    return bounded_text(items[0], max_chars) if items else ""


def trigger_phrase(claim):
    phrase = clean_text(claim.get("matched_phrase") or "")
    if phrase:
        return phrase
    terms = claim.get("problematic_terms") or []
    return clean_text(terms[0]) if terms else ""


# External code review, point 12: a short excerpt built around the matched phrase could cut
# off a negation sitting just before it ("Product A is NOT carbon neutral" -> "...is carbon
# neutral", reversing the actual statement) when the before-window's budget landed between the
# negation and the phrase. _NEGATION_RE covers the common EN/NL denial words this scan's own
# claim wording can use.
_NEGATION_RE = re.compile(r"\b(not|never|without|isn't|doesn't|cannot|can't|no longer|niet|geen|nooit|zonder)\b", re.I)


def _close_excerpt(snippet, source_text, end, keep_until):
    """A context window that stops inside the source text used to end in the middle of a word with nothing to show it was
    cut ("...we document these attributes of qu"). End it at a word boundary and mark the cut with an ellipsis. The
    flagged phrase (everything up to `keep_until` in `snippet`) is never cut."""
    if end >= len(source_text):
        return snippet
    cut = snippet.rfind(" ")
    if cut > keep_until:
        snippet = snippet[:cut]
    return snippet.rstrip(" ,;:.\u2013-") + "\u2026"


def claim_excerpt(claim, max_chars=220):
    text = clean_text(claim.get("claim_text") or claim.get("claim") or "")
    if len(text) <= max_chars:
        return text
    phrase = trigger_phrase(claim)
    if phrase:
        i = text.lower().find(phrase.lower())
        if i >= 0:
            # v93.61: the before/after context windows here used to be a FIXED 80/110 chars
            # regardless of max_chars. For a small budget (e.g. the appendix table's
            # max_chars=100), "Context: " (9 chars) plus even a modest before-window could by
            # itself eat most of the budget, leaving bounded_text()'s final right-hand cut
            # (which keeps the START of the snippet) nothing to preserve the phrase with --
            # silently dropping the exact wording the excerpt exists to show. Reported live:
            # "certified sustainable" missing from an excerpt built specifically around it.
            # Scale both windows to what's actually left after reserving room for the phrase
            # itself, and fall back to the bare phrase when the budget can't fit anything else.
            if len(phrase) >= max_chars:
                return phrase[:max_chars]
            remaining = max_chars - len(phrase)
            before_budget = min(80, (remaining * 2) // 5)
            prefix_label = "Context: "
            start = max(0, i - before_budget)
            if start:
                next_space = text.find(" ", start)
                if 0 <= next_space < i:
                    start = next_space + 1
            if start and before_budget > len(prefix_label):
                after_budget = max(0, remaining - (i - start) - len(prefix_label))
            else:
                start = i
                after_budget = remaining
            end = min(len(text), i + len(phrase) + after_budget)
            snippet = text[start:end]
            snippet = _close_excerpt(snippet, text, end, (i + len(phrase)) - start)
            if start:
                snippet = prefix_label + snippet
            result = bounded_text(snippet, max_chars)
            # Safety net: if the phrase still didn't survive (e.g. bounded_text's own
            # word-boundary snapping ate further into the budget than estimated above), show
            # the phrase itself rather than an excerpt that silently omits the flagged wording.
            if phrase.lower() not in result.lower():
                result = bounded_text(text[i:i + len(phrase) + after_budget], max_chars)
                if phrase.lower() not in result.lower():
                    return result
            # External code review, point 12: best-effort widen the window to include a
            # negation sitting just before the phrase ("...is NOT carbon neutral" -> dropping
            # "not" reverses what the claim actually says). Only accepted if the phrase still
            # survives in the widened result -- this must never give up the guarantee above.
            negations = list(_NEGATION_RE.finditer(text, max(0, i - 80), i))
            if negations and negations[-1].start() < start and negations[-1].group().lower() not in result.lower():
                wider_start = negations[-1].start()
                wider_after = max(0, remaining - (i - wider_start) - len(prefix_label))
                wider_end = min(len(text), i + len(phrase) + wider_after)
                wider_body = _close_excerpt(text[wider_start:wider_end], text, wider_end, (i + len(phrase)) - wider_start)
                wider_snippet = prefix_label + wider_body
                wider_result = bounded_text(wider_snippet, max_chars)
                if phrase.lower() in wider_result.lower():
                    result = wider_result
            return result
    return bounded_text(text, max_chars)


def highlighted_excerpt(claim, max_chars=220):
    text = esc(claim_excerpt(claim, max_chars))
    # External review: a literal passage quoted from the company's own material read as plain
    # body text, indistinguishable from Durably's own analysis prose around it -- wrap the
    # actual quoted wording in quotation marks. Generic: this is the one function used for the
    # claim card's main quote, its "Also:" alternate occurrences, and the appendix EXCERPT
    # column, so the fix applies everywhere a claim is quoted, not just one view.
    if text:
        if text.startswith("Context: "):
            text = f'Context: “{text[len("Context: "):]}”'
        else:
            text = f'“{text}”'
    phrase = trigger_phrase(claim)
    if not phrase:
        return text
    try:
        return re.sub(re.escape(esc(phrase)), lambda m: f'<b backColor="#FDE87A">{m.group(0)}</b>', text, flags=re.I)
    except re.error:
        return text


def why_text(claim, max_chars=150):
    raw = claim.get("why_flagged") or claim.get("risk_reason") or claim.get("issue") or claim.get("analysis")
    if raw:
        return bounded_text(raw, max_chars)
    phrase = trigger_phrase(claim)
    return bounded_text(f'The wording “{phrase}” requires claim-specific substantiation and audience review.', max_chars)


def evidence_gap_text(claim, max_chars=125):
    evidence = claim.get("evidence_needed")
    if isinstance(evidence, (list, tuple)) and evidence:
        # Truncate at whole-item boundaries rather than mid-item: a semicolon-joined list
        # cut by raw character count can land inside the last item (e.g. "limitations and
        # exclusions" -> "limitations and"), which bounded_text's dangling-word cleanup can
        # only patch up to a point. Keep only as many complete items as fit.
        items = [str(x) for x in evidence[:5]]
        kept, total = [], 0
        for item in items:
            added = (2 if kept else 0) + len(item)
            if kept and total + added > max_chars:
                break
            kept.append(item)
            total += added
        result = "; ".join(kept) if kept else "; ".join(items)
        return result + "." if len(result) <= max_chars else bounded_text(result, max_chars)
    if isinstance(evidence, str) and evidence:
        return bounded_text(evidence, max_chars)
    return "Scope, methodology, evidence period, verification basis and limitations."


def rewrite_text(claim, max_chars=180):
    raw = clean_text(claim.get("suggested_rewrite") or claim.get("rewrite") or "")
    if raw:
        return bounded_text(raw, max_chars)
    typ = claim_title(claim).lower()
    if "label" in typ or "certif" in typ:
        return bounded_text("Name the scheme owner, criteria, independent verifier, audited scope and validity period, or clarify that the wording is not independent certification.", max_chars)
    if "climate" in typ or "carbon" in typ or "offset" in typ:
        return bounded_text("Separate actual reductions from offsets and disclose boundary, baseline, method, residual emissions, offset use and reporting period.", max_chars)
    return bounded_text("Use precise wording and disclose scope, method, evidence, reporting period and limitations.", max_chars)


def ready_to_use_rewrite_text(claim, max_chars=None):
    """The reusable sentence is shown IN FULL: cutting it would drop conditions (plan, independent verifier, publication of the
    findings) that the wording needs to be usable. `max_chars` is only a safety bound for abnormal input."""
    raw = clean_text(claim.get("ready_to_use_rewrite") or "")
    if not raw:
        return ""
    return bounded_text(raw, max_chars) if max_chars and len(raw) > max_chars else raw


def rewrite_note_text(claim, max_chars=480):
    """Why the ready-to-use wording follows EmpCo (or the general rules for a social claim), and when it may be used."""
    raw = clean_text(claim.get("rewrite_note") or "")
    return bounded_text(raw, max_chars) if raw else ""


def rewrite_example_text(claim, max_chars=520):
    """The short FICTIONAL example (an invented company) that illustrates the fill-in template."""
    raw = clean_text(claim.get("rewrite_example") or "")
    return bounded_text(raw, max_chars) if raw else ""


def other_rewrites(cluster, limit=2, max_chars=560):
    """Occurrences in one group (one claim TYPE) can be about different things -- packaging, suppliers, a
    biodegradable bag -- and each gets the rewrite that fits ITS wording. The card shows the representative's
    rewrite in full; this returns [(wording label, template)] for up to `limit` other occurrences whose rewrite
    differs, so no quoted wording is left with a rewrite that does not match it."""
    rep = cluster["representative"]
    seen = {clean_text(rep.get("ready_to_use_rewrite") or "")}
    out = []
    for occ in sorted(cluster["occurrences"], key=lambda o: (-risk_rank(o), -float(o.get("claim_score") or 0))):
        if occ is rep:
            continue
        template = clean_text(occ.get("ready_to_use_rewrite") or "")
        if not template or template in seen:
            continue
        seen.add(template)
        label = trigger_phrase(occ) or bounded_text(clean_text(claim_excerpt(occ, 200)), 40)
        out.append((bounded_text(label, 40), template if len(template) <= 1600 else bounded_text(template, 1600)))
        if len(out) >= limit:
            break
    return out


def _is_verifiable_occurrence(occ):
    """v93.38: has a real, non-generic source AND enough quoted context to actually show
    subject/scope -- a cheap, honest proxy for "can a reader check this", not a claim about
    the text being especially well-written. Deliberately does NOT reward raw length or the
    presence of "100%"/absolute wording -- a second reviewer correctly flagged that neither
    makes an example more representative, just longer or more emphatic."""
    source_ok = claim_source(occ) not in ("", "Reviewed material")
    text_ok = len(clean_text(claim_excerpt(occ, 4000))) >= 40
    return source_ok and text_ok


def _occurrence_severity_key(occ):
    return (risk_rank(occ), float(occ.get("claim_score") or 0))


def cluster_claims(data):
    rows = list(data.get("claim_inventory") or data.get("findings") or [])
    if not rows:
        rows = list(data.get("green_findings") or []) + list(data.get("social_findings") or [])
    clusters = {}
    for raw in rows:
        if not isinstance(raw, dict) or not is_material(raw):
            continue
        item = dict(raw)
        key = claim_title(item).lower()
        clusters.setdefault(key, {"occurrences": []})["occurrences"].append(item)
    out = list(clusters.values())
    for c in out:
        occs = c["occurrences"]
        # v93.38: a second review correctly identified that ranking the GROUP by whatever
        # occurrence ends up chosen as the representative lets the choice of example silently
        # decide the group's priority -- a rare but severe occurrence could lose to a common,
        # milder one and never surface at all if the group itself then ranked too low to make
        # the top 3. Group priority must be the group's own WORST (highest-severity) member,
        # computed independently of which occurrence is picked to illustrate it.
        c["group_priority"] = max(_occurrence_severity_key(x) for x in occs)
        # v93.37/v93.38: frequency of a WORDING is not the same thing as the severity of a
        # CLAIM, and picking the representative by "most common wording" first can hide a
        # rarer but more serious claim behind a frequently repeated mild one. Order instead
        # by: (1) severity of the occurrence itself: EVERY occurrence of a given claim TYPE
        # gets the same fixed claim_score by default (see GREEN_CLAIMS in app.py) UNLESS a
        # later per-occurrence adjustment (e.g. the named-certification-scheme risk downgrade)
        # changed it, so this now genuinely discriminates when it matters; (2) verifiability
        # (real source + enough quoted context); (3) how common that occurrence's own TRIGGER
        # PHRASE is within the cluster (matching what wording_distribution_text() actually
        # displays -- not full-sentence frequency, which is near-always 1 per occurrence since
        # sentences differ in surrounding detail even when they share the same trigger),
        # purely as a tiebreaker; (4) a fixed, content-derived tiebreak (source, text) so
        # crawl order can never decide.
        phrase_counts = Counter(trigger_phrase(x) for x in occs if trigger_phrase(x))
        def _selection_key(x, _pc=phrase_counts):
            return (_occurrence_severity_key(x), int(_is_verifiable_occurrence(x)), _pc.get(trigger_phrase(x), 0),
                    claim_source(x), clean_text(claim_excerpt(x, 4000)).lower())
        rep = max(occs, key=_selection_key)
        # v93.38: a plain-language reason a reader can see on the card, matching whichever
        # criterion actually decided -- not a blanket "highest severity" claim when severity
        # was tied and verifiability or frequency actually broke the tie.
        rep_key = _selection_key(rep)
        if all(_occurrence_severity_key(x) == rep_key[0] for x in occs):
            if all(int(_is_verifiable_occurrence(x)) == rep_key[1] for x in occs):
                reason = "most common wording in this group" if len(occs) > 1 else "the only retained occurrence in this group"
            else:
                reason = "clearest sourced example in this group (exact passage and known source)"
        else:
            reason = "most severe occurrence in this group"
        rep["_selection_reason"] = reason
        c["representative"] = rep
        # v93.37/v93.38: "one dominant trigger phrase" is itself a false simplification when
        # two or more wordings are tied for most common -- a second reviewer caught this
        # exact case in our own worked example ("ecologisch" and "duurzaam" both occurred 6
        # times, "milieuvriendelijk" only 2, yet the cluster reported a single "dominant"
        # word). Keep the full distribution instead of collapsing it to one phrase.
        rep["_wording_distribution"] = phrase_counts.most_common()
    out.sort(key=lambda c: c["group_priority"], reverse=True)
    for c in out:
        rep = c["representative"]; occs = c["occurrences"]
        rep["_occurrence_count"] = len(occs)
        rep["_occurrence_sources"] = list(dict.fromkeys(claim_source(x) for x in occs))
        # v93.35: was truncated to the first ~120 chars before comparing, so two occurrences
        # sharing a long identical lead-in but differing later -- e.g. a different product, a
        # different percentage, or a negation added past the 120-char mark ("Product A is
        # carbon neutral." vs "Product B is NOT carbon neutral.") -- were wrongly treated as
        # the same wording, hiding exactly the kind of difference (a negation) this exists to
        # surface. Compare the full normalised claim text instead (already capped at 4000
        # chars by claim_excerpt, so this stays bounded).
        wordings = {clean_text(claim_excerpt(x, 4000)).lower() for x in occs}
        rep["_unique_wording_count"] = len(wordings)
        rep["_unique_source_count"] = len(rep["_occurrence_sources"])
    return out


def occurrence_count_label(cluster, compact=False):
    """v93.34/v93.35/v93.38: renders the count suffix used next to a claim title. Earlier
    versions tried to also characterise HOW distinct the occurrences were ("same wording" /
    "N distinct claims") in this one short suffix -- but collapsing an entire wording
    distribution into either "all the same" or "all different" is itself misleading whenever
    wordings are tied or partially overlapping (see wording_distribution_text(), which now
    carries that detail properly on its own line in the claim card instead). This suffix is
    now just the plain count plus, where it differs, the unique-source count -- never "pages",
    since two occurrences can share one source_url without being two separate pages."""
    count = len(cluster["occurrences"])
    if count <= 1:
        return ""
    if compact:
        return f" · {count} occurrences"
    sources = cluster["representative"].get("_unique_source_count", count)
    source_note = f", {sources} source{'s' if sources != 1 else ''}" if sources and sources != count else ""
    return f" · {count} occurrences{source_note}"


def wording_distribution_text(cluster, max_terms=5, compact=False):
    """v93.38: shows the cluster's actual wording DISTRIBUTION ("ecologisch 6 · duurzaam 6 ·
    milieuvriendelijk 2") instead of collapsing it to one "dominant" phrase -- a second
    reviewer caught a real tied-count case in our own worked example (two wordings tied at 6
    occurrences each) that a single dominant-phrase label would have arbitrarily resolved to
    just one, silently hiding the tie. Shows at most max_terms, with a "+ N other wordings"
    tail for the rest; the full per-occurrence breakdown remains in the Full claim inventory
    appendix.

    v93.39: compact=True is for the "Top risk drivers" table, whose FLAGGED WORDING column is
    bounded_text()-truncated to ~42 chars -- the "+ N other wordings" tail routinely got cut
    mid-phrase there, leaving a dangling, meaningless "+." or "+ 1." Reported live. compact
    mode drops that fragile tail entirely and shows only a single term, so there is nothing
    left that can be truncated into nonsense; the full distribution is always on the detail
    card below."""
    dist = cluster["representative"].get("_wording_distribution") or []
    if not dist:
        return ""
    if compact:
        phrase, count = dist[0]
        more = len(dist) - 1
        return f"{phrase} ({count}/{sum(c for _, c in dist)})" + (f" +{more} more" if more > 0 else "")
    # v93.71: "ecologisch 6 · duurzaam 6" read as a raw frequency dump; written out as a plain
    # sentence a person would say ("'ecologisch' 6 times; 'duurzaam' 6 times").
    def _times(n):
        return "once" if n == 1 else "twice" if n == 2 else f"{n} times"
    shown = dist[:max_terms]
    text = "; ".join(f"‘{phrase}’ {_times(count)}" for phrase, count in shown)
    remaining = len(dist) - len(shown)
    if remaining > 0:
        text += f"; + {remaining} other wording{'s' if remaining != 1 else ''}"
    return text


def company_name(data):
    comp = data.get("company") or {}
    if isinstance(comp, dict):
        name = clean_text(comp.get("company") or comp.get("name"))
    else:
        name = clean_text(comp)
    # v98.5: a name of thousands of characters without a space made the page layout fail (LayoutError) and the user got no report at all. A very long
    # name is cut at 150 characters and a run of 40+ characters without a space gets break points.
    name = re.sub(r"(\S{40})(?=\S)", r"\1 ", name or "")
    if len(name) > 150:
        name = name[:147].rstrip() + "..."
    return name if name and name.lower() != "company reviewed" else "Company"


def _is_internal_document_scan(data):
    return str(data.get("assessment_type") or "").lower() == "internal_document" or bool(data.get("document_type"))


def metadata(data):
    pages_list, documents_list, inv_summary = scan_inventory_items(data)
    is_internal_doc = _is_internal_document_scan(data)
    confidence = data.get("confidence") or {}
    context = data.get("entity_context_indicator") or {}
    assessment = "Internal document scan" if is_internal_doc else "Website scan"
    reasons = confidence.get("reasons") or []
    # app.py's build_confidence() returns each reason as a lowercase phrase fragment (e.g.
    # "external public-source search was active"), meant to be read as a standalone bullet, not
    # already-capitalized sentences -- joining them as-is with ". " produced grammatically broken
    # mid-paragraph lowercase sentence starts ("...reviewed. external public-source search was
    # active. claim-level signals were detected.") in the rendered PDF on every scan with more
    # than one reason. Capitalize each fragment's first letter before joining.
    def _cap(s):
        s = clean_text(s).rstrip(".")
        return s[:1].upper() + s[1:] if s else s
    reason_text = ". ".join(_cap(x) for x in reasons if clean_text(x))
    if reason_text:
        reason_text += "."
    # v93.71: "9 page(s)/document(s) across 2 domain(s)" read as a system-generated count
    # dump rather than a sentence a person would write. Spelled out as plain English, and
    # pages/documents are now named separately since they aren't the same kind of thing.
    if is_internal_doc:
        # External code review: "1 document(s) reviewed" should read "1 document reviewed" --
        # the website-scan branch just below already pluralises "web page"/"document" properly;
        # this branch was the one spot that still used the literal "(s)" placeholder.
        n_docs = len(documents_list)
        coverage = f"{n_docs} document{'s' if n_docs != 1 else ''} reviewed" if documents_list else "Coverage not available"
    else:
        domains = int(inv_summary.get("domains_reviewed") or 0)
        n_pages, n_docs = len(pages_list), len(documents_list)
        if n_pages or n_docs:
            parts = []
            if n_pages:
                parts.append(f"{n_pages} web page{'s' if n_pages != 1 else ''}")
            if n_docs:
                parts.append(f"{n_docs} document{'s' if n_docs != 1 else ''}")
            coverage = f"{' and '.join(parts)} reviewed across {domains} domain{'s' if domains != 1 else ''}"
        else:
            coverage = "Coverage not available"
    return {
        "source": clean_text(data.get("source_label") or data.get("original_url") or "Reviewed material"),
        "date": clean_text(data.get("analysis_date") or "")[:10],
        "assessment": assessment,
        "coverage": coverage,
        "confidence": clean_text(confidence.get("level") or "Not assessed"),
        "confidence_reason": bounded_text(reason_text or "Confidence reflects source access, coverage and external-search availability.", 210),
        "entity_level": clean_text(context.get("level") or "Not assessed"),
        "entity_note": bounded_text(context.get("note") or "Entity context is shown separately from claim risk.", 145),
    }


def reliability_warning(data):
    warning = clean_text(data.get("data_reliability_warning") or (data.get("confidence") or {}).get("reliability_warning"))
    if warning:
        return warning
    if _is_internal_document_scan(data):
        # No website crawl/fetch diagnostics apply to a standalone internal-document scan.
        return ""
    diag = data.get("crawl_diagnostics") or {}
    attempted = int(diag.get("pages_attempted") or 0)
    failed = int(diag.get("pages_failed") or 0)
    thin = int(diag.get("pages_thin") or 0)
    fallback = int(diag.get("pages_retrieved_via_fallback") or 0)
    pages_list, documents_list, _ = scan_inventory_items(data)
    pages = len(pages_list) + len(documents_list)
    caution = "A low risk score from this scan may reflect limited access to the site's content, not necessarily a genuine absence of risky claims."
    if attempted and failed / max(1, attempted) > .25:
        return f"{failed} of {attempted} page fetches failed. {caution}"
    if pages < 3:
        return f"Only {pages} relevant company page(s) could be reviewed. {caution}"
    if thin:
        return f"{thin} reviewed page(s) returned unusually little text. {caution}"
    if fallback:
        return f"{fallback} reviewed page(s) required a public text-extraction fallback. {caution}"
    return ""


def external_signals(data, limit=2):
    """Returns (shown, total_retained). total_retained is the full count of sources that
    passed every filter below, before slicing to `limit` -- external review (ChatGPT): the
    report never disclosed how many external sources were actually retained versus how many
    were displayed, so a reader had no way to tell "these are the only 2 that exist" from
    "these are 2 of 11 we found room for"."""
    ext = data.get("external_research") or {}
    green_rows = (ext.get("green") or {}).get("targeted_negative_sources") or []
    social_rows = (ext.get("social") or {}).get("targeted_negative_sources") or []
    legacy_rows = ext.get("targeted_negative_sources") or []
    # v84: was green-then-social sequential, so once `limit` was reached from green sources
    # alone, social coverage could be entirely absent from the report even when real social
    # sources existed and were retained. Alternate the two, mirroring the same fairness fix
    # already applied to the live frontend's renderExternal().
    rows = []
    for i in range(max(len(green_rows), len(social_rows))):
        if i < len(green_rows): rows.append(green_rows[i])
        if i < len(social_rows): rows.append(social_rows[i])
    rows += legacy_rows
    unique, seen = [], set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        if str(item.get("review_status") or "").lower().startswith("candidate"):
            continue
        # V69 safety gate: the report displays only signals that passed the backend's
        # explicit negative-polarity classifier. Positive or neutral articles are omitted.
        if str(item.get("polarity") or "").lower() != "negative":
            continue
        key = item.get("url") or item.get("title")
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique[:limit], len(unique)


def reviewed_sources(data, limit=3):
    pages = list((data.get("report") or {}).get("pages_reviewed") or [])
    out = []
    for value in pages:
        text = clean_text(value)
        if not text:
            continue
        if text.startswith("http"):
            parsed = urlparse(text)
            domain = parsed.netloc.replace("www.", "")
            filename = parsed.path.rsplit("/", 1)[-1]
            label = domain if not filename else f"{domain} · {filename}"
        else:
            label = text
        label = bounded_text(label, 82)
        if label not in out:
            out.append(label)
        if len(out) >= limit:
            break
    return out



def scan_inventory_items(data):
    inventory=data.get("scan_inventory") or {}
    pages=list(inventory.get("website_pages") or [])
    documents=list(inventory.get("documents") or [])
    if pages or documents:
        return pages, documents, inventory.get("summary") or {}
    # Backward-compatible fallback for older scan payloads.
    fallback=[]
    for value in (data.get("report") or {}).get("pages_reviewed") or []:
        url=clean_text(value)
        if not url: continue
        low=url.lower().split("?",1)[0]
        fallback.append({
            "name": claim_source({"source_label":url}),
            "url":url,
            "source_type":"Document / PDF" if low.endswith(".pdf") else "Website page",
            "document_type":"PDF document" if low.endswith(".pdf") else "Website page",
        })
    pages=[x for x in fallback if x.get("source_type")=="Website page"]
    documents=[x for x in fallback if x.get("source_type")!="Website page"]
    domains={urlparse(clean_text(x.get("url"))).netloc.replace("www.","") for x in fallback if urlparse(clean_text(x.get("url"))).netloc}
    return pages,documents,{"website_pages_reviewed":len(pages),"documents_reviewed":len(documents),"domains_reviewed":len(domains),"reviewed_total":len(fallback)}


def inventory_source_label(item, max_chars=72):
    url=clean_text(item.get("url") or "")
    name=clean_text(item.get("name") or "")
    prefix="DOC" if item.get("source_type")!="Website page" else "PAGE"
    if url.startswith("http"):
        parsed=urlparse(url)
        domain=parsed.netloc.replace("www.","")
        path=(parsed.path or "").strip("/")
        path_label=path.rsplit("/",1)[-1].replace("-"," ").replace("_"," ") if path else "homepage"
        label=f"{prefix} - {domain} - {path_label}"
    else:
        label=f"{prefix} - {name or url or 'reviewed source'}"
    status=clean_text(item.get("analysis_status") or "")
    if status:
        label=f"{label} - {status}"
    return bounded_text(label,max_chars)

def header_block(data, subtitle):
    meta = metadata(data)
    left = [Paragraph("DURABLY SUSTAINABILITY CLAIMS RISK SCAN", ST["brand"]), Spacer(1, 1.6 * mm), Paragraph(esc(company_name(data)), ST["title"]), Paragraph(esc(subtitle), ST["subtitle"])]
    right = [Paragraph("REVIEWED SOURCE", ST["meta_b"]), Paragraph(esc(bounded_text(meta["source"], 70)), ST["meta"]), Paragraph(f'{esc(meta["date"])} · {esc(meta["assessment"])}', ST["meta"]), Paragraph(esc(meta["coverage"]), ST["meta"]), Paragraph(f'Confidence: <b>{esc(meta["confidence"])}</b>', ST["meta"])]
    t = Table([[left, right]], colWidths=[CONTENT_W * .64, CONTENT_W * .36])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 1.2, NAVY), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return [t, Spacer(1, 3 * mm)]


def section_title(text):
    return Paragraph(esc(text.upper()), ST["section"])


def _pluralize_claim_area(label):
    """claim_title() returns a claim-TYPE name in its singular catalog form (e.g. "Generic
    environmental claim") -- correct as an individual card's title, but wrong when the same
    name is used to list "areas of concern" spanning multiple findings, where English requires
    the plural ("...are Generic environmental claims, Human-rights / labour-rights claims and
    ..."). Pluralizes only the label's last word, which is always the noun the label is
    naming ("claim", or the rare non-"claim" label such as "green benefit")."""
    words = label.split(" ")
    last = words[-1]
    low = last.lower()
    if low.endswith(("s", "x", "z", "ch", "sh")):
        plural = last + "es"
    elif low.endswith("y") and len(last) > 1 and low[-2] not in "aeiou":
        plural = last[:-1] + "ies"
    else:
        plural = last + "s"
    words[-1] = plural
    return " ".join(words)


def _joined_areas(types):
    types = [_pluralize_claim_area(t) for t in types]
    if not types:
        return ""
    if len(types) == 1:
        return types[0]
    if len(types) == 2:
        return f"{types[0]} and {types[1]}"
    return ", ".join(types[:-1]) + f" and {types[-1]}"


def summary_box(data, clusters):
    # v93.40: lead with a short, plain-language conclusion an executive reader can act on in
    # the time it takes to read three sentences, per explicit user/reviewer feedback -- the
    # score used to come first, which foregrounds a number ("74/100") ahead of what it means.
    # The score is still shown, but as a supporting line under the conclusion, not the opener.
    # External code review, point 9: that conclusion used to be one fixed sentence ("We found
    # sustainability claims that need clearer wording or stronger evidence...") that read
    # almost the same on every scan with at least one finding -- "past op vrijwel elk
    # resultaat" (fits almost any result). Name the actual count, the specific flagged phrase
    # and why it's flagged (claim.get("why_flagged"), already scan-specific -- see why_text()),
    # and the concrete first action (rewrite_text()), instead of a generic area-of-concern list.
    global_score = data.get("global_score", data.get("overall_score", "—"))
    global_risk = data.get("global_risk", data.get("overall_risk", "Not assessed"))
    inconclusive = bool(data.get("result_inconclusive"))
    if clusters:
        top = clusters[0]["representative"]
        count_word = "One claim needs" if len(clusters) == 1 else f"{len(clusters)} claims need"
        lead = f"{count_word} review before publication."
        # Same budgets as claim_card()'s material WHY THIS MATTERS/WHAT TO DO text, so the
        # conclusion and the detail card below never disagree on where a sentence gets cut.
        detail = f"{why_text(top, 300)} {rewrite_text(top, 200)}"
    else:
        lead = "We did not find a sustainability claim that needs clearer wording or stronger evidence, based on the material reviewed."
        detail = ""
    ai_count = (data.get("ai_review") or {}).get("total_to_check") or 0     # the same figure as in the scope note
    if ai_count:     # v100.0: page 1 must not read as "nothing else to look at"
        if not clusters:
            lead = "The fixed rules found no claim that needs review."
        detail = f"{detail} The AI reader lists {ai_count} further passage(s) to check at the end of this report; they are not in the score.".strip()
    if inconclusive and not clusters:
        lead = "This scan is inconclusive."
        detail = "Too little of the website could be read, and no claim was found in the part that could. Please run the scan again or upload the relevant documents."
    score_line = (f'Overall score: {esc(global_score)}/100 — {esc(global_risk)} claim risk. '
                  f"This reflects the wording and evidence gaps found — not a share of unlawful claims, and not a rating of the company's overall sustainability performance.")
    # External review: wrapping the WHOLE multi-sentence conclusion in <b> made this box read
    # as a wall of bold text once point 9 made it name the specific issue and action instead of
    # a single short templated line. Bold only the lead fact (the count); the explanation that
    # follows reads at normal weight, same as any other paragraph in the report.
    if inconclusive:
        score_line = 'Overall score: not rated (inconclusive), because too little of the site could be read.'
    conclusion_html = f'<b>{esc(lead)}</b>' + (f' {esc(detail)}' if detail else '')
    left = Paragraph(f'{conclusion_html}<br/><font color="#4A5578" size="8">{score_line}</font>', ST["body_dark"])
    # External code review, point 9: the side note always told the reader to "verify the
    # reviewed entity and source scope", even when that was already confirmed -- a generic
    # instruction that fit every scan. Keep it only when identity/source genuinely isn't
    # established (data["fallback_note"] is non-empty exactly then -- see app.py's
    # resolve_scan_input()); otherwise show the scan's most material limitation
    # (reliability_warning(), e.g. limited crawl coverage) or, absent one, a concrete first
    # step instead of an instruction that has nothing left to verify.
    # Regression found on a live report after v95.6/v95.11: showing reliability_warning() here
    # duplicated the DATA RELIABILITY panel directly below (the exact duplication v94.9 had
    # removed), and with the longer conclusion the box pushed page 1's third priority action
    # onto an otherwise empty page 2. The side note now exists ONLY when identity/source is
    # genuinely uncertain; otherwise the conclusion simply uses the full width.
    fallback = clean_text(data.get("fallback_note") or "")
    if fallback:
        note = Paragraph(esc(bounded_text(fallback, 170)), ST["small"])
        t = Table([[left, note]], colWidths=[CONTENT_W * .73, CONTENT_W * .27])
    else:
        t = Table([[left]], colWidths=[CONTENT_W])
    # v93.41: the opening conclusion is shown regardless of how severe the findings are (it
    # says plainly when nothing of concern was found, too), so an amber "warning" wash behind
    # it was misleading in the good-outcome case and, in the bad-outcome case, one more red/
    # amber surface in a report a reviewer already found "made every finding look like an
    # alarm." A calm navy accent line on a neutral background keeps this box looking like the
    # report's lead conclusion, not a risk signal in itself -- actual risk is communicated by
    # the score cards and finding badges below, in colours reserved for that purpose.
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, GREY_300), ("BACKGROUND", (0, 0), (0, 0), GREY_100), ("LINEBEFORE", (0, 0), (0, 0), 2.8, NAVY), ("BACKGROUND", (-1, 0), (-1, 0), GREY_100), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return t


def score_card(label, value, risk, note="", card_width=None):
    risk_col = risk_color(risk)
    card_width = card_width or (CONTENT_W * .25 - 4)
    inner_width = card_width - 14
    rows = [[Paragraph(esc(label.upper()), ST["card_label"])], [Paragraph(f'{esc(value)}<font size="7.5" color="#6B7398">/100</font>' if isinstance(value, (int, float)) else esc(value), ST["card_num"])], [Paragraph(f'<font color="{risk_col.hexval()}"><b>{esc(risk)}</b></font>', ST["small_dark"])]]
    if note:
        rows.append([Paragraph(esc(bounded_text(note, 115)), ST["source"])])
    inner = Table(rows, colWidths=[inner_width])
    inner.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    card = Table([[inner]], colWidths=[card_width])
    card.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, GREY_300), ("LINEBEFORE", (0, 0), (0, 0), 2.6, risk_col), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return card



def entity_context_bar(data):
    """v93.64: this used to render as a fourth card in the same row and visual style as the
    three numeric 0-100 risk scores, implying it was another score of the same kind and directly
    comparable to them. It is now a distinct, full-width strip below the score row, so it can't
    be mistaken for a fourth risk score.

    External UX review: the label and this docstring previously described this field as entity
    identification confidence ("Direct" / "Ambiguous" / "Not assessed"). That is not what
    app.py's build_entity_context_indicator() actually computes -- it combines sector-level
    structural risk, narrative-context keyword risk, and the volume of retained external
    signals into a Low/Elevated/High/Very high label, none of which says anything about which
    company was identified. Reproduced live: a scan with several external signals showed
    "ENTITY CONTEXT: High" with a note only about those signals, reading as if the wrong
    company might have been scanned. Relabelled "CONTEXT SIGNALS" to match what is actually
    shown; the underlying value and its computation are unchanged."""
    ctx = data.get("entity_context_indicator") or {}
    level = clean_text(ctx.get("level") or "Not assessed")
    note = clean_text(ctx.get("note") or "")
    left = Paragraph(f'<b>CONTEXT SIGNALS</b>&nbsp;&nbsp;<font color="{risk_color(level).hexval()}"><b>{esc(level)}</b></font>', ST["card_label"])
    right = Paragraph(esc(bounded_text(note, 230)) if note else "No additional context-signal note.", ST["source"])
    t = Table([[left, right]], colWidths=[CONTENT_W * .28, CONTENT_W * .72])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, GREY_300), ("BACKGROUND", (0, 0), (-1, -1), GREY_100), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t

def score_row(data):
    column_width = CONTENT_W / 3
    card_width = column_width - 4
    if data.get("result_inconclusive"):
        # only the fixed baseline was computed (too little of the site could be read, no claim found): no number, no risk colour
        note = "Too little of the site could be read to rate it."
        cards = [score_card(label, "\u2014", "Inconclusive", note=note, card_width=card_width)
                 for label in ("Overall claims risk", "Green claims risk", "Social claims risk")]
        row = Table([cards], colWidths=[column_width] * 3)
        row.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        return row
    cards = [score_card("Overall claims risk", data.get("global_score", data.get("overall_score", "—")), data.get("global_risk", data.get("overall_risk", "Not assessed")), card_width=card_width), score_card("Green claims risk", data.get("green_score", "—"), data.get("green_risk", "Not assessed"), card_width=card_width), score_card("Social claims risk", data.get("social_score", "—"), data.get("social_risk", "Not assessed"), card_width=card_width)]
    t = Table([cards], colWidths=[column_width] * 3)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def reliability_panel(data):
    warning = reliability_warning(data)
    if not warning:
        return None
    p = Paragraph(f'<b>DATA RELIABILITY</b><br/>{esc(warning)}', ST["small_dark"])
    t = Table([[p]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), AMBER_SOFT), ("BOX", (0, 0), (-1, -1), .7, AMBER), ("LINEBEFORE", (0, 0), (0, 0), 3, AMBER), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return t


def scope_panel(data):
    """v99.0: market, language and audience of this scan, and what was left unassessed."""
    notes = [clean_text(n) for n in (data.get("scope_notes") or []) if clean_text(n)]
    if not notes:
        return None
    p = Paragraph('<b>SCOPE OF THIS SCAN</b><br/>' + '<br/>'.join(esc(n) for n in notes), ST["small_dark"])
    t = Table([[p]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, GREY_300), ("LINEBEFORE", (0, 0), (0, 0), 3, NAVY), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def ai_review_flow(data):
    """v100.0: passages found by the AI reader that passed the rule checks; listed apart, never part of the score."""
    review = data.get("ai_review") or {}
    items = [i for i in (review.get("findings") or []) if isinstance(i, dict)]
    if not items:
        return []
    intro = (clean_text(data.get("ai_note")) + " Only passages without substantiation that passed the rule checks are listed. "
             "Check each one by hand; this is not a legal finding.")
    rows = [[Paragraph(h, ST["table_head"]) for h in ("#", "TYPE", "PASSAGE", "SUBSTANTIATION AND SOURCE")]]
    for number, item in enumerate(items, 1):
        kind = "Clear claim" if item.get("category") == "clear_claim" else "Policy or commitment"
        annex = "<br/><b>Resembles Annex I practice</b>" if item.get("annex_i") else ""
        rows.append([
            Paragraph(str(number), ST["table"]),
            Paragraph(f'<b>{esc(clean_text(item.get("type")))}</b><br/><font color="#6B7398">{kind} · To check</font>{annex}', ST["table_dark"]),
            Paragraph(esc(bounded_text(item.get("claim"), 300)), ST["table"]),
            Paragraph(f'{esc(bounded_text(item.get("substantiation_note"), 220))}<br/><font color="#6B7398">{esc(claim_source(item, 40))}</font>', ST["table"]),
        ])
    table = Table(rows, colWidths=[8*mm, 46*mm, CONTENT_W-8*mm-46*mm-50*mm, 50*mm], repeatRows=1)
    table.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1.3, NAVY), ("BOX", (0, 0), (-1, -1), .6, GREY_300), ("INNERGRID", (0, 1), (-1, -1), .4, GREY_300), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    flow = [Spacer(1, 3.6*mm), section_title("Further passages found by AI — to check"), Paragraph(esc(intro), ST["source"]), Spacer(1, 1.6*mm), table]
    total = review.get("total_to_check") or len(items)
    if total > len(items):
        flow += [Spacer(1, 1.6*mm), Paragraph(f"Showing {len(items)} of {total} passages, the most sensitive first.", ST["source"])]
    return flow


def risk_driver_table(selected):
    """v93.61: this used to receive the FULL clusters list and always take clusters[:3] --
    the raw top-3 by group_priority, ignoring the dimension-balancing swap _build_once() can
    apply to the [material]+additional set used for the page-2 detail cards. That let the
    page-1 overview table and the page-2 detail cards disagree on which 3 findings are "top"
    (confirmed by inspection). Callers now pass that same already-selected list directly, so
    the two pages always show the same set."""
    headers = [Paragraph("#", ST["table_head"]), Paragraph("CLAIM AREA", ST["table_head"]), Paragraph("WORDING FOUND", ST["table_head"]), Paragraph("SOURCE", ST["table_head"])]
    rows = [headers]
    for idx, c in enumerate(selected[:3], 1):
        claim = c["representative"]
        title = claim_title(claim) + occurrence_count_label(c, compact=True)
        sources = sources_line(c["occurrences"], 58)
        # v93.36/v93.38/v93.39: was trigger_phrase(claim) -- the REPRESENTATIVE occurrence's
        # own matched phrase only, not the cluster's actual wording distribution, which can
        # have two or more wordings tied for most common (see wording_distribution_text()).
        # compact=True shows only the single top phrase plus a short "+N more" count instead
        # of the full "phrase N · phrase N · + N other wordings" form used on the detail card
        # -- that longer form routinely got cut mid-phrase by this column's ~42-char budget,
        # leaving a dangling, meaningless "+." or "+ 1." (reported live). The full distribution
        # is always shown in full on the detail card below.
        flagged_wording = wording_distribution_text(c, compact=True) or trigger_phrase(claim) or "Review retained wording"
        rows.append([Paragraph(str(idx), ST["table"]), Paragraph(f'<b>{esc(bounded_text(title, 62))}</b><br/><font color="#6B7398">{esc(claim_risk(claim))}</font>', ST["table_dark"]), Paragraph(esc(bounded_text(flagged_wording, 42)), ST["table"]), Paragraph(esc(sources), ST["table"])])
    if len(rows) == 1:
        rows.append([Paragraph("—", ST["table"]), Paragraph("No material signal", ST["table"]), Paragraph("—", ST["table"]), Paragraph("Reviewed material", ST["table"])])
    t = Table(rows, colWidths=[9*mm, 67*mm, 47*mm, CONTENT_W-123*mm], repeatRows=1)
    # v93.72: The Ledger avoids filled colour bands (a coloured header bar read as a dashboard
    # widget, not a register page) -- a heavier ink rule under the header row and thin rules
    # between body rows do the same job of separating header from data.
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1.3, NAVY), ("BOX", (0, 0), (-1, -1), .6, GREY_300), ("INNERGRID", (0, 1), (-1, -1), .4, GREY_300), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t


def full_claim_inventory_table(data, max_rows=60, ref_lookup=None):
    """v93.34: option 4 -- the narrative pages only ever detail the top 3 claim clusters, one
    representative example each; every other retained finding was previously invisible in the
    PDF (only present in the online scan's full list). A compact appendix table lists every
    materially retained finding for full traceability, without repeating the full why/gap/
    rewrite commentary already given for the top clusters above. max_rows is a pathological-
    input safety bound (a scan with hundreds of findings would otherwise blow the page budget
    in build_company_report_pdf's auto-shrink ladder); it is not expected to bind in practice."""
    rows_data = [r for r in (data.get("claim_inventory") or data.get("findings") or []) if isinstance(r, dict) and is_material(r)]
    if not rows_data:
        rows_data = [r for r in (list(data.get("green_findings") or []) + list(data.get("social_findings") or [])) if isinstance(r, dict) and is_material(r)]
    rows_data.sort(key=lambda c: (risk_rank(c), float(c.get("claim_score") or 0)), reverse=True)
    total_count = len(rows_data)
    truncated = total_count > max_rows
    rows_data = rows_data[:max_rows]
    headers = [Paragraph("#", ST["table_head"]), Paragraph("CLAIM AREA", ST["table_head"]), Paragraph("EXCERPT", ST["table_head"]), Paragraph("SOURCE", ST["table_head"])]
    rows = [headers]
    for idx, claim in enumerate(rows_data, 1):
        # External code review, point 12: tie a row back to its numbered detail card above
        # (ref_lookup maps the claim-type key cluster_claims() groups by to that card's #N), so
        # a reader who spotted a finding on page 1/2 can confirm it's the same one listed here.
        ref_n = (ref_lookup or {}).get(claim_title(claim).lower())
        ref_note = f' <font color="#6B7398">(Finding #{ref_n} above)</font>' if ref_n else ''
        area = f'<b>{esc(bounded_text(claim_title(claim), 44))}</b>{ref_note}<br/><font color="#6B7398">{esc(claim_risk(claim))}</font>'
        # v93.35: was bounded_text(claim_excerpt(claim, 4000), 100) -- claim_excerpt(claim,
        # 4000) returns the claim near-verbatim (well under 4000 chars), then bounded_text
        # blindly cuts the first ~100 chars from the START. For a claim with a long lead-in,
        # that can cut off the actual trigger wording or a qualifying negation entirely,
        # leaving a risk-labelled row whose shown text doesn't explain the label at all.
        # claim_excerpt(claim, 100) does its own trigger-centred windowing when it must cut;
        # highlighted_excerpt() also bolds the matched phrase, same as the detailed cards.
        rows.append([
            Paragraph(str(idx), ST["table"]),
            Paragraph(area, ST["table_dark"]),
            Paragraph(highlighted_excerpt(claim, 100), ST["table"]),
            Paragraph(esc(claim_source(claim, 40)), ST["table"]),
        ])
    if len(rows) == 1:
        rows.append([Paragraph("—", ST["table"]), Paragraph("No material signal", ST["table"]), Paragraph("—", ST["table"]), Paragraph("Reviewed material", ST["table"])])
    t = Table(rows, colWidths=[8*mm, 50*mm, CONTENT_W-8*mm-50*mm-38*mm, 38*mm], repeatRows=1)
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1.3, NAVY), ("BOX", (0, 0), (-1, -1), .6, GREY_300), ("INNERGRID", (0, 1), (-1, -1), .4, GREY_300), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    if not truncated:
        return [t]
    note = Paragraph(f"Showing the {max_rows} highest-risk of {total_count} retained findings; the full list remains available in the online scan.", ST["small"])
    return [t, Spacer(1, 2.4*mm), note]


def other_occurrence_excerpts(cluster, max_items=2, max_chars=115):
    """v93.34: show a couple of the OTHER distinct claim wordings within this cluster, not
    just the single representative excerpt, so the reader sees the actual spread of evidence
    behind a double-digit occurrence count instead of one example standing in for all of it.
    Returns nothing when every occurrence shares the same wording -- repeating an identical
    quote adds no information (see occurrence_count_label's "same wording" case instead).
    v93.35: compares the FULL normalised claim text (previously truncated to ~120 chars,
    which could treat two occurrences sharing a long identical lead-in but differing later --
    e.g. a negation added past that point -- as the same wording).
    v93.38: a second reviewer pointed out that "Also:" candidates should be chosen for what
    they ADD -- a different wording, product/company context, legal classification, or a
    qualification the main example lacks -- not just any different sentence, and that a
    candidate's own risk/legal-basis assessment must not silently inherit the representative's
    if it actually differs (e.g. one occurrence downgraded by the named-certification-scheme
    check while others in the cluster were not). Candidates whose risk or legal-basis category
    differ from the representative's are surfaced first, since that is the clearest, most
    checkable kind of "adds something new"."""
    rep = cluster["representative"]
    rep_class = (claim_risk(rep), str(rep.get("legal_basis_category") or "").lower())
    seen = {clean_text(claim_excerpt(rep, 4000)).lower()}
    candidates = []
    for occ in cluster["occurrences"]:
        if occ is rep:
            continue
        norm = clean_text(claim_excerpt(occ, 4000)).lower()
        if norm in seen:
            continue
        seen.add(norm)
        candidates.append(occ)
    candidates.sort(key=lambda occ: (claim_risk(occ), str(occ.get("legal_basis_category") or "").lower()) == rep_class)
    return candidates[:max_items]


def claim_card(cluster, excerpt_chars=220, material=False, ref=None, show_example=True):
    # External code review, point 12: "gebruik vaste bevindingnummers door het hele rapport"
    # -- risk_driver_table() on page 1 already numbers this same [material]+additional list
    # 1/2/3 ("What needs attention"), but the page-2 detail cards below showed no number at
    # all, so a reader had no way to tell which numbered row a given card corresponds to. ref
    # is that same 1-based position, passed by the caller so the two pages always agree.
    ref_tag = f"#{ref} &middot; " if ref else ""
    claim = cluster["representative"]
    # v93.35: a scan with zero retained findings renders this placeholder as `material` --
    # it previously went through the exact same legal-basis/evidence-gap/rewrite pipeline as
    # a genuine finding, producing a direct on-card contradiction ("No material claim signal
    # retained" next to a "Problematic, not automatically prohibited" legal-basis badge, and
    # an "EVIDENCE GAP"/"RECOMMENDED IMPROVEMENT" framing implying a concrete deficiency was
    # found). Render a distinctly simpler, neutral card instead: no legal-basis badge, no
    # source/quote/evidence-gap/rewrite sections that don't apply when nothing was retained.
    if not is_material(claim):
        title = claim_title(claim)
        outer_padding = 8
        safety_gutter = 2 * mm
        inner_width = CONTENT_W - (2 * outer_padding) - safety_gutter
        # v93.73: "Signal" replaces v93.72's neutral-ink stamp with a solid, vividly-coloured
        # risk pill -- see _RiskBadge.
        stamp_width = 24 * mm
        stamp = _RiskBadge(claim_risk(claim), risk_color(claim_risk(claim)))
        head = Table([[stamp, Paragraph(ref_tag + esc(title), ST["claim_title"])]], colWidths=[stamp_width, inner_width - stamp_width], hAlign="LEFT")
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (0, 0), (0, 0), 4), ("TOPPADDING", (0, 0), (0, 0), 0), ("BOTTOMPADDING", (0, 0), (0, 0), 0),
            ("LEFTPADDING", (1, 0), (1, 0), 8), ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (1, 0), (1, 0), 0), ("BOTTOMPADDING", (1, 0), (1, 0), 0)]))
        note = Paragraph(esc(clean_text(claim.get("claim_text") or claim.get("why_flagged") or "No material sustainability claim was retained in the reviewed material.")), ST["small_dark"])
        inner = Table([[head], [note]], colWidths=[inner_width])
        inner.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        card = Table([[inner]], colWidths=[CONTENT_W])
        card.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GREY_100), ("BOX", (0, 0), (-1, -1), .7, GREY_300),
            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
        return card
    title = claim_title(claim) + occurrence_count_label(cluster)
    sources = sources_line(cluster["occurrences"], 105)
    # The risk level is deliberately rendered as a fixed-width badge on the LEFT
    # of the title. Earlier versions placed a right-aligned risk label at the outer
    # edge of a nested table. ReportLab can expand that nested table when a long
    # title has a large minimum width, allowing "High" / "Very high" to cross the
    # card border. The left badge removes that edge condition completely and keeps
    # every risk label inside the claim card in all renderers.
    outer_padding = 8  # points, must match the card TableStyle below
    safety_gutter = 2 * mm
    inner_width = CONTENT_W - (2 * outer_padding) - safety_gutter
    # v93.73: "Signal" replaces v93.72's neutral-ink stamp with a solid, vividly-coloured risk
    # pill -- see _RiskBadge.
    stamp_width = 24 * mm
    title_width = inner_width - stamp_width
    risk_value = claim_risk(claim)
    stamp = _RiskBadge(risk_value, risk_color(risk_value))
    lb_text, lb_color = legal_basis_label(claim)
    # v93.35: legal_basis_label() returns ("", None) for a non-material placeholder (no
    # legal-basis category applies when there is no retained claim) -- render the title alone.
    title_html = ref_tag + (f'{esc(title)} <font size="7" color="{lb_color.hexval()}"><b>&nbsp;&nbsp;{esc(lb_text)}</b></font>' if lb_text else esc(title))
    head = Table(
        [[stamp, Paragraph(title_html, ST["claim_title"])]],
        colWidths=[stamp_width, title_width],
        hAlign="LEFT",
    )
    head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (0, 0), 0),
        ("RIGHTPADDING", (0, 0), (0, 0), 4),
        ("TOPPADDING", (0, 0), (0, 0), 0),
        ("BOTTOMPADDING", (0, 0), (0, 0), 0),
        ("LEFTPADDING", (1, 0), (1, 0), 8),
        ("RIGHTPADDING", (1, 0), (1, 0), 0),
        ("TOPPADDING", (1, 0), (1, 0), 0),
        ("BOTTOMPADDING", (1, 0), (1, 0), 0),
    ]))
    # v93.38: shows the cluster's actual wording distribution ("ecologisch 6 · duurzaam 6 ·
    # milieuvriendelijk 2") and, when more than one occurrence exists, a plain-language reason
    # for why THIS occurrence -- not the most common wording -- was chosen to illustrate the
    # group (see cluster_claims()'s selection order: severity first, then verifiability, then
    # frequency, then a fixed tiebreak).
    dist_text = wording_distribution_text(cluster)
    dist_row = [Paragraph(f'<font color="#6B7398">Wording detected:</font> {esc(dist_text)}', ST["source"])] if dist_text else None
    source = Paragraph(f'<font color="#6B7398">Source:</font> {esc(sources)}', ST["source"])
    quote = Paragraph(highlighted_excerpt(claim, excerpt_chars), ST["quote"])
    reason = claim.get("_selection_reason")
    reason_row = [Paragraph(f'<font color="#6B7398">Why this example:</font> {esc(reason)}', ST["source"])] if reason and len(cluster["occurrences"]) > 1 else None
    # v93.34: option 1 -- a couple of the OTHER distinct wordings in this cluster, so a
    # double-digit occurrence count isn't represented by only one example. Fewer/shorter for
    # non-material cards to keep the page budget in check (see build_company_report_pdf).
    extra_max_items = 2 if material else 1
    extra_max_chars = 130 if material else 95
    extra_rows = [
        [Paragraph(f'<font color="#6B7398">Also:</font> {highlighted_excerpt(occ, extra_max_chars)} '
                   f'<font color="#6B7398">&mdash; {esc(claim_source(occ))}'
                   + (f' · {esc(claim_risk(occ))}, {esc(legal_basis_label(occ)[0])}' if (claim_risk(occ), str(occ.get("legal_basis_category") or "").lower()) != (claim_risk(claim), str(claim.get("legal_basis_category") or "").lower()) else '')
                   + '</font>', ST["source"])]
        for occ in other_occurrence_excerpts(cluster, max_items=extra_max_items, max_chars=extra_max_chars)
    ]
    # v93.41: collapsed the card from citation + two-column WHY/WHAT'S-MISSING grid + separate
    # WHAT-TO-DO + separate EXAMPLE-WORDING block into a strict three-part pattern -- citation
    # (head/phrases/source/quote/also, unchanged), MEANING (one flowing paragraph: what's wrong
    # and what evidence is missing) and ACTION (the recommendation and, where available, the
    # example wording under the SAME heading) -- per explicit user/reviewer feedback that five
    # small blocks mostly telling the reader the same thing is harder to scan than three clear
    # ones. Labels ("WHAT'S MISSING", "WHAT TO DO") were already renamed in v93.40; this only
    # changes how many separate boxes they render as, not their wording.
    # External review: this field's real backend content (app.py's EmpCo/UCPD explanations,
    # typically 250-320 chars) routinely exceeded the old 155/130-char budget, cutting off
    # mid-clause with an ellipsis ("...is prohibited under UCPD Annex I point 4a unless...")
    # -- a sentence that reads as broken rather than merely abbreviated. Raised to fit the
    # common case; bounded_text()'s own truncation remains the safety net for anything longer.
    why_body = why_text(claim, 300 if material else 220)
    gap_body = evidence_gap_text(claim, 130 if material else 110)
    meaning = Paragraph(f'<b>WHY THIS MATTERS</b><br/>{esc(why_body)}', ST["small_dark"])
    # External review (ChatGPT): every finding should answer five plain questions -- what was
    # said (source/quote above), why it needs attention (WHY THIS MATTERS above), what
    # underpins it (source/legal-basis lines above), what remains uncertain, and what to do
    # (below). "Evidence to verify" used to be folded silently into the WHY paragraph, leaving
    # "what remains uncertain" unanswered as its own question. v93.71: "What's missing"
    # asserted the evidence doesn't exist; the scan can only say it wasn't found in the
    # material actually reviewed, which "Evidence to verify" states honestly without that
    # stronger, unproven claim.
    uncertain = Paragraph(f'<b>WHAT REMAINS UNCERTAIN</b><br/><font color="#6B7398">Evidence to verify:</font> {esc(gap_body)}', ST["small_dark"])
    action_html = f'<b>WHAT TO DO</b> {esc(rewrite_text(claim, 190 if material else 155))}'
    ready_rewrite = ready_to_use_rewrite_text(claim, 1600)
    example_rewrite = rewrite_example_text(claim, 520)
    if ready_rewrite:
        # v93.62: a monospaced Courier treatment for the example wording read as code/technical
        # output rather than as suggested prose -- per reviewer feedback, replaced with a plain
        # italic treatment, which is the calmer, more conventional way to present "wording you
        # could use" in a business document. The backend's ready_to_use_rewrite text already
        # comes wrapped in its own literal quote marks (see green/social_ready_to_use_rewrite()
        # in app.py), so no quote marks are added here on top of those.
        action_html += f'<br/><font color="#6B7398">Reusable wording — fill in the [brackets], then verify:</font> <i>{esc(ready_rewrite)}</i>'
        if example_rewrite and show_example:
            action_html += f'<br/><font color="#6B7398">Fictional example, for illustration only (not about this company):</font> <i>{esc(example_rewrite)}</i>'
        note = rewrite_note_text(claim)
        if note:
            action_html += f'<br/><font color="#6B7398">Why this wording, and when to use it:</font> {esc(note)}'
        for label, template in other_rewrites(cluster, 2 if material else 1):
            action_html += f'<br/><font color="#6B7398">Different wording, “{esc(label)}” — reusable version:</font> <i>{esc(template)}</i>'
    action = Paragraph(action_html, ST["small_dark"])
    # External review (ChatGPT): the legal-basis BADGE next to the title (e.g. "Potentially
    # Prohibited (UCPD Annex I, as amended by EmpCo)") was never explained -- the reader saw
    # the label, never which article it rests on or why. Adds a short, bounded explanation
    # line (see legal_basis_explanation_text()) using the same small-label pattern already
    # used for "Source:"/"Wording detected:"/"Why this example:" above, so it reads as one
    # more citation-style fact rather than a new, heavier block.
    # External review: app.py's legal_basis_short entries commonly run 300-350 chars (e.g. the
    # Annex I explanation ending "...automatically treated as unfair once EmpCo applies (27
    # September 2026) if the described conditions are met."), well past the old 200/160-char
    # budget -- cutting off mid-date ("27 September...") reads as a defect, not a deliberate
    # abbreviation.
    legal_body = legal_basis_explanation_text(claim, 360 if material else 260)
    legal_row = [Paragraph(f'<font color="#6B7398">Legal basis:</font> {esc(legal_body)}', ST["source"])] if legal_body else None
    rows = [[head]] + ([dist_row] if dist_row else []) + [[source], [quote]] + ([reason_row] if reason_row else []) + extra_rows + ([legal_row] if legal_row else []) + [[meaning], [uncertain], [action]]
    inner = Table(rows, colWidths=[inner_width])
    inner.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    card = Table([[inner]], colWidths=[CONTENT_W])
    # v93.41: dropped the risk-coloured full-card background wash (RED_SOFT/AMBER_SOFT/
    # GREEN_SOFT) per explicit reviewer feedback -- making every single finding fill its whole
    # card in red/amber reads as an alarm regardless of how serious it actually is, and the
    # risk is already unambiguous from the stamp. A calm, neutral card body keeps colour
    # meaningful instead of decorative.
    # v93.72: The Ledger also drops the risk-coloured box/left-accent border -- a stamped
    # verdict is the whole point of that design; repeating the same signal as a coloured frame
    # around every card reads as the dashboard alarm styling this concept exists to move away
    # from. A plain ink-neutral border is enough to mark the card's edge.
    card.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GREY_100), ("BOX", (0, 0), (-1, -1), .7, GREY_300), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return card


def compact_action(action, company):
    # v93.61: this used to check the title for a handful of keywords FIRST and, on any match,
    # always show a generic canned sentence -- the backend's real, specific action text
    # (action/description) was only ever used as a fallback for the rare title that matched
    # none of them. Since a title virtually always contains one of these common words, the
    # real text was routinely discarded. The real text is now the primary source; the generic
    # templates only apply when there genuinely is none.
    title = clean_text(action.get("title") or "Priority action")
    raw = clean_text(action.get("action") or action.get("description") or "")
    if raw:
        # External code review, visually confirmed: the first two actions on a live report both
        # ended with "..." right where the concrete instruction belongs. 155 chars is tighter
        # than almost every real action sentence app.py's build_green_social_actions() produces
        # -- even the SHORTEST fixed templates (no dynamic claim-type/wording lists at all) run
        # 140-200 chars on their own, so truncation routinely fired on ordinary, not just
        # worst-case, input. This table's cell spans nearly the full content width and already
        # wraps across lines (see actions_table()'s colWidths and claim-count rows elsewhere in
        # this file wrapping similarly), so there is room for a longer, still-complete sentence.
        return title, bounded_text(raw, 260)
    low = title.lower()
    if "green" in low or "empco" in low:
        return title, "Review exact consumer-facing wording and confirm scope, methodology, evidence, verification basis and limitations before reuse."
    if "social" in low:
        return title, "Document stakeholder scope, KPIs, workforce or audit evidence, grievance and remedy arrangements, and clear limitations."
    if "forced" in low or "supplier" in low:
        return title, "Document product and supplier traceability, risk assessment, mitigation, grievance, remediation and response readiness."
    if "evidence file" in low or "evidence" in low:
        return title, "Create one evidence file per claim with approved wording, source, owner, evidence link, review status and next review date."
    return title, "Assign an owner, evidence file, review status and completion date."


def actions_table(data, has_material_claims=True):
    # External review (ChatGPT): app.py's company_action_plan is a general-governance
    # generator that always returns entries regardless of whether any claim was actually
    # retained (e.g. "Create a social-claim register" appears even for a zero-findings scan)
    # -- shown next to "No material claim signal retained" this reads as remediation actions
    # for a deficiency that was never found. Every priority action must trace to a concrete
    # finding; when none exists, say so plainly instead of padding with generic advice.
    if not has_material_claims:
        p = Paragraph("No priority action is linked to a specific finding here, since none was retained in this scan. "
                       "Maintaining a claim register, evidence files and an approval workflow remains good practice regardless.", ST["small"])
        t = Table([[p]], colWidths=[CONTENT_W])
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, GREY_300), ("BACKGROUND", (0, 0), (-1, -1), GREY_100),
            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
        return t
    raw = list(data.get("company_action_plan") or [])[:3]
    defaults = [{"title":"Review priority claims","action":"Review exact wording, audience, scope and supporting evidence."},{"title":"Close evidence gaps","action":"Create claim-specific evidence files with accountable owners."},{"title":"Implement claim governance","action":"Require sustainability, legal, compliance and marketing approval before publication."}]
    while len(raw) < 3:
        raw.append(defaults[len(raw)])
    rows = []
    for idx, item in enumerate(raw, 1):
        title, desc = compact_action(item, company_name(data))
        rows.append([Paragraph(str(idx), ParagraphStyle(f"act{idx}", parent=ST["claim_title"], alignment=TA_CENTER)), Paragraph(f'<b>{esc(title)}</b><br/>{esc(desc)}', ST["small_dark"])])
    t = Table(rows, colWidths=[10*mm, CONTENT_W-10*mm])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, GREY_300), ("INNERGRID", (0, 0), (-1, -1), .4, GREY_300), ("BACKGROUND", (0, 0), (-1, -1), GREY_100), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def _plain_entity_match(raw):
    """v93.64: the raw entity_match value is an internal label from app.py's
    entity_match_details() -- e.g. "Direct - target named in title, target named in URL" --
    written for debugging, not for a report reader. Renders the same underlying fact in plain
    language instead of surfacing that internal string verbatim."""
    text = clean_text(raw)
    if not text:
        return "Not verified"
    low = text.lower()
    if low.startswith("direct"):
        return "Yes — clearly about this company"
    if low.startswith("rejected") or low.startswith("not verified"):
        return "Not verified"
    return "Not verified"


def external_signal_card(signal, width):
    title = bounded_text(signal.get("title") or "External public-source signal", 90)
    status = bounded_text(signal.get("status") or "Status unclear", 38)
    review = bounded_text(signal.get("review_status") or "Included — needs a human check", 50)
    source = signal.get("source_name") or urlparse(clean_text(signal.get("url"))).netloc.replace("www.", "") or clean_text(signal.get("category") or "External source")
    date = clean_text(signal.get("published_date") or "Date not available (age not verified)")
    age = clean_text(signal.get("age_status") or "")
    if signal.get("seen_in_earlier_scan"):
        date += " · also found in an earlier scan"
    if age == "closed":
        date += " · reported as closed, weighed lighter"
    elif age == "older":
        date += " · older case, weighed lighter"
    content = first_sentence(signal.get("content") or "", 160)
    related = clean_text(signal.get("related_claim_area") or ("Environmental claims" if signal.get("dimension") == "green" else "Social / labour claims"))
    # v93.61: make the title a clickable link to its source when a real http(s) URL is present,
    # so a reader doesn't have to copy a source name into a search engine to find the item --
    # confirmed missing entirely from the PDF. Restricted to http(s) to avoid ever emitting a
    # javascript:/data: scheme from externally-sourced content into the link markup.
    url = clean_text(signal.get("url"))
    if url.lower().startswith(("http://", "https://")):
        href = esc(url).replace('"', "&quot;")
        title_html = f'<a href="{href}" color="#1B2559"><u>{esc(title)}</u></a>'
    else:
        title_html = esc(title)
    rows = [[Paragraph(title_html, ST["claim_title"])], [Paragraph(f'<b>{esc(source)}</b> · {esc(date)}<br/><font color="#E5473B">{esc(status)}</font> · {esc(review)}', ST["source"])]]
    if content:
        rows.append([Paragraph(esc(content), ST["small"])])
    # v93.61: a missing entity_match silently defaulted to "Direct" -- implying a confirmed
    # entity match when none was actually determined; fixed to fall back honestly.
    # v93.64: "Entity match" plus app.py's raw internal label (e.g. "Direct - target named in
    # title, target named in URL") is process jargon exposed straight to the reader --
    # rephrased as a plain yes/no-style question a non-specialist reader would actually ask.
    rows.append([Paragraph(f'<b>Related claim area:</b> {esc(related)} · <b>About this company:</b> {esc(_plain_entity_match(signal.get("entity_match")))}', ST["source"])])
    inner = Table(rows, colWidths=[width-16])
    inner.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    card = Table([[inner]], colWidths=[width])
    # v93.41: dropped the full RED_SOFT-wash background (every external signal is already
    # filtered to negative-only, so a grid of several such cards previously read as a wall of
    # red) in favour of a neutral card with a red accent line.
    # v93.72: The Ledger drops the coloured accent line too, matching the same reasoning
    # applied to claim_card() -- the status text itself ("Legal complaint filed" etc.) already
    # carries the signal; repeating it as a coloured frame on every one of up to six cards
    # reads as dashboard styling, not a register page.
    card.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), GREY_100), ("BOX", (0, 0), (-1, -1), .6, GREY_300), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return card


def external_panel(data, limit):
    signals, total_retained = external_signals(data, limit)
    # v93.64: "Negative external stakeholder signals... Automated retained signals require
    # manual verification of status, entity link and claim relevance" was internal
    # process/pipeline language, not something a report reader would naturally say. Restated
    # in plain terms without changing what it actually claims: only critical sources are
    # shown, and a person should still check each one before relying on it.
    note = Paragraph("Only critical or negative external sources are shown here — positive, neutral and the company's own sources are left out. These were found automatically, so a person should still check that each one is accurate, about the right company, and relevant to the claim.", ST["source"])
    # External review (ChatGPT): "toon hoeveel externe bronnen zijn behouden en hoeveel
    # daarvan worden weergegeven" -- discloses the gap only when it actually exists, so a
    # scan whose retained signals all fit within `limit` still reads as a clean, uncluttered
    # panel.
    count_note = (Paragraph(f"Showing {len(signals)} of {total_retained} retained external signals; the rest remain available in the online scan.", ST["source"])
                  if total_retained > len(signals) else None)
    if not signals:
        # External code review: this used one generic, conditional sentence ("If external
        # search was unavailable, this does not confirm...") regardless of what actually
        # happened -- app.py's _v93_ext_verification_status() already tracks, per dimension,
        # whether the check was not performed, attempted but failed, partially completed or
        # genuinely completed with nothing found, but the PDF never looked at it: a reader with
        # only the PDF in hand (no access to the online scan's own status fields) could not
        # tell a clean, completed check apart from one that never ran. State each dimension's
        # actual status plainly instead of a one-size-fits-all hedge.
        if _is_internal_document_scan(data):
            empty_text = "Not completed — external-source screening is not performed for internal-document scans."
        else:
            verification = data.get("external_verification_status") or {}
            lines = []
            for dim_label, key in (("Green claims", "green"), ("Social claims", "social")):
                status = clean_text(verification.get(key))
                if not status:
                    continue
                # _v93_ext_verification_status() (app.py) always starts with one of these exact
                # four prefixes; map each to the plain Completed/Partly completed/Not completed
                # tag the review asked for, and keep that function's own detail text (already
                # written for a reader) as the explanation rather than re-deriving it here.
                if status.startswith("Performed"):
                    tag, detail = "Completed", status.removeprefix("Performed — ")
                elif status.startswith("Partially performed"):
                    tag, detail = "Partly completed", status.removeprefix("Partially performed ").lstrip("(").replace(") — ", ", ", 1)
                elif status.startswith("Attempted but failed"):
                    tag, detail = "Not completed", status.removeprefix("Attempted but failed ").lstrip("(").replace(") — ", ", ", 1)
                else:  # "Not performed (...)"
                    tag, detail = "Not completed", status.removeprefix("Not performed ").strip("()")
                # Same internal-jargon softening as the frontend's plainLanguage() helper --
                # "provider/query attempts" is pipeline terminology, not something a report
                # reader needs to parse.
                detail = detail.replace("provider/query attempts", "automated source checks")
                lines.append(f"<b>{esc(dim_label)}:</b> {tag} — {esc(detail)}")
            empty_text = "<br/>".join(lines) if lines else "No negative external public-source signal was retained."
        cards = Table([[Paragraph(empty_text, ST["small"])]], colWidths=[CONTENT_W])
        cards.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, GREY_300), ("BACKGROUND", (0, 0), (-1, -1), GREY_100), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    elif len(signals) == 1:
        cards = external_signal_card(signals[0], CONTENT_W)
    else:
        # v93.35: this hardcoded signals[0]/signals[1] regardless of how many signals were
        # actually passed in (up to `limit`, which build_company_report_pdf's auto-shrink
        # ladder varies up to 6) -- raising external_limit above 2 had no visible effect at
        # all. Render every retained signal, two per row.
        half_width = CONTENT_W * .5
        # Each outer cell adds a 3 pt gutter, so the card itself must be narrower
        # than the nominal half-page column.
        grid_rows = []
        for i in range(0, len(signals), 2):
            pair = signals[i:i+2]
            if len(pair) == 2:
                grid_rows.append([external_signal_card(pair[0], half_width-3), external_signal_card(pair[1], half_width-3)])
            else:
                grid_rows.append([external_signal_card(pair[0], half_width-3), ""])
        cards = Table(grid_rows, colWidths=[half_width, half_width])
        cards.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (0, 0), (0, -1), 3), ("LEFTPADDING", (1, 0), (1, -1), 3), ("RIGHTPADDING", (1, 0), (1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    wrap_rows = [[note], [cards]] + ([[count_note]] if count_note is not None else [])
    wrap = Table(wrap_rows, colWidths=[CONTENT_W])
    last = len(wrap_rows) - 1
    wrap_style = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, 0), 3), ("BOTTOMPADDING", (0, 1), (-1, last), 0)]
    if count_note is not None:
        wrap_style.append(("TOPPADDING", (0, 2), (-1, 2), 3))
    wrap.setStyle(TableStyle(wrap_style))
    return wrap


def _regulatory_basis_text(data):
    """v93.62: this text previously named both regulations with no applicability date at all,
    which a second reviewer flagged as imprecise -- EmpCo only becomes applicable from 27
    September 2026, and the Forced Labour Regulation's product-import ban only from 14
    December 2027, so a scan performed before either date should be framed as assessing
    readiness for a standard that is about to apply, not as a finding under a rule already in
    force. Both dates are stated as plain facts regardless of when the scan ran (so this stays
    correct after either date has passed); the "not yet applicable" framing is added only for
    a scan whose analysis_date genuinely precedes it."""
    analysis_date = clean_text(data.get("analysis_date") or "")[:10]
    empco_note = ("EmpCo becomes applicable from 27 September 2026; this scan, performed before that date, assesses "
        "claims against the substantiation standard EmpCo will require, as readiness preparation rather than a "
        "finding under a rule already in force") if (analysis_date and analysis_date < "2026-09-27") else \
        "applicable from 27 September 2026 for consumer-facing environmental and selected social claims"
    flr_note = ("its ban on placing goods made with forced labour on the EU market applies only from 14 December "
        "2027; a general supplier-conduct claim alone is not treated here as a forced-labour finding under that "
        "not-yet-applicable ban") if (analysis_date and analysis_date < "2027-12-14") else \
        "its ban on placing goods made with forced labour on the EU market, applicable from 14 December 2027"
    # The "as the forced-labour and supply-chain assurance lens" clause describes the
    # REGULATION itself and must always attach to it directly -- it previously trailed after
    # flr_note's own, already-complete sentence (the not-yet-applicable branch ends in "...that
    # not-yet-applicable ban"), producing a dangling, ungrammatical final clause. Reported live:
    # "...under that not-yet-applicable ban, as the forced-labour and supply-chain assurance
    # lens." An em dash now separates the two for either branch.
    return (f'The EU Empowering Consumers Directive (“EmpCo”, Directive (EU) 2024/825), {empco_note}; '
        f'the EU Forced Labour Regulation (Regulation (EU) 2024/3015) is used here as the forced-labour and '
        f'supply-chain assurance lens — {flr_note}.')


def _assessment_scope_text(data):
    """v93.71: a report named e.g. "Lidl" that quotes both a national site and group-level
    material under a single European regulatory lens needs an explicit statement of what was
    actually assessed -- a domain match alone doesn't establish the entity, market or
    audience. Names the entity, the reviewed domain and, where known, the audience the
    material addresses."""
    company = company_name(data)
    source = clean_text(data.get("original_url") or data.get("source_label") or "")
    host = ""
    if source:
        parsed = urlparse(source if "://" in source else f"//{source}")
        host = (parsed.hostname or "").removeprefix("www.")
    audience = clean_text((data.get("document_audience") or {}).get("audience") or "")
    scope = f"Assessed: {company}"
    if host:
        scope += f" ({host})"
    if audience:
        scope += f" — {audience[:1].lower()}{audience[1:]}"
    scope += ". Other markets, brands, group entities or languages are covered only where directly quoted in a finding above."
    return scope


def assessment_basis(data):
    meta = metadata(data)
    left = [Paragraph("<b>COVERAGE AND CONFIDENCE</b>", ST["card_label"]), Paragraph(f'{esc(meta["coverage"])} · {esc(meta["confidence"])}', ST["small_dark"]), Paragraph(esc(meta["confidence_reason"]), ST["source"]), Paragraph(esc(_assessment_scope_text(data)), ST["source"])]
    right = [Paragraph("<b>RELEVANT REGULATIONS</b>", ST["card_label"]), Paragraph(esc(_regulatory_basis_text(data)), ST["source"])]
    t = Table([[left, right]], colWidths=[CONTENT_W*.52, CONTENT_W*.48])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .6, GREY_300), ("LINEBEFORE", (1, 0), (1, 0), .4, GREY_300), ("BACKGROUND", (0, 0), (-1, -1), BLUE_SOFT), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def _int_or(summary, key, default):
    value = summary.get(key)
    return int(value) if value is not None else default


def _methodology_access_note(data):
    """v93.61: this text used to be a hardcoded, unconditional claim that some pages "could
    not be reached at all" -- shown even on a scan where every page was fetched cleanly.
    Derive the actual access caveat from the same crawl_diagnostics already used by
    reliability_warning(), so the methodology text only claims what actually happened on
    this scan."""
    if _is_internal_document_scan(data):
        return "Only the text actually reviewed supports the findings above."
    diag = data.get("crawl_diagnostics") or {}
    attempted = int(diag.get("pages_attempted") or 0)
    failed = int(diag.get("pages_failed") or 0)
    thin = int(diag.get("pages_thin") or 0)
    fallback = int(diag.get("pages_retrieved_via_fallback") or 0)
    parts = []
    if failed:
        parts.append(f"{failed} of {attempted} page fetch(es) failed" if attempted else f"{failed} page fetch(es) failed")
    if thin:
        parts.append(f"{thin} page(s) returned unusually little text")
    if fallback:
        parts.append(f"{fallback} page(s) needed a fallback extraction method")
    if not parts:
        return "Every reviewed page or document was successfully read; only the text actually reviewed supports the findings above."
    return "; ".join(parts).capitalize() + " — only the text actually reviewed supports the findings above."


def coverage_sources_methodology(data, limit=5):
    pages,documents,summary=scan_inventory_items(data)
    combined=pages+documents
    shown=combined[:max(1,limit)]
    total=len(combined)
    # v93.71: "9 website page(s) · 2 document(s) / PDF(s) · 2 domain(s)" read as a raw system
    # count dump rather than a sentence. Spelled out in plain English; a zero-count part is
    # left out rather than shown as "0 document(s)".
    _n_pages=_int_or(summary,"website_pages_reviewed",len(pages))
    _n_docs=_int_or(summary,"documents_reviewed",len(documents))
    _n_domains=_int_or(summary,"domains_reviewed",0)
    _count_parts=[]
    if _n_pages: _count_parts.append(f"{_n_pages} website page{'s' if _n_pages != 1 else ''}")
    if _n_docs: _count_parts.append(f"{_n_docs} document{'s' if _n_docs != 1 else ''}")
    # External code review: an internal-document scan has no website domain to speak of, so
    # domains_reviewed is always 0 there -- this used to always append "reviewed across 0
    # domains" regardless, which reads as a meaningless, slightly alarming-looking count for a
    # document-only scan. Only mention the domain count when at least one was actually reviewed.
    if not _count_parts:
        count_line="Coverage not available"
    elif _n_domains:
        count_line=f"{' and '.join(_count_parts)} reviewed across {_n_domains} domain{'s' if _n_domains != 1 else ''}"
    else:
        count_line=f"{' and '.join(_count_parts)} reviewed"
    source_lines=[inventory_source_label(x) for x in shown]
    if total>len(shown):
        source_lines.append(f'+ {total-len(shown)} additional reviewed source(s) listed in the online scan')
    left=[Paragraph("<b>REVIEWED PAGES AND DOCUMENTS</b>",ST["card_label"]),
          Paragraph(esc(count_line),ST["small_dark"]),
          Paragraph("<br/>".join(f'• {esc(x)}' for x in source_lines) if source_lines else "Source list not available.",ST["source"])]
    right=[Paragraph("<b>METHODOLOGY</b>",ST["card_label"]),
           Paragraph(esc(_methodology_access_note(data)) + " This scan applies the EU's EmpCo Directive, the Forced Labour Regulation and Durably's own claim-risk methodology — see the full methodology PDF for details.",ST["source"])]
    t=Table([[left,right]],colWidths=[CONTENT_W*.58,CONTENT_W*.42])
    t.setStyle(TableStyle([("BOX",(0,0),(-1,-1),.6,GREY_300),("LINEBEFORE",(1,0),(1,0),.4,GREY_300),("BACKGROUND",(0,0),(-1,-1),BLUE_SOFT),("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),7),("RIGHTPADDING",(0,0),(-1,-1),7),("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6)]))
    return t


def _fit_text_to_width(text, font, size, max_width):
    if stringWidth(text, font, size) <= max_width:
        return text
    ellipsis = "…"
    while text and stringWidth(text + ellipsis, font, size) > max_width:
        text = text[:-1].rstrip()
    return (text + ellipsis) if text else ellipsis


def _draw_page_paper(canvas):
    """v93.73: "Signal" drops v93.72's framed-document look (a full inset border rule on every
    page, evoking a notarised register) for a plain near-white ground plus a bold navy masthead
    bar across the very top edge -- a dashboard/report banner, not a paper frame. ReportLab
    invokes onFirstPage/onLaterPages at page-begin, before that page's flowable content is
    drawn, so painting here leaves everything drawn afterwards sitting correctly on top of it."""
    canvas.saveState()
    canvas.setFillColor(PAPER)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    canvas.setFillColor(NAVY)
    canvas.rect(0, PAGE_H - 3 * mm, PAGE_W, 3 * mm, stroke=0, fill=1)
    canvas.restoreState()


def draw_footer(canvas, doc):
    _draw_page_paper(canvas)
    page = canvas.getPageNumber()
    canvas.saveState()
    canvas.setStrokeColor(GREY_300)
    canvas.setLineWidth(.5)
    canvas.line(MARGIN_X, 8.5*mm, PAGE_W-MARGIN_X, 8.5*mm)
    font, size = "Helvetica-Oblique", 6.5
    canvas.setFont(font, size)
    canvas.setFillColor(GREY_500)
    disclaimer = "Indicative screening only — not legal advice. Results require legal, compliance and subject-matter review before external use."
    total = getattr(doc, 'total_pages_hint', None)
    page_label = f"Page {page} of {total}" if total else f"Page {page}"
    # v98.6: two lines. Line 1: the disclaimer (always complete) and the page number. Line 2: the copyright with the collaboration and the
    # company name (the name is shortened when the line is too narrow). One line was too narrow for the disclaimer AND the collaboration.
    available_w = PAGE_W - 2*MARGIN_X
    gap = 6*mm
    page_w = stringWidth(page_label, font, size)
    disclaimer = _fit_text_to_width(disclaimer, font, size, available_w - page_w - gap)
    canvas.drawString(MARGIN_X, 6.0*mm, disclaimer)
    canvas.drawRightString(PAGE_W-MARGIN_X, 6.0*mm, page_label)
    credit = "\u00a9 Durably, in collaboration with Novarisq Consulting"
    name = company_name(getattr(doc, 'report_data', {}) or {})
    room = available_w - stringWidth(credit + " \u00b7 ", font, size)
    credit_line = credit + (" \u00b7 " + _fit_text_to_width(name, font, size, room) if name and room > 15*mm else "")
    canvas.drawString(MARGIN_X, 3.0*mm, credit_line)
    canvas.restoreState()


def _no_findings_placeholder(data):
    """External review (ChatGPT): the zero-findings placeholder card used to hardcode
    risk="Low", which risk_color() renders as a solid GREEN pill -- indistinguishable from a
    genuine, explicitly-established low-risk result. That is only honest when the scan
    actually had enough material to support it; when coverage was limited (see
    reliability_warning(), already computed from the same crawl_diagnostics), "we found
    nothing" only means "we found nothing in the little we could review", which must read as
    neutral/uncertain, not as a positive result. Also distinguishes the wording from a
    definitive "no claim exists" -- neither case asserts more than the scan actually
    established."""
    if reliability_warning(data):
        risk = "Not assessed"
        claim_text = ("We could not find a sustainability claim needing attention in the material we were able to "
                       "review. Coverage was limited (see the data reliability note on this page), so this does not "
                       "confirm the absence of risky wording elsewhere.")
        why_flagged = "Coverage was limited, so this result reflects only the material actually reviewed, not a completed check of the company's full communications."
    else:
        risk = "Low"
        claim_text = "No material sustainability claim was retained in the reviewed material."
        why_flagged = "No material wording issue was retained in this first-pass screening."
    return {"representative": {"claim_type": "No material claim signal retained", "risk": risk, "claim_text": claim_text,
        "why_flagged": why_flagged, "evidence_needed": ["Maintain claim-specific evidence and approval records"],
        "suggested_rewrite": "Continue using precise wording supported by current evidence."}, "occurrences": []}


def _build_once(data, additional_limit=2, external_limit=2, excerpt_chars=220, source_limit=5, total_pages=None, inventory_limit=300, include_inventory=True):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=MARGIN_TOP, bottomMargin=MARGIN_BOTTOM, allowSplitting=1,
        title=f"{company_name(data)} — Sustainability Claims Risk Scan", author="Durably", subject="Sustainability claims risk scan report")
    doc.report_data = data
    doc.total_pages_hint = total_pages
    clusters = cluster_claims(data)
    if not clusters:
        # External code review, point 8, visually confirmed: a scan with ZERO retained findings
        # still got the full 4-page narrative -- page 2 showed only a "Top finding" section
        # containing the placeholder "No material claim signal retained" card (a risk badge and
        # all, for something that isn't a finding), and the appendix page showed an empty "Full
        # list of findings" table. Both pages conveyed nothing not already stated on page 1.
        # "Gewenst: gebruik voor nul bevindingen een compact rapport van één of twee pagina's:
        # conclusie, dekking, beperkingen en eventuele vervolgstap." A missing finding must not
        # appear as a numbered finding or a "Top finding" card. This compact path reuses the
        # same building blocks as page 1/3 of the normal report (so it stays visually
        # consistent) but skips the findings-detail page and the empty appendix entirely.
        flow = []
        flow += header_block(data, "Company claim-risk report · Assessment overview")
        flow.append(summary_box(data, clusters)); flow.append(Spacer(1, 3.6*mm))
        flow.append(section_title("Score overview")); flow.append(score_row(data)); flow.append(Spacer(1, 2.4*mm))
        flow.append(entity_context_bar(data)); flow.append(Spacer(1, 2.6*mm))
        flow.append(Paragraph(f'{esc(_SCORE_TIER_LEGEND)} {esc(score_relationship_text(data))}', ST["source"]))
        flow.append(Spacer(1, 1.6*mm))
        rp_panel = reliability_panel(data)
        if rp_panel is not None:
            flow.append(rp_panel); flow.append(Spacer(1, 3.2*mm))
        scope = scope_panel(data)
        if scope is not None:
            flow.append(scope); flow.append(Spacer(1, 3.2*mm))
        flow.append(section_title("Coverage and limitations"))
        flow.append(coverage_sources_methodology(data, source_limit)); flow.append(Spacer(1, 2.6*mm))
        ext_panel = external_panel(data, external_limit)
        if ext_panel is not None:
            flow.append(section_title("External concerns identified")); flow.append(ext_panel); flow.append(Spacer(1, 2.6*mm))
        flow.append(section_title("Next step")); flow.append(actions_table(data, has_material_claims=False))
        if include_inventory:
            flow += ai_review_flow(data)
        doc.build(flow, onFirstPage=draw_footer, onLaterPages=draw_footer)
        return buf.getvalue()
    material = clusters[0] if clusters else _no_findings_placeholder(data)
    additional = clusters[1:1+additional_limit]
    # v85: clusters are sorted purely by (risk, claim_score) with no dimension awareness, so a
    # scan with e.g. three High-risk social findings but a slightly higher-scoring green
    # finding on top could show three green cards and zero social ones in the PDF, even though
    # social was the more material risk. If the finding shown as "most material" leaves the
    # OTHER dimension completely unrepresented, swap the lowest-ranked additional slot for the
    # best-ranked cluster of that missing dimension (only when there's room to do so).
    # v93.38: an UNCONDITIONAL swap could shove in a trivial/Low-risk finding from the missing
    # dimension purely to tick a "both dimensions shown" box, displacing a genuinely more
    # urgent group -- a second reviewer flagged this. Only substitute when the candidate
    # itself clears an absolute materiality floor (Medium or above); a Low-risk-only missing
    # dimension is instead just named in a short note rather than forced into a detail slot.
    dimension_balanced = False
    if additional:
        shown_dims = {str((material.get("representative") or {}).get("dimension","")).lower()}
        shown_dims |= {str(c.get("representative",{}).get("dimension","")).lower() for c in additional}
        other_dim = "social" if "green" in shown_dims and "social" not in shown_dims else ("green" if "social" in shown_dims and "green" not in shown_dims else "")
        if other_dim:
            shown_ids = {id(material)} | {id(c) for c in additional}
            candidate = next((c for c in clusters if str(c.get("representative",{}).get("dimension","")).lower()==other_dim and id(c) not in shown_ids), None)
            MATERIALITY_FLOOR = 2  # risk_rank: 1=Low, 2=Medium, 3=High, 4=Very high
            if candidate and candidate["group_priority"][0] >= MATERIALITY_FLOOR:
                additional[-1] = candidate
                dimension_balanced = True
    # v93.41: the report is now split across dedicated pages by REASON FOR READING, not just by
    # however much fit before the page ran out, per explicit reviewer feedback: an executive
    # reader wants "what needs attention / where / what do I do" in two minutes, with the
    # detailed evidence, external context and full appendix each on their own page so nothing
    # competes with the overview for attention. Page 1 is the overview (conclusion, score, the
    # attention table, first actions); page 2 is the detailed evidence (the actual quotes,
    # explanation and recommendations); page 3 is external signals plus the scan's own coverage/
    # confidence context; the appendix (full findings + methodology) is always a separate,
    # clearly-labelled final section. This raises the CORE narrative's page floor from 2 to 3
    # (three hard page breaks), which is still within the up-to-4-page budget the auto-shrink
    # ladder below targets and matches prior explicit guidance that 3 pages is an expected,
    # not exceptional, length for this report.
    flow = []
    # PAGE 1 -- overview: what's wrong, how serious, what to do about it first.
    flow += header_block(data, "Company claim-risk report · Assessment overview")
    flow.append(summary_box(data, clusters)); flow.append(Spacer(1, 3.6*mm))
    flow.append(section_title("Score overview")); flow.append(score_row(data)); flow.append(Spacer(1, 2.4*mm))
    flow.append(entity_context_bar(data)); flow.append(Spacer(1, 2.6*mm))
    # External review (ChatGPT): three score cards (Overall/Green/Social) sat side by side
    # with no explanation of what the risk bands mean or how the three numbers relate --
    # app.py's why_score.global already computes exactly that (a weighted combination of the
    # green and social scores, calibrated so neither one automatically dominates) but
    # report_pdf.py never surfaced it. See score_relationship_text().
    flow.append(Paragraph(f'{esc(_SCORE_TIER_LEGEND)} {esc(score_relationship_text(data))}', ST["source"]))
    flow.append(Spacer(1, 1.6*mm))
    # v93.71: added per reviewer feedback -- the appendix can show every retained finding as
    # "High" while the overview score reads lower, which looks contradictory without knowing
    # that wording severity is weighted far more heavily than repetition, and that repeated
    # findings raise but don't multiply the result. Also discloses that one quoted passage can
    # legitimately appear under more than one claim category.
    # External code review, point 10: this full explanation sat on page 1, between the score
    # cards and "What needs attention" -- "lange teksten over... scoreweging... onderbreekt het
    # overzicht" (interrupts the overview). The full text now lives in the METHODOLOGY card on
    # the context page (see coverage_sources_methodology()); page 1 gets one short pointer.
    flow.append(Paragraph("Scores weight claim wording, evidence gaps, context and sector exposure; see Methodology for how.", ST["source"])); flow.append(Spacer(1, 3.2*mm))
    rp = reliability_panel(data)
    if rp is not None:
        # Kept on page 1, not moved to the later context page: a genuine coverage limitation
        # can make the very conclusion above less certain, so the reader needs to see it
        # immediately, not after already having acted on the headline result.
        flow.append(rp); flow.append(Spacer(1, 3.2*mm))
    scope = scope_panel(data)
    if scope is not None:
        flow.append(scope); flow.append(Spacer(1, 3.2*mm))
    flow.append(section_title("What needs attention"))
    # v93.37-v93.64: this sentence went through several rounds of disclosing exactly how
    # findings were grouped/selected and how many appear where (see git history for the prior
    # wording and its reasoning) -- all still true, but per external code review point 10,
    # "lange teksten over... selectie van representatieve citaten... onderbreekt het overzicht"
    # (interrupts the overview): that full explanation now lives in the METHODOLOGY card on the
    # context page (_FINDING_SELECTION_METHODOLOGY_NOTE). Page 1 keeps only the one piece of
    # dynamic disclosure that matters for THIS scan specifically -- whether a group was swapped
    # in to represent a dimension that would otherwise be missing entirely -- since a reader
    # could otherwise wrongly assume the two groups below are simply the two highest-scoring
    # ones. Everything else (how many groups, how examples are chosen) is self-evident from the
    # "Top finding"/"Additional findings" headers themselves on the next page.
    if dimension_balanced:
        short_note = "The priority findings below were chosen to represent both green and social risks, not only the highest-scoring group. The appendix lists every retained finding."
    else:
        short_note = "The priority findings are shown in detail below. The appendix lists every retained finding."
    flow.append(Paragraph(short_note, ST["small"]))
    flow.append(Spacer(1, 1.8*mm))
    top_selected = [material] + additional
    flow.append(risk_driver_table(top_selected)); flow.append(Spacer(1, 4*mm))
    flow.append(section_title("Priority actions")); flow.append(actions_table(data, has_material_claims=bool(clusters)))
    flow.append(PageBreak())

    # PAGE 2 -- the evidence itself: exact quotes, why they matter, what to do.
    flow += header_block(data, "Company claim-risk report · Findings in detail")
    # The fictional example is the same for every claim of one type, so it is shown once (on the first card of
    # that type) instead of repeating on each card -- this keeps the findings pages short.
    examples_shown = {rewrite_example_text(material.get('representative') or {}, 520)}
    flow.append(section_title("Top finding")); flow.append(KeepTogether(claim_card(material, excerpt_chars, True, ref=1))); flow.append(Spacer(1, 3.6*mm))
    additional_title = section_title("Additional findings")
    if additional:
        for idx, c in enumerate(additional, 2):
            ex_text = rewrite_example_text(c.get('representative') or {}, 520)
            card_flow = claim_card(c, min(190, excerpt_chars), False, ref=idx, show_example=(ex_text not in examples_shown))
            # the heading stays with the FIRST card: with the longer rewrite text the first card may no longer fit
            # under the top finding, and a heading alone at the bottom of a page reads as a layout error
            flow.append(KeepTogether([additional_title, card_flow] if idx == 2 else [card_flow]))
            examples_shown.add(ex_text); flow.append(Spacer(1, 2.6*mm))
    else:
        flow.append(additional_title)
    if not additional and clusters:
        # Only shown when there genuinely IS a single top finding and no others -- "no
        # additional finding" implies at least one finding exists. External code review: this
        # used to also fire for a scan with ZERO findings at all (material is then
        # _no_findings_placeholder(), not a real finding), where "No additional finding is
        # shown... Full details remain available in the online scan" makes no sense -- there is
        # no additional finding to not show, and nothing further to look up either.
        flow.append(Paragraph("No additional finding is shown in this concise report. Full details remain available in the online scan.", ST["small"]))
    flow.append(PageBreak())

    # PAGE 3 -- context that supports, but doesn't gate, the findings above: what outside
    # sources say, and the scan's own coverage, confidence and regulatory basis.
    flow += header_block(data, "Company claim-risk report · External signals and context")
    # v93.71: "What external sources say" reads as a neutral, broad survey, but the panel
    # beneath it is deliberately negative-only (see external_panel's own note) -- "External
    # concerns identified" names what's actually shown instead of implying a balanced summary.
    flow.append(section_title("External concerns identified")); flow.append(external_panel(data, external_limit)); flow.append(Spacer(1, 2.6*mm))
    flow.append(assessment_basis(data)); flow.append(Spacer(1, 2.6*mm))
    # v93.61: "What we looked at" used to sit AFTER the (potentially long) full claim-inventory
    # table on the appendix page -- confirmed by inspection to be able to land at the bottom of
    # a full page, or spill onto a near-empty trailing page, depending on how many rows the
    # inventory table needed. Moved here, onto the context page that already has the spare
    # room, so the appendix page below is just the findings table with nothing else competing
    # for space on it.
    flow.append(section_title("What we looked at")); flow.append(coverage_sources_methodology(data, source_limit))
    # External code review, point 10: the full scoring-weight and finding-selection
    # explanations used to sit on page 1 as two long paragraphs, interrupting the overview. A
    # short pointer stays there (see above); the full text lives here instead, as plain
    # full-width paragraphs rather than packed into the narrower METHODOLOGY card, which keeps
    # that card's own height predictable regardless of how long this text is.

    if include_inventory:
        # v93.34/v93.35: option 4 -- the narrative above only ever details the top 3 claim
        # clusters (one example each); this appendix lists every materially retained finding
        # for full traceability. Per explicit product decision, this is the FULL inventory,
        # not a page-budget-limited slice -- "the rest is online" is not good enough for a
        # mailed/downloaded PDF that may be the recipient's only lasting record of the scan.
        # inventory_limit (300) is a pathological-input safety bound only, expected to bind
        # only for a scan with an implausible number of findings. include_inventory=False is
        # used solely to probe how many pages the CORE narrative needs (see
        # build_company_report_pdf) -- the real, returned PDF always includes this section.
        # v93.41: the appendix now always starts on its own page with its own header, clearly
        # separated from the read-through narrative above, per explicit reviewer feedback.
        flow.append(PageBreak())
        flow += header_block(data, "Company claim-risk report · Full findings")
        # External review (ChatGPT): "noem een lijst alleen 'volledig' wanneer werkelijk alle
        # bevindingen zijn opgenomen" -- full_claim_inventory_table already caps at
        # inventory_limit and shows a truncation note below the table when it does, but the
        # SECTION TITLE above it still unconditionally said "Full list of findings" even in
        # that case. Recompute the same materiality filter it uses to know in advance whether
        # this run will actually be complete.
        _inv_rows = [r for r in (data.get("claim_inventory") or data.get("findings") or []) if isinstance(r, dict) and is_material(r)]
        if not _inv_rows:
            _inv_rows = [r for r in (list(data.get("green_findings") or []) + list(data.get("social_findings") or [])) if isinstance(r, dict) and is_material(r)]
        _inv_truncated = len(_inv_rows) > inventory_limit
        flow.append(section_title("List of findings (highest-risk subset shown)" if _inv_truncated else "Full list of findings"))
        # External review (ChatGPT): "gebruik... vaste bevindingnummers door het hele rapport"
        # -- this table numbers every individually retained CLAIM, while the "What needs
        # attention" table on page 1 numbers the top 3 grouped CLUSTERS; the two numbering
        # schemes are not the same list and were never labelled as such. State that plainly
        # rather than implying the numbers correspond.
        flow.append(Paragraph("Numbered independently below, ordered by risk — these numbers do not correspond to the numbering in the "
                               "&ldquo;What needs attention&rdquo; table on page 1. A row for one of the findings detailed there is marked "
                               "&ldquo;Finding #N above&rdquo; with that same number.", ST["source"]))
        flow.append(Spacer(1, 1.6*mm))
        # External code review, point 12: top_selected is the exact [material]+additional list
        # risk_driver_table() and the page-2 detail cards both number 1/2/3 -- reuse the same
        # mapping here so a matching appendix row can point back to the right card.
        _ref_lookup = {claim_title(c["representative"]).lower(): n for n, c in enumerate(top_selected, 1)}
        flow += full_claim_inventory_table(data, max_rows=inventory_limit, ref_lookup=_ref_lookup)
        flow += ai_review_flow(data)
        # v99.0: here it follows the findings list instead of overflowing the context page
        flow.append(Spacer(1, 3.6*mm))
        flow.append(KeepTogether([section_title("How scores and findings are determined"),
                                  Paragraph(esc(_SCORE_WEIGHTING_METHODOLOGY_NOTE), ST["source"]), Spacer(1, 1.6*mm),
                                  Paragraph(esc(_FINDING_SELECTION_METHODOLOGY_NOTE), ST["source"])]))
    doc.build(flow, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buf.getvalue()


def _page_count(pdf_bytes):
    try:
        from pypdf import PdfReader
        return len(PdfReader(io.BytesIO(pdf_bytes)).pages)
    except Exception:
        return None


def build_company_report_pdf(data: dict) -> bytes:
    """Build the company claim-risk report PDF.

    The CORE narrative (score overview, most material finding, additional material findings,
    external signals, priority actions) targets a concise 3-5 pages (v93.64: widened from 2-4
    to accommodate the larger, more readable font sizes above without losing detail such as
    the green/social dimension balance or longer excerpts), protected by the auto-shrink
    ladder below rather than by cutting content that matters. The "Full claim
    inventory" appendix (v93.34) is then always appended IN FULL -- per explicit product
    decision, a mailed/downloaded PDF is often the recipient's only lasting record of the
    scan, so "the rest remains available online" is not an adequate substitute for a claim
    that was actually retained. A scan with many distinct findings can therefore legitimately
    produce a PDF longer than 4 pages; that is expected, not a bug. The narrative-fitting probe
    below builds without the appendix (include_inventory=False) purely to measure how many
    pages the core narrative itself needs; the returned PDF always has the full appendix.
    Once the narrative variant is chosen, the PDF is built once more with the known final page
    count so the footer can read "Page X of N" correctly instead of an earlier guess.
    """
    # v84: external_limit's top tier was 2 -- combined across BOTH green and social, so
    # up to 8 genuinely retained, filtered negative sources (now that targeted_negative_sources
    # allows up to 10 per dimension) could exist and still show at most 2 in the PDF. Raised the
    # starting tiers; the existing auto-shrink ladder below already handles the case where a
    # scan has too many findings/sources to fit the page budget, same as it always has for
    # additional_limit/source_limit.
    variants = [
        dict(additional_limit=2, external_limit=6, excerpt_chars=220, source_limit=6),
        dict(additional_limit=2, external_limit=4, excerpt_chars=200, source_limit=5),
        dict(additional_limit=1, external_limit=3, excerpt_chars=180, source_limit=4),
        dict(additional_limit=1, external_limit=2, excerpt_chars=165, source_limit=3),
        dict(additional_limit=0, external_limit=1, excerpt_chars=150, source_limit=3),
    ]
    chosen = variants[-1]
    for variant in variants:
        probe = _build_once(deepcopy(data), include_inventory=False, **variant)
        count = _page_count(probe)
        if count is None:
            # Page count couldn't be measured (pypdf unavailable) -- build the real,
            # full-appendix PDF directly with the most generous variant rather than guessing.
            return _build_once(deepcopy(data), **variants[0])
        chosen = variant
        # v93.64: was <= 4 -- the font-size increase above (readability fix) means the same
        # content now needs a little more vertical space, so the fixed 3-hard-page-break
        # narrative structure (see _build_once) can genuinely need a 4th page for a normal,
        # moderate scan instead of only for an unusually large one. Loosened by one page so a
        # normal scan still gets the more generous variants (dimension balance, longer
        # excerpts) instead of being forced to the most compact one just to claw back the
        # space the larger fonts now use.
        if count <= 5:
            break
    final_probe = _build_once(deepcopy(data), **chosen)
    final_count = _page_count(final_probe)
    if final_count is None:
        return final_probe
    return _build_once(deepcopy(data), total_pages=final_count, **chosen)


if __name__ == "__main__":
    import json, sys
    source = sys.argv[1] if len(sys.argv) > 1 else "/tmp/scan_result.json"
    target = sys.argv[2] if len(sys.argv) > 2 else "/tmp/company_report_test.pdf"
    with open(source, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    with open(target, "wb") as handle:
        handle.write(build_company_report_pdf(payload))
    print(target)
