import asyncio
import json

from conftest import START, STATUS, UHR, WECKER, ConfigEntry, HomeAssistantError, Store, vid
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


def test_nacheinander(hass):
    async def ablauf():
        async def spielt(n, stelle, zustand="playing"):
            tv(hass, zustand, n, stelle)
            await k._takt()

        async def klingeln():
            WECKER.klingeln()
            await asyncio.gather(*k.entry.aufgaben)

        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        erste = k.daten["serien"][0]
        # Zweites Abo mit einem Video zwischen Folge 2 und 3
        zweites = {**erste, "id": "zwei", "name": "Zwei", "stand": {}, "folgen": [
            {**erste["folgen"][0], "id": "zwei____001", "titel": "Z1", "original": "Z1", "datum": "2023-01-02T12:00:00Z"}]}
        k.daten["serien"].append(zweites)
        await k.async_dienst("folge_aendern", {"serie": erste["id"], "folge": vid(1), "gesehen": True})
        assert [f["id"] for f in k.ansicht["offen_alle"]][:3] == [vid(2), "zwei____001", vid(3)]
        zweites["in_allen"] = False
        assert "zwei____001" not in [f["id"] for f in k.ansicht["offen_alle"]]
        zweites["in_allen"] = True

        r = await k.async_dienst("nacheinander", {})
        assert r["folge"] == vid(2) and k.ansicht["reihe"]["naechste"] == {"titel": "Z1", "abo": "Zwei"}
        await spielt(2, 5)
        assert WECKER.offen is None
        await spielt(2, 1180)
        assert folge(k, 2)["gesehen"] and 22 < WECKER.offen[0] < 23  # Abspann läuft zu Ende
        await spielt(2, 1185, "paused")
        assert WECKER.offen is None
        await spielt(2, 1190)
        await klingeln()
        assert hass.aufrufe[-1][1]["media_content_id"].endswith("zwei____001")

        # Folge 2 steht noch da, dann läuft die neue; zu Ende, der TV startet von selbst etwas Fremdes
        await spielt(2, 1201)
        assert WECKER.offen is None and k._reihe
        hass.states.setzen(STATUS, "playing", app_name="YouTube", media_title="Z1", media_duration=1201.2,
                           media_position=1195, media_position_updated_at=UHR.jetzt)
        await k._takt()
        UHR.vor(7)
        tv(hass, "playing", 40, 1, titel="Fremd")
        await k._takt()
        await klingeln()
        assert hass.aufrufe[-1][1]["media_content_id"].endswith(vid(3)) and zweites["stand"]["zwei____001"]["gesehen"]

        # Von Hand weiter: Folge 3 bleibt offen
        await spielt(3, 100)
        assert (await k.async_dienst("nacheinander", {"aktion": "weiter"}))["folge"] == vid(4)
        assert not folge(k, 3)["gesehen"]

        # Kurz vor Schluss ausgeschaltet: nicht wieder einschalten
        await spielt(4, 1198)
        aufrufe = len(hass.aufrufe)
        hass.states.setzen(STATUS, "off")
        await k._takt()
        hass.states.setzen(START, "off")
        await klingeln()
        assert k.ansicht["reihe"] is None and len(hass.aufrufe) == aufrufe
        hass.states.setzen(START, "on")

        # Nur ein Abo; mittendrin etwas anderes geschaut: endet von selbst
        await k.async_dienst("serie_aendern", {"serie": "zwei", "in_allen": False})
        await k.async_dienst("nacheinander", {"serie": erste["id"]})
        await spielt(3, 200)
        for _ in range(8):
            tv(hass, "playing", 50, 1, titel="Fremd")
            await k._takt()
            UHR.vor(15)
        assert k._reihe is None and folge(k, 3)["stelle"] == 200
        await k.async_dienst("nacheinander", {})
        await k.async_dienst("abspielen", {"serie": erste["id"], "folge": vid(9)})
        assert k._reihe is None
        await k.async_dienst("alle_gesehen", {"alle": True})
        with pytest.raises(HomeAssistantError, match="keine offene"):
            await k.async_dienst("nacheinander", {})
        assert k._reihe is None

    lauf(ablauf())


def test_alle_gesehen_ohne_ausgenommene(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        k.daten["serien"].append({**k.daten["serien"][0], "id": "zwei", "name": "Zwei", "stand": {}, "in_allen": False})
        assert (await k.async_dienst("alle_gesehen", {"alle": True}))["anzahl"] == 59
        assert [s["gesehen"] for s in k.ansicht["serien"]] == [59, 0]
        await k.async_dienst("alle_gesehen", {"rueckgaengig": True})
        assert (await k.async_dienst("alle_gesehen", {"serie": "zwei"}))["anzahl"] == 59  # im Abo selbst geht es
        assert [s["gesehen"] for s in k.ansicht["serien"]] == [0, 59]

    lauf(ablauf())


def test_regelmaessig_aktualisieren(hass):
    async def ablauf():
        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        await k.async_dienst("aktualisieren", {})
        am = k.ansicht["auto"]["am"]
        abrufe = hass.netz.abrufe
        for falsch in ("3", "abc", -5, 99999):
            with pytest.raises(HomeAssistantError, match="5 bis"):
                await k.async_dienst("einstellungen", {"minuten": falsch})
        await k.async_dienst("einstellungen", {"minuten": "20", "filter": "alle"})
        nr = abo(k)["nr"]
        abrufe.clear()
        UHR.vor(19 * 60)
        await k._regelmaessig()
        assert not abrufe
        UHR.vor(61)
        await k._regelmaessig()
        assert len(abrufe) == 1 and k.ansicht["auto"]["am"] > am and abo(k)["nr"] == nr  # Karte muss nichts neu holen
        # Fehler: der Zeitpunkt bleibt stehen, nicht jede Minute neu versuchen
        am = k.ansicht["auto"]["am"]
        hass.netz.schluessel_ok = False
        UHR.vor(1201)
        abrufe.clear()
        await k._regelmaessig()
        UHR.vor(60)
        await k._regelmaessig()
        assert len(abrufe) == 1 and k.ansicht["auto"]["am"] == am and "ungültig" in k.ansicht["serien"][0]["fehler"]
        hass.netz.schluessel_ok = True
        await k.async_dienst("einstellungen", {"minuten": 0})
        abrufe.clear()
        UHR.vor(90000)
        await k._regelmaessig()
        assert not abrufe
        # Viele Abos: Abstand reicht für das Tageskontingent
        k.daten["serien"] += [{**k.daten["serien"][0], "id": f"k{i}"} for i in range(99)]
        assert k.ansicht["auto"]["mindestens"] == 18
        await k.async_stop()
        k = await bauen(hass, False)
        assert k.ansicht["filter"] == "alle" and k.ansicht["auto"]["minuten"] == 0

    lauf(ablauf())


def test_vorherige_und_naechste(hass):
    async def ablauf():
        async def spielt(n, stelle):
            tv(hass, "playing", n, stelle)
            await k._takt()

        async def wechseln(richtung):
            return (await k.async_dienst("wechseln", {"richtung": richtung}))["folge"]

        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        with pytest.raises(HomeAssistantError, match="keine Folge"):
            await wechseln("naechste")
        await k.async_dienst("abspielen", {"folge": vid(4)})
        await spielt(4, 100)
        assert k.ansicht["laeuft"]["nachbarn"] == {"vorherige": "Folge 3", "naechste": "Folge 6"}  # 5 ist ein Short
        assert await wechseln("naechste") == vid(6)
        await spielt(6, 100)
        assert await wechseln("vorherige") == vid(4)
        assert hass.aufrufe[-1][1]["media_content_id"].endswith("&t=100s")
        await k.async_dienst("serie_aendern", {"reihenfolge": "datum_neu"})
        await k.async_dienst("abspielen", {"folge": vid(60)})
        await spielt(60, 5)
        with pytest.raises(HomeAssistantError, match="erste"):
            await wechseln("vorherige")
        assert await wechseln("naechste") == vid(59)

        # In der Reihe: zurück zur davor gespielten, danach kommt die unterbrochene wieder
        await k.async_dienst("nacheinander", {})
        with pytest.raises(HomeAssistantError, match="erste"):
            await wechseln("vorherige")
        await spielt(1, 50)
        assert await wechseln("naechste") == vid(2) and k.ansicht["reihe"]["vorherige"]
        await spielt(2, 70)
        assert await wechseln("vorherige") == vid(1) and not k.ansicht["reihe"]["vorherige"]
        await spielt(1, 60)
        assert await wechseln("naechste") == vid(2) and k._reihe

    lauf(ablauf())


def test_lautstaerke_ueber_anderes_geraet(hass):
    async def ablauf():
        k = await bauen(hass)
        assert k.ansicht["tv"]["ton"] == START
        box = "media_player.soundbar"
        hass.registry.entities["x"] = type("E", (), {"entity_id": box, "domain": "media_player", "platform": "x",
                                                     "disabled_by": None})()
        with pytest.raises(HomeAssistantError, match="kein passender"):
            await k.async_dienst("einstellungen", {"tv_ton": box})
        hass.states.setzen(box, "playing", supported_features=4 | 8)
        await k.async_dienst("nacheinander", {"aktion": "stopp"})
        await k.async_dienst("einstellungen", {"tv_ton": box})
        assert k.ansicht["tv"]["ton"] == box and [a["id"] for a in k.ansicht["tv"]["auswahl_ton"]] == [box]
        await k.async_dienst("einstellungen", {"tv_ton": ""})
        assert k.ansicht["tv"]["ton"] == START

    lauf(ablauf())


def test_warteschlange(hass):
    async def ablauf():
        async def spielt(n, stelle, titel=None):
            tv(hass, "playing", n, stelle, titel=titel)
            await k._takt()

        async def klingeln():
            WECKER.klingeln()
            await asyncio.gather(*k.entry.aufgaben)

        async def schlange(aktion, *nummern, **mehr):
            return await k.async_dienst("warteschlange", {"aktion": aktion, "folgen": [vid(n) for n in nummern], **mehr})

        def drin():
            return [v["id"] for v in k.ansicht["schlange"]["videos"]]

        def ids(*nummern):
            return [vid(n) for n in nummern]

        k = await bauen(hass)
        await k.async_dienst("serie_hinzufuegen", {"link": "@test1"})
        with pytest.raises(HomeAssistantError, match="Warteschlange"):
            await k.async_dienst("nacheinander", {"schlange": True})
        await schlange("ende", 10, 20)
        await schlange("ende", 30)
        await schlange("naechste", 40)
        assert drin() == ids(40, 10, 20, 30)
        await schlange("verschieben", 40, platz=3)
        assert drin() == ids(10, 20, 40, 30)

        # Läuft in genau dieser Reihenfolge, nicht nach Datum; „Als Nächstes“ kommt hinter das laufende
        assert (await k.async_dienst("nacheinander", {"schlange": True}))["folge"] == vid(10)
        await spielt(10, 100)
        await schlange("naechste", 50)
        assert drin() == ids(10, 50, 20, 40, 30)
        assert k.ansicht["reihe"]["naechste"] == {"titel": "Folge 50", "abo": "Testkanal"}
        await schlange("entfernen", 50)

        # Aus Versehen ein anderes Video: Schlange bleibt, danach kommt das unterbrochene an seiner Stelle wieder
        assert (await k.async_dienst("abspielen", {"folge": vid(9)}))["folge"] == vid(9)
        await spielt(9, 5)
        assert k._reihe and drin() == ids(10, 20, 40, 30)
        await spielt(9, 1205)
        await klingeln()
        assert hass.aufrufe[-1][1]["media_content_id"].endswith(f"{vid(10)}&t=100s")

        # Gesehen: fällt heraus und lässt sich an seinen Platz zurückholen
        await spielt(10, 1205)
        assert drin() == ids(20, 40, 30) and folge(k, 10)["gesehen"]
        assert [(v["id"], v["grund"]) for v in k.ansicht["schlange"]["weg"]] == [(vid(10), "gesehen"), (vid(50), "entfernt")]
        await klingeln()
        assert hass.aufrufe[-1][1]["media_content_id"].endswith(vid(20))
        await schlange("zurueck", 10)
        assert drin() == ids(10, 20, 40, 30)

        # Übersprungen: bleibt drin; in dieser Runde nicht noch einmal
        await spielt(20, 50)
        await schlange("entfernen", 10)
        assert (await k.async_dienst("wechseln", {"richtung": "naechste"}))["folge"] == vid(40)
        assert drin() == ids(20, 40, 30) and k.ansicht["reihe"]["naechste"]["titel"] == "Folge 30"

        # Zuerst ein bestimmtes, dann von oben
        await k.async_dienst("nacheinander", {"schlange": True, "folge": vid(30)})
        await spielt(30, 1225)
        await klingeln()
        assert hass.aufrufe[-1][1]["media_content_id"].split("v=")[1].startswith(vid(20))
        await k.async_dienst("nacheinander", {"aktion": "stopp"})

        # Leeren und alles zurück; Neustart
        await schlange("leeren")
        assert drin() == []
        await schlange("zurueck", 40, 20)
        assert drin() == ids(20, 40)
        await k.async_stop()
        k = await bauen(hass, False)
        assert drin() == ids(20, 40) and k.ansicht["reihe"] is None

        # Abo weg: Videos bleiben mit Stand und starten weiter
        await k.async_dienst("serie_entfernen", {"serie": k.daten["serien"][0]["id"]})
        v = k.ansicht["schlange"]["videos"][0]
        assert v["da"] and v["abo"] == "Testkanal" and v["stelle"] == 50 and k.ansicht["serien"] == []
        assert (await k.async_dienst("nacheinander", {"schlange": True}))["stelle"] == 50

    lauf(ablauf())


def test_warteschlange_video_ohne_abo(hass):
    async def ablauf():
        k = await bauen(hass)
        for falsch in ("https://example.org/watch?v=video___009", "https://www.youtube.com/@test1", "x"):
            with pytest.raises(HomeAssistantError, match="kein Link"):
                await k.async_dienst("warteschlange", {"link": falsch})
        link = f"https://www.youtube.com/watch?v={vid(9)}&list=PLabcdefghijkl"
        assert (await k.async_dienst("warteschlange", {"link": link}))["gesamt"] == 1
        await k.async_dienst("warteschlange", {"aktion": "naechste", "link": f"https://youtu.be/{vid(5)}?si=abc"})
        await k.async_dienst("warteschlange", {"aktion": "ende", "link": link})  # noch einmal: nicht doppelt
        assert [v["id"] for v in k.ansicht["schlange"]["videos"]] == [vid(5), vid(9)] and k.ansicht["serien"] == []
        await k.async_dienst("warteschlange", {"aktion": "entfernen", "folgen": [vid(5)]})
        r = await k.async_dienst("nacheinander", {"schlange": True})
        assert r["folge"] == vid(9) and k.ansicht["laeuft"] is None
        tv(hass, "playing", 9, 300)
        await k._takt()
        assert k.ansicht["laeuft"]["stelle"] == 300 and k.ansicht["schlange"]["videos"][0]["stelle"] == 300
        for name in ("serie_entfernen", "serie_aendern"):
            with pytest.raises(HomeAssistantError, match="gibt es nicht"):
                await k.async_dienst(name, {"serie": "einzeln"})

    lauf(ablauf())


def test_eigene_playlists(hass):
    async def ablauf():
        from urllib.parse import parse_qs, urlparse

        def zurueck(**mehr):
            f = {k: v[0] for k, v in parse_qs(urlparse(k.playlists["konto"]["anmelden"]).query).items()}
            assert f["scope"].endswith("youtube.readonly") and f["access_type"] == "offline"
            assert f["redirect_uri"] == "http://127.0.0.1:43110" and "geheim" not in f.values()
            return "http://127.0.0.1:43110/?" + "&".join(f"{a}={b}" for a, b in {"state": f["state"], **mehr}.items())

        async def fertig(adresse):
            return await k.async_konto("abschliessen", adresse=adresse)

        kennung = "1.apps.googleusercontent.com"
        k = await bauen(hass)
        assert await k.async_konto("verbinden") == "Bitte Client-ID und Clientschlüssel eintragen."
        assert "vertauscht" in await k.async_konto("verbinden", "geheim", kennung)
        assert "zuerst" in await fertig("http://127.0.0.1:43110/?code=1")
        assert await k.async_konto("verbinden", f" {kennung} ", " geheim ") == ""
        assert "kein Code" in await fertig("https://accounts.google.com/") and "abgelehnt" in await fertig(zurueck(error="access_denied"))
        assert "früheren" in await fertig("127.0.0.1:43110/?state=x&code=1".replace("127", "http://127", 1))
        hass.netz.google = [(400, {"error": "invalid_grant"}), (401, {"error": "invalid_client"}),
                            (200, {"access_token": "a", "refresh_token": "b", "scope": "openid"}),
                            (200, {"access_token": "zugriff1", "refresh_token": "dauer1", "expires_in": 3600,
                                   "scope": "https://www.googleapis.com/auth/youtube.readonly"})]
        for text in ("schon benutzt", "stimmen nicht", "Haken"):
            assert text in await fertig(zurueck(code="4/0Abc", scope="x")) and not k.playlists["konto"]["verbunden"]
        assert await fertig(zurueck(code="4/0Abc")) == ""
        await asyncio.gather(*k.entry.aufgaben)
        assert hass.netz.gesendet[-1][1]["code"] == "4/0Abc" and hass.netz.gesendet[-1][1]["client_id"] == kennung
        p = k.playlists
        assert p["konto"] == {"verbunden": True, "eingetragen": True, "fehler": "", "anmelden": ""}
        assert len(p["liste"]) == 8 and "videos" not in p["liste"][0]
        assert [v["id"] for v in k.playlist_voll("P3")["videos"]] == [vid(4), vid(5), vid(6)]
        assert {tuple(g["ids"]): g["gruende"] for g in p["doppelt"]} == {
            ("P1", "P2"): ["name"], ("P5", "P6"): ["inhalt"], ("P8", "P7"): ["aehnlich"]}
        for geheim in ("geheim", "dauer1", "zugriff1"):
            assert geheim not in json.dumps([p, k.ansicht], default=str)

        # Schlüssel ändern lässt das Konto in Ruhe; Neustart
        assert await k.async_schluessel_setzen("neu") == ""
        k = await bauen(hass, False)
        assert k._schluessel == "neu" and len(k.playlists["liste"]) == 8
        await k._playlists_faellig()  # noch frisch: nichts geholt

        # Abgelaufen: alter Stand bleibt, neu verbinden ohne Neueingabe
        hass.netz.google = [(400, {"error": "invalid_grant"})]
        assert "abgelaufen" in await k.async_konto("holen")
        assert not k.playlists["konto"]["verbunden"] and k.playlists["konto"]["eingetragen"] and k.playlists["liste"]
        assert await k.async_konto("verbinden") == "" and k.playlists["konto"]["anmelden"]
        await k.async_konto("abbrechen")
        assert not k.playlists["konto"]["anmelden"]

        await k.async_konto("trennen")
        assert k.playlists["liste"] == [] and Store.ablage["pebs_youtube_serien.zugang"] == {"schluessel": "neu", "google": {}}
        assert "pebs_youtube_serien.playlists" not in Store.ablage

    lauf(ablauf())
