"""Vergleicht lokale Modelle auf den erfundenen Test-Mails.

Aufruf:  python3 modelltest.py [qwen3:4b-instruct=chat granite4:micro-h=chat ...]
"""

import json
import math
import statistics
import sys
from pathlib import Path

from klassifizierer import Klassifizierer

HIER = Path(__file__).parent
MAILS = [json.loads(z) for z in (HIER / "testdaten" / "testmails.jsonl").read_text().splitlines() if z.strip()]
SCHWELLEN = [0.7, 0.8, 0.9, 0.95]


def teste(modell: str, backend: str) -> dict:
    k = Klassifizierer(modell, backend)
    k.klassifiziere(MAILS[0])  # Aufwärmen (Modell laden), nicht gemessen
    zeilen = []
    for m in MAILS:
        e = k.klassifiziere(m)
        zeilen.append({
            "id": m["id"], "soll": m["soll"], "ist": e.kategorie,
            "sicherheit": e.sicherheit, "frist_soll": m["frist"], "frist_p": e.frist,
            "sekunden": e.sekunden,
        })
        zeichen = "✓" if e.kategorie == m["soll"] else "✗"
        print(f"  {modell:18} #{m['id']:>2} {zeichen} soll={m['soll']:20} ist={e.kategorie:20} "
              f"p={e.sicherheit:.2f} frist={e.frist:.2f} {e.sekunden:.2f}s", flush=True)
    k.entlade()
    ressourcen = k.waechter.bericht()
    print("  Ressourcen:", ressourcen)
    return {"modell": modell, "backend": backend, "ressourcen": ressourcen, "zeilen": zeilen, **auswerten(zeilen)}


def auswerten(zeilen: list) -> dict:
    n = len(zeilen)
    richtig = sum(z["soll"] == z["ist"] for z in zeilen)
    relevant = {"persoenlich", "finanzen", "vertraege_behoerden", "termine_reisen"}
    frist_richtig = sum(((z["frist_p"] >= 0.5) and z["ist"] in relevant) == z["frist_soll"] for z in zeilen)
    schwellen = {}
    for s in SCHWELLEN:
        ueber = [z for z in zeilen if not math.isnan(z["sicherheit"]) and z["sicherheit"] >= s]
        falsch = [z for z in ueber if z["soll"] != z["ist"]]
        schwellen[s] = {
            "anteil_automatisch": len(ueber) / n,
            "fehler_automatisch": len(falsch),
            "genauigkeit_automatisch": (len(ueber) - len(falsch)) / len(ueber) if ueber else float("nan"),
        }
    return {
        "genauigkeit": richtig / n,
        "frist_genauigkeit": frist_richtig / n,
        "median_sekunden": statistics.median(z["sekunden"] for z in zeilen),
        "schwellen": schwellen,
        "fehler": [(z["id"], z["soll"], z["ist"], round(z["sicherheit"], 3)) for z in zeilen if z["soll"] != z["ist"]],
    }


def main():
    paare = sys.argv[1:] or ["qwen3:4b-instruct=chat", "granite4:micro-h=chat"]
    ergebnisse = []
    for p in paare:
        modell, backend = p.split("=")
        print(f"\n== {modell} ({backend}) ==")
        ergebnisse.append(teste(modell, backend))
    # Ergebnisse anderer Modelle behalten: die Tests brauchen den Eintrag für qwen3:4b-instruct.
    datei = HIER / "testdaten" / "modelltest_ergebnis.json"
    neu = {e["modell"] for e in ergebnisse}
    alt = [e for e in json.loads(datei.read_text()) if e["modell"] not in neu] if datei.exists() else []
    datei.write_text(json.dumps(alt + ergebnisse, indent=2, ensure_ascii=False, default=str))
    print("\n== Zusammenfassung ==")
    for e in ergebnisse:
        print(f"{e['modell']:18} Kategorie {e['genauigkeit']:.0%}  Frist {e['frist_genauigkeit']:.0%}  "
              f"Median {e['median_sekunden']:.2f}s  | {e['ressourcen']}")
        for s, w in e["schwellen"].items():
            print(f"   Schwelle {s}: {w['anteil_automatisch']:.0%} automatisch, "
                  f"{w['fehler_automatisch']} Fehler darunter")
        print("   Fehler:", e["fehler"])


if __name__ == "__main__":
    main()
