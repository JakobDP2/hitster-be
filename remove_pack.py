"""
Verwijdert een extension pack uit songs.js.

De id's van alle andere liedjes blijven EXACT hetzelfde (er wordt niets hernummerd),
zodat de QR-codes op je geprinte kaarten blijven werken.

Gebruik (zonder terminal):
    Open dit bestand in VS Code en klik op de Run-knop rechtsboven.
    Vink de pack(s) aan, bevestig, klaar.

Gebruik (met terminal, optioneel):
    python delete_pack.py --list
    python delete_pack.py --pack Wroclaw
"""

import argparse
import ast
import re
import shutil
import sys
from pathlib import Path

MAP_SCRIPT = Path(__file__).resolve().parent
SONGS_JS = MAP_SCRIPT / "songs.js"
BASIS_PACK = "Basis"   # pack voor liedjes zonder 'pack'-veld (zelfde als in de andere scripts)


# ---------- songs.js lezen ----------
# (dezelfde lezer staat ook in convert_songs.py en convert_cards.py)

JS_STRING = r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*\""""
JS_OBJECT = re.compile(r"\{(?:[^{}'\"]|" + JS_STRING + r")*\}")
JS_VELD = re.compile(r"(\w+)\s*:\s*(" + JS_STRING + r"|-?\d+(?:\.\d+)?)")


def lees_songs_js(tekst):
    """Lijst van (match, velden) voor elk liedje in 'const songs = [...]'."""
    begin, einde = tekst.find("["), tekst.rfind("];")
    songs = []
    for m in JS_OBJECT.finditer(tekst, begin, einde):
        velden = {k: ast.literal_eval(v) for k, v in JS_VELD.findall(m.group(0))}
        if "id" in velden:
            velden.setdefault("pack", BASIS_PACK)
            songs.append((m, velden))
    return songs


def packs_overzicht(songs):
    """{pack: (aantal, laagste id, hoogste id)} in volgorde van songs.js."""
    info = {}
    for _, s in songs:
        n, lo, hi = info.get(s["pack"], (0, s["id"], s["id"]))
        info[s["pack"]] = (n + 1, min(lo, s["id"]), max(hi, s["id"]))
    return info


# ---------- verwijderen ----------

def verwijder_packs(tekst, songs, packs):
    """Haalt de regels van de gekozen packs uit de tekst. Andere regels blijven ongewijzigd."""
    stukken = []
    for m, s in songs:
        if s["pack"] not in packs:
            continue
        start, eind = m.start(), m.end()
        # hele regel meenemen: inspringing ervoor, komma + regeleinde erna
        lijn_start = tekst.rfind("\n", 0, start) + 1
        if tekst[lijn_start:start].strip() == "":
            start = lijn_start
        rest = re.match(r"[ \t]*,?[ \t]*\r?\n?", tekst[eind:])
        eind += rest.end()
        stukken.append((start, eind))

    for start, eind in reversed(stukken):
        tekst = tekst[:start] + tekst[eind:]
    return tekst, len(stukken)


def uitvoeren(packs):
    packs = set(packs)
    tekst = SONGS_JS.read_text(encoding="utf-8")
    songs = lees_songs_js(tekst)
    nieuw, aantal = verwijder_packs(tekst, songs, packs)

    # Controle: alle overgebleven liedjes moeten exact dezelfde id hebben als ervoor
    voor = {s["id"]: s["uri"] for _, s in songs if s["pack"] not in packs}
    na = {s["id"]: s["uri"] for _, s in lees_songs_js(nieuw)}
    if voor != na:
        raise RuntimeError("Controle mislukt: id's zouden veranderen. Er is NIETS aangepast.")

    shutil.copy(SONGS_JS, SONGS_JS.with_suffix(".js.bak"))
    SONGS_JS.write_text(nieuw, encoding="utf-8")
    return aantal, len(na)


def beschrijving(pack, info):
    n, lo, hi = info[pack]
    return f"{pack}  ({n} liedjes, id {lo}-{hi})"


# ---------- met vensters (Run-knop in VS Code) ----------

def main_venster():
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.title("Hitster - pack verwijderen")
    root.attributes("-topmost", True)
    root.resizable(False, False)

    try:
        songs = lees_songs_js(SONGS_JS.read_text(encoding="utf-8"))
    except Exception as e:
        root.withdraw()
        messagebox.showerror("Hitster", f"Kon songs.js niet lezen:\n{e}", parent=root)
        return

    info = packs_overzicht(songs)
    keuzes = {}

    frame = tk.Frame(root, padx=20, pady=15)
    frame.pack()
    tk.Label(frame, text="Welke pack(s) wil je verwijderen?", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 8))
    for pack in info:
        v = tk.BooleanVar(value=False)   # alles start leeg
        tk.Checkbutton(frame, text=beschrijving(pack, info), variable=v,
                       font=("Segoe UI", 10)).pack(anchor="w")
        keuzes[pack] = v
    tk.Label(frame, text="De id's van de andere packs blijven hetzelfde.",
             fg="gray", font=("Segoe UI", 9)).pack(anchor="w", pady=(8, 0))

    def verwijder():
        packs = [p for p, v in keuzes.items() if v.get()]
        if not packs:
            messagebox.showwarning("Hitster", "Vink minstens één pack aan.", parent=root)
            return
        extra = ""
        if len(packs) == len(info):
            extra = "\n\nLET OP: je verwijdert ALLE packs, songs.js wordt dan leeg!"
        lijst = "\n".join("  - " + beschrijving(p, info) for p in packs)
        if not messagebox.askyesno(
            "Hitster - zeker?",
            f"Deze pack(s) verwijderen:\n\n{lijst}{extra}\n\n"
            "Er wordt een backup gemaakt (songs.js.bak).",
            icon="warning", parent=root,
        ):
            return
        try:
            aantal, over = uitvoeren(packs)
        except Exception as e:
            messagebox.showerror("Hitster", str(e), parent=root)
            return
        namen = ", ".join(packs)
        print(f"Verwijderd: {namen} ({aantal} liedjes). Er blijven {over} liedjes over.")
        messagebox.showinfo(
            "Hitster",
            f"Verwijderd: {namen} ({aantal} liedjes).\n"
            f"Er blijven {over} liedjes over, met dezelfde id's als voorheen.\n\n"
            "Vergeet niet te committen en pushen via Source Control.",
            parent=root,
        )
        root.destroy()

    knoppen = tk.Frame(frame)
    knoppen.pack(fill="x", pady=(12, 0))
    tk.Button(knoppen, text="Verwijderen", command=verwijder, width=12).pack(side="right")
    tk.Button(knoppen, text="Annuleren", command=root.destroy, width=12).pack(side="right", padx=(0, 8))

    root.mainloop()


# ---------- via terminal (optioneel) ----------

def main_terminal(argv):
    p = argparse.ArgumentParser(description="Verwijder een extension pack uit songs.js (id's blijven gelijk)")
    p.add_argument("--pack", action="append", help="Pack om te verwijderen (mag meerdere keren)")
    p.add_argument("--list", action="store_true", help="Toon alle packs")
    args = p.parse_args(argv)

    info = packs_overzicht(lees_songs_js(SONGS_JS.read_text(encoding="utf-8")))
    if args.list or not args.pack:
        print("Packs in songs.js:")
        for pack in info:
            print("  -", beschrijving(pack, info))
        return
    onbekend = [x for x in args.pack if x not in info]
    if onbekend:
        sys.exit(f"FOUT: onbekende pack(s): {', '.join(onbekend)}. Gebruik --list.")

    aantal, over = uitvoeren(args.pack)
    print(f"Verwijderd: {', '.join(args.pack)} - {aantal} liedjes. Er blijven {over} liedjes over. Backup: songs.js.bak")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main_terminal(sys.argv[1:])
    else:
        main_venster()