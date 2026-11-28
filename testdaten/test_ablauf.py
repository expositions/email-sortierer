"""Ganzer Ablauf im Demo-Postfach, ohne geladenes Modell.

Statt der KI liefert eine Attrappe die gespeicherten Antworten von qwen3:4b-instruct
aus modelltest_ergebnis.json. So lässt sich der Sortierer testen, ohne den Rechner
zu belasten.

Aufruf: python3 -m unittest testdaten/test_ablauf.py
"""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HIER = Path(__file__).resolve().parent
WURZEL = HIER.parent
sys.path.insert(0, str(WURZEL))
import klassifizierer  # noqa: E402
import sortierer  # noqa: E402

MAILS = {m["id"]: m for m in map(json.loads, (HIER / "testmails.jsonl").read_text().splitlines()) if m}
QWEN = next(e for e in json.loads((HIER / "modelltest_ergebnis.json").read_text())
            if e["modell"] == "qwen3:4b-instruct")
NACH_BETREFF = {MAILS[z["id"]]["betreff"]: z for z in QWEN["zeilen"]}


class Attrappe:
    def __init__(self, *a, **k):
        pass

    def klassifiziere(self, mail):
        z = NACH_BETREFF[mail["betreff"]]
        return klassifizierer.Ergebnis(z["ist"], z["sicherheit"], z["frist_p"], 0.0)

    def entlade(self):
        pass


class TestAblauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.demo = Path(self.tmp.name) / "demo"
        subprocess.run([sys.executable, str(HIER / "erzeuge_demo.py"), str(self.demo)], check=True,
                       capture_output=True)

    def tearDown(self):
        self.tmp.cleanup()

    def sortierer(self, *befehl, eingabe=""):
        argv = ["sortierer.py", "--konfig", str(WURZEL / "konfig.beispiel.json"), "--demo", str(self.demo), *befehl]
        aus = io.StringIO()
        with mock.patch.object(sortierer, "Klassifizierer", Attrappe), mock.patch.object(sys, "argv", argv), \
                mock.patch("builtins.input", side_effect=eingabe.splitlines() + [""] * 10), redirect_stdout(aus):
            sortierer.main()
        return aus.getvalue()

    def ordner(self, name):
        return sorted(int(p.stem) for p in (self.demo / name).glob("*.eml"))

    def test_lauf_abnahme_und_regel(self):
        aus = self.sortierer("lauf", "--trocken")
        self.assertIn("Trockenlauf", aus)
        self.assertEqual(len(self.ordner("posteingang")), 48)           # Trockenlauf ändert nichts

        aus = self.sortierer("lauf")
        self.assertNotIn("Stadtwerke", aus)                             # Ausgabe nur Zählwerte
        self.assertEqual(self.ordner("Sortiert/Newsletter"), [31, 32, 33, 34, 35, 36])
        self.assertEqual(self.ordner("Sortiert/Werbung"), [37, 38, 39, 40, 41, 42])
        self.assertEqual(self.ordner("Sortiert/Benachrichtigungen"), [25, 26, 27, 29, 30, 47])
        self.assertEqual(len(self.ordner("posteingang")), 30)          # 6 persönlich + 24 zur Abnahme
        faehnchen = json.loads((self.demo / "faehnchen.json").read_text())
        self.assertEqual(len(faehnchen), 13)

        # Abnahme: Nr. 1 (Stadtwerke-Rechnung) bleibt im Posteingang, Rest übernehmen
        self.sortierer("pruefen", eingabe="1 b\n")
        self.assertEqual(self.ordner("posteingang"), [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(self.ordner("Sortiert/Finanzen"), [8, 9, 10, 11, 12])
        self.assertEqual(self.ordner("Sortiert/Verdacht"), [43, 44, 45, 46, 48])

        # Regel lernen: Korrektur Nr. 7 → finanzen wird zur Domain-Regel
        sortierer.Daten(self.demo / "sortierer.db").db.execute(
            "INSERT INTO regeln VALUES ('@stadtwerke-nordheim.de','finanzen',0)").connection.commit()
        neue = self.demo / "posteingang" / "100.eml"
        neue.write_bytes((self.demo / "posteingang" / "7.eml").read_bytes())
        aus = self.sortierer("lauf")
        self.assertIn("verschoben: finanzen (Regel)", aus)
        self.assertIn(100, self.ordner("Sortiert/Finanzen"))
        self.assertIn("100", json.loads((self.demo / "faehnchen.json").read_text()))  # Frist trotz Regel

    def test_nicht_lokale_ki_wird_abgelehnt(self):
        with self.assertRaises(SystemExit):
            klassifizierer.Klassifizierer("x", "chat", basis_url="http://beispiel.org:11434")


if __name__ == "__main__":
    unittest.main()
