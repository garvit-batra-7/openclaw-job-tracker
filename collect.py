"""Collect openings from Jooble and from company career boards. Reads only; never applies."""
import html, json, os, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = json.loads(Path(os.environ.get("JOBS_CONFIG", HERE / "config.json")).read_text())
PLACES = re.compile(rf"\b({CONFIG['places']})\b", re.I)   # career-page openings elsewhere are dropped


def get(url, body=None, timeout=40):
    headers = {"Content-Type": "application/json", "User-Agent": "job-search-script/2"}
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout) as r:
        return json.load(r)


def text(value):
    value = html.unescape(html.unescape(str(value or "")))
    value = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", value, flags=re.I)
    value = re.sub(r"<[^>]+>", "", value).replace("\xa0", " ")
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r]+", " ", value)).strip()


def date(value):
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, timezone.utc).strftime("%Y-%m-%d")
        return datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", str(value)).replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except (ValueError, OSError):
        return ""


def normal(j):
    """Raw Jooble record to our shape."""
    return dict(title=text(j.get("title")), company=text(j.get("company")), location=text(j.get("location")),
                description=text(j.get("snippet")), salary=text(j.get("salary")), posted=date(j.get("updated")),
                url=str(j.get("link") or ""), source="Jooble / " + str(j.get("source") or ""), full=False)


def jooble(query, key):
    since = (datetime.now() - timedelta(days=CONFIG["jooble_days"])).strftime("%Y-%m-%d")
    data = get(f"https://{CONFIG['jooble_site']}/api/{key}", dict(keywords=query, location=CONFIG["jooble_location"], page="1", ResultOnPage=50, datecreatedfrom=since))
    return [j for j in map(normal, data.get("jobs", [])) if j["url"] and j["posted"] >= since]


def board(kind, name):
    out = []
    if kind == "greenhouse":
        for j in get(f"https://boards-api.greenhouse.io/v1/boards/{name}/jobs?content=true")["jobs"]:
            out.append(dict(title=j["title"], company=j.get("company_name") or name, location=(j.get("location") or {}).get("name", ""),
                            description=text(j.get("content")), salary="", posted=date(j.get("first_published")), url=j["absolute_url"]))
    elif kind == "lever":
        for j in get(f"https://api.lever.co/v0/postings/{name}?mode=json"):
            c = j.get("categories") or {}
            lists = "\n".join(x.get("text", "") + "\n" + x.get("content", "") for x in j.get("lists", []))
            loc = ", ".join(c.get("allLocations") or [c.get("location") or ""])
            out.append(dict(title=j["text"], company=name.title(), location=loc + (f", {CONFIG['jooble_location']}" if j.get("country") == CONFIG["country_code"] else ""),
                            description=text(str(j.get("descriptionPlain") or "") + "\n" + lists), salary="", posted=date(j.get("createdAt")),
                            url=j["hostedUrl"], work_mode=j.get("workplaceType", "")))
    else:
        for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{name}")["jobs"]:
            loc = ", ".join([j.get("location") or ""] + [x.get("location", "") for x in j.get("secondaryLocations") or []])
            out.append(dict(title=j["title"], company=name.title(), location=loc, description=text(j.get("descriptionPlain")), salary="",
                            posted=date(j.get("publishedAt")), url=j["jobUrl"], work_mode=j.get("workplaceType") or ""))
    oldest = (datetime.now() - timedelta(days=CONFIG["board_max_age_days"])).strftime("%Y-%m-%d")
    for j in out:
        j.update(title=text(j["title"]), source="Company careers page", full=True)
    return [j for j in out if PLACES.search(j["location"]) and (not j["posted"] or j["posted"] >= oldest)]


def collect():
    """Returns {candidate: [jobs]} plus a list of failed sources."""
    secrets = HERE / ".env"
    env = dict(l.split("=", 1) for l in secrets.read_text().splitlines() if "=" in l) if secrets.exists() else {}
    key = env.get("JOOBLE_API_KEY", "").strip()
    tasks = [("board", k, n) for k, names in CONFIG["boards"].items() for n in names]
    failed, shared, found = [], [], {c: [] for c in CONFIG["candidates"]}
    if key:
        tasks += [("jooble", c, q) for c, s in CONFIG["candidates"].items() for q in s["queries"]]
    else:
        failed.append("Jooble (no key in openclaw-jobs/.env)")

    def run(t):
        try:
            return board(t[1], t[2]) if t[0] == "board" else jooble(t[2], key)
        except Exception as e:   # never print the URL: it contains the key
            return f"{t[1]}: {t[2]} ({type(e).__name__} {getattr(e, 'code', '')})"

    with ThreadPoolExecutor(5) as pool:
        for t, result in zip(tasks, pool.map(run, tasks)):
            if isinstance(result, str):
                failed.append(result)
            elif t[0] == "board":
                shared += result
            else:
                found[t[1]] += result
    # Company pages first: when a job appears twice, the fuller text wins.
    return {c: shared + jobs for c, jobs in found.items()}, failed


if __name__ == "__main__":
    jobs, failed = collect()
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "data" / f"collected_{datetime.now():%Y-%m-%d}.json"
    out.write_text(json.dumps(jobs, ensure_ascii=False))
    print({c: len(j) for c, j in jobs.items()}, "failed sources:", failed or "none")
