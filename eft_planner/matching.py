"""Match OCR'd or typed quest names to tasks from the API."""

import difflib
import re

_IGNORE = {"active", "active!", "activel", "completed", "failed", "available", "locked"}


def norm(text):
    """Lowercase and drop everything but letters/digits ('TheHuntsmanPath-Outcasts' == 'The Huntsman Path - Outcasts')."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _is_truncated(text):
    return text.rstrip().endswith(("..", "…"))


def best_task_match(text, tasks, min_ratio=0.82):
    """Return (candidates, score) for a piece of text; candidates may hold several
    tasks that share a name (e.g. two versions of 'The Huntsman Path - Administrator')."""
    key = norm(text)
    if len(key) < 3 or text.strip().lower() in _IGNORE or re.fullmatch(r"\d+%?", key):
        return [], 0.0
    by_name = {}
    for t in tasks:
        by_name.setdefault(norm(t["name"]), []).append(t)

    if key in by_name:
        return by_name[key], 1.0
    if _is_truncated(text):
        prefix = [n for n in by_name if n.startswith(key)]
        if len(prefix) == 1:
            return by_name[prefix[0]], 0.95
    best, score = None, 0.0
    for n in by_name:
        r = difflib.SequenceMatcher(None, key, n).ratio()
        if r > score:
            best, score = n, r
    if best and score >= min_ratio:
        return by_name[best], score
    return [], score


def match_map_label(text, map_names):
    """map_names: {normalizedName: display name}. Returns normalizedName or None."""
    key = norm(text)
    if len(key) < 4:
        return None
    for nn, label in map_names.items():
        if key in (norm(label), norm(nn)):
            return nn
    close = difflib.get_close_matches(key, [norm(l) for l in map_names.values()], n=1, cutoff=0.85)
    if close:
        for nn, label in map_names.items():
            if norm(label) == close[0]:
                return nn
    return None


def _pick_version(candidates, row_map):
    """Several tasks with one name: prefer the one on the map shown in that row."""
    if len(candidates) == 1 or not row_map:
        return candidates[0]
    for t in candidates:  # the quest's own map first, then any map its objectives use
        if t["map"] == row_map:
            return t
    for t in candidates:
        if row_map in _task_maps(t):
            return t
    return candidates[0]


def _task_maps(t):
    return {t["map"]} | {m for o in t["objectives"] for m in o["maps"]} - {None}


def _resolve(entries):
    """entries: [(candidates, map hint or None, extra)]. Quests that share a name (several versions of
    'The Huntsman Path - Administrator') are resolved with the row's map, or else with the map most
    of the other quests are on. Returns [(task, extra)]."""
    counts = {}
    for cands, hint, _ in entries:
        if len(cands) == 1 and cands[0]["map"]:
            counts[cands[0]["map"]] = counts.get(cands[0]["map"], 0) + 1
    usual = max(counts, key=counts.get) if counts else None
    out, seen = [], set()
    for cands, hint, extra in entries:
        task = _pick_version(cands, hint or usual)
        if task["id"] not in seen:
            seen.add(task["id"])
            out.append((task, extra))
    return out


def match_rows(rows, tasks, map_names):
    """rows: OCR rows from screenshot.group_rows. Returns (matched tasks, report lines)."""
    entries, report = [], []
    for row in rows:
        row_map = None
        for text, *_ in row:
            row_map = row_map or match_map_label(text, map_names)
        hit = None
        for text, *_ in row:
            if match_map_label(text, map_names):
                continue
            cands, score = best_task_match(text, tasks)
            if cands:
                hit = (cands, row_map, (text, score))
                break
        if hit:
            entries.append(hit)
        else:
            texts = [t for t, *_ in row if len(norm(t)) > 3 and not match_map_label(t, map_names)]
            if texts and not all(t.lower() in _IGNORE for t in texts):
                report.append(f"  ? no quest matched in row: {' | '.join(texts)}")
    matched = []
    for task, (text, score) in _resolve(entries):
        matched.append(task)
        note = "" if score == 1.0 else f"  (read as '{text}', {score:.0%} match)"
        report.insert(len(matched) - 1, f"  + {task['name']} [{task['trader']}]{note}")
    return matched, report


def match_names(names, tasks, map_hint=None):
    """Match a plain list of names (from --names)."""
    entries, report = [], []
    for name in names:
        cands, score = best_task_match(name, tasks, min_ratio=0.7)
        if cands:
            entries.append((cands, map_hint, None))
        else:
            report.append(f"  ? no quest matched '{name}'")
    matched = [task for task, _ in _resolve(entries)]
    return matched, [f"  + {t['name']} [{t['trader']}]" for t in matched] + report
