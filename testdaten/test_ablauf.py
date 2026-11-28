"""Ganzer Ablauf im Demo-Postfach, ohne geladenes Modell.

Statt der KI liefert eine Attrappe die gespeicherten Antworten von qwen3:4b-instruct
aus modelltest_ergebnis.json. So lässt sich der Sortierer testen, ohne den Rechner
zu belasten.

Aufruf: python3 -m unittest testdaten/test_ablauf.py
"""

import http.server
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import threading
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
            "INSERT INTO regeln VALUES ('@stadtwerke-nordheim.example','finanzen',0)").connection.commit()
        neue = self.demo / "posteingang" / "100.eml"
        neue.write_bytes((self.demo / "posteingang" / "7.eml").read_bytes())
        aus = self.sortierer("lauf")
        self.assertIn("verschoben: finanzen (Regel)", aus)
        self.assertIn(100, self.ordner("Sortiert/Finanzen"))
        self.assertIn("100", json.loads((self.demo / "faehnchen.json").read_text()))  # Frist trotz Regel

    def test_regel_lernen_ueber_pruefen(self):
        self.sortierer("lauf")
        # Nr. 1 ist die Stadtwerke-Rechnung (Mail 7): korrigieren, Enter, dann Domain-Regel bestätigen
        self.sortierer("pruefen", eingabe="1 vertraege_behoerden\n\nd\n")
        self.assertIn(7, self.ordner("Sortiert/Vertraege-Aemter"))
        aus = self.sortierer("regeln")
        self.assertIn("@stadtwerke-nordheim.example", aus)
        self.assertIn("vertraege_behoerden", aus)
        neue = self.demo / "posteingang" / "100.eml"
        neue.write_bytes((self.demo / "Sortiert" / "Vertraege-Aemter" / "7.eml").read_bytes())
        aus = self.sortierer("lauf")
        self.assertIn("verschoben: vertraege_behoerden (Regel)", aus)
        self.assertIn(100, self.ordner("Sortiert/Vertraege-Aemter"))

    def test_fehlgeschlagenes_verschieben_wird_nicht_verbucht(self):
        with mock.patch.object(sortierer.DemoPostfach, "verschiebe", return_value=False):
            with self.assertRaises(SystemExit):
                self.sortierer("lauf")
        self.assertEqual(len(self.ordner("posteingang")), 48)
        self.sortierer("lauf")                                          # zweiter Lauf holt es nach
        self.assertEqual(self.ordner("Sortiert/Werbung"), [37, 38, 39, 40, 41, 42])

    def test_unbekannte_sicherheit_bricht_pruefen_nicht(self):
        class OhneSicherheit(Attrappe):
            def klassifiziere(self, mail):
                e = super().klassifiziere(mail)
                return klassifizierer.Ergebnis(e.kategorie, math.nan, e.frist, 0.0)
        with mock.patch.object(sortierer, "Klassifizierer", OhneSicherheit):
            argv = ["sortierer.py", "--konfig", str(WURZEL / "konfig.beispiel.json"), "--demo", str(self.demo), "lauf"]
            with mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
                sortierer.main()
        self.assertEqual(self.ordner("Sortiert/Werbung"), [])          # ohne Sicherheit nichts automatisch
        aus = self.sortierer("pruefen", eingabe="q\n")
        self.assertIn("   ?", aus)

    def test_datenbank_speichert_sparsam(self):
        self.sortierer("lauf")
        self.sortierer("pruefen")
        db = sortierer.Daten(self.demo / "sortierer.db").db
        self.assertEqual(db.execute("SELECT COUNT(*) FROM verarbeitet WHERE absender IS NOT NULL").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM warteschlange WHERE betreff IS NOT NULL").fetchone()[0], 0)
        self.assertEqual(os.stat(self.demo / "sortierer.db").st_mode & 0o777, 0o600)

    def test_kaputte_konfiguration_wird_vorab_gemeldet(self):
        konfig = json.loads((WURZEL / "konfig.beispiel.json").read_text())
        konfig["kategorien"]["werbung"]["modus"] = "automatisch"
        pfad = Path(self.tmp.name) / "konfig.json"
        pfad.write_text(json.dumps(konfig))
        with self.assertRaises(SystemExit) as e:
            sortierer.lade_konfig(pfad)
        self.assertIn("kategorien.werbung.modus", str(e.exception))
        pfad.write_text("{kaputt")
        with self.assertRaises(SystemExit):
            sortierer.lade_konfig(pfad)

    def test_ollama_anfragen_gehen_nie_ueber_einen_proxy(self):
        class Echo(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok": true}')

            def log_message(self, *a):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Echo)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/api/chat"
            # Ein Proxy auf einem toten Port: würde urllib ihn benutzen, schlüge die Anfrage fehl.
            with mock.patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9",
                                              "ALL_PROXY": "http://127.0.0.1:9", "NO_PROXY": "", "no_proxy": ""}):
                self.assertEqual(klassifizierer._post(url, {"x": 1}, timeout=5), {"ok": True})
        finally:
            server.shutdown()
            server.server_close()

    def test_nicht_erreichbares_ollama_gibt_klare_meldung(self):
        with self.assertRaises(SystemExit) as e:
            klassifizierer._post("http://127.0.0.1:9/api/chat", {}, timeout=5)
        self.assertIn("nicht erreichbar", str(e.exception))

    def test_nicht_lokale_ki_wird_abgelehnt(self):
        with self.assertRaises(SystemExit):
            klassifizierer.Klassifizierer("x", "chat", basis_url="http://beispiel.org:11434")


if __name__ == "__main__":
    unittest.main()
