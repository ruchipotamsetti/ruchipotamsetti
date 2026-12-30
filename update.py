"""Redraws the top picture, the About log and the views counter.

Runs from .github/workflows/update.yml. Uses only the Python standard library.
"""
import datetime as dt
import hashlib
import html
import json
import os
import re
import textwrap
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

USER = "ruchipotamsetti"
SKIP = {USER}          # add a repo name here to keep it off the page
REPOS = 3              # how many projects to list in the About log
RECENT_DAYS = 90       # older work drops off, but the newest item always stays
ZONE = ZoneInfo("America/New_York")
TYPING_DAYS = 3        # I type in the picture if I pushed within this many days
FLOWER_DAYS = 14       # the flower grows with commits from this many days
FLOWER_STEPS = (1, 4, 8, 15)   # commits needed for sprout, leaves, bud, bloom

# komarev.com does the counting. Reading the total from here does not add a view:
# it only counts requests that come through GitHub's own image proxy.
VIEWS_URL = f"https://komarev.com/ghpvc/?username={USER}&style=flat"

# The fixed lines of the About log: (date, text). Edit these by hand.
BEFORE = [("Jul 2026", "building a platform at Intersect Healthcare Systems that brings academic medicine to underserved communities"),
          ("May 2026", "finished MS in Computer Science at University of Florida"),
          ("2024", "rebuilt Pearson Test Prep at Ness Digital Engineering"),
          ("2018", "init: computer engineering student")]


def api(path):
    req = urllib.request.Request("https://api.github.com/" + path)
    req.add_header("Accept", "application/vnd.github+json")
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)


def when(stamp):
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def day(stamp):
    d = when(stamp).astimezone(ZONE)
    return f"{d:%b} {d.day}"


def plain(text):
    """The first line of a commit message, tidied."""
    line = text.strip().splitlines()[0] if text.strip() else "small changes"
    line = re.sub(r"^(feat|fix|docs|chore|style|refactor)(\(.*?\))?!?:\s*", "", line)
    line = line if len(line) <= 80 else line[:77].rstrip() + "..."
    return line if re.match(r"v\d", line) else line[:1].upper() + line[1:]


def recent(stamp):
    return (dt.datetime.now(dt.timezone.utc) - when(stamp)).days <= RECENT_DAYS


def commits(repo):
    """My own commits in a repo, newest first, without merges or bots."""
    found = api(f"repos/{USER}/{repo}/commits?per_page=100")
    return [c for c in found if len(c["parents"]) < 2
            and not c["commit"]["author"]["name"].endswith("[bot]")]


def collect():
    """Recent projects, pull requests to other projects, and a commit count."""
    projects, count = [], 0
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=FLOWER_DAYS)
    for r in api(f"users/{USER}/repos?type=owner&sort=pushed&per_page=20"):
        if r["fork"] or r["private"] or r["archived"] or r["name"] in SKIP or not r["size"]:
            continue
        mine = commits(r["name"])
        if mine:
            count += sum(when(m["commit"]["committer"]["date"]) >= since for m in mine)
            projects.append({"name": r["name"], "sha": mine[0]["sha"][:7],
                             "date": mine[0]["commit"]["committer"]["date"],
                             "message": plain(mine[0]["commit"]["message"])})
    projects.sort(key=lambda p: p["date"], reverse=True)
    pulls = {}
    q = urllib.parse.quote(f"type:pr is:public author:{USER} -user:{USER}")
    for p in api(f"search/issues?q={q}&sort=created&order=desc&per_page=30")["items"]:
        merged = p["pull_request"].get("merged_at")
        if (p["state"] == "closed" and not merged) or not recent(merged or p["created_at"]):
            continue
        seen = pulls.setdefault(p["repository_url"].split("/")[-1], {"n": 0, "merged": 0, "date": p["created_at"]})
        seen["n"] += 1
        seen["merged"] += bool(merged)
        seen["date"] = max(seen["date"], merged or p["created_at"])
    return projects, pulls, count


def log_rows(projects, pulls):
    """(hash, label, text, date, on a side branch?) for each line, newest first."""
    def fake(text):   # fixed lines are not commits, so their hash comes from the text
        return hashlib.sha1(text.encode()).hexdigest()[:7]
    first = projects[0]
    rows = [(first["sha"], "(HEAD -> main)", "working on " + first["name"], day(first["date"]), False)]
    active = [(p["date"], (p["sha"], "", "worked on " + p["name"], day(p["date"]), False))
              for p in projects[1:REPOS] if recent(p["date"])]
    for name, p in list(pulls.items())[:2]:
        word = "pull request" if p["n"] == 1 else "pull requests"
        text = f"sent {p['n']} {word} to {name}" + (f", {p['merged']} merged" if p["merged"] else "")
        active.append((p["date"], (fake(name), "", text, day(p["date"]), True)))
    rows += [row for _, row in sorted(active, key=lambda a: a[0], reverse=True)]
    return rows + [(fake(t), "", t, d, False) for d, t in BEFORE]


def letters(art, text, x, y, size, color):
    step = size * art["advance"] / 1000
    text = "".join(c if c in art["glyphs"] else "?" for c in text)
    paths = "".join(f'<path transform="translate({j * art["advance"]:.0f} 0)" d="{art["glyphs"][c]}"/>'
                    for j, c in enumerate(text) if c != " ")
    return f'<g fill="{color}" transform="translate({x:.0f} {y}) scale({size / 1000})">{paths}</g>', len(text) * step


def about(rows, width):
    """The git log, drawn as a pixel window. Phones get a narrower one."""
    art = json.load(open("art/parts.json", encoding="utf-8"))
    phone = width < 600
    size, line, gap = (23, 25, 12) if phone else (19, 21, 10)
    step = size * art["advance"] / 1000
    ink, cream, blue, coral, pink, grey = art["ink"], art["cream"], "#6FA8FF", "#FF7A59", "#FF9EB5", "#A79FAE"
    left = 66
    out, y, nodes = [], 68, []
    for sha, label, text, date, side in rows:
        room = width - left - 18 - (0 if phone else 90)
        chars = int(room // step)
        head = [(sha + " ", grey)] + ([(label + " ", coral)] if label else [])
        used = sum(len(t) for t, _ in head)
        if phone:                     # hash, label and date on their own line
            parts = textwrap.wrap(text, chars)
        else:
            parts = textwrap.wrap("\0" * used + text, chars, subsequent_indent=" " * 8)
            parts[0] = parts[0].lstrip("\0")
        nodes.append((y - 8, side))
        x = left
        for t, color in head:
            g, w = letters(art, t, x, y, size, color)
            out.append(g)
            x += w
        if date:
            out.append(letters(art, date, width - 18 - len(date) * step, y, size, grey)[0])
        if phone:
            for p in parts:
                y += line
                out.append(letters(art, p, left, y, size, cream)[0])
        else:
            out.append(letters(art, parts[0], x, y, size, cream)[0])
            for p in parts[1:]:
                y += line
                out.append(letters(art, p, left, y, size, cream)[0])
        y += line + gap
    height = (y - gap + 3) // 3 * 3 + 3
    graph = [f'<path fill="{blue}" d="M24 {nodes[0][0]}h3v{nodes[-1][0] - nodes[0][0]}h-3z"/>']
    for i, (ny, side) in enumerate(nodes):
        if side:                      # a branch leaves the main line and comes back
            for k in range(6):
                graph.append(f'<path fill="{pink}" d="M{27 + k * 3} {ny + 21 - k * 3}h3v3h-3zM{27 + k * 3} {ny - 21 + k * 3}h3v3h-3z"/>')
            graph.append(f'<path fill="{pink}" d="M42 {ny - 6}h3v12h-3z"/>')
        nx, color = (37, pink) if side else (18, coral if i == 0 else blue)
        graph.append(f'<path fill="{color}" d="M{nx + 3} {ny - 7}h9v3h3v9h-3v3h-9v-3h-3v-9h3z"/>')
        if i == 0:
            graph.append(f'<path class="n" fill="{ink}" d="M{nx + 3} {ny - 4}h9v9h-9z"/>')
    w, h = width, height
    title = letters(art, "git log --graph", 15, 28, 26, ink)[0]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            '<style>.n{animation:n 1.4s steps(1) infinite}@keyframes n{50%{opacity:0}}'
            '@media(prefers-reduced-motion:reduce){*{animation:none!important}}</style>'
            f'<path fill="#4A4550" d="M3 0h{w - 6}v3h3v{h - 6}h-3v3H3v-3H0V3h3z"/><path fill="{ink}" d="M3 3h{w - 6}v{h - 6}H3z"/>'
            f'<path fill="{blue}" d="M3 3h{w - 6}v36H3z"/><path fill="#ffffff80" d="M3 3h{w - 6}v3H3z"/>'
            f'<path fill="{ink}" d="M{w - 54} 12h18v18h-18zM{w - 30} 12h18v18h-18z"/>'
            f'<path fill="{cream}" d="M{w - 51} 15h12v12h-12zM{w - 27} 15h12v12h-12z"/>'
            f'<path fill="{ink}" d="M{w - 48} 21h6v3h-6zM{w - 24} 18h3v3h3v-3h3v3h-3v3h3v3h-3v-3h-3v3h-3v-3h3v-3h-3z"/>'
            f'{title}{"".join(graph)}{"".join(out)}</svg>')


def hero(latest, count, now):
    """Draws the picture: name, me at the laptop, latest commit, flower."""
    art = json.load(open("art/parts.json", encoding="utf-8"))
    typing = (now - when(latest["date"])).days < TYPING_DAYS
    stage = sum(count >= n for n in FLOWER_STEPS)
    repo, message = latest["name"], latest["message"]
    lines = [repo[:25] + ":"] + textwrap.wrap(message, 25)[:2]
    if len(" ".join(lines[1:])) < len(message):
        lines[-1] = lines[-1][:22].rstrip(" .") + "..."
    size, step, x, y = 52, 52 * art["advance"] / 1000, 40, 276
    out = []
    for i, line in enumerate(lines):
        top, wide = y + i * 50, len(line) * step + 24
        last = i == len(lines) - 1
        out.append(f'<path fill="{art["ink"]}" d="M{x} {top}h{wide + last * 30:.0f}v50H{x}z"/>')
        color = "#FFD23F" if i == 0 else art["cream"]
        glyphs = "".join(f'<path transform="translate({j * 1000 * step / size:.0f} 0)" d="{art["glyphs"].get(c, art["glyphs"]["?"])}"/>'
                         for j, c in enumerate(line) if c != " ")
        out.append(f'<g fill="{color}" transform="translate({x + 12} {top + 39}) scale({size / 1000})">{glyphs}</g>')
        if last:
            out.append(f'<path class="c" fill="#FFD23F" d="M{x + wide - 6:.0f} {top + 10}h20v30h-20z"/>')
    title = html.escape(f"Pixel art of Ruchita Potamsetti at her laptop. Latest commit, in {repo}: {message}")
    svg = art["template"]
    for key, value in (("TITLE", title), ("FLOWER", art["flowers"][stage]),
                       ("TYPING", art["typing"] if typing else ""), ("TEXT", "".join(out))):
        svg = svg.replace("{{" + key + "}}", value)
    return svg


def read_views(svg):
    """The total from the counter's badge, or None if it is not there."""
    numbers = re.findall(r">\s*(\d[\d,]*)\s*<", svg)
    return int(numbers[-1].replace(",", "")) if numbers else None


def fetch_views():
    try:
        req = urllib.request.Request(VIEWS_URL, headers={"User-Agent": f"{USER}-profile-updater"})
        with urllib.request.urlopen(req, timeout=30) as res:
            return read_views(res.read().decode("utf-8", "replace"))
    except (OSError, ValueError) as error:
        print("Could not read the views counter, keeping the old number:", error)
        return None


def views_badge(text):
    """An old-school hit counter: a label, then one box per digit."""
    art = json.load(open("art/parts.json", encoding="utf-8"))
    ink, v = art["ink"], art["views"]
    width = v["start"] + len(text) * 27 + 9
    out = [f'<path fill="#4A4550" d="M3 0h{width - 6}v3h3v42h-3v3H3v-3H0V3h3z"/><path fill="{ink}" d="M3 3h{width - 6}v42H3z"/>', v["label"]]
    for i, c in enumerate(text):
        x = v["start"] + i * 27
        out.append(f'<path fill="#FFC93C" d="M{x} 9h24v30h-24z"/><path fill="#FFE08A" d="M{x} 9h24v3h-24z"/><path fill="#D99A1E" d="M{x} 36h24v3h-24z"/>'
                   f'<path fill="{ink}" transform="translate({x + 12 - v["widths"][c] / 2:.1f} 34)" d="{v["digits"][c]}"/>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 48" width="{width}" height="48">{"".join(out)}</svg>'


def render(readme, rows, views=None):
    """Keeps the text description of the About log in step with the picture."""
    text = "; ".join(f"{t} ({d})" if d else t for _, _, t, d, _ in rows)
    block = ('<!-- about:start -->\n<picture><source media="(max-width: 600px)" srcset="art/about-phone.svg">'
             f'<img src="art/about.svg" width="100%" alt="{html.escape(text)}"></picture>\n<!-- about:end -->')
    if views is not None:
        readme = re.sub(r'alt="Profile views[^"]*"', f'alt="Profile views: {views:,}"', readme)
    return re.sub(r"<!-- about:start -->.*?<!-- about:end -->", lambda _: block, readme, flags=re.S)


def write(path, text):
    try:
        if open(path, encoding="utf-8").read() == text:
            return
    except FileNotFoundError:
        pass
    open(path, "w", encoding="utf-8").write(text)


if __name__ == "__main__":
    projects, pulls, count = collect()
    if not projects:
        raise SystemExit("No activity found, leaving everything as it is.")
    rows = log_rows(projects, pulls)
    views = fetch_views()
    if views is not None:
        write("art/badge-views.svg", views_badge(f"{views:04d}"))
    write("README.md", render(open("README.md", encoding="utf-8").read(), rows, views))
    write("art/about.svg", about(rows, 800))
    write("art/about-phone.svg", about(rows, 390))
    write("art/hero.svg", hero(projects[0], count, dt.datetime.now(dt.timezone.utc)))
