"""Paket: Versionsnummern gleich, Dienste angemeldet und übersetzt, Karte vorhanden."""

import json
import re

from conftest import PAKET
import yaml

KARTE = PAKET / "frontend" / "pebs-youtube-serien-karte.js"


def test_versionen_gleich():
    manifest = json.loads((PAKET / "manifest.json").read_text())["version"]
    const = re.search(r'^VERSION = "([^"]+)"', (PAKET / "const.py").read_text(), re.M).group(1)
    js = re.search(r'const VERSION = "([^"]+)"', KARTE.read_text()).group(1)
    assert manifest == const == js


def test_dienste_angemeldet_und_uebersetzt():
    dienste = yaml.safe_load((PAKET / "services.yaml").read_text())
    const = (PAKET / "const.py").read_text()
    angemeldet = set(re.findall(r'^DIENST_\w+ = "(\w+)"', const, re.M))
    assert angemeldet == set(dienste)
    liste = re.search(r"^DIENSTE = \((.*?)\)", const, re.M | re.S).group(1)
    for name in re.findall(r"^(DIENST_\w+) = ", const, re.M):
        assert name in liste, name
    for sprache in ("de", "en"):
        t = json.loads((PAKET / "translations" / f"{sprache}.json").read_text())
        for name, inhalt in dienste.items():
            assert name in t["services"], (sprache, name)
            for feld in ((inhalt or {}).get("fields") or {}):
                assert feld in t["services"][name]["fields"], (sprache, name, feld)


def test_uebersetzungen_gleiche_schluessel():
    def schluessel(d, p=""):
        aus = set()
        for k, v in d.items():
            aus.add(p + k)
            if isinstance(v, dict):
                aus |= schluessel(v, p + k + ".")
        return aus

    de = json.loads((PAKET / "translations" / "de.json").read_text())
    en = json.loads((PAKET / "translations" / "en.json").read_text())
    assert schluessel(de) == schluessel(en)


def test_uebersetzungen_ohne_platzhalter_und_adressen():
    def texte(x):
        if isinstance(x, dict):
            for v in x.values():
                yield from texte(v)
        elif isinstance(x, str):
            yield x

    for sprache in ("de", "en"):
        t = json.loads((PAKET / "translations" / f"{sprache}.json").read_text())
        for s in texte(t):
            assert not re.findall(r"\{[^}]*\}", s), s
            assert "http" not in s, s


def test_auswahllisten_uebersetzt():
    dienste = yaml.safe_load((PAKET / "services.yaml").read_text())
    for sprache in ("de", "en"):
        t = json.loads((PAKET / "translations" / f"{sprache}.json").read_text())
        for inhalt in dienste.values():
            for feld in ((inhalt or {}).get("fields") or {}).values():
                sel = (feld.get("selector") or {}).get("select")
                if sel and sel.get("translation_key"):
                    assert set(sel["options"]) <= set(t["selector"][sel["translation_key"]]["options"])


def test_karte_angemeldet():
    text = KARTE.read_text()
    assert 'customElements.define("pebs-youtube-serien-karte"' in text
    assert 'name: "peBs YouTube-Serien"' in text
    for baustein in ("class PebsSpeichern", "class PebsAktualisieren", "class PebsLeeren", "class PebsMarkieren",
                     "class PebsPosition"):
        assert baustein in text, baustein


