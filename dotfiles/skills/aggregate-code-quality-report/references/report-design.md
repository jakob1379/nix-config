# Report design

`scripts/render_report.py` renders `scanner-aggregate-report.html` from two
inputs in `.scanner-report-artifacts/`: `findings.json` (workflow section 6) and
`report-context.json` (below). Do not hand-write the report HTML. Change the
design in the script, so every run looks the same.

```bash
python3 <skill dir>/scripts/render_report.py --check
python3 <skill dir>/scripts/test_render_report.py
```

Run both from the repository root: the renderer refuses an `--artifacts` or
`--out` path outside the working directory, reads lane artifacts and the tracker
export only from inside `--artifacts`, and links only `http` and `https` URLs.

`--check` exits 1 when the rendered report fails a structural check: a duplicate
id, a menu item without its panel, an external resource, a link to a finding or
tab that does not exist, counts that differ from `findings.json`, a finding
status the report does not show, CSS motion outside the reduced-motion block, or
an analysis reference it cannot find. It does not run the page: the script's own
reduced-motion check and the layout still need a browser to verify.

## What the reader sees

The report is read at a glance first and in depth second.

- **Overview.** One headline sentence with the consequence of the worst
  findings, the four severity counts, a map of where the findings sit, up to
  five findings to fix first (High, or Medium when there is no High, or Low when
  there is neither), issue-tracker health, and scanner coverage. Run details and
  the baseline sentence follow; limitations, lane versions and skill coverage
  sit below them, collapsed.
- **Area map.** The repository's areas in flow order: pipeline stages for a
  pipeline, layers or subsystems otherwise. Each area shows one dot per open
  High, Medium or Low finding, coloured by severity, and a count of its Advisory
  findings. Fixed findings and dismissed leads are not on the map. An area with
  a High finding gets a red marker, a red name, a tinted column and a "N High"
  badge.
- **Priority Matrix.** One findings list with the same map as a filter, plus
  filters for severity, issue-tracker status, and text search. Each finding is
  one collapsed line: severity, title, gist, area, first location, and issue.
  Expanding it shows what goes wrong, when it happens, the next action, the
  evidence, every location, the reporting lanes, and each lane's own write-up.
  Fixed findings and dismissed leads follow in their own lists.
- **Merge Requests** (when the context lists them). Each open MR with its
  activity, distance from main and conflicts, and the findings it fixes, partly
  fixes, or makes worse. Finding rows carry the same as chips, and the findings
  list filters on them.
- **Issues** (when a tracker export exists). The groups of issues the run found
  worth acting on, each issue expandable to its title, state, labels and
  description, with links to the findings that cite it.
- **Menu bar.** Overview and Priority Matrix stand alone. Every other section
  sits in a category dropdown: Tracking holds Issues and Merge Requests, and
  each context tab's `group` names its category, such as Scanners, Structure,
  Reviews or Interface. A tab with no `group` stands alone. Tool Comparison
  opens the category named by `comparison_group` (default: the first group).
  Each menu item shows the tool's run status and how many open findings it
  reported; the category button shows which tool is open. With a mouse or pen a
  menu opens on hover after a short delay, stays open while the pointer crosses
  into it, and a click pins it; touch and keyboard open it on press.

Tables sort where sorting means something: a table with three or more rows gets
a sort button on each column whose values differ and whose median value is at
most 60 characters, so prose columns stay put. Numbers, including `1,200`, and
references such as `#12` or `!7` sort numerically; a cell can carry its own sort
key, so an MR's state sorts by verdict and then distance from main, and a
findings column sorts by count. Rows with equal keys keep the order the reader
last saw, so sorting one column after another refines the first sort.

Everything a reader can point at leads somewhere: a count or an area filters the
list; a tracker tile opens its issue group; a lane chip, a tool name, or a
"Reported by" lane opens that lane's tab; a related-finding link opens, expands
and highlights the finding. Every finding has a deep link (`#f-<id slug>`).

## Motion

Motion marks state changes, plus one draw-in on first load: the tab underline
slides, panels fade in, disclosures animate their height, filtered rows glide to
their new place, a selected area draws a rail along the flow up to that area,
and an opened finding flashes once. On first load the area map draws in left to
right, once. All of it, including the small lift on hover and selection, lives
inside `@media (prefers-reduced-motion: no-preference)` or behind the script's
reduced-motion check, so readers who ask for less motion get none. The opened
finding's highlight still appears for them, without the fade: it is a location
cue, not motion.

## Writing the inputs

Each finding in `findings.json` may carry these optional fields for the report:

- `area`: the key of one entry in the context's `areas`. Findings with no known
  area go to an automatic "Other" area.
- `gist`: one sentence with the consequence a reader would notice, shown under
  the title. Write one for every High finding.
- `tracker`: the issue match from workflow section 6, as `#<n> (<state>)`, or
  `none` followed by `; related #<n>` when only related issues exist. Omit it
  when no tracker was read: the report then shows the finding as neither tracked
  nor untracked. The Issues view and the tracker filters appear only when the
  context's `tracker.export` file exists.
- `analysis`: the lane write-ups behind the finding, as
  `[{"lane": "<lane name>", "file": "<artifact path>", "ref": "<item>"}]`. The
  `ref` picks one item from the artifact: a heading that starts with it (`"3"`
  for `### 3. ...`, `"Candidate 2"` for `## Candidate 2: ...`), a numbered bold
  item (`"3"` for `3. **...**`), a table row (`"A3"` for `| A3 | ...`), a bold
  bullet (`"F1"` for `- **F1 ...**`), or `"*"` for the whole file without its
  `# ` title. A reference never matches a longer one: `"1"` does not pick `1.2`.
  Ask each lane to number its items so the references hold.
- `merge_requests`: open merge or pull requests whose diff changes the finding,
  as
  `[{"mr": <n>, "coverage": "fixes | partial | worse", "evidence": "<hunk or file:line in the MR>", "remaining": "<what stays open>"}]`.
  An MR that only touches the file is not listed.

`report-context.json` holds everything that is not a finding. Strings accept
`` `code` `` and `**bold**`. In tracker fields, table cells and the issue
groups, `#<n>` becomes a link when the tracker export holds that issue.

```json
{
  "title": "<repository> code health",
  "repo": "<owner/name>",
  "commit": "<SHA>",
  "generated": "<UTC timestamp>",
  "headline": "<one sentence: the consequence of the worst findings>",
  "subline": "<one or two sentences of context>",
  "baseline_line": "<the exact baseline sentence from workflow section 7>",
  "incremental": false,
  "run": [
    ["Branch", "main"],
    ["Commit", "<short SHA>"]
  ],
  "areas_title": "Where the findings sit",
  "areas": [{ "key": "<key>", "name": "<name>", "desc": "<what it does>" }],
  "deterministic_lanes": ["<scanner lane names>"],
  "lanes": [
    {
      "name": "<lane>",
      "status": "active | active (fallback) | failed: <why> | not applicable: <why>",
      "version": "<version>",
      "tab": "<tab id>"
    }
  ],
  "skills": [
    { "skill": "<roster skill>", "status": "<status>", "note": "<note>" }
  ],
  "limitations": ["<one limitation or failure per entry>"],
  "tracker": {
    "name": "<GitHub | GitLab | ...>",
    "export": "<normalized export file, or null>",
    "summary": "<how it was exported, and that nothing was posted>",
    "groups": [
      {
        "title": "<group heading>",
        "label": "<short tile label>",
        "warn": true,
        "rows": [
          { "issues": "#12, #14", "evidence": "<why>", "checked_by": "<lane>" }
        ]
      }
    ]
  },
  "merge_requests": {
    "summary": "<how they were exported and checked>",
    "rows": [
      {
        "iid": 7,
        "title": "<title>",
        "url": "<link>",
        "draft": false,
        "last_commit": "<date>",
        "behind": 40,
        "conflicts": ["<files that conflict with main>"],
        "verdict": "active | stale | superseded",
        "note": "<state in one or two sentences>"
      }
    ],
    "notes": ["<observation across MRs>"]
  },
  "comparison": {
    "rows": [
      {
        "tool": "<lane>",
        "tab": "<tab id>",
        "purpose": "<purpose>",
        "headline": "<key metric>",
        "blind_spots": "<what it missed or misread here>"
      }
    ],
    "notes": ["<corroboration or contradiction>"],
    "gaps": ["<coverage gap for an unprofiled or under-threshold stack>"]
  },
  "comparison_group": "<category that opens with Tool Comparison>",
  "tabs": [
    {
      "id": "<tab id>",
      "label": "<tab label>",
      "group": "<menu category, such as Scanners; omit to stand alone>",
      "intro": "<one line>",
      "kv": [["Version", "<version>"]],
      "commands": [
        { "step": "<step>", "command": "<exact command>", "exit": 0 }
      ],
      "lanes": ["<lane names whose findings this tab lists>"],
      "tables": [
        { "title": "<title>", "columns": ["<col>"], "rows": [["<cell>"]] }
      ],
      "notes": ["<note>"],
      "artifacts": ["<artifact path to embed, collapsed>"]
    }
  ]
}
```

Choose 4 to 10 `areas`, named in the reader's terms, in the order data or
requests flow through the repository. Set `tracker` to `null` when no tracker
was read. The normalized tracker export is a JSON list of
`{"iid", "state", "title", "labels", "web_url", "created", "updated", "description"}`.
List `tabs` in the order of workflow section 7, ending with Raw Sources.
