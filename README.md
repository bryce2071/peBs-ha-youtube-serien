# peBs YouTube-Serien

YouTube-Kanäle und Playlists in Home Assistant der Reihe nach als Serie schauen: Link einfügen, die Liste beginnt mit der ältesten Folge, ein Tipp startet sie am Fernseher. Beim nächsten Mal geht es mit „Weiterschauen“ an derselben Stelle weiter.

## Was die Karte kann

- **Übersicht:** alle Abos in einer Liste mit dem Bild des neuesten Videos und der Zahl nicht gesehener Folgen, mit Suche und Sortierung (A–Z, neuestes Video, zuletzt hinzugefügt)
- **Neue Videos:** Anzahl und Gesamtdauer aller nicht gesehenen Videos oben in der Übersicht, ohne Abos mit ausgeschaltetem „Mitspielen“
- **Warteschlange:** eigenes „Als Nächstes“, das auf allen Geräten gleich ist und erhalten bleibt, wenn zwischendurch ein anderes Video läuft; Reihenfolge durch Ziehen, Gesehenes und Entferntes lässt sich zurückholen, Videos ohne Abo per Link
- **Playlists von YouTube:** eigene Playlists des verbundenen Google-Kontos von A–Z mit Suche, vermutlich doppelte finden (nur lesen, nur für Administratoren)
- **Nacheinander abspielen:** alle offenen Folgen eines Abos oder aller Abos, die älteste zuerst; wahlweise am Fernseher oder auf diesem Gerät (dort höchstens 50 auf einmal, ohne Abhaken)
- **Fernbedienung:** vorherige und nächste Folge, Pause, Lautstärke (auch über eine Soundbar) und Fernseher ausschalten
- **Dauer und Restdauer** bei jeder Folge
- **Standardansicht:** wählbar, ob ein Abo mit „Offen“, „Alle“ oder „Gesehen“ aufgeht
- **Blättern:** im Abo direkt zum vorherigen oder nächsten der Liste; zurück geht es an die Stelle, an der man die Liste verlassen hat
- **Aktualisieren:** alle Abos oder nur eines; bei Kanälen werden nur neue Videos geholt; von selbst im einstellbaren Abstand in Minuten, mit Anzeige des letzten Zeitpunkts
- **Alle als gesehen markieren:** je Abo oder für alle außer denen mit ausgeschaltetem „Mitspielen“ (im Abo auch umgekehrt), 10 Minuten lang rückgängig zu machen
- **Alle Folgen:** Offenes und Gesehenes zusammen in der eingestellten Reihenfolge, Nichtgesehenes farbig und mit „Neu“ markiert
- **Suchen:** im Abo nach Wörtern in Titel und Beschreibung, mit Fundstelle
- **Eigene Listen:** einzelne oder mehrere Videos in selbst angelegte Listen legen; sie gibt es nur in Home Assistant; beim Hinzufügen von A–Z mit Suche
- **Weiterschauen:** nächste oder angefangene Folge am Fernseher starten, auch wenn er noch aus ist
- **Stelle merken:** wird alle 15 Sekunden mitgeschrieben; zu Ende gesehene Folgen werden abgehakt
- **Mit der Fernbedienung gestartete Folgen** werden an Titel und Länge erkannt
- **Sortieren:** je Serie „Älteste zuerst“ oder „Neueste zuerst“, bei Playlists auch deren eigene Reihenfolge
- **Serie zuschneiden:** Startfolge wählen, einzelne Folgen, Shorts oder Titel mit bestimmten Wörtern auslassen
- **Auf diesem Gerät:** Folge an der gespeicherten Stelle in der YouTube-App des Handys öffnen

## Voraussetzungen

- Ein Fernseher mit Android TV oder Google TV, eingebunden über **Android TV Remote** (starten) und **Google Cast** (Stelle lesen)
- Ein eigener kostenloser Schlüssel für die **YouTube Data API v3**; die Anleitung steht in den Einstellungen der Karte

## Einrichten

1. Repository im Marketplace als Integration hinzufügen, herunterladen, Home Assistant neu starten.
2. Einstellungen → Geräte & Dienste → Integration hinzufügen → „peBs YouTube-Serien“.
3. Karte `custom:pebs-youtube-serien-karte` auf ein Dashboard legen. Sie wird automatisch geladen.
4. In der Karte über das Zahnrad Schlüssel, Serie und Fernseher eintragen.

## Automationen

- `button.pebs_youtube_serien_weiterschauen` startet die nächste Folge der zuletzt geschauten Serie.
- `sensor.pebs_youtube_serien_naechste_folge` zeigt ihren Titel.
- Aktionen: `abspielen`, `nacheinander`, `wechseln`, `warteschlange`, `serie_hinzufuegen`, `serie_aendern`, `serie_entfernen`, `folge_aendern`, `liste_anlegen`, `liste_aendern`, `liste_entfernen`, `liste_videos`, `aktualisieren`, `alle_gesehen`, `einstellungen`.

## Grenzen

- Die Stelle vom Handy kommt noch nicht von selbst zurück; sie lässt sich bei der Folge eintragen.
- Es werden keine Videos oder Tonspuren heruntergeladen. Abgespielt wird immer in der YouTube-App.
- Der Schlüssel liegt nur im Speicher von Home Assistant und wird nirgends wieder angezeigt.
