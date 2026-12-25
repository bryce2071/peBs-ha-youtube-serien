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


def abo(k):
    return k.serie_voll(k.daten["serien"][0]["id"])


def folge(k, n):
    return next(f for f in abo(k)["folgen"] if f["id"] == vid(n))


def test_kanal_laden_und_schauen(hass, tmp_path):
    async def ablauf():
        k = await bauen(hass)
        r = await k.async_dienst("serie_hinzufuegen", {"link": "@test1", "start_ab": vid(3), "ohne_worte": "Umbau"})
        assert r["folgen"] == 60 and r["name"] == "Testkanal" and not r["fehler"]
        s = abo(k)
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
        s = abo(k)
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
        s = abo(k)
        assert s["folgen"][0]["id"] == s["naechste"] == vid(60)
        assert s["folgen"][0]["nr"] == s["anzahl"] == 57 and folge(k, 3)["nr"] == 1
        assert folge(k, 2)["weg"] == "vor dem Serienstart" and not folge(k, 60)["weg"]
        await k.async_dienst("folge_aendern", {"folge": vid(60), "gesehen": True})
        assert k.ansicht["serien"][0]["naechste"] == vid(59)
        await k.async_dienst("folge_aendern", {"folge": vid(10), "bis_hier_gesehen": True})
        assert folge(k, 9)["gesehen"] and not folge(k, 11)["gesehen"]
        # Kanal mit alter Einstellung aus 1.0
        await k.async_dienst("serie_aendern", {"reihenfolge": "playlist_rueckwaerts"})
        s = abo(k)
        assert s["reihenfolge"] == "datum" and s["folgen"][0]["id"] == vid(1)

    lauf(ablauf())


def test_nur_neue_videos_holen(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        abrufe = hass.netz.abrufe
        abrufe.clear()
        UHR.vor(60)
        await k.async_dienst("aktualisieren", {})
        assert [a[0] for a in abrufe] == ["playlistItems"]  # nichts Neues: ein einziger Abruf
        # Zwei neue Videos: vorhandene werden nicht noch einmal geholt
        serie = k.daten["serien"][0]
        serie["folgen"] = [f for f in serie["folgen"] if f["id"] not in (vid(59), vid(60))]
        abrufe.clear()
        UHR.vor(60)
        await k.async_dienst("aktualisieren", {"serie": serie["id"]})
        assert [p["id"] for t, p in abrufe if t == "videos"] == [f"{vid(60)},{vid(59)}"]
        s = abo(k)
        assert len(s["folgen"]) == 60 and s["neueste"]["id"] == vid(60) and not s["holt"] and not k.ansicht["holt"]
        assert "folgen" not in k.ansicht["serien"][0]
        # Nach zwei Wochen wieder die ganze Liste
        abrufe.clear()
        UHR.vor(14 * 86400)
        await k.async_dienst("aktualisieren", {})
        assert len([1 for t, _ in abrufe if t == "videos"]) == 2

    lauf(ablauf())


def test_einzelnes_abo_wartet_nicht_auf_alle(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        erste = k.daten["serien"][0]
        k.daten["serien"] += [{**erste, "id": f"kopie{i}"} for i in range(9)]
        tor, echt, reihe = asyncio.Event(), k._folgen_holen, []

        async def langsam(youtube, serie):
            reihe.append(serie["id"])
            if serie["id"] != "kopie8":
                await tor.wait()
            return await echt(youtube, serie)

        k._folgen_holen = langsam
        UHR.vor(60)
        alle = asyncio.ensure_future(k.async_dienst("aktualisieren", {}))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert len(reihe) == kern_modul.GLEICHZEITIG and k.ansicht["holt"]
        UHR.vor(5)
        assert await asyncio.wait_for(k.async_dienst("aktualisieren", {"serie": "kopie8"}), 1) == {"fehler": []}
        tor.set()
        assert await alle == {"fehler": []}
        assert reihe.count("kopie8") == 1 and len(reihe) == 10 and not k.ansicht["holt"]

    lauf(ablauf())


def test_alle_gesehen_und_zurueck(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1", "start_ab": vid(3)})
        await k.async_dienst("folge_aendern", {"folge": vid(3), "gesehen": True})
        await k.async_dienst("folge_aendern", {"folge": vid(6), "stelle": "10:30"})
        vorher, zuletzt = abo(k), k.daten["serien"][0]["zuletzt"]
        with pytest.raises(HomeAssistantError, match="alle"):
            await k.async_dienst("alle_gesehen", {})
        r = await k.async_dienst("alle_gesehen", {"alle": True})
        s = abo(k)
        assert r["anzahl"] == vorher["anzahl"] - 1 and s["gesehen"] == s["anzahl"] and not s["naechste"]
        assert not folge(k, 2)["gesehen"] and not folge(k, 5)["gesehen"]  # Ausgelassenes bleibt
        assert k.daten["serien"][0]["zuletzt"] == zuletzt
        assert k.ansicht["rueckgaengig"]["anzahl"] == r["anzahl"]
        UHR.vor(5)
        await k.async_dienst("folge_aendern", {"folge": vid(8), "gesehen": True})  # danach von Hand: bleibt
        assert (await k.async_dienst("alle_gesehen", {"rueckgaengig": True}))["anzahl"] == r["anzahl"] - 1
        assert folge(k, 3)["gesehen"] and folge(k, 8)["gesehen"] and folge(k, 6)["stelle"] == 630
        assert not folge(k, 9)["gesehen"] and k.ansicht["rueckgaengig"] is None
        await k.async_dienst("alle_gesehen", {"serie": k.daten["serien"][0]["id"]})
        UHR.vor(700)
        with pytest.raises(HomeAssistantError, match="nichts mehr"):
            await k.async_dienst("alle_gesehen", {"rueckgaengig": True})
        # Ein neues Video ist danach das einzige offene
        serie = k.daten["serien"][0]
        serie["stand"].pop(vid(60))
        k._voll.clear()
        assert abo(k)["naechste"] == vid(60) and abo(k)["anzahl"] - abo(k)["gesehen"] == 1

    lauf(ablauf())


def test_alle_ungesehen(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        sid = k.daten["serien"][0]["id"]
        await k.async_dienst("folge_aendern", {"folge": vid(10), "bis_hier_gesehen": True})
        await k.async_dienst("folge_aendern", {"folge": vid(12), "stelle": "10:30"})
        vorher = abo(k)["gesehen"]
        with pytest.raises(HomeAssistantError, match="einzelnes"):
            await k.async_dienst("alle_gesehen", {"alle": True, "ungesehen": True})
        r = await k.async_dienst("alle_gesehen", {"serie": sid, "ungesehen": True})
        assert r["anzahl"] == vorher and abo(k)["gesehen"] == 0 and folge(k, 12)["stelle"] == 630
        assert k.ansicht["rueckgaengig"]["gesehen"] is False
        await k.async_dienst("alle_gesehen", {"rueckgaengig": True})
        assert abo(k)["gesehen"] == vorher

    lauf(ablauf())


def test_eigene_listen(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        sid = k.daten["serien"][0]["id"]
        a = (await k.async_dienst("liste_anlegen", {"name": " Später  ansehen "}))["liste"]
        r = await k.async_dienst("liste_anlegen", {"name": "Beste", "serie": sid, "folgen": [vid(3), vid(4), vid(3)]})
        assert r["anzahl"] == 2
        for name in ("", "später ansehen"):
            with pytest.raises(HomeAssistantError):
                await k.async_dienst("liste_anlegen", {"name": name})
        with pytest.raises(HomeAssistantError, match="keinem"):
            await k.async_dienst("liste_videos", {"liste": a, "folgen": ["gibtsnicht"]})
        r = await k.async_dienst("liste_videos", {"liste": "Später ansehen", "folgen": f"{vid(4)}, {vid(5)}"})
        assert r["anzahl"] == 2
        assert (await k.async_dienst("liste_videos", {"liste": a, "folgen": [vid(4)]}))["anzahl"] == 0
        await k.async_dienst("folge_aendern", {"folge": vid(4), "gesehen": True})
        kurz = k.ansicht["listen"]
        assert [(x["name"], x["anzahl"], x["offen"]) for x in kurz] == [("Später ansehen", 2, 1), ("Beste", 2, 1)]
        assert "index" not in k.ansicht["serien"][0] and "index" not in abo(k)
        json.dumps(k.liste_voll(a))
        await k.async_dienst("liste_videos", {"liste": a, "folgen": [vid(5)], "entfernen": True})
        await k.async_dienst("liste_aendern", {"liste": a, "name": "Später"})
        # Neustart und entferntes Abo: Titel bleiben, das Video lässt sich weiter verschieben
        await k.async_stop()
        k = await bauen(hass, False)
        await k.async_dienst("serie_entfernen", {"serie": sid})
        v = k.liste_voll("Später")["videos"]
        assert [x["titel"] for x in v] == ["Folge 4"] and not v[0]["da"] and v[0]["abo"] == "Testkanal"
        await k.async_dienst("liste_videos", {"liste": "Später", "folgen": [vid(3)]})
        assert k.liste_voll("Später")["anzahl"] == 2
        await k.async_dienst("liste_entfernen", {"liste": a})
        assert [x["name"] for x in k.ansicht["listen"]] == ["Beste"]

    lauf(ablauf())


def test_suche_in_beschreibungen(hass, monkeypatch):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        sid = k.daten["serien"][0]["id"]
        r = await k.async_suchen(sid, "alesund KÖLN")
        assert list(r["treffer"]) == [vid(9)] and "Ålesund" in r["treffer"][vid(9)] and r["fehlen"] == 0
        assert list((await k.async_suchen(sid, "folge koln"))["treffer"]) == [vid(9)]  # ein Wort im Titel, eins im Text
        assert not (await k.async_suchen(sid, "folge 9"))["treffer"]  # steht im Titel, das findet die Karte
        assert not (await k.async_suchen(sid, "100% _"))["treffer"] and not (await k.async_suchen(sid, " "))["treffer"]
        # Videos von vor 1.4: Beschreibungen fehlen und werden nachgeholt, 50 je Abruf
        k._texte.loeschen()
        assert (await k.async_suchen(sid, "koln")) == {"treffer": {}, "fehlen": 60}
        hass.netz.abrufe.clear()
        echt = asyncio.sleep
        monkeypatch.setattr(kern_modul.asyncio, "sleep", lambda s: echt(0))
        await k._texte_nachholen()
        assert len(hass.netz.abrufe) == 2 and len((await k.async_suchen(sid, "koln"))["treffer"]) == 1
        await k._texte_nachholen()
        assert len(hass.netz.abrufe) == 2
        await k.async_dienst("serie_entfernen", {"serie": sid})
        assert len(k._texte.fehlende([vid(1), vid(2)])) == 2

    lauf(ablauf())
