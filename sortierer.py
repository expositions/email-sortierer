#!/usr/bin/env python3
"""E-Mail-Sortierer mit lokaler KI (Ollama).

Befehle:
  einrichten   IMAP-Zugang eintragen, Passwort in den macOS-Schlüsselbund legen
  lauf         neue Mails sortieren (Ausgabe: nur Zählwerte)
  pruefen      Vorschläge der Warteschlange abnehmen oder korrigieren
  regeln       feste Absender-Regeln anzeigen oder löschen
  bericht      Zahlen und Hinweise zum Nachjustieren
  zeitplan     automatischen Lauf alle 30 Minuten einrichten (macOS launchd)

Mit --demo ORDNER läuft alles gegen einen Ordner mit .eml-Dateien statt gegen
das echte Postfach.
"""

from __future__ import annotations

import argparse
import getpass
import json
import math
import os
import plistlib
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from klassifizierer import Klassifizierer
from postfach import DemoPostfach, ImapPostfach, mail_aufbereiten, passwort_aus_schluesselbund
from ressourcen import nur_macos, platte_frei_anteil

HIER = Path(__file__).resolve().parent
DIENST = "email-sortierer"
AUFBEWAHRUNG_TAGE = 180      # erledigte Vorschläge und Lauf-Einträge werden danach gelöscht
MODI = ("auto", "pruefen", "posteingang")


# --- Konfiguration und Datenbank -------------------------------------------
def lade_konfig(pfad: Path) -> dict:
    if not pfad.exists():
        raise SystemExit(f"{pfad.name} fehlt. Bitte zuerst: python3 sortierer.py einrichten")
    try:
        konfig = json.loads(pfad.read_text())
    except json.JSONDecodeError as e:
        raise SystemExit(f"{pfad.name} ist kein gültiges JSON (Zeile {e.lineno}, Spalte {e.colno}): {e.msg}") from None
    pruefe_konfig(konfig, pfad.name)
    return konfig


def pruefe_konfig(konfig: dict, name: str = "konfig.json") -> None:
    """Prüft die Pflichtfelder, damit Fehler vor dem Lauf auffallen und nicht mittendrin."""
    def fehler(text):
        raise SystemExit(f"Fehler in {name}: {text}")
    for feld in ("imap", "ki", "kategorien", "schwelle", "ordner_praefix"):
        if feld not in konfig:
            fehler(f"Feld '{feld}' fehlt (Vorlage: konfig.beispiel.json).")
    for feld in ("server", "benutzer"):
        if not konfig["imap"].get(feld):
            fehler(f"Feld 'imap.{feld}' fehlt.")
    for feld in ("modell", "backend"):
        if not konfig["ki"].get(feld):
            fehler(f"Feld 'ki.{feld}' fehlt.")
    for feld in ("schwelle", "frist_schwelle"):
        wert = konfig.get(feld, 0.5)
        if not isinstance(wert, (int, float)) or not 0 <= wert <= 1:
            fehler(f"'{feld}' muss eine Zahl zwischen 0 und 1 sein, ist aber {wert!r}.")
    if not isinstance(konfig["kategorien"], dict) or not konfig["kategorien"]:
        fehler("'kategorien' muss mindestens eine Kategorie enthalten.")
    for kat, v in konfig["kategorien"].items():
        if v.get("modus") not in MODI:
            fehler(f"kategorien.{kat}.modus muss einer von {', '.join(MODI)} sein, ist aber {v.get('modus')!r}.")
        if not v.get("beschreibung"):
            fehler(f"kategorien.{kat}.beschreibung fehlt.")
        if v.get("ordner") is None and v["modus"] != "posteingang":
            fehler(f"kategorien.{kat} braucht einen 'ordner', weil modus nicht 'posteingang' ist.")


class Daten:
    def __init__(self, pfad: Path):
        pfad.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        alte_umask = os.umask(0o077)       # Datenbank (und Journal) nur für dich lesbar
        try:
            self.db = sqlite3.connect(pfad)
        finally:
            os.umask(alte_umask)
        os.chmod(pfad, 0o600)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS status (schluessel TEXT PRIMARY KEY, wert TEXT);
            CREATE TABLE IF NOT EXISTS verarbeitet (
                postfach TEXT, uid TEXT, zeit REAL, kategorie TEXT, sicherheit REAL,
                quelle TEXT, aktion TEXT, absender TEXT, PRIMARY KEY (postfach, uid));
            CREATE TABLE IF NOT EXISTS warteschlange (
                nr INTEGER PRIMARY KEY AUTOINCREMENT, postfach TEXT, uid TEXT, absender TEXT,
                anzeige_von TEXT, betreff TEXT, vorschlag TEXT, sicherheit REAL, frist INTEGER,
                grund TEXT, status TEXT DEFAULT 'offen', entschieden TEXT, zeit REAL);
            CREATE TABLE IF NOT EXISTS regeln (muster TEXT PRIMARY KEY, kategorie TEXT, zeit REAL);
        """)
        self.aufraeumen()

    def aufraeumen(self) -> None:
        """Datensparsamkeit: Nach der Entscheidung werden Anzeigename und Betreff
        gelöscht; nach AUFBEWAHRUNG_TAGE verschwinden erledigte Vorschläge und
        Lauf-Einträge ganz. Die Tabelle 'verarbeitet' speichert keine Absender."""
        grenze = time.time() - AUFBEWAHRUNG_TAGE * 86400
        self.db.execute("UPDATE warteschlange SET anzeige_von=NULL, betreff=NULL "
                        "WHERE status!='offen' AND (anzeige_von IS NOT NULL OR betreff IS NOT NULL)")
        self.db.execute("DELETE FROM warteschlange WHERE status!='offen' AND zeit<?", (grenze,))
        self.db.execute("DELETE FROM verarbeitet WHERE zeit<?", (grenze,))
        self.db.execute("UPDATE verarbeitet SET absender=NULL WHERE absender IS NOT NULL")
        self.db.commit()

    def status(self, k, standard=None):
        r = self.db.execute("SELECT wert FROM status WHERE schluessel=?", (k,)).fetchone()
        return r[0] if r else standard

    def setze_status(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO status VALUES (?,?)", (k, str(v)))
        self.db.commit()

    def bekannt(self, postfach, uid) -> bool:
        return self.db.execute("SELECT 1 FROM verarbeitet WHERE postfach=? AND uid=?", (postfach, uid)).fetchone() is not None

    def regel_fuer(self, adresse: str):
        if not adresse:
            return None
        domain = "@" + adresse.split("@")[-1]
        for muster in (adresse, domain):
            r = self.db.execute("SELECT kategorie FROM regeln WHERE muster=?", (muster,)).fetchone()
            if r:
                return r[0]
        return None


def oeffne_postfach(konfig: dict, demo: str | None):
    if demo:
        return DemoPostfach(demo), f"demo:{Path(demo).resolve()}"
    nur_macos("Der Zugriff aufs echte Postfach")
    i = konfig["imap"]
    pw = passwort_aus_schluesselbund(DIENST, i["benutzer"])
    return ImapPostfach(i["server"], int(i.get("port", 993)), i["benutzer"], pw, i.get("posteingang", "INBOX")), \
        f"imap:{i['benutzer']}@{i['server']}"


def datenpfad(args) -> Path:
    return (Path(args.demo) / "sortierer.db") if args.demo else HIER / "daten" / "sortierer.db"


def zielordner(konfig, pf, kategorie):
    name = konfig["kategorien"][kategorie].get("ordner")
    return pf.ordnerpfad([konfig["ordner_praefix"], name]) if name else None


# --- lauf -------------------------------------------------------------------
def befehl_lauf(args):
    konfig = lade_konfig(Path(args.konfig))
    daten = Daten(datenpfad(args))
    kats = konfig["kategorien"]
    ki = konfig["ki"]
    k = Klassifizierer(ki["modell"], ki["backend"], {n: v["beschreibung"] for n, v in kats.items()},
                       ki.get("ollama_url", "http://localhost:11434"), keep_alive="60s")
    pf, kennung = oeffne_postfach(konfig, args.demo)
    postfach = f"{kennung}:{pf.uidvalidity}"
    letzte = int(daten.status(f"{postfach}:letzte_uid", 0))
    uids = pf.neue_uids(letzte, konfig.get("erster_lauf_tage") if letzte == 0 else None)
    uids = uids[: int(konfig.get("max_mails_pro_lauf", 200))]
    z = Counter()
    start = time.monotonic()
    fehlgeschlagen = 0
    fortschritt = sys.stdout.isatty() and len(uids) > 1
    try:
        for nr, uid in enumerate(uids, 1):
            if fortschritt:
                print(f"\r  Mail {nr} von {len(uids)} …", end="", flush=True)
            if daten.bekannt(postfach, uid):
                continue
            roh = pf.hole(uid)
            if roh is None:
                continue
            m = mail_aufbereiten(uid, roh)
            regel = daten.regel_fuer(m.absender_adresse)
            if regel and regel in kats:
                kat, p, frist, quelle = regel, 1.0, 0.0, "regel"
                if kat in konfig.get("frist_kategorien", list(kats)):
                    frist = k.klassifiziere(m.fuer_ki()).frist   # Kategorie steht fest, Frist nicht
            else:
                e = k.klassifiziere(m.fuer_ki())
                kat, p, frist, quelle = e.kategorie, e.sicherheit, e.frist, "ki"
            if kat not in kats:              # Modell nennt eine unbekannte Kategorie: nichts bewegen
                kat, quelle = "unbekannt", "ki"
                modus, ziel = "posteingang", None
            else:
                modus = kats[kat]["modus"]
                ziel = zielordner(konfig, pf, kat)
            if isinstance(p, float) and math.isnan(p):
                p = None                     # Sicherheit nicht berechenbar

            if kat not in konfig.get("frist_kategorien", list(kats)):
                frist = 0.0
            if frist >= konfig.get("frist_schwelle", 0.5):
                z["fähnchen gesetzt (Frist erkannt)"] += 1
                if not args.trocken:
                    pf.faehnchen(uid)

            if modus == "posteingang" or (quelle == "regel" and not ziel):
                aktion = "bleibt"
            elif ziel and (quelle == "regel" or (modus == "auto" and p is not None and p >= konfig["schwelle"])):
                aktion = "verschoben"
            else:
                aktion = "warteschlange"
                grund = ("Kategorie mit hohem Risiko" if modus == "pruefen"
                         else "Sicherheit unbekannt" if p is None
                         else f"Sicherheit {p:.0%} unter Schwelle")

            if not args.trocken:
                if aktion == "verschoben" and not pf.verschiebe(uid, ziel):
                    # Nicht als erledigt verbuchen: der nächste Lauf versucht es erneut.
                    fehlgeschlagen += 1
                    z[f"fehlgeschlagen: {kat}"] += 1
                    continue
                if aktion == "warteschlange":
                    daten.db.execute(
                        "INSERT INTO warteschlange (postfach, uid, absender, anzeige_von, betreff, vorschlag,"
                        " sicherheit, frist, grund, zeit) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (postfach, uid, m.absender_adresse, m.von, m.betreff, kat, p,
                         int(frist >= konfig.get("frist_schwelle", 0.5)), grund, time.time()))
                daten.db.execute("INSERT OR REPLACE INTO verarbeitet VALUES (?,?,?,?,?,?,?,?)",
                                 (postfach, uid, time.time(), kat, p, quelle, aktion, None))
                if not fehlgeschlagen:       # nach einem Fehlschlag nicht über die Mail hinweg vorrücken
                    daten.setze_status(f"{postfach}:letzte_uid", max(int(uid), letzte))
            z[f"{aktion}: {kat}" + (" (Regel)" if quelle == "regel" else "")] += 1
    finally:
        if fortschritt:
            print()
        k.entlade()
        pf.schliessen()
        daten.db.commit()

    # Ausgabe: nur Zählwerte, keine Absender, keine Betreffzeilen
    titel = "Trockenlauf (nichts geändert)" if args.trocken else "Lauf"
    print(f"{titel}: {len(uids)} neue Mails in {time.monotonic() - start:.0f} s")
    for schluessel in sorted(z):
        print(f"  {z[schluessel]:4}  {schluessel}")
    offen = daten.db.execute("SELECT COUNT(*) FROM warteschlange WHERE status='offen'").fetchone()[0]
    print(f"Warten auf deine Abnahme: {offen}  →  python3 sortierer.py pruefen")
    if platte_frei_anteil() < 0.10:
        print(f"Hinweis: Festplatte nur noch {platte_frei_anteil():.0%} frei.")
    if fehlgeschlagen:
        raise SystemExit(f"{fehlgeschlagen} Mails konnten nicht verschoben werden (Server lehnte MOVE ab). "
                         "Sie bleiben im Posteingang und werden beim nächsten Lauf erneut versucht.")


# --- pruefen ----------------------------------------------------------------
def _kurz(s: str, n: int) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def befehl_pruefen(args):
    konfig = lade_konfig(Path(args.konfig))
    daten = Daten(datenpfad(args))
    kats = list(konfig["kategorien"])
    zeilen = daten.db.execute(
        "SELECT nr, postfach, uid, absender, anzeige_von, betreff, vorschlag, sicherheit, frist, grund "
        "FROM warteschlange WHERE status='offen' ORDER BY nr").fetchall()
    if not zeilen:
        print("Nichts zu prüfen.")
        return
    entscheidung = {z[0]: z[6] for z in zeilen}
    nummern = {i + 1: z for i, z in enumerate(zeilen)}
    kuerzel = {str(i + 1): k for i, k in enumerate(kats)}
    while True:
        print()
        for i, z in nummern.items():
            ziel = entscheidung[z[0]]
            markierung = "*" if ziel != z[6] else " "
            sicherheit = "   ?" if z[7] is None else f"{z[7]:4.0%}"
            print(f"{i:3}{markierung} {ziel:19} {sicherheit} {'⚑' if z[8] else ' '} "
                  f"{_kurz(z[4], 32):32}  {_kurz(z[5], 48)}")
        print("\n* = von dir geändert   ⚑ = Frist erkannt (Mail hat ein Fähnchen)")
        print("Kategorien: " + "  ".join(f"{n}={k}" for n, k in kuerzel.items()) + "  b=bleibt im Posteingang")
        e = input("Enter = so übernehmen | 'Nr Kategorie' ändern (z. B. '3 7' oder '3,5 b') | q = abbrechen: ").strip()
        if e == "":
            break
        if e.lower() == "q":
            print("Abgebrochen, nichts geändert.")
            return
        try:
            nrs, neu = e.split(maxsplit=1)
            neu = kuerzel.get(neu, neu)
            if neu not in kats and neu != "b":
                raise ValueError
            for n in nrs.split(","):
                entscheidung[nummern[int(n)][0]] = "bleibt" if neu == "b" else neu
        except (ValueError, KeyError):
            print("Nicht verstanden. Beispiel: '3 werbung' oder '3,5 b'")

    pf, _ = oeffne_postfach(konfig, args.demo)
    korrigiert = []
    z = Counter()
    try:
        for nr, postfach, uid, absender, von, betreff, vorschlag, p, frist, grund in zeilen:
            ziel_kat = entscheidung[nr]
            status = "angenommen" if ziel_kat == vorschlag else "korrigiert"
            if not pf.existiert(uid):
                status = "schon_bewegt"
            elif ziel_kat != "bleibt":
                ordner = zielordner(konfig, pf, ziel_kat) if ziel_kat in konfig["kategorien"] else None
                if ordner and not pf.verschiebe(uid, ordner):
                    z["fehlgeschlagen (bleibt offen)"] += 1
                    continue
            daten.db.execute("UPDATE warteschlange SET status=?, entschieden=? WHERE nr=?", (status, ziel_kat, nr))
            z[status] += 1
            if status == "korrigiert" and ziel_kat != "bleibt" and absender:
                korrigiert.append((absender, ziel_kat))
    finally:
        pf.schliessen()
        daten.db.commit()
    print("Erledigt: " + ", ".join(f"{v} {k}" for k, v in z.items()))
    regeln_vorschlagen(daten, korrigiert)
    daten.aufraeumen()


def regeln_vorschlagen(daten: Daten, korrigiert: list):
    """Regeln entstehen nur mit deiner Zustimmung (Schritt 9 in ANALYSE.md)."""
    vorschlaege = dict(korrigiert)
    # Absender, die mindestens 3-mal ohne Korrektur gleich abgenommen wurden
    for absender, kat, n in daten.db.execute(
            "SELECT absender, entschieden, COUNT(*) FROM warteschlange WHERE status IN ('angenommen','korrigiert') "
            "AND entschieden != 'bleibt' GROUP BY absender, entschieden HAVING COUNT(*) >= 3").fetchall():
        vorschlaege.setdefault(absender, kat)
    for absender, kat in vorschlaege.items():
        if daten.regel_fuer(absender) == kat or not absender:
            continue
        domain = "@" + absender.split("@")[-1]
        a = input(f"Regel: Mails von {absender} immer nach '{kat}'? [j = Adresse / d = ganze Domain {domain} / n] ").strip().lower()
        muster = absender if a == "j" else domain if a == "d" else None
        if muster:
            daten.db.execute("INSERT OR REPLACE INTO regeln VALUES (?,?,?)", (muster, kat, time.time()))
            print(f"  Regel gespeichert: {muster} → {kat}")
    daten.db.commit()


# --- regeln, bericht --------------------------------------------------------
def befehl_regeln(args):
    daten = Daten(datenpfad(args))
    if args.loeschen:
        n = daten.db.execute("DELETE FROM regeln WHERE muster=?", (args.loeschen,)).rowcount
        daten.db.commit()
        print(f"Regel {args.loeschen} gelöscht." if n else f"Keine Regel {args.loeschen} gefunden.")
    zeilen = daten.db.execute("SELECT muster, kategorie FROM regeln ORDER BY kategorie, muster").fetchall()
    print(f"{len(zeilen)} Regeln")
    for muster, kat in zeilen:
        print(f"  {muster:40} → {kat}")


def befehl_bericht(args):
    konfig = lade_konfig(Path(args.konfig))
    daten = Daten(datenpfad(args))
    seit = time.time() - 30 * 86400
    print("Letzte 30 Tage:")
    for kat, aktion, n in daten.db.execute(
            "SELECT kategorie, aktion, COUNT(*) FROM verarbeitet WHERE zeit>? GROUP BY 1,2 ORDER BY 1,2", (seit,)):
        print(f"  {n:5}  {kat:20} {aktion}")
    print("\nDeine Entscheidungen in 'pruefen' je vorgeschlagener Kategorie:")
    for kat, ok, alle in daten.db.execute(
            "SELECT vorschlag, SUM(status='angenommen'), COUNT(*) FROM warteschlange "
            "WHERE status IN ('angenommen','korrigiert') GROUP BY vorschlag"):
        tipp = ""
        if alle >= 20 and ok == alle and konfig["kategorien"].get(kat, {}).get("modus") == "pruefen":
            tipp = "  → immer angenommen: du könntest 'modus' auf 'auto' stellen"
        elif alle >= 10 and ok / alle < 0.8:
            tipp = "  → oft korrigiert: Beschreibung in konfig.json schärfen"
        print(f"  {kat:20} {ok}/{alle} angenommen{tipp}")
    offen = daten.db.execute("SELECT COUNT(*) FROM warteschlange WHERE status='offen'").fetchone()[0]
    regeln = daten.db.execute("SELECT COUNT(*) FROM regeln").fetchone()[0]
    print(f"\nOffen: {offen}   Regeln: {regeln}   Schwelle: {konfig['schwelle']}")


# --- einrichten, zeitplan ---------------------------------------------------
def befehl_einrichten(args):
    ziel = Path(args.konfig)
    konfig = json.loads((HIER / "konfig.beispiel.json").read_text()) if not ziel.exists() else json.loads(ziel.read_text())
    nur_macos("Das Einrichten")
    i = konfig["imap"]
    i["server"] = input(f"IMAP-Server [{i['server']}]: ").strip() or i["server"]
    i["port"] = int(input(f"Port [{i['port']}]: ").strip() or i["port"])
    i["benutzer"] = input(f"Benutzername / Adresse [{i['benutzer']}]: ").strip() or i["benutzer"]
    pw = getpass.getpass("Passwort (am besten ein App-Passwort; wird nur im Schlüsselbund gespeichert): ")
    subprocess.run(["security", "delete-generic-password", "-s", DIENST, "-a", i["benutzer"]], capture_output=True)
    # Passwort über stdin (security -i) übergeben, nicht als Argument (sonst in der Prozessliste sichtbar)
    def q(s):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    r = subprocess.run(["security", "-i"], text=True, capture_output=True,
                       input=f"add-generic-password -s {q(DIENST)} -a {q(i['benutzer'])} -w {q(pw)}\n")
    del pw
    if r.returncode != 0 or subprocess.run(["security", "find-generic-password", "-s", DIENST, "-a", i["benutzer"]],
                                           capture_output=True).returncode != 0:
        raise SystemExit("Konnte das Passwort nicht im Schlüsselbund speichern: " + r.stderr.strip())
    ziel.write_text(json.dumps(konfig, indent=2, ensure_ascii=False))
    os.chmod(ziel, 0o600)        # enthält Server und Benutzername
    print("Teste Verbindung …")
    pf = ImapPostfach(i["server"], i["port"], i["benutzer"], passwort_aus_schluesselbund(DIENST, i["benutzer"]),
                      i.get("posteingang", "INBOX"))
    pf.schliessen()
    print(f"Verbindung OK, Server kann MOVE. Gespeichert in {ziel.name}.")
    print("Nächster Schritt: python3 sortierer.py lauf --trocken")


def befehl_zeitplan(args):
    nur_macos("Der Zeitplan")
    ziel = Path.home() / "Library" / "LaunchAgents" / "local.email-sortierer.plist"
    log = HIER / "daten" / "lauf.log"
    log.parent.mkdir(mode=0o700, exist_ok=True)
    log.touch(mode=0o600, exist_ok=True)
    os.chmod(log, 0o600)
    plist = {
        "Label": "local.email-sortierer",
        "ProgramArguments": [sys.executable, str(HIER / "sortierer.py"), "lauf", "--konfig", str(Path(args.konfig).resolve())],
        "StartInterval": 1800,
        "ProcessType": "Background",   # macOS gibt dem Lauf niedrige Priorität
        "LowPriorityIO": True,
        "Nice": 10,
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }
    ziel.write_bytes(plistlib.dumps(plist))
    print(f"Zeitplan geschrieben: {ziel}")
    print(f"Aktivieren:   launchctl load {ziel}")
    print(f"Deaktivieren: launchctl unload {ziel}")
    print(f"Protokoll (nur Zählwerte und Fehlermeldungen): {log}")


BEISPIELE = """Beispiele:
  python3 sortierer.py einrichten          Zugang eintragen (einmalig)
  python3 sortierer.py lauf --trocken      zählen, ohne etwas zu ändern
  python3 sortierer.py pruefen             Vorschläge abnehmen

Ausprobieren ohne Postfach (erfundene Test-Mails):
  python3 testdaten/erzeuge_demo.py /tmp/demo
  python3 sortierer.py --konfig konfig.beispiel.json --demo /tmp/demo lauf

Anleitung: README.md · Fehler melden: https://github.com/expositions/email-sortierer/issues"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, epilog=BEISPIELE,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--konfig", default=str(HIER / "konfig.json"),
                    help="Pfad zur Konfiguration (Standard: konfig.json neben sortierer.py)")
    ap.add_argument("--demo", metavar="ORDNER", help="Ordner mit Test-Mails (.eml) statt echtem Postfach")
    sub = ap.add_subparsers(dest="befehl", required=True, metavar="BEFEHL")
    sub.add_parser("einrichten", help="IMAP-Zugang eintragen, Passwort in den Schlüsselbund legen")
    lauf = sub.add_parser("lauf", help="neue Mails sortieren (Ausgabe nur Zählwerte)")
    lauf.add_argument("--trocken", action="store_true", help="nur zählen, nichts verschieben")
    sub.add_parser("pruefen", help="Vorschläge abnehmen oder korrigieren")
    r = sub.add_parser("regeln", help="feste Absender-Regeln anzeigen oder löschen")
    r.add_argument("--loeschen", metavar="MUSTER", help="Regel löschen, z. B. --loeschen @example.org")
    sub.add_parser("bericht", help="Zahlen der letzten 30 Tage und Tipps zum Nachjustieren")
    sub.add_parser("zeitplan", help="automatischen Lauf alle 30 Minuten einrichten (launchd)")
    args = ap.parse_args()
    befehle = {"einrichten": befehl_einrichten, "lauf": befehl_lauf, "pruefen": befehl_pruefen,
               "regeln": befehl_regeln, "bericht": befehl_bericht, "zeitplan": befehl_zeitplan}
    try:
        befehle[args.befehl](args)
    except KeyboardInterrupt:
        raise SystemExit("\nAbgebrochen. Bereits sortierte Mails bleiben verbucht; erneut starten ist sicher.") from None
    except EOFError:
        raise SystemExit("\nKeine Eingabe möglich. Diesen Befehl bitte in einem Terminal aufrufen.") from None


if __name__ == "__main__":
    main()
