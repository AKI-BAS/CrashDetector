# -*- coding: utf-8 -*-
"""The Dashboard: one local HTML page about this PC's Revit sessions.

PURE module: runs in pyRevit's IronPython 2.7 and in CPython 3 (tests).
summarize() turns parsed rows into numbers; render() lays them out as a
self-contained page (fonts and pictures inlined, nothing loads from the web).
"""
from __future__ import division

import json
from datetime import datetime, timedelta

from crashdetector import culprits, report, view

DAYS = 30


def _day(iso):
    return (iso or "")[:10]


def _is_failure(s):
    return culprits.failed(s)


def _ev_text(e):
    if isinstance(e, dict):
        return e.get("text") or ""
    if isinstance(e, (list, tuple)):
        return e[-1]
    return e or ""


def summarize(rows, snaps, now, days=DAYS):
    """rows: report.build_rows output. snaps: snapshots.list_snapshots output.
    now: 'YYYY-MM-DDTHH:MM:SS'. Returns a plain dict (tested)."""
    sessions = [r["session"] for r in rows if r["session"].get("exit") != "running"]
    fails = [r for r in rows if _is_failure(r["session"])]
    crashes = [r for r in fails if r["session"].get("exit") in ("crash", "killed", "unknown")]
    opens = [r for r in fails if r["session"].get("open_failures")]

    # days ---------------------------------------------------------------
    end = datetime.strptime(now[:10], "%Y-%m-%d")
    by_day = []
    for i in range(days - 1, -1, -1):
        d = (end - timedelta(days=i)).strftime("%Y-%m-%d")
        by_day.append({"day": d, "sessions": 0, "failures": 0})
    index = dict((x["day"], x) for x in by_day)
    for r in rows:
        s = r["session"]
        d = _day(s.get("end") or s.get("start"))
        if d in index:
            index[d]["sessions"] += 1
            if _is_failure(s):
                index[d]["failures"] += 1

    # causes -------------------------------------------------------------
    causes = {}
    for r in fails:
        v = r.get("verdict") or {}
        cat = "damaged_link" if r["session"].get("open_failures") else (v.get("category") or "unknown")
        if cat == "random":
            cat = "unknown"
        causes[cat] = causes.get(cat, 0) + 1
    cause_list = sorted(causes.items(), key=lambda kv: (-kv[1], kv[0]))

    # models -------------------------------------------------------------
    models = {}
    for r in rows:
        s = r["session"]
        name = view.model_name(s) or ""
        if not name:
            continue
        m = models.setdefault(name.lower(), {"name": name, "sessions": 0, "failures": 0,
                                              "last_failure": "", "restore_points": 0,
                                              "last_restore": ""})
        m["sessions"] += 1
        if _is_failure(s):
            m["failures"] += 1
            t = s.get("end") or s.get("start") or ""
            m["last_failure"] = max(m["last_failure"], t)
    for sn in snaps:
        key = (sn.get("model") or "").lower()
        m = models.get(key)
        if m is None:
            m = models.setdefault(key, {"name": sn.get("model"), "sessions": 0, "failures": 0,
                                        "last_failure": "", "restore_points": 0, "last_restore": ""})
        m["restore_points"] += 1
        m["last_restore"] = max(m["last_restore"], sn.get("taken") or "")
    model_list = sorted(models.values(), key=lambda m: (-m["failures"], -m["sessions"], m["name"].lower()))

    # recent failures ----------------------------------------------------
    recent = []
    for r in sorted(fails, key=lambda r: r["session"].get("end") or "", reverse=True)[:8]:
        s, v = r["session"], r.get("verdict")
        black, grey = view.headline(s, v)
        ev = (v or {}).get("evidence") or []
        recent.append({"when": s.get("end") or s.get("start") or "", "model": view.model_name(s) or "No model was open",
                       "headline": black, "why": grey, "fix": view.sentences((v or {}).get("fix") or "")[:1],
                       "evidence": view.clean_line(_ev_text(ev[0])) if ev else "",
                       "line": (ev[0].get("line") if ev and isinstance(ev[0], dict) else None),
                       "journal": s.get("id", ""), "status": view.status(s)[0]})

    total = len(sessions)
    return {
        "now": now,
        "first": min([s.get("start") or "" for s in sessions] or [""]),
        "sessions": total,
        "failures": len(fails),
        "crashes": len(crashes),
        "open_failed": len(opens),
        "clean_pct": int(round(100.0 * (total - len(fails)) / total)) if total else None,
        "restore_points": len(snaps),
        "restore_bytes": sum(sn.get("size") or 0 for sn in snaps),
        "by_day": by_day,
        "causes": cause_list,
        "models": model_list,
        "culprits": [dict(c, text=culprits.describe(c)) for c in culprits.tally(rows)[:8]],
        "recent": recent,
    }


CAUSE_WORDS = {
    "memory": "Out of memory", "graphics": "Drawing a view", "addin": "An add-in",
    "corruption": "Damaged model data", "damaged_link": "Damaged link copy",
    "sync": "Sync or network", "model_health": "Model health", "unknown": "No clear cause",
    "startup": "Revit did not start", "random": "No clear cause",
}


# ------------------------------------------------------------- render

def _e(text):
    return (u"%s" % (text if text is not None else "")).replace("&", "&amp;").replace("<", "&lt;") \
        .replace(">", "&gt;").replace('"', "&quot;")


def _day_label(d):
    return "%d %s" % (int(d[8:10]), view.MONTHS[int(d[5:7]) - 1])


def _bars(by_day):
    """Stacked day bars: grey = sessions that ended fine, blue = failures."""
    w, h, pad_l, pad_b, top = 720, 180, 28, 24, 8
    n = len(by_day)
    peak = max([x["sessions"] for x in by_day] + [1])
    step = max(1, int((peak + 3) // 4))
    ymax = step * int((peak + step - 1) // step)
    slot = (w - pad_l) / float(n)
    bw = max(4.0, slot - 4)
    ph = h - pad_b - top
    out = [u'<svg viewBox="0 0 %d %d" class="chart" role="img" aria-label="Sessions per day">' % (w, h)]
    for k in range(0, ymax + 1, step):
        y = top + ph - ph * k / float(ymax)
        out.append(u'<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="grid"/>' % (pad_l, w, y, y))
        out.append(u'<text x="%d" y="%.1f" class="tick" text-anchor="end">%d</text>' % (pad_l - 8, y + 4, k))
    for i, x in enumerate(by_day):
        cx = pad_l + i * slot + (slot - bw) / 2.0
        ok = x["sessions"] - x["failures"]
        tip = u"%s: %d session%s, %d failed" % (_day_label(x["day"]), x["sessions"],
                                                "" if x["sessions"] == 1 else "s", x["failures"])
        out.append(u'<g class="bar" data-tip="%s">' % _e(tip))
        out.append(u'<rect x="%.1f" y="%d" width="%.1f" height="%d" class="hit"/>' % (cx - 2, top, bw + 4, ph))
        base = top + ph
        if x["failures"]:
            fh = ph * x["failures"] / float(ymax)
            out.append(u'<path d="%s" class="fail"/>' % _round_top(cx, base - fh, bw, fh, ok == 0))
            base = base - fh - (2 if ok else 0)
        if ok:
            oh = ph * ok / float(ymax) - (2 if x["failures"] else 0)
            out.append(u'<path d="%s" class="ok"/>' % _round_top(cx, base - oh, bw, max(oh, 1), True))
        out.append(u'</g>')
        if i % 7 == (n - 1) % 7:
            last = i == n - 1
            out.append(u'<text x="%.1f" y="%d" class="tick" text-anchor="%s">%s</text>' % (
                cx + bw if last else cx + bw / 2.0, h - 6, "end" if last else "middle", _day_label(x["day"])))
    out.append(u'<line x1="%d" x2="%d" y1="%d" y2="%d" class="axis"/>' % (pad_l, w, top + ph, top + ph))
    out.append(u'</svg>')
    return u"".join(out)


def _round_top(x, y, w, h, rounded):
    r = min(4.0, w / 2.0, h) if rounded else 0
    return (u"M%.1f %.1f V%.1f Q%.1f %.1f %.1f %.1f H%.1f Q%.1f %.1f %.1f %.1f V%.1f Z" %
            (x, y + h, y + r, x, y, x + r, y, x + w - r, x + w, y, x + w, y + r, y + h))


def _causes(causes):
    if not causes:
        return u'<p class="muted">No crashes or failed opens. Nothing to sort.</p>'
    peak = max(c for _, c in causes)
    rows = []
    for cat, n in causes:
        rows.append(u'<div class="hrow" data-tip="%s: %d"><span class="hl">%s</span>'
                    u'<span class="htrack"><span class="hbar" style="width:%.1f%%"></span></span>'
                    u'<span class="hn">%d</span></div>' % (
                        _e(CAUSE_WORDS.get(cat, cat)), n, _e(CAUSE_WORDS.get(cat, cat)), 100.0 * n / peak, n))
    return u"".join(rows)


def _models(models):
    if not models:
        return u'<p class="muted">No models in your journals yet.</p>'
    out = [u'<table><thead><tr><th>Model</th><th class="n">Sessions</th><th class="n">Failed</th>'
           u'<th>Last failure</th><th class="n">Restore points</th><th>Newest copy</th></tr></thead><tbody>']
    for m in models[:15]:
        out.append(u'<tr><td class="name">%s</td><td class="n">%d</td><td class="n%s">%d</td><td>%s</td>'
                   u'<td class="n">%d</td><td>%s</td></tr>' % (
                       _e(m["name"]), m["sessions"], " bad" if m["failures"] else "", m["failures"],
                       _e(view.short_date(m["last_failure"]) if m["last_failure"] else u"-"),
                       m["restore_points"],
                       _e(view.short_date(m["last_restore"]) if m["last_restore"] else u"-")))
    out.append(u"</tbody></table>")
    return u"".join(out)


def _recent(recent):
    if not recent:
        return u'<p class="muted">No crashes or failed opens in your journals.</p>'
    out = []
    for r in recent:
        out.append(u'<article class="event"><div class="when">%s<span class="pill">%s</span></div>'
                   u'<div><h3>%s <span class="grey">%s</span></h3>%s%s%s'
                   u'<p class="src">%s</p></div></article>' % (
                       _e(view.nice_time(r["when"])), _e(r["status"]), _e(r["headline"]), _e(r["why"]),
                       (u'<p class="model">%s</p>' % _e(r["model"])) if r["model"].lower() not in r["headline"].lower() and
                       r["model"] != "No model was open" else u"",
                       (u'<p class="fix">%s</p>' % _e(r["fix"][0])) if r["fix"] else u"",
                       (u'<pre>%s</pre>' % _e(r["evidence"][:220])) if r["evidence"] else u"",
                       _e(r["journal"] + ((u", line %d" % r["line"]) if r.get("line") else u""))))
    return u"".join(out)


def _culprits(items):
    if not items:
        return u'<p class="muted">No element, view, link or add-in was named in a failure.</p>'
    return u"<ul class=\"culprits\">%s</ul>" % u"".join(
        u'<li><span class="count">%d</span>%s</li>' % (c["count"], _e(c["text"])) for c in items)


FONT_FILES = {"CD Inter": "CDInter-Regular.ttf", "CD Inter SemiBold": "CDInter-SemiBold.ttf",
              "CD Inter Tight": "CDInterTight-Regular.ttf", "CD Inter Tight Light": "CDInterTight-Light.ttf",
              "CD Geist Mono": "CDGeistMono-Regular.ttf"}


def load_assets(ui_dir):
    """Fonts and pictures from crashdetector/ui as base64, so the page works offline.
    A missing file is skipped (the page falls back to Segoe UI)."""
    import base64
    import os

    def b64(path):
        try:
            with open(path, "rb") as f:
                out = base64.b64encode(f.read())
            return out.decode("ascii") if isinstance(out, bytes) and not isinstance(out, str) else out
        except (IOError, OSError):
            return None
    fonts = {}
    for fam, name in FONT_FILES.items():
        v = b64(os.path.join(ui_dir, "fonts", name))
        if v:
            fonts[fam] = v
    return {"fonts": fonts, "logo": b64(os.path.join(ui_dir, "art", "logo.png")),
            "art": b64(os.path.join(ui_dir, "art", "art_twin.png"))}


def render(data, assets=None, sample_note=""):
    """assets: {"fonts": {family: base64 ttf}, "logo": base64 png, "art": base64 png}."""
    from crashdetector.snapshots import human_size
    assets = assets or {}
    faces = u"".join(u"@font-face{font-family:'%s';src:url(data:font/ttf;base64,%s) format('truetype');}" % (k, v)
                     for k, v in sorted((assets.get("fonts") or {}).items()))
    kpi = [
        (u"%d" % data["sessions"], u"Revit sessions", u"since %s" % view.short_date(data["first"]).split(",")[0]
         if data["first"] else u""),
        (u"%d" % data["crashes"], u"Crashes", u"incl. forced closes" if data["crashes"] else u"none"),
        (u"%d" % data["open_failed"], u"Models that would not open", u""),
        ((u"%d%%" % data["clean_pct"]) if data["clean_pct"] is not None else u"-", u"Ended without trouble", u""),
        (u"%d" % data["restore_points"], u"Restore points", human_size(data["restore_bytes"])
         if data["restore_points"] else u"none yet"),
    ]
    kpis = u"".join(u'<div class="kpi"><div class="big">%s</div><div class="lab">%s</div><div class="sub">%s</div></div>'
                    % (_e(a), _e(b), _e(c)) for a, b, c in kpi)
    table_days = u"".join(u"<tr><td>%s</td><td class=\"n\">%d</td><td class=\"n\">%d</td></tr>" % (
        _day_label(x["day"]), x["sessions"], x["failures"]) for x in data["by_day"] if x["sessions"])
    logo = (u'<img src="data:image/png;base64,%s" alt="" class="logo">' % assets["logo"]) if assets.get("logo") else u""
    art = (u'<img src="data:image/png;base64,%s" alt="" class="art">' % assets["art"]) if assets.get("art") else u""
    note = (u'<p class="note">%s</p>' % _e(sample_note)) if sample_note else u""
    return TEMPLATE % {
        "faces": faces, "logo": logo, "art": art, "note": note,
        "updated": _e(view.nice_time(data["now"])), "kpis": kpis,
        "bars": _bars(data["by_day"]), "days": len(data["by_day"]), "table_days": table_days or
        u'<tr><td colspan="3">No sessions in this period.</td></tr>',
        "causes": _causes(data["causes"]), "models": _models(data["models"]),
        "recent": _recent(data["recent"]), "culprits": _culprits(data["culprits"]),
        "data": _e(json.dumps({"sessions": data["sessions"]})),
    }


TEMPLATE = u"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CrashDetector Dashboard</title>
<style>
%(faces)s
:root{--ink:#16181D;--body:#4A4943;--pencil:#8A8880;--line:#E6E4DE;--paper:#FAFAF8;--card:#FFFFFF;
--blue:#5A63F0;--tint:#EEF0FF;--soft:#F1F0EB;--okbar:#CFCDC6;}
@media (prefers-color-scheme: dark){:root{--ink:#F1F0EB;--body:#C9C7C0;--pencil:#8F8D86;--line:#2E3036;
--paper:#121317;--card:#1A1C21;--blue:#8C93FF;--tint:#262A4D;--soft:#24262C;--okbar:#4A4C53;}}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.5 'CD Inter','Segoe UI',system-ui,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:32px 40px 60px}
header{display:flex;align-items:center;gap:10px;color:var(--body);font-family:'CD Inter Tight','Segoe UI',sans-serif;font-size:15px}
.logo{width:22px;height:22px}
.hero{display:grid;grid-template-columns:1fr 300px;gap:30px;align-items:end;margin:18px 0 26px}
h1{font-family:'CD Inter Tight Light','Segoe UI Light',sans-serif;font-weight:300;font-size:44px;line-height:1.1;margin:0}
h1 .grey{color:var(--pencil)}
.updated{color:var(--pencil);font-size:13px;margin-top:10px}
.note{background:var(--tint);color:var(--ink);border-radius:6px;padding:8px 12px;font-size:13px;display:inline-block;margin-top:12px}
.art{width:300px;opacity:.95}
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:14px}
.kpi,.card{background:var(--card);border:1px solid var(--line);border-radius:8px}
.kpi{padding:16px 18px}
.big{font-family:'CD Inter Tight Light','Segoe UI Light',sans-serif;font-size:34px;line-height:1}
.lab{font-size:13px;color:var(--ink);margin-top:8px}
.sub{font-size:12px;color:var(--pencil)}
.grid2{display:grid;grid-template-columns:2fr 1fr;gap:14px;margin-bottom:14px}
.card{padding:18px 20px}
h2{font-family:'CD Inter SemiBold','Segoe UI Semibold',sans-serif;font-weight:600;font-size:13px;margin:0 0 4px}
.cap{color:var(--pencil);font-size:12px;margin:0 0 12px}
.legend{display:flex;gap:16px;font-size:12px;color:var(--body);margin-bottom:6px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.chart{width:100%%;height:auto;display:block}
.chart .grid{stroke:var(--line);stroke-width:1}
.chart .axis{stroke:var(--pencil);stroke-width:1}
.chart .tick{fill:var(--pencil);font-size:11px;font-family:'CD Geist Mono',Consolas,monospace}
.chart .ok{fill:var(--okbar)} .chart .fail{fill:var(--blue)}
.chart .hit{fill:transparent}
.chart .bar:hover .ok{fill:var(--pencil)}
details{margin-top:10px;font-size:12px;color:var(--body)} summary{cursor:pointer;color:var(--pencil)}
.hrow{display:grid;grid-template-columns:130px 1fr 28px;gap:10px;align-items:center;margin:8px 0;font-size:13px}
.htrack{background:var(--soft);border-radius:4px;height:10px}
.hbar{display:block;height:10px;background:var(--blue);border-radius:4px}
.hn{text-align:right;font-family:'CD Geist Mono',Consolas,monospace;font-size:12px}
table{width:100%%;border-collapse:collapse;font-size:13px}
th{font-weight:400;color:var(--pencil);text-align:left;border-bottom:1px solid var(--line);padding:6px 8px 8px 0;font-size:12px}
td{border-bottom:1px solid var(--line);padding:9px 8px 9px 0}
td.n,th.n{text-align:right;font-family:'CD Geist Mono',Consolas,monospace}
td.bad{color:var(--blue)}
td.name{font-family:'CD Inter SemiBold','Segoe UI Semibold',sans-serif}
.event{display:grid;grid-template-columns:170px 1fr;gap:18px;padding:14px 0;border-bottom:1px solid var(--line)}
.event:last-child{border-bottom:0}
.when{font-size:12px;color:var(--body)}
.pill{display:inline-block;background:var(--tint);color:var(--blue);border-radius:4px;padding:1px 7px;margin-left:8px;font-size:11.5px}
h3{font-size:15px;font-weight:600;font-family:'CD Inter SemiBold','Segoe UI Semibold',sans-serif;margin:0}
h3 .grey{color:var(--pencil);font-weight:400;font-family:'CD Inter','Segoe UI',sans-serif}
.model{margin:2px 0 6px;color:var(--body);font-size:13px}
.fix{margin:0 0 6px;font-size:13px}
pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.5 'CD Geist Mono',Consolas,monospace;color:var(--body);background:var(--soft);border-radius:6px;padding:8px 10px}
.src{color:var(--pencil);font-size:11.5px;margin:6px 0 0;font-family:'CD Geist Mono',Consolas,monospace}
.culprits{list-style:none;margin:0;padding:0}
.culprits li{display:flex;gap:12px;padding:8px 0;border-bottom:1px solid var(--line);font-size:13px}
.culprits li:last-child{border-bottom:0}
.count{font-family:'CD Geist Mono',Consolas,monospace;color:var(--blue);min-width:22px;text-align:right}
.muted{color:var(--pencil);font-size:13px}
footer{color:var(--pencil);font-size:12px;margin-top:22px}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--paper);font-size:12px;padding:5px 9px;border-radius:5px;display:none;white-space:nowrap;z-index:9}
@media (max-width:900px){.kpis{grid-template-columns:repeat(2,1fr)}.grid2,.hero{grid-template-columns:1fr}.art{display:none}}
</style></head>
<body><div class="wrap">
<header>%(logo)s<span>CrashDetector</span></header>
<section class="hero"><div>
<h1>Dashboard. <span class="grey">How Revit has been doing on this PC.</span></h1>
<div class="updated">Updated %(updated)s from your Revit journals. Nothing leaves this computer.</div>
%(note)s
</div>%(art)s</section>
<section class="kpis">%(kpis)s</section>
<section class="grid2">
<div class="card"><h2>Sessions per day</h2><p class="cap">Last %(days)s days. Each bar is one day.</p>
<div class="legend"><span><i style="background:var(--okbar)"></i>Ended fine</span><span><i style="background:var(--blue)"></i>Crashed or would not open</span></div>
%(bars)s
<details><summary>Show as a table</summary><table><thead><tr><th>Day</th><th class="n">Sessions</th><th class="n">Failed</th></tr></thead><tbody>%(table_days)s</tbody></table></details>
</div>
<div class="card"><h2>What went wrong</h2><p class="cap">Crashes and failed opens, by cause.</p>%(causes)s</div>
</section>
<section class="card" style="margin-bottom:14px"><h2>Models</h2><p class="cap">Most trouble first.</p>%(models)s</section>
<section class="grid2">
<div class="card"><h2>Recent trouble</h2><p class="cap">The journal line each verdict is based on.</p>%(recent)s</div>
<div class="card"><h2>Named in failures</h2><p class="cap">Elements, views, links and add-ins named when Revit failed.</p>%(culprits)s</div>
</section>
<footer>CrashDetector reads journals and logs only. Verdicts are pattern matching, not proof: the journal lines are shown so you can judge.</footer>
</div>
<div id="tip"></div>
<script>
(function(){var t=document.getElementById('tip');
document.addEventListener('mousemove',function(e){var el=e.target.closest?e.target.closest('[data-tip]'):null;
if(!el){t.style.display='none';return;}t.textContent=el.getAttribute('data-tip');t.style.display='block';
t.style.left=Math.min(e.clientX+12,window.innerWidth-t.offsetWidth-8)+'px';t.style.top=(e.clientY-34)+'px';});})();
</script>
</body></html>
"""
