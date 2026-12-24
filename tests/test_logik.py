import pytest

from custom_components.pebs_youtube_serien import logik
from custom_components.pebs_youtube_serien.logik import Sitzung, TvStand


@pytest.mark.parametrize(("link", "soll"), [
    ("https://youtube.com/@roadhousebus?si=p-FR4-x", ("handle", "@roadhousebus")),
    ("www.youtube.com/@roadhousebus/videos", ("handle", "@roadhousebus")),
    ("@roadhousebus", ("handle", "@roadhousebus")),
    ("https://youtu.be/ACT7nwvTJmM?si=x", ("video", "ACT7nwvTJmM")),
    ("https://www.youtube.com/watch?v=ACT7nwvTJmM&t=20s", ("video", "ACT7nwvTJmM")),
    ("https://www.youtube.com/watch?v=ACT7nwvTJmM&list=PLMLr14TXbYg97khau96", ("playlist", "PLMLr14TXbYg97khau96")),
    ("https://www.youtube.com/playlist?list=PLMLr14TXbYg97khau96", ("playlist", "PLMLr14TXbYg97khau96")),
    ("https://www.youtube.com/channel/UCjVmw1BTBSGe5fwlsB_ZdIg", ("kanal", "UCjVmw1BTBSGe5fwlsB_ZdIg")),
    ("https://evil.example/@roadhousebus", None), ("https://youtube.com.evil.example/@x1", None), ("", None),
])
def test_links(link, soll):
    assert logik.link_lesen(link) == soll


def test_zeiten():
    assert logik.dauer_sekunden("PT1H2M3S") == 3723
    assert logik.dauer_sekunden("P0D") == 0
    assert logik.zeit_lesen("12:34") == 754
    assert logik.zeit_lesen("1:02:03") == 3723
    assert logik.zeit_lesen("abc") is None


def folge(n, **mehr):
    return {"id": f"video___{n:03d}", "titel": f"Folge {n}", "original": f"Episode {n}", "datum": f"2023-01-{n:02d}",
            "dauer": 1200 + n, "short": False, **mehr}


def serie(**mehr):
    return {"id": "s", "link": "@x1", "folgen": [folge(n) for n in range(1, 8)], "stand": {}, **mehr}


def test_naechste_folge():
    s = serie(start_ab="video___003", ohne_worte=["Folge 5"])
    a = logik.serie_ansicht(s)
    assert (a["naechste"], a["anzahl"]) == ("video___003", 4)
    assert a["folgen"][2]["nr"] == 1
    s["stand"]["video___003"] = {"gesehen": True, "zeit": "2026-01-01"}
    s["stand"]["video___004"] = {"stelle": 300, "zeit": "2026-01-02"}
    assert logik.serie_ansicht(s)["naechste"] == "video___004"
    s["stand"]["video___004"] = {"gesehen": True, "zeit": "2026-01-03"}
    assert logik.serie_ansicht(s)["naechste"] == "video___006"  # 5 ausgelassen
    s["stand"]["video___005"] = {"uebersprungen": False}  # von Hand wieder aufgenommen
    assert logik.serie_ansicht(s)["naechste"] == "video___005"


def test_erkennen():
    f = folge(1)
    assert logik.passt(f, TvStand("playing", "Episode 1", 1201.4, 0, "YouTube"))
    assert not logik.passt(f, TvStand("playing", "Etwas anderes", 1201.4, 0, "YouTube"))
    assert logik.passt(f, TvStand("playing", "Übersetzter Titel", 1201.4, 0, "YouTube"), gestartet=True)
    assert not logik.passt(f, TvStand("playing", "Episode 1", 900, 0, "YouTube"))


def test_sitzung_bis_zum_ende():
    s = Sitzung("s", "f", 1200)
    assert s.melden(TvStand("playing", stelle=100), 1000)
    assert s.stelle == 100 and not s.fertig
    assert s.melden(TvStand("playing", stelle=1145), 1015)
    assert s.fertig
    assert not s.melden(TvStand("playing", stelle=0), 1030)  # beginnt am Ende von vorn: bleibt gesehen


def test_stelle_wird_beim_start_nicht_ueberschrieben():
    s = Sitzung("s", "f", 1200, ziel=600, selbst=True)
    assert not s.melden(TvStand("playing", stelle=1), 1000)
    assert not s.melden(TvStand("playing", stelle=6), 1005)
    assert s.springen_noetig()
    assert s.melden(TvStand("playing", stelle=601), 1010)
    assert not s.springen_noetig()


def test_ohne_gemeldete_stelle_wird_geschaetzt():
    s = Sitzung("s", "f", 1200, ziel=600, selbst=True)
    s.melden(TvStand("playing"), 1000)
    s.melden(TvStand("playing"), 1015)
    s.melden(TvStand("paused"), 1030)
    s.melden(TvStand("paused"), 1500)
    assert s.stelle == 630 and s.geschaetzt
