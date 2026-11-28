"""
Voegt liedjes uit een Spotify-export (.csv) of Excel-bestand (.xlsx) toe aan songs.js.

Gebruik (zonder terminal):
    Open dit bestand in VS Code en klik op de Run-knop rechtsboven.
    Er opent een venster om de .csv te kiezen, daarna krijg je een overzicht
    en kies je "Ja" om de liedjes toe te voegen.

Gebruik (met terminal, optioneel):
    python convert_songs.py Wroclaw.csv --pack Wroclaw
    python convert_songs.py Wroclaw.csv --dry-run     (alleen tonen, niets wegschrijven)

- Bestaande liedjes in songs.js blijven staan; nieuwe worden achteraan toegevoegd
  en de id telt verder vanaf de hoogste bestaande id.
- Liedjes die al in songs.js staan (zelfde Spotify-ID, of zelfde artiest + titel)
  worden overgeslagen.
- Elk liedje krijgt een 'pack' (extension pack). Liedjes die nog geen pack hebben
  krijgen automatisch pack "Basis".
- Voor het wegschrijven wordt een backup gemaakt: songs.js.bak
"""

import argparse
import ast
import json
import re
import shutil
import sys
from pathlib import Path

import pandas as pd

# Mogelijke kolomnamen per veld (eerste die bestaat en gevuld is, wint)
KOLOMMEN = {
    "artist": ["Artist Name(s)", "Artiest", "Artist", "Artists"],
    "title":  ["Track Name", "Titel", "Title"],
    "year":   ["Jaartal", "Year", "Release Date"],
    "link":   ["Track URI", "Spotify Link", "Link", "Spotify URI"],
}

SPOTIFY_ID = re.compile(r"^[A-Za-z0-9]{22}$")

# Naam voor liedjes die nog geen pack hebben (je oorspronkelijke set)
BASIS_PACK = "Basis"


# ---------- helpers ----------

def waarde(row, veld):
    """Geeft de eerste niet-lege waarde uit de mogelijke kolommen, of None."""
    for kolom in KOLOMMEN[veld]:
        if kolom in row.index:
            v = row[kolom]
            if pd.notna(v) and str(v).strip() != "":
                return v
    return None


def spotify_id(link):
    """Haalt het 22-tekens track-ID uit een URI, web-link of kaal ID. Anders None."""
    if link is None:
        return None
    link = str(link).strip()
    m = re.search(r"(?:spotify:track:|open\.spotify\.com/(?:intl-[a-z]+/)?track/)([A-Za-z0-9]{22})", link)
    if m:
        return m.group(1)
    return link if SPOTIFY_ID.match(link) else None


def jaartal(v):
    """Haalt een 4-cijferig jaartal uit 1983, 1983.0, '1983-05-01', een datum, ..."""
    if v is None:
        return None
    if hasattr(v, "year"):           # datum/Timestamp uit Excel
        return int(v.year)
    m = re.search(r"(1[89]\d\d|20\d\d)", str(v))
    return int(m.group(1)) if m else None


def artiest(v):
    """Spotify-export scheidt artiesten met ';' -> maak er 'A & B' van."""
    delen = [d.strip() for d in str(v).split(";") if d.strip()]
    return " & ".join(delen)


def normaliseer(tekst):
    """Voor dubbel-check: kleine letters, enkel letters/cijfers."""
    return re.sub(r"[^a-z0-9]", "", tekst.lower())


def js_string(tekst):
    return json.dumps(tekst, ensure_ascii=False)


# ---------- songs.js lezen ----------
# (dezelfde lezer staat ook in convert_cards.py)

JS_STRING = r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*\""""
JS_OBJECT = re.compile(r"\{(?:[^{}'\"]|" + JS_STRING + r")*\}")
JS_VELD = re.compile(r"(\w+)\s*:\s*(" + JS_STRING + r"|-?\d+(?:\.\d+)?)")


def lees_songs_js(tekst):
    """Geeft een lijst van (match, velden) voor elk liedje in 'const songs = [...]'."""
    begin, einde = tekst.find("["), tekst.rfind("];")
    songs = []
    for m in JS_OBJECT.finditer(tekst, begin, einde):
        velden = {k: ast.literal_eval(v) for k, v in JS_VELD.findall(m.group(0))}
        if "id" in velden:
            songs.append((m, velden))
    return songs


def lees_bestaande(pad):
    if not pad.exists():
        return "const songs = [\n];\n", []
    tekst = pad.read_text(encoding="utf-8")
    if tekst.rfind("];") == -1:
        sys.exit(f"FOUT: kon het einde van de lijst ('];') niet vinden in {pad}.")
    return tekst, lees_songs_js(tekst)


def bestaande_packs(pad):
    """{packnaam: aantal liedjes} uit songs.js."""
    tellen = {}
    if pad.exists():
        for _, s in lees_songs_js(pad.read_text(encoding="utf-8")):
            p = s.get("pack", BASIS_PACK)
            tellen[p] = tellen.get(p, 0) + 1
    return tellen


# ---------- input lezen ----------

def lees_input(pad):
    if pad.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(pad)
    return pd.read_csv(pad, encoding="utf-8-sig")


# ---------- verwerken ----------

def verwerk(input_pad, output_pad, pack):
    """Leest input + songs.js en bepaalt wat er toegevoegd wordt. Schrijft nog niets."""
    df = lees_input(input_pad)
    tekst, bestaand = lees_bestaande(output_pad)
    max_id = max((s["id"] for _, s in bestaand), default=-1)
    uris = {s.get("uri") for _, s in bestaand}
    namen = {(normaliseer(s.get("artist", "")), normaliseer(s.get("title", ""))) for _, s in bestaand}
    zonder_pack = sum(1 for _, s in bestaand if "pack" not in s)

    nieuwe_regels, nieuwe_namen, overgeslagen = [], [], []
    volgend_id = max_id + 1

    for i, row in df.iterrows():
        rij = i + 2  # rijnummer zoals in Excel/CSV (met kopregel)
        a, t = waarde(row, "artist"), waarde(row, "title")
        sid = spotify_id(waarde(row, "link"))
        jaar = jaartal(waarde(row, "year"))
        label = f"rij {rij}: {a or '?'} - {t or '?'}"

        if not sid:
            overgeslagen.append(f"{label}  (geen geldige Spotify track-link)")
            continue
        if not a or not t:
            overgeslagen.append(f"{label}  (artiest of titel ontbreekt)")
            continue
        if jaar is None:
            overgeslagen.append(f"{label}  (geen jaartal)")
            continue

        a, t = artiest(a), str(t).strip()
        sleutel = (normaliseer(a), normaliseer(t))
        if sid in uris:
            overgeslagen.append(f"{label}  (staat al in songs.js)")
            continue
        if sleutel in namen:
            overgeslagen.append(f"{label}  (zelfde artiest + titel staat al in songs.js)")
            continue

        nieuwe_regels.append(
            f"  {{ id: {volgend_id}, artist: {js_string(a)}, title: {js_string(t)}, "
            f"year: {jaar}, uri: \"{sid}\", pack: {js_string(pack)} }},"
        )
        nieuwe_namen.append(f"{volgend_id}: {a} - {t} ({jaar})")
        uris.add(sid)
        namen.add(sleutel)
        volgend_id += 1

    return {
        "tekst": tekst, "max_id": max_id, "aantal_bestaand": len(bestaand),
        "zonder_pack": zonder_pack, "pack": pack, "regels": nieuwe_regels, "namen": nieuwe_namen, "overgeslagen": overgeslagen,
    }


def schrijf(resultaat, output_pad):
    """Voegt de nieuwe regels in vlak voor de laatste '];' en maakt een backup."""
    tekst = resultaat["tekst"]

    # Eenmalig: liedjes zonder pack krijgen pack "Basis"
    def voeg_pack_toe(m):
        obj = m.group(0)
        if re.search(r"\bpack\s*:", obj) or not re.search(r"\bid\s*:", obj):
            return obj
        return re.sub(r"\s*\}$", f", pack: {js_string(BASIS_PACK)} }}", obj)

    begin, einde = tekst.find("["), tekst.rfind("];")
    tekst = tekst[:begin] + JS_OBJECT.sub(voeg_pack_toe, tekst[begin:einde]) + tekst[einde:]

    einde = tekst.rfind("];")
    voor = tekst[:einde].rstrip()
    if voor.endswith("}"):           # vorige regel had geen komma
        voor += ","
    nieuw = voor + "\n" + "\n".join(resultaat["regels"]) + "\n" + tekst[einde:]

    if output_pad.exists():
        shutil.copy(output_pad, output_pad.with_suffix(output_pad.suffix + ".bak"))
    output_pad.write_text(nieuw, encoding="utf-8")


def samenvatting(r, input_pad, max_regels=25):
    """Tekst voor het bevestigingsvenster / de terminal."""
    delen = [f"songs.js bevat nu {r['aantal_bestaand']} liedjes (hoogste id {r['max_id']}).", ""]
    if r["regels"]:
        delen.append(f"{len(r['regels'])} nieuwe liedjes uit '{input_pad.name}' -> pack \"{r['pack']}\":")
        delen += ["  " + n for n in r["namen"][:max_regels]]
        if len(r["namen"]) > max_regels:
            delen.append(f"  ... en nog {len(r['namen']) - max_regels} meer")
    else:
        delen.append(f"Geen nieuwe liedjes gevonden in '{input_pad.name}'.")
    if r["zonder_pack"] and r["regels"]:
        delen += ["", f"{r['zonder_pack']} bestaande liedjes zonder pack krijgen pack \"{BASIS_PACK}\"."]
    if r["overgeslagen"]:
        delen += ["", f"Overgeslagen ({len(r['overgeslagen'])}):"]
        delen += ["  " + s for s in r["overgeslagen"][:max_regels]]
        if len(r["overgeslagen"]) > max_regels:
            delen.append(f"  ... en nog {len(r['overgeslagen']) - max_regels} meer")
    return "\n".join(delen)


# ---------- met vensters (Run-knop in VS Code) ----------

def main_venster():
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)  # vensters bovenaan tonen

    map_script = Path(__file__).resolve().parent
    gekozen = filedialog.askopenfilename(
        parent=root,
        title="Kies de Spotify-export (.csv) om toe te voegen",
        initialdir=map_script,
        filetypes=[("Spotify-export of Excel", "*.csv *.xlsx"), ("Alle bestanden", "*.*")],
    )
    if not gekozen:
        return  # geannuleerd

    input_pad = Path(gekozen)
    output_pad = map_script / "songs.js"

    packs = bestaande_packs(output_pad)
    lijst = "\n".join(f"  - {p} ({n} liedjes)" for p, n in packs.items()) or "  (nog geen)"
    pack = simpledialog.askstring(
        "Hitster - naam van de pack",
        "Bij welke extension pack horen deze liedjes?\n\n"
        f"Bestaande packs:\n{lijst}\n\n"
        "Typ een nieuwe naam, of een bestaande om liedjes aan die pack toe te voegen:",
        initialvalue=input_pad.stem, parent=root,
    )
    if not pack or not pack.strip():
        return  # geannuleerd
    pack = pack.strip()

    try:
        r = verwerk(input_pad, output_pad, pack)
    except SystemExit as e:
        messagebox.showerror("Hitster", str(e), parent=root)
        return
    except Exception as e:
        messagebox.showerror("Hitster", f"Kon het bestand niet verwerken:\n{e}", parent=root)
        return

    tekst = samenvatting(r, input_pad)
    print(tekst)
    if not r["regels"]:
        messagebox.showinfo("Hitster", tekst, parent=root)
        return

    if messagebox.askyesno("Hitster - liedjes toevoegen?", tekst + "\n\nToevoegen aan songs.js?", parent=root):
        schrijf(r, output_pad)
        messagebox.showinfo(
            "Hitster",
            f"Klaar! {len(r['regels'])} liedjes toegevoegd aan songs.js.\n\n"
            "Vergeet niet te committen en pushen via Source Control.",
            parent=root,
        )


# ---------- via terminal (optioneel) ----------

def main_terminal(argv):
    p = argparse.ArgumentParser(description="Voeg liedjes uit een .csv/.xlsx toe aan songs.js")
    p.add_argument("input", help="Spotify-export (.csv) of Excel-bestand (.xlsx)")
    p.add_argument("--output", default="songs.js", help="songs.js om aan toe te voegen (standaard: songs.js)")
    p.add_argument("--pack", help="Naam van de extension pack (standaard: naam van het bestand)")
    p.add_argument("--dry-run", action="store_true", help="Toon wat er zou gebeuren, zonder te schrijven")
    args = p.parse_args(argv)

    input_pad, output_pad = Path(args.input), Path(args.output)
    if not input_pad.exists():
        sys.exit(f"FOUT: '{input_pad}' bestaat niet.")

    r = verwerk(input_pad, output_pad, args.pack or input_pad.stem)
    print(samenvatting(r, input_pad, max_regels=10_000))
    if r["regels"] and not args.dry_run:
        schrijf(r, output_pad)
        print(f"\nKlaar! Toegevoegd aan '{output_pad}'. Backup: {output_pad}.bak")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main_terminal(sys.argv[1:])
    else:
        main_venster()