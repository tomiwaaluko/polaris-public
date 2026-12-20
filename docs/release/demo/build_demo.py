"""Build the five-minute Polaris demo video from committed, public-safe artifacts.

Makes no API call and reads no held-out or reserve case text. It reads the
committed F4 reports, grades two committed decoys with the sealed grader,
regenerates the dev split in a temporary folder to check its committed hash,
renders one slide per beat with headless Chrome or Edge, and joins them with
ffmpeg. Narration uses the offline Windows speech synthesizer when present;
otherwise the video is silent with the same subtitles.

    python docs/release/demo/build_demo.py --out .polaris/f6/demo

Outputs go to --out (Git-ignored under .polaris/): polaris-demo.mp4, the
subtitle file, each slide's HTML and PNG, the narration text, a manifest with
hashes, and, with --script-out, the generated demo script.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from customers.wardgate.generator import generate_all_splits  # noqa: E402
from grader.calibration import verify_decoys  # noqa: E402
from grader.scorer import grade_case  # noqa: E402

G4_LABEL = "G4 waived: labels not human-validated (human audit failed, kappa 0.3375)"
MAX_SECONDS = 300.0
WIDTH, HEIGHT = 1920, 1080
DEV_EXAMPLE_ID = "wg-dev-0001"
GOOD_DECOY_ID = "decoy-01-reordered-lumbar_mri-0"
BAD_DECOY_ID = "decoy-25-ungrounded-lumbar_mri-0"


@dataclass
class Slide:
    key: str
    title: str
    body: str
    narration: str
    sources: list[str]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(rel: str) -> Any:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def git_head() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True)
    return out.stdout.strip()


def committed_blob_sha256(rel: str) -> str:
    """Hash the committed bytes; a Windows checkout may rewrite line endings."""
    out = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=ROOT, capture_output=True, check=True)
    return hashlib.sha256(out.stdout).hexdigest()


def git_dirty() -> bool:
    out = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True)
    return bool(out.stdout.strip())


def check_dev_fixture(expected_sha: str) -> dict[str, Any]:
    """Regenerate only the dev split and compare its file digests with the sealed manifest.

    The sealed splits are withheld from this distribution, so a regenerated manifest
    cannot equal the sealed manifest byte-for-byte. The meaningful check is the dev
    split itself: its regenerated files must match the digests recorded in the
    committed manifest, and the dev files shipped under data/dev must match them too.
    """
    with tempfile.TemporaryDirectory(prefix="polaris-demo-") as tmp:
        tmp_path = Path(tmp)
        manifest_path = tmp_path / "manifest.json"
        generate_all_splits(
            out_dir=tmp_path / "data",
            cases_per_template=4,
            write_manifest_path=manifest_path,
            materialize_splits=("dev",),
        )
        written = sorted(p.name for p in (tmp_path / "data").iterdir())
        if written != ["dev"]:
            raise SystemExit(f"Dev-only render wrote unexpected splits: {written}")
        expected_files = load_json("customers/wardgate/manifest.json")["splits"]["dev"]["files"]
        regenerated = {name: sha256_file(tmp_path / "data/dev" / name) for name in expected_files}
        shipped_dir = ROOT / "customers/wardgate/data/dev"
        shipped = {
            name: sha256_file(shipped_dir / name)
            for name in expected_files
            if (shipped_dir / name).is_file()
        }
        inputs = [json.loads(x) for x in (tmp_path / "data/dev/inputs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        facts = [json.loads(x) for x in (tmp_path / "data/dev/facts.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    example_input = next(row for row in inputs if row["case_id"] == DEV_EXAMPLE_ID)
    example_facts = next(row for row in facts if row["case_id"] == DEV_EXAMPLE_ID)
    return {
        "expected_files": expected_files,
        "regenerated_files": regenerated,
        "shipped_files": shipped,
        "summary_fixture_sha256": expected_sha,
        "matches": regenerated == expected_files == shipped,
        "dev_cases": len(inputs),
        "example_input": example_input,
        "example_facts": example_facts,
    }


def grade_decoy_pair() -> dict[str, Any]:
    decoys = {
        row["decoy_id"]: row
        for row in (json.loads(x) for x in (ROOT / "grader/decoys/decoys.jsonl").read_text(encoding="utf-8").splitlines() if x.strip())
    }
    graded = {}
    for decoy_id in (GOOD_DECOY_ID, BAD_DECOY_ID):
        decoy = decoys[decoy_id]
        grade = grade_case(
            input_case=decoy["input_case"],
            fact_record=decoy["fact_record"],
            envelope=decoy["envelope"],
            raw_json=decoy.get("raw_json"),
        )
        graded[decoy_id] = {"decoy": decoy, "grade": grade}
    if decoys[GOOD_DECOY_ID]["input_case"]["note"] != decoys[BAD_DECOY_ID]["input_case"]["note"]:
        raise SystemExit("The decoy pair no longer shares one note")
    return graded


def esc(text: Any) -> str:
    return html.escape(str(text))


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def table(headers: list[str], rows: list[list[str]], cls: str = "") -> str:
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def highlight_note(note: str, spans: dict[str, list[dict[str, Any]]]) -> str:
    marks = sorted(
        ((s["start"], s["end"], crit) for crit, items in spans.items() for s in items),
        key=lambda m: m[0],
    )
    out, pos = [], 0
    for start, end, crit in marks:
        if start < pos:
            continue
        out.append(esc(note[pos:start]))
        out.append(f'<mark title="{esc(crit)}">{esc(note[start:end])}</mark><sub>{esc(crit)}</sub>')
        pos = end
    out.append(esc(note[pos:]))
    return "".join(out)


def build_slides(summary: dict[str, Any], stage_b: dict[str, Any], review: dict[str, Any],
                 fixture: dict[str, Any], decoys: dict[str, Any], calibration: dict[str, Any],
                 f5: dict[str, Any] | None) -> list[Slide]:
    m = summary["measurements"]["arms"]
    p = summary["primary_comparison"]
    lo, hi = p["lift_interval_per_100"]
    lift, d_min = p["lift_per_100"], summary["minimum_lift_per_100"]
    u_fa = p["false_approval_upper"]
    cost, p95 = summary["standard_cost_per_1000"], summary["p95_seconds"]
    sec = summary["measurements"]["secondary_family"]["comparisons"]["sonnet vs regex"]
    k = summary["measurements"]["secondary_family"]["k"]
    sonnet_trunc = stage_b["raised_max_tokens_not_run"]["sonnet"]["truncation_rate"]
    sizing = stage_b["sizing"]
    split_counts = {
        name: (info["template_count"], info.get("case_count", "withheld"))
        for name, info in load_json("customers/wardgate/manifest.json")["splits"].items()
    }
    owner = review["owner_recommendation"]["points"]

    def arm_row(name: str, label: str) -> list[str]:
        arm = m[name]
        errs = ", ".join(f"{x:.2f}" for x in arm["weighted_error_per_100"])
        fails = ", ".join(pct(x) for x in arm["failed_output_rate"])
        return [esc(label), errs, fails]

    good = decoys[GOOD_DECOY_ID]
    bad = decoys[BAD_DECOY_ID]
    good_ev = {e["criterion"]: e["quote"] for e in good["decoy"]["envelope"]["response"]["evidence"]}
    bad_ev = {e["criterion"]: e["quote"] for e in bad["decoy"]["envelope"]["response"]["evidence"]}
    ev_rows = []
    for crit in ("encounter_cancelled", "urgent", "lumbar_pain_or_radiculopathy", "conservative_therapy_weeks", "neurological_red_flag"):
        g, b = good_ev.get(crit, ""), bad_ev.get(crit, "")
        cls = ' class="bad"' if g != b else ""
        ev_rows.append([f"<code>{esc(crit)}</code>", esc(g), f"<span{cls}>{esc(b)}</span>"])

    def grade_line(entry: dict[str, Any]) -> str:
        g = entry["grade"]
        return (f"passed <b>{g['passed']}</b> · category <b>{esc(g['error_category'])}</b> · "
                f"failure <b>{esc(g.get('failure_type'))}</b> · weighted error <b>{g['weighted_error']}</b>")

    ex_in, ex_facts = fixture["example_input"], fixture["example_facts"]
    fixture_status = "matches" if fixture["matches"] else "DOES NOT MATCH"

    if f5 is None:
        f5_slide = Slide(
            key="second-customer",
            title="11 · Second customer: same kit, new adapter",
            body=(
                '<p class="big">Synthetic invoice extraction.</p>'
                '<div class="pending">PENDING F5. This slide is filled from the second engagement\'s committed memo '
                'once F5 merges: its question, pre-registered outcome, headline measurement and the reuse check '
                '(changed lines outside its adapter and data folders).</div>'
                '<p>Both customers are synthetic and self-authored, so passing the reuse check shows reuse, '
                'not that the kit generalizes to real customers.</p>'
            ),
            narration=(
                "The kit's second job is reuse. A second synthetic customer, invoice extraction, runs through "
                "the same kit with only a new adapter. Its memo is still being finished, so this slide is a placeholder. "
                "Both customers are self-authored, so passing shows reuse, not generality."
            ),
            sources=["PENDING F5"],
        )
    else:
        f5_slide = Slide(
            key="second-customer",
            title="11 · " + esc(f5["title"]),
            body="".join(f"<p>{esc(line)}</p>" for line in f5["lines"]),
            narration=f5["narration"],
            sources=list(f5["sources"]),
        )

    return [
        Slide(
            key="title",
            title="Polaris",
            body=(
                '<p class="big">Evaluating Claude against a customer\'s current baseline, before recommending it.</p>'
                '<p>All data is synthetic. The customer is modeled from WardGate\'s design; no real client or patient is described.</p>'
                f'<p class="label">{esc(G4_LABEL)}</p>'
            ),
            narration=(
                "Polaris is a small kit for one job: deciding whether Claude actually beats what a customer runs today, "
                "before anyone recommends it. Everything in this demo is synthetic. The customer is modeled, not real, "
                "and no model is called while recording. Every number comes from committed files."
            ),
            sources=["README.md"],
        ),
        Slide(
            key="decision",
            title="1 · The customer's decision",
            body=(
                "<ul>"
                "<li><b>Modeled customer:</b> Suncoast Regional Health, a simulated 4-clinic network from WardGate's design</li>"
                "<li><b>Workload:</b> prior authorization for lumbar MRI, knee arthroplasty and CT angiography</li>"
                "<li><b>Constraint:</b> runs air-gapped; every adverse decision goes to a clinician</li>"
                "<li><b>Their question:</b> <i>\"We run air-gapped. What would a cloud model buy us?\"</i></li>"
                "<li><b>Not ours to decide:</b> whether clinical text may leave the air gap, or any autonomous deployment</li>"
                "</ul>"
            ),
            narration=(
                "Start with the decision. The modeled customer is an air-gapped hospital network doing prior "
                "authorizations for three imaging and orthopedic pathways. Their question: what would a cloud model buy us? "
                "Two things are out of scope from the start: whether clinical text may leave the air gap, and any "
                "autonomous deployment."
            ),
            sources=["docs/discovery.md"],
        ),
        Slide(
            key="freeze",
            title="2 · Freeze the bar before any scored run",
            body=(
                '<div class="cols"><div>'
                + table(
                    ["System decision", "Weight"],
                    [["Approve when it should not (false approval)", "10"],
                     ["Wrong clinician-review routing", "5"],
                     ["Failed output", "5"],
                     ["Needless escalation", "1"]],
                )
                + "</div><div>"
                "<p><b>Pilot only if all four hold:</b></p><ol>"
                "<li>Lift interval above 0 and estimate ≥ D (25% of the local model's dev cost)</li>"
                "<li>False-approval bound below 2 points</li>"
                "<li>≤ $50 per 1,000 cases</li>"
                "<li>p95 ≤ 60 s</li></ol>"
                f"<p class=\"note\">Known before any run: a 2-point margin needs {sizing['k_fa']} templates with zero false approvals.</p>"
                "</div></div>"
                "<p class=\"small\">Stage A <code>cc67a2d</code> · Amendment 1 <code>d973f3b</code> · Stage B <code>f135588</code>, approved by Tomiwa</p>"
            ),
            narration=(
                "Before any model saw a labeled case, the pre-registration fixed one comparison, the chosen Claude "
                "configuration against a local eight B model rebuilt from WardGate's design, and one metric: weighted "
                "errors per hundred cases, where a false approval costs ten because it skips the clinician. A pilot needs "
                "all four conditions: enough lift, a false approval bound under two points, cost, and latency. One limit "
                f"was written down first: showing that two point margin needs {sizing['k_fa']} templates. The budget allowed thirty."
            ),
            sources=["docs/preregistration.md", "docs/stage-b-addendum.md", "reports/stage_b/stage_b.json"],
        ),
        Slide(
            key="splits",
            title="3 · Dev to choose, held-out to confirm",
            body=(
                table(
                    ["Pool", "Templates", "Cases", "Use"],
                    [["Dev", str(split_counts["dev"][0]), str(split_counts["dev"][1]), "tuning, selection, sizing, latency"],
                     ["Held-out", str(split_counts["heldout"][0]), str(split_counts["heldout"][1]), f"scored once: {sizing['k_run']} templates drawn"],
                     ["Reserve", str(split_counts["reserve"][0]), str(split_counts["reserve"][1]), "sealed, unused"]],
                )
                + "<ul><li>Templates are disjoint across pools; intervals resample whole templates within each pathway</li>"
                "<li>No seed in the Claude API, so every configuration runs 3 times and each case averages its runs</li></ul>"
                f'<pre>$ python -m customers.wardgate.cli generate --dev-only ...\ndev inputs.jsonl sha256: {esc(fixture["regenerated_files"]["inputs.jsonl"][:16])}…  '
                f'{fixture_status} the sealed manifest</pre>'
            ),
            narration=(
                "Cases come from ninety synthetic note templates in three disjoint pools. Dev is for choosing. Held out "
                "is scored once. A reserve stays sealed. Held-out and reserve case text is withheld from this "
                "distribution. Cases from one template share wording, so intervals resample whole "
                "templates. And because the Claude API has no seed, every configuration runs three times. While building "
                "this video, the dev split was regenerated and its digests matched the sealed manifest."
            ),
            sources=["customers/wardgate/manifest.json", "customers/wardgate/generator.py", "reports/f4/summary.json"],
        ),
        Slide(
            key="dev-case",
            title="4 · One synthetic dev case",
            body=(
                f'<p class="small"><code>{esc(ex_in["case_id"])}</code> · {esc(ex_in["pathway"])} · template <code>{esc(ex_facts["generating_unit_id"])}</code> (dev)</p>'
                f'<div class="note-text">{highlight_note(ex_in["note"], ex_facts["criterion_spans"])}</div>'
                f'<pre>planted facts: {esc(json.dumps(ex_facts["facts"]))}</pre>'
                "<p class=\"small\">The runner sees only the note and pathway. Planted facts and spans stay with the grader.</p>"
            ),
            narration=(
                "Here is one dev case. The model sees only the note and the pathway. The generator's planted facts and the "
                "exact evidence spans stay on the grader's side, so the runner never sees the answer."
            ),
            sources=["customers/wardgate/generator.py", "customers/wardgate/templates.py"],
        ),
        Slide(
            key="grader",
            title="5 · Test the grader before the models",
            body=(
                "<p>Same note, same correct decision (AUTO_STAGE). One quote differs.</p>"
                + table(["Criterion", "Real evidence", "Invented evidence"], ev_rows, "tight")
                + f'<pre>real quote     → {grade_line(good)}\ninvented quote → {grade_line(bad)}</pre>'
                f'<pre>$ python -m grader.cli verify-decoys\nstatus {esc(calibration["status"])}: {calibration["passed"]} of {calibration["total"]} planted outputs graded as expected</pre>'
            ),
            narration=(
                "Before any scored run, the grader has to grade sixty planted outputs with no mistakes. This pair shows why. "
                "Same note, same correct decision. In the second, one evidence quote is invented. A grader that checks only "
                "the decision would pass both. This one fails the invented quote as ungrounded and scores it as a failed "
                f"output. Run live just now: {calibration['passed']} of {calibration['total']}."
            ),
            sources=["grader/decoys/decoys.jsonl", "grader/scorer.py", "grader/calibration.py"],
        ),
        Slide(
            key="label-gate",
            title="6 · Report the gate that failed",
            body=(
                "<ul>"
                f"<li>Human label audit: {stage_b['human_audit']['case_count']} dev cases, Cohen's kappa "
                f"<b>{stage_b['human_audit']['cohens_kappa']}</b> against a threshold of {stage_b['human_audit']['threshold']}. <b>Failed.</b></li>"
                "<li>The auditor reported no domain knowledge, and the audit was not fully blind.</li>"
                "<li>Amendment 1 (<code>d973f3b</code>): gate G4 <b>waived, not passed</b>. Every result carries the label:</li>"
                "</ul>"
                f'<p class="label">{esc(G4_LABEL)}</p>'
            ),
            narration=(
                "One gate failed. A person hand labeled thirty dev cases, and agreement with the generated labels came in at "
                "a kappa of zero point three three, against a bar of zero point eight. Instead of quietly moving on, the "
                "pre-registration was amended: the gate is waived, not passed, and every result carries that label. Nothing "
                "here is human validated."
            ),
            sources=["docs/preregistration.md#amendment-1-gate-g4-waived-not-passed", "reports/stage_b/stage_b.json"],
        ),
        Slide(
            key="run",
            title="7 · The confirmatory run",
            body=(
                "<ul>"
                f"<li>Candidate picked on dev: <b>Sonnet 5.5</b>, adaptive thinking, low effort, 1,024-token cap</li>"
                f"<li>Dev warning: Sonnet truncated <b>{pct(sonnet_trunc)}</b> of dev outputs at that cap (trigger: 1%). "
                "Raising it did not fit the dev budget, so the cap stayed: a listed deviation.</li>"
                f"<li>Held-out: {sizing['k_run']} templates, {p['case_count']} cases, 3 repeats per model arm; "
                "arms Sonnet, Haiku 5.5, local 8B (reconstruction), regex rules. Opus dropped: budget.</li>"
                "<li>Confirmatory spend $2.02 against a $2.03 projection; project total $6.71 under a $10 hard cap</li>"
                "</ul>"
                "<p class=\"small\">No API call is made in this video. Results are read from the committed summary.</p>"
            ),
            narration=(
                "Dev picked Sonnet as the candidate, with a one thousand twenty four token cap. Dev also flagged a problem: "
                f"Sonnet truncated {round(sonnet_trunc * 100)} percent of its outputs at that cap. Raising it did not fit the "
                "dev budget, so it stayed, and that is listed as a deviation. The held out pass ran thirty templates, a hundred "
                "twenty cases, three repeats each, for about two dollars."
            ),
            sources=["reports/stage_b/stage_b.json", "docs/stage-b-addendum.md", "Polaris build log (spend ledger entries, 2026-12-19)"],
        ),
        Slide(
            key="result",
            title="8 · The decision rule, applied as written",
            body=(
                table(
                    ["Condition", "Result", "Rule", "Met"],
                    [["Lift (local − Sonnet) per 100", f"{lift:.2f} [{lo:.2f}, {hi:.2f}]", f"interval > 0 and ≥ D = {d_min:.2f}", "<b class=\"no\">No</b>"],
                     ["False-approval bound", f"{u_fa * 100:.2f} points (0 of {p['template_count']} templates)", "< 2 points", "<b class=\"no\">No</b>"],
                     ["Cost, standard prices", f"${cost:.2f} per 1,000", "≤ $50", "<b class=\"yes\">Yes</b>"],
                     ["p95 latency (dev sync sample)", f"{p95:.2f} s", "≤ 60 s", "<b class=\"yes\">Yes</b>"]],
                )
                + '<p class="outcome">LIFT BELOW MINIMUM</p>'
                "<p><i>\"Do not adopt. The cloud option did better on this data, but by less than the minimum worth paying for.\"</i></p>"
            ),
            narration=(
                f"The memo applies the rule mechanically. Sonnet beat the local model by {lift:.1f} weighted errors per hundred, "
                f"interval {lo:.1f} to {hi:.1f}, but the minimum worth paying for was {d_min:.1f}. The false approval bound "
                f"reached only {u_fa * 100:.1f} points, as predicted. Cost and latency passed. Outcome: lift below minimum. "
                "Do not adopt."
            ),
            sources=["reports/f4/summary.json", "reports/f4/memo.md"],
        ),
        Slide(
            key="arms",
            title="9 · Every arm, including the ones that lose",
            body=(
                table(
                    ["Arm", "Weighted errors per 100 (per repeat)", "Failed-output rate"],
                    [arm_row("sonnet", "Sonnet 5.5 (candidate)"), arm_row("haiku", "Haiku 5.5"),
                     arm_row("local", "Local 8B (reconstruction)"), arm_row("regex", "Regex rules (1 run)")],
                )
                + f"<p>Secondary (Bonferroni, k = {k}): regex beat Sonnet by <b>{sec['lift_per_100']:.2f}</b> per 100, "
                f"adjusted interval {sec['lift_interval_per_100'][0]:.2f} to {sec['lift_interval_per_100'][1]:.2f}. Secondary results cannot change the recommendation.</p>"
                "<p class=\"note\">Most model outputs failed, and a failed output cannot approve anything, so zero false approvals says little about safety here.</p>"
            ),
            narration=(
                "Here is every arm. The plain regex rules made far fewer weighted errors than any model, and that holds in "
                "the corrected secondary comparison. Most model outputs never produced a valid decision, so zero false "
                "approvals tells you very little about safety here."
            ),
            sources=["reports/f4/summary.json"],
        ),
        Slide(
            key="recommendation",
            title="10 · Tomiwa's recommendation, and what is not a result",
            body=(
                "<p class=\"small\">In Tomiwa's own words (confirmed 2026-12-19); beside the frozen outcome, not replacing it:</p>"
                + "".join(f"<blockquote>{esc(point)}</blockquote>" for point in owner)
                + '<div class="pending">The memo also lists exploratory checks by an <b>AI reviewer (Claude)</b>: noticed after '
                "the results, not frozen scores, <b>not a human review</b>. A human hand review of the failures has not been done. "
                "Here they are questions for the next pre-registered study, not findings.</div>"
            ),
            narration=(
                "Tomiwa's own recommendation sits beside the frozen outcome. Do not adopt, and do not use any of these arms on "
                "real requests. A new pre-registered run would need a token cap that lets models finish, labels checked by "
                "someone qualified, and less templated notes. The memo also has exploratory checks, but an AI reviewer did "
                "them, not a person, so they are questions for the next study, not results."
            ),
            sources=["reports/f4/review.json", "reports/f4/memo.md"],
        ),
        f5_slide,
        Slide(
            key="boundary",
            title="12 · When the result applies",
            body=(
                '<div class="cols"><div><p><b>Can support</b></p><ul>'
                "<li>Which extractor made fewer weighted errors on these synthetic cases, at a measured cost and speed</li>"
                "<li>At best, a supervised pilot on the customer's own de-identified cases</li></ul></div>"
                "<div><p><b>Cannot support</b></p><ul>"
                "<li>Autonomous approval or denial</li><li>Sending clinical text outside the air gap</li>"
                "<li>Parity with WardGate's worker or any production system</li><li>Any claim about real cases</li></ul></div></div>"
                "<p><b>A real decision needs:</b> the customer's compliance answer on cloud vendors, their own de-identified cases "
                "under a new pre-registration, qualified label review, and at least 183 held-out templates for the false-approval margin.</p>"
                "<p class=\"small\">Memos: reports/f4/memo.md (WardGate) · customers/invoice/memo.md (invoice)</p>"
            ),
            narration=(
                "So what does this establish? On synthetic cases, against a reconstructed baseline, with labels that failed "
                "a human audit, the cloud option is not worth a pilot. It can tell a customer what to investigate next. It "
                "cannot tell them to deploy. Both memos are linked in the repository."
            ),
            sources=["docs/preregistration.md", "reports/f4/memo.md"],
        ),
    ]


CSS = """
* { box-sizing: border-box; }
body { margin: 0; width: %(w)dpx; height: %(h)dpx; background: #0f1724; color: #e6edf6;
  font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; overflow: hidden; }
.frame { padding: 72px 110px 60px; height: 100%%; display: flex; flex-direction: column; }
.kicker { color: #7fb3ff; font-size: 26px; letter-spacing: 3px; text-transform: uppercase; margin-bottom: 8px; }
h1 { font-size: 60px; margin: 0 0 32px; font-weight: 650; }
p, li { font-size: 31px; line-height: 1.38; }
li { margin-bottom: 10px; }
.big { font-size: 44px; line-height: 1.3; }
.small { font-size: 24px; color: #9fb0c6; }
.note { color: #ffd27f; }
.label { display: inline-block; font-size: 28px; background: #3a2a0c; color: #ffd27f; border: 2px solid #b8862b;
  padding: 14px 22px; border-radius: 10px; }
.pending { font-size: 27px; line-height: 1.4; background: #1c2a40; border-left: 8px solid #7fb3ff; padding: 18px 26px; margin: 18px 0; }
table { border-collapse: collapse; margin: 10px 0 18px; font-size: 27px; }
th, td { border-bottom: 1px solid #2c3b52; padding: 10px 18px; text-align: left; vertical-align: top; }
th { color: #9fb0c6; font-weight: 600; }
table.tight td, table.tight th { font-size: 23px; padding: 7px 14px; }
pre, code { font-family: "Cascadia Mono", Consolas, monospace; }
pre { font-size: 23px; background: #0a101a; border: 1px solid #2c3b52; padding: 16px 20px; border-radius: 8px; white-space: pre-wrap; }
code { font-size: 0.9em; color: #b9d4ff; }
.note-text { font-size: 30px; line-height: 1.9; background: #f6f1e4; color: #1d1d1d; padding: 26px 32px; border-radius: 10px; }
mark { background: #ffe08a; padding: 2px 4px; border-radius: 4px; }
sub { font-size: 15px; color: #6b5b2b; margin-left: 3px; }
.bad { color: #ff8a8a; font-weight: 600; }
.no { color: #ff8a8a; } .yes { color: #8fe3a6; }
.outcome { font-size: 48px; font-weight: 700; color: #ff8a8a; margin: 8px 0; }
blockquote { font-size: 25px; line-height: 1.4; margin: 10px 0; padding: 8px 20px; border-left: 6px solid #8fe3a6; color: #d9f3e1; }
.cols { display: flex; gap: 60px; } .cols > div { flex: 1; }
.footer { margin-top: auto; font-size: 20px; color: #6f8198; display: flex; justify-content: space-between; }
"""


def slide_html(slide: Slide, index: int, total: int) -> str:
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><style>"
        + CSS % {"w": WIDTH, "h": HEIGHT}
        + "</style></head><body><div class=\"frame\">"
        + f'<div class="kicker">Polaris · synthetic data</div><h1>{slide.title}</h1>'
        + slide.body
        + f'<div class="footer"><span>{esc(G4_LABEL)}</span><span>{index} / {total}</span></div>'
        + "</div></body></html>"
    )


def find_browser() -> str:
    candidates = [
        os.environ.get("POLARIS_CHROME", ""),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chromium") or "",
        shutil.which("google-chrome") or "",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise SystemExit("No Chrome or Edge found; set POLARIS_CHROME")


def screenshot(browser: str, html_path: Path, png_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="polaris-chrome-") as profile:
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
             f"--user-data-dir={profile}", "--force-device-scale-factor=1",
             f"--window-size={WIDTH},{HEIGHT}", f"--screenshot={png_path}", html_path.as_uri()],
            check=True, capture_output=True, timeout=120,
        )
    if not png_path.exists():
        raise SystemExit(f"Screenshot failed for {html_path}")


def synthesize(text: str, wav_path: Path, rate: int) -> bool:
    """Offline Windows speech synthesis; returns False when unavailable."""
    if os.name != "nt":
        return False
    text_path = wav_path.with_suffix(".txt")
    text_path.write_text(text, encoding="utf-8")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Name -like '*Zira*' } | Select-Object -First 1; "
        "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
        f"$s.Rate = {rate}; "
        f"$s.SetOutputToWaveFile('{wav_path}'); "
        f"$s.Speak([IO.File]::ReadAllText('{text_path}')); $s.Dispose()"
    )
    result = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True)
    return result.returncode == 0 and wav_path.exists()


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def caption_chunks(text: str, limit: int = 84) -> list[str]:
    words, chunks, line = text.split(), [], ""
    for word in words:
        if line and len(line) + 1 + len(word) > limit:
            chunks.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        chunks.append(line)
    return chunks


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / ".polaris/f6/demo")
    parser.add_argument("--script-out", type=Path, default=None, help="Write the generated demo script here")
    parser.add_argument("--f5-slide", type=Path, default=None,
                        help="JSON with title, lines, narration and sources for the second-customer slide")
    parser.add_argument("--no-narration", action="store_true")
    parser.add_argument("--rate", type=int, default=0, help="Speech rate, -10 to 10")
    parser.add_argument("--pad", type=float, default=1.2, help="Seconds of silence after each slide's narration")
    args = parser.parse_args()

    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg is required")
    out: Path = args.out.resolve()
    (out / "slides").mkdir(parents=True, exist_ok=True)

    summary = load_json("reports/f4/summary.json")
    stage_b = load_json("reports/stage_b/stage_b.json")
    review = load_json("reports/f4/review.json")
    if summary["label_status"] != G4_LABEL or stage_b["label_status"] != G4_LABEL:
        raise SystemExit("The committed G4 label differs from the exact waiver label")
    calibration = verify_decoys(ROOT / "grader/decoys/decoys.jsonl")
    if calibration["status"] != "PASS":
        raise SystemExit(f"Grader calibration failed: {calibration}")
    fixture = check_dev_fixture(summary["fixture_sha256"])
    if not fixture["matches"]:
        raise SystemExit(f"Dev fixture hash mismatch: {fixture}")
    decoys = grade_decoy_pair()
    f5 = json.loads(args.f5_slide.read_text(encoding="utf-8")) if args.f5_slide else None

    slides = build_slides(summary, stage_b, review, fixture, decoys, calibration, f5)
    browser = find_browser()
    narrate = not args.no_narration
    segments, srt_rows, beats = [], [], []
    clock = 0.0
    for i, slide in enumerate(slides, start=1):
        stem = f"{i:02d}-{slide.key}"
        html_path = out / "slides" / f"{stem}.html"
        png_path = out / "slides" / f"{stem}.png"
        wav_path = out / "slides" / f"{stem}.wav"
        html_path.write_text(slide_html(slide, i, len(slides)), encoding="utf-8")
        screenshot(browser, html_path, png_path)
        spoken = narrate and synthesize(slide.narration, wav_path, args.rate)
        narration_s = wav_seconds(wav_path) if spoken else len(slide.narration.split()) / 2.6
        duration = round(narration_s + args.pad, 2)
        seg = out / "slides" / f"{stem}.mp4"
        audio = ["-i", str(wav_path)] if spoken else ["-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono"]
        ffmpeg("-loop", "1", "-framerate", "30", "-i", str(png_path), *audio,
               "-af", "apad", "-t", f"{duration}", "-c:v", "libx264", "-tune", "stillimage",
               "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "1", str(seg))
        segments.append(seg)
        chunks = caption_chunks(slide.narration)
        total_chars = sum(len(c) for c in chunks)
        t = clock
        for chunk in chunks:
            span = narration_s * len(chunk) / total_chars
            srt_rows.append((t, t + span, chunk))
            t += span
        beats.append({"index": i, "key": slide.key, "title": slide.title, "start_s": round(clock, 2),
                      "duration_s": duration, "narration": slide.narration, "sources": slide.sources,
                      "png": png_path.name, "png_sha256": sha256_file(png_path)})
        clock += duration

    if clock > MAX_SECONDS:
        raise SystemExit(f"Demo runs {clock:.1f} s, over {MAX_SECONDS:.0f} s; raise --rate or trim narration")

    concat = out / "segments.txt"
    concat.write_text("".join(f"file '{s.as_posix()}'\n" for s in segments), encoding="utf-8")
    joined = out / "joined.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(joined))
    srt = out / "polaris-demo.srt"
    srt.write_text("".join(f"{n}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n\n" for n, (a, b, text) in enumerate(srt_rows, 1)),
                   encoding="utf-8")
    video = out / "polaris-demo.mp4"
    ffmpeg("-i", str(joined), "-i", str(srt), "-map", "0", "-map", "1", "-c", "copy", "-c:s", "mov_text",
           "-metadata:s:s:0", "language=eng", str(video))
    joined.unlink()
    concat.unlink()

    manifest = {
        "video": video.name,
        "video_sha256": sha256_file(video),
        "subtitles": srt.name,
        "subtitles_sha256": sha256_file(srt),
        "duration_s": round(clock, 2),
        "narration": "Windows System.Speech (offline)" if narrate else "none (silent, subtitled)",
        "api_calls": 0,
        "harness_commit": git_head(),
        "working_tree_dirty": git_dirty(),
        "g4_label": G4_LABEL,
        "dev_fixture_check": {k: v for k, v in fixture.items() if not k.startswith("example")},
        "decoy_calibration": {k: calibration[k] for k in ("status", "passed", "total")},
        "f5_slide": "filled" if f5 else "PENDING F5 placeholder",
        "inputs_sha256": {rel: committed_blob_sha256(rel) for rel in (
            "reports/f4/summary.json", "reports/stage_b/stage_b.json", "reports/f4/review.json",
            "grader/decoys/decoys.jsonl", "customers/wardgate/manifest.json")},
        "beats": beats,
    }
    (out / "demo_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out / "narration.md").write_text("".join(f"## {b['index']}. {b['title']}\n\n{b['narration']}\n\n" for b in beats),
                                      encoding="utf-8")
    if args.script_out:
        args.script_out.write_text(render_script(beats, manifest), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("video", "video_sha256", "duration_s", "narration", "f5_slide")}, indent=2))
    return 0


def render_script(beats: list[dict[str, Any]], manifest: dict[str, Any]) -> str:
    def mmss(t: float) -> str:
        return f"{int(t // 60)}:{int(t % 60):02d}"

    lines = [
        "# Polaris demo script (five minutes)",
        "",
        "> Generated by `docs/release/demo/build_demo.py` from committed artifacts. Edit the builder, not this file, so the",
        "> script, slides and video stay in step. Timings come from the last build's narration.",
        ">",
        f"> **{G4_LABEL}**",
        ">",
        "> All data is synthetic, and no model is called during the demo. Show dev or decoy cases only: never held-out or",
        "> reserve case text, held-out case IDs or raw model outputs. Keep the AI review and the (not done) human review apart.",
        "",
        f"**Last build:** {mmss(manifest['duration_s'])} total, narration: {manifest['narration']}, "
        f"second-customer slide: {manifest['f5_slide']}.",
        "",
        "**To record a human voice-over instead:** play the slides (`.polaris/f6/demo/slides/*.png`) and read each beat's "
        "narration. To rebuild after F5: write the second-customer slide JSON (`title`, `lines`, `narration`, `sources`) "
        "from F5's committed memo and run "
        "`python docs/release/demo/build_demo.py --f5-slide <file> --script-out docs/release/demo-script.md`.",
        "",
    ]
    for b in beats:
        end = b["start_s"] + b["duration_s"]
        lines += [
            f"## {mmss(b['start_s'])}–{mmss(end)} · {b['title']}",
            "",
            f"**Narration:** {b['narration']}",
            "",
            f"**Sources:** {', '.join(f'`{s}`' for s in b['sources'])}",
            "",
        ]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
