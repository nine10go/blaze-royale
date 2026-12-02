"""Fill the README's Demo section and SUBMISSION.md from a recorded run.

    python3 fill_results.py                       # newest results/tournament-*.json
    python3 fill_results.py results/tournament-20261201-180000.json --video https://...

Rewrites only the parts of README.md between the VIDEO and RESULTS markers.
"""
import argparse, glob, json, os, re, time

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path):
    if not path:
        found = sorted(glob.glob(os.path.join(HERE, "results", "tournament-*.json")))
        if not found:
            raise SystemExit("no results/tournament-*.json yet: run royale.py first")
        path = found[-1]
    return path, json.load(open(path))


def summary(d):
    heats = d.get("heats") or []
    if not heats:
        raise SystemExit("this results file has no heats")
    final = heats[-1]
    rows = [r for arena in final["arenas"] for r in arena]
    rows.sort(key=lambda r: r["place"])
    args = d.get("args", {})
    spend = d.get("spend", {})
    stamp = d.get("stamp", "")
    try:
        when = time.strftime("%b %-d, %Y", time.strptime(stamp[:8], "%Y%m%d"))
    except ValueError:
        when = stamp
    where = "the public Blaze server" if args.get("production") else "local Blaze arenas"
    bots = len({r["name"] for h in heats for a in h["arenas"] for r in a})
    champ = d.get("champion") or rows[0]
    return {"rows": rows, "when": when, "where": where, "bots": bots, "heats": len(heats),
            "minutes": args.get("minutes"), "champ": champ, "spent": spend.get("spent", 0.0),
            "calls": spend.get("calls", 0), "cap": spend.get("cap", args.get("cap")),
            "tin": spend.get("in", spend.get("tokens_in", 0)),
            "tout": spend.get("out", spend.get("tokens_out", 0)),
            "by_role": spend.get("by_role") or {},
            "points": dict(d.get("season_points") or [])}


def results_md(s):
    runs = any("runs" in r for r in s["rows"])
    head = "| place | bot | best level | score |" + (" runs |" if runs else "") + "\n"
    head += "|---|---|---|---|" + ("---|" if runs else "") + "\n"
    body = ""
    for r in s["rows"]:
        body += "| %d | %s | %d | %s |" % (r["place"], r["name"], r["level"], format(r["score"], ","))
        body += (" %d |" % r.get("runs", 1) if runs else "") + "\n"
    heats = "one %g-minute heat" % s["minutes"] if s["heats"] == 1 else "%d heats of %g minutes" % (s["heats"], s["minutes"])
    return ("**Latest tournament** (%s, %d bots on %s, %s): **%s** wins at level %d with %s points.\n\n%s\n"
            "Ember spend for everything so far (all runs and checks, from the shared ledger): **$%.4f** "
            "for %d calls (cap $%.2f).\n" % (
                s["when"], s["bots"], s["where"], heats, s["champ"]["name"], s["champ"]["level"],
                format(s["champ"]["score"], ","), head + body, s["spent"], s["calls"], s["cap"]))


def usage_md(s):
    roles = sorted(s["by_role"].items(), key=lambda kv: -kv[1].get("calls", 0))
    split = ", ".join("%s %d calls ($%.4f)" % (name, r.get("calls", 0), r.get("spent", 0.0))
                      for name, r in roles)
    line = ("From the project's spend ledger: **%d Ember calls** to `muse-ember-1.0` for **$%.4f** in "
            "total, with %s input and %s output tokens, over every run and check during the hackathon."
            % (s["calls"], s["spent"], format(s["tin"], ","), format(s["tout"], ",")))
    if split:
        line += " By role: %s." % split
    line += " The spending cap in code was $%.2f, under a hard ceiling of $9." % s["cap"]
    return line


def replace(text, tag, new):
    pat = re.compile(r"(<!-- %s:START[^>]*-->\n).*?(<!-- %s:END -->)" % (tag, tag), re.S)
    if not pat.search(text):
        raise SystemExit("README.md has no %s markers" % tag)
    return pat.sub(lambda m: m.group(1) + new + m.group(2), text)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("results", nargs="?", help="results/tournament-<time>.json (default: newest)")
    ap.add_argument("--video", help="link to the demo video")
    a = ap.parse_args()
    path, d = load(a.results)
    s = summary(d)

    readme = os.path.join(HERE, "README.md")
    text = replace(open(readme).read(), "RESULTS", results_md(s))
    if a.video:
        text = replace(text, "VIDEO", "**Video:** %s\n" % a.video)
    open(readme, "w").write(text)

    sentence = ("In our recorded run on %s, %d bots played %s and %s won at level %d. Every run and "
                "check we made during the hackathon used %d Ember calls for $%.4f in total." % (s["where"], s["bots"],
                "one %g-minute heat" % s["minutes"] if s["heats"] == 1 else "%d heats" % s["heats"],
                s["champ"]["name"], s["champ"]["level"], s["calls"], s["spent"]))
    tpl = open(os.path.join(HERE, "SUBMISSION.template.md")).read()
    sub = tpl.replace("{RESULTS_SENTENCE}", sentence).replace("{USAGE}", usage_md(s)).replace("{VIDEO}", a.video or "(add the video link)")
    open(os.path.join(HERE, "SUBMISSION.md"), "w").write(sub)
    print("README.md and SUBMISSION.md filled from %s" % os.path.relpath(path, HERE))
    print("Champion: %s, level %d; Ember $%.4f for %d calls" % (
        s["champ"]["name"], s["champ"]["level"], s["spent"], s["calls"]))


if __name__ == "__main__":
    main()
