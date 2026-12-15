"""Read-only access to the named ratings Gen already synced into Kodi."""
from database import dbio
from . import utils

API_PATH = "/api/v1/items/ratings"
MEDIA_TYPES = frozenset(("movie", "tvshow", "episode", "musicvideo"))
MAX_IDS = 80
TASK = "ratings_api"
DB_TIMEOUT = 0.25


class QueryError(Exception):
    def __init__(self, Status, Code):
        super().__init__(Code)
        self.status = Status
        self.code = Code


def get_items(KodiType, KodiIds):
    if utils.SystemShutdown or "video" not in utils.DatabaseFiles:
        raise QueryError(503, "unavailable")

    videodb = dbio.DBOpenRO("video", TASK, DB_TIMEOUT)
    try:
        Rows = videodb.get_ratings(KodiType, KodiIds)
        Ratings = dict.fromkeys(KodiIds, {})
        for MediaId, RatingType, Rating in Rows:
            if RatingType in videodb.ManagedRatingTypes and MediaId in Ratings:
                Ratings[MediaId][RatingType] = Rating
    finally:
        dbio.DBCloseRO("video", TASK)

    return {"type": KodiType, "items": [{"dbid": KodiId, "ratings": Ratings[KodiId]} for KodiId in KodiIds]}
