"""Konstanten für peBs YouTube-Serien."""

from __future__ import annotations

DOMAIN = "pebs_youtube_serien"
NAME = "peBs YouTube-Serien"
VERSION = "1.2.0"

SPEICHER_SCHLUESSEL = f"{DOMAIN}.daten"
SPEICHER_ZUGANG = f"{DOMAIN}.zugang"  # YouTube-Schlüssel – getrennt von den Daten, nie in der Ansicht
SPEICHER_VERSION = 1

STATIC_URL = "/pebs_youtube_serien_dateien"
KARTE_DATEI = "pebs-youtube-serien-karte.js"
KARTE_URL = f"{STATIC_URL}/{KARTE_DATEI}?v={VERSION}"

SIGNAL_NEU = f"{DOMAIN}_neu"
SIGNAL_STELLE = f"{DOMAIN}_stelle"  # nur die laufende Stelle hat sich geändert
WS_DATEN = f"{DOMAIN}/daten"  # Übersicht aller Abos, ohne Folgenlisten
WS_SERIE = f"{DOMAIN}/serie"  # ein Abo mit allen Folgen
WS_ABO = f"{DOMAIN}/abonnieren"
WS_SCHLUESSEL = f"{DOMAIN}/schluessel"  # bewusst kein Dienst: Dienstaufrufe stehen im Ereignisverlauf

DIENST_ABSPIELEN = "abspielen"
DIENST_AKTUALISIEREN = "aktualisieren"
DIENST_ALLE_GESEHEN = "alle_gesehen"
DIENST_EINSTELLUNGEN = "einstellungen"
DIENST_FOLGE_AENDERN = "folge_aendern"
DIENST_SERIE_AENDERN = "serie_aendern"
DIENST_SERIE_ENTFERNEN = "serie_entfernen"
DIENST_SERIE_HINZUFUEGEN = "serie_hinzufuegen"
DIENSTE = (DIENST_ABSPIELEN, DIENST_AKTUALISIEREN, DIENST_ALLE_GESEHEN, DIENST_EINSTELLUNGEN,
           DIENST_FOLGE_AENDERN, DIENST_SERIE_AENDERN, DIENST_SERIE_ENTFERNEN, DIENST_SERIE_HINZUFUEGEN)

API_URL = "https://www.googleapis.com/youtube/v3"
AKTUALISIEREN_STUNDEN = 12
GANZ_NEU_TAGE = 7  # so oft (je Abo bis zu 6 Tage versetzt) wird die ganze Liste statt nur der neuen Videos geholt
GLEICHZEITIG = 4  # so viele Abos werden gleichzeitig geholt
RUECKGAENGIG_MINUTEN = 10
TAKT_SEKUNDEN = 15  # so oft wird die Stelle am TV mitgeschrieben
START_WARTEN_SEKUNDEN = 25  # so lange darf der TV zum Einschalten brauchen
