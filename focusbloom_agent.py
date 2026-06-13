"""
╔══════════════════════════════════════════════════════════════════════════╗
║          FOCUSBLOOM ETSY AGENT  —  v2.0  (DEFINITIEVE VERSIE)              ║
║                                                                            ║
║  Volledig geautomatiseerd:                                                 ║
║    1. Genereert professionele PDF-planners (ReportLab)                     ║
║    2. Genereert product-mockup afbeeldingen (Pillow)                       ║
║    3. Maakt Etsy draft-listings aan (Etsy Open API v3)                      ║
║    4. Uploadt de mockup-afbeelding (vereist om te publiceren)              ║
║    5. Uploadt de PDF als digitale download                                 ║
║    6. Publiceert de listing live                                           ║
╚══════════════════════════════════════════════════════════════════════════╝

────────────────────────────────────────────────────────────────────────────
 BENODIGDE PYTHON-PAKKETTEN  (staan in requirements.txt):
   reportlab
   requests
   python-dotenv
   Pillow
────────────────────────────────────────────────────────────────────────────
 BENODIGDE GEHEIME SLEUTELS  (als omgevingsvariabelen / in .env):
   ETSY_API_KEY        →  je Etsy app keystring  (etsy.com/developers)
   ETSY_ACCESS_TOKEN   →  OAuth2-token met scope: listings_r listings_w shops_r
   ETSY_SHOP_ID        →  het numerieke ID van je shop
────────────────────────────────────────────────────────────────────────────
 STARTCOMMANDO'S:
   python focusbloom_agent.py --oauth      → eenmalig: OAuth-token ophalen
   python focusbloom_agent.py --pdf-only   → alleen PDFs + mockups maken (test)
   python focusbloom_agent.py              → listings als DRAFT op Etsy
   python focusbloom_agent.py --publish    → listings LIVE op Etsy
────────────────────────────────────────────────────────────────────────────

 BELANGRIJKE TECHNISCHE FEITEN (geverifieerd tegen Etsy Open API v3):
   • Basis-URL  : https://openapi.etsy.com
   • createDraftListing verwacht  application/x-www-form-urlencoded  (GEEN JSON)
   • Een draft-listing zonder afbeelding kan NIET gepubliceerd worden.
     Daarom uploadt deze agent altijd eerst een mockup-afbeelding.
   • Digitale producten:  type=download  en  is_supply=false
   • Publiceren gebeurt via updateListing (PATCH) met state=active
"""

import os
import sys
import json
import time
import logging
import secrets
import hashlib
import base64
import webbrowser
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs
from http.server import HTTPServer, BaseHTTPRequestHandler

import requests
from dotenv import load_dotenv

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas

from PIL import Image, ImageDraw, ImageFont

# ════════════════════════════════════════════════════════════════════════════
#  CONFIGURATIE & LOGGING
# ════════════════════════════════════════════════════════════════════════════

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("focusbloom_agent.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("FocusBloom")

ETSY_API_KEY      = os.getenv("ETSY_API_KEY", "").strip()
ETSY_ACCESS_TOKEN = os.getenv("ETSY_ACCESS_TOKEN", "").strip()
ETSY_SHOP_ID      = os.getenv("ETSY_SHOP_ID", "").strip()

ETSY_BASE = "https://openapi.etsy.com"

PDF_DIR    = Path("focusbloom_products")
IMG_DIR    = Path("focusbloom_mockups")
PDF_DIR.mkdir(exist_ok=True)
IMG_DIR.mkdir(exist_ok=True)

# ── Merkkleuren (RGB voor Pillow, HEX voor ReportLab) ──────────────────────
RGB_SAGE       = (124, 158, 127)
RGB_SAGE_LIGHT = (212, 227, 213)
RGB_SAND       = (242, 234, 216)
RGB_TERRA      = (194, 113, 79)
RGB_INK        = (28, 28, 30)
RGB_WHITE      = (255, 255, 255)
RGB_MUTED      = (138, 128, 104)

SAGE        = colors.HexColor("#7C9E7F")
SAGE_LIGHT  = colors.HexColor("#D4E3D5")
SAND        = colors.HexColor("#F2EAD8")
TERRA       = colors.HexColor("#C2714F")
INK         = colors.HexColor("#1C1C1E")
WHITE       = colors.white
MUTED       = colors.HexColor("#8A8068")
SAND_LINE   = colors.HexColor("#D4C4A8")


# ════════════════════════════════════════════════════════════════════════════
#  DEEL 1  —  PDF-GENERATOR
# ════════════════════════════════════════════════════════════════════════════

class FocusBloomPDF:
    """Bouwt een FocusBloom-planner als PDF, pagina voor pagina."""

    def __init__(self, filepath):
        self.W, self.H = A4
        self.c = pdf_canvas.Canvas(filepath, pagesize=A4)

    def save(self):
        self.c.save()

    # ---- bouwstenen --------------------------------------------------------

    def _bg(self):
        self.c.setFillColor(SAND)
        self.c.rect(0, 0, self.W, self.H, fill=1, stroke=0)
        self.c.setFillColor(SAGE)
        self.c.rect(0, self.H - 52 * mm, self.W, 52 * mm, fill=1, stroke=0)
        self.c.setFillColor(TERRA)
        self.c.rect(0, self.H - 54 * mm, self.W, 2 * mm, fill=1, stroke=0)

    def _header(self, title, subtitle):
        self._bg()
        self.c.setFillColor(SAGE_LIGHT)
        self.c.setFont("Helvetica", 7)
        self.c.drawString(18 * mm, self.H - 11 * mm, "FOCUSBLOOM - ADHD PLANNING STUDIO")
        self.c.setFillColor(WHITE)
        self.c.setFont("Helvetica-Bold", 21)
        self.c.drawString(18 * mm, self.H - 27 * mm, title)
        self.c.setFillColor(SAGE_LIGHT)
        self.c.setFont("Helvetica", 10)
        self.c.drawString(18 * mm, self.H - 37 * mm, subtitle)
        self.c.setFillColor(TERRA)
        self.c.circle(self.W - 16 * mm, self.H - 30 * mm, 8 * mm, fill=1, stroke=0)
        self.c.setFillColor(WHITE)
        self.c.setFont("Helvetica-Bold", 11)
        self.c.drawCentredString(self.W - 16 * mm, self.H - 32.5 * mm, "*")

    def _footer(self):
        self.c.setFillColor(SAGE)
        self.c.rect(0, 0, self.W, 10 * mm, fill=1, stroke=0)
        self.c.setFillColor(WHITE)
        self.c.setFont("Helvetica", 7)
        self.c.drawCentredString(self.W / 2, 3.5 * mm,
                                 "FocusBloom  -  focusbloom.etsy.com  -  Instant Digital Download")

    def _label(self, text, x, y, w=80 * mm):
        self.c.setFillColor(SAGE_LIGHT)
        self.c.roundRect(x, y, w, 6 * mm, 1.5 * mm, fill=1, stroke=0)
        self.c.setFillColor(SAGE)
        self.c.setFont("Helvetica-Bold", 7)
        self.c.drawString(x + 3 * mm, y + 1.8 * mm, text.upper())

    def _dotline(self, x, y, w):
        self.c.setStrokeColor(SAND_LINE)
        self.c.setLineWidth(0.5)
        self.c.setDash(1, 4)
        self.c.line(x, y, x + w, y)
        self.c.setDash()

    def _timeblock(self, x, y, label, alt):
        self.c.setFillColor(SAGE_LIGHT if not alt else colors.HexColor("#E8EFE8"))
        self.c.roundRect(x, y, 83 * mm, 9 * mm, 1.5 * mm, fill=1, stroke=0)
        self.c.setFillColor(SAGE)
        self.c.setFont("Helvetica-Bold", 8)
        self.c.drawString(x + 3 * mm, y + 2.5 * mm, label)
        self.c.setStrokeColor(SAND_LINE)
        self.c.setLineWidth(0.4)
        self.c.line(x + 22 * mm, y + 2 * mm, x + 81 * mm, y + 2 * mm)

    # ---- pagina's ----------------------------------------------------------

    def page_brain_dump(self):
        self._header("Ochtend Brain Dump", "Begin je dag met een leeg hoofd")
        y = self.H - 62 * mm
        self.c.setFillColor(MUTED)
        self.c.setFont("Helvetica-Oblique", 9)
        self.c.drawString(18 * mm, y, "Dump alles uit je hoofd. 3 minuten. Geen structuur nodig.")
        y -= 10 * mm
        for i in range(13):
            self._dotline(18 * mm, y - i * 9 * mm, self.W - 36 * mm)
        y -= 13 * 9 * mm + 8 * mm
        self._label("Energieniveau vandaag", 18 * mm, y)
        y -= 11 * mm
        for i, (lbl, col) in enumerate([
            ("Leeg", colors.HexColor("#E8D4C4")), ("Laag", colors.HexColor("#D4E3D5")),
            ("Middel", SAGE_LIGHT), ("Hoog", SAGE), ("Top!", TERRA)]):
            lx = 18 * mm + i * 34 * mm
            self.c.setFillColor(col)
            self.c.roundRect(lx, y - 2 * mm, 32 * mm, 8 * mm, 2 * mm, fill=1, stroke=0)
            self.c.setFillColor(WHITE if col in (SAGE, TERRA) else INK)
            self.c.setFont("Helvetica-Bold", 8)
            self.c.drawCentredString(lx + 16 * mm, y + 0.8 * mm, lbl)
        self._footer()
        self.c.showPage()

    def page_top3(self):
        self._header("Top 3 Prioriteiten", "Maximaal 3 - niet meer")
        y = self.H - 64 * mm
        self.c.setFillColor(MUTED)
        self.c.setFont("Helvetica-Oblique", 9)
        self.c.drawString(18 * mm, y, "Kies alleen de 3 dingen die er vandaag echt toe doen.")
        y -= 14 * mm
        for label, col in [("01   MUST DO vandaag", TERRA),
                           ("02   SHOULD DO", SAGE),
                           ("03   NICE TO DO", MUTED)]:
            self.c.setFillColor(col)
            self.c.roundRect(18 * mm, y - 4 * mm, self.W - 36 * mm, 42 * mm, 3 * mm, fill=1, stroke=0)
            self.c.setFillColor(WHITE)
            self.c.setFont("Helvetica-Bold", 9)
            self.c.drawString(22 * mm, y + 32 * mm, label)
            for j in range(3):
                self.c.setFillColor(WHITE)
                self.c.setFillAlpha(0.22)
                self.c.roundRect(22 * mm, y + 5 * mm + j * 9 * mm, self.W - 44 * mm, 7 * mm, 1 * mm, fill=1, stroke=0)
                self.c.setFillAlpha(1)
            self.c.setFillColor(WHITE)
            self.c.setFont("Helvetica-Bold", 8)
            self.c.drawString(22 * mm, y - 3 * mm, "[  ]  Klaar!")
            y -= 50 * mm
        self._footer()
        self.c.showPage()

    def page_timeblocks(self):
        self._header("Tijdblokken", "Verdeel je dag in blokken van 30 minuten")
        y = self.H - 64 * mm
        self.c.setFillColor(MUTED)
        self.c.setFont("Helvetica-Oblique", 8)
        self.c.drawString(18 * mm, y, "Kleur in:  Focus / Admin / Pauze / Urgent")
        y -= 10 * mm
        tl = ["07:00","07:30","08:00","08:30","09:00","09:30","10:00","10:30","11:00","11:30","12:00","12:30"]
        tr = ["13:00","13:30","14:00","14:30","15:00","15:30","16:00","16:30","17:00","17:30","18:00","18:30"]
        for i, (a, b) in enumerate(zip(tl, tr)):
            self._timeblock(18 * mm, y - i * 9.5 * mm, a, i % 2 == 1)
            self._timeblock(self.W / 2 + 2 * mm, y - i * 9.5 * mm, b, i % 2 == 1)
        self._footer()
        self.c.showPage()

    def page_habit_tracker(self):
        self._header("Gewoonten Tracker", "Bouw een gewoonte tegelijk op")
        y = self.H - 64 * mm
        habits = ["Water drinken (8 glazen)", "Bewegen / wandelen", "Medicatie nemen",
                  "Schermvrije avondtijd", "Op tijd naar bed", "Even rustig ademhalen",
                  "Lezen / hobby", "Eigen gewoonte: __________"]
        days = ["Ma", "Di", "Wo", "Do", "Vr", "Za", "Zo"]
        self.c.setFillColor(SAGE)
        self.c.roundRect(18 * mm, y + 2 * mm, self.W - 36 * mm, 8 * mm, 2 * mm, fill=1, stroke=0)
        self.c.setFillColor(WHITE)
        self.c.setFont("Helvetica-Bold", 8)
        self.c.drawString(22 * mm, y + 4 * mm, "GEWOONTE")
        for di, d in enumerate(days):
            self.c.drawCentredString(110 * mm + di * 11 * mm, y + 4 * mm, d)
        y -= 4 * mm
        for i, h in enumerate(habits):
            hy = y - i * 11 * mm
            self.c.setFillColor(SAGE_LIGHT if i % 2 == 0 else colors.HexColor("#E8EFE8"))
            self.c.roundRect(18 * mm, hy - 2 * mm, self.W - 36 * mm, 10 * mm, 1.5 * mm, fill=1, stroke=0)
            self.c.setFillColor(INK)
            self.c.setFont("Helvetica", 8)
            self.c.drawString(22 * mm, hy + 1.5 * mm, h)
            for di in range(7):
                self.c.setStrokeColor(SAGE)
                self.c.setLineWidth(1)
                self.c.roundRect(106 * mm + di * 11 * mm, hy - 1 * mm, 8 * mm, 8 * mm, 1 * mm, fill=0, stroke=1)
        self._footer()
        self.c.showPage()

    def page_mood_tracker(self):
        self._header("Mood & Energie Tracker", "Volg je patronen over een maand")
        y = self.H - 64 * mm
        self.c.setFillColor(MUTED)
        self.c.setFont("Helvetica-Oblique", 9)
        self.c.drawString(18 * mm, y, "Kleur elke dag in met je stemmings- en energieniveau.")
        y -= 12 * mm
        self._label("Legenda", 18 * mm, y)
        y -= 11 * mm
        for mi, (label, col) in enumerate([
            ("Uitgeput", colors.HexColor("#E0D4C4")), ("Angstig", colors.HexColor("#D4C4E0")),
            ("Neutraal", colors.HexColor("#E0E0D4")), ("Goed", SAGE_LIGHT),
            ("Top", SAGE), ("Hyperfocus", TERRA)]):
            mx = 18 * mm + (mi % 3) * 62 * mm
            my = y - (mi // 3) * 10 * mm
            self.c.setFillColor(col)
            self.c.roundRect(mx, my - 2 * mm, 10 * mm, 8 * mm, 1.5 * mm, fill=1, stroke=0)
            self.c.setFillColor(INK)
            self.c.setFont("Helvetica", 8)
            self.c.drawString(mx + 12 * mm, my + 0.8 * mm, label)
        y -= 28 * mm
        self._label("Maandoverzicht - dag voor dag", 18 * mm, y)
        y -= 10 * mm
        day = 1
        for week in range(5):
            for wd in range(7):
                gx = 18 * mm + wd * 24 * mm
                gy = y - week * 24 * mm
                self.c.setFillColor(SAGE_LIGHT)
                self.c.roundRect(gx, gy - 2 * mm, 22 * mm, 22 * mm, 2 * mm, fill=1, stroke=0)
                if day <= 31:
                    self.c.setFillColor(MUTED)
                    self.c.setFont("Helvetica", 7)
                    self.c.drawString(gx + 2 * mm, gy + 14 * mm, str(day))
                    day += 1
        self._footer()
        self.c.showPage()

    def page_weekly(self):
        self._header("Wekelijks Overzicht", "Plan en reset je week")
        y = self.H - 62 * mm
        days = ["Maandag", "Dinsdag", "Woensdag", "Donderdag", "Vrijdag", "Zaterdag", "Zondag"]
        col_w = (self.W - 40 * mm) / 2
        positions = [
            (18 * mm, 0), (self.W / 2 + 2 * mm, 0),
            (18 * mm, 1), (self.W / 2 + 2 * mm, 1),
            (18 * mm, 2), (self.W / 2 + 2 * mm, 2),
            (18 * mm, 3),
        ]
        for i, (day, (dx, row)) in enumerate(zip(days, positions)):
            dy = y - row * 30 * mm
            w = col_w if i < 6 else self.W - 36 * mm
            self.c.setFillColor(SAGE if i < 5 else TERRA)
            self.c.roundRect(dx, dy, w, 8 * mm, 2 * mm, fill=1, stroke=0)
            self.c.setFillColor(WHITE)
            self.c.setFont("Helvetica-Bold", 9)
            self.c.drawString(dx + 3 * mm, dy + 2.3 * mm, day.upper())
            for j in range(2):
                self._dotline(dx, dy - 4 * mm - j * 8 * mm, w)
        self._footer()
        self.c.showPage()

    def page_evening(self):
        self._header("Avond Reflectie", "Kort. Eerlijk. Klaar.")
        y = self.H - 64 * mm
        for qi, (q, hint) in enumerate([
            ("Wat heb ik vandaag bereikt?", "Ook kleine dingen tellen!"),
            ("Wat ging er moeilijk vandaag?", "Geen oordeel. Gewoon observeren."),
            ("Wat neem ik mee naar morgen?", "Maximaal 1 ding. Niet meer.")]):
            self._label("Vraag " + str(qi + 1), 18 * mm, y)
            y -= 8 * mm
            self.c.setFillColor(INK)
            self.c.setFont("Helvetica-Bold", 10)
            self.c.drawString(18 * mm, y, q)
            y -= 4 * mm
            self.c.setFillColor(MUTED)
            self.c.setFont("Helvetica-Oblique", 8)
            self.c.drawString(18 * mm, y, hint)
            y -= 6 * mm
            for _ in range(4):
                self._dotline(18 * mm, y, self.W - 36 * mm)
                y -= 8 * mm
            y -= 6 * mm
        self.c.setFillColor(TERRA)
        self.c.roundRect(18 * mm, y - 26 * mm, self.W - 36 * mm, 26 * mm, 3 * mm, fill=1, stroke=0)
        self.c.setFillColor(WHITE)
        self.c.setFont("Helvetica-Bold", 12)
        self.c.drawCentredString(self.W / 2, y - 9 * mm, "Vandaag was goed genoeg")
        self.c.setFont("Helvetica", 9)
        self.c.drawCentredString(self.W / 2, y - 17 * mm, "1 ding waar ik trots op ben:")
        self.c.setFillColor(WHITE)
        self.c.setFillAlpha(0.2)
        self.c.roundRect(28 * mm, y - 25 * mm, self.W - 56 * mm, 7 * mm, 2 * mm, fill=1, stroke=0)
        self.c.setFillAlpha(1)
        self._footer()
        self.c.showPage()


# Koppeling pagina-naam -> methode
PAGE_BUILDERS = {
    "brain_dump":  lambda fb: fb.page_brain_dump(),
    "top3":        lambda fb: fb.page_top3(),
    "timeblocks":  lambda fb: fb.page_timeblocks(),
    "habit":       lambda fb: fb.page_habit_tracker(),
    "mood":        lambda fb: fb.page_mood_tracker(),
    "weekly":      lambda fb: fb.page_weekly(),
    "evening":     lambda fb: fb.page_evening(),
}


def build_pdf(product):
    path = PDF_DIR / product["filename"]
    fb = FocusBloomPDF(str(path))
    for page in product["pages"]:
        builder = PAGE_BUILDERS.get(page)
        if builder:
            builder(fb)
        else:
            log.warning("    Onbekend paginatype overgeslagen: " + str(page))
    fb.save()
    log.info("  PDF  gemaakt:  %s  (%.0f KB)" % (path.name, path.stat().st_size / 1024))
    return path


# ════════════════════════════════════════════════════════════════════════════
#  DEEL 2  —  MOCKUP-AFBEELDING GENERATOR
# ════════════════════════════════════════════════════════════════════════════

def _font(size, bold=False):
    candidates = [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
         else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold
         else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for c in candidates:
        if os.path.exists(c):
            try:
                return ImageFont.truetype(c, size)
            except Exception:
                continue
    return ImageFont.load_default()


def build_mockup(product):
    """Genereert een 2000x2000 productafbeelding voor de Etsy-listing."""
    W = H = 2000
    img = Image.new("RGB", (W, H), RGB_SAND)
    d = ImageDraw.Draw(img)

    # Sage kopbalk + terra accent
    d.rectangle([0, 0, W, 380], fill=RGB_SAGE)
    d.rectangle([0, 380, W, 400], fill=RGB_TERRA)
    d.text((140, 120), "FOCUSBLOOM  -  ADHD PLANNING STUDIO", font=_font(48), fill=RGB_SAGE_LIGHT)
    d.text((140, 200), product["mockup_title"], font=_font(118, bold=True), fill=RGB_WHITE)

    # Vel papier met schaduw
    px, py, pw, ph = 400, 600, 1200, 1250
    d.rounded_rectangle([px + 24, py + 24, px + pw + 24, py + ph + 24], radius=12, fill=(170, 160, 140))
    d.rectangle([px, py, px + pw, py + ph], fill=RGB_WHITE)

    # Mini-header op papier
    d.rectangle([px, py, px + pw, py + 170], fill=RGB_SAGE)
    d.text((px + 56, py + 56), product["mockup_page_title"], font=_font(64, bold=True), fill=RGB_WHITE)

    # Schrijflijntjes
    for i in range(8):
        ly = py + 260 + i * 68
        d.line([px + 56, ly, px + pw - 56, ly], fill=RGB_SAGE_LIGHT, width=4)

    # Drie prioriteitsblokken
    by = py + 880
    for i, col in enumerate([RGB_TERRA, RGB_SAGE, RGB_MUTED]):
        bx = px + 56 + i * 372
        d.rounded_rectangle([bx, by, bx + 336, by + 260], radius=20, fill=col)

    # Voettekst
    d.text((140, 1885), "Instant Download  -  Printable PDF  -  A4 + US Letter",
           font=_font(52), fill=RGB_MUTED)

    out = IMG_DIR / product["mockup_filename"]
    img.save(str(out), "JPEG", quality=88)
    log.info("  Mock gemaakt:  %s  (%.0f KB)" % (out.name, out.stat().st_size / 1024))
    return out


# ════════════════════════════════════════════════════════════════════════════
#  DEEL 3  —  ETSY OPEN API v3 CLIENT
# ════════════════════════════════════════════════════════════════════════════

class EtsyClient:
    """Minimale, correcte client voor de Etsy Open API v3."""

    def __init__(self, api_key, token, shop_id):
        self.api_key = api_key
        self.token = token
        self.shop_id = shop_id

    def _auth_headers(self):
        return {
            "x-api-key": self.api_key,
            "Authorization": "Bearer " + self.token,
        }

    def _check(self, resp, action):
        if not resp.ok:
            log.error("  Etsy-fout bij %s: HTTP %s" % (action, resp.status_code))
            log.error("  Antwoord: " + resp.text[:400])
            resp.raise_for_status()
        return resp.json() if resp.text else {}

    def ping(self):
        """Test of de API-sleutel werkt (geen token nodig)."""
        r = requests.get(
            ETSY_BASE + "/v3/application/openapi-ping",
            headers={"x-api-key": self.api_key}, timeout=15)
        return r.ok

    def get_shop(self):
        r = requests.get(
            ETSY_BASE + "/v3/application/shops/" + self.shop_id,
            headers=self._auth_headers(), timeout=20)
        return self._check(r, "shop ophalen")

    def create_draft_listing(self, p):
        """
        Maakt een draft-listing aan.
        BELANGRIJK: Etsy v3 verwacht form-encoded data, GEEN JSON.
        'tags' wordt als komma-gescheiden string verzonden.
        """
        data = {
            "quantity":    999,
            "title":       p["etsy_title"][:140],
            "description": p["description"],
            "price":       p["price"],
            "who_made":    "i_did",
            "when_made":   "made_to_order",
            "taxonomy_id": p["taxonomy_id"],
            "type":        "download",
            "is_supply":   "false",
            "tags":        ",".join(p["tags"][:13]),
        }
        headers = self._auth_headers()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        r = requests.post(
            ETSY_BASE + "/v3/application/shops/" + self.shop_id + "/listings",
            headers=headers, data=data, timeout=30)
        result = self._check(r, "listing aanmaken")
        log.info("  Listing aangemaakt:  ID %s" % result.get("listing_id"))
        return result

    def upload_image(self, listing_id, image_path, rank=1):
        """Uploadt een productafbeelding (vereist om te kunnen publiceren)."""
        with open(image_path, "rb") as f:
            files = {"image": (image_path.name, f, "image/jpeg")}
            data = {"rank": rank}
            r = requests.post(
                ETSY_BASE + "/v3/application/shops/" + self.shop_id +
                "/listings/" + str(listing_id) + "/images",
                headers=self._auth_headers(), files=files, data=data, timeout=60)
        result = self._check(r, "afbeelding uploaden")
        log.info("  Afbeelding geupload aan listing %s" % listing_id)
        return result

    def upload_file(self, listing_id, pdf_path, rank=1):
        """Uploadt de PDF als digitale download."""
        with open(pdf_path, "rb") as f:
            files = {"file": (pdf_path.name, f, "application/pdf")}
            data = {"name": pdf_path.name, "rank": rank}
            r = requests.post(
                ETSY_BASE + "/v3/application/shops/" + self.shop_id +
                "/listings/" + str(listing_id) + "/files",
                headers=self._auth_headers(), files=files, data=data, timeout=120)
        result = self._check(r, "PDF uploaden")
        log.info("  PDF geupload aan listing %s" % listing_id)
        return result

    def publish_listing(self, listing_id):
        """Zet de listing live via updateListing (state=active)."""
        data = {"state": "active"}
        headers = self._auth_headers()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        r = requests.patch(
            ETSY_BASE + "/v3/application/shops/" + self.shop_id +
            "/listings/" + str(listing_id),
            headers=headers, data=data, timeout=30)
        result = self._check(r, "listing publiceren")
        log.info("  Listing %s staat nu LIVE" % listing_id)
        return result


# ════════════════════════════════════════════════════════════════════════════
#  DEEL 4  —  PRODUCTEN
# ════════════════════════════════════════════════════════════════════════════
#  taxonomy_id 2078 = "Paper & Party Supplies > Paper > Stationery > Planners"
#  Dit is de juiste categorie voor digitale planners op Etsy.

PRODUCTS = [
    {
        "id": "p01",
        "filename": "01_ADHD_Daily_Focus_Planner.pdf",
        "mockup_filename": "01_mockup.jpg",
        "mockup_title": "ADHD Daily Planner",
        "mockup_page_title": "Ochtend Brain Dump",
        "pages": ["brain_dump", "top3", "timeblocks", "evening"],
        "price": 9.99,
        "taxonomy_id": 2078,
        "etsy_title": "ADHD Daily Planner Printable PDF | Dopamine Friendly Daily Schedule | Focus Planner for ADHD Adults | Instant Download",
        "tags": ["ADHD planner printable", "ADHD daily planner", "dopamine planner",
                 "ADHD adult planner", "focus planner pdf", "neurodivergent planner",
                 "ADHD productivity", "daily schedule", "printable planner",
                 "time blocking ADHD", "digital planner ADHD", "brain dump page",
                 "instant download"],
        "description": (
            "Struggling to make traditional planners stick? This ADHD Daily Focus Planner "
            "was designed specifically for how ADHD brains actually work.\n\n"
            "WHAT'S INSIDE:\n"
            "- Morning brain dump page (3 minutes to clear your head)\n"
            "- Top 3 priorities only - no overwhelm from long lists\n"
            "- Time blocks with visual colour coding (30-min intervals)\n"
            "- Energy tracker - schedule tasks when your brain is ready\n"
            "- Evening reflection with a built-in celebration section\n\n"
            "WHAT YOU GET:\n"
            "- 4-page daily planner PDF (A4 format)\n"
            "- Instant download - available immediately after purchase\n"
            "- Print as many copies as you like, forever\n\n"
            "Print at home on standard paper. Black & white works perfectly.\n\n"
            "Perfect for ADHD adults, late-diagnosed women, neurodivergent students, "
            "and anyone who has given up on 'normal' planners.\n\n"
            "This is a digital download. No physical item will be shipped."
        ),
    },
    {
        "id": "p02",
        "filename": "02_ADHD_Weekly_Planner.pdf",
        "mockup_filename": "02_mockup.jpg",
        "mockup_title": "ADHD Weekly Planner",
        "mockup_page_title": "Wekelijks Overzicht",
        "pages": ["weekly", "top3", "habit", "evening"],
        "price": 11.99,
        "taxonomy_id": 2078,
        "etsy_title": "ADHD Weekly Planner Printable | Neurodivergent Weekly Reset | ADHD Productivity Tool | Weekly Overview PDF | Instant Download",
        "tags": ["ADHD weekly planner", "weekly reset planner", "neurodivergent planner",
                 "ADHD productivity", "weekly overview", "habit tracker ADHD",
                 "ADHD women planner", "focus week planner", "weekly planner printable",
                 "ADHD tools adults", "undated weekly planner", "instant download",
                 "neurodivergent tools"],
        "description": (
            "Reset your week without the overwhelm. This weekly ADHD planner gives you "
            "a clear, visual overview of your entire week.\n\n"
            "WHAT'S INSIDE:\n"
            "- 7-day weekly overview with spacious writing areas\n"
            "- Top priorities for the week\n"
            "- Habit tracker (8 habits x 7 days)\n"
            "- End-of-week reflection\n\n"
            "WHAT YOU GET:\n"
            "- 4-page weekly planner PDF (A4)\n"
            "- Instant download after purchase\n\n"
            "Perfect for ADHD adults who need to see their whole week at a glance.\n\n"
            "This is a digital download. No physical item will be shipped."
        ),
    },
    {
        "id": "p03",
        "filename": "03_ADHD_Habit_Tracker.pdf",
        "mockup_filename": "03_mockup.jpg",
        "mockup_title": "ADHD Habit Tracker",
        "mockup_page_title": "Gewoonten Tracker",
        "pages": ["habit", "mood"],
        "price": 6.99,
        "taxonomy_id": 2078,
        "etsy_title": "ADHD Habit Tracker Printable | Monthly Habit Log for ADHD Adults | Dopamine Reward Tracker | Neurodivergent Planner | PDF Download",
        "tags": ["ADHD habit tracker", "monthly habit tracker", "dopamine tracker",
                 "ADHD printable", "habit log printable", "neurodivergent planner",
                 "ADHD adult tools", "routine tracker ADHD", "habit calendar",
                 "ADHD women tracker", "behavior tracker", "self improvement ADHD",
                 "instant download"],
        "description": (
            "Build habits that actually stick - with a tracker designed for ADHD brains.\n\n"
            "WHAT'S INSIDE:\n"
            "- Monthly habit tracker grid (8 habits x 7 days)\n"
            "- Mood and energy tracker for the full month\n"
            "- Dopamine-friendly design with satisfying checkboxes\n\n"
            "WHAT YOU GET:\n"
            "- 2-page tracker PDF (A4)\n"
            "- Instant download - print as many times as you need\n\n"
            "This is a digital download. No physical item will be shipped."
        ),
    },
    {
        "id": "p04",
        "filename": "04_ADHD_Brain_Dump_Journal.pdf",
        "mockup_filename": "04_mockup.jpg",
        "mockup_title": "ADHD Brain Dump",
        "mockup_page_title": "Brain Dump Journal",
        "pages": ["brain_dump", "brain_dump", "top3", "timeblocks", "evening"],
        "price": 7.99,
        "taxonomy_id": 2078,
        "etsy_title": "ADHD Brain Dump Journal Printable | Thought Organizer for ADHD | Neurodivergent Mental Clarity Tool | 5 Page PDF | Instant Download",
        "tags": ["brain dump printable", "ADHD journal pages", "thought organizer",
                 "ADHD printable pdf", "mental clarity tool", "neurodivergent journal",
                 "brain dump template", "ADHD anxiety relief", "printable journal",
                 "ADHD women journal", "thought dump pages", "emotional regulation",
                 "instant download"],
        "description": (
            "Get the chaos out of your head and onto paper - without rules, "
            "without judgment.\n\n"
            "5 pages designed for ADHD brains:\n"
            "- 2x brain dump pages (free-form space)\n"
            "- Top 3 priorities\n"
            "- Time blocks\n"
            "- Evening reflection\n\n"
            "WHAT YOU GET:\n"
            "- 5-page PDF (A4)\n"
            "- Instant download - print and repeat, no subscription\n\n"
            "This is a digital download. No physical item will be shipped."
        ),
    },
]


# ════════════════════════════════════════════════════════════════════════════
#  DEEL 5  —  OAUTH2 (PKCE) TOKEN OPHALEN
# ════════════════════════════════════════════════════════════════════════════

def run_oauth_flow(api_key):
    """
    Voert de Etsy OAuth2 PKCE-flow uit en geeft het access token terug.
    Opent automatisch de browser voor toestemming.
    """
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    redirect_uri = "http://localhost:3003/callback"
    scopes = "listings_r listings_w shops_r"

    auth_url = "https://www.etsy.com/oauth/connect?" + urlencode({
        "response_type": "code",
        "client_id": api_key,
        "redirect_uri": redirect_uri,
        "scope": scopes,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })

    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            received["code"] = q.get("code", [None])[0]
            received["state"] = q.get("state", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                ("<html><body style='font-family:sans-serif;text-align:center;padding-top:80px'>"
                 "<h2>Autorisatie geslaagd</h2>"
                 "<p>Je kunt dit venster sluiten en terugkeren naar de terminal.</p>"
                 "</body></html>").encode("utf-8"))

        def log_message(self, *_):
            pass

    log.info("Je browser wordt geopend voor toestemming op Etsy...")
    webbrowser.open(auth_url)

    server = HTTPServer(("localhost", 3003), Handler)
    server.handle_request()

    if not received.get("code"):
        raise RuntimeError("Geen autorisatiecode ontvangen van Etsy.")
    if received.get("state") != state:
        raise RuntimeError("State-mismatch - mogelijk onveilig. Probeer opnieuw.")

    token_resp = requests.post(
        "https://api.etsy.com/v3/public/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": api_key,
            "redirect_uri": redirect_uri,
            "code": received["code"],
            "code_verifier": verifier,
        }, timeout=20)
    token_resp.raise_for_status()
    access_token = token_resp.json()["access_token"]
    log.info("Access token succesvol ontvangen.")
    return access_token


# ════════════════════════════════════════════════════════════════════════════
#  DEEL 6  —  HOOFDPROGRAMMA
# ════════════════════════════════════════════════════════════════════════════

def generate_all_assets():
    """Genereert alle PDFs en mockups. Geeft een dict {product_id: (pdf, img)}."""
    log.info("STAP 1 - Producten en mockups genereren\n")
    assets = {}
    for p in PRODUCTS:
        try:
            pdf = build_pdf(p)
            img = build_mockup(p)
            assets[p["id"]] = (pdf, img)
        except Exception as e:
            log.error("  Fout bij genereren van %s: %s" % (p["id"], e))
    log.info("\n%d/%d producten gegenereerd (PDF in '%s', mockups in '%s')\n"
             % (len(assets), len(PRODUCTS), PDF_DIR, IMG_DIR))
    return assets


def check_etsy_config():
    log.info("Etsy-configuratie controleren...")
    ok = True
    for name, val in [("ETSY_API_KEY", ETSY_API_KEY),
                      ("ETSY_ACCESS_TOKEN", ETSY_ACCESS_TOKEN),
                      ("ETSY_SHOP_ID", ETSY_SHOP_ID)]:
        log.info("  %s: %s" % (name, "aanwezig" if val else "ONTBREEKT"))
        if not val:
            ok = False
    return ok


def run(publish=False):
    log.info("=" * 60)
    log.info("  FocusBloom Etsy Agent v2.0")
    log.info("=" * 60 + "\n")

    # 1. Altijd eerst de bestanden maken
    assets = generate_all_assets()

    # 2. Als Etsy niet is geconfigureerd: stoppen na bestand-generatie
    if not check_etsy_config():
        log.warning("\nEtsy is nog niet (volledig) geconfigureerd.")
        log.warning("De PDFs en mockups zijn wel gemaakt - upload ze eventueel handmatig.")
        log.warning("PDFs:    " + str(PDF_DIR.resolve()))
        log.warning("Mockups: " + str(IMG_DIR.resolve()) + "\n")
        return

    # 3. Verbinding testen
    log.info("\nSTAP 2 - Verbinding met Etsy testen\n")
    etsy = EtsyClient(ETSY_API_KEY, ETSY_ACCESS_TOKEN, ETSY_SHOP_ID)

    if not etsy.ping():
        log.error("  De API-sleutel werkt niet (ping mislukt). Controleer ETSY_API_KEY.")
        return
    log.info("  API-sleutel werkt (ping geslaagd)")

    try:
        shop = etsy.get_shop()
        log.info("  Verbonden met shop: %s\n" % shop.get("shop_name", ETSY_SHOP_ID))
    except Exception as e:
        log.error("  Kan shop niet ophalen - controleer token en shop-ID: %s" % e)
        return

    # 4. Listings aanmaken
    log.info("STAP 3 - Listings aanmaken op Etsy\n")
    results = []
    for p in PRODUCTS:
        if p["id"] not in assets:
            log.warning("  %s overgeslagen (geen bestanden)." % p["id"])
            continue

        pdf_path, img_path = assets[p["id"]]
        log.info("  -> %s..." % p["etsy_title"][:55])

        try:
            listing = etsy.create_draft_listing(p)
            lid = listing["listing_id"]
            time.sleep(1.0)

            # Afbeelding eerst - anders kan de listing niet live
            etsy.upload_image(lid, img_path)
            time.sleep(1.0)

            # PDF als digitale download
            etsy.upload_file(lid, pdf_path)
            time.sleep(1.0)

            if publish:
                etsy.publish_listing(lid)
                time.sleep(1.0)

            results.append({
                "product": p["etsy_title"][:50],
                "listing_id": lid,
                "state": "active" if publish else "draft",
                "url": "https://www.etsy.com/listing/" + str(lid),
            })
            log.info("")
        except Exception as e:
            log.error("  Fout bij %s: %s\n" % (p["id"], e))

    # 5. Samenvatting
    log.info("=" * 60)
    log.info("  Klaar - %d/%d listings verwerkt" % (len(results), len(PRODUCTS)))
    log.info("=" * 60 + "\n")
    for r in results:
        marker = "[LIVE] " if r["state"] == "active" else "[DRAFT]"
        log.info("  %s %s" % (marker, r["product"]))
        log.info("          " + r["url"])

    with open("etsy_listings.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    log.info("\nResultaten opgeslagen in: etsy_listings.json")

    if not publish and results:
        log.info("\nDe listings staan als DRAFT klaar. Controleer ze in je Etsy Shop Manager.")
        log.info("Tevreden? Start dan opnieuw met:  python focusbloom_agent.py --publish")


# ════════════════════════════════════════════════════════════════════════════
#  INGANG
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    args = sys.argv[1:]

    if "--oauth" in args:
        if not ETSY_API_KEY:
            print("Zet eerst ETSY_API_KEY in je .env bestand.")
            sys.exit(1)
        token = run_oauth_flow(ETSY_API_KEY)
        print("\n" + "=" * 60)
        print("Kopieer onderstaande regel naar je .env bestand:")
        print("\nETSY_ACCESS_TOKEN=" + token + "\n")
        print("=" * 60)
        sys.exit(0)

    if "--pdf-only" in args:
        generate_all_assets()
        log.info("Klaar - alleen bestanden gegenereerd (niets naar Etsy gestuurd).")
        sys.exit(0)

    run(publish="--publish" in args)
