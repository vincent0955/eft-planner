"""EFT raid planner.

  python plan.py                     # use the screenshot on your clipboard (Win+Shift+S)
  python plan.py --watch             # stay open: new plan every time you snip or press PrtScn in game
  python plan.py screenshot.png      # use a screenshot file
  python plan.py --names "Bullshit, Top Secret, Invasive Therapy"
  python plan.py --radius 250 --pve --no-open

Writes raid-plan.html (next to this script unless --out is given) and opens it.
"""

import argparse
import sys
import webbrowser
from pathlib import Path

from eft_planner import capture, data, grouping, matching, render

HERE = Path(__file__).resolve().parent
CLIP_PATH = HERE / "cache" / "clipboard.png"


def parse_args(argv):
    ap = argparse.ArgumentParser(description="Group your active Tarkov quests into raids.")
    ap.add_argument("screenshot", nargs="?", help="screenshot file (default: the image on your clipboard)")
    ap.add_argument("--names", help="comma-separated quest names instead of a screenshot")
    ap.add_argument("--watch", action="store_true",
                    help="keep running and plan every new clipboard image or in-game screenshot")
    ap.add_argument("--screens-dir", help="folder to watch for new screenshots "
                    "(default: Documents\\Escape from Tarkov\\Screenshots if it exists)")
    ap.add_argument("--map", help="only plan this map (e.g. customs, lighthouse)")
    ap.add_argument("--radius", type=float, default=grouping.DEFAULT_RADIUS,
                    help=f"how close objectives must be to count as one area, in metres (default {grouping.DEFAULT_RADIUS:g})")
    ap.add_argument("--pve", action="store_true", help="use PvE quest data")
    ap.add_argument("--refresh", action="store_true", help="ignore the 12h data cache")
    ap.add_argument("--out", default=str(HERE / "raid-plan.html"))
    ap.add_argument("--no-open", action="store_true", help="don't open the page in a browser")
    ap.add_argument("--fixture", help=argparse.SUPPRESS)  # offline testing with saved API json
    return ap.parse_args(argv)


def load_data(args):
    bundle = None
    if args.fixture:
        import json
        bundle = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
    print("Loading quest data (json.tarkov.dev; first run downloads ~12 MB, then it is cached)...")
    try:
        return data.load_tasks("pve" if args.pve else "regular", refresh=args.refresh, bundle=bundle)
    except data.ApiUnavailable as exc:
        print(f"\n{exc}")
        sys.exit(1)


def plan_once(args, tasks, maps, image=None, names=None):
    """Match quests, group them, write and open the page. Returns True if a plan was made."""
    if names:
        active, report = matching.match_names(names, tasks, map_hint=args.map)
    else:
        from eft_planner import screenshot
        print(f"Reading screenshot {Path(image).name}...")
        rows = screenshot.group_rows(screenshot.read_text_boxes(image))
        active, report = matching.match_rows(rows, tasks, {k: v["name"] for k, v in maps.items()})

    print(f"Matched {len(active)} quest(s):")
    print("\n".join(report))
    if not active:
        print("No quests found. Make sure the task list is visible in the screenshot.")
        return False

    only_map = None
    if args.map:
        only_map = args.map.lower().replace(" ", "-")
        active = [t for t in active if any(
            only_map in o["maps"] or any(p["map"] == only_map for p in o["points"]) for o in t["objectives"])]

    plan = grouping.build_plan(active, radius=args.radius, only_map=only_map)
    for i, r in enumerate(plan["raids"]):
        quest_names = [active[t]["name"] for t in r["quests"]] or ["(anywhere objectives only)"]
        print(f"Raid {i + 1} [{r['map']}]: {', '.join(quest_names)}")
        for w in r["warnings"]:
            print(f"   ! {w}")

    notes = [line.strip() for line in report if line.strip().startswith("?")]
    out = render.render(plan, active, maps, data.load_maps_meta(), args.out, notes=notes, refresh=args.refresh)
    print(f"Plan written to {out}")
    if not args.no_open:
        webbrowser.open(Path(out).resolve().as_uri())
    return True


def main(argv=None):
    args = parse_args(argv)
    tasks, maps = load_data(args)

    if args.names:
        names = [n.strip() for n in args.names.split(",") if n.strip()]
        return 0 if plan_once(args, tasks, maps, names=names) else 1

    if args.watch:
        screens = Path(args.screens_dir) if args.screens_dir else capture.default_screens_dir()
        print("\nWatching for screenshots. Open the task list in game, then either:")
        print("  - press Win+Shift+S and snip the list, or")
        if screens:
            print(f"  - press the game's screenshot key (saves to {screens})")
        else:
            print("  - (game screenshot folder not found; pass --screens-dir to watch one)")
        print("Ctrl+C to stop.\n")

        def on_image(path):
            print("-" * 60)
            try:
                plan_once(args, tasks, maps, image=path)
            except Exception as exc:  # keep watching even if one screenshot fails
                print(f"Couldn't plan from that screenshot: {exc}")
            print("\nWaiting for the next screenshot...")

        try:
            capture.watch(on_image, CLIP_PATH, screens)
        except KeyboardInterrupt:
            print("Stopped.")
        return 0

    image = args.screenshot
    if not image:
        image, _ = capture.grab_clipboard(CLIP_PATH)
        if not image:
            print("No image on the clipboard. Press Win+Shift+S, snip the task list, then run this again.")
            print("(Or pass a screenshot file, or use --watch.)")
            return 1
        print("Using the screenshot from your clipboard.")
    return 0 if plan_once(args, tasks, maps, image=image) else 1


if __name__ == "__main__":
    sys.exit(main())
