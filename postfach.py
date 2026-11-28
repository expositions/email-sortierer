"""Zugriff aufs Postfach: IMAP (echt) und Demo-Ordner (Test-Mails als .eml).

Kann nur: lesen (ohne „gelesen“-Markierung), verschieben, Fähnchen setzen,
Ordner anlegen. Löschen, Senden und Antworten gibt es absichtlich nicht.
"""

from __future__ import annotations

import email
import email.policy
import email.utils
import imaplib
import json
import re
import shutil
import ssl
import subprocess
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

MAX_VOLL_BYTES = 1_500_000      # größere Mails: nur die ersten 64 KB laden
TEIL_BYTES = 65_536


@dataclass
class Mail:
    uid: str
    message_id: str
    von: str
    absender_adresse: str
    betreff: str
    text: str
    liste: bool
    anhaenge: list[str] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)

    def fuer_ki(self) -> dict:
        return {"von": self.von, "betreff": self.betreff, "liste": self.liste,
                "anhaenge": self.anhaenge, "hinweise": self.hinweise, "text": self.text}


class _TextAusHtml(HTMLParser):
    def __init__(self):
        super().__init__()
        self.teile, self._aus = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._aus += 1
        elif tag in ("br", "p", "div", "tr", "li"):
            self.teile.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self._aus:
            self._aus -= 1

    def handle_data(self, data):
        if not self._aus:
            self.teile.append(data)


def html_zu_text(html: str) -> str:
    p = _TextAusHtml()
    try:
        p.feed(html)
    except Exception:
        return re.sub(r"<[^>]+>", " ", html)
    return "".join(p.teile)


def mail_aufbereiten(uid: str, roh: bytes, max_zeichen: int = 2500) -> Mail:
    msg = email.message_from_bytes(roh, policy=email.policy.default)
    von = str(msg.get("From", ""))
    adresse = email.utils.parseaddr(von)[1].lower()
    text = ""
    try:
        teil = msg.get_body(preferencelist=("plain", "html"))
        if teil is not None:
            inhalt = teil.get_content()
            text = html_zu_text(inhalt) if teil.get_content_type() == "text/html" else inhalt
    except Exception:
        text = ""
    text = re.sub(r"\s+", " ", text).strip()[:max_zeichen]
    anhaenge = []
    for t in msg.iter_attachments():
        name = t.get_filename()
        if name:
            anhaenge.append(name)
    hinweise = []
    auth = " ".join(str(h) for h in msg.get_all("Authentication-Results", []) or []).lower()
    if re.search(r"\b(spf|dkim|dmarc)=fail", auth):
        hinweise.append("Absenderprüfung (SPF/DKIM/DMARC) fehlgeschlagen")
    antwort_an = email.utils.parseaddr(str(msg.get("Reply-To", "")))[1].lower()
    if antwort_an and adresse and antwort_an.split("@")[-1] != adresse.split("@")[-1]:
        hinweise.append("Antwortadresse hat andere Domain als Absender")
    if str(msg.get("Auto-Submitted", "no")).lower() != "no" or str(msg.get("Precedence", "")).lower() in ("bulk", "list", "junk"):
        hinweise.append("automatisch versendet")
    return Mail(
        uid=uid,
        message_id=str(msg.get("Message-ID", "")).strip(),
        von=von,
        absender_adresse=adresse,
        betreff=str(msg.get("Subject", "")),
        text=text,
        liste=bool(msg.get("List-Unsubscribe") or msg.get("List-Id")),
        anhaenge=anhaenge[:10],
        hinweise=hinweise,
    )


# ---------------------------------------------------------------------------
def passwort_aus_schluesselbund(dienst: str, konto: str) -> str:
    r = subprocess.run(["security", "find-generic-password", "-s", dienst, "-a", konto, "-w"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"Kein Passwort im Schlüsselbund für {konto}. Bitte zuerst: python3 sortierer.py einrichten")
    return r.stdout.rstrip("\n")


def _imap_name(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


class ImapPostfach:
    def __init__(self, server: str, port: int, benutzer: str, passwort: str, posteingang: str = "INBOX"):
        self.posteingang = posteingang
        try:
            self.imap = imaplib.IMAP4_SSL(server, port, ssl_context=ssl.create_default_context())
        except (OSError, imaplib.IMAP4.error) as e:
            raise SystemExit(f"Keine Verbindung zum IMAP-Server {server}:{port} ({e}). "
                             "Server, Port und Internetverbindung prüfen.") from None
        try:
            self.imap.login(benutzer, passwort)
        except imaplib.IMAP4.error:
            raise SystemExit("Anmeldung am IMAP-Server abgelehnt. Benutzername oder Passwort stimmen nicht; "
                             "neu eintragen mit: python3 sortierer.py einrichten") from None
        typ, daten = self.imap.capability()
        self.faehigkeiten = set(daten[0].decode().upper().split())
        if "MOVE" not in self.faehigkeiten:
            raise SystemExit("Der Server kann kein IMAP MOVE. Ohne MOVE müsste das Skript löschen – das tut es nicht.")
        self.trenner = self._trenner()
        self._auswaehlen()

    def _trenner(self) -> str:
        typ, daten = self.imap.list('""', '""')
        m = re.search(rb'\) "(.)"', daten[0] or b"")
        return m.group(1).decode() if m else "/"

    def _auswaehlen(self):
        typ, _ = self.imap.select(_imap_name(self.posteingang), readonly=False)
        if typ != "OK":
            raise SystemExit(f"Ordner {self.posteingang} nicht gefunden.")
        typ, daten = self.imap.response("UIDVALIDITY")
        self.uidvalidity = (daten[0] or b"0").decode()

    def ordnerpfad(self, teile: list[str]) -> str:
        return self.trenner.join(teile)

    def stelle_ordner_sicher(self, pfad: str) -> None:
        typ, daten = self.imap.list('""', _imap_name(pfad))
        if not daten or daten[0] is None:
            self.imap.create(_imap_name(pfad))
            self.imap.subscribe(_imap_name(pfad))

    def neue_uids(self, nach_uid: int, seit_tagen: int | None) -> list[str]:
        if nach_uid > 0:
            typ, daten = self.imap.uid("SEARCH", None, f"UID {nach_uid + 1}:*")
        elif seit_tagen:
            import datetime
            tag = (datetime.date.today() - datetime.timedelta(days=seit_tagen)).strftime("%d-%b-%Y")
            typ, daten = self.imap.uid("SEARCH", None, f"SINCE {tag}")
        else:
            typ, daten = self.imap.uid("SEARCH", None, "UNSEEN")
        uids = [u.decode() for u in (daten[0] or b"").split()]
        return [u for u in uids if int(u) > nach_uid]

    def hole(self, uid: str) -> bytes | None:
        typ, daten = self.imap.uid("FETCH", uid, "(RFC822.SIZE)")
        if typ != "OK" or not daten or daten[0] is None:
            return None
        treffer = re.search(rb"RFC822.SIZE (\d+)", daten[0] if isinstance(daten[0], bytes) else b"")
        if not treffer:
            return None
        groesse = int(treffer.group(1))
        teil = "BODY.PEEK[]" if groesse <= MAX_VOLL_BYTES else f"BODY.PEEK[]<0.{TEIL_BYTES}>"
        typ, daten = self.imap.uid("FETCH", uid, f"({teil})")
        for d in daten:
            if isinstance(d, tuple):
                return d[1]
        return None

    def existiert(self, uid: str) -> bool:
        typ, daten = self.imap.uid("SEARCH", None, f"UID {uid}")
        return uid in (daten[0] or b"").decode().split()

    def verschiebe(self, uid: str, ziel: str) -> bool:
        self.stelle_ordner_sicher(ziel)
        typ, _ = self.imap.uid("MOVE", uid, _imap_name(ziel))
        return typ == "OK"

    def faehnchen(self, uid: str) -> None:
        self.imap.uid("STORE", uid, "+FLAGS", "(\\Flagged)")

    def schliessen(self):
        # Bewusst kein CLOSE: CLOSE würde Mails, die ein anderes Mailprogramm als
        # gelöscht markiert hat, endgültig entfernen (Expunge). LOGOUT tut das nicht.
        try:
            self.imap.logout()
        except Exception:
            pass


class DemoPostfach:
    """Ordner mit .eml-Dateien. posteingang/ ist der Posteingang, alle anderen
    Unterordner sind Zielordner. Fähnchen stehen in faehnchen.json."""

    trenner = "/"

    def __init__(self, wurzel: str | Path):
        self.wurzel = Path(wurzel)
        self.eingang = self.wurzel / "posteingang"
        self.uidvalidity = "demo"
        if not self.eingang.is_dir():
            raise SystemExit(f"Demo-Posteingang {self.eingang} fehlt.")

    def ordnerpfad(self, teile):
        return "/".join(teile)

    def _innen(self, pfad) -> Path:
        ziel = (self.wurzel / pfad).resolve()
        if not ziel.is_relative_to(self.wurzel.resolve()):
            raise SystemExit(f"Ordnername {pfad!r} zeigt aus dem Demo-Ordner heraus.")
        return ziel

    def stelle_ordner_sicher(self, pfad):
        self._innen(pfad).mkdir(parents=True, exist_ok=True)

    def neue_uids(self, nach_uid, seit_tagen):
        uids = sorted(int(p.stem) for p in self.eingang.glob("*.eml"))
        return [str(u) for u in uids if u > nach_uid]

    def hole(self, uid):
        p = self.eingang / f"{uid}.eml"
        return p.read_bytes() if p.exists() else None

    def existiert(self, uid):
        return (self.eingang / f"{uid}.eml").exists()

    def verschiebe(self, uid, ziel):
        self.stelle_ordner_sicher(ziel)
        shutil.move(str(self.eingang / f"{uid}.eml"), str(self._innen(ziel) / f"{uid}.eml"))
        return True

    def faehnchen(self, uid):
        p = self.wurzel / "faehnchen.json"
        f = set(json.loads(p.read_text())) if p.exists() else set()
        f.add(uid)
        p.write_text(json.dumps(sorted(f, key=int)))

    def schliessen(self):
        pass
