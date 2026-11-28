# E-Mail-Sortierer

*Sorts your IMAP inbox with a local AI model (Ollama) – no mail content ever leaves your computer. (German UI)*

Der Sortierer holt neue Mails per IMAP und lässt eine lokale KI entscheiden, wohin sie gehören. Was harmlos ist, sortiert er selbst. Was teuer werden kann, wenn es falsch läuft, legt er dir zur Abnahme vor. Alles, was andere Menschen bemerken würden, bleibt bei dir.

![Übersicht: Einstufung der Arbeitsschritte, Auswirkung auf 48 Test-Mails, Modellvergleich](docs/uebersicht.png)

- **Voll automatisch:** abrufen, aufbereiten, feste Regeln anwenden, KI-Einstufung, Frist-Fähnchen setzen und Newsletter, Werbung sowie Benachrichtigungen verschieben.
- **Mit Abnahme:** unsichere Fälle; Finanzen, Verträge/Ämter und Termine/Reisen; Spam- und Phishing-Verdacht; neu gelernte Absender-Regeln.
- **Nur menschlich:** Kategorien festlegen, Zugangsdaten, persönliche Mails, Löschen, Antworten und Newsletter abbestellen. Das Programm kann diese Dinge gar nicht.

Wie die Einstufung zustande kommt (5 Kriterien, 14 Arbeitsschritte), steht in [ANALYSE.md](ANALYSE.md). Welches Modell warum gewählt wurde, steht in [MODELLTEST.md](MODELLTEST.md). Mit welchen Prompts das Projekt entstanden ist, steht in [PROMPTS.md](PROMPTS.md).

## Schnellstart

Du brauchst nur Claude Code. Füge diese Anweisung in Claude Code ein. Es prüft und installiert alles Nötige und schaut dabei nie in deine Mails:

```text
Richte mir bitte den E-Mail-Sortierer ein (https://github.com/expositions/email-sortierer):
1. Prüfe, ob Python 3.10 oder neuer und Ollama installiert sind. Fehlt etwas, sag mir was, und installiere es nach meinem OK (macOS: Homebrew).
2. Lade das Modell mit: ollama pull qwen3:4b-instruct
3. Klone das Repository nach ~/Code/email-sortierer und führe dort die Tests aus: python3 -m unittest discover -s testdaten
4. Sag mir zum Schluss, mit welchem Befehl ich meinen Mailzugang selbst einrichte. Frag mich nicht nach meinem Passwort und lies keine meiner Mails.
```

Danach richtest du den Zugang selbst ein. Das Passwort landet nur im macOS-Schlüsselbund:

```bash
python3 sortierer.py einrichten
```

## Voraussetzungen

- macOS (Passwort im Schlüsselbund, Zeitplan über launchd)
- Python ≥ 3.10, keine weiteren Pakete
- [Ollama](https://ollama.com) mit `qwen3:4b-instruct` (2,5 GB)
- Ein IMAP-Postfach, dessen Server `MOVE` beherrscht (z. B. Dovecot-basierte Anbieter); am besten mit App-Passwort

## Benutzen

| Befehl | Was passiert | Wer sieht Mail-Inhalte |
|---|---|---|
| `python3 sortierer.py lauf --trocken` | zählt nur, ändert nichts | niemand, Ausgabe nur Zahlen |
| `python3 sortierer.py lauf` | sortiert neue Mails | niemand, Ausgabe nur Zahlen |
| `python3 sortierer.py pruefen` | Vorschläge abnehmen oder korrigieren | du |
| `python3 sortierer.py regeln` | gelernte Absender-Regeln anzeigen oder löschen | du |
| `python3 sortierer.py bericht` | Zahlen und Tipps zum Nachjustieren | niemand, nur Zahlen |
| `python3 sortierer.py zeitplan` | alle 30 Minuten automatisch, mit niedriger Priorität | – |

In `pruefen` übernimmt Enter alle Vorschläge. `3 werbung` ändert Nr. 3, `3,5 b` lässt Nr. 3 und 5 im Posteingang. Nach einer Korrektur fragt das Programm, ob daraus eine feste Regel werden soll.

Kategorien, Ordnernamen und was automatisch laufen darf, stellst du in `konfig.json` ein. Pro Kategorie gibt es drei Modi:

- `"modus": "auto"`: Bei Sicherheit ≥ `schwelle` (Standard 0,9) wird die Mail ohne Rückfrage verschoben.
- `"modus": "pruefen"`: Die Mail wird immer erst nach deiner Abnahme verschoben.
- `"modus": "posteingang"`: Die Mail bleibt im Posteingang.

## Schonung des Rechners

Der Sortierer hält mindestens **10 %** des Rechners frei:

- Ein Modell wird nur geladen, wenn danach noch 10 % RAM frei bleiben. Sonst wartet der Sortierer bis zu 10 Minuten und bricht dann ab.
- Vor jeder Mail wartet er, bis 10 % RAM frei sind und die CPU-Last unter 90 % liegt.
- Ollama bekommt höchstens 90 % der Kerne. Nach jeder Mail folgt eine kurze Pause, damit die GPU mindestens 10 % der Zeit frei bleibt.
- Nach dem Lauf wird das Modell sofort entladen.

## Testen ohne echtes Postfach

`testdaten/testmails.jsonl` enthält 48 erfundene Mails mit Soll-Kategorie. Die Tests spielen den ganzen Ablauf in einem Demo-Postfach durch: lauf, Abnahme, Regel lernen und IMAP mit einem nachgebauten Server. Statt eines geladenen Modells nutzen sie die gespeicherten Antworten aus dem Modelltest:

```bash
python3 -m unittest discover -s testdaten
```

Ein eigenes Modell vergleichen (lädt das Modell, der Wächter ist aktiv):

```bash
python3 modelltest.py qwen3:4b-instruct=chat
```

## Projektaufbau

```
sortierer.py           Befehle einrichten, lauf, pruefen, regeln, bericht, zeitplan
klassifizierer.py      Anfragen an Ollama (nur localhost), Sicherheit aus Token-Wahrscheinlichkeiten
postfach.py            IMAP und Demo-Postfach, Aufbereitung der Mails
ressourcen.py          Wächter für die 10-%-Reserve
konfig.beispiel.json   Vorlage für konfig.json
modelltest.py          Modellvergleich auf den Test-Mails
ANALYSE.md             Kriterien und Einstufung der Arbeitsschritte
MODELLTEST.md          Ergebnisse des Modellvergleichs
PROMPTS.md             die Prompts, mit denen das Projekt entstanden ist
docs/                  Übersichtsgrafik (HTML und PNG)
testdaten/             erfundene Test-Mails, Testergebnisse, Tests, Demo-Generator
```

## Datenschutz und Sicherheit

- Der Sortierer schickt Mail-Inhalte nur an Ollama auf `localhost` und verweigert den Start bei jeder anderen Adresse.
- Mails werden mit `BODY.PEEK` gelesen und bleiben dadurch ungelesen. Verschoben wird nur mit IMAP `MOVE`. Kann der Server das nicht, bricht der Sortierer ab, statt zu kopieren und zu löschen.
- Löschen, Senden, Antworten und das Anklicken von Links gibt es im Code nicht.
- Das Passwort steht nur im macOS-Schlüsselbund und wird dabei nicht als Programm-Argument übergeben.
- Der lokale Zustand (`daten/sortierer.db`, mit Absender und Betreff der offenen Vorschläge) ist nur für dich lesbar (Rechte 600). `konfig.json` und `daten/` stehen in `.gitignore`.
- Entwickelt und getestet wurde ausschließlich mit erfundenen Mails.

## Lizenz

MIT – siehe [LICENSE](LICENSE). Ollama und die Modelle stehen unter ihren eigenen Lizenzen und sind nicht Teil dieses Repositorys.
