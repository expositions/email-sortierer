# E-Mail-Sortierer – Analyse der Arbeitsschritte

## Grundregel vorab (gilt für jeden Schritt)

**Kein Mail-Inhalt verlässt den Rechner.** Alle KI-Schritte laufen über Ollama auf
`localhost`. Der Sortierer verweigert den Start, wenn eine andere Adresse eingestellt ist.
Claude (der Assistent, der dieses Werkzeug gebaut hat) hat keine einzige echte Mail gesehen:
Entwicklung und Modelltest liefen ausschließlich mit erfundenen Test-Mails
(`testdaten/testmails.jsonl`). Der Befehl `sortierer.py lauf` gibt nur Zählwerte aus,
nie Absender oder Betreffzeilen.

## Die 5 Kriterien

Jeder Arbeitsschritt wird nach diesen fünf Fragen bewertet.

| # | Kriterium | Frage | „grün“ (spricht für Automatik) | „rot“ (spricht für Mensch) |
|---|-----------|-------|-------------------------------|----------------------------|
| K1 | **Umkehrbarkeit** | Lässt sich ein Fehler mit einem Handgriff rückgängig machen? | Verschieben, Markieren, Lesen | Löschen, Senden, Klick auf fremde Links |
| K2 | **Fehlerfolgen** | Was kostet es, wenn der Schritt falsch läuft? | Ein Newsletter landet im falschen Ordner | Eine Mahnung oder Frist wird übersehen |
| K3 | **Entscheidbarkeit** | Gibt es klare Signale (Header, Regeln) oder eine messbare Modellsicherheit? | Eindeutige Header, Sicherheit ≥ Schwelle | Mehrdeutig, Sicherheit niedrig, kein Signal |
| K4 | **Außenwirkung** | Bemerkt eine andere Person oder ein fremder Server etwas davon? | Bleibt im eigenen Postfach | Antwort, Weiterleitung, Abmelde-Link, Lesebestätigung |
| K5 | **Persönliches Urteil** | Braucht es deine Werte, Beziehungen oder Prioritäten? | Reine Zuordnung nach Art der Mail | „Ist mir das wichtig?“, „Was antworte ich?“ |

### Entscheidungsregel

- **Voll automatisiert**: K1, K2, K4 und K5 grün, und K3 grün (oder der Schritt *entscheidet*
  nichts, sondern rechnet nur).
- **Automatisiert mit menschlicher Abnahme**: K4 grün, aber K2 oder K3 rot (die Maschine macht
  einen Vorschlag, du bestätigst mit einem Tastendruck), oder der Schritt ändert dauerhaft das
  Verhalten des Systems (neue Regel).
- **Nur menschlich**: K4 rot, oder K1 rot bei mittleren bis hohen Fehlerfolgen, oder K5 rot.

## Die Arbeitsschritte

| # | Arbeitsschritt | K1 | K2 | K3 | K4 | K5 | Einstufung | Wer erledigt es |
|---|----------------|----|----|----|----|----|-----------|-----------------|
| 1 | Ziele und Kategorien festlegen (Ordnerstruktur, was ist dir wichtig) | grün | rot | rot | grün | **rot** | **Nur menschlich** | Du, einmalig (`konfig.json`, Vorlage liegt bei) |
| 2 | Zugang einrichten (IMAP-Server, App-Passwort) | grün | rot | grün | **rot** | grün | **Nur menschlich** | Du, einmalig (Passwort nur im macOS-Schlüsselbund) |
| 3 | Neue Mails abrufen (nur lesend, ohne „gelesen“-Markierung) | grün | grün | grün | grün | grün | **Voll automatisiert** | Skript |
| 4 | Aufbereiten: Header lesen, HTML zu Text, kürzen, Anhänge nur als Namen | grün | grün | grün | grün | grün | **Voll automatisiert** | Skript |
| 5 | Feste Regeln anwenden (Absender/Domain → Kategorie) | grün | grün | grün | grün | grün | **Voll automatisiert** | Skript |
| 6 | Kategorie und Sicherheit bestimmen | grün | grün | grün | grün | grün | **Voll automatisiert** (rechnet nur, handelt nicht) | Lokale KI |
| 7 | Fristen und Dringlichkeit erkennen, Mail mit Fähnchen markieren | grün | grün | rot | grün | grün | **Voll automatisiert** – ein falsches Fähnchen kostet nichts | Lokale KI |
| 8a | Verschieben in Ordner mit **geringem Risiko** (Newsletter, Werbung, Benachrichtigungen) bei hoher Sicherheit | grün | grün | grün | grün | grün | **Voll automatisiert** | Skript + KI |
| 8b | Verschieben bei **niedriger Sicherheit**, egal welche Kategorie | grün | grün | **rot** | grün | grün | **Mit Abnahme** | KI schlägt vor, du bestätigst (`pruefen`) |
| 8c | Verschieben in Ordner mit **hohem Risiko** (Finanzen, Verträge/Ämter, Termine/Reisen) | grün | **rot** | grün | grün | grün | **Mit Abnahme** | KI schlägt vor, du bestätigst |
| 8d | Verdacht auf Spam/Phishing in Quarantäne-Ordner | grün | **rot** | rot | grün | grün | **Mit Abnahme** | KI schlägt vor, du bestätigst |
| 8e | Persönliche Mails (von echten Menschen) | grün | rot | grün | grün | **rot** | **Bleibt im Posteingang** – nichts wird bewegt | Du |
| 9 | Aus deinen Korrekturen neue Absender-Regeln lernen | grün | rot | grün | grün | grün | **Mit Abnahme** – ändert dauerhaft das Verhalten | Skript schlägt vor, du bestätigst |
| 10 | Bericht (nur Zählwerte: wie viele wohin, wie viele offen) | grün | grün | grün | grün | grün | **Voll automatisiert** | Skript |
| 11 | Schwellwerte und Kategorien nachjustieren | grün | rot | rot | grün | rot | **Mit Abnahme** – Skript liefert Zahlen, du entscheidest | Du, gelegentlich |
| 12 | Löschen / Papierkorb leeren | **rot** | rot | – | grün | rot | **Nur menschlich** – das Skript löscht nie | Du |
| 13 | Antworten, Weiterleiten | **rot** | rot | – | **rot** | **rot** | **Nur menschlich** | Du |
| 14 | Newsletter abbestellen | **rot** | grün | grün | **rot** | rot | **Nur menschlich** – ein Klick auf den Abmelde-Link bestätigt dem Absender deine Adresse | Du (der Bericht nennt nur die Anzahl der Newsletter) |

## Was daraus im Werkzeug wird

- `sortierer.py lauf` erledigt alle grünen Schritte (3–8a, 10) ohne Rückfrage und legt alle
  Abnahme-Fälle (8b–8d) in eine lokale Warteschlange. Diese Mails bleiben bis zu deiner
  Entscheidung unverändert im Posteingang.
- `sortierer.py pruefen` zeigt dir die Warteschlange. Mit Enter nimmst du alle Vorschläge an,
  mit einer Nummer korrigierst du einzelne. Bei Korrekturen fragt es, ob es daraus eine
  feste Regel machen soll (Schritt 9).
- Das Skript kennt die Befehle Löschen, Senden und Antworten nicht. Es verschiebt nur und setzt
  Fähnchen.

Das Ergebnis des Modelltests steht in [MODELLTEST.md](MODELLTEST.md).
