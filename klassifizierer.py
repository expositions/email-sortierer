"""Lokale KI-Klassifizierung von E-Mails über Ollama.

Zwei Backends:
  - "chat": normale Chatmodelle (Endpoint /api/chat) mit JSON-Schema-Ausgabe.
    Die Sicherheit wird aus den Token-Wahrscheinlichkeiten (logprobs) berechnet.
    Getestet mit qwen3:4b-instruct (Standard) und granite4:micro-h.
  - "entscheidung": Entscheidungsmodelle wie nimble (Endpoint /v1/systemone),
    die echte Wahrscheinlichkeiten pro Kategorie liefern. Nicht getestet.

Es werden ausschließlich Anfragen an localhost geschickt, nie über einen Proxy.
"""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from ressourcen import Waechter, threads_fuer_ollama

ERLAUBTE_HOSTS = {"localhost", "127.0.0.1", "::1"}

# Eigener Opener ohne Proxy: urllib würde sonst HTTP_PROXY/ALL_PROXY oder den
# System-Proxy benutzen und Mail-Inhalte trotz localhost-Adresse an den Proxy schicken.
_OHNE_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

STANDARD_KATEGORIEN = {
    "persoenlich": "Von einem echten Menschen persönlich geschrieben (Familie, Freunde, Kollegen, Schule, Nachbarn)",
    "finanzen": "Rechnung, Zahlung, Mahnung, Kontoauszug, Steuerbescheid, Erstattung",
    "vertraege_behoerden": "Vertrag, Versicherung, Miete, Kündigung, Behörde, Amt, Krankenkasse",
    "termine_reisen": "Termin, Einladung, Buchung, Ticket, Reise, Check-in, Reservierung",
    "benachrichtigungen": "Echte automatische Statusmeldung eines Dienstes: Versand, Paketstatus, neuer Login, Passwort wurde geändert, Speicherstand, Forum. Fordert nie zur Eingabe von Passwort oder Zahlung auf",
    "newsletter": "Abonnierter Newsletter, Rundbrief, Blog, Digest mit redaktionellem Inhalt",
    "werbung": "Werbung, Rabatt, Gutschein, Sonderangebot, Verkaufsaktion",
    "verdacht": "Spam, Phishing oder Betrug: verlangt Passwort, Zugangsdaten, Zahlung oder Gutscheincodes, droht mit Sperrung, verspricht Gewinne, fremde oder verdächtige Absender-Domain",
}

FRIST_FRAGE = (
    "Verlangt diese Mail vom Empfänger eine Handlung bis zu einem bestimmten Datum "
    "oder innerhalb einer Frist (zahlen, antworten, zustimmen, einreichen, abholen, einchecken)?"
)


@dataclass
class Ergebnis:
    kategorie: str
    sicherheit: float          # 0..1, Wahrscheinlichkeit der gewählten Kategorie
    frist: float               # 0..1, Wahrscheinlichkeit „hat Frist“
    sekunden: float
    wahrscheinlichkeiten: dict | None = None


def _pruefe_host(basis_url: str) -> None:
    host = urllib.parse.urlparse(basis_url).hostname
    if host not in ERLAUBTE_HOSTS:
        raise SystemExit(
            f"Abbruch: Ollama-Adresse {basis_url!r} ist nicht lokal. "
            "Mail-Inhalte dürfen den Rechner nicht verlassen."
        )


def _post(url: str, daten: dict, timeout: float = 300) -> dict:
    anfrage = urllib.request.Request(
        url, data=json.dumps(daten).encode(), headers={"Content-Type": "application/json"}
    )
    with _oeffne(anfrage, timeout) as antwort:
        return json.loads(antwort.read())


def _oeffne(anfrage, timeout: float):
    """Öffnet eine Verbindung zu Ollama, direkt und nie über einen Proxy."""
    try:
        return _OHNE_PROXY.open(anfrage, timeout=timeout)
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        url = anfrage if isinstance(anfrage, str) else anfrage.full_url
        basis = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(url))
        raise SystemExit(f"Ollama ist unter {basis} nicht erreichbar ({getattr(e, 'reason', e)}). "
                         "Bitte die Ollama-App öffnen oder 'ollama serve' starten.") from None


def mail_als_zustand(mail: dict, max_zeichen: int = 2500) -> dict:
    """Bringt eine aufbereitete Mail in die Form, die das Modell sieht."""
    zustand = {
        "absender": mail.get("von", ""),
        "betreff": mail.get("betreff", ""),
        "hat_abmeldelink_im_header": bool(mail.get("liste")),
        "anhaenge": mail.get("anhaenge", []),
        "text": (mail.get("text") or "")[:max_zeichen],
    }
    if mail.get("hinweise"):
        zustand["technische_hinweise"] = mail["hinweise"]
    return zustand


class Klassifizierer:
    def __init__(self, modell: str, backend: str, kategorien: dict | None = None,
                 basis_url: str = "http://localhost:11434", waechter: Waechter | None = None,
                 keep_alive: str = "60s"):
        _pruefe_host(basis_url)
        if backend not in ("entscheidung", "chat"):
            raise ValueError("backend muss 'entscheidung' oder 'chat' sein")
        self.modell = modell
        self.backend = backend
        self.kategorien = kategorien or STANDARD_KATEGORIEN
        self.basis_url = basis_url.rstrip("/")
        self.waechter = waechter or Waechter()
        self.keep_alive = keep_alive
        self.optionen = {"temperature": 0, "num_ctx": 4096, "num_thread": threads_fuer_ollama()}
        self._geladen = False

    def _modellgroesse(self) -> int:
        with _oeffne(f"{self.basis_url}/api/tags", 30) as a:
            for m in json.loads(a.read())["models"]:
                if m["name"] == self.modell or m["name"] == self.modell + ":latest":
                    return int(m["size"])
        raise SystemExit(f"Modell {self.modell} ist nicht installiert (ollama pull {self.modell}).")

    def _ist_schon_geladen(self) -> bool:
        with _oeffne(f"{self.basis_url}/api/ps", 30) as a:
            namen = {m["name"] for m in json.loads(a.read()).get("models", [])}
        return self.modell in namen or self.modell + ":latest" in namen

    def _vor_dem_laden(self) -> None:
        if self._geladen or self._ist_schon_geladen():
            self._geladen = True
            return
        # Bedarf: Gewichte + ca. 0,6 GB für Kontext und Laufzeit
        bedarf = self._modellgroesse() + int(0.6 * 2**30)
        start = time.monotonic()
        ok, text = self.waechter.darf_modell_laden(bedarf)
        if not ok:
            self.waechter.ausgabe(f"  [Wächter] Warte auf freien Speicher: {text}")
        while not ok:
            if time.monotonic() - start > self.waechter.max_warten_s:
                raise SystemExit(f"Abbruch, sonst wären weniger als 10 % RAM frei. {text}")
            time.sleep(10)
            ok, text = self.waechter.darf_modell_laden(bedarf)
        self._geladen = True

    def entlade(self) -> None:
        """Gibt den Speicher des Modells sofort frei."""
        try:
            _post(f"{self.basis_url}/api/generate", {"model": self.modell, "keep_alive": 0}, timeout=60)
        except (Exception, SystemExit):
            pass
        self._geladen = False

    def klassifiziere(self, mail: dict) -> Ergebnis:
        self._vor_dem_laden()
        self.waechter.warte_auf_luft()
        start = time.monotonic()
        if self.backend == "entscheidung":
            kat, sicher, frist, wk = self._entscheidung(mail)
        else:
            kat, sicher, frist, wk = self._chat(mail)
        dauer = time.monotonic() - start
        self.waechter.pause_nach(dauer)
        return Ergebnis(kat, sicher, frist, dauer, wk)

    # --- Entscheidungsmodell (nimble & Co., ungetestet) ---------------------
    def _entscheidung(self, mail: dict):
        antwort = _post(f"{self.basis_url}/v1/systemone", {
            "model": self.modell,
            "state": mail_als_zustand(mail),
            "keep_alive": self.keep_alive,
            "questions": {
                "kategorie": {
                    "type": "choice",
                    "instructions": "In welchen Ordner gehört diese E-Mail?",
                    "criteria": self.kategorien,
                },
                "frist": {"type": "noul", "instructions": FRIST_FRAGE},
            },
        })
        a = antwort["answers"]
        wk = a["kategorie"]["probabilities"]
        kat = a["kategorie"]["choice"]
        return kat, float(wk[kat]), float(a["frist"]["noul"]), wk

    # --- Chatmodell (qwen3 & Co.) -----------------------------------------
    def _chat(self, mail: dict):
        liste = "\n".join(f"- {k}: {v}" for k, v in self.kategorien.items())
        system = (
            "Du sortierst E-Mails in Ordner. Antworte nur mit JSON.\n"
            f"Ordner:\n{liste}\n\n"
            f"Feld 'frist': true, wenn gilt: {FRIST_FRAGE}"
        )
        schema = {
            "type": "object",
            "properties": {
                "kategorie": {"type": "string", "enum": list(self.kategorien)},
                "frist": {"type": "boolean"},
            },
            "required": ["kategorie", "frist"],
        }
        antwort = _post(f"{self.basis_url}/api/chat", {
            "model": self.modell,
            "stream": False,
            "think": False,
            "format": schema,
            "logprobs": True,
            "top_logprobs": 5,
            "keep_alive": self.keep_alive,
            "options": self.optionen,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(mail_als_zustand(mail), ensure_ascii=False)},
            ],
        })
        inhalt = json.loads(antwort["message"]["content"])
        kat = inhalt["kategorie"]
        sicher, frist = _sicherheit_aus_logprobs(antwort.get("logprobs") or [], kat, inhalt["frist"])
        return kat, sicher, frist, None


def _sicherheit_aus_logprobs(logprobs: list, kategorie: str, frist_wert: bool):
    """Wahrscheinlichkeit der Kategorie = Produkt der Token-Wahrscheinlichkeiten
    der Tokens, die den Kategorienamen bilden. Frist analog über das Token
    true/false. Ohne logprobs: (nan, 1.0/0.0)."""
    if not logprobs:
        return float("nan"), 1.0 if frist_wert else 0.0
    tokens = [t.get("token", "") for t in logprobs]
    text = "".join(tokens)
    marke = '"kategorie"'
    start_kat = text.find(kategorie, text.find(marke) + len(marke))
    sicher, frist = float("nan"), (1.0 if frist_wert else 0.0)
    pos = 0
    summe, gefunden = 0.0, False
    for t in logprobs:
        tok = t.get("token", "")
        ende = pos + len(tok)
        if start_kat >= 0 and ende > start_kat and pos < start_kat + len(kategorie):
            summe += t.get("logprob", 0.0)
            gefunden = True
        if tok.strip() in ("true", "false") and pos > text.find('"frist"') >= 0:
            p_wahr = 0.0
            for alt in t.get("top_logprobs", []) or [t]:
                if alt.get("token", "").strip() == "true":
                    p_wahr += math.exp(alt.get("logprob", -99))
            frist = p_wahr
        pos = ende
    if gefunden:
        sicher = math.exp(summe)
    return sicher, frist
