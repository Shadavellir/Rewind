import sys, pathlib, tempfile, os

tmp = pathlib.Path(tempfile.mkdtemp(prefix="rewind-test-media-details-"))
os.environ["REWIND_DATA_DIR"] = str(tmp)
sys.path.insert(0, str((pathlib.Path(__file__).resolve().parent / "sidecar").resolve()))
sys.path.insert(0, str((pathlib.Path(__file__).resolve().parent / "sidecar/tests").resolve()))

import db, api, integrations as I

def check(name, cond): print(("PASS" if cond else "FAIL"), name); assert cond, name

db.init_db()

# --- exact copies from smoke_test.py lines 619-638
ANI_D = {"id": 777, "siteUrl": "https://anilist.co/anime/777",
         "title": {"romaji": "Sousou no Frieren", "english": "Frieren: Beyond Journey's End", "native": "葬送のフリーレン"},
         "description": "An elf mage.", "format": "TV", "status": "RELEASING", "duration": 24,
         "season": "FALL", "seasonYear": 2023, "source": "MANGA", "countryOfOrigin": "JP", "startDate": {"year": 2023, "month": 9, "day": 29},
         "genres": ["Adventure", "Drama"], "averageScore": 91,
         "studios": {"nodes": [{"name": "MADHOUSE"}]},
         "characters": {"edges": [{"node": {"name": {"full": "Frieren"}}, "voiceActors": [{"name": {"full": "Atsumi Tanezaki"}}]}]}}
TV_D = {"id": 1396, "name": "Breaking Bad", "original_name": "Breaking Bad", "overview": "A chemistry teacher turns to crime.",
        "genres": [{"name": "Drama"}, {"name": "Crime"}],
        "vote_average": 8.912, "vote_count": 14000, "first_air_date": "2008-01-20", "status": "Ended", "episode_run_time": [],
        "production_companies": [{"name": "Sony Pictures Television"}, {"name": "High Bridge"}], "origin_country": ["US"]}

class FakeResp:
    def __init__(self, data, code=200): self.data = data; self.status_code = code
    def json(self): return self.data

def fake_details(method, url, **kw):
    if "graphql.anilist.co" in url: return FakeResp({"data": {"Media": ANI_D if kw["json"]["variables"]["id"] == 777 else None}})
    if url.endswith("/tv/1396"): return FakeResp(TV_D)
    return FakeResp({}, 404)

I._request = fake_details
db.set_setting("enable_tmdb", "1"); db.set_setting("tmdb_api_key", "k" * 32)

# these ids are NOT added to the watchlist
m1 = api.media_details({"id": "anilist:777"})
m2 = api.media_details({"id": "tmdb:tv:1396"})
check("media_details: pre-add titles work, state ok", m1["state"] == "ok" and m2["state"] == "ok")
check("media_details: source detected", m1["details"]["source"] == "anilist" and m2["details"]["source"] == "tmdb")
check("media_details: idempotent", api.media_details({"id": "anilist:777"})["details"] == m1["details"])
check("media_details: unknown source -> error state", api.media_details({"id": "odd:1"})["state"] == "error")
check("media_details: missing id -> error state", api.media_details({"id": ""})["state"] == "error")

I._request = lambda *a, **k: (_ for _ in ()).throw(I.OfflineError("no network"))
check("media_details: offline -> offline state", api.media_details({"id": "anilist:777"})["state"] == "offline")
I._request = fake_details

from api import METHODS
check("media_details registered in METHODS", "media_details" in METHODS and METHODS["media_details"] is api.media_details)
print("ALL OK")
