"""Beschreibungen der Videos für die Suche – in einer eigenen SQLite-Datei, weil sie für den normalen Speicher zu groß
sind. Alle Methoden blockieren und laufen deshalb über ``async_add_executor_job``. Die Datei lässt sich jederzeit neu
aufbauen: Fehlende Beschreibungen holt der Kern nach.
"""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import unicodedata
import zlib

MAX_AUSZUEGE = 300


class _Tabelle(dict):
    """Je Zeichen nur einmal umrechnen – ``translate`` ist damit auch bei Tausenden Texten schnell."""

    def __missing__(self, code: int) -> str:
        klein = unicodedata.normalize("NFD", chr(code))[0].lower()[0]
        self[code] = klein
        return klein


_TABELLE = _Tabelle()


def suchform(text: str) -> str:
    """Kleinbuchstaben ohne Akzente, Zeichen für Zeichen – Fundstellen passen so auch im Original."""
    return unicodedata.normalize("NFC", text).translate(_TABELLE)


def auszug(text: str, wort: str) -> str:
    """Kurzes Stück um die Fundstelle."""
    text = unicodedata.normalize("NFC", text)
    ort = suchform(text).find(wort)
    if ort < 0:
        return ""
    ab, bis = max(0, ort - 50), min(len(text), ort + len(wort) + 80)
    return f"{'… ' if ab else ''}{' '.join(text[ab:bis].split())}{' …' if bis < len(text) else ''}"


class Beschreibungen:
    def __init__(self, pfad: str) -> None:
        self._pfad = pfad

    def _auf(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._pfad, timeout=30)
        db.execute("PRAGMA journal_mode=WAL")  # Suchen und Nachladen stören sich nicht
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("CREATE TABLE IF NOT EXISTS texte (id TEXT PRIMARY KEY, text BLOB NOT NULL, such TEXT NOT NULL)")
        return db

    def merken(self, texte: dict[str, str]) -> None:
        with closing(self._auf()) as db, db:
            db.executemany("INSERT OR REPLACE INTO texte VALUES (?, ?, ?)",
                           [(i, zlib.compress(t.encode()), suchform(t)) for i, t in texte.items()])

    def fehlende(self, ids: Iterable[str]) -> list[str]:
        ids = list(ids)
        with closing(self._auf()) as db:
            da = {z[0] for z in db.execute("SELECT id FROM texte WHERE id IN (SELECT value FROM json_each(?))",
                                           (json.dumps(ids),))}
        return [i for i in ids if i not in da]

    def weg(self, ids: Iterable[str]) -> None:
        with closing(self._auf()) as db, db:
            db.execute("DELETE FROM texte WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(list(ids)),))

    def suchen(self, titel: dict[str, str], suche: str) -> dict[str, str]:
        """Videos, in denen jedes Wort im Titel oder in der Beschreibung steht, aber nicht alle im Titel (die findet die
        Karte selbst). Wert: Auszug aus der Beschreibung. ``titel``: Kennung → Titel der durchsuchten Videos."""
        worte = suchform(suche).split()
        if not worte:
            return {}
        titel = {i: suchform(t) for i, t in titel.items()}
        liste = json.dumps(list(titel))
        with closing(self._auf()) as db:
            je_wort = [{z[0] for z in db.execute(
                "SELECT id FROM texte WHERE id IN (SELECT value FROM json_each(?)) AND instr(such, ?)", (liste, w))}
                for w in worte]
            treffer: dict[str, str] = {}
            for i, t in titel.items():
                fehlt = [n for n, w in enumerate(worte) if w not in t]
                if not fehlt or any(i not in je_wort[n] for n in fehlt):
                    continue
                treffer[i] = ""
                if len(treffer) <= MAX_AUSZUEGE:
                    blob = db.execute("SELECT text FROM texte WHERE id = ?", (i,)).fetchone()[0]
                    treffer[i] = auszug(zlib.decompress(blob).decode(), worte[fehlt[0]])
        return treffer

    def loeschen(self) -> None:
        for ende in ("", "-wal", "-shm"):
            Path(self._pfad + ende).unlink(missing_ok=True)
