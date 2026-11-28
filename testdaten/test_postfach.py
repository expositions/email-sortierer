"""Tests für postfach.py mit nachgebautem IMAP-Server (kein Netz, kein echtes Postfach).

Aufruf: python3 -m unittest testdaten/test_postfach.py
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import postfach  # noqa: E402

HTML_MAIL = (b"From: Shop <angebote@shop.example>\r\nSubject: Sale\r\nList-Unsubscribe: <mailto:x@y>\r\n"
             b"Reply-To: other@elsewhere.example\r\n"
             b"Authentication-Results: mx; dkim=fail\r\nMIME-Version: 1.0\r\n"
             b"Content-Type: text/html; charset=utf-8\r\n\r\n"
             b"<html><head><style>p{}</style></head><body><p>50 % Rabatt</p><script>x()</script></body></html>")


class FalscherImap:
    def __init__(self, *a, **k):
        self.befehle = []
        self.ordner = {"INBOX"}

    def login(self, u, p): return "OK", [b""]
    def capability(self): return "OK", [b"IMAP4rev1 MOVE UIDPLUS"]

    def list(self, ref, muster):
        if muster == '""':
            return "OK", [b'(\\Noselect) "." ""']
        name = muster.strip('"')
        return ("OK", [f'() "." "{name}"'.encode()]) if name in self.ordner else ("OK", [None])

    def select(self, name, readonly=False): return "OK", [b"3"]
    def response(self, code): return "OK", [b"777"]
    def create(self, name): self.ordner.add(name.strip('"')); self.befehle.append(("CREATE", name)); return "OK", [b""]
    def subscribe(self, name): return "OK", [b""]

    def uid(self, befehl, *args):
        self.befehle.append((befehl,) + args)
        if befehl == "SEARCH":
            return "OK", [b"5 6 9"]
        if befehl == "FETCH" and args[1] == "(RFC822.SIZE)":
            return "OK", [b"5 (UID 5 RFC822.SIZE 400)"]
        if befehl == "FETCH":
            return "OK", [(b"5 (UID 5 BODY[] {400}", HTML_MAIL), b")"]
        return "OK", [b""]

    def close(self): self.befehle.append(("CLOSE",))
    def logout(self): self.befehle.append(("LOGOUT",))


class TestPostfach(unittest.TestCase):
    def test_aufbereiten_html_und_hinweise(self):
        m = postfach.mail_aufbereiten("5", HTML_MAIL)
        self.assertEqual(m.text, "50 % Rabatt")
        self.assertTrue(m.liste)
        self.assertEqual(m.absender_adresse, "angebote@shop.example")
        self.assertIn("Absenderprüfung (SPF/DKIM/DMARC) fehlgeschlagen", m.hinweise)
        self.assertIn("Antwortadresse hat andere Domain als Absender", m.hinweise)

    def test_imap_liest_ohne_gelesen_markierung_und_verschiebt_mit_move(self):
        with mock.patch.object(postfach.imaplib, "IMAP4_SSL", FalscherImap):
            pf = postfach.ImapPostfach("s", 993, "u", "p")
            self.assertEqual(pf.trenner, ".")
            self.assertEqual(pf.uidvalidity, "777")
            self.assertEqual(pf.neue_uids(5, None), ["6", "9"])
            pf.hole("5")
            fetches = [b for b in pf.imap.befehle if b[0] == "FETCH"]
            self.assertIn("(BODY.PEEK[])", fetches[-1])      # PEEK: setzt kein \Seen
            ziel = pf.ordnerpfad(["Sortiert", "Werbung"])
            pf.verschiebe("5", ziel)
            self.assertIn(("CREATE", '"Sortiert.Werbung"'), pf.imap.befehle)
            self.assertIn(("MOVE", "5", '"Sortiert.Werbung"'), pf.imap.befehle)
            pf.schliessen()
            befehle = {b[0] for b in pf.imap.befehle}
            self.assertFalse(befehle & {"EXPUNGE", "COPY", "CLOSE"})    # nie löschen, auch nicht per CLOSE
            self.assertIn("LOGOUT", befehle)

    def test_falsches_passwort_gibt_klare_meldung(self):
        class Abgelehnt(FalscherImap):
            def login(self, u, p): raise postfach.imaplib.IMAP4.error("AUTHENTICATIONFAILED")
        with mock.patch.object(postfach.imaplib, "IMAP4_SSL", Abgelehnt):
            with self.assertRaises(SystemExit) as e:
                postfach.ImapPostfach("s", 993, "u", "p")
        self.assertIn("einrichten", str(e.exception))

    def test_demo_ordner_bleibt_im_demo_verzeichnis(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "posteingang").mkdir()
            pf = postfach.DemoPostfach(tmp)
            with self.assertRaises(SystemExit):
                pf.stelle_ordner_sicher("../ausserhalb")

    def test_ohne_move_bricht_ab(self):
        class OhneMove(FalscherImap):
            def capability(self): return "OK", [b"IMAP4rev1"]
        with mock.patch.object(postfach.imaplib, "IMAP4_SSL", OhneMove):
            with self.assertRaises(SystemExit):
                postfach.ImapPostfach("s", 993, "u", "p")


if __name__ == "__main__":
    unittest.main()
