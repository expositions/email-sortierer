# E-Mail-Sortierer

*Sorts your IMAP inbox with a local AI model (Ollama) – no mail content ever leaves your computer. (German UI)*

Der Sortierer holt neue Mails per IMAP und lässt eine lokale KI entscheiden, wohin sie gehören. Was harmlos ist, sortiert er selbst. Was teuer werden kann, wenn es falsch läuft, legt er dir zur Abnahme vor. Alles, was andere Menschen bemerken würden, bleibt bei dir.

![Übersicht: Einstufung der Arbeitsschritte, Auswirkung auf 48 Test-Mails, Modellvergleich](docs/uebersicht.png)

- **Voll automatisch:** abrufen, aufbereiten, feste Regeln anwenden, KI-Einstufung, Frist-Fähnchen setzen und Newsletter, Werbung sowie Benachrichtigungen verschieben.
- **Mit Abnahme:** unsichere Fälle; Finanzen, Verträge/Ämter und Termine/Reisen; Spam- und Phishing-Verdacht; neu gelernte Absender-Regeln.
- **Nur menschlich:** Kategorien festlegen, Zugangsdaten, persönliche Mails, Löschen, Antworten und Newsletter abbestellen. Das Programm kann diese Dinge gar nicht.

Wie die Einstufung zustande kommt (5 Kriterien, 14 Arbeitsschritte), steht in [ANALYSE.md](ANALYSE.md). Welches Modell warum gewählt wurde, steht in [MODELLTEST.md](MODELLTEST.md). Mit welchen Prompts das Projekt entstanden ist, steht in [PROMPTS.md](PROMPTS.md).

## Schnellstart

### Von Hand

1. Python 3.10 oder neuer und Ollama installieren (macOS mit [Homebrew](https://brew.sh)):
   ```bash
   brew install python ollama
   brew services start ollama      # oder die Ollama-App starten
   ```
2. Modell laden (2,5 GB):
   ```bash
   ollama pull qwen3:4b-instruct
   ```
3. Repository holen und die Tests laufen lassen (brauchen weder Postfach noch Modell):
   ```bash
   git clone https://github.com/expositions/email-sortierer.git ~/Code/email-sortierer
   cd ~/Code/email-sortierer
   python3 -m unittest discover -s testdaten
   ```
4. Zugang einrichten und einen Trockenlauf machen (siehe unten).

### Mit Claude Code

Alternativ erledigt [Claude Code](https://claude.com/claude-code) die Schritte 1 bis 3 für dich. Füge diese Anweisung in Claude Code ein. Es prüft und installiert alles Nötige und schaut dabei nie in deine Mails:

```text
Richte mir bitte den E-Mail-Sortierer ein (https://github.com/expositions/email-sortierer):
1. Prüfe, ob Python 3.10 oder neuer und Ollama installiert sind. Fehlt etwas, sag mir was, und installiere es nach meinem OK (macOS: Homebrew).
2. Lade das Modell mit: ollama pull qwen3:4b-instruct
3. Klone das Repository nach ~/Code/email-sortierer und führe dort die Tests aus: python3 -m unittest discover -s testdaten
4. Sag mir zum Schluss, mit welchem Befehl ich meinen Mailzugang selbst einrichte. Frag mich nicht nach meinem Passwort und lies keine meiner Mails.
```

### Zugang einrichten

Den Zugang richtest du selbst ein. Das Passwort landet nur im macOS-Schlüsselbund:

```bash
python3 sortierer.py einrichten
python3 sortierer.py lauf --trocken
```

`lauf --trocken` zählt nur und ändert nichts im Postfach. Die Ausgabe sieht etwa so aus (Zahlen aus dem Demo-Postfach mit den 48 Test-Mails und den gespeicherten Antworten von qwen3):

```text
Trockenlauf (nichts geändert): 48 neue Mails in … s
     6  bleibt: persoenlich
    13  fähnchen gesetzt (Frist erkannt)
     6  verschoben: benachrichtigungen
     6  verschoben: newsletter
     6  verschoben: werbung
     1  warteschlange: benachrichtigungen
     6  warteschlange: finanzen
     ...
Warten auf deine Abnahme: 0  →  python3 sortierer.py pruefen
```

„verschoben“ heißt im Trockenlauf: würde verschoben. Die Warteschlange füllt erst ein echter `lauf`.

### Ausprobieren ohne Postfach

Mit `--demo` arbeitet der Sortierer auf einem Ordner mit erfundenen Test-Mails statt auf deinem Postfach. Dafür muss Ollama mit dem Modell laufen:

```bash
python3 testdaten/erzeuge_demo.py /tmp/demo-postfach
python3 sortierer.py --konfig konfig.beispiel.json --demo /tmp/demo-postfach lauf
python3 sortierer.py --konfig konfig.beispiel.json --demo /tmp/demo-postfach pruefen
```

Die Mails liegen danach als `.eml`-Dateien in Unterordnern wie `/tmp/demo-postfach/Sortiert/Werbung`.

## Voraussetzungen

- macOS (Passwort im Schlüsselbund, Zeitplan über launchd)
- Python ≥ 3.10, keine weiteren Pakete
- [Ollama](https://ollama.com) mit `qwen3:4b-instruct` (2,5 GB)
- Ein IMAP-Postfach, dessen Server `MOVE` beherrscht (z. B. Dovecot-basierte Anbieter); am besten mit App-Passwort.
  IMAP ist das Protokoll, mit dem Mailprogramme auf ein Postfach zugreifen. `MOVE` ist der IMAP-Befehl, der eine Mail in einen anderen Ordner verschiebt. Ein App-Passwort ist ein eigenes Passwort nur für dieses Programm, das du beim Mail-Anbieter anlegst und jederzeit widerrufen kannst.

Getestet wurde mit Python 3.11 und 3.15 unter macOS. Python 3.10 sollte laufen, ist aber nicht getestet.

## Benutzen

| Befehl | Was passiert | Wer sieht Mail-Inhalte |
|---|---|---|
| `python3 sortierer.py lauf --trocken` | zählt nur, ändert nichts | niemand, Ausgabe nur Zahlen |
| `python3 sortierer.py lauf` | sortiert neue Mails | niemand, Ausgabe nur Zahlen |
| `python3 sortierer.py pruefen` | Vorschläge abnehmen oder korrigieren | du |
| `python3 sortierer.py regeln` | gelernte Absender-Regeln anzeigen oder löschen | du |
| `python3 sortierer.py bericht` | Zahlen und Tipps zum Nachjustieren | niemand, nur Zahlen |
| `python3 sortierer.py zeitplan` | alle 30 Minuten automatisch, mit niedriger Priorität | – |

In `pruefen` übernimmt Enter alle Vorschläge. `3 werbung` ändert Nr. 3, `3,5 b` lässt Nr. 3 und 5 im Posteingang. `*` markiert eine von dir geänderte Zeile, `⚑` eine Mail mit erkannter Frist. Nach einer Korrektur fragt das Programm, ob daraus eine feste Regel werden soll.

Für alle Befehle gelten zwei Optionen, die vor dem Befehl stehen:

- `--konfig PFAD`: andere Konfigurationsdatei (Standard: `konfig.json` neben `sortierer.py`)
- `--demo ORDNER`: Ordner mit `.eml`-Dateien statt des echten Postfachs

`python3 sortierer.py regeln --loeschen @example.org` löscht eine Regel. `python3 sortierer.py --help` zeigt alle Befehle mit Beispielen.

## Konfiguration

`einrichten` legt `konfig.json` aus der Vorlage `konfig.beispiel.json` an. Kategorien, Ordnernamen und was automatisch laufen darf, stellst du dort ein. Der Sortierer prüft die Datei beim Start und nennt das fehlerhafte Feld.

| Schlüssel | Bedeutung | Standard |
|---|---|---|
| `imap.server`, `imap.port`, `imap.benutzer` | Zugang zum Postfach (das Passwort steht nicht hier, sondern im Schlüsselbund) | Pflicht, Port 993 |
| `imap.posteingang` | Ordner, der sortiert wird | `INBOX` |
| `ki.modell` | Ollama-Modell | `qwen3:4b-instruct` |
| `ki.backend` | `chat` (getestet) oder `entscheidung` (für Entscheidungsmodelle, ungetestet) | `chat` |
| `ki.ollama_url` | Adresse von Ollama; nur `localhost`, `127.0.0.1` oder `::1` sind erlaubt | `http://localhost:11434` |
| `schwelle` | Mindest-Sicherheit (0 bis 1), ab der `auto`-Kategorien ohne Rückfrage verschoben werden | 0,9 |
| `frist_schwelle` | Ab dieser Wahrscheinlichkeit (0 bis 1) bekommt eine Mail ein Frist-Fähnchen | 0,5 |
| `frist_kategorien` | Nur in diesen Kategorien werden Frist-Fähnchen gesetzt | persönlich, Finanzen, Verträge/Ämter, Termine/Reisen |
| `erster_lauf_tage` | Der erste Lauf schaut so viele Tage zurück | 14 |
| `max_mails_pro_lauf` | Höchstens so viele Mails pro Lauf; der Rest kommt beim nächsten Lauf dran | 200 |
| `ordner_praefix` | Oberordner für alle Zielordner | `Sortiert` |
| `kategorien.NAME.ordner` | Zielordner unter dem Präfix (`null` = keiner) | – |
| `kategorien.NAME.modus` | `auto`, `pruefen` oder `posteingang` (siehe unten) | – |
| `kategorien.NAME.beschreibung` | Text, nach dem die KI einsortiert; schärfen, wenn sie oft danebenliegt | – |

Pro Kategorie gibt es drei Modi:

- `"modus": "auto"`: Bei Sicherheit ≥ `schwelle` wird die Mail ohne Rückfrage verschoben.
- `"modus": "pruefen"`: Die Mail wird immer erst nach deiner Abnahme verschoben.
- `"modus": "posteingang"`: Die Mail bleibt im Posteingang.

Lässt sich die Sicherheit nicht berechnen, landet die Mail immer zur Abnahme in der Warteschlange.

## Schonung des Rechners

Der Sortierer versucht, mindestens **10 %** des Rechners freizuhalten. Er prüft das vor dem Laden des Modells und vor jeder Mail, nicht während die KI rechnet:

- Ein Modell wird nur geladen, wenn danach noch 10 % des Arbeitsspeichers (RAM) frei bleiben. Sonst wartet der Sortierer bis zu 10 Minuten und bricht dann ab.
- Vor jeder Mail wartet er, bis 10 % RAM frei sind und die CPU-Last unter 90 % liegt.
- Ollama bekommt höchstens 90 % der Kerne (im Backend `chat`). Nach jeder Mail folgt eine kurze Pause, damit die GPU mindestens 10 % der Zeit frei bleibt.
- Nach dem Lauf wird das Modell sofort entladen.

## Testen ohne echtes Postfach

`testdaten/testmails.jsonl` enthält 48 erfundene Mails mit Soll-Kategorie. Alle Absender-Domains enden auf `.example`, einer Endung, die für Beispiele reserviert ist und niemandem gehört. Die Tests spielen den ganzen Ablauf in einem Demo-Postfach durch: lauf, Abnahme, Regel lernen und IMAP mit einem nachgebauten Server. Dazu kommen Fehlerfälle (Verschieben scheitert, Ollama nicht erreichbar, kaputte Konfiguration) und die Datenschutz-Zusagen (kein Proxy, kein Löschen, sparsame Datenbank). Statt eines geladenen Modells nutzen sie die gespeicherten Antworten aus dem Modelltest:

```bash
python3 -m unittest discover -s testdaten
```

Ein eigenes Modell vergleichen (lädt das Modell, der Wächter ist aktiv). Das Ergebnis landet in `testdaten/modelltest_ergebnis.json`; Einträge anderer Modelle bleiben erhalten:

```bash
python3 modelltest.py qwen3:4b-instruct=chat
```

## Grenzen

- **Die KI irrt sich manchmal mit hoher Sicherheit.** Im Modelltest hielt qwen3 eine Phishing-Mail mit 99,6 % Sicherheit für eine Benachrichtigung; sie wäre ohne Rückfrage nach „Benachrichtigungen“ verschoben worden (Details in [MODELLTEST.md](MODELLTEST.md)). Spam- und Phishing-Verdacht wird also nicht garantiert erkannt. Verschoben wird nie gelöscht, die Mail bleibt im Postfach.
- Getestet wurde nur mit erfundenen Mails, einem nachgebauten IMAP-Server und gespeicherten Modellantworten. Ein Lauf gegen einen echten Mail-Server ist nicht Teil der Tests.
- Nur macOS (Schlüsselbund, `vm_stat`, launchd) und nur IMAP-Server mit `MOVE`.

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
SECURITY.md            wie man Sicherheitslücken meldet
```

## Datenschutz und Sicherheit

**Was die KI sieht:** Absender, Betreff, die ersten 2.500 Zeichen des Textes, die Namen der Anhänge (nicht ihren Inhalt) und technische Hinweise aus den Kopfzeilen (z. B. „Absenderprüfung fehlgeschlagen“).

**Wohin das geht:** nur an Ollama auf deinem Rechner.

- Der Sortierer schickt Mail-Inhalte nur an Ollama auf `localhost` und verweigert den Start bei jeder anderen Adresse. Ein eingestellter Proxy (`HTTP_PROXY` oder Systemeinstellung) wird dabei bewusst übergangen, damit nichts über ihn hinausgeht.
- Mails werden mit `BODY.PEEK` gelesen und bleiben dadurch ungelesen. Verschoben wird nur mit IMAP `MOVE`. Kann der Server das nicht, bricht der Sortierer ab, statt zu kopieren und zu löschen.
- Löschen, Senden, Antworten und das Anklicken von Links gibt es im Code nicht. Auch beim Abmelden vom Server benutzt der Sortierer kein `CLOSE`, das Mails endgültig entfernen würde, die ein anderes Mailprogramm als gelöscht markiert hat.
- Das Passwort steht nur im macOS-Schlüsselbund und wird dabei nicht als Programm-Argument übergeben.

**Was gespeichert wird:** alles nur auf deinem Rechner, im Ordner `daten/` neben dem Programm (mit `--demo` im Demo-Ordner). Ältere Einträge räumt der Sortierer bei jedem Start selbst weg.

| Datei | Inhalt | Wie lange |
|---|---|---|
| `daten/sortierer.db`, offene Vorschläge | Absender-Adresse und -Name, Betreff, Vorschlag, Sicherheit | bis du in `pruefen` entscheidest |
| `daten/sortierer.db`, entschiedene Vorschläge | Absender-Adresse (für Regel-Vorschläge), Kategorie, deine Entscheidung; Name und Betreff werden nach der Entscheidung gelöscht | 180 Tage nach dem Lauf |
| `daten/sortierer.db`, bearbeitete Mails | interne Nummer (UID) der Mail, Kategorie, Sicherheit, Aktion, Zeit; kein Absender, kein Betreff | 180 Tage nach dem Lauf |
| `daten/sortierer.db`, Regeln | Absender-Adresse oder Domain und Kategorie | bis du sie löschst |
| `daten/lauf.log` (nur mit `zeitplan`) | Zählwerte und Fehlermeldungen der automatischen Läufe | bis du sie löschst |
| `konfig.json` | Server und Benutzername, kein Passwort | bis du sie löschst |

Datenbank und Protokoll bekommen die Rechte 600 (nur du), `konfig.json` ebenso, wenn `einrichten` sie schreibt; `daten/` wird mit 700 angelegt. `konfig.json` und `daten/` stehen in `.gitignore`. Alles zurücksetzen: den Ordner `daten/` löschen.

Du betreibst den Sortierer selbst und bist damit für die Daten in deinem Postfach verantwortlich. Entwickelt und getestet wurde ausschließlich mit erfundenen Mails.

## Deinstallieren

```bash
launchctl unload ~/Library/LaunchAgents/local.email-sortierer.plist   # nur wenn du zeitplan benutzt hast
rm ~/Library/LaunchAgents/local.email-sortierer.plist
security delete-generic-password -s email-sortierer -a DEINE@ADRESSE   # Passwort aus dem Schlüsselbund
rm -r ~/Code/email-sortierer                                          # Programm, konfig.json und daten/
ollama rm qwen3:4b-instruct                                           # Modell, falls nicht mehr gebraucht
```

Die Ordner unter `Sortiert` in deinem Postfach bleiben bestehen. Willst du die Mails zurück im Posteingang, verschiebst du sie in deinem Mailprogramm.

## Fehler melden

Fehler und Wünsche bitte als [GitHub-Issue](https://github.com/expositions/email-sortierer/issues). **Keine echten Mails, Betreffzeilen, Absender, `konfig.json` oder ungeprüften Auszüge aus `daten/lauf.log` hineinkopieren.** Sicherheitslücken bitte nicht öffentlich melden, sondern wie in [SECURITY.md](SECURITY.md) beschrieben.

## Lizenz

MIT – siehe [LICENSE](LICENSE).

Der Sortierer braucht nur die Standardbibliothek von Python (PSF-Lizenz). Ollama und das Modell sind nicht Teil dieses Repositorys und stehen unter eigenen Lizenzen:

| Bestandteil | Lizenz |
|---|---|
| [Ollama](https://github.com/ollama/ollama) | MIT |
| [Qwen3-4B-Instruct](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) (`qwen3:4b-instruct`) | Apache 2.0 (`ollama show qwen3:4b-instruct --license`) |

Wer ein anderes Modell einträgt, prüft dessen Lizenz selbst.
