"""Turns an issue into a diagram image, HTML (email and web) and a PDF study guide.

All text written by the AI is escaped here, so it can never inject HTML or scripts.
All links come from our article data, never from the AI.
"""

import html
import io
import os
import textwrap
from datetime import date
from pathlib import Path

from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont

from playcards.models import Article
from playcards.newsletter.content import Diagram, IssueContent
from playcards.tracks import Track

FONT_CANDIDATES = [  # Regular, bold. Windows locally; DejaVu in the Docker image
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]
FOOTER = "<!--FOOTER-->"  # Replaced per subscriber with their own unsubscribe link


def fonts() -> tuple[str, str]:
    if os.environ.get("PLAYCARDS_FONT"):
        regular = os.environ["PLAYCARDS_FONT"]
        return regular, os.environ.get("PLAYCARDS_FONT_BOLD", regular)
    for regular, bold in FONT_CANDIDATES:
        if Path(regular).exists() and Path(bold).exists():
            return regular, bold
    raise RuntimeError("No font found. Set PLAYCARDS_FONT to a .ttf file.")


# ---------- Diagram ----------

def draw_diagram(diagram: Diagram) -> bytes:
    """Draws the steps top to bottom as boxes joined by arrows. Returns PNG bytes."""
    regular, bold = fonts()
    title_font, box_font = ImageFont.truetype(bold, 34), ImageFont.truetype(regular, 30)
    width, box_w, box_h, gap, top = 1000, 760, 110, 60, 110
    height = top + len(diagram.steps) * (box_h + gap) - gap + 40
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    draw.text((width / 2, 50), diagram.title, font=title_font, fill="#1d1d1f", anchor="mm")

    left = (width - box_w) / 2
    for number, step in enumerate(diagram.steps):
        y = top + number * (box_h + gap)
        draw.rounded_rectangle((left, y, left + box_w, y + box_h), radius=18,
                               fill="#eef3ff", outline="#3a5bd9", width=3)
        label = "\n".join(textwrap.wrap(f"{number + 1}. {step}", 40)[:2])
        draw.multiline_text((width / 2, y + box_h / 2), label, font=box_font, fill="#1d1d1f",
                            anchor="mm", align="center")
        if number < len(diagram.steps) - 1:  # Arrow down to the next box
            x, y1, y2 = width / 2, y + box_h + 6, y + box_h + gap - 6
            draw.line((x, y1, x, y2), fill="#3a5bd9", width=4)
            draw.polygon([(x - 12, y2 - 14), (x + 12, y2 - 14), (x, y2)], fill="#3a5bd9")

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


# ---------- HTML ----------

def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _paragraphs(text: str) -> str:
    return "".join(f'<p style="margin:0 0 12px">{_e(p.strip())}</p>' for p in text.split("\n") if p.strip())


def _source_links(ids: list[str], articles: dict[str, Article]) -> str:
    links = [f'<a href="{_e(str(articles[i].url))}" style="color:#3a5bd9">{_e(articles[i].source)}</a>'
             for i in ids if i in articles]
    return " · ".join(links)


def render_html(content: IssueContent, track: Track, day: date, articles: dict[str, Article],
                diagram_url: str, web_url: str) -> str:
    """One HTML document for both email and web. Inline styles, because email apps drop <style> tags."""
    box = "background:#f5f5f7;border-radius:10px;padding:14px 16px;margin:12px 0"
    stories = ""
    for story in content.stories:
        terms = "".join(f"<li><b>{_e(t.term)}</b>: {_e(t.meaning)}</li>" for t in story.key_terms)
        stories += f"""
<h2 style="font-size:20px;margin:28px 0 8px">{_e(story.headline)}</h2>
{_paragraphs(story.summary)}
<p style="margin:0 0 12px"><b>Why it matters:</b> {_e(story.why_it_matters)}</p>
{f'<ul style="margin:0 0 12px;padding-left:20px">{terms}</ul>' if terms else ''}
<p style="margin:0;font-size:14px;color:#6e6e73">Sources: {_source_links(story.article_ids, articles)}</p>"""

    lesson = content.lesson
    hits = "".join(f'<li style="margin-bottom:6px">{_e(h.text)} '
                   f'<span style="font-size:14px">({_source_links([h.article_id], articles)})</span></li>'
                   for h in content.quick_hits)
    lesson_sources = (f'<p style="font-size:14px;color:#6e6e73">Read more: '
                      f'{_source_links(lesson.article_ids, articles)}</p>' if lesson.article_ids else "")

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_e(content.subject)}</title></head>
<body style="margin:0;background:#ffffff">
<div style="max-width:640px;margin:0 auto;padding:24px 20px;font-family:Arial,Helvetica,sans-serif;font-size:16px;line-height:1.55;color:#1d1d1f">
<p style="margin:0;font-size:13px;color:#6e6e73">PLAYCARDS · {_e(track.name.upper())} · {day:%d %B %Y}
 · <a href="{_e(web_url)}" style="color:#6e6e73">View in browser</a></p>
<h1 style="font-size:26px;line-height:1.25;margin:8px 0 12px">{_e(content.subject)}</h1>
{_paragraphs(content.intro)}
{stories}
<hr style="border:none;border-top:1px solid #d2d2d7;margin:32px 0">
<p style="margin:0;font-size:13px;color:#3a5bd9;font-weight:bold">LESSON OF THE DAY</p>
<h2 style="font-size:22px;margin:6px 0 12px">{_e(lesson.title)}</h2>
{_paragraphs(lesson.explanation)}
<div style="{box}"><b>Think of it like this:</b> {_e(lesson.analogy)}</div>
<img src="{_e(diagram_url)}" alt="Diagram: {_e(" → ".join(lesson.diagram.steps))}" width="600"
 style="width:100%;max-width:600px;height:auto;margin:12px 0">
<div style="{box}"><b>Try it (30 minutes):</b> {_e(lesson.try_it)}</div>
{lesson_sources}
{f'<hr style="border:none;border-top:1px solid #d2d2d7;margin:32px 0"><h2 style="font-size:18px">Quick hits</h2><ul style="padding-left:20px">{hits}</ul>' if hits else ''}
<p style="font-size:13px;color:#6e6e73;margin-top:32px">The full study guide is attached as a PDF.
Every story was checked against its sources by our fact-checking agent.</p>
{FOOTER}
</div></body></html>"""


# ---------- PDF ----------

class _Pdf(FPDF):
    def footer(self):
        self.set_y(-15)
        self.set_font("body", size=8)
        self.set_text_color(110, 110, 115)
        self.cell(0, 10, f"Playcards study guide · page {self.page_no()}", align="C")


def render_pdf(content: IssueContent, track: Track, day: date, articles: dict[str, Article],
               diagram_png: bytes) -> bytes:
    regular, bold = fonts()
    pdf = _Pdf(format="A4")
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=20)
    pdf.add_font("body", "", regular)
    pdf.add_font("body", "B", bold)
    pdf.add_page()

    def heading(text: str, size: int, color=(29, 29, 31)):
        pdf.set_font("body", "B", size)
        pdf.set_text_color(*color)
        pdf.multi_cell(0, size * 0.5, text, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    def para(text: str, size: int = 11, style: str = ""):
        pdf.set_font("body", style, size)
        pdf.set_text_color(29, 29, 31)
        pdf.multi_cell(0, 6, text, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    def sources(ids: list[str]):
        pdf.set_font("body", "", 9)
        pdf.set_text_color(58, 91, 217)
        for i in ids:
            if i in articles:
                pdf.cell(0, 5, f"Source: {articles[i].source} · {articles[i].title[:80]}",
                         link=str(articles[i].url), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    heading(f"PLAYCARDS · {track.name.upper()} STUDY GUIDE · {day:%d %B %Y}", 9, (110, 110, 115))
    heading(content.subject, 18)
    para(content.intro)

    for number, story in enumerate(content.stories, start=1):
        heading(f"{number}. {story.headline}", 13)
        para(story.summary)
        para(f"Why it matters: {story.why_it_matters}")
        for term in story.key_terms:
            para(f"• {term.term}: {term.meaning}", 10)
        sources(story.article_ids)

    pdf.add_page()
    lesson = content.lesson
    heading("LESSON OF THE DAY", 9, (58, 91, 217))
    heading(lesson.title, 16)
    para(lesson.explanation)
    para(f"Think of it like this: {lesson.analogy}", style="B")
    pdf.image(io.BytesIO(diagram_png), w=120, x=(210 - 120) / 2)
    pdf.ln(4)
    heading("Try it (30 minutes)", 12)
    para(lesson.try_it)
    sources(lesson.article_ids)

    if content.quick_hits:
        heading("Quick hits", 13)
        for hit in content.quick_hits:
            para(f"• {hit.text}", 10)
            sources([hit.article_id])
    return bytes(pdf.output())
