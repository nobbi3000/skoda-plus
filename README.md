# Škoda Plus für Home Assistant

Private Integration, die alle Daten und Fernbefehle der offiziellen
[MyŠkoda Public API](https://public.api.connect.skoda-auto.cz/docs) nutzt.
Sie steht in keiner Verbindung zu Škoda Auto und kann neben der offiziellen
Home-Assistant-Integration laufen.

## Installation

1. HACS > Benutzerdefinierte Repositories: dieses Repository als *Integration* hinzufügen
2. **Škoda Plus** herunterladen und Home Assistant neu starten
3. In der MyŠkoda-App unter **Profil > Smart Home** einen eigenen API-Schlüssel erstellen
4. Einstellungen > Geräte & Dienste > Integration hinzufügen > **Škoda Plus**

## Was es gibt

- **Laden:** Batteriestand, Reichweite, Leistung, Restzeit, Fehlerursache, Kabel und Verriegelung,
  Ladegrenze, Lademodus, Ladestrom, Laden starten und stoppen
- **Ladeprofile:** Ladegrenze, Mindestladung, Ladestrom, Entriegelung, Ladezeiten, Abfahrtstimer
- **Klima:** starten, stoppen, Temperatur, Scheibenheizung, Aktion `skoda_plus.start_climate`
- **Abfahrtszeiten:** Aktion `skoda_plus.set_departure_timer` (Uhrzeit, Wochentage oder einmalig)
- **Fahrzeug:** Schloss, Türen, Fenster, Hauben, Licht, Bewegung, Parkposition und Adresse, Bild
- **Diagnose:** API-Kontingent, Ablauf des Schlüssels, Alter der Daten, neue unbekannte API-Felder

Angelegt wird nur, was das Fahrzeug meldet.

## Kontingent

Škoda begrenzt die Abfragen pro Stunde und Fahrzeug, geteilt mit allen anderen Programmen.
Eine Aktualisierung kostet eine Abfrage. Standard sind 15 Minuten, beim Laden und Klimatisieren 10.
Wird das Kontingent knapp, fragt die Integration seltener ab und hält eine Reserve für Befehle frei.
Das Ändern eines Ladeprofils kann zwei Abfragen kosten, weil das Profil vorher neu gelesen wird.

## Grenzen

- Die API bietet kein Ver- und Entriegeln, keine Fahrten, keine Serviceintervalle und keine Innentemperatur.
- Die Standheizung wird nur angezeigt. Der Start braucht die S-PIN und ist nicht eingebaut.
- Ein angenommener Befehl ist noch nicht ausgeführt. Der echte Zustand folgt mit der nächsten Abfrage.
