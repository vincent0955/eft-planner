"""Render the raid plan as one self-contained HTML page (works offline once built)."""

import html
import json
from datetime import datetime
from pathlib import Path

from .data import load_svg, meta_for
from .grouping import _kind

VENDOR = Path(__file__).resolve().parent / "vendor"
COLORS = ["#e8b04a", "#4fb3e8", "#e8665a", "#7cd67c", "#c78df0", "#f08ac2", "#5fe0cf", "#d9d9d9"]


def esc(s):
    return html.escape(str(s or ""))


def _pretty_map(name, maps):
    return (maps.get(name) or {}).get("name") or (name or "Unknown map").replace("-", " ").title()


def _bring_list(raid, tasks):
    keys, items = [], []
    objs = set(raid["objectives"])
    for ti, ois in raid["anywhere"].items():
        objs |= {(ti, oi) for oi in ois}
    for ti, oi in sorted(objs):
        o = tasks[ti]["objectives"][oi]
        for alts in o["keys"]:
            label = " or ".join(alts)
            if label not in keys:
                keys.append(label)
        for b in o["bring"]:
            if b not in items:
                items.append(b)
    return keys, items


def _objective_rows(ti, task, raid, raid_index, pin_of, all_raids):
    rows = []
    for oi, o in enumerate(task["objectives"]):
        kind = _kind(o)
        desc = esc(o["description"])
        opt = ' <span class="tag">optional</span>' if o["optional"] else ""
        if (ti, oi) in raid.get("hold_off", ()):
            rows.append(f'<li class="warn"><span class="tag bad">hold off</span>{desc}{opt}</li>')
        elif (ti, oi) in raid["objectives"]:
            n = pin_of[(ti, oi)]
            rows.append(f'<li class="here"><span class="pin" style="--c:var(--q{ti})">{n}</span>{desc}{opt}</li>')
        elif kind == "anywhere" and raid["map"] in o["maps"]:
            rows.append(f'<li class="here"><span class="tag any">anywhere</span>{desc}{opt}</li>')
        elif kind == "constraint":
            rows.append(f'<li class="warn"><span class="tag bad">rule</span>{desc}</li>')
        elif kind == "handin":
            tag = "collect" if o["type"] == "findItem" else "hand in"
            rows.append(f'<li class="later"><span class="tag">{tag}</span>{desc}{opt}</li>')
        else:
            other = next((k + 1 for k, r in enumerate(all_raids) if (ti, oi) in r["objectives"]), None)
            where = f"raid {other}" if other else "other map"
            rows.append(f'<li class="later"><span class="tag">{where}</span>{desc}{opt}</li>')
    return "\n".join(rows)


def _quest_card(ti, task, raid, raid_index, pin_of, all_raids, status=None):
    wiki = f'<a href="{esc(task["wiki"])}" target="_blank" rel="noopener">wiki &#8599;</a>' if task["wiki"] else ""
    badge = {"partial": '<span class="tag">partly here</span>', "optional": '<span class="tag">optional only</span>'}.get(status, "")
    return f"""
    <div class="quest" style="--c:var(--q{ti})">
      <div class="qhead"><span class="dot"></span><b>{esc(task['name'])}</b>
        <span class="trader">{esc(task['trader'])}</span>{badge}<span class="sp"></span>{wiki}</div>
      <ol>{_objective_rows(ti, task, raid, raid_index, pin_of, all_raids)}</ol>
    </div>"""


def render(plan, tasks, maps, maps_meta, out_path, notes=None, refresh=False):
    raids = plan["raids"]
    svg_cache, map_payloads, sections = {}, [], []

    for ri, raid in enumerate(raids):
        m = raid["map"]
        meta = meta_for(m, maps_meta)
        if meta and m not in svg_cache:
            svg_cache[m] = load_svg(meta, refresh=refresh)

        # pin numbers in quest order, objective order
        quest_order = sorted(raid["quests"], key=lambda t: (raid["quests"][t] != "full", t))
        pin_of, n = {}, 0
        for ti in quest_order:
            for oi in range(len(tasks[ti]["objectives"])):
                if (ti, oi) in raid["objectives"]:
                    n += 1
                    pin_of[(ti, oi)] = n

        markers = []
        for p in raid["points"]:
            k = (p["ti"], p["oi"])
            markers.append({
                "lat": p["z"], "lng": p["x"], "n": pin_of[k], "color": COLORS[p["ti"] % len(COLORS)],
                "label": f"{tasks[p['ti']]['name']}: {tasks[p['ti']]['objectives'][p['oi']]['description']}",
            })
        extracts = [
            {"lat": e["position"]["z"], "lng": e["position"]["x"], "name": e["name"]}
            for e in (maps.get(m) or {}).get("extracts", [])
            if (e.get("faction") or "").lower() in ("pmc", "shared", "")
        ]
        map_payloads.append({"map": m, "meta": meta, "markers": markers, "extracts": extracts})

        keys, items = _bring_list(raid, tasks)
        bring = ""
        if keys or items:
            bring = '<div class="bring"><b>Bring:</b> ' + " &middot; ".join(
                [f'<span class="key">&#128273; {esc(k)}</span>' for k in keys] + [esc(i) for i in items]) + "</div>"
        warnings = "".join(f'<div class="warning">&#9888; {esc(w)}</div>' for w in raid["warnings"])

        cards = "".join(_quest_card(ti, tasks[ti], raid, ri, pin_of, raids, raid["quests"][ti]) for ti in quest_order)
        extra = [ti for ti in raid["anywhere"] if ti not in raid["quests"]]
        if extra:
            cards += '<h4>Also counts this raid (anywhere on the map)</h4>' + "".join(
                _quest_card(ti, tasks[ti], raid, ri, pin_of, raids) for ti in extra)

        full = sum(1 for s in raid["quests"].values() if s == "full")
        count = len(raid["quests"]) or len(raid["anywhere"])
        title = f"Raid {ri + 1} &middot; {esc(_pretty_map(m, maps))} &middot; {count} quest{'s' if count != 1 else ''}"
        sub = f"{full} can be finished here" if raid["quests"] else "no fixed spots, just play the map"
        map_div = f'<div class="map" id="map{ri}"></div>' if meta else '<div class="nomap">No map data for this location.</div>'
        body = f"""{warnings}{bring}<div class="cols">{map_div}<div class="quests">{cards}</div></div>"""
        if ri == 0:
            sections.append(f'<section class="raid first"><h2>{title}</h2><div class="sub">{sub}</div>{body}</section>')
        else:
            sections.append(f'<details class="raid" data-i="{ri}"><summary><h2>{title}</h2>'
                            f'<span class="sub">{sub}</span></summary>{body}</details>')

    footer = []
    if plan["handin_only"]:
        footer.append("<p><b>Hand-in only (no raid needed):</b> " + ", ".join(
            f'<a href="{esc(tasks[t]["wiki"])}" target="_blank">{esc(tasks[t]["name"])}</a>' for t in plan["handin_only"]) + "</p>")
    if plan["unplaced"]:
        footer.append("<p><b>Couldn't place on a map:</b> " + ", ".join(
            f'<a href="{esc(tasks[t]["wiki"])}" target="_blank">{esc(tasks[t]["name"])}</a>' for t in plan["unplaced"]) + "</p>")
    for line in notes or []:
        footer.append(f'<p class="note">{esc(line)}</p>')

    css_vars = ";".join(f"--q{i}:{COLORS[i % len(COLORS)]}" for i in range(len(tasks)))
    payload = json.dumps({"raids": map_payloads, "svgs": svg_cache}).replace("</", "<\\/")
    page = TEMPLATE
    for token, value in {
        "%%LEAFLET_CSS%%": (VENDOR / "leaflet.css").read_text(encoding="utf-8"),
        "%%LEAFLET_JS%%": (VENDOR / "leaflet.js").read_text(encoding="utf-8"),
        "%%QVARS%%": css_vars,
        "%%SECTIONS%%": "\n".join(sections) or "<p>No quests to plan.</p>",
        "%%FOOTER%%": "\n".join(footer),
        "%%DATA%%": payload,
        "%%DATE%%": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }.items():
        page = page.replace(token, value)
    Path(out_path).write_text(page, encoding="utf-8")
    return out_path


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EFT raid plan</title>
<style>%%LEAFLET_CSS%%</style>
<style>
:root{%%QVARS%%;--bg:#121314;--panel:#1b1d1f;--line:#2c2f33;--text:#d8d4c8;--dim:#8d8a80;--accent:#c7a76c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:14px 22px;border-bottom:1px solid var(--line);display:flex;align-items:baseline;gap:14px}
header h1{font-size:16px;margin:0;color:var(--accent);letter-spacing:.06em;text-transform:uppercase}
header span{color:var(--dim);font-size:12px}
main{padding:16px 22px;max-width:1500px}
.raid{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:14px 16px;margin-bottom:14px}
.raid h2{display:inline;font-size:17px;margin:0}
.raid.first h2{display:block}
.sub{color:var(--dim);font-size:12.5px;margin-left:8px}
.raid.first .sub{margin:2px 0 10px}
summary{cursor:pointer;list-style:none}summary::-webkit-details-marker{display:none}
summary::before{content:"\25B8 ";color:var(--dim)}details[open] summary::before{content:"\25BE "}
details[open] summary{margin-bottom:10px}
.cols{display:grid;grid-template-columns:minmax(380px,1.15fr) 1fr;gap:16px}
@media(max-width:900px){.cols{grid-template-columns:1fr}}
.map{height:540px;border-radius:4px;background:#0c0d0e;border:1px solid var(--line)}
.nomap{color:var(--dim);padding:20px;border:1px dashed var(--line);border-radius:4px}
.quest{border-left:3px solid var(--c);padding:6px 10px 6px 12px;margin-bottom:10px;background:#16181a;border-radius:0 4px 4px 0}
.qhead{display:flex;align-items:center;gap:8px}
.qhead .dot{width:10px;height:10px;border-radius:50%;background:var(--c)}
.qhead .sp{flex:1}
.trader{color:var(--dim);font-size:12px}
a{color:var(--accent)}
ol{margin:6px 0 2px;padding-left:4px;list-style:none}
li{margin:4px 0;display:flex;gap:8px;align-items:flex-start}
li.later{color:var(--dim)}
li.warn{color:#f0a080}
.pin{flex:none;width:20px;height:20px;border-radius:50%;background:var(--c);color:#111;font-weight:700;
  font-size:11.5px;display:inline-flex;align-items:center;justify-content:center;margin-top:1px}
.tag{flex:none;font-size:10.5px;text-transform:uppercase;letter-spacing:.04em;border:1px solid var(--line);
  color:var(--dim);border-radius:3px;padding:1px 5px;margin-top:2px;white-space:nowrap}
.tag.any{color:#9fd39f;border-color:#3b5a3b}.tag.bad{color:#f0a080;border-color:#6a3d30}
.warning{background:#3a2218;border:1px solid #7a3d28;color:#f3c3a8;padding:8px 10px;border-radius:4px;margin-bottom:10px}
.bring{background:#1f2420;border:1px solid #33402f;padding:7px 10px;border-radius:4px;margin-bottom:10px}
.key{color:#e8d08a}
h4{margin:14px 0 6px;color:var(--dim);font-weight:600;font-size:12.5px;text-transform:uppercase;letter-spacing:.05em}
footer{padding:4px 22px 30px;color:var(--dim)}footer .note{font-family:ui-monospace,Consolas,monospace;font-size:12px;margin:2px 0}
.leaflet-container{background:#0c0d0e;font:inherit}
.mpin{width:24px;height:24px;border-radius:50%;border:2px solid #111;color:#111;font-weight:800;font-size:12px;
  display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 2px rgba(255,255,255,.35)}
.mext{width:10px;height:10px;background:#9fd39f;border:1px solid #111;transform:rotate(45deg)}
.leaflet-tooltip.ext{background:rgba(20,30,20,.85);color:#bfe8bf;border:0;box-shadow:none;font-size:10.5px;padding:1px 4px}
.leaflet-tooltip.ext:before{display:none}
</style></head><body>
<header><h1>Raid plan</h1><span>generated %%DATE%% &middot; data: tarkov.dev &middot; maps: tarkov.dev svg maps</span></header>
<main>%%SECTIONS%%</main>
<footer>%%FOOTER%%</footer>
<script>%%LEAFLET_JS%%</script>
<script id="plan-data" type="application/json">%%DATA%%</script>
<script>
(function(){
const DATA = JSON.parse(document.getElementById('plan-data').textContent);

// Same coordinate system as tarkov.dev's interactive maps (src/pages/map/index.jsx).
function applyRotation(ll, rot){
  if(!ll.lng && !ll.lat) return L.latLng(0,0);
  if(!rot) return ll;
  const a = rot*Math.PI/180, c = Math.cos(a), s = Math.sin(a);
  const x = ll.lng, y = ll.lat;
  return L.latLng(x*s + y*c, x*c - y*s);
}
function makeCRS(m){
  let sx=1, sy=1, mx=0, my=0;
  if(m.transform){ sx=m.transform[0]; sy=m.transform[2]*-1; mx=m.transform[1]; my=m.transform[3]; }
  const rot = m.coordinateRotation || 0;
  return L.extend({}, L.CRS.Simple, {
    transformation: new L.Transformation(sx, mx, sy, my),
    projection: L.extend({}, L.Projection.LonLat, {
      project: ll => L.Projection.LonLat.project(applyRotation(ll, rot)),
      unproject: p => applyRotation(L.Projection.LonLat.unproject(p), -rot),
    }),
  });
}
function toBounds(b){ return b ? L.latLngBounds([b[0][1], b[0][0]], [b[1][1], b[1][0]]) : null; }

const built = {};
function build(i){
  if(built[i]) return; const r = DATA.raids[i]; const el = document.getElementById('map'+i);
  if(!r || !r.meta || !el) return; built[i] = true;
  const map = L.map(el, {crs: makeCRS(r.meta), zoomSnap: 0.25, minZoom: -3, maxZoom: 7, attributionControl: false});
  const bounds = toBounds(r.meta.bounds);
  const svgText = DATA.svgs[r.map];
  if(svgText){
    const svg = new DOMParser().parseFromString(svgText, 'image/svg+xml').documentElement;
    L.svgOverlay(svg, toBounds(r.meta.svgBounds) || bounds).addTo(map);
  }
  r.extracts.forEach(e => L.marker([e.lat, e.lng], {icon: L.divIcon({className:'', html:'<div class="mext"></div>', iconSize:[10,10]}), keyboard:false})
      .bindTooltip(e.name, {permanent:true, direction:'right', className:'ext', offset:[6,0]}).addTo(map));
  // merge pins that sit on (almost) the same spot: "1-3" instead of three stacked circles
  const groups = [];
  r.markers.forEach(p => {
    const g = groups.find(g => Math.hypot(g.lat-p.lat, g.lng-p.lng) < 4);
    if(g){ if(!g.ns.includes(p.n)) g.ns.push(p.n); g.labels.push(`${p.n}. ${p.label}`); }
    else groups.push({lat:p.lat, lng:p.lng, color:p.color, ns:[p.n], labels:[`${p.n}. ${p.label}`]});
  });
  const nlabel = ns => { ns.sort((a,b)=>a-b); const run = ns.every((n,i)=>i===0||n===ns[i-1]+1);
    return ns.length===1 ? ns[0] : (run ? `${ns[0]}-${ns[ns.length-1]}` : ns.join(',')); };
  let lo = null, hi = null;
  groups.forEach(g => {
    const txt = nlabel(g.ns), w = Math.max(24, 9 + 7*String(txt).length);
    lo = lo ? [Math.min(lo[0],g.lat), Math.min(lo[1],g.lng)] : [g.lat,g.lng];
    hi = hi ? [Math.max(hi[0],g.lat), Math.max(hi[1],g.lng)] : [g.lat,g.lng];
    L.marker([g.lat, g.lng], {icon: L.divIcon({className:'', html:`<div class="mpin" style="background:${g.color};width:${w}px;border-radius:12px">${txt}</div>`,
      iconSize:[w,24], iconAnchor:[w/2,12]}), zIndexOffset:1000}).bindTooltip(g.labels.join('<br>')).addTo(map);
  });
  if(lo){
    // show at least ~450 m around the objectives so landmarks and extracts are visible
    const MIN = 450, cz = (lo[0]+hi[0])/2, cx = (lo[1]+hi[1])/2;
    const hz = Math.max((hi[0]-lo[0])*0.75, MIN/2), hx = Math.max((hi[1]-lo[1])*0.75, MIN/2);
    map.fitBounds([[cz-hz, cx-hx], [cz+hz, cx+hx]]);
  } else if(bounds){ map.fitBounds(bounds); }
}
build(0);
document.querySelectorAll('details.raid').forEach(d => d.addEventListener('toggle', () => { if(d.open) build(+d.dataset.i); }));
})();
</script>
</body></html>
"""
