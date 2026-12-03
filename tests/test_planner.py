import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fixture  # noqa: E402
from eft_planner import data, grouping, matching  # noqa: E402


def load():
    return data.load_tasks(bundle=fixture.build())


def by_name(tasks, *names, map_name=None):
    out = []
    for n in names:
        out.append(next(t for t in tasks if t["name"] == n and (map_name is None or t["map"] == map_name)))
    return out


class CustomsExample(unittest.TestCase):
    """The hand-made example: three quests share an area, two are elsewhere."""

    def test_first_raid_is_the_three_close_quests(self):
        tasks, _ = load()
        active = by_name(tasks, "Abandoned Cargo", "Shipment Tracking", "Private Club",
                         "The Courier", "The Huntsman Path - Trophy")
        plan = grouping.build_plan(active)
        raid1 = {active[t]["name"] for t in plan["raids"][0]["quests"]}
        raid2 = {active[t]["name"] for t in plan["raids"][1]["quests"]}
        self.assertEqual(raid1, {"Abandoned Cargo", "Shipment Tracking", "Private Club"})
        # Reshala has no fixed spot in the data, so Trophy rides along as "anywhere on Customs"
        self.assertEqual(raid2, {"The Courier"})
        anywhere = {active[t]["name"] for t in plan["raids"][0]["anywhere"]}
        self.assertIn("The Huntsman Path - Trophy", anywhere)

    def test_small_radius_splits_the_group(self):
        tasks, _ = load()
        active = by_name(tasks, "Abandoned Cargo", "Shipment Tracking", "Private Club")
        plan = grouping.build_plan(active, radius=5)
        self.assertGreater(len(plan["raids"]), 1)


class LighthouseScreenshot(unittest.TestCase):
    NAMES = ["The Huntsman Path - Outcasts", "The Huntsman Path - Administrator", "Gifts from Tarkov",
             "A Familiar Face", "Bullshit", "Stimulating Demand", "Top Secret", "Invasive Therapy", "Counteraction"]

    def active(self):
        tasks, _ = load()
        active, _ = matching.match_names(self.NAMES, tasks, map_hint="lighthouse")
        return active

    def test_bullshit_conflict_is_flagged(self):
        active = self.active()
        plan = grouping.build_plan(active)
        names = lambda r: {active[t]["name"] for t in r["quests"]}
        bull = next(i for i, r in enumerate(plan["raids"]) if "Bullshit" in names(r))
        raid = plan["raids"][bull]
        # the Bullshit raid says not to kill Rogues, and marks the Rogue kill objectives "hold off"
        self.assertTrue(any("Don't kill Rogues or The Goons" in w and "Bullshit" in w for w in raid["warnings"]))
        held = {active[ti]["name"] for ti, oi in raid["hold_off"]}
        self.assertEqual(held, {"Stimulating Demand", "The Huntsman Path - Outcasts"})
        # raids after Bullshit is finished don't repeat the warning
        for r in plan["raids"][bull + 1:]:
            self.assertEqual(r["warnings"], [])

    def test_real_positions_group_the_chalet_quests(self):
        # On the real map, the tennis court stash (Bullshit) is ~70 m from the Rogue chalets,
        # so Bullshit, Invasive Therapy's stashes and the Stimulating Demand cargo are one raid.
        active = self.active()
        plan = grouping.build_plan(active)
        groups = [{active[t]["name"] for t in r["quests"]} for r in plan["raids"]]
        self.assertEqual(groups[0], {"Bullshit", "Invasive Therapy", "Stimulating Demand"})
        self.assertIn({"The Huntsman Path - Administrator"}, groups)
        self.assertIn({"Top Secret"}, groups)

    def test_anywhere_quests_ride_along(self):
        active = self.active()
        plan = grouping.build_plan(active)
        anywhere = {active[t]["name"] for t in plan["raids"][0]["anywhere"]}
        self.assertIn("Counteraction", anywhere)
        self.assertIn("A Familiar Face...", anywhere)


def _t(name, objectives, fail=()):
    return {"id": name, "name": name, "trader": "", "wiki": "", "map": "shoreline",
            "objectives": objectives, "fail_kill_targets": list(fail)}


def _o(typ, desc, x=None, z=None, targets=(), maps=("shoreline",)):
    pts = [] if x is None else [{"map": "shoreline", "x": x, "y": 0, "z": z}]
    return {"id": desc, "type": typ, "description": desc, "optional": False, "maps": list(maps),
            "points": pts, "keys": [], "bring": [], "targets": list(targets), "constraint": False}


class AnywhereObjectives(unittest.TestCase):
    """'Locate the SUV, then survive and extract' must not ride along in other raids."""

    def plan(self):
        tasks = [
            _t("Nothing Fishy About This", [_o("visit", "Locate Ragman's SUV on Shoreline", 400, 400),
                                            _o("extract", "Survive and extract from the location")]),
            _t("Health resort quest A", [_o("visit", "Check room A", -100, 50)]),
            _t("Health resort quest B", [_o("visit", "Check room B", -90, 60)]),
            _t("Kill Scavs anywhere", [_o("shoot", "Eliminate Scavs on Shoreline", targets=["Savage"])]),
        ]
        return tasks, grouping.build_plan(tasks)

    def test_fixed_spot_quest_stays_in_its_own_raid(self):
        tasks, plan = self.plan()
        names = lambda ids: {tasks[t]["name"] for t in ids}
        resort = next(r for r in plan["raids"] if "Health resort quest A" in names(r["quests"]))
        suv = next(r for r in plan["raids"] if "Nothing Fishy About This" in names(r["quests"]))
        self.assertNotIn("Nothing Fishy About This", names(resort["anywhere"]))
        self.assertIn("Kill Scavs anywhere", names(resort["anywhere"]))   # no fixed spot: rides along
        self.assertIn("Nothing Fishy About This", names(suv["anywhere"]))  # its extract is done in its raid

    def test_leftover_kills_carry_over_but_extracts_dont(self):
        tasks, active_names = load()[0], LighthouseScreenshot.NAMES
        active, _ = matching.match_names(active_names, tasks, map_hint="lighthouse")
        plan = grouping.build_plan(active)
        sd = next(i for i, t in enumerate(active) if t["name"] == "Stimulating Demand")
        later = plan["raids"][1:]
        self.assertTrue(later and all(sd in r["anywhere"] for r in later))       # Rogue kills on hold in raid 1
        for r in later:
            self.assertTrue(all(active[sd]["objectives"][oi]["type"] == "shoot" for oi in r["anywhere"][sd]))


class MultiMapObjectives(unittest.TestCase):
    """'Kill BEARs on Lighthouse, Ground Zero, Reserve...' must not invent raids on those other maps."""

    def test_no_raids_on_other_maps_when_quest_already_planned(self):
        tasks, _ = load()
        active, _ = matching.match_names(LighthouseScreenshot.NAMES, tasks, map_hint="lighthouse")
        plan = grouping.build_plan(active)
        self.assertEqual({r["map"] for r in plan["raids"]}, {"lighthouse"})
        counter = next(i for i, t in enumerate(active) if t["name"] == "Counteraction")
        self.assertTrue(all(counter in r["anywhere"] for r in plan["raids"]))

    def test_anywhere_only_quest_gets_one_raid_on_its_own_map(self):
        t = _t("BEAR hunt", [_o("shoot", "Kill BEARs on Woods or Reserve", targets=["pmcBEAR"], maps=("woods", "reserve"))])
        t["map"] = "reserve"
        plan = grouping.build_plan([t])
        self.assertEqual([r["map"] for r in plan["raids"]], ["reserve"])


class Matching(unittest.TestCase):
    def test_ocr_quirks(self):
        tasks, maps = load()
        map_names = {k: v["name"] for k, v in maps.items()}
        # rows exactly as RapidOCR read the real screenshot (spaces dropped, truncation, 'activel')
        rows = [[("TheHuntsmanPath-Outcasts", 247, 47, 20, .9), ("Lighthouse", 768, 44, 20, .9), ("active!", 937, 45, 20, .8)],
                [("The HuntsmanPath-Administrator", 248, 150, 20, .9), ("Lighthouse", 770, 149, 20, .9)],
                [("AFamiliar Face..", 246, 356, 20, .9), ("Lighthouse", 768, 354, 20, .9)],
                [("Stimulating Demand", 245, 558, 20, .9), ("activel", 937, 561, 20, .7)]]
        active, report = matching.match_rows(rows, tasks, map_names)
        self.assertEqual([t["name"] for t in active], ["The Huntsman Path - Outcasts", "The Huntsman Path - Administrator",
                                                        "A Familiar Face...", "Stimulating Demand"])
        self.assertEqual(active[1]["map"], "lighthouse")  # picked the Lighthouse version, not Streets


    def test_same_name_versions_follow_the_other_quests_map(self):
        tasks, _ = load()
        # Streets version listed first, so a plain first-match would pick the wrong one
        tasks.sort(key=lambda t: t["map"] != "streets-of-tarkov")
        active, _ = matching.match_names(["Bullshit", "The Huntsman Path - Administrator", "Top Secret"], tasks)
        admin = next(t for t in active if t["name"] == "The Huntsman Path - Administrator")
        self.assertEqual(admin["map"], "lighthouse")


class Svg(unittest.TestCase):
    def test_strip_layers(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><style>.a{}</style>'
               '<g id="Ground_Level"><rect/></g><g id="Second_Floor"><rect/></g></svg>')
        out = data.strip_svg_layers(svg, "Ground_Level")
        self.assertIn("Ground_Level", out)
        self.assertNotIn("Second_Floor", out)


if __name__ == "__main__":
    unittest.main()
