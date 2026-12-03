"""Test data in the json.tarkov.dev format (ids + separate English translation files).

Objective positions, extract positions, kill-target ids and fail conditions are copied
from the real json.tarkov.dev data (Dec 2026) for the quests in the two examples:
the hand-made Customs example and the Lighthouse screenshot. Objective wording for
the Customs quests is paraphrased; ids for items other than the MS2000 are made up.
"""

import json
from pathlib import Path

CUSTOMS, LIGHTHOUSE, STREETS = "56f40101d2720b2a4d8b45d6", "5704e4dad2720bb55b8b4567", "5714dc692459777137212e12"
RESERVE, SHORELINE, GROUND_ZERO = "5704e5fad2720bc05b8b4567", "5704e554d2720bac5b8b456e", "653e6760052c01c1c805532f"
MS2000 = "5991b51486f77447b112d44f"
ROGUE_TARGETS = ["bossKnight", "ExUsec", "exUsecFree", "followerBigPipe", "followerBirdEye"]

TASKS_EN, ITEMS_EN = {}, {}
_n = [0]


def _id(prefix):
    _n[0] += 1
    return f"{prefix}{_n[0]:04d}"


def _pos(x, z):
    return {"x": x, "y": 0.0, "z": z}


def obj(typ, text, maps=(), zones=(), locations=(), optional=False, count=1, **extra):
    oid = _id("o")
    TASKS_EN[oid] = text
    o = {"id": oid, "description": oid, "type": typ, "count": count, "optional": optional,
         "maps": list(maps), "zones": [{"id": _id("z"), "map": m, "position": _pos(x, z)} for m, x, z in zones]}
    if locations:
        by_map = {}
        for m, x, z in locations:
            by_map.setdefault(m, []).append(_pos(x, z))
        o["possibleLocations"] = [{"map": m, "positions": ps} for m, ps in by_map.items()]
    o.update(extra)
    return o


def item(name, iid=None):
    iid = iid or _id("i")
    ITEMS_EN[f"{iid} Name"] = name
    return iid


def task(name, trader, map_id, objectives, fail=()):
    tid = _id("t")
    TASKS_EN[f"{tid} name"] = name
    return {"id": tid, "name": f"{tid} name", "trader": trader, "map": map_id,
            "wikiLink": "https://escapefromtarkov.fandom.com/wiki/" + name.replace(" ", "_"),
            "objectives": objectives, "failConditions": list(fail)}


def build():
    TASKS_EN.clear(), ITEMS_EN.clear()
    _n[0] = 0
    C, LH = CUSTOMS, LIGHTHOUSE
    marker = item("MS2000 Marker", MS2000)
    cargo_spots = [(-184, -133), (148, -68), (60, -66), (116, -38), (103, -65), (67, -60), (65, -48)]
    tasks = [
        # ---------------- Customs (the hand-made example)
        task("Abandoned Cargo", "prapor", C, [
            obj("mark", "Locate and mark the abandoned cargo with an MS2000 Marker on Customs", [C],
                zones=[(C, x, z) for x, z in cargo_spots], markerItem=marker),
            obj("visit", "Check the first possible cargo location", [C], zones=[(C, 148, -68)], optional=True),
            obj("visit", "Check the far cargo location", [C], zones=[(C, -184, -133)], optional=True)]),
        task("Shipment Tracking", "prapor", C, [
            obj("findQuestItem", "Locate and obtain the shipment documents on Customs", [C],
                locations=[(C, 91, -55), (C, 90, -58), (C, 91, -56), (C, 90, -60)], questItem=_id("q")),
            obj("giveQuestItem", "Hand over the documents")]),
        task("Private Club", "skier", C, [
            obj("findQuestItem", "Locate and obtain the club ledger on Customs", [C],
                locations=[(C, 50, -58), (C, 47, -58), (C, 45, -58)], questItem=_id("q")),
            obj("giveQuestItem", "Hand over the ledger")]),
        task("The Courier", "prapor", C, [
            obj("plantItem", "Stash the package at the drop point on Customs", [C], zones=[(C, 425, 28)],
                items=[item("Courier package")])]),
        task("The Huntsman Path - Trophy", "jaeger", C, [
            obj("shoot", "Locate and neutralize Reshala on Customs", [C], targetNames=["bossBully"]),
            obj("giveItem", "Hand over Reshala's Golden TT")]),
        # ---------------- Lighthouse (the screenshot)
        task("The Huntsman Path - Outcasts", "jaeger", LH, [
            obj("shoot", "Eliminate Rogues on Lighthouse", [LH], count=10, targetNames=ROGUE_TARGETS)]),
        task("The Huntsman Path - Administrator", "jaeger", LH, [
            obj("useItem", "Launch a yellow signal flare at the train station on Lighthouse", [LH], zones=[(LH, -6, -872)],
                useAny=[item("Signal pistol flare (yellow)")]),
            obj("shoot", "Eliminate any target at the train station territory on Lighthouse", [LH], zones=[(LH, -39, -863)],
                count=6, targetNames=["Any"])]),
        task("The Huntsman Path - Administrator", "jaeger", STREETS, [
            obj("shoot", "Eliminate any target at the Pinewood hotel on Streets of Tarkov", [STREETS],
                zones=[(STREETS, 0, 0)], targetNames=["Any"])]),
        task("Gifts from Tarkov", "peacekeeper", LH, [
            obj("mark", "Locate and mark the TerraGroup cargo with an MS2000 Marker on Lighthouse", [LH],
                zones=[(LH, 137, 48)], markerItem=marker),
            obj("shoot", "Eliminate any target with an M203 grenade launcher on Lighthouse or Reserve", [LH, RESERVE],
                count=10, targetNames=["Any"])]),
        task("A Familiar Face...", "skier", LH, [
            obj("extract", "Survive and extract from Lighthouse through the Armored Train", [LH], exitName="EXFIL_Train")]),
        task("Bullshit", "skier", LH, [
            obj("plantItem", "Stash an AXMC sniper rifle in the trash bags at the chalet tennis court on Lighthouse", [LH],
                zones=[(LH, -62, 133)], items=[item("Accuracy International AXMC .338 LM bolt-action sniper rifle")]),
            obj("globalVariable", "You must not kill Rogues or The Goons on Lighthouse while the task is active", optional=True),
            obj("plantItem", "Stash a Roler Submariner gold wrist watch in the trash bags at the chalet tennis court on Lighthouse", [LH],
                zones=[(LH, -62, 133)], items=[item("Roler Submariner gold wrist watch")]),
            obj("plantItem", "Stash a Military flash drive in the trash bags at the chalet tennis court on Lighthouse", [LH],
                zones=[(LH, -62, 133)], items=[item("Military flash drive")])],
            fail=[{"id": _id("f"), "type": "shoot", "description": "", "targetNames": ROGUE_TARGETS[:2] + ROGUE_TARGETS[3:]}]),
        task("Stimulating Demand", "skier", LH, [
            obj("shoot", "Eliminate Rogues or The Goons with 7.62x54R caliber weapons on Lighthouse", [LH], count=5,
                targetNames=ROGUE_TARGETS),
            obj("findQuestItem", "Locate and obtain the cargo package at the Rogue chalets on Lighthouse", [LH],
                locations=[(LH, -122, 95)], questItem=_id("q")),
            obj("giveQuestItem", "Hand over the package")]),
        task("Top Secret", "skier", LH, [
            obj("visit", "Locate the radar station commandant's office on Lighthouse", [LH], zones=[(LH, 353, 548)],
                requiredKeys=[[item("Radar station commandant room key")]]),
            obj("findQuestItem", "Locate and obtain the HDD with archived flight routes", [LH],
                locations=[(LH, 353, 546)], questItem=_id("q")),
            obj("giveQuestItem", "Hand over the drive")]),
        task("Invasive Therapy", "therapist", LH, [
            obj("giveItem", "Hand over 5 found in raid P22 (Product 22) stimulant injectors", count=5),
            obj("findItem", "Find 5 P22 (Product 22) stimulant injectors in raid", optional=True, count=5),
            obj("plantItem", "Stash any Obdolbos cocktail injector in the med bay at the upper Rogue chalet on Lighthouse", [LH],
                zones=[(LH, -121, 80)], items=[item("Obdolbos cocktail injector")]),
            obj("plantItem", "Stash any Obdolbos cocktail injector in the guest hall supplies at the upper Rogue chalet on Lighthouse", [LH],
                zones=[(LH, -123, 97)], items=[item("Obdolbos cocktail injector")]),
            obj("plantItem", "Stash any Obdolbos cocktail injector in the ammo stockpile at the lower Rogue chalet on Lighthouse", [LH],
                zones=[(LH, -80, -88)], items=[item("Obdolbos cocktail injector")])]),
        task("Counteraction", "peacekeeper", LH, [
            obj("shoot", "Eliminate BEAR PMC operatives on Lighthouse, Ground Zero, Reserve, Shoreline, or Streets of Tarkov",
                [LH, GROUND_ZERO, RESERVE, SHORELINE, STREETS], count=20, targetNames=["pmcBEAR"])]),
    ]

    def ext(name, x, z, faction="pmc"):
        key = f"EXFIL_{name}"
        maps_en[key] = name
        return {"name": key, "faction": faction, "position": _pos(x, z)}

    maps_en = {f"{CUSTOMS} Name": "Customs", f"{LIGHTHOUSE} Name": "Lighthouse", f"{STREETS} Name": "Streets of Tarkov",
               "bossKnight": "Knight", "bossBully": "Reshala"}
    maps = {"maps": {
        CUSTOMS: {"id": CUSTOMS, "name": f"{CUSTOMS} Name", "normalizedName": "customs", "extracts": [
            ext("Crossroads", -336, -86), ext("RUAF Roadblock", -10, -138), ext("ZB-1013", 201, -153),
            ext("ZB-1011", 622, -126), ext("Trailer Park", -316, -233), ext("Dorms V-Ex", 181, 213),
            ext("Old Gas Station", 310, -174), ext("Smugglers' Boat", -42, 123), ext("Railroad to Reserve", 489, 221)]},
        LIGHTHOUSE: {"id": LIGHTHOUSE, "name": f"{LIGHTHOUSE} Name", "normalizedName": "lighthouse", "extracts": [
            ext("Armored Train", 6, -869, "shared"), ext("Southern Road", -296, 421), ext("Mountain Pass", -189, -64),
            ext("Passage by the Lake", -377, -643), ext("Northern Checkpoint", 115, -989), ext("Path to Shoreline", -364, -121)]},
        STREETS: {"id": STREETS, "name": f"{STREETS} Name", "normalizedName": "streets-of-tarkov", "extracts": []},
        RESERVE: {"id": RESERVE, "name": "Reserve", "normalizedName": "reserve", "extracts": []},
        SHORELINE: {"id": SHORELINE, "name": "Shoreline", "normalizedName": "shoreline", "extracts": []},
        GROUND_ZERO: {"id": GROUND_ZERO, "name": "Ground Zero", "normalizedName": "ground-zero", "extracts": []},
    }, "mobs": {"bossKnight": {"id": "bossKnight", "name": "bossKnight"}, "bossBully": {"id": "bossBully", "name": "bossBully"}}}
    traders = {t: {"id": t, "name": f"{t} Nickname"} for t in ("prapor", "skier", "jaeger", "peacekeeper", "therapist")}
    traders_en = {f"{t} Nickname": t.title() for t in traders}
    return {"tasks": {"tasks": {t["id"]: t for t in tasks}}, "tasks_en": dict(TASKS_EN), "maps": maps,
            "maps_en": maps_en, "items_en": dict(ITEMS_EN), "traders": traders, "traders_en": traders_en}


if __name__ == "__main__":
    out = Path(__file__).parent / "fixtures" / "tarkov_json_sample.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(build(), indent=1))
    print(f"wrote {out}")
