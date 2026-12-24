# Hinweise für Claude

## Versionsnummern und Releases

- Jede Änderung an `custom_components/` bekommt eine neue Nummer `x.y.z` (Fehler → z, Funktion → y, Umstellung → x), gleich in `manifest.json`, `const.py` und `frontend/pebs-youtube-serien-karte.js`.
- Nach dem Push auf `main` legt die Action „Release“ Tag und Release an; die Commit-Texte werden die Release-Notes (Betreff „x.y.z: Was ist neu“). Tags und Releases nicht von Hand anlegen.
- Installieren: auf das Release warten, im Marketplace `update_information` und `download`, dann Home Assistant neu starten (vorher prüfen, ob ein Update oder Backup läuft).

## Prüfen

- `python -m pytest -q tests` (ohne Home Assistant, Attrappen in `tests/conftest.py`), `node --check` für die Karte.

## Aufbau

- `logik.py`: reine Logik – Links, Folgen, nächste Folge, `Sitzung` (Wiedergabe verfolgen).
- `quellen.py`: YouTube Data API v3. Bewusst nur die offizielle Schnittstelle, kein Auslesen der Webseite und kein Herunterladen von Ton oder Video (YouTube-Bedingungen).
- `kern.py`: Speicher, Dienste, Start am TV (`androidtv_remote`, `play_media` mit Link und `&t=`), Mitschreiben über die Cast-Entität desselben TV.
- Der TV meldet bei der YouTube-App keine Video-Kennung, nur Titel, Länge und Status. Deshalb `logik.passt` und `_andere_folge`. Springt der TV beim Start nicht zur Stelle, spult `_springen` einmal nach.
- `Sitzung.ziel` schützt die gespeicherte Stelle, solange der TV nach dem Start noch weiter vorn ist.
- Folgenlisten können Tausende Einträge haben: Während der Wiedergabe geht nur `SIGNAL_STELLE` (laufende Stelle) an die Karte, die ganze Ansicht (`SIGNAL_NEU`) nur bei echten Änderungen.
- Karte: gemeinsame peBs-Bausteine (Position, Speichern, Aktualisieren, ✕, Markieren) unverändert aus den anderen Karten übernehmen. Neue Funktionen in `_erklaerungen` zugeklappt beschreiben.
- Der YouTube-Schlüssel geht nur über den Websocket-Befehl `schluessel` (Admins) und liegt in einem eigenen Store.

## Öffentliches Repo

- Keine Schlüssel, Entitäten oder private Angaben des Nutzers in Code, Tests oder Commits.
