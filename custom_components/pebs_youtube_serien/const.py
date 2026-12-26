"""Konstanten für peBs YouTube-Serien."""

from __future__ import annotations

DOMAIN = "pebs_youtube_serien"
NAME = "peBs YouTube-Serien"
VERSION = "1.13.1"

SPEICHER_SCHLUESSEL = f"{DOMAIN}.daten"
SPEICHER_ZUGANG = f"{DOMAIN}.zugang"  # YouTube-Schlüssel – getrennt von den Daten, nie in der Ansicht
SPEICHER_PLAYLISTS = f"{DOMAIN}.playlists"  # eigene Playlists bei YouTube, auch private
SPEICHER_VERSION = 1

STATIC_URL = "/pebs_youtube_serien_dateien"
KARTE_DATEI = "pebs-youtube-serien-karte.js"
KARTE_URL = f"{STATIC_URL}/{KARTE_DATEI}?v={VERSION}"

SIGNAL_NEU = f"{DOMAIN}_neu"
SIGNAL_STELLE = f"{DOMAIN}_stelle"  # nur die laufende Stelle hat sich geändert
WS_DATEN = f"{DOMAIN}/daten"  # Übersicht aller Abos, ohne Folgenlisten
WS_SERIE = f"{DOMAIN}/serie"  # ein Abo mit allen Folgen
WS_LISTE = f"{DOMAIN}/liste"  # eine eigene Liste mit ihren Videos
WS_SUCHE = f"{DOMAIN}/suche"  # Suche in den Beschreibungen eines Abos
WS_ABO = f"{DOMAIN}/abonnieren"
WS_PLAYLISTS = f"{DOMAIN}/playlists"  # eigene Playlists bei YouTube, nur für Administratoren
WS_PLAYLIST = f"{DOMAIN}/playlist"  # eine davon mit ihren Videos
WS_KONTO = f"{DOMAIN}/konto"  # Google-Konto verbinden, Playlists holen, trennen
WS_SCHLUESSEL = f"{DOMAIN}/schluessel"  # bewusst kein Dienst: Dienstaufrufe stehen im Ereignisverlauf

DIENST_ABSPIELEN = "abspielen"
DIENST_AKTUALISIEREN = "aktualisieren"
DIENST_ALLE_GESEHEN = "alle_gesehen"
DIENST_EINSTELLUNGEN = "einstellungen"
DIENST_FOLGE_AENDERN = "folge_aendern"
DIENST_LISTE_AENDERN = "liste_aendern"
DIENST_LISTE_ANLEGEN = "liste_anlegen"
DIENST_LISTE_ENTFERNEN = "liste_entfernen"
DIENST_LISTE_VIDEOS = "liste_videos"
DIENST_NACHEINANDER = "nacheinander"
DIENST_SCHLANGE = "warteschlange"
DIENST_SERIE_AENDERN = "serie_aendern"
DIENST_SERIE_ENTFERNEN = "serie_entfernen"
DIENST_SERIE_HINZUFUEGEN = "serie_hinzufuegen"
DIENST_WECHSELN = "wechseln"
DIENSTE = (DIENST_ABSPIELEN, DIENST_AKTUALISIEREN, DIENST_ALLE_GESEHEN, DIENST_EINSTELLUNGEN,
           DIENST_FOLGE_AENDERN, DIENST_LISTE_AENDERN, DIENST_LISTE_ANLEGEN, DIENST_LISTE_ENTFERNEN,
           DIENST_LISTE_VIDEOS, DIENST_NACHEINANDER, DIENST_SCHLANGE, DIENST_SERIE_AENDERN, DIENST_SERIE_ENTFERNEN,
           DIENST_SERIE_HINZUFUEGEN, DIENST_WECHSELN)

API_URL = "https://www.googleapis.com/youtube/v3"
GOOGLE_URL = "https://oauth2.googleapis.com"
GOOGLE_ANMELDEN = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_ZURUECK = "http://127.0.0.1:43110"  # dort läuft nichts: Man kopiert die Adresse der leeren Seite in die Karte
GOOGLE_RECHT = "https://www.googleapis.com/auth/youtube.readonly"  # nur lesen
PLAYLISTS_STUNDEN = 24  # so oft werden die eigenen Playlists von selbst geholt
AKTUALISIEREN_MINUTEN = 720  # Vorgabe; einstellbar in der Karte
WIEDERHOLEN_MINUTEN = 30  # nach einem Fehler frühestens dann noch einmal
ABRUFE_AM_TAG = 8000  # davon 10.000 frei; der Rest bleibt für ganze Listen und den Knopf
FILTER = ("offen", "alle", "gesehen")
GANZ_NEU_TAGE = 7  # so oft (je Abo bis zu 6 Tage versetzt) wird die ganze Liste statt nur der neuen Videos geholt
GLEICHZEITIG = 4  # so viele Abos werden gleichzeitig geholt
RUECKGAENGIG_MINUTEN = 10
SCHLANGE = "schlange"  # Kennung der Warteschlange bei „Nacheinander“
SCHLANGE_HOECHSTENS = 200  # ebenso viele Einträge merkt sich „Zuletzt gesehen und entfernt“
EINZELN = "einzeln"  # Videos der Warteschlange, die in keinem Abo stehen
TEXTE_DATEI = f"{DOMAIN}_texte.db"  # Beschreibungen der Videos, nur für die Suche
TEXTE_START_SEKUNDEN = 90  # Beschreibungen erst nachholen, wenn Home Assistant fertig gestartet ist
TAKT_SEKUNDEN = 15  # so oft wird die Stelle am TV mitgeschrieben
GERAET_HOECHSTENS = 50  # so viele Videos nimmt YouTube in einem Link „nacheinander“ an
REIHE_ENDE_SEKUNDEN = 12  # so kurz vor Schluss gilt ein Abbruch am TV als Ende der Folge
REIHE_GEDULD_SEKUNDEN = 90  # so lange darf der TV etwas anderes zeigen, bevor „Nacheinander“ endet
START_WARTEN_SEKUNDEN = 25  # so lange darf der TV zum Einschalten brauchen
