"""Checks the scoring rules with the two made-up people in config.example.json."""
import os, pathlib
os.environ["JOBS_CONFIG"] = str(pathlib.Path(__file__).with_name("config.example.json"))
import score as s
G, S = (s.CONFIG["candidates"][k] for k in ("asha", "ben"))
G["experience_from"] = f"{int(s.TODAY[:4]) - 3}{s.TODAY[4:8]}01"   # always three years, whatever today is
def job(title, d="", full=False): return dict(title=title, company="X", location="Pune", description=d, posted=s.TODAY, full=full, url="u", source="s")
def sc(t, d="", c=G, **k): return s.rule_score(job(t, d, **k), c)["score"]
Y = s.years_required
assert Y("2-4 years of experience") == (2, 4) and Y("3+ years building apps") == (3, None)
assert Y("Minimum of 2 years of experience") == (2, None) and Y("3.5 – 4.5 Years") == (3.5, 4.5)
assert Y("8+ years of professional experience, 2+ years in Go")[0] == 8
assert Y("Founded 20 years ago") is None and Y("no numbers") is None and Y("for over 25 years we have") is None
for t in ("Packaging Designer", "Lead Graphics Designer", "Technical Program Manager", "Frontend Automation Test Engineer", "Software Development Engineer 3-2",
          "Software Engineer (IV)", "WordPress Web Developer", "Associate Director", "Staff Software Engineer, Web", "React Developer Intern"):
    assert sc(t) is None, t
for t in ("Software Engineer II", "Software Engineer-2, Returns", "Front-End Developer", "React.js Developer", "UI Engineer", "Web Application Developer", "TypeScript Specialist"):
    assert sc(t) is not None, t
assert sc("Frontend Developer", "8+ years of experience") is None
good = sc("Frontend Developer", "React, TypeScript, CSS, 2-4 years of experience"); assert good >= 85, good
assert good > sc("JavaScript Developer", "JavaScript, Angular, Docker, AWS, 2-4 years of experience") > 45
assert sc("Frontend Developer") > sc("Senior Frontend Developer") > 0
assert s.has("java", "Java, SQL") and not s.has("java", "JavaScript") and not s.has("sql", "MySQL")
assert sc("Accountant", "Tally, GST, Excel, 5+ years", S) >= 85 and sc("Chartered Accountant", "", S) is None and sc("Accountant Intern", "", S) is None
j = job("React Dev", "React. 3+ years. Remote")
f = s.check(dict(min_years=5, must_have=["React", "Angular"], work_mode="Hybrid", quote="5 years of Angular is needed"), j)
assert f == dict(min_years=None, must_have=["React"], work_mode="Not stated", quote=""), f
assert s.prompt(j, G).split("ADVERT:")[0] == s.prompt(job("Other"), G).split("ADVERT:")[0]
x = job("Software Engineer", "JavaScript, Docker, 2-4 years of experience", True)
a, b = (s.rule_score(x, G, dict(min_years=2, must_have=m, fit="strong"))["score"] for m in ([], ["Docker"]))
assert a > b
import run
m = run.merge([job("Engineer-2", "short"), dict(job("Engineer 2", "much longer text", True), location="Delhi", url="v")])
assert len(m) == 1 and next(iter(m.values()))["places"] == ["Pune", "Delhi"] and next(iter(m.values()))["url"] == "v"
assert run.safe("=1+1") == "'=1+1"
assert run.safe("") == "" and s.check(dict(min_years=3, must_have=[], work_mode="Remote", quote="3+ years. Remote"), j)["quote"]
# Status and notes typed in Excel survive the next run, and can be changed back
import tempfile, pathlib
from openpyxl import load_workbook
with tempfile.TemporaryDirectory() as d:
    run.HERE = pathlib.Path(d); (run.HERE / "data").mkdir()
    jobs = [dict(job("Frontend Developer", "React 2-4 years of experience"), url="https://x/1")]
    go = lambda: run.process("asha", G, jobs, [], 0)
    def edit(status, note):
        p = run.HERE / G["workbook"]; wb = load_workbook(p); r = wb["All Jobs"][2]; r[16].value, r[17].value = status, note; wb.save(p)
    def now():
        r = load_workbook(run.HERE / G["workbook"])["All Jobs"][2]; return r[16].value, r[17].value or ""
    go(); assert now() == ("Not Applied", "")
    edit("Applied", "sent"); go(); assert now() == ("Applied", "sent"), now()
    assert load_workbook(run.HERE / G["workbook"])["Best Matches"].max_row == 1
    edit("Not Applied", None); go(); assert now() == ("Not Applied", ""), now()
print("all checks passed")
