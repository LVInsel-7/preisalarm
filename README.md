# Preiswächter

Prüft alle 5 Minuten die Kurse auf **MEXC** und schickt eine Push-Nachricht über die App **ntfy** aufs iPhone, wenn eine Preiszone erreicht oder eine prozentuale Bewegung überschritten wird.

## Alarme ändern

Die Datei [`alarme.txt`](alarme.txt) öffnen, auf den Stift (✏️) tippen, ändern und „Commit changes“ drücken. Eine Regel pro Zeile:

```
BTCUSDT: +0.5% in 10min        steigt um 0,5 % innerhalb von 10 Minuten
ETHUSDT: -2% in 30min          fällt um 2 % innerhalb von 30 Minuten
SOLUSDT: ±5% in 60min          bewegt sich um 5 % in eine beliebige Richtung
ETHUSDT: unter 1450            Kurs fällt unter 1450
BTCUSDT: über 100000           Kurs steigt über 100000
BTCUSDT: zwischen 90000 und 92000
```

Zeilen mit `#` am Anfang sind ausgeschaltet. Das Symbol ist das Handelspaar wie auf MEXC (z. B. `BTCUSDT`).

## Wann kommt eine Nachricht?

- **Zone:** einmal, wenn der Kurs in die Zone hineinläuft. Erst wenn er sie verlässt und wieder hineinläuft, kommt die nächste.
- **Bewegung:** einmal pro Bewegung. Danach ist die Regel für die gleiche Zeitspanne still, damit du nicht zugespammt wirst.

## Test-Push

**Actions → Preiswächter → Run workflow**, Haken bei „Test-Push“ setzen, starten.

## Einmalige Einrichtung

Settings → Secrets and variables → Actions → **New repository secret**: Name `NTFY_TOPIC`, Wert = dein ntfy-Kanalname.

## Alarm-App (iPhone)

Die Seite in `docs/` ist eine kleine App zum Anzeigen, Anlegen, Ändern, Ein-/Ausschalten und Löschen der Alarme:
**https://lvinsel-7.github.io/preisalarm/**

In Safari öffnen → Teilen → „Zum Home-Bildschirm“. Beim ersten Öffnen fragt sie nach einem GitHub-Zugangsschlüssel (nur Lese-/Schreibrecht auf dieses Projekt), der nur auf dem Gerät gespeichert wird.
