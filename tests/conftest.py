"""Kleine Attrappen für die genutzten Home-Assistant-Schnittstellen (Tests laufen ohne Home Assistant)."""

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import types
from types import SimpleNamespace

import pytest

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
PAKET = WURZEL / "custom_components" / "pebs_youtube_serien"


class Uhr:
    jetzt = datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc)

    def vor(self, sek):
        Uhr.jetzt += timedelta(seconds=sek)


UHR = Uhr()


class Wecker:
    """Merkt sich den letzten Aufruf von async_call_later; ``klingeln`` löst ihn aus."""

    offen = None

    def stellen(self, hass, sek, funktion):
        self.offen = (sek, funktion)

        def aus():
            self.offen = None

        return aus

    def klingeln(self):
        _, funktion = self.offen
        self.offen = None
        funktion(None)


WECKER = Wecker()


def modul(name, **inhalt):
    teile = name.split(".")
    for i in range(1, len(teile) + 1):
        n = ".".join(teile[:i])
        if n not in sys.modules:
            m = types.ModuleType(n)
            m.__path__ = []
            sys.modules[n] = m
            if i > 1:
                setattr(sys.modules[".".join(teile[:i - 1])], teile[i - 1], m)
    for k, v in inhalt.items():
        setattr(sys.modules[name], k, v)


class HomeAssistantError(Exception):
    pass


class ServiceValidationError(HomeAssistantError):
    pass


class Store:
    ablage = {}

    def __class_getitem__(cls, _):
        return cls

    def __init__(self, hass, version, schluessel, private=False):
        self.s = schluessel

    async def async_load(self):
        return self.ablage.get(self.s)

    async def async_remove(self):
        self.ablage.pop(self.s, None)

    async def async_save(self, daten):
        self.ablage[self.s] = daten

    def async_delay_save(self, funktion, sek=0):
        self.ablage[self.s] = funktion()


class ConfigEntry:
    def __class_getitem__(cls, _):
        return cls

    def __init__(self):
        self.aufgaben = []

    def async_create_background_task(self, hass, ziel, name):
        self.aufgaben.append(asyncio.ensure_future(ziel))


class ClientError(Exception):
    pass


modul("aiohttp", ClientError=ClientError, ClientTimeout=lambda total: total)
modul("voluptuous", Schema=lambda *a, **k: None, Required=str, Optional=lambda n, default=None: n, ALLOW_EXTRA=1)
modul("homeassistant.config_entries", ConfigEntry=ConfigEntry, ConfigEntryState=SimpleNamespace(LOADED=1))
modul("homeassistant.const", Platform=SimpleNamespace(BUTTON="button", SENSOR="sensor"))
modul("homeassistant.core", HomeAssistant=object, ServiceCall=object, ServiceResponse=object, callback=lambda f: f,
      SupportsResponse=SimpleNamespace(OPTIONAL=1))
modul("homeassistant.exceptions", HomeAssistantError=HomeAssistantError, Unauthorized=HomeAssistantError,
      ServiceValidationError=ServiceValidationError)
_immer = lambda *a, **k: (lambda f: f)  # noqa: E731
modul("homeassistant.components.websocket_api", websocket_command=_immer, require_admin=lambda f: f,
      async_response=lambda f: f, ActiveConnection=object)
modul("homeassistant.components.frontend")
modul("homeassistant.components.http", StaticPathConfig=object)
modul("homeassistant.helpers.config_validation", config_entry_only_config_schema=lambda d: None)
modul("homeassistant.helpers.typing", ConfigType=dict)
modul("homeassistant.helpers.dispatcher", async_dispatcher_send=lambda *a: None, async_dispatcher_connect=None)
modul("homeassistant.helpers.storage", Store=Store)
modul("homeassistant.helpers.aiohttp_client", async_get_clientsession=lambda hass: hass.netz)
modul("homeassistant.helpers.entity_registry", async_get=lambda hass: hass.registry, RegistryEntry=object)
modul("homeassistant.helpers.event", async_track_time_interval=lambda *a: lambda: None,
      async_track_state_change_event=lambda *a: lambda: None, async_call_later=lambda *a: WECKER.stellen(*a))
modul("homeassistant.util.dt", utcnow=lambda: Uhr.jetzt, parse_datetime=datetime.fromisoformat)

START, STATUS = "media_player.tv_fernbedienung", "media_player.tv_cast"


class Zustaende(dict):
    def setzen(self, eid, state, **attribute):
        self[eid] = SimpleNamespace(state=state, name="TV", attributes=attribute)


class Netz:
    """Antwortet wie die YouTube Data API mit einem Kanal aus 60 Videos."""

    def __init__(self):
        self.abrufe = []
        self.schluessel_ok = True
        self.google = []  # vorbereitete Antworten von Google: (Status, Daten)
        self.gesendet = []

    def post(self, url, data, timeout):
        self.gesendet.append((url.rsplit("googleapis.com/", 1)[1], data))
        status, daten = self.google.pop(0)

        class Antwort:
            async def __aenter__(self):
                self.status = status
                return self

            async def __aexit__(self, *_):
                return None

            async def json(self, content_type=None):
                return dict(daten)

        return Antwort()

    def get(self, url, params, headers, timeout):
        teil = url.rsplit("/", 1)[1]
        self.abrufe.append((teil, params))
        assert "key" not in params
        netz = self

        class Antwort:
            status = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                return None

            async def json(self, content_type=None):
                return self.daten

        a = Antwort()
        a.daten = {}
        if not netz.schluessel_ok:
            a.status = 400
            a.daten = {"error": {"details": [{"reason": "API_KEY_INVALID"}], "errors": [{"reason": "badRequest"}]}}
        elif teil == "channels":
            a.daten = {"items": [{"id": "UC" + "k" * 22, "snippet": {"title": "Testkanal"},
                                  "contentDetails": {"relatedPlaylists": {"uploads": "UU" + "k" * 22}}}]}
        elif "Authorization" in headers:
            assert headers["Authorization"] == "Bearer zugriff1" and "X-Goog-Api-Key" not in headers
            a.daten = EIGENE[params["playlistId"]] if teil == "playlistItems" else EIGENE["alle"]
        elif teil == "playlistItems":
            if params["playlistId"].startswith("UUSH"):
                a.status, a.daten = 404, {"error": {"errors": [{"reason": "playlistNotFound"}]}}
            else:
                ids = [vid(n) for n in range(60, 0, -1)]
                ab = int(params.get("pageToken", 0))
                a.daten = {"items": [{"contentDetails": {"videoId": i}} for i in ids[ab:ab + 50]]}
                if ab + 50 < len(ids):
                    a.daten["nextPageToken"] = str(ab + 50)
        elif teil == "videos":
            a.daten = {"items": [video(int(i[-3:])) for i in params["id"].split(",")]}
        return a


def _eigene(*playlists):
    aus = {"alle": {"items": []}}
    for kennung, name, nummern in playlists:
        aus["alle"]["items"].append({"id": kennung, "snippet": {"title": name, "publishedAt": "2024-01-01T00:00:00Z"},
                                     "contentDetails": {"itemCount": len(nummern)}, "status": {"privacyStatus": "private"}})
        aus[kennung] = {"items": [{"snippet": {"title": f"Folge {n}", "resourceId": {"videoId": f"video___{n:03d}"},
                                               "videoOwnerChannelTitle": "Kanal"}} for n in nummern]}
    return aus


EIGENE = _eigene(("P1", "Camping", (1, 2)), ("P2", "camping!", (3,)), ("P3", "Sizilien 1", (4, 5, 6)),
                 ("P4", "Sizilien 2", (7, 8, 9)), ("P5", "Musik", (10, 11, 12, 13)), ("P6", "Lieder", (10, 11, 12)),
                 ("P7", "Wohnmobil", ()), ("P8", "Wohnmobile", (20,)))


def vid(n):
    return f"video___{n:03d}"


def video(n):
    return {"id": vid(n), "contentDetails": {"duration": "PT45S" if n == 5 else f"PT20M{n % 60}S"},
            "snippet": {"title": f"Episode {n}", "description": f"Beschreibung {n}\n" + ("Über Ålesund und Köln" * (n == 9)), "localized": {"title": f"Folge {n}" + (" Umbau" if n == 7 else "")},
                        "publishedAt": f"2023-{(n - 1) // 28 + 1:02d}-{(n - 1) % 28 + 1:02d}T10:00:00Z",
                        "liveBroadcastContent": "none"}}


@pytest.fixture
def hass(tmp_path):
    Store.ablage = {}
    h = SimpleNamespace(states=Zustaende(), netz=Netz(), aufrufe=[],
                        config=SimpleNamespace(path=lambda datei: str(tmp_path / datei)))

    async def async_add_executor_job(funktion, *a):
        return funktion(*a)

    h.async_add_executor_job = async_add_executor_job
    h.registry = SimpleNamespace(entities={
        i: SimpleNamespace(entity_id=e, domain="media_player", platform=p, disabled_by=None)
        for i, (e, p) in enumerate(((START, "androidtv_remote"), (STATUS, "cast")))})
    h.states.setzen(START, "on")
    h.states.setzen(STATUS, "off")

    async def async_call(domain, dienst, daten, blocking=False):
        h.aufrufe.append((dienst, daten))
        if dienst == "turn_on":
            h.states.setzen(START, "on")

    h.services = SimpleNamespace(async_call=async_call)
    return h
