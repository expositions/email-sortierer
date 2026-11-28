# Entstehung: die Prompts

Dieses Projekt entstand in einer einzigen Sitzung mit Claude Code. Hier stehen meine Eingaben wörtlich und in Reihenfolge, Tippfehler inklusive. Nach jeder Eingabe steht kurz, was daraus wurde.

## 1. Auftrag

```text
Ich brauche einen Email SOrtierer. Ich will aber, dass du selbst meine Emails NIE anschaust. Es soll ein stark automatischer Prozess sein. Bitte analysiere, wie Mails sortiert werden können mit welchen Arbeitsschritten und entscheide pro Arbeitsschritt, ob er voll automatisiert, automatisiert mit menschlicher Abnahme oder nur mensclich bleiben sollte. 

Definiere vorher selbst 5 Kritierien, nach denen du die Arbeitsschritte einteilen kannst (voll automatisiert, automatisiert mit menschlicher Abnahme oder nur mensclich).

Letzten Endes sollten Arbeitsschritte wo möglich von lokaler KI erledigt werden. Nutze ollama für die Modelle und wähle aus der Modellliste zwei gute, passende Modelle aus. Lade sie runter und teste sie und wähle das beste aus.
```

Daraus entstanden die 5 Kriterien und die Einstufung der Arbeitsschritte ([ANALYSE.md](ANALYSE.md)), 48 erfundene Test-Mails und der Sortierer. Als erste Kandidaten wurden `nimble:9b` und `gemma4:e4b` geladen.

## 2. Während des ersten Modelltests

```text
nicht meinen lapotp überlasten!
```

Der Test wurde abgebrochen und das Modell entladen.

```text
10% freihalten an ressourcen
```

Daraus wurde der Ressourcen-Wächter (`ressourcen.py`). Beide Kandidaten brauchten rund 9,5 GB und hätten die Reserve gebrochen. Auf die Rückfrage, was stattdessen getestet werden soll, kamen diese Antworten:

```text
Nur installierte Modelle
Ja, löschen
```

Getestet wurden darauf `qwen3:4b-instruct` und `granite4:micro-h`; die großen Modelle wurden gelöscht ([MODELLTEST.md](MODELLTEST.md)).

## 3. Ergebnis

```text
Nachtest ist egal, ich will die auswirkung
```

Der Nachtest wurde abgebrochen. Stattdessen lief der Sortierer im Demo-Postfach durch, mit den gespeicherten Antworten des Modells. Daraus wurde der Test `testdaten/test_ablauf.py`.

```text
Bitte grafisch darstellen
```

Daraus entstand die Übersichtsgrafik ([docs/uebersicht.png](docs/uebersicht.png)).

## 4. Veröffentlichung

```text
Das hier bitte auch als Repo wie den Gilm-Generator
```

Das Repo wurde nach dem Vorbild von [kurzfilm-studio-demo](https://github.com/expositions/kurzfilm-studio-demo) aufgebaut.

```text
sprich mit der session vom film generator, bitte auch auf expostions mit der gleichen methode wie dort
```

Hochgeladen wurde wie beim Kurzfilm-Studio: über die GitHub-Weboberfläche im eigenen Browser, ohne Token.

```text
bitte auch meine ersten Prompt-Inputs ins Repo hinzügen
```

Daraus entstand diese Datei.
