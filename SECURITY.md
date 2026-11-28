# Sicherheitslücken melden

Der E-Mail-Sortierer hat Zugriff auf dein Postfach. Wenn du eine Lücke findest, durch die Mail-Inhalte den Rechner verlassen, Mails gelöscht oder Zugangsdaten offengelegt werden könnten, melde sie bitte **nicht** als öffentliches Issue.

So meldest du sie vertraulich:

1. Im Repository auf GitHub den Reiter **Security** öffnen.
2. **Report a vulnerability** wählen und die Lücke beschreiben.

Bitte keine echten Mails, Passwörter oder Inhalte aus `konfig.json` und `daten/` mitschicken. Ein Beispiel mit erfundenen Daten (wie in `testdaten/testmails.jsonl`) reicht.

## Unterstützte Version

Es gibt keine Versionsnummern. Unterstützt wird nur der aktuelle Stand des Zweigs `main`.

## Was als Sicherheitslücke zählt

- Mail-Inhalte gehen an einen anderen Rechner als `localhost`.
- Das Programm löscht Mails, sendet oder beantwortet sie oder öffnet Links.
- Das Passwort taucht außerhalb des macOS-Schlüsselbunds auf (Datei, Protokoll, Prozessliste).
- Dateien in `daten/` sind für andere Benutzer des Rechners lesbar.
