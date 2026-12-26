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
- `texte.py`: Beschreibungen für die Suche in einer eigenen SQLite-Datei; `_texte_nachholen` ergänzt fehlende (50 je Abruf). Untertitel gibt die offizielle Schnittstelle nur dem Besitzer des Videos – deshalb keine Suche im gesprochenen Text.
- `kern.py`: Speicher, Dienste, Start am TV (`androidtv_remote`, `play_media` mit Link und `&t=`), Mitschreiben über die Cast-Entität desselben TV.
- Der TV meldet bei der YouTube-App keine Video-Kennung, nur Titel, Länge und Status. Deshalb `logik.passt` und `_andere_folge`. Springt der TV beim Start nicht zur Stelle, spult `_springen` einmal nach.
- `Sitzung.ziel` schützt die gespeicherte Stelle, solange der TV nach dem Start noch weiter vorn ist.
- Folgenlisten können Tausende Einträge haben: Während der Wiedergabe geht nur `SIGNAL_STELLE` (laufende Stelle) an die Karte, die ganze Ansicht (`SIGNAL_NEU`) nur bei echten Änderungen.
- `daten` liefert nur die Übersicht, `serie` ein Abo mit Folgen; `nr` zeigt der Karte, ob sie die Folgen neu holen muss. Fertige Ansichten liegen in `_voll`: Wer Folgen, Stand oder Filter eines Abos ändert, muss es dort herausnehmen.
- „Nacheinander“ (`_reihe`, nur im Arbeitsspeicher): `_reihe_pruefen` stellt kurz vor Schluss einen Wecker auf das Ende der Folge. Der TV wird dabei nie eingeschaltet. `Sitzung.vorher` verhindert, dass ein gleich langes voriges Video für die neue Folge gehalten wird.
- „Nacheinander“ auf diesem Gerät ist nur ein Link (`ytReihe`, `watch_videos?video_ids=`, höchstens 50, ohne Startstelle, keine Rückmeldung); für alle Abos liefert `offen_alle` die Folgen. Als `<a>` lassen, damit die YouTube-App aufgeht.
- „Vorherige/Nächste“ (`_d_wechseln`): ohne Reihe der Nachbar in der Liste des Abos (`_nachbar`), in der Reihe über `verlauf`. Die Titel der Nachbarn stehen nur in `ansicht`, nicht in `SIGNAL_STELLE`.
- Ausschalten und Lautstärke ruft die Karte direkt bei `media_player` auf (`tv.start`, `tv.ton`).
- `in_allen` (Haken „Mitspielen“) gilt für die Reihe über alle Abos, die große Zahl in der Übersicht und `alle_gesehen` mit `alle`.
- Automatisch aktualisiert wird im Abstand `daten["minuten"]`, mindestens `_mindestens()` (Tageskontingent). Ohne neue Videos bleiben `_voll` und die gespeicherte Datei unberührt.
- Eigene Listen (`daten["listen"]`) merken sich je Video Abo, Titel, Datum und Länge; der Stand kommt immer aus dem Abo (`_videos`).
- Warteschlange (`daten["schlange"]`): läuft als Reihe mit der Kennung `SCHLANGE` durch dieselbe Technik wie „Nacheinander“. Beim Wechsel auf „gesehen“ nimmt `_stand_setzen` das Video heraus, `schlange_weg` ist der Papierkorb. `_d_abspielen` beendet sie nicht, sondern schiebt das Video dazwischen.
- Videos ohne Abo liegen in `daten["einzeln"]`, aufgebaut wie ein Abo, aber nie in der Übersicht. Wo auch diese gemeint sind: `_quelle` und `_alle` statt `_serie` und `daten["serien"]`.
- Ziehen in der Warteschlange (`_ziehen`): solange `_zieht` gilt, zeichnet die Karte nichts neu.
- Eigene YouTube-Playlists: `konto.py` meldet am Google-Konto an (nur `youtube.readonly`). Client-Typ „Desktopanwendung“, denn Googles persönlicher Modus (ohne 7-Tage-Ablauf) bietet „Fernseher“ nicht an; die Zieladresse mit dem Code kopiert man von Hand in die Karte. Abrufe mit Konto nehmen das Token statt des Schlüssels. Alles dazu geht nur über Websocket-Befehle für Admins, denn es sind auch private Playlists. Zum Ändern (zusammenführen, löschen) bräuchte es das Recht `youtube` und eine neue Anmeldung.
- Kanäle holen beim Aktualisieren nur neue Videos (`neue_folgen`), die ganze Liste etwa alle 1–2 Wochen (`ganz_am`) – schont das Tageskontingent.
- Karte: gemeinsame peBs-Bausteine (Position, Speichern, Aktualisieren, ✕, Markieren) unverändert aus den anderen Karten übernehmen. Neue Funktionen in `_erklaerungen` zugeklappt beschreiben.
- Der YouTube-Schlüssel geht nur über den Websocket-Befehl `schluessel` (Admins) und liegt in einem eigenen Store.

## Öffentliches Repo

- Keine Schlüssel, Entitäten oder private Angaben des Nutzers in Code, Tests oder Commits.
