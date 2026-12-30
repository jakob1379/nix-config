#!/usr/bin/env python3
"""Render scanner-aggregate-report.html from findings.json and report-context.json.

Standard library only. The design, the interaction model and both input schemas
are described in references/report-design.md.

    python3 render_report.py [--artifacts DIR] [--out FILE] [--check]

--check renders, then validates the result and exits 1 on any problem.
"""

import argparse
import collections
import hashlib
import html
import json
import re
import statistics
import sys
from html.parser import HTMLParser
from pathlib import Path

e = html.escape
SEV = ["High", "Medium", "Low", "Advisory"]
LIVE = ("new", "open")
STATUSES = ("new", "open", "fixed", "dismissed")


# ---------------------------------------------------------------- text helpers


def inline(text):
    """Escape, then render `code` and **bold**."""
    s = e(str(text))
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)


def render_md(lines):
    out, para, in_ul = [], [], False

    def flush():
        nonlocal para
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para = []

    for raw in lines:
        line = raw.rstrip()
        item = re.match(r"^\s*(?:[-*]|\d+\.)\s+(.*)", line)
        if line.startswith("```"):
            continue
        if not line.strip() or line.strip() == "---":
            flush()
            if in_ul:
                out.append("</ul>")
                in_ul = False
        elif line.startswith("#"):
            flush()
            if in_ul:
                out.append("</ul>")
                in_ul = False
            out.append("<h4>" + inline(line.lstrip("#").strip()) + "</h4>")
        elif item:
            flush()
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append("<li>" + inline(item.group(1)) + "</li>")
        elif in_ul and raw.startswith("  "):
            out[-1] = out[-1][:-5] + " " + inline(line.strip()) + "</li>"
        else:
            para.append(line.strip())
    flush()
    if in_ul:
        out.append("</ul>")
    return "".join(out)


def slug(fid):
    """Readable and unique: a short digest keeps ids that differ only in punctuation apart."""
    digest = hashlib.sha1(fid.encode("utf-8")).hexdigest()[:8]
    return "f-" + re.sub(r"[^a-z0-9]+", "-", fid.lower()).strip("-") + "-" + digest


def safe_url(url):
    """Only http and https links reach the page."""
    return (
        url
        if isinstance(url, str) and re.match(r"^https?://", url, re.IGNORECASE)
        else ""
    )


def inside(root, rel):
    """Resolve rel under root, or None when it would leave root."""
    root = Path(root).resolve()
    path = (root / str(rel)).resolve()
    return path if path.is_relative_to(root) else None


def short_loc(loc):
    path, _, line = loc.rpartition(":")
    return f"{path.rsplit('/', 1)[-1]}:{line}" if path else loc


# ---------------------------------------------------------------- lane analysis


class LaneArtifacts:
    """Pull one item out of a lane's markdown artifact by its reference.

    A reference matches, in order: a heading whose text starts with it
    ("### 3. ...", "## Candidate 3: ..."), a numbered bold item ("3. **...**"),
    a table row ("| A3 | ..."), or a bold bullet ("- **F1 ...**"). "*" takes the
    whole file, without its "# " title line. "1" never matches "1.2".
    """

    def __init__(self, root):
        self.root = root
        self.cache = {}
        self.missing = []

    def lines(self, name):
        if name not in self.cache:
            p = inside(self.root, name)
            self.cache[name] = (
                p.read_text(encoding="utf-8").splitlines()
                if p and p.is_file()
                else None
            )
        return self.cache[name]

    def block(self, name, ref):
        lines = self.lines(name)
        if lines is None:
            return None
        if ref == "*":
            return "md", lines[1:] if lines and lines[0].startswith("# ") else lines
        r = re.escape(ref)
        for i, line in enumerate(lines):
            m = re.match(r"^(#{2,6})\s+" + r + r"(?=[\s:)]|\.(?:\s|$))", line)
            if m:
                level = len(m.group(1))
                j = i + 1
                while j < len(lines) and not re.match(rf"^#{{1,{level}}}\s", lines[j]):
                    j += 1
                return "md", lines[i:j]
        for i, line in enumerate(lines):
            if re.match(r"^" + r + r"\.\s+\*\*", line):
                j = i + 1
                while j < len(lines) and not re.match(
                    r"^(\d+\.\s+\*\*|#|---)", lines[j]
                ):
                    j += 1
                return "md", [re.sub(r"^\d+\.\s*", "", line)] + lines[i + 1 : j]
        for i, line in enumerate(lines):
            if re.match(r"^\|\s*" + r + r"(?![\w.])", line):
                j = i
                while j > 0 and not re.match(r"^\|\s*:?-", lines[j - 1]):
                    j -= 1
                head = (
                    [c.strip() for c in lines[j - 2].strip().strip("|").split("|")]
                    if j >= 2
                    else []
                )
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                return "table", (head, cells)
        for i, line in enumerate(lines):
            if re.match(r"^- \*\*" + r + r"(?![\w.])", line):
                j = i + 1
                while j < len(lines) and lines[j].startswith("  "):
                    j += 1
                return "md", [line[2:]] + lines[i + 1 : j]
        return None

    def html(self, finding):
        parts = []
        for ref in finding.get("analysis") or []:
            got = self.block(ref["file"], str(ref["ref"]))
            label = ref.get("lane") or ref["file"]
            if not got:
                self.missing.append((finding["id"], ref["file"], ref["ref"]))
                continue
            kind, data = got
            if kind == "table":
                head, cells = data
                body = (
                    "<dl class=lanedl>"
                    + "".join(
                        f"<dt>{e(h)}</dt><dd>{inline(c)}</dd>"
                        for h, c in zip(head, cells)
                        if h and h != "#"
                    )
                    + "</dl>"
                )
                title = f"{label}, item {ref['ref']}"
            elif ref["ref"] == "*":
                title = label
                body = render_md(data) or "<p class=muted>The artifact is empty.</p>"
            else:
                first = re.sub(r"^#+\s*", "", data[0]).strip()
                bold = re.match(r"^\*\*(.+?)\*\*", first)
                first = bold.group(1) if bold else first
                title = f"{label}: " + re.sub(r"\*\*|`", "", first)
                body = render_md(data if bold else data[1:])
            parts.append(
                f"<details class=lane><summary>{e(title)}</summary><div class=lanebody>{body}</div></details>"
            )
        return parts


# ---------------------------------------------------------------- report


class Report:
    def __init__(self, artifacts, ctx, doc):
        self.A = artifacts
        self.ctx = ctx
        self.F = doc["findings"]
        self.lanes = LaneArtifacts(artifacts)
        areas = list(ctx.get("areas") or [])
        keys = {a["key"] for a in areas}
        if "other" not in keys and any(f.get("area") not in keys for f in self.F):
            areas.append(
                {"key": "other", "name": "Other", "desc": "Not tied to one area"}
            )
        self.areas = areas
        self.area_name = {a["key"]: a["name"] for a in areas}
        self.issues = {}
        tr = ctx.get("tracker") or {}
        export = inside(artifacts, tr["export"]) if tr.get("export") else None
        if export and export.is_file():
            self.issues = {
                int(i["iid"]): i for i in json.loads(export.read_text(encoding="utf-8"))
            }
        self.has_tracker = bool(ctx.get("tracker")) and bool(self.issues)
        self.mrs = {
            int(m["iid"]): m
            for m in (ctx.get("merge_requests") or {}).get("rows") or []
        }
        self.live = [f for f in self.F if f["status"] in LIVE]
        self.dismissed = [f for f in self.F if f["status"] == "dismissed"]
        self.fixed = [f for f in self.F if f["status"] == "fixed"]
        self.cnt = collections.Counter(f["severity"] for f in self.live)
        self.tab_ids = set()

    def area(self, f):
        return f.get("area") if f.get("area") in self.area_name else "other"

    def tracker(self, f):
        return f.get("tracker") or ""

    def untracked(self, f):
        return self.tracker(f).lower().startswith("none")

    def tracked(self, f):
        return bool(self.tracker(f)) and not self.untracked(f)

    def tracked_state(self, f):
        return "no" if self.untracked(f) else "yes" if self.tracked(f) else "unknown"

    def linkify(self, text):
        def sub(m):
            i = self.issues.get(int(m.group(1)))
            if not i:
                return m.group(0)
            if not safe_url(i.get("web_url")):
                return m.group(0)
            return f'<a href="{e(i["web_url"])}" title="{e(i["title"])} ({e(i["state"])})">#{m.group(1)}</a>'

        def mr(m):
            r = self.mrs.get(int(m.group(1)))
            if not r or not safe_url(r.get("url")):
                return m.group(0)
            return f'<a href="{e(r["url"])}" title="{e(r["title"])}">!{m.group(1)}</a>'

        text = re.sub(r"#(\d{1,6})\b", sub, inline(text))
        return re.sub(r"(?<![\w&])!(\d{1,6})\b", mr, text)

    # -- merge requests
    def mr_links(self, f):
        return f.get("merge_requests") or []

    def mr_kind(self, f):
        """Space-separated tokens: "fix" or "nofix", plus "worse" when an MR makes it worse."""
        cov = {link["coverage"] for link in self.mr_links(f)}
        tokens = ["fix" if cov & {"fixes", "partial"} else "nofix"]
        return " ".join(tokens + (["worse"] if "worse" in cov else []))

    def mr_chips(self, f):
        words = {"fixes": "fixes", "partial": "partly fixes", "worse": "makes worse"}
        out = []
        for link in self.mr_links(f):
            r = self.mrs.get(int(link["mr"]), {})
            stale = " (stale)" if r.get("verdict") in ("stale", "superseded") else ""
            out.append(
                f'<span class="mrchip mr-{e(link["coverage"])}">!{int(link["mr"])} {words.get(link["coverage"], e(link["coverage"]))}{stale}</span>'
            )
        return "".join(out)

    def mr_detail(self, f):
        items = []
        for link in self.mr_links(f):
            r = self.mrs.get(int(link["mr"]), {})
            state = ", ".join(
                x
                for x in (
                    r.get("verdict"),
                    f"last commit {r['last_commit']}" if r.get("last_commit") else "",
                    f"{r['behind']} commits behind main"
                    if r.get("behind") is not None
                    else "",
                    "conflicts with main" if r.get("conflicts") else "",
                )
                if x
            )
            items.append(
                f"<li><strong>{self.linkify('!' + str(int(link['mr'])))} {e(link['coverage'])}</strong>"
                + (f" <span class=muted>({e(state)})</span>" if state else "")
                + f"<br>{inline(link.get('evidence', ''))}"
                + (
                    f"<br><em>Still open:</em> {inline(link['remaining'])}"
                    if link.get("remaining")
                    else ""
                )
                + "</li>"
            )
        return "<ul class=locs>" + "".join(items) + "</ul>"

    def chip(self, f):
        t = self.tracker(f)
        if not t:
            return ""
        if self.untracked(f):
            rest = t[4:].lstrip("; ,")
            return '<span class="chip chip-none">No issue</span>' + (
                f"<span class=chip-rel>{self.linkify(rest)}</span>" if rest else ""
            )
        m = re.match(r"(#\d+)", t)
        return f"<span class=chip>{self.linkify(m.group(1)) if m else inline(t)}</span>"

    # -- finding rows
    def lane_btns(self, names):
        tabs = {l["name"]: l.get("tab") for l in self.ctx.get("lanes") or []}
        out = []
        for n in names:
            t = tabs.get(n)
            out.append(
                f'<button type=button class=lanebtn data-goto-tab="{e(t)}">{e(n)}</button>'
                if t
                else f"<span class=lanebtn-static>{e(n)}</span>"
            )
        return " ".join(out)

    def fbody(self, f, anchor):
        rows = [
            ("What goes wrong", inline(f["impact"])),
            ("When it happens", inline(f["trigger"])),
            ("Next action", inline(f["action"])),
            ("Evidence", inline(f["agreement"])),
        ]
        if self.tracker(f):
            rows.append(("Issue tracker", self.linkify(self.tracker(f))))
        if self.mr_links(f):
            rows.append(("Merge requests", self.mr_detail(f)))
        rows += [
            (
                "Locations",
                "<ul class=locs>"
                + "".join(f"<li><code>{e(l)}</code></li>" for l in f["locations"])
                + "</ul>",
            ),
            ("Reported by", self.lane_btns(f["lanes"])),
            (
                "Confidence",
                e(f["confidence"])
                + f" <span class=muted>({e(f['classification'])})</span>",
            ),
            ("Status", e(f["status"])),
            ("Finding id", f"<code>{e(f['id'])}</code>"),
        ]
        lanes = self.lanes.html(f)
        extra = (
            f"<div class=analysis><h4>Analysis from each lane ({len(lanes)})</h4>{''.join(lanes)}</div>"
            if lanes
            else ""
        )
        goto = (
            ""
            if anchor
            else f'<p class=goto><button type=button class=linkbtn data-open-finding="{slug(f["id"])}">Show in the findings list</button></p>'
        )
        return (
            "<dl class=fbody>"
            + "".join(f"<dt>{a}</dt><dd>{b}</dd>" for a, b in rows)
            + "</dl>"
            + extra
            + goto
        )

    def frow(self, f, anchor=False):
        sev, ar = f["severity"], self.area(f)
        q = " ".join(
            [
                f["title"],
                f["id"],
                self.tracker(f),
                " ".join(f["locations"]),
                " ".join(f["lanes"]),
                self.area_name[ar],
                " ".join(f"!{link['mr']}" for link in self.mr_links(f)),
            ]
        ).lower()
        status = ""
        if self.ctx.get("incremental") and f["status"] in ("new", "open", "fixed"):
            status = f'<span class="st st-{f["status"]}">{ {"new": "New", "open": "Still open", "fixed": "Fixed"}[f["status"]] }</span>'
        idattr = f' id="{slug(f["id"])}"' if anchor else ""
        gist = f"<span class=fgist>{inline(f['gist'])}</span>" if f.get("gist") else ""
        return (
            f'<article{idattr} class="frow sev-{sev.lower()}" data-sev="{sev}" data-stage="{e(ar)}" '
            f'data-tracked="{self.tracked_state(f)}" data-mr="{self.mr_kind(f)}" data-q="{e(q)}"><details><summary>'
            f'<span class="pill p-{sev.lower()}">{sev}</span>'
            f"<span class=ft><span class=ftitle>{inline(f['title'])}</span>{gist}"
            f"<span class=fmeta>{status}<span class=stage-tag>{e(self.area_name[ar])}</span><code>{e(short_loc(f['locations'][0]) if f['locations'] else f['path'])}</code></span></span>"
            f"<span class=fissue>{self.chip(f)}{self.mr_chips(f)}</span></summary>{self.fbody(f, anchor)}</details></article>"
        )

    def flist(self, rows, anchor=False, empty="Nothing here."):
        rows = sorted(rows, key=lambda f: SEV.index(f["severity"]))
        if not rows:
            return f"<p class=muted>{e(empty)}</p>"
        return (
            "<div class=flist>" + "".join(self.frow(f, anchor) for f in rows) + "</div>"
        )

    # -- shared pieces
    def kv(self, rows):
        return (
            "<dl class=kv>"
            + "".join(
                f"<div><dt>{inline(k)}</dt><dd>{inline(v)}</dd></div>" for k, v in rows
            )
            + "</dl>"
        )

    def table(self, cols, rows):
        return self.grid(
            cols,
            [[(self.linkify(c), re.sub(r"[`*]", "", str(c))) for c in r] for r in rows],
        )

    def grid(self, cols, rows):
        """A table whose cells are (html, sort key) pairs; sortable where sorting means something.

        A table with three or more rows gets sort buttons on each column whose keys differ
        and are short (prose columns stay put). Keys that are all numbers or references,
        such as 12, 1,200, #12, !7 or "#12, #14", sort numerically by their first number;
        anything else, such as an ISO date, sorts as text.
        """
        lead = re.compile(
            r"^[#!]?(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?:,\s+[#!]?\d+)*$",
            re.ASCII,
        )
        heads, kinds = [], []
        for ci, col in enumerate(cols):
            keys = [str(r[ci][1]).strip() for r in rows if ci < len(r)]
            filled = [k for k in keys if k]
            sortable = (
                len(rows) >= 3
                and len(set(keys)) > 1
                and bool(filled)
                and statistics.median(len(k) for k in filled) <= 60
            )
            numeric = bool(filled) and all(lead.match(k) for k in filled)
            kinds.append(numeric)
            if sortable:
                heads.append(
                    f'<th scope=col aria-sort=none data-type="{"num" if numeric else "text"}">'
                    f"<button type=button class=sortbtn>{inline(col)}<i class=sortglyph aria-hidden=true></i></button></th>"
                )
            else:
                heads.append(f"<th scope=col>{inline(col)}</th>")
        sortable_table = any("aria-sort" in h for h in heads)

        def cell(ci, html, key):
            if not sortable_table:
                return f"<td>{html}</td>"
            m = lead.match(str(key).strip())
            numeric = ci < len(kinds) and kinds[ci]
            k = m.group(1).replace(",", "") if m and numeric else str(key)
            return f'<td data-sort="{e(k)}">{html}</td>'

        return (
            f"<div class=tw><table{' class=sortable' if sortable_table else ''}><thead><tr>"
            + "".join(heads)
            + "</tr></thead><tbody>"
            + "".join(
                "<tr>"
                + "".join(cell(ci, h, k) for ci, (h, k) in enumerate(r))
                + "</tr>"
                for r in rows
            )
            + "</tbody></table></div>"
        )

    def artifact(self, name):
        p = inside(self.A, name)
        if not p or not p.is_file():
            return f"<p class=muted>{e(name)} was not produced.</p>"
        return f"<details class=raw><summary>Full lane output: <code>{e(name)}</code></summary><pre>{e(p.read_text(encoding='utf-8'))}</pre></details>"

    def pipeline(self, mode):
        n = len(self.areas)
        items = []
        for idx, a in enumerate(self.areas):
            rows = [f for f in self.live if self.area(f) == a["key"]]
            ops = sorted(
                (f for f in rows if f["severity"] != "Advisory"),
                key=lambda f: SEV.index(f["severity"]),
            )
            c = {s: sum(1 for f in rows if f["severity"] == s) for s in SEV}
            worst = next((s for s in SEV[:3] if c[s]), "none").lower()
            dots = "".join(f'<i class="d d-{f["severity"].lower()}"></i>' for f in ops)
            sr = ", ".join(f"{c[s]} {s.lower()}" for s in SEV if c[s]) or "no findings"
            attr = (
                f'data-goto-stage="{e(a["key"])}"'
                if mode == "nav"
                else f'data-stage-filter="{e(a["key"])}" aria-pressed="false"'
            )
            items.append(
                f'<li class="node worst-{worst}" style="--i:{idx}"><button type=button class=nodebtn data-idx="{idx}" {attr} aria-label="{e(a["name"])}: {sr}">'
                f"<span class=knot aria-hidden=true></span><span class=nname>{e(a['name'])}</span><span class=ndesc>{inline(a.get('desc', ''))}</span>"
                f"<span class=dots aria-hidden=true>{dots}</span><span class=ncount aria-hidden=true>"
                + (f"<b class=t-high>{c['High']} High</b>" if c["High"] else "")
                + (
                    f"<span>{len(ops)} total</span>"
                    if ops
                    else "<span class=muted>clear</span>"
                )
                + (
                    f"<span class=muted>+{c['Advisory']} advisory</span>"
                    if c["Advisory"]
                    else ""
                )
                + "</span></button></li>"
            )
        return f'<ol class="pipeline pipeline-{mode}" style="--n:{n}" data-n="{n}" aria-label="Findings by area">{"".join(items)}</ol>'

    # -- tabs
    def overview(self):
        ctx = self.ctx
        counts = "".join(
            f'<button type=button class="count c-{s.lower()}" data-goto-sev="{s}"><b>{self.cnt[s]}</b><span>{s}</span></button>'
            for s in SEV
        )
        top = [f for f in self.live if f["severity"] == "High"]
        head = "Fix first"
        for lower in ("Medium", "Low"):
            if top:
                break
            top = [f for f in self.live if f["severity"] == lower]
            head = f"No {'High' if lower == 'Medium' else 'High or Medium'} findings. Start with these"
        top = top[:5]
        fix = "".join(
            f"<li><details><summary><span class=fx-title>{inline(f['title'])}</span>"
            + (
                f"<span class=fx-gist>{inline(f['gist'])}</span>"
                if f.get("gist")
                else ""
            )
            + f"<span class=fx-meta><span class=stage-tag>{e(self.area_name[self.area(f)])}</span><code>{e(short_loc(f['locations'][0]) if f['locations'] else f['path'])}</code>"
            f"{self.chip(f)}{self.mr_chips(f)}<span class=muted>{e(f['confidence'])} confidence</span></span>"
            f"<span class=more>Show the analysis</span></summary>{self.fbody(f, False)}</details></li>"
            for f in top
        )
        fixpanel = (
            f"<div class=panel><h3>{head}</h3><ol class=fixfirst>{fix}</ol>"
            f'<p><button type=button class=linkbtn data-goto-sev="{top[0]["severity"]}">Open them in the findings list</button></p></div>'
            if top
            else "<div class=panel><h3>Fix first</h3><p class=muted>No open findings.</p></div>"
        )
        side = []
        tr = ctx.get("tracker")
        if tr:
            un = sum(
                1
                for f in self.live
                if f["severity"] != "Advisory" and self.untracked(f)
            )
            tiles = [
                f'<button type=button class="stat warn" data-goto-untracked><b>{un}</b><span>findings have no issue in {e(tr.get("name", "the tracker"))}</span><span class=go>List them</span></button>'
            ]
            for k, g in enumerate((tr.get("groups") or [])[:3]):
                n = len(re.findall(r"#\d+", " ".join(r["issues"] for r in g["rows"])))
                tiles.append(
                    f'<button type=button class="stat{" warn" if g.get("warn") else ""}" data-goto-tab=issues data-goto-anchor="iss-{k}"><b>{n}</b><span>{inline(g.get("label", g["title"]))}</span><span class=go>See which</span></button>'
                )
            side.append(
                f"<div class=panel><h3>Issue tracker</h3><div class=stats>{''.join(tiles)}</div></div>"
            )
        if self.mrs:
            ops = [f for f in self.live if f["severity"] != "Advisory"]
            fix = [f for f in ops if "fix" in self.mr_kind(f).split()]
            worse = [f for f in ops if "worse" in self.mr_kind(f).split()]
            active = {
                int(link["mr"])
                for f in fix
                for link in self.mr_links(f)
                if self.mrs.get(int(link["mr"]), {}).get("verdict") == "active"
                and link["coverage"] in ("fixes", "partial")
            }
            conflicting = sum(1 for r in self.mrs.values() if r.get("conflicts"))
            tiles = [
                f"<button type=button class=stat data-goto-mr=fix><b>{len(fix)}</b><span>findings have a fix in an open MR, {sum(1 for f in fix if f['severity'] == 'High')} of them High</span><span class=go>List them</span></button>",
                f'<button type=button class="stat warn" data-goto-mr=worse><b>{len(worse)}</b><span>findings an open MR makes worse</span><span class=go>List them</span></button>',
                f"<button type=button class=stat data-goto-tab=mrs><b>{len(active)}</b><span>active MRs carry one of those fixes</span><span class=go>See which</span></button>",
                f'<button type=button class="stat{" warn" if conflicting else ""}" data-goto-tab=mrs><b>{conflicting} of {len(self.mrs)}</b><span>open MRs conflict with main</span><span class=go>See which</span></button>',
            ]
            side.append(
                f"<div class=panel><h3>Open merge requests</h3><div class=stats>{''.join(tiles)}</div></div>"
            )
        det = set(ctx.get("deterministic_lanes") or [])
        highs = [f for f in self.live if f["severity"] == "High"]
        chips = []
        for l in ctx.get("lanes") or []:
            st = l.get("status", "")
            if st.startswith("not applicable"):
                chips.append(f'<li class=na title="{e(st)}">{e(l["name"])}</li>')
            else:
                cls = (
                    "fb"
                    if "fallback" in st
                    else "fail"
                    if st.startswith("failed")
                    else ""
                )
                if l.get("tab"):
                    chips.append(
                        f'<li><button type=button class="{cls}" data-goto-tab="{e(l["tab"])}" title="{e(st)}">{e(l["name"])}</button></li>'
                    )
                else:
                    chips.append(
                        f'<li class="notab {cls}" title="{e(st)}">{e(l["name"])}</li>'
                    )
        callout = (
            f"<p class=big-callout><b>{sum(1 for f in highs if det & set(f['lanes']))} of {len(highs)}</b> High findings came from a deterministic scanner.</p>"
            if highs and det
            else ""
        )
        side.append(
            f'<div class=panel><h3>Scanner coverage</h3>{callout}<ul class=lanes aria-label="Lanes">{"".join(chips)}</ul>'
            "<p class=legend-note>Select a lane to see its output. Filled dot: ran. Amber: ran through a fallback. Red: failed. Hollow: not applicable.</p></div>"
        )
        details = [
            f"<details class=raw><summary>Limitations and failures ({len(ctx.get('limitations') or [])})</summary><ul class=plain>"
            + "".join(f"<li>{inline(l)}</li>" for l in ctx.get("limitations") or [])
            + "</ul></details>",
            "<details class=raw><summary>Lane status and versions</summary>"
            + self.table(
                ["Lane", "Status", "Version"],
                [
                    [l["name"], l.get("status", ""), l.get("version", "")]
                    for l in ctx.get("lanes") or []
                ],
            )
            + "</details>",
            f"<details class=raw><summary>Skill coverage ({len(ctx.get('skills') or [])} rows)</summary>"
            + self.table(
                ["Skill", "Status", "Note"],
                [
                    [f"`{s['skill']}`", s.get("status", ""), s.get("note", "")]
                    for s in ctx.get("skills") or []
                ],
            )
            + "</details>",
        ]
        return (
            f"<div class=verdict><div><h2>{inline(ctx.get('headline', ''))}</h2><p>{inline(ctx.get('subline', ''))}</p></div>"
            f'<div class=counts role=group aria-label="Findings by severity. Select one to list them.">{counts}</div></div>'
            f"<div class=mapcard><div class=maphead><h3>{inline(ctx.get('areas_title', 'Where the findings sit'))}</h3>"
            '<div class=legend aria-hidden=true><span><i class="d d-high"></i>High</span><span><i class="d d-medium"></i>Medium</span><span><i class="d d-low"></i>Low</span></div></div>'
            f"{self.pipeline('nav')}<p class=mapnote>Each dot is one finding. Select an area to list its findings.</p></div>"
            f"<div class=grid2>{fixpanel}<div>{''.join(side)}</div></div>"
            f"<h3>Run details</h3>{self.kv(ctx.get('run') or [])}"
            f"<p class=callout><code>{e(ctx.get('baseline_line', ''))}</code></p>"
            + "".join(details)
        )

    def matrix(self):
        explorable = sorted(
            self.live,
            key=lambda f: (
                SEV.index(f["severity"]),
                [a["key"] for a in self.areas].index(self.area(f)),
            ),
        )
        sc = collections.Counter(f["severity"] for f in explorable)
        segs = "".join(
            f'<button type=button data-sev-filter="{s}" aria-pressed="{"false" if s == "Advisory" else "true"}">{s}<span class=n>{sc[s]}</span></button>'
            for s in SEV
        )
        tracked = (
            '<div class=seg role=group aria-label="Issue tracker"><button type=button data-tracked-filter=all aria-pressed=true>All</button>'
            "<button type=button data-tracked-filter=no aria-pressed=false>No issue</button><button type=button data-tracked-filter=yes aria-pressed=false>Has issue</button></div>"
            if self.has_tracker
            else ""
        )
        if self.mrs:
            tracked += (
                '<div class=seg role=group aria-label="Merge requests"><button type=button data-mr-filter=all aria-pressed=true>All</button>'
                "<button type=button data-mr-filter=fix aria-pressed=false>Fix in an MR</button>"
                "<button type=button data-mr-filter=nofix aria-pressed=false>No fix</button>"
                "<button type=button data-mr-filter=worse aria-pressed=false>Made worse</button></div>"
            )
        out = [
            f"<h2>Findings</h2><p class=lede>{len(explorable)} validated findings, most severe first. Select a row for impact, trigger, evidence, next action and each lane's analysis.</p>",
            f'<div class=mapcard style="padding:10px 12px">{self.pipeline("filter")}</div>',
            (
                f'<div class=filters role=group aria-label="Filter findings"><div class=seg role=group aria-label=Severity>{segs}</div>{tracked}'
                '<label class=sr-only for=q>Search findings</label><input id=q class=search type=search placeholder="Search title, file or issue number">'
                "<button type=button class=linkbtn id=reset>Reset filters</button><span class=shown id=shown role=status aria-live=polite></span></div>"
            ),
            f"<div id=explorer>{self.flist(explorable, anchor=True)}<p class=empty id=ex-empty hidden>No findings match these filters.</p></div>",
        ]
        if self.fixed:
            out.append(
                f"<h3>Fixed since the baseline ({len(self.fixed)})</h3>"
                + self.flist(self.fixed, anchor=True)
            )
        out.append(
            f"<h3>Dismissed scanner leads ({len(self.dismissed)})</h3><p class=lede>Checked against source and rejected as noise or false positives.</p>"
            + self.flist(self.dismissed, anchor=True)
        )
        return "".join(out)

    def mrs_tab(self):
        meta = self.ctx["merge_requests"]
        linked = collections.defaultdict(list)
        for f in self.F:
            if f["status"] == "dismissed":
                continue
            for link in self.mr_links(f):
                linked[int(link["mr"])].append((link["coverage"], f))
        rows = sorted(
            self.mrs.values(),
            key=lambda r: (
                r.get("verdict") != "active",
                not linked.get(int(r["iid"])),
                -int(r["iid"]),
            ),
        )
        verdicts = collections.Counter(r.get("verdict", "") for r in rows)
        stats = [
            f"<div class=stat><b>{len(rows)}</b><span>open merge requests</span></div>",
            f"<div class=stat><b>{verdicts['active']}</b><span>active</span></div>",
            f'<div class="stat warn"><b>{verdicts["stale"] + verdicts["superseded"]}</b><span>stale or superseded</span></div>',
            f'<div class="stat warn"><b>{sum(1 for r in rows if r.get("conflicts"))}</b><span>conflict with main</span></div>',
            f"<div class=stat><b>{sum(1 for r in rows if linked.get(int(r['iid'])))}</b><span>touch a finding</span></div>",
        ]
        words = {"fixes": "Fixes", "partial": "Partly fixes", "worse": "Makes worse"}
        grid_rows = []
        span = max((int(r.get("behind") or 0) for r in rows), default=0) + 1
        for r in rows:
            refs = sorted(
                linked.get(int(r["iid"]), []),
                key=lambda x: (
                    ["fixes", "partial", "worse"].index(x[0]),
                    SEV.index(x[1]["severity"]),
                ),
            )
            rel = (
                "<div class=relf>"
                + "".join(
                    f'<button type=button data-open-finding="{slug(f["id"])}"><span class="mrchip mr-{e(c)}">{words.get(c, e(c))}</span> {e(f["severity"])}: {inline(f["title"])}</button>'
                    for c, f in refs
                )
                + "</div>"
                if refs
                else "<span class=muted>no finding</span>"
            )
            state = [
                f'<span class="mrstate v-{e(r.get("verdict", ""))}">{e(r.get("verdict", "unknown"))}</span>'
            ]
            if r.get("draft"):
                state.append("draft")
            if r.get("last_commit"):
                state.append(f"last commit {e(r['last_commit'])}")
            if r.get("behind") is not None:
                state.append(f"{int(r['behind'])} behind main")
            if r.get("conflicts"):
                state.append(f"conflicts with main in {len(r['conflicts'])} files")
            title = (
                f'<a href="{e(r["url"])}">!{int(r["iid"])}</a>'
                if safe_url(r.get("url"))
                else f"!{int(r['iid'])}"
            )
            rank = {"active": 0, "stale": 1, "superseded": 2}.get(r.get("verdict"), 3)
            grid_rows.append(
                [
                    (title, int(r["iid"])),
                    (
                        inline(r["title"])
                        + (
                            f"<br><span class=muted>{inline(r['note'])}</span>"
                            if r.get("note")
                            else ""
                        ),
                        r["title"],
                    ),
                    (", ".join(state), rank * span + int(r.get("behind") or 0)),
                    (rel, len(refs)),
                ]
            )
        return (
            f"<h2>Merge requests</h2><p class=lede>{inline(meta.get('summary', ''))}</p>"
            f'<div class="stats wide">{"".join(stats)}</div>'
            + self.grid(["MR", "Title", "State", "Findings it touches"], grid_rows)
            + (
                "<ul class=plain>"
                + "".join(
                    f"<li>{self.linkify(n)}</li>" for n in meta.get("notes") or []
                )
                + "</ul>"
                if meta.get("notes")
                else ""
            )
        )

    def issues_tab(self):
        tr = self.ctx["tracker"]
        ops = [f for f in self.live if f["severity"] != "Advisory"]
        un = [f for f in ops if self.untracked(f)]
        tracked = [f for f in ops if self.tracked(f)]
        groups = tr.get("groups") or []
        stats = [
            f'<div class="stat warn"><b>{len(un)}</b><span>findings with no issue</span></div>',
            f"<div class=stat><b>{len(tracked)}</b><span>findings already tracked</span></div>",
        ]
        for g in groups:
            n = len(re.findall(r"#\d+", " ".join(r["issues"] for r in g["rows"])))
            stats.append(
                f'<div class="stat{" warn" if g.get("warn") else ""}"><b>{n}</b><span>{inline(g.get("label", g["title"]))}</span></div>'
            )
        out = [
            f"<h2>{e(tr.get('name', 'Issue tracker'))} issues</h2><p class=lede>{inline(tr.get('summary', ''))}</p>",
            f'<div class="stats wide">{"".join(stats)}</div>',
        ]
        for k, g in enumerate(groups):
            rows = []
            for r in g["rows"]:
                nums = set(re.findall(r"#(\d+)", r["issues"]))
                rel = [
                    f
                    for f in self.F
                    if f["status"] != "dismissed"
                    and nums & set(re.findall(r"#(\d+)", self.tracker(f)))
                ]
                relh = (
                    "<div class=relf>"
                    + "".join(
                        f'<button type=button data-open-finding="{slug(f["id"])}">{inline(f["title"])}</button>'
                        for f in rel
                    )
                    + "</div>"
                    if rel
                    else "<span class=muted>none</span>"
                )
                det = ""
                for n in re.findall(r"#(\d+)", r["issues"]):
                    i = self.issues.get(int(n))
                    if i:
                        desc = (i.get("description") or "")[:600]
                        det += (
                            f"<details class=lane><summary>#{n}: {e(i['title'])}</summary><div class=lanebody>"
                            + (
                                f'<p><a href="{e(i["web_url"])}">Open the issue</a>. '
                                if safe_url(i.get("web_url"))
                                else "<p>"
                            )
                            + f"State {e(i['state'])}, created {e(str(i.get('created', '')))}, updated {e(str(i.get('updated', '')))}. Labels: {e(', '.join(i.get('labels') or []) or 'none')}.</p>"
                            + (
                                f"<p>{e(desc)}</p>"
                                if desc
                                else "<p class=muted>No description.</p>"
                            )
                            + "</div></details>"
                        )
                rows.append(
                    [
                        (self.linkify(r["issues"]), r["issues"]),
                        (inline(r["evidence"]) + det, r["evidence"]),
                        (relh, len(rel)),
                        (inline(r.get("checked_by", "")), r.get("checked_by", "")),
                    ]
                )
            out.append(
                f'<h3 id="iss-{k}">{inline(g["title"])}</h3>'
                + self.grid(
                    ["Issue", "Evidence", "Related findings", "Checked by"], rows
                )
            )
        out.append(f"<h3>Findings with no issue ({len(un)})</h3>" + self.flist(un))
        out.append(
            f"<h3>Findings already tracked ({len(tracked)})</h3>" + self.flist(tracked)
        )
        return "".join(out)

    def comparison(self):
        c = self.ctx.get("comparison") or {}

        def tool(r):
            if r.get("tab"):
                return f'<button type=button data-goto-tab="{e(r["tab"])}">{e(r["tool"])}</button>'
            return e(r["tool"])

        rows = [
            [
                (f"<span class=tool>{tool(r)}</span>", r["tool"]),
                (inline(r.get("purpose", "")), r.get("purpose", "")),
                (inline(r.get("headline", "")), r.get("headline", "")),
                (inline(r.get("blind_spots", "")), r.get("blind_spots", "")),
            ]
            for r in c.get("rows") or []
        ]
        return (
            "<h2>Tool comparison</h2><p class=lede>Scores are never averaged or compared across tools. Each tool answers a different question.</p>"
            + self.grid(["Tool", "Purpose", "Headline", "Blind spots seen here"], rows)
            + (
                f"<h3>Corroboration and contradiction</h3><ul class=plain>{''.join(f'<li>{inline(n)}</li>' for n in c.get('notes') or [])}</ul>"
                if c.get("notes")
                else ""
            )
            + (
                f"<h3>Coverage gaps</h3><ul class=plain>{''.join(f'<li>{inline(n)}</li>' for n in c.get('gaps') or [])}</ul>"
                if c.get("gaps")
                else ""
            )
        )

    def tool_tab(self, t):
        out = [f"<h2>{e(t['label'])}</h2>"]
        if t.get("intro"):
            out.append(f"<p class=lede>{inline(t['intro'])}</p>")
        if t.get("kv"):
            out.append(self.kv(t["kv"]))
        if t.get("commands"):
            out.append(
                self.table(
                    ["Step", "Command", "Exit"],
                    [
                        [c.get("step", ""), f"`{c['command']}`", str(c.get("exit", ""))]
                        for c in t["commands"]
                    ],
                )
            )
        lanes = set(t.get("lanes") or [])
        if lanes:
            rows = [f for f in self.F if lanes & set(f["lanes"])]
            out.append(f"<h3>Findings ({len(rows)})</h3>" + self.flist(rows))
        for tb in t.get("tables") or []:
            out.append(
                f"<h3>{inline(tb['title'])}</h3>"
                + self.table(tb["columns"], tb["rows"])
            )
        if t.get("notes"):
            out.append(
                "<ul class=plain>"
                + "".join(f"<li>{inline(n)}</li>" for n in t["notes"])
                + "</ul>"
            )
        for a in t.get("artifacts") or []:
            out.append(self.artifact(a))
        return "".join(out)

    def tab_meta(self, tid, lanes):
        """Status dot class and a finding count for a navigation item."""
        status = next(
            (
                l.get("status", "")
                for l in self.ctx.get("lanes") or []
                if l.get("tab") == tid
            ),
            None,
        )
        dot = (
            "none"
            if status is None
            else "na"
            if status.startswith("not applicable")
            else "fail"
            if status.startswith("failed")
            else "fb"
            if "fallback" in status
            else "ran"
        )
        rows = [
            f
            for f in self.live
            if f["severity"] != "Advisory" and set(lanes or []) & set(f["lanes"])
        ]
        high = sum(1 for f in rows if f["severity"] == "High")
        if not lanes:
            return dot, ""
        text = f"{len(rows)} open" if rows else "none open"
        return dot, f'<span class="mi-meta{" hot" if high else ""}">{text}</span>'

    def nav(self, sections):
        """Top-level items in first-appearance order; a group of two or more is a dropdown."""
        order, members = [], collections.defaultdict(list)
        for s in sections:
            key = s["group"] or f"__{s['id']}"
            if key not in members:
                order.append(key)
            members[key].append(s)
        out = []
        for key in order:
            items = members[key]
            if len(items) == 1:
                s = items[0]
                out.append(
                    f'<li><button type=button class=navbtn id="tab-{e(s["id"])}" data-panel="{e(s["id"])}">{e(s["label"])}</button></li>'
                )
                continue
            gid = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")
            entries = []
            for s in items:
                dot, meta = self.tab_meta(s["id"], s.get("lanes"))
                entries.append(
                    f'<li><button type=button class=menuitem id="tab-{e(s["id"])}" data-panel="{e(s["id"])}">'
                    f'<span class="mdot {dot}" aria-hidden=true></span><span class=mi-label>{e(s["label"])}</span>{meta}</button></li>'
                )
            out.append(
                f'<li class=grp><button type=button class="navbtn grpbtn" id="grp-{gid}" aria-expanded=false aria-controls="menu-{gid}">'
                f"{e(key)}<span class=cur></span><i class=chev aria-hidden=true></i></button>"
                f'<ul class=menu id="menu-{gid}">{"".join(entries)}</ul></li>'
            )
        return f"<ul class=navbar>{''.join(out)}</ul>"

    def render(self):
        ctx_tabs = self.ctx.get("tabs") or []
        first_group = next((t.get("group") for t in ctx_tabs if t.get("group")), None)
        sections = [
            {
                "id": "overview",
                "label": "Overview",
                "group": None,
                "body": self.overview(),
            },
            {
                "id": "matrix",
                "label": "Priority Matrix",
                "group": None,
                "body": self.matrix(),
            },
        ]
        if self.has_tracker:
            sections.append(
                {
                    "id": "issues",
                    "label": "Issues",
                    "group": "Tracking",
                    "body": self.issues_tab(),
                }
            )
        if self.mrs:
            sections.append(
                {
                    "id": "mrs",
                    "label": "Merge Requests",
                    "group": "Tracking",
                    "body": self.mrs_tab(),
                }
            )
        comparison = {
            "id": "tools",
            "label": "Tool Comparison",
            "group": self.ctx.get("comparison_group", first_group),
            "body": self.comparison(),
        }
        placed = False
        for t in ctx_tabs:
            if not placed and t.get("group") == comparison["group"]:
                sections.append(comparison)
                placed = True
            sections.append(
                {
                    "id": t["id"],
                    "label": t["label"],
                    "group": t.get("group"),
                    "lanes": t.get("lanes"),
                    "body": self.tool_tab(t),
                }
            )
        if not placed:
            sections.insert(2, comparison)
        self.tab_ids = {s["id"] for s in sections}
        nav = self.nav(sections)
        panels = "".join(
            f'<section class=sect id="panel-{e(s["id"])}" aria-labelledby="tab-{e(s["id"])}" tabindex=-1>{s["body"]}</section>'
            for s in sections
        )
        title = (
            self.ctx.get("title") or f"{self.ctx.get('repo', 'Repository')} code health"
        )
        return (
            '<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
            f"<title>{e(title)}</title><style>{CSS}</style></head><body>"
            f"<header class=mast><h1>{e(title)}</h1><span class=ref>{e(self.ctx.get('repo', ''))} at {e(str(self.ctx.get('commit', ''))[:12])}</span>"
            f"<span class=ref>{e(self.ctx.get('generated', ''))}</span></header>"
            f'<nav class=tabbar aria-label="Report sections">{nav}</nav>'
            f"<main>{panels}</main><script>{JS}</script></body></html>"
        )


# ---------------------------------------------------------------- validation


def check(html_text, report):
    problems = []

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.ids, self.items, self.panels, self.ext = [], [], [], []
            self.open_targets, self.tab_targets, self.menus = [], [], []

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if "id" in a:
                self.ids.append(a["id"])
            if "data-panel" in a:
                self.items.append(a)
            if tag == "section" and "sect" in (a.get("class") or "").split():
                self.panels.append(a)
            if "aria-expanded" in a:
                self.menus.append(a)
            if tag in ("script", "link", "img", "iframe", "source") and (
                a.get("src") or (tag == "link" and a.get("href"))
            ):
                self.ext.append(tag)
            if "data-open-finding" in a:
                self.open_targets.append(a["data-open-finding"])
            if "data-goto-tab" in a:
                self.tab_targets.append(a["data-goto-tab"])

    p = P()
    p.feed(html_text)
    p.close()
    ids = set(p.ids)
    dup = [k for k, v in collections.Counter(p.ids).items() if v > 1]
    if dup:
        problems.append(f"duplicate ids: {dup[:10]}")
    item_panels = [f"panel-{i['data-panel']}" for i in p.items]
    panel_ids = [x.get("id") for x in p.panels]
    for i in p.items:
        pan = [x for x in p.panels if x.get("id") == f"panel-{i['data-panel']}"]
        if len(pan) != 1 or pan[0].get("aria-labelledby") != i.get("id"):
            problems.append(f"navigation item not paired with its panel: {i.get('id')}")
    orphans = sorted(set(panel_ids) - set(item_panels))
    if orphans:
        problems.append(f"panels with no navigation item: {orphans}")
    for m in p.menus:
        if m.get("aria-controls") not in ids:
            problems.append(f"menu button controls a missing menu: {m.get('id')}")
    if p.ext:
        problems.append(f"external resources: {p.ext}")
    bad = sorted({x for x in p.open_targets if x not in ids})
    if bad:
        problems.append(f"links to missing findings: {bad[:10]}")
    bad = sorted({x for x in p.tab_targets if f"tab-{x}" not in ids})
    if bad:
        problems.append(f"links to missing tabs: {bad}")
    got = {
        s: int(n)
        for n, s in re.findall(
            r'class="count c-\w+" data-goto-sev="\w+"><b>(\d+)</b><span>(\w+)</span>',
            html_text,
        )
    }
    for s in SEV:
        if got.get(s) != report.cnt[s]:
            problems.append(
                f"{s} count shows {got.get(s)}, findings.json has {report.cnt[s]} new or open"
            )
    css = re.search(r"<style>(.*?)</style>", html_text, re.DOTALL).group(1)
    gate = css.find("@media (prefers-reduced-motion:no-preference)")
    gate_end = -1
    if gate >= 0:
        depth = 0
        for k in range(css.index("{", gate), len(css)):
            depth += {"{": 1, "}": -1}.get(css[k], 0)
            if depth == 0:
                gate_end = k
                break
    if gate < 0:
        problems.append(
            "the stylesheet has no prefers-reduced-motion: no-preference block"
        )
    elif any(
        not gate < m.start() < gate_end
        for m in re.finditer(r"transition:|animation:", css)
    ):
        problems.append(
            "CSS motion declared outside the prefers-reduced-motion: no-preference block"
        )
    for fid, f, ref in report.lanes.missing:
        problems.append(f"analysis reference not found: {f} {ref} (finding {fid})")
    ids_seen = [f["id"] for f in report.F]
    if len(ids_seen) != len(set(ids_seen)):
        problems.append("findings.json has duplicate ids")
    unknown = sorted({f["status"] for f in report.F} - set(STATUSES))
    if unknown:
        problems.append(
            f"findings.json has statuses the report does not show: {unknown}"
        )
    return problems


# ---------------------------------------------------------------- design

CSS = r"""
:root{
  --bench:#eceeec;--sheet:#fff;--ink:#17201d;--soft:#55625d;--rule:#d5dad7;--well:#f5f7f6;
  --stain:#24566b;--stain-wash:#dfeaee;
  --high:#b3261e;--high-wash:#f8e3e1;--med:#a86400;--med-wash:#fbeed8;--low:#3d5a99;--low-wash:#e3e9f6;--adv:#7b8782;--adv-wash:#e9ecea;
  --mono:ui-monospace,"SF Mono","JetBrains Mono","Cascadia Mono",Menlo,Consolas,monospace;
  --sans:"Inter var","Inter","Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,sans-serif;
  --ease-out:cubic-bezier(.22,1,.36,1);--ease-in-out:cubic-bezier(.65,0,.35,1);
  color-scheme:light}
@media (prefers-color-scheme:dark){:root{
  --bench:#0f1412;--sheet:#171d1b;--ink:#e3e9e6;--soft:#9ba8a3;--rule:#2b3330;--well:#1c2320;
  --stain:#86bcd0;--stain-wash:#1b2c33;
  --high:#ff8a80;--high-wash:#3a1c1a;--med:#f0b04a;--med-wash:#352812;--low:#9db4f0;--low-wash:#1c2438;--adv:#8c9893;--adv-wash:#222a27;
  color-scheme:dark}}
*{box-sizing:border-box}
html{scroll-padding-top:72px}
body{margin:0;background:var(--bench);color:var(--ink);font:15px/1.55 var(--sans);-webkit-font-smoothing:antialiased}
a{color:var(--stain);text-underline-offset:2px}
code{font:12.5px/1.4 var(--mono)}
.muted{color:var(--soft)}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
h2{font-size:1.25rem;letter-spacing:-.01em;margin:0 0 .25rem}
h3{font-size:1rem;margin:2rem 0 .5rem}
p{max-width:75ch}
:focus-visible{outline:2px solid var(--stain);outline-offset:2px;border-radius:4px}

.mast{max-width:1240px;margin:0 auto;padding:22px 20px 10px;display:flex;flex-wrap:wrap;gap:6px 18px;align-items:baseline}
.mast h1{font-size:1.05rem;margin:0;font-weight:650}
.mast .ref{font:12.5px var(--mono);color:var(--soft)}
.tabbar{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bench) 92%,transparent);backdrop-filter:blur(8px);border-bottom:1px solid var(--rule)}
.navbar{list-style:none;position:relative;max-width:1240px;margin:0 auto;padding:0 12px;display:flex;flex-wrap:wrap;gap:2px}
.navbar>li{position:relative}
.navbtn{font:inherit;font-size:14px;white-space:nowrap;background:none;border:0;border-bottom:2px solid transparent;padding:12px 10px 10px;color:var(--soft);cursor:pointer;display:flex;align-items:center;gap:6px}
.navbtn:hover{color:var(--ink)}
.navbtn[aria-current=page],.grp.active>.grpbtn{color:var(--ink);font-weight:600;border-bottom-color:var(--stain)}
.js .navbtn[aria-current=page],.js .grp.active>.grpbtn{border-bottom-color:transparent}
.cur{font-weight:550;color:var(--stain)}.cur:empty{display:none}
.cur::before{content:"/";margin-right:6px;color:var(--rule);font-weight:400}
.chev{display:inline-block;width:6px;height:6px;margin-left:2px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:translateY(-2px) rotate(45deg)}
.grpbtn[aria-expanded=true] .chev{transform:translateY(1px) rotate(-135deg)}
.grpbtn[aria-expanded=true]{color:var(--ink)}
.menu{list-style:none;margin:0;padding:6px;position:absolute;top:calc(100% + 6px);left:0;min-width:250px;background:var(--sheet);border:1px solid var(--rule);border-radius:12px;box-shadow:0 18px 40px -18px rgba(0,0,0,.4);z-index:10;transform-origin:top left}
.js .grp:not(.open)>.menu{display:none}
.menu::before{content:"";position:absolute;left:0;right:0;top:-8px;height:8px}
html:not(.js) .menu{position:static;box-shadow:none;border:0;min-width:0;padding:0 0 8px}
.menuitem{all:unset;box-sizing:border-box;display:grid;grid-template-columns:10px minmax(0,1fr) auto;align-items:center;gap:10px;width:100%;padding:8px 10px;border-radius:8px;cursor:pointer;font-size:14px;color:var(--ink)}
.menuitem:hover,.menuitem:focus-visible{background:var(--well)}
.menuitem:focus-visible{outline:2px solid var(--stain);outline-offset:-2px}
.menuitem[aria-current=page]{background:var(--stain-wash);font-weight:600}
.mdot{width:8px;height:8px;border-radius:50%;background:var(--stain)}
.mdot.fb{background:var(--med)}.mdot.fail{background:var(--high)}.mdot.none{background:var(--rule)}
.mdot.na{background:transparent;border:1px solid var(--adv);box-sizing:border-box}
.mi-meta{font-size:12px;color:var(--soft);font-variant-numeric:tabular-nums}
.mi-meta.hot{color:var(--high);font-weight:600}
.navbar>li.ink{position:absolute;bottom:0;left:0;width:0;height:2px;background:var(--stain);border-radius:2px;pointer-events:none;list-style:none}
html:not(.js) .ink{display:none}
main{max-width:1240px;margin:0 auto;padding:24px 20px 80px}
.js section.sect[hidden]{display:none}
section.sect{outline:none}
section.sect+section.sect{margin-top:48px}
.js section.sect+section.sect{margin-top:0}

.verdict{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:28px;align-items:end;margin-bottom:22px}
.verdict h2{font-size:clamp(1.45rem,2.6vw,2.05rem);line-height:1.2;font-weight:680;letter-spacing:-.02em;max-width:24ch}
.verdict p{color:var(--soft);margin:.6rem 0 0}
.counts{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--rule);border:1px solid var(--rule);border-radius:10px;overflow:hidden}
.count{background:var(--sheet);padding:12px 14px;border:0;font:inherit;color:inherit;text-align:left;cursor:pointer}
.count:hover{background:var(--well);box-shadow:0 6px 18px -10px rgba(0,0,0,.35);position:relative;z-index:1}
.count b{display:block;font:600 2rem/1 var(--mono);font-variant-numeric:tabular-nums;letter-spacing:-.03em}
.count span{font-size:13px;color:var(--soft)}
.c-high b{color:var(--high)}.c-medium b{color:var(--med)}.c-low b{color:var(--low)}.c-advisory b{color:var(--adv)}

.mapcard{background:var(--sheet);border:1px solid var(--rule);border-radius:14px;padding:18px 18px 14px}
.maphead{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:baseline;margin-bottom:10px}
.maphead h3{margin:0}
.legend{display:flex;gap:14px;font-size:12.5px;color:var(--soft);flex-wrap:wrap}
.legend i{margin-right:5px;vertical-align:-1px}
.pipeline{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));position:relative}
.pipeline::before{content:"";position:absolute;left:calc(50% / var(--n));right:calc(50% / var(--n));top:21px;border-top:2px solid var(--rule)}
.pipeline::after{content:"";position:absolute;left:calc(50% / var(--n));top:21px;height:2px;width:calc((100% - 100% / var(--n)) * var(--p,0));background:var(--stain);border-radius:2px;opacity:var(--po,0)}
.node{position:relative;min-width:0}
.nodebtn{all:unset;box-sizing:border-box;display:flex;flex-direction:column;align-items:center;text-align:center;gap:4px;width:100%;padding:12px 4px 10px;border-radius:10px;cursor:pointer}
.knot{display:inline-block;width:20px;height:20px;border-radius:50%;background:var(--sheet);border:2px solid var(--rule);position:relative;z-index:1}
.worst-high .knot{border-color:var(--high);background:var(--high);box-shadow:0 0 0 5px var(--high-wash),0 0 0 6px color-mix(in srgb,var(--high) 30%,transparent)}
.worst-medium .knot{border-color:var(--med);background:var(--med-wash)}
.worst-low .knot{border-color:var(--low);background:var(--low-wash)}
.worst-high .nodebtn{background:linear-gradient(to bottom,color-mix(in srgb,var(--high-wash) 85%,transparent) 0,transparent 92%)}
.worst-high .nname{color:var(--high)}
.nname{font-weight:620;font-size:13.5px;line-height:1.25;margin-top:4px}
.ndesc{font-size:11.5px;color:var(--soft);line-height:1.3;min-height:2.6em}
.dots{display:flex;flex-wrap:wrap;justify-content:center;gap:3px;max-width:72px;min-height:10px;margin-top:2px}
.d{display:inline-block;width:8px;height:8px;border-radius:50%}
.d-high{background:var(--high);width:11px;height:11px;box-shadow:0 0 0 2px var(--high-wash)}.d-medium{background:var(--med)}.d-low{background:var(--low)}.d-advisory{background:var(--adv)}
.ncount{display:flex;flex-direction:column;font-size:11.5px;line-height:1.35;margin-top:2px}
.t-high{display:inline-block;background:var(--high);color:#fff;border-radius:999px;padding:0 8px;margin:1px auto 2px;font-size:11.5px;font-weight:650}
.mapnote{font-size:12.5px;color:var(--soft);margin:10px 2px 0}
.nodebtn:hover,.nodebtn:focus-visible{background:var(--well)}
.worst-high .nodebtn:hover,.worst-high .nodebtn:focus-visible{background:var(--high-wash)}
.pipeline:has(.nodebtn:hover) .nodebtn:not(:hover),
.pipeline:has(.nodebtn[aria-pressed=true]) .nodebtn:not([aria-pressed=true]):not(:hover){opacity:.42}
.nodebtn[aria-pressed=true]{background:var(--stain-wash);box-shadow:inset 0 0 0 1.5px var(--stain)}
.worst-high .nodebtn[aria-pressed=true]{background:var(--high-wash);box-shadow:inset 0 0 0 1.5px var(--high)}

.grid2{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(0,1fr);gap:20px;margin-top:20px;align-items:start}
.panel{background:var(--sheet);border:1px solid var(--rule);border-radius:14px;padding:18px}
.panel h3{margin:0 0 .75rem}
.panel+.panel{margin-top:20px}
.fixfirst{list-style:none;margin:0;padding:0;counter-reset:f}
.fixfirst>li{counter-increment:f;display:grid;grid-template-columns:28px 1fr;gap:4px 10px;padding:12px 0;border-top:1px solid var(--rule)}
.fixfirst>li:first-child{border-top:0;padding-top:2px}
.fixfirst>li::before{content:counter(f);grid-row:1 / span 3;font:600 13px/26px var(--mono);text-align:center;width:26px;height:26px;border-radius:50%;background:var(--high-wash);color:var(--high)}
.fixfirst>li>details{grid-column:2}
.fixfirst details summary{list-style:none;cursor:pointer;display:flex;flex-direction:column;gap:2px}
.fixfirst details summary::-webkit-details-marker{display:none}
.fixfirst details summary:hover .fx-title{color:var(--stain)}
.fx-title{font-weight:620}.fx-gist{color:var(--soft);font-size:14px}
.fx-meta{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;font-size:12.5px;margin-top:2px}
.more{font-size:12.5px;color:var(--stain);text-decoration:underline;text-underline-offset:2px}
.fixfirst details[open] .more{display:none}
.fixfirst .fbody,.fixfirst .analysis,.fixfirst .goto{padding:10px 0 0;grid-template-columns:120px minmax(0,1fr)}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.stats.wide{grid-template-columns:repeat(auto-fill,minmax(180px,1fr));margin-bottom:8px}
.stat{background:var(--well);border-radius:10px;padding:10px 12px}
button.stat{all:unset;box-sizing:border-box;display:block;cursor:pointer;background:var(--well);border-radius:10px;padding:10px 12px}
button.stat:hover{background:var(--stain-wash)}
button.stat:focus-visible{outline:2px solid var(--stain);outline-offset:2px}
.stat b{display:block;font:600 1.5rem/1.1 var(--mono);font-variant-numeric:tabular-nums}
.stat span{font-size:12.5px;color:var(--soft);line-height:1.3;display:block}
.stat .go{font-size:12px;color:var(--stain);margin-top:4px}
.stat.warn b{color:var(--high)}
.big-callout{font-size:15px;line-height:1.45;margin:0 0 4px}
.big-callout b{font:600 1.05em var(--mono)}
.lanes{list-style:none;margin:10px 0 0;padding:0;display:flex;flex-wrap:wrap;gap:6px}
.lanes button,.lanes li.na,.lanes li.notab{font-size:12px;padding:3px 8px;border-radius:999px;background:var(--well);display:flex;gap:6px;align-items:center}
.lanes button{all:unset;cursor:pointer;font-size:12px;padding:3px 8px;border-radius:999px;background:var(--well);display:flex;gap:6px;align-items:center}
.lanes button:hover{background:var(--stain-wash)}
.lanes button:focus-visible{outline:2px solid var(--stain)}
.lanes button::before,.lanes li.na::before,.lanes li.notab::before{content:"";width:7px;height:7px;border-radius:50%;background:var(--stain)}
.lanes .fb::before{background:var(--med)}.lanes .fail::before{background:var(--high)}
.lanes li.na{color:var(--soft)}.lanes li.na::before{background:transparent;border:1px solid var(--adv)}
.legend-note{color:var(--soft);font-size:12.5px;margin-bottom:0}
.linkbtn{all:unset;color:var(--stain);cursor:pointer;font-size:13.5px;text-decoration:underline;text-underline-offset:2px}
.linkbtn:focus-visible{outline:2px solid var(--stain);outline-offset:2px}

.filters{position:sticky;top:46px;z-index:4;background:var(--bench);padding:12px 0 10px;display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;border-bottom:1px solid var(--rule);margin-bottom:12px}
.seg{display:inline-flex;border:1px solid var(--rule);border-radius:8px;overflow:hidden;background:var(--sheet)}
.seg button{font:inherit;font-size:13px;border:0;background:none;color:var(--soft);padding:6px 10px;cursor:pointer;display:flex;gap:6px;align-items:center}
.seg button+button{border-left:1px solid var(--rule)}
.seg button[aria-pressed=true]{background:var(--stain-wash);color:var(--ink);font-weight:600}
.seg .n{font:12px var(--mono);color:var(--soft)}
.search{font:inherit;font-size:14px;padding:6px 10px;border:1px solid var(--rule);border-radius:8px;background:var(--sheet);color:var(--ink);min-width:220px;flex:1;max-width:340px}
.shown{font-size:13px;color:var(--soft);margin-left:auto}
.flist{display:flex;flex-direction:column;gap:6px}
.frow{background:var(--sheet);border:1px solid var(--rule);border-left:4px solid var(--adv);border-radius:8px;scroll-margin-top:130px}
.frow:hover{border-color:color-mix(in srgb,var(--stain) 35%,var(--rule))}
.frow.sev-high{border-left-color:var(--high)}.frow.sev-medium{border-left-color:var(--med)}.frow.sev-low{border-left-color:var(--low)}
.frow[hidden]{display:none}
.frow.flash{box-shadow:0 0 0 3px var(--stain),0 10px 30px -12px color-mix(in srgb,var(--stain) 60%,transparent)}
.frow>details>summary{list-style:none;display:grid;grid-template-columns:78px minmax(0,1fr) auto;gap:12px;align-items:start;padding:10px 40px 10px 12px;cursor:pointer;position:relative}
.frow>details>summary::-webkit-details-marker{display:none}
.frow>details>summary:hover{background:var(--well)}
.frow>details[open]>summary{border-bottom:1px solid var(--rule)}
.frow>details>summary::after,details.lane>summary::before,details.raw>summary::before{content:"";display:inline-block;width:7px;height:7px;border-right:2px solid currentColor;border-bottom:2px solid currentColor;transform:rotate(-45deg)}
.frow>details>summary::after{position:absolute;right:16px;top:16px;color:var(--soft)}
.frow>details[open]>summary::after{transform:rotate(45deg)}
.pill{display:inline-block;font-size:12px;font-weight:650;padding:2px 8px;border-radius:999px;text-align:center;margin-top:1px}
.p-high{background:var(--high);color:#fff}.p-medium{background:var(--med-wash);color:var(--med)}.p-low{background:var(--low-wash);color:var(--low)}.p-advisory{background:var(--adv-wash);color:var(--soft)}
@media (prefers-color-scheme:dark){.p-high,.t-high{color:#2a0c0a}}
.ft{display:flex;flex-direction:column;gap:2px;min-width:0}
.ftitle{font-weight:600}.fgist{color:var(--soft);font-size:14px}
.fmeta{display:flex;gap:8px;flex-wrap:wrap;align-items:center;font-size:12.5px;color:var(--soft)}
.stage-tag{background:var(--well);border-radius:4px;padding:0 6px}
.st{border-radius:4px;padding:0 6px;font-weight:600}.st-new{background:var(--stain-wash);color:var(--stain)}.st-open{background:var(--adv-wash);color:var(--soft)}.st-fixed{background:var(--adv-wash)}
.fissue{display:flex;flex-direction:column;align-items:flex-end;gap:2px;font-size:12.5px;max-width:220px;text-align:right}
.chip{font:12.5px var(--mono);background:var(--stain-wash);border-radius:4px;padding:1px 6px}
.chip-none{font-family:var(--sans);background:var(--high-wash);color:var(--high);font-weight:600}
.chip-rel{color:var(--soft)}
.mrchip{font-size:12px;border-radius:4px;padding:1px 6px;white-space:nowrap;font-weight:600}
.mr-fixes{background:var(--stain-wash);color:var(--stain)}.mr-partial{background:var(--med-wash);color:var(--med)}.mr-worse{background:var(--high-wash);color:var(--high)}
.mrstate{border-radius:4px;padding:0 6px;font-weight:600}.v-active{background:var(--stain-wash);color:var(--stain)}.v-stale,.v-superseded{background:var(--med-wash);color:var(--med)}
.fbody{display:grid;grid-template-columns:150px minmax(0,1fr);gap:8px 16px;margin:0;padding:14px 16px 16px 102px}
.fbody dt{color:var(--soft);font-size:13px}.fbody dd{margin:0;max-width:85ch}
.locs{margin:0;padding:0;list-style:none}
.analysis{padding:0 16px 14px 102px}
.analysis h4{font-size:13px;color:var(--soft);font-weight:600;margin:4px 0 8px}
details.lane{border:1px solid var(--rule);border-radius:8px;margin:6px 0;background:var(--well)}
details.lane>summary,details.raw>summary{list-style:none;cursor:pointer}
details.lane>summary::-webkit-details-marker,details.raw>summary::-webkit-details-marker{display:none}
details.lane>summary{padding:8px 12px;font-size:13.5px;font-weight:560}
details.lane>summary:hover{background:var(--stain-wash)}
details.lane[open]>summary{border-bottom:1px solid var(--rule)}
details.lane>summary::before,details.raw>summary::before{margin-right:10px;vertical-align:1px;color:var(--stain)}
details.lane[open]>summary::before,details.raw[open]>summary::before{transform:rotate(45deg)}
.lanebody{padding:4px 14px 10px;font-size:14px}
.lanebody p,.lanebody li{max-width:95ch}
.lanebody h4{font-size:13.5px;margin:10px 0 4px}
.lanebody ul{padding-left:1.1rem;margin:6px 0}
dl.lanedl{display:grid;grid-template-columns:140px minmax(0,1fr);gap:6px 14px;margin:8px 0}
dl.lanedl dt{color:var(--soft);font-size:13px}dl.lanedl dd{margin:0}
.goto{padding:0 16px 14px 102px;margin:0}
.lanebtn{font:inherit;font-size:13px;border:1px solid var(--rule);background:var(--sheet);color:var(--stain);border-radius:999px;padding:1px 9px;cursor:pointer;margin:0 4px 4px 0}
.lanebtn:hover{background:var(--stain-wash)}
.lanebtn-static{font-size:13px;color:var(--soft);margin-right:6px}
.relf{display:flex;flex-direction:column;gap:3px;align-items:flex-start}
.relf button,.tool button{all:unset;cursor:pointer;color:var(--stain);text-decoration:underline;text-underline-offset:2px}
.relf button{font-size:13px}.tool button{font-weight:600}
.relf button:focus-visible,.tool button:focus-visible{outline:2px solid var(--stain)}
.empty{padding:24px;text-align:center;color:var(--soft);background:var(--sheet);border:1px dashed var(--rule);border-radius:8px}

.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px;margin:12px 0}
.kv div{background:var(--sheet);border:1px solid var(--rule);border-radius:8px;padding:8px 12px}
.kv dt{font-size:12px;color:var(--soft)}.kv dd{margin:0;font-weight:550;word-break:break-word}
.tw{overflow-x:auto;margin:8px 0 16px;border:1px solid var(--rule);border-radius:8px;background:var(--sheet)}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:7px 10px;text-align:left;vertical-align:top;border-bottom:1px solid var(--rule)}
tr:last-child td{border-bottom:0}
thead th{font-weight:600;color:var(--soft);font-size:12.5px;background:var(--well)}
.sortbtn{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:6px;white-space:nowrap}
.sortbtn:hover{text-decoration:underline;text-underline-offset:3px}
.sortbtn:focus-visible{outline:2px solid var(--stain);outline-offset:2px;border-radius:4px}
.sortglyph{display:inline-block;width:0;height:0;border-left:4px solid transparent;border-right:4px solid transparent;border-bottom:5px solid currentColor;opacity:.3}
th[aria-sort=ascending] .sortglyph{opacity:1}
th[aria-sort=descending] .sortglyph{opacity:1;transform:rotate(180deg)}
td code{word-break:break-all}
pre{white-space:pre-wrap;word-break:break-word;background:var(--well);border:1px solid var(--rule);border-radius:8px;padding:12px;font:12px/1.5 var(--mono);max-height:560px;overflow:auto}
details.raw{margin:14px 0}
details.raw>summary{color:var(--stain);font-size:14px}
.lede{color:var(--soft);margin:.25rem 0 1rem}
.callout{background:var(--sheet);border:1px solid var(--rule);border-left:4px solid var(--stain);border-radius:8px;padding:10px 14px;margin:12px 0}
ul.plain{padding-left:1.1rem}ul.plain li{margin:.3rem 0;max-width:90ch}

@media (max-width:1000px){
  .verdict,.grid2{grid-template-columns:1fr}
  .pipeline{grid-template-columns:1fr;gap:2px}
  .pipeline::before{left:21px;right:auto;top:20px;bottom:20px;border-top:0;border-left:2px solid var(--rule)}
  .pipeline::after{left:21px;top:20px;width:2px;height:calc((100% - 40px) * var(--p,0))}
  .nodebtn{display:grid;grid-template-columns:22px minmax(0,1fr) auto;grid-template-areas:"k n c" "k s c" "k d c";align-items:center;text-align:left;gap:0 12px;padding:8px 10px}
  .knot{grid-area:k}.nname{grid-area:n;margin:0}.ndesc{grid-area:s;min-height:0}.dots{grid-area:d;justify-content:flex-start;max-width:none}.ncount{grid-area:c;text-align:right}
}
@media (max-width:640px){
  main{padding:16px 16px 60px}.mast{padding:16px 16px 8px}
  .counts{grid-template-columns:repeat(2,1fr)}
  .frow>details>summary{grid-template-columns:minmax(0,1fr);gap:6px}
  .pill{justify-self:start}
  .fissue{align-items:flex-start;text-align:left;max-width:none}
  .fbody,.fixfirst .fbody{grid-template-columns:1fr;padding:12px 14px}
  .analysis,.goto{padding:0 14px 12px}
  dl.lanedl{grid-template-columns:1fr}
  .fbody dt{margin-top:4px}
  .search{max-width:none;min-width:0;flex:1 1 100%;order:3}
  .shown{margin-left:0}
  .filters{top:44px}
  .navbar{padding:0 8px}
  .navbar>li.grp{position:static}
  .menu{left:8px;right:8px;min-width:0}
}
@media print{.tabbar,.filters{display:none}.js section.sect[hidden]{display:block}}

/* Every transition and animation lives in this block, so readers who ask for reduced motion get none. */
@media (prefers-reduced-motion:no-preference){
  html{scroll-behavior:smooth}
  .count,.nodebtn,.knot,.d,.nname,.frow>details>summary,.lanebtn,.seg button,button.stat,.lanes button,.navbtn,.menuitem,
  details.lane>summary,.chip,.linkbtn,.relf button,.tool button,.search,.stat{
    transition:background-color .2s var(--ease-out),color .2s var(--ease-out),border-color .2s var(--ease-out),
      box-shadow .3s var(--ease-out),transform .3s var(--ease-out),opacity .3s var(--ease-out)}
  .frow{transition:box-shadow .9s var(--ease-out),border-color .2s var(--ease-out)}
  .frow>details>summary::after,details.lane>summary::before,details.raw>summary::before,.chev{transition:transform .28s var(--ease-out)}
  .pipeline::after{transition:width .5s var(--ease-out),height .5s var(--ease-out),opacity .3s var(--ease-out)}
  .ink{transition:left .34s var(--ease-out),width .34s var(--ease-out)}
  .search:focus{box-shadow:0 0 0 3px var(--stain-wash)}
  .count:hover{transform:translateY(-2px)}
  .nodebtn:hover,.nodebtn:focus-visible,.nodebtn[aria-pressed=true]{transform:translateY(-2px)}
  .nodebtn:hover .knot,.nodebtn:focus-visible .knot{transform:scale(1.2)}
  .nodebtn:hover .d,.nodebtn:focus-visible .d{transform:scale(1.25)}
  .nodebtn[aria-pressed=true] .knot{transform:scale(1.25)}
  .pipeline.intro::before{animation:rail .7s var(--ease-in-out) both}
  .pipeline.intro .knot{animation:knot .45s var(--ease-out) both;animation-delay:calc(120ms + var(--i) * 55ms)}
  .pipeline.intro .nname,.pipeline.intro .ndesc,.pipeline.intro .ncount{animation:rise .45s var(--ease-out) both;animation-delay:calc(160ms + var(--i) * 55ms)}
  .pipeline.intro .dots{animation:rise .45s var(--ease-out) both;animation-delay:calc(260ms + var(--i) * 55ms)}
  .pipeline.intro .worst-high .knot{animation:knot .45s var(--ease-out) both,pulse 1.1s var(--ease-out) both;animation-delay:calc(120ms + var(--i) * 55ms),calc(700ms + var(--i) * 40ms)}
}
@media (prefers-reduced-motion:no-preference) and (max-width:1000px){.nodebtn:hover,.nodebtn:focus-visible,.nodebtn[aria-pressed=true]{transform:translateX(3px)}}
@keyframes rail{from{transform:scaleX(0);transform-origin:left}to{transform:scaleX(1);transform-origin:left}}
@keyframes knot{from{transform:scale(.3);opacity:0}to{transform:scale(1);opacity:1}}
@keyframes rise{from{transform:translateY(6px);opacity:0}to{transform:none;opacity:1}}
@keyframes pulse{0%{box-shadow:0 0 0 0 color-mix(in srgb,var(--high) 45%,transparent)}70%{box-shadow:0 0 0 12px transparent}100%{box-shadow:0 0 0 5px var(--high-wash),0 0 0 6px color-mix(in srgb,var(--high) 30%,transparent)}}
@media (max-width:1000px){@keyframes rail{from{transform:scaleY(0);transform-origin:top}to{transform:scaleY(1);transform-origin:top}}}
"""

JS = r"""
document.documentElement.classList.add('js');
const H0=location.hash.slice(1);
const RM=matchMedia('(prefers-reduced-motion: reduce)');
const motion=()=>!RM.matches;
const EASE='cubic-bezier(.22,1,.36,1)';
const navbar=document.querySelector('.navbar');
const items=[...document.querySelectorAll('[data-panel]')];
const groups=[...document.querySelectorAll('.grp')];
const tops=[...document.querySelectorAll('.navbar>li>.navbtn')];
const ink=document.createElement('li');ink.className='ink';ink.setAttribute('aria-hidden','true');navbar.appendChild(ink);
const topOf=id=>{const b=document.getElementById('tab-'+id);const g=b&&b.closest('.grp');return g?g.querySelector('.grpbtn'):b};
const moveInk=t=>{if(!t)return;const r=t.getBoundingClientRect(),n=navbar.getBoundingClientRect();ink.style.left=(r.left-n.left)+'px';ink.style.top=(r.bottom-n.top-2)+'px';ink.style.bottom='auto';ink.style.width=r.width+'px'};
let ready=false,current=null;
function closeMenus(except){groups.forEach(g=>{if(g!==except&&g.classList.contains('open')){g.classList.remove('open');g._hover=false;g.querySelector('.grpbtn').setAttribute('aria-expanded','false')}})}
function openMenu(g,focus){
  const was=g.classList.contains('open');
  closeMenus(g);g.classList.add('open');g.querySelector('.grpbtn').setAttribute('aria-expanded','true');
  const m=g.querySelector('.menu');
  if(!was&&motion())m.animate([{opacity:0,transform:'translateY(-6px) scale(.98)'},{opacity:1,transform:'none'}],{duration:180,easing:EASE});
  const its=[...m.querySelectorAll('.menuitem')];
  if(focus==='first')(its.find(i=>i.getAttribute('aria-current')==='page')||its[0]).focus();
  if(focus==='last')its[its.length-1].focus();
}
function sel(id,focus,keep){
  const btn=document.getElementById('tab-'+id);if(!btn||!btn.dataset.panel)return;
  let shown=null;
  items.forEach(b=>{const on=b===btn;on?b.setAttribute('aria-current','page'):b.removeAttribute('aria-current');const p=document.getElementById('panel-'+b.dataset.panel);if(on&&p.hidden)shown=p;p.hidden=!on});
  groups.forEach(g=>{const act=g.contains(btn);g.classList.toggle('active',act);g.querySelector('.cur').textContent=act?btn.querySelector('.mi-label').textContent:''});
  closeMenus();current=id;
  if(focus)topOf(id).focus({preventScroll:true});
  try{history.replaceState(null,'','#tab-'+id)}catch(e){}
  if(!keep)window.scrollTo({top:0,behavior:'instant'});
  if(shown&&ready&&motion())shown.animate([{opacity:0,transform:'translateY(10px)'},{opacity:1,transform:'none'}],{duration:300,easing:EASE});
  requestAnimationFrame(()=>moveInk(topOf(id)));
}
items.forEach(b=>b.addEventListener('click',()=>sel(b.dataset.panel)));
groups.forEach(g=>{
  const gb=g.querySelector('.grpbtn');
  gb.addEventListener('click',()=>{if(g._hover){g._hover=false;return}g.classList.contains('open')?closeMenus():openMenu(g,null)});
  let tOpen,tClose;
  const hoverable=ev=>ev.pointerType==='mouse'||ev.pointerType==='pen';
  g.addEventListener('pointerenter',ev=>{if(!hoverable(ev))return;clearTimeout(tClose);if(g.classList.contains('open'))return;
    const anyOpen=groups.some(x=>x.classList.contains('open'));
    tOpen=setTimeout(()=>{openMenu(g,null);g._hover=true},anyOpen?0:90)});
  g.addEventListener('pointerleave',ev=>{if(!hoverable(ev))return;clearTimeout(tOpen);
    if(g._hover&&!g.contains(document.activeElement))tClose=setTimeout(()=>{if(g._hover){g._hover=false;g.classList.remove('open');gb.setAttribute('aria-expanded','false')}},220)});
  gb.addEventListener('keydown',ev=>{if(ev.key==='ArrowDown'){ev.preventDefault();openMenu(g,'first')}else if(ev.key==='ArrowUp'){ev.preventDefault();openMenu(g,'last')}});
  g.querySelector('.menu').addEventListener('keydown',ev=>{
    const its=[...g.querySelectorAll('.menuitem')];const i=its.indexOf(document.activeElement);let j=null;
    if(ev.key==='ArrowDown')j=(i+1)%its.length;else if(ev.key==='ArrowUp')j=(i-1+its.length)%its.length;else if(ev.key==='Home')j=0;else if(ev.key==='End')j=its.length-1;
    else if(ev.key==='Escape'){ev.preventDefault();closeMenus();gb.focus();return}
    if(j!==null){ev.preventDefault();its[j].focus()}
  });
  g.addEventListener('focusout',ev=>{if(!g.contains(ev.relatedTarget))closeMenus()});
});
tops.forEach((t,i)=>t.addEventListener('keydown',ev=>{let j=null;if(ev.key==='ArrowRight')j=(i+1)%tops.length;else if(ev.key==='ArrowLeft')j=(i-1+tops.length)%tops.length;if(j!==null){ev.preventDefault();closeMenus();tops[j].focus()}}));
document.addEventListener('click',ev=>{if(!ev.target.closest('.grp'))closeMenus()});
document.addEventListener('keydown',ev=>{if(ev.key==='Escape')closeMenus()});
sel(H0.startsWith('tab-')&&document.getElementById(H0)?H0.slice(4):items[0].dataset.panel);
addEventListener('resize',()=>moveInk(topOf(current)));

document.querySelectorAll('table.sortable').forEach(t=>{
  const headers=[...t.tHead.rows[0].cells];
  headers.forEach((th,ci)=>{
    const b=th.querySelector('.sortbtn');if(!b)return;
    b.addEventListener('click',()=>{
      const dir=th.getAttribute('aria-sort')==='ascending'?'descending':'ascending';
      headers.forEach(x=>{if(x.hasAttribute('aria-sort'))x.setAttribute('aria-sort','none')});
      th.setAttribute('aria-sort',dir);
      const body=t.tBodies[0],rows=[...body.rows],num=th.dataset.type==='num';
      rows.forEach((r,i)=>{r._i=i});
      const key=r=>{const v=r.cells[ci]?(r.cells[ci].dataset.sort??r.cells[ci].textContent.trim()):'';return num?parseFloat(v):v};
      const before=motion()?new Map(rows.map(r=>[r,r.getBoundingClientRect().top])):null;
      rows.sort((a,b)=>{const x=key(a),y=key(b);let c;
        if(num){const xn=isNaN(x),yn=isNaN(y);c=xn&&yn?0:xn?1:yn?-1:x-y}else c=String(x).localeCompare(String(y),undefined,{numeric:true,sensitivity:'base'});
        if(c===0)return a._i-b._i;return dir==='ascending'?c:-c});
      rows.forEach(r=>body.appendChild(r));
      if(before)rows.forEach(r=>{const dy=before.get(r)-r.getBoundingClientRect().top;if(Math.abs(dy)>1)r.animate([{transform:`translateY(${dy}px)`},{transform:'none'}],{duration:320,easing:EASE})});
    });
  });
});

function animDetails(d){
  const s=d.querySelector(':scope > summary');
  const closing=d._closing;
  if(d._a){d._a.cancel();d._a=null}
  const opening=closing?true:!d.open;
  const start=d.getBoundingClientRect().height;
  d._closing=false;
  if(opening)d.open=true;
  const end=opening?d.getBoundingClientRect().height:s.offsetHeight+(d.offsetHeight-d.clientHeight);
  d.style.overflow='hidden';
  const a=d.animate({height:[start+'px',end+'px']},{duration:opening?320:240,easing:EASE});
  d._a=a;d._closing=!opening;
  if(opening)[...d.children].filter(c=>c!==s).forEach(c=>c.animate([{opacity:0,transform:'translateY(-6px)'},{opacity:1,transform:'none'}],{duration:320,easing:EASE}));
  a.onfinish=()=>{if(!opening)d.open=false;d.style.overflow='';d._a=null;d._closing=false};
}

document.querySelectorAll('.pipeline').forEach(pl=>{
  const btns=[...pl.querySelectorAll('.nodebtn')];
  const last=Math.max(1,(+pl.dataset.n||1)-1);
  const rail=(idx,on)=>{if(idx!==null)pl.style.setProperty('--p',idx/last);pl.style.setProperty('--po',on?1:0)};
  pl._rest=()=>{const s=btns.find(b=>b.getAttribute('aria-pressed')==='true');s?rail(+s.dataset.idx,true):rail(null,false)};
  btns.forEach(b=>{['pointerenter','focus'].forEach(t=>b.addEventListener(t,()=>rail(+b.dataset.idx,true)));['pointerleave','blur'].forEach(t=>b.addEventListener(t,pl._rest))});
});

const ex=document.getElementById('explorer');
if(ex){
  const rows=[...ex.querySelectorAll('.frow')];
  const q=document.getElementById('q');
  const st={sev:new Set(['High','Medium','Low']),stage:null,tracked:'all',mr:'all',q:''};
  const out=document.getElementById('shown');
  const empty=document.getElementById('ex-empty');
  function apply(animate){
    const before=new Map();
    if(animate&&motion())rows.forEach(r=>{if(!r.hidden)before.set(r,r.getBoundingClientRect().top)});
    let n=0;const fresh=[];
    rows.forEach(r=>{const ok=st.sev.has(r.dataset.sev)&&(!st.stage||r.dataset.stage===st.stage)&&(st.tracked==='all'||r.dataset.tracked===st.tracked)&&(st.mr==='all'||r.dataset.mr.split(' ').includes(st.mr))&&(!st.q||r.dataset.q.includes(st.q));if(ok&&r.hidden)fresh.push(r);r.hidden=!ok;if(ok)n++});
    const sb=st.stage&&document.querySelector('[data-stage-filter="'+CSS.escape(st.stage)+'"] .nname');
    out.textContent=`Showing ${n} of ${rows.length}`+(sb?` in ${sb.textContent}`:'');
    empty.hidden=n>0;
    document.querySelectorAll('[data-sev-filter]').forEach(b=>b.setAttribute('aria-pressed',st.sev.has(b.dataset.sevFilter)));
    document.querySelectorAll('[data-stage-filter]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.stageFilter===st.stage));
    document.querySelectorAll('[data-tracked-filter]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.trackedFilter===st.tracked));
    document.querySelectorAll('[data-mr-filter]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mrFilter===st.mr));
    document.querySelectorAll('.pipeline-filter').forEach(pl=>pl._rest&&pl._rest());
    if(animate&&motion()){
      before.forEach((top,r)=>{if(r.hidden)return;const dy=top-r.getBoundingClientRect().top;if(Math.abs(dy)>1)r.animate([{transform:`translateY(${dy}px)`},{transform:'none'}],{duration:360,easing:EASE})});
      fresh.slice(0,30).forEach((r,i)=>r.animate([{opacity:0,transform:'translateY(8px)'},{opacity:1,transform:'none'}],{duration:300,delay:i*16,easing:EASE,fill:'backwards'}));
    }
  }
  const resetTo=(o)=>{st.sev=new Set(o.sev||['High','Medium','Low']);st.stage=o.stage||null;st.tracked=o.tracked||'all';st.mr=o.mr||'all';st.q='';q.value=''};
  document.querySelectorAll('[data-sev-filter]').forEach(b=>b.addEventListener('click',()=>{const s=b.dataset.sevFilter;st.sev.has(s)?st.sev.delete(s):st.sev.add(s);apply(true)}));
  document.querySelectorAll('[data-stage-filter]').forEach(b=>b.addEventListener('click',()=>{st.stage=st.stage===b.dataset.stageFilter?null:b.dataset.stageFilter;apply(true)}));
  document.querySelectorAll('[data-tracked-filter]').forEach(b=>b.addEventListener('click',()=>{st.tracked=b.dataset.trackedFilter;apply(true)}));
  document.querySelectorAll('[data-mr-filter]').forEach(b=>b.addEventListener('click',()=>{st.mr=b.dataset.mrFilter;apply(true)}));
  let qt;q.addEventListener('input',()=>{clearTimeout(qt);qt=setTimeout(()=>{st.q=q.value.trim().toLowerCase();apply(true)},120)});
  document.getElementById('reset').addEventListener('click',()=>{resetTo({});apply(true)});
  const go=o=>{resetTo(o);apply(false);sel('matrix')};
  document.querySelectorAll('[data-goto-stage]').forEach(b=>b.addEventListener('click',()=>go({stage:b.dataset.gotoStage})));
  document.querySelectorAll('[data-goto-sev]').forEach(b=>b.addEventListener('click',()=>go({sev:[b.dataset.gotoSev]})));
  document.querySelectorAll('[data-goto-untracked]').forEach(b=>b.addEventListener('click',()=>go({tracked:'no'})));
  document.querySelectorAll('[data-goto-mr]').forEach(b=>b.addEventListener('click',()=>go({mr:b.dataset.gotoMr,sev:['High','Medium','Low']})));
  apply(false);
  window.openFinding=id=>{
    const r=document.getElementById(id);if(!r)return;
    if(ex.contains(r)&&r.hidden){resetTo({sev:['High','Medium','Low',r.dataset.sev]});apply(false)}
    sel('matrix',false,true);
    r.querySelector('details').open=true;
    requestAnimationFrame(()=>{r.scrollIntoView({block:'start',behavior:ready&&motion()?'smooth':'auto'});r.classList.add('flash');setTimeout(()=>r.classList.remove('flash'),1600)});
    try{history.replaceState(null,'','#'+id)}catch(e){}
  };
}
document.addEventListener('click',ev=>{
  const of=ev.target.closest('[data-open-finding]');if(of){ev.preventDefault();window.openFinding&&window.openFinding(of.dataset.openFinding);return}
  const gt=ev.target.closest('[data-goto-tab]');if(gt){ev.preventDefault();const id=gt.dataset.gotoTab;if(document.getElementById('tab-'+id)){const a=gt.dataset.gotoAnchor&&document.getElementById(gt.dataset.gotoAnchor);sel(id,false,!!a);if(a)requestAnimationFrame(()=>a.scrollIntoView({block:'start',behavior:motion()?'smooth':'auto'}))}return}
  const s=ev.target.closest('summary');
  if(s&&motion()&&!ev.target.closest('a,button')&&s.parentElement.tagName==='DETAILS'){ev.preventDefault();animDetails(s.parentElement)}
});
if(H0.startsWith('f-')&&window.openFinding)window.openFinding(H0);
const intro=document.querySelector('#panel-overview:not([hidden]) .pipeline');
if(intro&&motion()){intro.classList.add('intro');setTimeout(()=>intro.classList.remove('intro'),2200)}
requestAnimationFrame(()=>{ready=true});
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--artifacts", default=".scanner-report-artifacts", type=Path)
    ap.add_argument("--out", default="scanner-aggregate-report.html", type=Path)
    ap.add_argument(
        "--check",
        action="store_true",
        help="validate the rendered report and exit 1 on problems",
    )
    args = ap.parse_args()
    cwd = Path.cwd()
    artifacts, out = inside(cwd, args.artifacts), inside(cwd, args.out)
    if artifacts is None or out is None or out.suffix != ".html":
        sys.exit(
            "--artifacts and --out must stay inside the working directory, and --out must end in .html"
        )
    inputs = {}
    for name in ("findings.json", "report-context.json"):
        path = artifacts / name
        try:
            inputs[name] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as err:
            sys.exit(f"cannot read {path}: {err}")
    doc, ctx = inputs["findings.json"], inputs["report-context.json"]
    report = Report(artifacts, ctx, doc)
    text = report.render()
    out.write_text(text, encoding="utf-8")
    print(
        f"wrote {args.out}: "
        + ", ".join(f"{report.cnt[s]} {s}" for s in SEV)
        + f", {len(report.dismissed)} dismissed, {len(report.fixed)} fixed"
    )
    if args.check:
        problems = check(text, report)
        for p in problems:
            print("problem:", p)
        print("check:", "failed" if problems else "passed")
        sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
