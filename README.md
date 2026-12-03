# eft-planner

Turns a screenshot of your Tarkov task list into a raid plan: which quests to do together in your next raid, their objectives in game wording, wiki links, and a map with numbered pins.

## Setup

Needs Python 3.11 or newer. The first screenshot run downloads the OCR models (a few MB).

```
pip install -r requirements.txt
```

## Use

Open your task list in game, then pick whichever is easiest:

- **Watch mode (easiest):** double-click `watch.bat` and leave it running. Each time you press Win+Shift+S and snip the task list, or press the game's screenshot key, a new plan opens.
- **Clipboard:** snip the task list with Win+Shift+S, then double-click `plan.bat` (or run `python plan.py`).
- **File:** drag a screenshot onto `plan.bat`, or run `python plan.py path\to\screenshot.png`.

It reads the quest names, pulls quest data from tarkov.dev (the same JSON files the tarkov.dev website loads, about 12 MB on the first run, then cached for 12 hours), groups the quests and opens `raid-plan.html`. Raid 1 is the group to do next. Later raids are collapsed below it. After a raid, snip the list again.

Watch mode looks for game screenshots in `Documents\Escape from Tarkov\Screenshots`. If yours are somewhere else, use `--screens-dir`. Win+Shift+S works in game when it runs in borderless window mode.

Other options:

```
python plan.py --names "Abandoned Cargo, Shipment Tracking, Private Club"
python plan.py shot.png --map customs      # only plan one map
python plan.py shot.png --radius 250       # treat objectives up to 250 m apart as one area
python plan.py shot.png --pve              # PvE quest data
python plan.py shot.png --refresh          # skip the 12 hour data cache
```

## How it groups quests

1. Each objective with a fixed spot on the map becomes a point. Quest items with several possible spawns give several points, and any one of them counts.
2. Points within `--radius` metres of each other (default 175) are joined into areas.
3. Each area gets a score: 1 for every quest you can fully finish there, and partial credit for quests with only some objectives there.
4. The best area is Raid 1. Its objectives are marked done, and the scoring repeats for Raid 2, 3, and so on.
5. Objectives with no fixed spot (like "kill 10 Rogues on Lighthouse") don't affect the grouping. They're listed under every raid on that map.
6. Fail conditions are checked. If one quest fails when you kill a target that another quest needs, the planner puts the fragile quest first and marks the conflicting kills "hold off" until then.

## Files

- `plan.py`: command line entry point (`plan.bat` and `watch.bat` wrap it)
- `eft_planner/capture.py`: clipboard and screenshot folder watching
- `eft_planner/data.py`: downloads and caches the json.tarkov.dev files, looks up the English text, map metadata and SVGs
- `eft_planner/screenshot.py`: OCR (RapidOCR, runs locally)
- `eft_planner/matching.py`: fuzzy matching of OCR text to quest names
- `eft_planner/grouping.py`: clustering and raid order
- `eft_planner/render.py`: the HTML page (Leaflet is bundled, so the page works offline)
- `tests/`: unit tests on a sample in the json.tarkov.dev format, with real objective positions for the Customs and Lighthouse examples (`python -m unittest discover -s tests`)

`cache/` holds the downloaded data and can be deleted any time.

Data and map images come from [tarkov.dev](https://tarkov.dev) and its [SVG maps](https://github.com/the-hideout/tarkov-dev-svg-maps). Leaflet is BSD-2 licensed (see `eft_planner/vendor/LEAFLET_LICENSE`).
