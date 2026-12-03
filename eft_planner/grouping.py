"""Group active quests into raids by how close their objectives are on the map.

How it works:
  1. Every objective with a map position becomes one or more points (quest items
     with several possible spawns give several points; any one of them will do).
  2. Points on the same map are joined into "areas": two points are in the same
     area if a chain of points, each within `radius` metres of the next, links them.
  3. Each area is scored by how many quests you could finish there
     (a quest counts 1 if all its positioned objectives on that map are in the
     area, and half its in-area fraction if only some are).
  4. The best area becomes Raid 1, its objectives are marked done, and the
     scoring repeats for Raid 2, 3, ...
  5. Objectives on the map with no fixed spot ("kill 10 Rogues on Lighthouse")
     never decide the grouping. They are listed with every raid on that map.
"""

import math

from .data import HAND_IN_TYPES, target_key as _target_key, target_label

DEFAULT_RADIUS = 175.0  # metres (game units); roughly "the same part of the map"


def _dist(a, b):
    return math.hypot(a["x"] - b["x"], a["z"] - b["z"])


def _kind(obj):
    if obj["constraint"]:
        return "constraint"
    if obj["points"]:
        return "zoned"
    if obj["type"] in HAND_IN_TYPES or not obj["maps"]:
        return "handin"
    return "anywhere"


def _areas(points, radius):
    """Single-linkage clustering with union-find. Returns area index per point."""
    parent = list(range(len(points)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            if _dist(points[i], points[j]) <= radius:
                parent[find(i)] = find(j)
    roots = {}
    return [roots.setdefault(find(i), len(roots)) for i in range(len(points))]



def build_plan(tasks, radius=DEFAULT_RADIUS, only_map=None):
    """Return {"raids": [...], "handin_only": [...], "unplaced": [...]}."""
    # ---- collect positioned points per map
    by_map = {}  # map -> list of point dicts (with task/objective refs)
    for ti, t in enumerate(tasks):
        for oi, o in enumerate(t["objectives"]):
            if _kind(o) != "zoned":
                continue
            for p in o["points"]:
                if only_map and p["map"] != only_map:
                    continue
                by_map.setdefault(p["map"], []).append({**p, "ti": ti, "oi": oi})

    area_of = {}  # (map, point index) -> area id
    for m, pts in by_map.items():
        for idx, a in enumerate(_areas(pts, radius)):
            area_of[(m, idx)] = a

    remaining = {(p["ti"], p["oi"]) for pts in by_map.values() for p in pts}

    def required_on_map(ti, m):
        return {(ti, oi) for oi, o in enumerate(tasks[ti]["objectives"])
                if (ti, oi) in remaining and not o["optional"]
                and any(p["map"] == m for p in o["points"])}

    raids = []
    while True:
        best = None
        for m, pts in by_map.items():
            areas = {}
            for idx, p in enumerate(pts):
                if (p["ti"], p["oi"]) in remaining:
                    areas.setdefault(area_of[(m, idx)], []).append(p)
            for a, apts in areas.items():
                in_area = {(p["ti"], p["oi"]) for p in apts}
                score, quests = 0.0, {}
                for ti in {k[0] for k in in_area}:
                    req = required_on_map(ti, m)
                    mine = {k for k in in_area if k[0] == ti}
                    if req and req <= mine:
                        score += 1
                        quests[ti] = "full"
                    elif req:
                        frac = len(mine & req) / len(req)
                        score += 0.5 * frac
                        quests[ti] = "partial"
                    else:  # only optional objectives here
                        score += 0.1
                        quests[ti] = "optional"
                cx = sum(p["x"] for p in apts) / len(apts)
                cz = sum(p["z"] for p in apts) / len(apts)
                spread = max(math.hypot(p["x"] - cx, p["z"] - cz) for p in apts)
                cand = (score, -spread, m, a, apts, in_area, quests)
                if best is None or cand[:2] > best[:2]:
                    best = cand
        if not best or best[0] <= 0:
            break
        score, neg_spread, m, a, apts, in_area, quests = best
        raids.append({
            "map": m,
            "score": round(score, 2),
            "spread": round(-neg_spread),
            "points": apts,
            "objectives": in_area,
            "quests": quests,  # ti -> full/partial/optional
        })
        remaining -= in_area

    # ---- "anywhere on this map" objectives (kills with no zone, extracts, ...)
    anywhere = {}  # map -> {ti: [oi]}
    for ti, t in enumerate(tasks):
        for oi, o in enumerate(t["objectives"]):
            if _kind(o) == "anywhere":
                for m in o["maps"]:
                    if only_map and m != only_map:
                        continue
                    anywhere.setdefault(m, {}).setdefault(ti, []).append(oi)
    # Objectives like "kill BEARs on Lighthouse, Ground Zero, Reserve, Shoreline or Streets" count on
    # several maps. They ride along with raids already planned on any of those maps; a map only gets
    # its own raid if one of these quests would otherwise not appear anywhere (then the quest's own map).
    maps_with_raids = {r["map"] for r in raids}
    for ti in sorted({ti for per_map in anywhere.values() for ti in per_map}):
        maps = [m for m in anywhere if ti in anywhere[m]]
        if any(m in maps_with_raids for m in maps):
            continue
        home = tasks[ti]["map"] if tasks[ti]["map"] in maps else maps[0]
        raids.append({"map": home, "score": 0, "spread": 0, "points": [],
                      "objectives": set(), "quests": {}})
        maps_with_raids.add(home)

    def has_spot_on(ti, m):
        return any(_kind(o) == "zoned" and any(p["map"] == m for p in o["points"])
                   for o in tasks[ti]["objectives"])

    def attach_anywhere():
        """Which "anywhere" objectives belong to each raid.

        - A quest with no fixed spots on the map (Counteraction) rides along in every raid there.
        - A quest with a fixed spot (Nothing Fishy About This: find the SUV, then extract) belongs
          to the raid that covers that spot; its anywhere objectives are done in that raid.
        - Kill objectives of such a quest that are still open afterwards (e.g. kills put on hold)
          carry over to later raids on the map. Extracts don't carry over.
        """
        last = {}
        for i, r in enumerate(raids):
            for ti in r["quests"]:
                last[(ti, r["map"])] = i
        for i, r in enumerate(raids):
            m, r["anywhere"] = r["map"], {}
            for ti, ois in anywhere.get(m, {}).items():
                if ti in r["quests"] or not has_spot_on(ti, m):
                    r["anywhere"][ti] = list(ois)
                elif i > last.get((ti, m), -1):
                    carry = [oi for oi in ois if tasks[ti]["objectives"][oi]["type"] != "extract"]
                    if carry:
                        r["anywhere"][ti] = carry

    def find_conflicts():
        """conflicts[raid] = {fail task: {"targets": [...], "killers": {task, ...}}}"""
        for r in raids:
            kills = list(r["objectives"]) + [(ti, oi) for ti, ois in r["anywhere"].items() for oi in ois]
            r["conflicts"] = {}
            for fi, ft in enumerate(tasks):
                fail_keys = {_target_key(tg): tg for tg in ft["fail_kill_targets"]}
                for ti, oi in kills:
                    if ti == fi:
                        continue
                    for tg in tasks[ti]["objectives"][oi]["targets"]:
                        if _target_key(tg) in fail_keys:
                            c = r["conflicts"].setdefault(fi, {"targets": [], "killers": set()})
                            if fail_keys[_target_key(tg)] not in c["targets"]:
                                c["targets"].append(fail_keys[_target_key(tg)])
                            c["killers"].add(ti)

    attach_anywhere()
    find_conflicts()

    # ---- order: the raid that finishes a fail-prone quest goes before raids that would fail it
    for _ in range(len(raids) ** 2):
        moved = False
        for i in range(len(raids)):
            for j in range(i + 1, len(raids)):
                finishes = {t for t, s in raids[j]["quests"].items() if s == "full"}
                if finishes & set(raids[i]["conflicts"]):
                    raids.insert(i, raids.pop(j))
                    moved = True
                    break
            if moved:
                break
        if not moved:
            break

    attach_anywhere()  # carry-over depends on the final order
    find_conflicts()

    # ---- warnings, skipping quests that an earlier raid already finished
    finished = set()
    for r in raids:
        r["warnings"] = []
        r["hold_off"] = set()  # (ti, oi) kill objectives to skip this raid
        for fi, c in r["conflicts"].items():
            if fi in finished:
                continue
            bad = {_target_key(t) for t in c["targets"]}
            for ti in c["killers"]:
                for oi, o in enumerate(tasks[ti]["objectives"]):
                    if any(_target_key(tg) in bad for tg in o["targets"]):
                        r["hold_off"].add((ti, oi))
            who = sorted(tasks[t]["name"] for t in c["killers"])
            labels = sorted(set(target_label(t) for t in c["targets"]))
            what = labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]
            if fi in r["quests"]:
                r["warnings"].append(
                    f"Don't kill {what} this raid: it fails \"{tasks[fi]['name']}\". "
                    f"Leave those kills for {', '.join(who)} until it's turned in.")
            else:
                r["warnings"].append(
                    f"Killing {what} (for {', '.join(who)}) fails \"{tasks[fi]['name']}\", "
                    f"which isn't finished yet.")
        finished |= {t for t, s in r["quests"].items() if s == "full"}

    handin_only = [ti for ti, t in enumerate(tasks)
                   if t["objectives"] and all(_kind(o) in ("handin", "constraint") for o in t["objectives"])]
    placed = {ti for r in raids for ti in r["quests"]} | {ti for r in raids for ti in r["anywhere"]}
    unplaced = [ti for ti in range(len(tasks)) if ti not in placed and ti not in handin_only]
    return {"raids": raids, "handin_only": handin_only, "unplaced": unplaced}
