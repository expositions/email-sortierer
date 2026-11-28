# Modelltest

## Rahmen

- Rechner: Apple M5, 16 GB RAM. Zum Testzeitpunkt waren nur 4–6 GB RAM frei
  (7,5 GB Swap belegt). Mit 10 % Reserve (1,6 GB) passt also ein Modell bis ca. 3 GB.
- Testdaten: 48 **erfundene** Mails (`testdaten/testmails.jsonl`), je 6 pro Kategorie, auf
  Deutsch und Englisch. Dabei sind auch schwere Fälle: Phishing im Bank-Look, ein
  Chef-Betrug, Werbung der eigenen Bank und eine Systemnachricht, die nach Rechnung klingt.
  Nach dem Test wurden alle Absender-Domains durch reservierte `.example`-Domains ersetzt
  (z. B. `stadtwerke-nordheim.example` statt `.de`, `freemail.example` statt großer
  Freemail-Anbieter), damit keine Adresse einer echten Person oder Firma im Repository steht.
  Die gespeicherten Modellantworten stammen noch aus dem Lauf mit den alten Domains;
  mit den neuen Domains ist das Modell **nicht nachgetestet**.
- Jedes Modell lief allein. Danach wurde es entladen, und der Ressourcen-Wächter war aktiv.

## Auswahl der Kandidaten

Zuerst gewählt waren `nimble:9b` (ein Entscheidungsmodell mit echten Wahrscheinlichkeiten)
und `gemma4:e4b`. Beide brauchen geladen rund 9,5 GB und hätten die 10-%-Reserve auf
diesem Rechner gebrochen. Deshalb wurden sie wieder gelöscht, ohne getestet zu werden.
Auf deinen Wunsch traten danach nur schon installierte Modelle an:

| Modell | Größe | Art |
|--------|-------|-----|
| `qwen3:4b-instruct` | 2,5 GB | allgemeines Chatmodell, mehrsprachig |
| `granite4:micro-h` | 1,9 GB | kleines Unternehmensmodell von IBM |

Beide liefen mit JSON-Schema-Ausgabe. Die Sicherheit wurde aus den Token-Wahrscheinlichkeiten
berechnet, nicht vom Modell selbst geschätzt.

## Ergebnis (Runde 1)

| | qwen3:4b-instruct | granite4:micro-h |
|---|---|---|
| Kategorie richtig | **47 / 48 (98 %)** | 27 / 48 (56 %) |
| Frist richtig (Fähnchen nur in Kategorien, wo Fristen zählen)¹ | **44 / 48 (92 %)** | 41 / 48 (85 %) |
| Zeit pro Mail (Median) | **0,8 s** | 1,3 s |
| Bei Schwelle 0,9 automatisch einsortiert | 85 % | 65 % |
| … davon falsch | 1 | 13 |
| Niedrigster freier RAM während des Tests | 11 % | 15 % |

¹ So zählt auch `modelltest.py`. Der Wert `frist_genauigkeit` in
`testdaten/modelltest_ergebnis.json` (0,79 für qwen3, also 38 / 48) stammt aus einer früheren
Zählweise, die die rohe Antwort des Modells ohne diese Einschränkung bewertet hat.

granite4 schob fast alles in „Verträge/Ämter“ und ist damit unbrauchbar.

**Gewählt: `qwen3:4b-instruct`.**

## Verbleibende Schwäche von qwen3

Mail Nr. 47 („Ihr Postfach ist voll – melden Sie sich mit Ihrem Passwort an“) hielt qwen3
mit 99,6 % Sicherheit für eine Systemnachricht. Bei hoher Sicherheit wäre sie also ohne
Rückfrage nach „Benachrichtigungen“ verschoben worden. Die Folgen sind nach den Kriterien
gering: Die Mail wird weder gelöscht noch geöffnet und liegt danach sogar außerhalb des
Posteingangs. Trotzdem heißt das: **Die Sicherheit des Modells ist keine Garantie.**
Deshalb verschieben nur Kategorien mit geringem Risiko automatisch.

Gegenmaßnahme: Die Beschreibungen von „Benachrichtigungen“ und „Verdacht“ wurden geschärft
(„fordert nie zur Eingabe von Passwort oder Zahlung auf“). **Nicht nachgetestet**: Den
Nachtest hat der Wächter angehalten, weil zu wenig RAM frei war. Danach wurde er auf deinen
Wunsch abgebrochen. Ob die Schärfung bei Nr. 47 hilft, ist also offen. Prüfen lässt es sich so:

```bash
python3 modelltest.py qwen3:4b-instruct=chat
```

## Auswirkung auf die 48 Test-Mails

Durchgespielt mit `sortierer.py` im Demo-Postfach und den gespeicherten Antworten von qwen3:

| Was passiert | Anzahl | Mails |
|---|---|---|
| Ohne Rückfrage verschoben (Newsletter, Werbung, Benachrichtigungen) | 18 (38 %) | davon 1 falsch: Phishing Nr. 47 in „Benachrichtigungen“ |
| Bleibt im Posteingang (persönlich) | 6 (12 %) | alle richtig |
| Wartet auf Abnahme | 24 (50 %) | 23 wegen Risiko-Kategorie, 1 wegen Sicherheit 83 % |
| Frist-Fähnchen gesetzt | 13 | 10 berechtigt, 3 zu viel (Nr. 5, 21, 22). Ohne Fähnchen blieb nur die erfundene „24-Stunden-Frist“ der Phishing-Mail Nr. 43 – das ist gewollt |

Bei der Abnahme waren alle 24 Vorschläge richtig. Das Abnehmen ist also ein einziges Enter.
Jede Korrektur kann zur Absender-Regel werden. Danach landen Mails dieses Absenders
automatisch im richtigen Ordner und bekommen trotzdem ein Frist-Fähnchen, wenn nötig.
Das wurde im Demo-Postfach geprüft.
