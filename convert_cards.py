"""
Maakt een PDF met Hitster-kaarten (voorkant QR, achterkant artiest/jaar/titel)
voor de gekozen extension pack(s), op basis van songs.js.

Gebruik (zonder terminal):
    Open dit bestand in VS Code en klik op de Run-knop rechtsboven.
    Vink de pack(s) aan die je wil afdrukken en klik op "Maak PDF".
    De PDF komt in de map "kaarten" (wordt automatisch aangemaakt).

Gebruik (met terminal, optioneel):
    python convert_cards.py --list                 (toon alle packs)
    python convert_cards.py --pack Wroclaw         (één pack)
    python convert_cards.py --pack Basis --pack Wroclaw
"""

import argparse
import ast
import io
import os
import re
import sys
from pathlib import Path

import qrcode
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader

# --- CONFIGURATIE ---
MAP_SCRIPT = Path(__file__).resolve().parent
SONGS_JS = MAP_SCRIPT / 'songs.js'
PDF_MAP = MAP_SCRIPT / 'kaarten'   # hier komen alle PDF's
BASIS_PACK = "Basis"   # pack voor liedjes zonder 'pack'-veld (zelfde als in convert_songs.py)

# --- FORMATEN ---
CARD_SIZE = 65 * mm
COLS = 3
ROWS = 4
CHUNK_SIZE = COLS * ROWS

MARGIN_X = (210 * mm - (COLS * CARD_SIZE)) / 2
MARGIN_Y = (297 * mm - (ROWS * CARD_SIZE)) / 2

# Iets minder marge aan de zijkanten voor tekst, zodat het grotere font past
MAX_TEXT_WIDTH = CARD_SIZE - 4 * mm


# ---------- songs.js lezen ----------
# (dezelfde lezer staat ook in convert_songs.py)

JS_STRING = r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*\""""
JS_OBJECT = re.compile(r"\{(?:[^{}'\"]|" + JS_STRING + r")*\}")
JS_VELD = re.compile(r"(\w+)\s*:\s*(" + JS_STRING + r"|-?\d+(?:\.\d+)?)")


def lees_songs(pad=SONGS_JS):
    """Alle liedjes uit songs.js als lijst van dicts (id, artist, title, year, uri, pack)."""
    if not pad.exists():
        raise FileNotFoundError(f"'{pad.name}' niet gevonden in {pad.parent}")
    tekst = pad.read_text(encoding="utf-8")
    begin, einde = tekst.find("["), tekst.rfind("];")
    songs = []
    for m in JS_OBJECT.finditer(tekst, begin, einde):
        s = {k: ast.literal_eval(v) for k, v in JS_VELD.findall(m.group(0))}
        if "id" in s:
            s.setdefault("pack", BASIS_PACK)
            songs.append(s)
    return songs


def packs_overzicht(songs):
    """{packnaam: aantal}, in volgorde van eerste voorkomen in songs.js."""
    tellen = {}
    for s in songs:
        tellen[s["pack"]] = tellen.get(s["pack"], 0) + 1
    return tellen


def schoon(tekst):
    """Onzichtbare tekens (zoals een zacht afbreekstreepje) weghalen voor de PDF."""
    return str(tekst).replace("\xad", "").replace("​", "").strip()


# ---------- tekenen (layout ongewijzigd) ----------

def draw_wrapped_text(c, text, x_center, y_top, font_name, font_size, line_height):
    c.setFont(font_name, font_size)
    words = text.split()
    lines = []
    current_line = []

    for word in words:
        test_line = ' '.join(current_line + [word])
        width = c.stringWidth(test_line, font_name, font_size)
        if width < MAX_TEXT_WIDTH:
            current_line.append(word)
        else:
            if current_line: lines.append(' '.join(current_line))
            current_line = [word]
    if current_line: lines.append(' '.join(current_line))

    for i, line in enumerate(lines):
        y_pos = y_top - (i * line_height)
        c.drawCentredString(x_center, y_pos, line)


def maak_pdf(songs, output_pdf):
    c = canvas.Canvas(str(output_pdf), pagesize=A4)
    width, height = A4

    for i in range(0, len(songs), CHUNK_SIZE):
        chunk = songs[i:i + CHUNK_SIZE]

        # ---------------- PAGINA 1: QR ----------------
        row_idx = 0
        col_idx = 0
        c.setStrokeColorRGB(0.8, 0.8, 0.8)
        c.setLineWidth(0.5)

        for song in chunk:
            x = MARGIN_X + (col_idx * CARD_SIZE)
            y = height - MARGIN_Y - ((row_idx + 1) * CARD_SIZE)

            c.rect(x, y, CARD_SIZE, CARD_SIZE)

            # De QR-code bevat het id uit songs.js (zo vindt het spel het liedje)
            qr = qrcode.QRCode(box_size=10, border=0)
            qr.add_data(str(song["id"]))
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            img_buffer = io.BytesIO()
            img.save(img_buffer, format='PNG')
            img_buffer.seek(0)

            qr_size = 32 * mm
            qr_x = x + (CARD_SIZE - qr_size) / 2
            qr_y = y + (CARD_SIZE - qr_size) / 2
            c.drawImage(ImageReader(img_buffer), qr_x, qr_y, width=qr_size, height=qr_size)

            col_idx += 1
            if col_idx >= COLS:
                col_idx = 0
                row_idx += 1

        c.showPage()

        # ---------------- PAGINA 2: TEKST ----------------
        row_idx = 0
        col_idx = 0

        for song in chunk:
            mirrored_col_idx = (COLS - 1) - col_idx
            x = MARGIN_X + (mirrored_col_idx * CARD_SIZE)
            y = height - MARGIN_Y - ((row_idx + 1) * CARD_SIZE)

            c.setStrokeColorRGB(0.9, 0.9, 0.9)
            c.rect(x, y, CARD_SIZE, CARD_SIZE)

            artiest = schoon(song.get("artist") or "Onbekend")
            titel = schoon(song.get("title") or "Onbekend")
            jaar = str(song.get("year") or "????")

            center_x = x + (CARD_SIZE / 2)

            # 1. ID (Rechtsboven)
            c.setFont("Helvetica", 7)
            c.setFillColorRGB(0.6, 0.6, 0.6)
            c.drawRightString(x + CARD_SIZE - 3*mm, y + CARD_SIZE - 5*mm, str(song["id"]))
            c.setFillColorRGB(0, 0, 0)

            # 2. ARTIEST (Bovenaan)
            draw_wrapped_text(c, artiest.upper(), center_x, y + CARD_SIZE - 12*mm, "Helvetica-Bold", 11, 4*mm)

            # 3. JAARTAL (Midden)
            c.setFont("Helvetica-Bold", 42)
            c.drawCentredString(center_x, y + (CARD_SIZE/2) - 3*mm, jaar)

            # 4. TITEL (Onderaan)
            draw_wrapped_text(c, titel, center_x, y + 11*mm, "Helvetica", 10.5, 4*mm)

            col_idx += 1
            if col_idx >= COLS:
                col_idx = 0
                row_idx += 1

        c.showPage()

    c.save()


def kaarten_voor(songs, packs):
    gekozen = [s for s in songs if s["pack"] in packs]
    return sorted(gekozen, key=lambda s: s["id"])


def pdf_naam(packs):
    naam = "_".join(re.sub(r"[^\w\-]+", "-", p).strip("-") for p in packs)
    PDF_MAP.mkdir(exist_ok=True)
    return PDF_MAP / f"hitster_kaarten_{naam}.pdf"


# ---------- met vensters (Run-knop in VS Code) ----------

def main_venster():
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.title("Hitster kaarten")
    root.attributes("-topmost", True)
    root.resizable(False, False)

    try:
        songs = lees_songs()
    except Exception as e:
        root.withdraw()
        messagebox.showerror("Hitster", f"Kon songs.js niet lezen:\n{e}", parent=root)
        return

    overzicht = packs_overzicht(songs)
    keuzes = {}

    frame = tk.Frame(root, padx=20, pady=15)
    frame.pack()
    tk.Label(frame, text="Welke pack(s) wil je afdrukken?", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 8))
    for pack, aantal in overzicht.items():
        v = tk.BooleanVar(value=False)
        tk.Checkbutton(frame, text=f"{pack}  ({aantal} kaarten)", variable=v, font=("Segoe UI", 10)).pack(anchor="w")
        keuzes[pack] = v

    def maak():
        packs = [p for p, v in keuzes.items() if v.get()]
        if not packs:
            messagebox.showwarning("Hitster", "Vink minstens één pack aan.", parent=root)
            return
        kaarten = kaarten_voor(songs, packs)
        output = pdf_naam(packs)
        try:
            maak_pdf(kaarten, output)
        except PermissionError:
            messagebox.showerror("Hitster", f"Kon '{output.name}' niet opslaan.\nIs de PDF nog open? Sluit hem en probeer opnieuw.", parent=root)
            return
        print(f"Klaar! {len(kaarten)} kaarten -> {output}")
        if messagebox.askyesno("Hitster", f"Klaar! Alain zou trots zijn.\n\n{len(kaarten)} kaarten opgeslagen in:\nkaarten/{output.name}\n\nPDF nu openen?", parent=root):
            try:
                os.startfile(output)  # Windows
            except AttributeError:
                import subprocess
                subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(output)])
        root.destroy()

    knoppen = tk.Frame(frame)
    knoppen.pack(fill="x", pady=(12, 0))
    tk.Button(knoppen, text="Maak PDF", command=maak, width=12).pack(side="right")
    tk.Button(knoppen, text="Annuleren", command=root.destroy, width=12).pack(side="right", padx=(0, 8))

    root.mainloop()


# ---------- via terminal (optioneel) ----------

def main_terminal(argv):
    p = argparse.ArgumentParser(description="Maak Hitster-kaarten (PDF) per extension pack uit songs.js")
    p.add_argument("--pack", action="append", help="Pack om af te drukken (mag meerdere keren)")
    p.add_argument("--list", action="store_true", help="Toon alle packs in songs.js")
    args = p.parse_args(argv)

    songs = lees_songs()
    overzicht = packs_overzicht(songs)

    if args.list or not args.pack:
        print("Packs in songs.js:")
        for pack, aantal in overzicht.items():
            print(f"  - {pack} ({aantal} kaarten)")
        if not args.pack:
            print("\nKies er een met: python convert_cards.py --pack NAAM")
        return

    onbekend = [x for x in args.pack if x not in overzicht]
    if onbekend:
        sys.exit(f"FOUT: onbekende pack(s): {', '.join(onbekend)}. Gebruik --list.")

    kaarten = kaarten_voor(songs, args.pack)
    output = pdf_naam(args.pack)
    maak_pdf(kaarten, output)
    print(f"Klaar! Alain zou trots zijn. {len(kaarten)} kaarten -> kaarten/{output.name}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main_terminal(sys.argv[1:])
    else:
        main_venster()