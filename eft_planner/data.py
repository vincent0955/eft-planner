"""Fetch and cache quest + map data from tarkov.dev, and normalize it.

Data comes from the static JSON files that tarkov.dev's own website loads
(https://json.tarkov.dev/<mode>/<file>). Quest text lives in separate
"_en" translation files, keyed by ids, so normalizing means looking those up.

Everything downstream works on the normalized shape returned by `load_tasks`:

    task = {
        "id", "name", "trader", "wiki", "map",           # map = normalizedName or None
        "objectives": [ {
            "id", "type", "description", "optional",
            "maps": [normalizedName, ...],
            "points": [ {"map", "x", "y", "z"}, ... ],   # alternatives: any one will do
            "keys": [[key name, ...], ...],              # each inner list = "one of"
            "bring": [item name, ...],                   # markers, items to stash, flares
            "targets": [target id, ...],                 # for kill objectives (raw game ids)
            "constraint": bool,                          # "You must not kill ..." style lines
        } ],
        "fail_kill_targets": [target id, ...],           # killing these fails the quest
    }
"""

import gzip
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

JSON_BASE = "https://json.tarkov.dev"
FILES = ("tasks", "tasks_en", "maps", "maps_en", "items_en", "traders", "traders_en")
MAPS_META_URL = "https://raw.githubusercontent.com/the-hideout/tarkov-dev/main/src/data/maps.json"
SVG_FALLBACK_URL = "https://raw.githubusercontent.com/the-hideout/tarkov-dev-svg-maps/main/{name}"

PKG_DIR = Path(__file__).resolve().parent
CACHE_DIR = PKG_DIR.parent / "cache"
TASK_CACHE_HOURS = 12
META_CACHE_HOURS = 24 * 7

USER_AGENT = "eft-planner/0.2 (personal quest planner)"


# ---------------------------------------------------------------- http + cache

class ApiUnavailable(Exception):
    """tarkov.dev couldn't be reached or returned an error, and there's no cached copy."""


def _http(url, timeout=90):
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept": "application/json, */*", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body
    except urllib.error.HTTPError as exc:  # include the server's message, not just the status
        detail = exc.read().decode("utf-8", "replace")[:300].strip()
        raise RuntimeError(f"HTTP {exc.code}: {detail or exc.reason}") from None


def _fresh(path, hours):
    return path.exists() and (time.time() - path.stat().st_mtime) < hours * 3600


def _cached_fetch(path, hours, fetch, refresh=False):
    """Return cached bytes if fresh, else fetch. Falls back to a stale cache on errors."""
    if not refresh and _fresh(path, hours):
        return path.read_bytes()
    try:
        raw = fetch()
    except Exception as exc:  # network down, site hiccup, etc.
        if path.exists():
            print(f"[data] fetch failed ({exc}); using older cache {path.name}")
            return path.read_bytes()
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw


def _with_retries(fetch, label):
    delays = [3, 8]  # short retries for brief hiccups
    while True:
        try:
            return fetch()
        except Exception as exc:
            if not delays:
                raise
            print(f"[data] {label} failed ({exc}); retrying in {delays[0]}s...")
            time.sleep(delays.pop(0))


# ---------------------------------------------------------------- raw fetches

def _trim_maps(raw_bytes):
    """The maps file is ~9 MB (loot, spawns...). Keep only what the planner uses."""
    data = json.loads(raw_bytes)["data"]
    maps = data.get("maps") or {}
    maps = maps.values() if isinstance(maps, dict) else maps
    mobs = data.get("mobs") or {}
    mobs = mobs.values() if isinstance(mobs, dict) else mobs
    slim = {
        "maps": {m["id"]: {
            "id": m["id"], "name": m.get("name"), "normalizedName": m.get("normalizedName"),
            "extracts": [{k: e.get(k) for k in ("name", "faction", "position")} for e in m.get("extracts") or []],
        } for m in maps},
        "mobs": {b["id"]: {"id": b["id"], "name": b.get("name")} for b in mobs if b.get("id")},
    }
    return json.dumps({"data": slim}).encode()


def fetch_bundle(game_mode="regular", refresh=False):
    """All the JSON files the planner needs, as {file name: its "data" object}. Cached 12h."""
    bundle = {}
    for name in FILES:
        path = CACHE_DIR / f"json-{game_mode}-{name}.json"
        url = f"{JSON_BASE}/{game_mode}/{name}"

        def fetch(url=url, name=name):
            raw = _with_retries(lambda: _http(url), f"downloading {name}")
            if name == "maps":
                raw = _trim_maps(raw)
            json.loads(raw)  # make sure it's valid before caching it
            return raw

        try:
            payload = json.loads(_cached_fetch(path, TASK_CACHE_HOURS, fetch, refresh))
        except Exception as exc:
            raise ApiUnavailable(
                f"Couldn't download quest data from tarkov.dev ({url}: {exc}).\n"
                "Check that https://tarkov.dev loads in your browser, then try again.\n"
                "Once one run succeeds, the data is cached and later runs work offline."
            ) from None
        bundle[name] = payload.get("data", payload)
    return bundle


def load_maps_meta(refresh=False):
    """Map rendering metadata (coordinate transform, bounds, svg path) keyed by map name."""
    bundled = json.loads((PKG_DIR / "maps_meta.json").read_text())
    path = CACHE_DIR / "maps-meta.json"
    try:
        raw = json.loads(_cached_fetch(path, META_CACHE_HOURS, lambda: _http(MAPS_META_URL), refresh))
    except Exception:
        return bundled
    keep = ("transform", "coordinateRotation", "bounds", "svgBounds", "svgPath", "svgLayer")
    meta = {}
    for group in raw:
        for m in group.get("maps", []):
            if m.get("projection") == "interactive":
                meta[group["normalizedName"]] = {k: m[k] for k in keep if k in m}
    return meta or bundled


def meta_for(map_name, meta):
    """Find render metadata for a map name (handles ground-zero-21, night-factory...)."""
    if not map_name:
        return None
    candidates = [map_name, re.sub(r"-\d+$", "", map_name), map_name.replace("night-", "")]
    for c in candidates:
        if c in meta:
            return meta[c]
    return None


def load_svg(map_meta, refresh=False):
    """Map SVG with only the base (ground) layer kept. Returns text or None."""
    url = (map_meta or {}).get("svgPath")
    if not url:
        return None
    name = url.rsplit("/", 1)[-1]
    path = CACHE_DIR / "svg" / name

    def fetch():
        try:
            return _http(url)
        except Exception:
            return _http(SVG_FALLBACK_URL.format(name=name))

    try:
        text = _cached_fetch(path, META_CACHE_HOURS, fetch, refresh).decode("utf-8")
    except Exception as exc:
        print(f"[data] could not load map image {name}: {exc}")
        return None
    return strip_svg_layers(text, map_meta.get("svgLayer"))


def strip_svg_layers(svg_text, base_layer):
    """Drop top-level <g id=...> groups other than the base layer (upper floors etc.)."""
    import xml.etree.ElementTree as ET

    if not base_layer:
        return svg_text
    try:
        ET.register_namespace("", "http://www.w3.org/2000/svg")
        ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return svg_text
    for child in list(root):
        tag = child.tag.rsplit("}", 1)[-1]
        if tag != "g" or not child.get("id"):
            continue
        keep_with = child.get("data-keep-with-group")
        if child.get("id") != base_layer and keep_with != base_layer:
            root.remove(child)
    return ET.tostring(root, encoding="unicode")


# ---------------------------------------------------------------- normalize

CONSTRAINT_RE = re.compile(r"^\s*(you must not|do not|don't|without killing)", re.I)
HAND_IN_TYPES = {"giveItem", "giveQuestItem", "sellItem", "traderLevel", "traderStanding",
                 "taskStatus", "skill", "experience", "playerLevel", "globalVariable", "dialogue"}

# Readable names for kill targets (the data uses raw game ids). Bosses come from the maps file.
TARGET_LABELS = {
    "any": "anyone", "savage": "Scavs", "anypmc": "PMCs", "pmcbear": "BEAR PMCs", "pmcusec": "USEC PMCs",
    "exusec": "Rogues", "exusecfree": "Rogues", "pmcbot": "Raiders", "marksman": "Scav snipers",
    "sectantwarrior": "Cultists", "sectantpriest": "Cultist priests",
    "followerbigpipe": "The Goons", "followerbirdeye": "The Goons", "bossknight": "The Goons",
}


def target_key(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def target_label(name):
    return TARGET_LABELS.get(target_key(name), name)


def _as_list(v):
    return list(v.values()) if isinstance(v, dict) else list(v or [])


class _Normalizer:
    def __init__(self, bundle):
        self.tasks_en = bundle.get("tasks_en") or {}
        self.maps_en = bundle.get("maps_en") or {}
        self.items_en = bundle.get("items_en") or {}
        self.traders_en = bundle.get("traders_en") or {}
        maps_data = bundle.get("maps") or {}
        self.map_by_id = {m["id"]: m for m in _as_list(maps_data.get("maps"))}
        for mob in _as_list(maps_data.get("mobs")):
            label = self.maps_en.get(mob.get("name"))
            if label and target_key(mob["id"]) not in TARGET_LABELS:
                TARGET_LABELS[target_key(mob["id"])] = label
        traders = bundle.get("traders") or {}
        traders = traders.get("traders", traders) if isinstance(traders, dict) else traders
        self.trader_by_id = {t["id"]: t for t in _as_list(traders) if isinstance(t, dict) and "id" in t}

    def tr(self, key):
        if not key:
            return ""
        for d in (self.tasks_en, self.items_en, self.maps_en, self.traders_en):
            if key in d:
                return d[key]
        return key

    def map_name(self, map_id):
        m = self.map_by_id.get(map_id)
        return m.get("normalizedName") if m else None

    def item_name(self, item_id):
        return (self.items_en.get(f"{item_id} Name") or self.tasks_en.get(f"{item_id} Name") or str(item_id))

    def objective(self, o):
        points = []
        for z in o.get("zones") or []:
            if z and z.get("position"):
                points.append({"map": self.map_name(z.get("map")), **z["position"]})
        for loc in o.get("possibleLocations") or []:
            m = self.map_name(loc.get("map"))
            for p in loc.get("positions") or []:
                points.append({"map": m, **p})
        maps = [n for n in (self.map_name(i) for i in o.get("maps") or []) if n]
        for p in points:  # zone without a known map inherits the objective's map
            if not p["map"] and len(maps) == 1:
                p["map"] = maps[0]

        bring = []
        if o.get("markerItem"):
            bring.append(self.item_name(o["markerItem"]))
        if o.get("type") == "plantItem" and o.get("items") and len(o["items"]) <= 3:
            bring += [self.item_name(i) for i in o["items"]]
        if o.get("useAny"):
            bring += [self.item_name(i) for i in o["useAny"][:3]]

        desc = self.tr(o.get("description"))
        if o.get("count") and o.get("count") > 1 and str(o["count"]) not in desc:
            desc = f"{desc} (x{o['count']})"
        return {
            "id": o.get("id"),
            "type": o.get("type"),
            "description": desc,
            "optional": bool(o.get("optional")),
            "maps": maps,
            "points": [p for p in points if p.get("map")],
            "keys": [[self.item_name(i) for i in alts] for alts in (o.get("requiredKeys") or []) if alts],
            "bring": [b for b in bring if b],
            "targets": o.get("targetNames") or [],
            "constraint": bool(CONSTRAINT_RE.match(desc)),
        }

    def task(self, t):
        objectives = [self.objective(o) for o in t.get("objectives") or []]
        fail_targets = []
        for f in t.get("failConditions") or []:
            if f.get("type") == "shoot":
                fail_targets += f.get("targetNames") or []
        for o in objectives:  # "You must not kill Rogues..." written as a kill objective
            if o["constraint"] and o["targets"]:
                fail_targets += o["targets"]
        trader = self.trader_by_id.get(t.get("trader")) or {}
        return {
            "id": t.get("id"),
            "name": self.tr(t.get("name")),
            "trader": self.tr(trader.get("name")) if trader else "",
            "wiki": t.get("wikiLink"),
            "map": self.map_name(t.get("map")),
            "objectives": objectives,
            "fail_kill_targets": sorted(set(fail_targets)),
        }


def load_tasks(game_mode="regular", refresh=False, bundle=None):
    """Return (tasks, maps) in normalized form. `bundle` lets tests pass a fixture."""
    bundle = bundle if bundle is not None else fetch_bundle(game_mode, refresh)
    n = _Normalizer(bundle)
    tasks = [n.task(t) for t in _as_list((bundle.get("tasks") or {}).get("tasks")) if t]
    maps = {}
    for m in n.map_by_id.values():
        if not m.get("normalizedName"):
            continue
        maps[m["normalizedName"]] = {
            "name": n.tr(m.get("name")),
            "extracts": [{"name": n.tr(e.get("name")), "faction": e.get("faction"), "position": e["position"]}
                         for e in m.get("extracts") or [] if e.get("position")],
        }
    return tasks, maps
