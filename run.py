"""Daily run: collect, remove repeats, score, write one ranked workbook per person.
Usage: run.py [--from-file collected.json] [--only NAME] [--ai-limit N]"""
import argparse, json, os, re, time, urllib.request
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
import collect, score

HERE = Path(__file__).resolve().parent
CONFIG, TODAY = score.CONFIG, score.TODAY
COLS = [("Score", 8), ("Job Title", 42), ("Company", 24), ("Location", 22), ("Role Type", 15), ("Experience", 13), ("Work Mode", 11),
        ("Why It Fits", 48), ("Watch Out For", 44), ("Skills You Have", 34), ("Skills Not In Profile", 30), ("Evidence", 10),
        ("Posted", 11), ("First Seen", 11), ("Open", 8), ("Source", 24), ("Status", 14), ("Notes", 30)]
STATUSES = ["Not Applied", "Applied", "Interview", "Offer", "Rejected", "Not Interested"]
TRACKER = ["Company", "Job Title", "Application Date", "Application Status", "Recruiter", "Follow-up Date", "Interview Date", "Notes", "Job URL"]


def key(job):
    def squash(s):
        return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    company = re.sub(r"\b(private|pvt|limited|ltd|llp|inc|india|technologies|technology)\b", "", squash(job["company"])).strip()
    return f"{' '.join(company.split())}|{squash(job['title'])}" if company else job["url"]


def merge(jobs):
    out = {}
    for j in jobs:
        k = key(j)
        if k not in out:
            out[k] = dict(j, places=[j["location"]])
            continue
        o = out[k]
        if j["location"] and j["location"] not in o["places"]:
            o["places"].append(j["location"])
        if len(j["description"]) > len(o["description"]) and j["full"] >= o["full"]:
            o.update({f: j[f] for f in ("description", "url", "source", "full")})
        o["posted"] = max(o["posted"], j["posted"])
    return out


def safe(v):
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v if v is not None else ""))
    return "'" + v if v and v[0] in "=+-@" else v


def header(ws, names, widths):
    ws.append(names)
    for i, w in enumerate(widths, 1):
        cell = ws.cell(1, i)
        cell.fill, cell.font = PatternFill("solid", fgColor="1F4E78"), Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C2" if names[0] == "Score" else "A2"
    ws.row_dimensions[1].height = 26


def job_sheet(wb, title, rows):
    ws = wb.create_sheet(title)
    header(ws, [c for c, _ in COLS], [w for _, w in COLS])
    for r in rows:
        need = r["need"]
        years = "Not stated" if not need else f"{need[0]:g}-{need[1]:g} years" if need[1] else f"{need[0]:g}+ years"
        ws.append([r["score"]] + [safe(x) for x in (
            r["title"], r["company"] or "Not named", ", ".join(r["places"][:4]), r["role"], years, r["work_mode"], r["reason"], r["concern"],
            ", ".join(r["matching"]), ", ".join(r["missing"]), r["evidence"], r["posted"], r["first_seen"], "Open", r["source"], r["status"], r["notes"])])
        n = ws.max_row
        if r["url"].startswith("http"):
            ws.cell(n, 15).hyperlink = r["url"]
            ws.cell(n, 15).font = Font(color="0563C1", underline="single")
        color = "C6EFCE" if r["score"] >= 80 else "E2F0D9" if r["score"] >= CONFIG["best_match_score"] else "FFF2CC" if r["score"] >= 55 else None
        if color:
            ws.cell(n, 1).fill = PatternFill("solid", fgColor=color)
        ws.cell(n, 1).font = Font(bold=True)
        for i in range(1, len(COLS) + 1):
            ws.cell(n, i).alignment = Alignment(vertical="top", wrap_text=True)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLS))}{max(1, ws.max_row)}"
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"Q2:Q{max(2, ws.max_row)}")


def read_edits(path):
    """Statuses, notes, tracker rows and summary the user already has in the workbook."""
    edits, tracker, summary = {}, [], []
    if path.exists():
        wb = load_workbook(path)
        for name in ("All Jobs", "Best Matches", "New Today"):
            for row in wb[name].iter_rows(min_row=2) if name in wb.sheetnames else []:
                link = row[14].hyperlink
                status, notes = row[16].value or "Not Applied", row[17].value or ""
                if link:
                    edits.setdefault(link.target, []).append((status, notes))
        tracker = [r for r in wb["Application Tracker"].iter_rows(min_row=2, values_only=True) if any(r)]
        summary = [list(r) for r in wb["Daily Summary"].iter_rows(min_row=2, values_only=True) if r[0]]
    return edits, tracker, summary


def process(name, c, jobs, failed, ai_limit):
    path, store_path = HERE / c["workbook"], HERE / "data" / f"{name}_store.json"
    store = json.loads(store_path.read_text()) if store_path.exists() else {}
    edits, tracker, summary = read_edits(path)
    for r in store.values():
        # The same job can be on three sheets; whichever copy differs from last time is the edit.
        changed = [e for e in edits.get(r["url"], []) if e != (r["status"], r["notes"])]
        if changed:
            r["status"], r["notes"] = changed[0]

    merged, filtered, todo = merge(jobs), [], []
    for k, j in merged.items():
        s = score.rule_score(j, c)
        if s["score"] is None:
            if not (j["full"] and "does not match" in s["why"]):
                filtered.append((j["title"], j["company"], s["why"], j["url"]))
            continue
        old = store.get(k)
        if old:
            old.update(last_seen=TODAY, places=j["places"], posted=j["posted"])
            if old["ai"] or old["score"] < CONFIG["min_rule_score_for_ai"]:
                continue
        todo.append((s["score"], k, j, s))
    todo.sort(key=lambda t: -t[0])

    new = ai = missed = 0
    for rank, (_, k, j, s) in enumerate(todo):
        facts = None
        if rank < ai_limit and s["score"] >= CONFIG["min_rule_score_for_ai"]:
            if rank and rank % 10 == 0:
                score.unload()
            facts = score.read_advert(j, c)
            ai, missed = ai + bool(facts), missed + (not facts)
            if facts:
                s = score.rule_score(j, c, facts)
                if s["score"] is None:
                    filtered.append((j["title"], j["company"], s["why"], j["url"]))
                    store.pop(k, None)
                    continue
        old = store.get(k)
        new += old is None
        f = facts or {}
        store[k] = {x: s[x] for x in ("score", "role", "matching", "missing", "need", "evidence", "parts")} | dict(
            title=j["title"], company=j["company"], places=j["places"], url=j["url"], source=j["source"], posted=j["posted"], ai=bool(facts),
            work_mode=(j.get("work_mode") or f.get("work_mode") or "Not stated").replace("unspecified", "Not stated").replace("onsite", "On-site").replace("OnSite", "On-site").capitalize(),
            reason=score.why_it_fits(s, c), concern=score.watch_out(s, j, c, facts),
            first_seen=old["first_seen"] if old else TODAY, last_seen=TODAY,
            status=old["status"] if old else "Not Applied", notes=old["notes"] if old else "")

    if ai or missed:
        score.unload()

    # Untouched openings leave the list two weeks after they were last seen; anything with a status or note stays.
    limit = (datetime.now() - timedelta(days=14)).strftime("%Y-%m-%d")
    store = {k: r for k, r in store.items() if r["last_seen"] >= limit or r["status"] != "Not Applied" or r["notes"]}
    rows = sorted(store.values(), key=lambda r: (-r["score"], r["title"]))
    best = [r for r in rows if r["score"] >= CONFIG["best_match_score"] and r["status"] == "Not Applied"]
    today_best = [r for r in best if r["first_seen"] == TODAY]

    wb = Workbook()
    wb.remove(wb.active)
    job_sheet(wb, "New Today", today_best)
    job_sheet(wb, "Best Matches", best)
    job_sheet(wb, "All Jobs", rows)
    ws = wb.create_sheet("Filtered Out")
    header(ws, ["Job Title", "Company", "Reason", "Job URL"], [55, 28, 44, 50])
    for r in sorted(filtered, key=lambda r: r[2]):
        ws.append([safe(x) for x in r])
    ws = wb.create_sheet("Application Tracker")
    header(ws, TRACKER, [24, 36, 16, 18, 22, 16, 16, 40, 50])
    for r in tracker:
        ws.append(list(r))
    ws = wb.create_sheet("Daily Summary")
    header(ws, ["Date", "Openings Found", "After Removing Repeats", "New Relevant", "New Best Matches", "Read By Model", "Model Failures", "Sources That Failed"],
           [12, 16, 24, 14, 18, 15, 15, 60])
    line = [TODAY, len(jobs), len(merged), sum(r["first_seen"] == TODAY for r in rows), len(today_best), ai, missed, "; ".join(failed) or "None"]
    earlier = next((r for r in summary if r[0] == TODAY), None)
    if earlier:   # a second run on one day adds to the counts of the first
        line[5] += earlier[5] or 0
    for r in [r for r in summary if r[0] != TODAY] + [line]:
        ws.append(r)

    tmp = path.with_suffix(".tmp.xlsx")
    wb.save(tmp)
    os.replace(tmp, path)
    tmp = store_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False))
    os.replace(tmp, store_path)
    print(f"{name}: {len(jobs)} found, {len(merged)} after repeats, {new} new, {len(today_best)} new best matches, "
          f"{ai} read by model, {missed} model failures, filtered: {dict(Counter(f[2].split(' (')[0].split(',')[0][:30] for f in filtered))}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--from-file")
    p.add_argument("--only")
    p.add_argument("--ai-limit", type=int, default=CONFIG["max_ai_checks_per_candidate"])
    a = p.parse_args()
    start = time.time()
    (HERE / "data").mkdir(exist_ok=True)
    if a.from_file:
        found, failed = json.loads(Path(a.from_file).read_text()), []
    else:
        found, failed = collect.collect()
        (HERE / "data/collected_latest.json").write_text(json.dumps(found, ensure_ascii=False))
    for name, c in CONFIG["candidates"].items():
        if a.only in (None, name):
            process(name, c, found[name], failed, a.ai_limit)
    print(f"Finished in {(time.time() - start) / 60:.1f} minutes")


if __name__ == "__main__":
    main()
