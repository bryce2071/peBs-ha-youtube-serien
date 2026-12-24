import asyncio
import json

from conftest import START, STATUS, UHR, ConfigEntry, HomeAssistantError, Store, vid
import pytest

from custom_components.pebs_youtube_serien import kern as kern_modul


def lauf(koroutine):
    return asyncio.run(koroutine)


async def bauen(hass, schluessel=True):
    k = kern_modul.SerienKern(hass, ConfigEntry())
    await k.async_laden()
    if schluessel:
        assert await k.async_schluessel_setzen("abc") == ""
    return k


def tv(hass, state, n=None, stelle=None, app="YouTube", titel=None):
    a = {"app_name": app}
    if n:
        a.update(media_title=titel or f"Episode {n}", media_duration=1200 + n + .3)
    if stelle is not None:
        a.update(media_position=stelle, media_position_updated_at=UHR.jetzt)
    hass.states.setzen(STATUS, state, **a)


def folge(k, n):
    return next(f for f in k.ansicht["serien"][0]["folgen"] if f["id"] == vid(n))


def test_kanal_laden_und_schauen(hass, tmp_path):
    async def ablauf():
        k = await bauen(hass)
        r = await k.async_dienst("serie_hinzufuegen", {"link": "@test1", "start_ab": vid(3), "ohne_worte": "Umbau"})
        assert r["folgen"] == 60 and r["name"] == "Testkanal" and not r["fehler"]
        s = k.ansicht["serien"][0]
        assert [f["id"] for f in s["folgen"]] == [vid(n) for n in range(1, 61)]
        assert {f["id"]: f["weg"] for f in s["folgen"] if f["weg"]} == {
            vid(1): "vor dem Serienstart", vid(2): "vor dem Serienstart", vid(5): "Short", vid(7): "Titelwort"}
        ziel = __import__("pathlib").Path(__file__).parent / "beispiele"
        ziel.mkdir(exist_ok=True)

        # Folge 3 starten, bis 5:00 schauen, ausschalten
        r = await k.async_dienst("abspielen", {})
        assert r["folge"] == vid(3)
        assert hass.aufrufe[-1] == ("play_media", {"entity_id": START, "media_content_type": "url",
                                                   "media_content_id": f"https://www.youtube.com/watch?v={vid(3)}"})
        tv(hass, "playing", 3, 0, titel="Übersetzter Titel")
        await k._takt()
        UHR.vor(300)
        await k._takt()
        assert folge(k, 3)["stelle"] == 300 and k.ansicht["laeuft"]["spielt"]
        (ziel / "ansicht.json").write_text(json.dumps(k.ansicht, ensure_ascii=False))
        hass.states.setzen(STATUS, "off")
        await k._takt()
        assert k.ansicht["laeuft"] is None and k.ansicht["serien"][0]["naechste"] == vid(3)

        # Weiterschauen: startet bei 300 – der TV beginnt trotzdem bei 0, also wird gespult
        await k.async_dienst("abspielen", {})
        assert hass.aufrufe[-1][1]["media_content_id"].endswith("&t=300s")
        tv(hass, "playing", 3, 0)
        await k._takt()
        UHR.vor(10)
        await k._takt()
        await asyncio.gather(*k.entry.aufgaben)
        assert hass.aufrufe[-1] == ("media_seek", {"entity_id": STATUS, "seek_position": 300.0})
        assert folge(k, 3)["stelle"] == 300
        tv(hass, "playing", 3, 1190)
        await k._takt()
        assert folge(k, 3)["gesehen"] and k.ansicht["serien"][0]["naechste"] == vid(4)

        # Autoplay am TV: Folge 4 wird von selbst erkannt; fremde Videos nicht
        tv(hass, "playing", 4, 60)
        await k._takt()
        assert folge(k, 4)["stelle"] == 60
        tv(hass, "playing", 4, 90, titel="Fremdes Video")
        await k._takt()
        assert k.ansicht["laeuft"] is None and folge(k, 4)["stelle"] == 60

        # Neustart: Stand bleibt
        await k.async_stop()
        assert folge(await bauen(hass, False), 4)["stelle"] == 60
        assert "abc" not in json.dumps(Store.ablage["pebs_youtube_serien.daten"]) + json.dumps(k.ansicht)

    lauf(ablauf())


def test_tv_aus_und_nicht_erreichbar(hass, monkeypatch):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        hass.states.setzen(START, "off")
        echt = asyncio.sleep
        monkeypatch.setattr(kern_modul.asyncio, "sleep", lambda s: echt(0))
        await k.async_dienst("abspielen", {"folge": vid(9)})
        assert [a[0] for a in hass.aufrufe] == ["turn_on", "play_media"]
        hass.states.setzen(START, "unavailable")
        with pytest.raises(HomeAssistantError, match="nicht erreichbar"):
            await k.async_dienst("abspielen", {})

    lauf(ablauf())


def test_vormerken_ohne_schluessel(hass):
    async def ablauf():
        k = await bauen(hass, False)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1", "name": "Test", "start_ab": vid(8)})
        assert k.ansicht["serien"][0]["wartet"] and not hass.netz.abrufe
        with pytest.raises(HomeAssistantError, match="schon"):
            await k.async_dienst("serie_hinzufuegen", {"link": "https://youtube.com/@test1"})
        hass.netz.schluessel_ok = False
        assert "ungültig" in await k.async_schluessel_setzen("falsch")
        hass.netz.schluessel_ok = True
        assert await k.async_schluessel_setzen("abc") == ""
        await asyncio.gather(*k.entry.aufgaben)
        s = k.ansicht["serien"][0]
        assert s["naechste"] == vid(8) and s["name"] == "Test" and not s["wartet"]

    lauf(ablauf())


def test_folge_von_hand(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        await k.async_dienst("folge_aendern", {"folge": vid(4), "bis_hier_gesehen": True})
        assert k.ansicht["serien"][0]["naechste"] == vid(6)  # 5 ist ein Short
        await k.async_dienst("folge_aendern", {"folge": vid(6), "stelle": "10:30"})
        assert folge(k, 6)["stelle"] == 630
        with pytest.raises(HomeAssistantError):
            await k.async_dienst("folge_aendern", {"folge": vid(6), "stelle": "99:00"})
        await k.async_dienst("folge_aendern", {"folge": vid(6), "uebersprungen": True})
        assert k.ansicht["serien"][0]["naechste"] == vid(7)

    lauf(ablauf())


def test_sortieren(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1", "start_ab": vid(3)})
        vorher = len(hass.netz.abrufe)
        await k.async_dienst("serie_aendern", {"reihenfolge": "datum_neu"})
        assert len(hass.netz.abrufe) == vorher  # ohne neuen Abruf
        s = k.ansicht["serien"][0]
        assert s["folgen"][0]["id"] == s["naechste"] == vid(60)
        assert s["folgen"][0]["nr"] == s["anzahl"] == 57 and folge(k, 3)["nr"] == 1
        assert folge(k, 2)["weg"] == "vor dem Serienstart" and not folge(k, 60)["weg"]
        await k.async_dienst("folge_aendern", {"folge": vid(60), "gesehen": True})
        assert k.ansicht["serien"][0]["naechste"] == vid(59)
        await k.async_dienst("folge_aendern", {"folge": vid(10), "bis_hier_gesehen": True})
        assert folge(k, 9)["gesehen"] and not folge(k, 11)["gesehen"]
        # Kanal mit alter Einstellung aus 1.0
        await k.async_dienst("serie_aendern", {"reihenfolge": "playlist_rueckwaerts"})
        s = k.ansicht["serien"][0]
        assert s["reihenfolge"] == "datum" and s["folgen"][0]["id"] == vid(1)

    lauf(ablauf())
