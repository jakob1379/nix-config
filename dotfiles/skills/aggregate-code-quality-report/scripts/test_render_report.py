"""End-to-end check of render_report.py on an invented repository.

python3 <skill dir>/scripts/test_render_report.py
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("render_report.py")
_spec = importlib.util.spec_from_file_location("render_report", SCRIPT)
render_report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render_report)


def finding(fid, sev, area, status="new", tracker="none", analysis=None, gist=None):
    path = fid.split(":", 2)[1]
    f = {
        "id": fid,
        "status": status,
        "severity": sev,
        "title": f"{sev} problem in {path}",
        "path": path,
        "line": 1,
        "locations": [f"{path}:1"],
        "impact": "Impact text.",
        "trigger": "Trigger text.",
        "confidence": "high",
        "agreement": "One lane.",
        "action": "Do the thing.",
        "classification": "noise" if status == "dismissed" else "confirmed",
        "lanes": ["Lane A"],
        "area": area,
        "tracker": tracker,
        "analysis": analysis or [],
    }
    if gist:
        f["gist"] = gist
    return f


def write_fixture(root: Path):
    a = root / ".scanner-report-artifacts"
    a.mkdir(parents=True)
    (a / "lane-a.md").write_text(
        "# Lane A\n\n## Must fix\n\n1. **Import drops rows** (`app/importer.py:L10`)\n   - **Problem:** rows vanish.\n"
        "2. **Second item** (`x`)\n\n### 3. HIGH: Heading item\n\nBody of three.\n\n### 4. LOW: Next\n"
    )
    (a / "lane-b.md").write_text(
        "# Lane B\n\n## Candidate 1: Split the importer\n\nWhy.\n\n## Candidate 2: Other\n\n"
        "| # | Issue | Fix |\n|---|---|---|\n| A1 | Missing label | Add one |\n\n- **F1 (advisory).** Bullet item\n  continued.\n"
    )
    (a / "issues.json").write_text(
        json.dumps(
            [
                {
                    "iid": 12,
                    "state": "opened",
                    "title": "Importer loses rows",
                    "labels": ["bug"],
                    "web_url": "https://example.invalid/issues/12",
                    "created": "2026-01-01",
                    "updated": "2026-01-02",
                    "description": "Rows go missing.",
                }
            ]
        )
    )
    findings = [
        finding(
            "data-loss:app/importer.py:load",
            "High",
            "import",
            tracker="#12 (open)",
            gist="Rows vanish on import.",
            analysis=[
                {"lane": "Lane A", "file": "lane-a.md", "ref": "1"},
                {"lane": "Lane A", "file": "lane-a.md", "ref": "3"},
            ],
        ),
        finding(
            "reliability:app/store.py:save",
            "Medium",
            "store",
            status="open",
            analysis=[{"lane": "Lane B", "file": "lane-b.md", "ref": "A1"}],
        ),
        finding(
            "style:web/form.html:labels",
            "Low",
            "web",
            analysis=[{"lane": "Lane B", "file": "lane-b.md", "ref": "F1"}],
        ),
        finding(
            "architecture:app/importer.py:split",
            "Advisory",
            "import",
            analysis=[{"lane": "Lane B", "file": "lane-b.md", "ref": "Candidate 1"}],
        ),
        finding("security:app/api.py:SKY-1", "Low", "api", status="dismissed"),
        finding(
            "correctness:app/old.py:gone", "Medium", "unmapped-area", status="fixed"
        ),
    ]
    (a / "findings.json").write_text(
        json.dumps(
            {
                "repo": "example/bookshelf",
                "commit": "0" * 40,
                "generated": "2026-01-03T00:00:00Z",
                "baseline": "1" * 40,
                "dirty": False,
                "lanes_done": [],
                "findings": findings,
            }
        )
    )
    ctx = {
        "title": "Bookshelf code health",
        "repo": "example/bookshelf",
        "commit": "0" * 40,
        "generated": "2026-01-03T00:00:00Z",
        "headline": "One defect can lose imported rows.",
        "subline": "Checked against `HEAD`.",
        "incremental": True,
        "baseline_line": "Baseline delta against 1111111: 3 new, 1 still open, 1 fixed.",
        "run": [["Branch", "main"]],
        "areas": [
            {"key": k, "name": k.title(), "desc": "Area"}
            for k in ("import", "store", "api", "web")
        ],
        "deterministic_lanes": ["Lane C"],
        "lanes": [
            {"name": "Lane A", "status": "active", "tab": "lane-a"},
            {"name": "Lane B", "status": "active (fallback)", "tab": "lane-b"},
            {"name": "Lane D", "status": "not applicable: no UI"},
        ],
        "skills": [{"skill": "lane-a", "status": "used"}],
        "limitations": ["Nothing ran."],
        "tracker": {
            "name": "Example tracker",
            "export": "issues.json",
            "summary": "Read-only export.",
            "groups": [
                {
                    "title": "Look fixed",
                    "label": "issues look fixed",
                    "rows": [
                        {"issues": "#12", "evidence": "Gone.", "checked_by": "Lane A"}
                    ],
                }
            ],
        },
        "comparison": {
            "rows": [
                {
                    "tool": "Lane A",
                    "tab": "lane-a",
                    "purpose": "bugs",
                    "headline": "2 findings",
                    "blind_spots": "none",
                }
            ]
        },
        "tabs": [
            {
                "id": "lane-a",
                "label": "Lane A",
                "lanes": ["Lane A"],
                "artifacts": ["lane-a.md"],
                "commands": [{"step": "scan", "command": "lane-a scan .", "exit": 0}],
            },
            {
                "id": "lane-b",
                "label": "Lane B",
                "tables": [
                    {
                        "title": "Counts",
                        "columns": ["Rule", "Count"],
                        "rows": [["R1", "2"]],
                    }
                ],
            },
            {"id": "raw", "label": "Raw Sources", "notes": ["See artifacts."]},
        ],
    }
    (a / "report-context.json").write_text(json.dumps(ctx))
    return a


def render(a: Path, out: Path):
    """Run the renderer from the fixture's root, as an agent runs it from a repository root."""
    root = out.parent
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--artifacts",
            str(a.relative_to(root)),
            "--out",
            out.name,
            "--check",
        ],
        check=False,
        capture_output=True,
        text=True,
        cwd=root,
    )


def edit_findings(a: Path, change):
    doc = json.loads((a / "findings.json").read_text())
    change(doc["findings"])
    (a / "findings.json").write_text(json.dumps(doc))


class RenderReport(unittest.TestCase):
    def test_renders_and_passes_its_own_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            out = root / "report.html"
            run = render(a, out)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            html = out.read_text()
            self.assertIn("Rows vanish on import.", html)
            self.assertIn("Lane A: Import drops rows", html)
            self.assertIn("Lane A: 3. HIGH: Heading item", html)
            self.assertIn("Lane B, item A1", html)
            self.assertIn("Lane B: Candidate 1: Split the importer", html)
            self.assertIn('href="https://example.invalid/issues/12"', html)
            self.assertIn("Still open", html)
            self.assertIn("Fixed since the baseline (1)", html)
            self.assertIn(">Other<", html)

    def test_check_reports_a_missing_analysis_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            edit_findings(
                a,
                lambda fs: fs[0]["analysis"].append(
                    {"lane": "Lane A", "file": "lane-a.md", "ref": "99"}
                ),
            )
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 1)
            self.assertIn("analysis reference not found: lane-a.md 99", run.stdout)

    def test_whole_file_reference_to_an_empty_artifact_still_renders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            (a / "empty.md").write_text("")
            edit_findings(
                a,
                lambda fs: fs[1]["analysis"].append(
                    {"lane": "Lane C", "file": "empty.md", "ref": "*"}
                ),
            )
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("The artifact is empty.", (root / "r.html").read_text())

    def test_whole_file_reference_keeps_the_first_line_of_an_untitled_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            (a / "untitled.md").write_text("First line without a title.\n")
            edit_findings(
                a,
                lambda fs: fs[1]["analysis"].append(
                    {"lane": "Lane C", "file": "untitled.md", "ref": "*"}
                ),
            )
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("First line without a title.", (root / "r.html").read_text())

    def test_findings_without_report_fields_still_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)

            def strip(fs):
                for f in fs:
                    for key in ("area", "gist", "tracker", "analysis"):
                        f.pop(key, None)

            edit_findings(a, strip)
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_numbered_reference_does_not_match_a_subsection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            (a / "nested.md").write_text(
                "# N\n\n### 1.2 Subsection\n\nwrong\n\n| # | x |\n|---|---|\n"
                "| 1.2 | wrong row |\n\n- **1.2 wrong bullet**\n"
            )
            edit_findings(
                a,
                lambda fs: fs[1]["analysis"].append(
                    {"lane": "Lane C", "file": "nested.md", "ref": "1"}
                ),
            )
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 1)
            self.assertIn("analysis reference not found: nested.md 1", run.stdout)

    def test_check_reports_an_unknown_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            edit_findings(a, lambda fs: fs[1].update(status="wontfix"))
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 1)
            self.assertIn("statuses the report does not show: ['wontfix']", run.stdout)

    def test_merge_requests_render_as_chips_filter_and_tab(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            ctx = json.loads((a / "report-context.json").read_text())
            ctx["merge_requests"] = {
                "summary": "Read-only export.",
                "rows": [
                    {
                        "iid": 7,
                        "title": "Keep rows on import",
                        "url": "https://example.invalid/mr/7",
                        "verdict": "stale",
                        "last_commit": "2026-01-01",
                        "behind": 40,
                        "conflicts": ["app/importer.py"],
                    },
                    {
                        "iid": 8,
                        "title": "Faster store",
                        "verdict": "active",
                        "behind": 0,
                        "conflicts": [],
                    },
                ],
            }
            (a / "report-context.json").write_text(json.dumps(ctx))
            edit_findings(
                a,
                lambda fs: (
                    fs[0].update(
                        merge_requests=[
                            {
                                "mr": 7,
                                "coverage": "fixes",
                                "evidence": "Raises instead.",
                            }
                        ]
                    ),
                    fs[1].update(
                        merge_requests=[
                            {"mr": 8, "coverage": "worse", "evidence": "Drops a check."}
                        ]
                    ),
                ),
            )
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            html = (root / "r.html").read_text()
            self.assertIn("!7 fixes (stale)", html)
            self.assertIn("!8 makes worse", html)
            self.assertIn('data-mr="fix"', html)
            self.assertIn('data-mr="nofix worse"', html)
            self.assertIn('id="tab-mrs"', html)
            self.assertIn('href="https://example.invalid/mr/7"', html)
            self.assertIn("1 of 2</b><span>open MRs conflict with main", html)

    def test_grouped_tabs_render_as_a_dropdown_menu(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            ctx = json.loads((a / "report-context.json").read_text())
            for t in ctx["tabs"]:
                if t["id"] in ("lane-a", "lane-b"):
                    t["group"] = "Lanes"
            ctx["comparison_group"] = "Lanes"
            (a / "report-context.json").write_text(json.dumps(ctx))
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            html = (root / "r.html").read_text()
            self.assertIn(
                'id="grp-lanes" aria-expanded=false aria-controls="menu-lanes"', html
            )
            menu = html.split('id="menu-lanes">')[1].split("</ul>")[0]
            self.assertLess(menu.index('id="tab-tools"'), menu.index('id="tab-lane-a"'))
            self.assertIn('id="tab-lane-b"', menu)
            self.assertIn("3 open</span>", menu)
            self.assertNotIn('id="tab-raw"', menu)

    def test_tables_are_sortable_only_where_it_means_something(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write_fixture(Path(tmp))
            doc = json.loads((a / "findings.json").read_text())
            ctx = json.loads((a / "report-context.json").read_text())
            report = render_report.Report(a, ctx, doc)
            prose = "A long explanation that nobody would sort by, because it is a sentence."
            html = report.table(
                ["Rule", "Count", "Why"],
                [
                    ["SKY-1", "12", prose + " One."],
                    ["SKY-2", "3", prose + " Two."],
                    ["SKY-3", "40", prose + " Three."],
                ],
            )
            self.assertIn("<table class=sortable>", html)
            self.assertIn(
                'aria-sort=none data-type="text"><button type=button class=sortbtn>Rule',
                html,
            )
            self.assertIn(
                'aria-sort=none data-type="num"><button type=button class=sortbtn>Count',
                html,
            )
            self.assertIn("<th scope=col>Why</th>", html)
            self.assertIn('<td data-sort="40">40</td>', html)
            small = report.table(["Rule", "Count"], [["SKY-1", "1"], ["SKY-2", "2"]])
            self.assertNotIn("sortbtn", small)
            mixed = report.table(
                ["Size", "Date", "Issues"],
                [
                    ["1,200", "2024-11-02", "#12, #14"],
                    ["999", "2024-05-01", "#3"],
                    ["40", "2025-01-03", "#7"],
                ],
            )
            self.assertIn(
                'data-type="num"><button type=button class=sortbtn>Size', mixed
            )
            self.assertIn(
                'data-type="text"><button type=button class=sortbtn>Date', mixed
            )
            self.assertIn(
                'data-type="num"><button type=button class=sortbtn>Issues', mixed
            )
            self.assertIn('<td data-sort="12">', mixed)
            self.assertIn('<td data-sort="1200">1,200</td>', mixed)
            fullwidth = report.table(["N"], [["\uff11\uff12"], ["\uff13"], ["\uff17"]])
            self.assertIn('data-type="text"', fullwidth)
            even = report.table(["Note"], [["a"], ["b"], ["x" * 100], ["y" * 100]])
            self.assertIn("sortbtn", even)
            wide = report.table(
                ["Rule", "Count"], [["A", "1", "#12"], ["B", "2"], ["C", "3"]]
            )
            self.assertIn('<td data-sort="#12">', wide)


class CheckRejects(unittest.TestCase):
    """Each structural problem --check promises to catch, planted in a good report."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        a = write_fixture(Path(self.tmp.name))
        doc = json.loads((a / "findings.json").read_text())
        ctx = json.loads((a / "report-context.json").read_text())
        self.report = render_report.Report(a, ctx, doc)
        self.html = self.report.render()
        self.assertEqual(render_report.check(self.html, self.report), [])

    def tearDown(self):
        self.tmp.cleanup()

    def problems(self, old, new):
        self.assertIn(old, self.html)
        return " | ".join(
            render_report.check(self.html.replace(old, new, 1), self.report)
        )

    def test_duplicate_id(self):
        self.assertIn(
            "duplicate ids", self.problems("<main>", '<main><i id="tab-overview"></i>')
        )

    def test_link_to_a_missing_tab(self):
        self.assertIn(
            "links to missing tabs: ['nope']",
            self.problems("<main>", '<main><button data-goto-tab="nope"></button>'),
        )

    def test_count_that_disagrees_with_findings(self):
        self.assertIn(
            "High count shows 9",
            self.problems("<b>1</b><span>High</span>", "<b>9</b><span>High</span>"),
        )

    def test_external_resource(self):
        self.assertIn(
            "external resources",
            self.problems(
                "</body>", '<script src="https://example.invalid/a.js"></script></body>'
            ),
        )

    def test_motion_after_the_reduced_motion_block(self):
        self.assertIn(
            "CSS motion declared outside",
            self.problems("</style>", ".x{transition:opacity .2s}</style>"),
        )


class Safety(unittest.TestCase):
    def test_slugs_stay_distinct(self):
        self.assertNotEqual(
            render_report.slug("style:src/foo_bar.py:load"),
            render_report.slug("style:src/foo-bar.py:load"),
        )

    def test_paths_outside_the_working_directory_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_fixture(root)
            run = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--artifacts",
                    "../elsewhere",
                    "--out",
                    "r.html",
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=root,
            )
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("must stay inside the working directory", run.stderr)

    def test_analysis_reference_cannot_leave_the_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            (root / "secret.md").write_text("# S\n\nsecret text\n")
            edit_findings(
                a,
                lambda fs: fs[1]["analysis"].append(
                    {"lane": "X", "file": "../secret.md", "ref": "*"}
                ),
            )
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 1)
            self.assertNotIn("secret text", (root / "r.html").read_text())

    def test_only_http_links_reach_the_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            issues = json.loads((a / "issues.json").read_text())
            issues[0]["web_url"] = "javascript:alert(1)"
            (a / "issues.json").write_text(json.dumps(issues))
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertNotIn("javascript:alert", (root / "r.html").read_text())

    def test_missing_tracker_field_is_neither_tracked_nor_untracked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = write_fixture(root)
            edit_findings(a, lambda fs: fs[1].pop("tracker"))
            run = render(a, root / "r.html")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn('data-tracked="unknown"', (root / "r.html").read_text())


if __name__ == "__main__":
    unittest.main()
