"""bin/tests/test_archive.py, REN-474: cases of the job list's storage moved here unchanged from test_storage.py:
what a sweep's archive keeps (the candidates, the page texts the score phase read) and a run folder's links in
it. A file of their own, since test_storage.py stood at 2,953 of its 3,000 lines."""

import gzip
import hashlib
import json
import os
import stat
import subprocess

from tests.harness import PY, _archive_jsonl, _server_commit_settled, check


# REN-300 (b): the scratch's own archive_run and merge_fingerprints on a made-up run folder that holds plain files and
# links to a made-up file outside it (a result file, a named archive file, a title list, and a second run folder whose
# lists/ is itself a link to a folder outside); the archive and the standing lists go into the probe's own folder.
_LINKS_PROBE = r"""
import json, os, sys, tempfile
sys.path.insert(0, os.getcwd())
from jobscout import archive
from jobscout.notes import store_notes_summary
from jobscout.watchlist import merge_fingerprints
if os.name == "nt":
    raise SystemExit("a POSIX probe")
d = os.path.realpath(tempfile.mkdtemp(prefix="ren300-links-"))
import atexit, shutil; atexit.register(shutil.rmtree, d, True)
TEXT = "OUTSIDE-TEXT-OF-THE-REN-300-PROBE"
out_dir = os.path.join(d, "outside-folder"); os.makedirs(out_dir)
outside = os.path.join(out_dir, "outside-made-up.txt")
open(outside, "w").write(TEXT + "\n")
open(os.path.join(out_dir, "folder-co.txt"), "w").write(TEXT + "\n")
h = "a" * 64
def run_folder(name, lists_link=False):
    sc = os.path.join(d, name); os.makedirs(sc)
    if lists_link:
        os.symlink(out_dir, os.path.join(sc, "lists"))
    else:
        os.makedirs(os.path.join(sc, "lists"))
    return sc
sc = run_folder("run-a")
open(os.path.join(sc, "result-aa.json"), "w").write('{"plain": true}\n')
os.symlink(outside, os.path.join(sc, "result-zz.json"))
os.symlink(outside, os.path.join(sc, "notes.md"))
os.link(outside, os.path.join(sc, "result-hh.json"))
open(os.path.join(sc, "lists", "plain-co.txt"), "w").write("a title\n")
os.symlink(outside, os.path.join(sc, "lists", "linked-co.txt"))
json.dump({"Plain Co": h, "Linked Co": h}, open(os.path.join(sc, "fingerprints.json"), "w"))
open(os.path.join(sc, "checked.jsonl"), "w").write("".join(json.dumps({"company": c, "titles": 1}) + "\n" for c in ("Plain Co", "Linked Co", "Folder Co")))
sc2 = run_folder("run-b", lists_link=True)
json.dump({"Folder Co": h}, open(os.path.join(sc2, "fingerprints.json"), "w"))
shutil.copy(os.path.join(sc, "checked.jsonl"), sc2)
archive.ARCHIVE_DIR = os.path.join(d, "archive")
dest = archive.archive_run(990300, sc)
st = os.path.join(d, "state", "fingerprints.json"); os.makedirs(os.path.dirname(st))
reports = [merge_fingerprints(sc, 990300, path=st), merge_fingerprints(sc2, 990301, path=st)]
sc4 = run_folder("run-d")                       # REN-470 (f) 3: a dangling link at fingerprints.json
os.symlink(os.path.join(out_dir, "nowhere-made-up.json"), os.path.join(sc4, "fingerprints.json"))
dangling = merge_fingerprints(sc4, 990304, path=st).get("error")
summary = os.path.join(d, "state", "notes-summary.md")
stored = [store_notes_summary(990300, sc, "0" * 64, path=summary)]
open(os.path.join(sc2, "notes.md"), "w").write("a plain note\n")
stored.append(store_notes_summary(990301, sc2, "1" * 64, path=summary))
# REN-303 (b), the review: run-meta.json and its .tmp planted as links out of the run folder before the server writes
sc3 = run_folder("run-c")
outs = [os.path.join(out_dir, "meta-%d.txt" % i) for i in (1, 2)]
for o, n in zip(outs, ("run-meta.json", "run-meta.json.tmp")):
    open(o, "w").write(TEXT + "\n")
    os.symlink(o, os.path.join(sc3, n))
archive.run_meta_begin(990302, None)
archive.run_meta_phase(990302, sc3, "preflight", "made-up-model", "the prompt", "the template")
archive.run_meta_end(990302)
mp = os.path.join(sc3, "run-meta.json")
meta = {"outside": [open(o).read() == TEXT + "\n" for o in outs], "plain": os.path.isfile(mp) and not os.path.islink(mp),
        "phases": len(json.load(open(mp)).get("phases") or []) if os.path.isfile(mp) and not os.path.islink(mp) else None,
        "tmp": os.path.lexists(mp + ".tmp")}
def texts(folder):
    got = {}
    for n in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        p = os.path.join(folder, n)
        got[n] = "a link" if os.path.islink(p) else open(p, encoding="utf-8", errors="replace").read()
    return got
print(json.dumps({"base": d, "meta": meta, "archive": texts(dest) if dest else None, "titles": texts(os.path.join(d, "state", "titles")),
                  "merged": [r.get("merged") for r in reports], "text": TEXT, "stored": stored, "dangling": dangling,
                  "summary": open(summary, encoding="utf-8").read() if os.path.exists(summary) else None}))
"""


def _source_phases(s):
    """The sweep's source phases in their order, read from the scratch's own code (jobscout.phases), so that this file
    names none of them."""
    r = subprocess.run([PY, "-c", "import json; from jobscout.phases import SOURCE_PHASES; print(json.dumps(SOURCE_PHASES))"],
                       cwd=s.repo, capture_output=True, text=True, timeout=60)
    return json.loads(r.stdout)


def _archive_links(s):
    """REN-300 (b), archive-inputs' part on links (the case's docstring says what it holds); the problems found."""
    if os.name == "nt":
        print("archive-inputs: the links out of a run folder are a POSIX part (making a link needs a right of its own on Windows), skipped there")
        return []
    mark = len(s.server_log())
    r = subprocess.run([PY, "-c", _LINKS_PROBE], cwd=s.repo, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    try:
        got = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return ["the links probe failed: %s" % r.stderr.strip()[-300:]]
    problems = []
    arch, titles, log = got["archive"] or {}, got["titles"], s.server_log()[mark:]
    if sorted(arch) != ["checked.jsonl", "result-aa.json"] or arch.get("result-aa.json") != '{"plain": true}\n':
        problems.append("the archive of a run folder with two links out of it holds %s" % sorted(arch))
    if sorted(titles) != ["plain-co.txt"] or titles.get("plain-co.txt") != "a title\n":
        problems.append("the standing title lists after a linked list and a linked lists/ folder: %s" % sorted(titles))
    if any(got["text"] in str(v) for v in list(arch.values()) + list(titles.values())):
        problems.append("the text of the file outside the run folder was copied")
    if got["merged"] != [["Plain Co", "Linked Co"], ["Folder Co"]]:
        problems.append("the fingerprints merged: %s (a refused list stops no merge)" % got["merged"])
    if got["stored"] != [False, True] or got["text"] in str(got["summary"]) or "a plain note" not in str(got["summary"]):
        problems.append("the notes summary from a linked notes.md, then a plain one: stored %s" % got["stored"])
    if got.get("meta") != {"outside": [True, True], "plain": True, "phases": 1, "tmp": False}:     # REN-303 (b), the review
        problems.append("run-meta.json written where it and its .tmp were links out of the run folder: %s" % got.get("meta"))
    if not str(got.get("dangling")).startswith("fingerprints.json unreadable"):       # REN-470 (f) 3, F
        problems.append("a dangling link at fingerprints.json: %s" % got.get("dangling"))
    said = [l for l in log.splitlines() if "fingerprints.json in the run folder refused" in l]      # REN-470 (f) 3: open_in's refusal line
    if not said or any("outside" in l or got["base"] in l for l in said):
        problems.append("server.log's refusal line for the dangling fingerprints.json: %s" % said)
    for name in ("result-zz.json", "result-hh.json", "notes.md", "linked-co.txt", "folder-co.txt"):
        lines = [l for l in log.splitlines() if name in l and "left out" in l]
        if not lines:
            problems.append("server.log has no line for the refused %s" % name)
        if any("outside" in l or got["base"] in l for l in lines):
            problems.append("server.log's line for %s names more than the name" % name)
    return problems


# REN-459 (a), F: what a stub sweep's phases leave, as an agent could, out of the run folder: the last source phase a link at
# candidates-zz.jsonl and a second name at candidates-yy.jsonl, the filter's a link at reposts.jsonl, a link to a
# folder in place of lists/ and of digest-section.md, and a link at each name the server writes after that phase; each to a
# made-up entry outside the run folder.
_LINKED_AFTER_FILTER = ("skipped.jsonl", "reposts-applied.jsonl", "links-upgraded.jsonl", "open-roles.jsonl", "push.json",
                        "coverage.json", "coverage.json.tmp", "ads.jsonl", "ads.jsonl.tmp", "live-again.jsonl")
_LINKS_NAMED = ("candidates-zz.jsonl", "candidates-yy.jsonl", "reposts.jsonl", "skipped.jsonl", "reposts-applied.jsonl",
                "coverage.json", "coverage.json.tmp", "digest-section.md", "ads.jsonl.tmp", "ads.jsonl")


def _run_folder_links(s):
    """REN-459 (a), F (POSIX), archive-inputs' part on a sweep whose phases leave links (the case's docstring says what it
    holds); the problems found."""
    if os.name == "nt":
        print("archive-inputs: a run folder's links are a POSIX part (making a link needs a right of its own on Windows), skipped there")
        return []
    out, mark = os.path.join(s.dir, "outside-459"), "outside-ren-" + "459"
    os.makedirs(out)
    cand = lambda tag: json.dumps({"company": "Outside Co %s" % tag, "role": "Outside Role %s" % tag, "source": "Example Board",
                                   "url": "https://example.invalid/jobs/%s-%s" % (mark, tag), "location": "%s town" % mark}) + "\n"
    last = _source_phases(s)[-1]
    texts = {last + ".link.candidates-zz.jsonl": cand("zz"), last + ".second.candidates-yy.jsonl": cand("yy"),
             "filter.link.reposts.jsonl": json.dumps({"id": "fixture-scored", "url": "https://example.invalid/jobs/%s-repost" % mark,
                                                      "company": "Scored AG", "role": "Example Role"}) + "\n"}
    texts.update(("filter.link." + n, json.dumps({"id": mark, "text": mark}) + "\n") for n in _LINKED_AFTER_FILTER)
    for name, text in texts.items():
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(text)
    for d in ("filter.link.lists", "filter.link.digest-section.md"):
        os.makedirs(os.path.join(out, d))
        with open(os.path.join(out, d, "kept.txt"), "w", encoding="utf-8") as f:
            f.write(mark + "\n")
    def outside():
        return {os.path.relpath(os.path.join(b, n), out): open(os.path.join(b, n), "rb").read() for b, _d, ns in os.walk(out) for n in ns}
    before, at = outside(), len(s.server_log())
    s.ensure({"JOBSCOUT_STUB_LINKS": out})
    rid = s.start_run({"kind": "sweep"})["id"]
    row = s.wait_run(rid)
    s.wait_archived(rid)
    s.ensure({})
    problems = [] if row["state"] == "done" else ["the sweep with links ended %s: %s" % (row["state"], row.get("summary"))]
    if outside() != before:
        problems.append("the files outside the run folder changed: %s" % sorted(k for k in set(before) | set(outside()) if before.get(k) != outside().get(k)))
    held = []
    for top in (os.path.join("runs", "archive", str(rid)), os.path.join("runs", str(rid)), os.path.join("docs", "hunt"),
                os.path.join("docs", "joblist", "entries")):
        for b, _d, ns in os.walk(os.path.join(s.repo, top)):
            for n in ns:
                p = os.path.join(b, n)
                st = os.lstat(p)
                if stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and mark.encode() in open(p, "rb").read():
                    held.append(os.path.relpath(p, s.repo))
    if held:
        problems.append("the outside text is held by %s" % held)
    log = s.server_log()[at:]
    for name in _LINKS_NAMED:
        lines = [l for l in log.splitlines() if ("run %d " % rid) in l and (" %s in the run folder " % name) in l]
        if not lines:
            problems.append("server.log has no line for %s" % name)
    if out in log or mark in log:
        problems.append("server.log names the outside folder or its text")
    return problems


def _archive_run_data(s, rid, head0):
    """REN-303 (a), (b), (c): archive-inputs' part on what a sweep keeps as data; the problems found. (a) the archive
    holds dedup.jsonl.gz and settled.json.gz, each decompressed byte for byte the file the stub's preflight copied
    from the run folder, and neither file plain. (b) run-meta.json: the run's id, the commit the server ran (HEAD
    before the run), and one phase per agent the run started, in the run's order, each with the SHA-256 of the prompt
    the stub was given (its kept copy), the SHA-256 of the prompt's part before the server's run context, and the model
    named for it; no phase for the write phase, which starts no agent. (c) every phase's entry in run_phases holds the
    log's sums (the stub: 10 input, 50 output, 1,200 cache-read tokens), no cache-create figure (the stub's log gives
    none: empty, never 0), a duration and the model; the write phase's entry holds a duration and no token figure;
    the run's entry holds the sums, its cache-create figure empty. On the code before REN-303 neither file, no
    run-meta.json and no such column. REN-330 (e), REN-321: each phase's entry of the archived run-meta.json carries
    inputTokens, outputTokens, cacheReadTokens, cacheCreateTokens and durationS as run_phases holds them: the stub's 10,
    50 and 1,200, the cache-create figure null (present, never 0), the entry's seconds (until REN-330: none of the five)."""
    problems = []
    arch = os.path.join(s.repo, "runs", "archive", str(rid))
    for name, copy in (("dedup.jsonl", "dedup-%d.jsonl" % rid), ("settled.json", "settled-%d.json" % rid)):
        try:
            with open(os.path.join(arch, name + ".gz"), "rb") as f:
                got = gzip.decompress(f.read())
        except (OSError, EOFError, ValueError) as e:
            got = None
            problems.append("REN-303 (a): no readable %s.gz in the archive (%s)" % (name, e.__class__.__name__))
        try:
            with open(os.path.join(s.repo, "runs", copy), "rb") as f:
                want = f.read()
        except OSError:
            want = None
            problems.append("REN-303 (a): the stub kept no runs/%s" % copy)
        if got is not None and want is not None and (got != want or not want.strip()):
            problems.append("REN-303 (a): %s.gz decompressed is not the run folder's file (%d bytes, the stub's copy %d)" % (name, len(got), len(want)))
        if os.path.exists(os.path.join(arch, name)):
            problems.append("REN-303 (a): %s is in the archive uncompressed" % name)
    meta = s.archive_file(rid, "run-meta.json")
    with s.db() as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(run_phases)")]
        phases = [dict(r) for r in conn.execute("SELECT * FROM run_phases WHERE run_id=? ORDER BY seq", (rid,))]
    run = s.run_row(rid)
    agents = [p for p in phases if p["name"] != "write"]
    if not isinstance(meta, dict) or meta.get("run") != rid or meta.get("commit") != head0:
        problems.append("REN-303 (b): run-meta.json: %s, HEAD before the run %s" % (
            {k: meta.get(k) for k in ("run", "commit")} if isinstance(meta, dict) else meta, head0))
    named = meta.get("phases") if isinstance(meta, dict) and isinstance(meta.get("phases"), list) else []
    if [x.get("phase") for x in named] != [p["name"] for p in agents] or len(agents) < 6:
        problems.append("REN-303 (b): run-meta.json's phases %s, the run's agents %s" % ([x.get("phase") for x in named], [p["name"] for p in agents]))
    for x, p in zip(named, agents):
        prompt = s.stub_text("prompt-%d-%s.txt" % (rid, p["name"])) or ""
        cut = prompt.rfind("\n\n---\n\n## Run context")
        want = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if not prompt or cut < 0 or x.get("promptSha256") != want or x.get("model") != p["model"] or not p["model"] \
                or x.get("templateSha256") != hashlib.sha256(prompt[:cut].encode("utf-8")).hexdigest():
            problems.append("REN-303 (b): the phase %s: %s, the prompt the stub was given has %s, the model %r" % (p["name"], x, want[:16], p["model"]))
    names = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_create_tokens", "duration_s")
    figures = ("inputTokens", "outputTokens", "cacheReadTokens", "cacheCreateTokens", "durationS")      # REN-330 (e)
    for x, p in zip(named, agents):
        if [k in x for k in figures] != [True] * 5 or [x.get(k) for k in figures] != [p.get(n) for n in names] \
                or x.get("cacheCreateTokens") is not None or x.get("inputTokens") != 10 or not isinstance(x.get("durationS"), (int, float)):
            problems.append("REN-330 (e): run-meta.json's phase %s holds %s, run_phases %s" % (
                p["name"], {k: x.get(k, "absent") for k in figures}, [p.get(n) for n in names]))
    if any(n not in cols for n in names) or any(n not in run for n in names):
        problems.append("REN-303 (c): run_phases has the columns %s, runs %s" % ([n for n in names if n in cols], [n for n in names if n in run]))
        return problems
    for p in agents:
        got = tuple(p[n] for n in names[:4])
        if got != (10, 50, 1200, None) or not isinstance(p["duration_s"], (int, float)) or p["duration_s"] < 0:
            problems.append("REN-303 (c): the phase %s holds %s and the duration %r, the log 10, 50, 1200 and no cache-create figure" % (p["name"], got, p["duration_s"]))
    for p in phases:
        if p["name"] == "write" and (any(p[n] is not None for n in names[:4]) or not isinstance(p["duration_s"], (int, float)) or p["model"]):
            problems.append("REN-303 (c): the write phase holds %s, model %r" % ([p[n] for n in names], p["model"]))
    n = len(agents)
    total = sum(p["duration_s"] for p in phases if isinstance(p["duration_s"], (int, float)))
    if tuple(run[k] for k in names[:4]) != (10 * n, 50 * n, 1200 * n, None) or not isinstance(run["duration_s"], (int, float)) \
            or abs(run["duration_s"] - total) > 0.01:
        problems.append("REN-303 (c): the run's entry holds %s, the %d phases' sums %s" % ([run[k] for k in names], n, [10 * n, 50 * n, 1200 * n, None, total]))
    return problems


def case_archive_inputs(s):
    """REN-203 (a), F1: after a stub sweep the archive holds every candidates-<phase>.jsonl the run folder had,
    candidates-open.jsonl as the filter got it, and ads.jsonl: one line per page text the stub's score phase read, with
    its url (the joblist-scored records' urls in their order), its text and when; not the Read of the playbook nor the
    file:// page; server.log's line with the counts. With a text tied to no url: kept with url null and named. With the
    log removed before the server reads it: no ads.jsonl, named, the run done. On the old code none is archived.
    REN-300 (d): with the log removed, server.log also says that the check for calls that reached for the dashboard was
    not made ("reach check not checked: run-<id>-score.jsonl could not be read"; until then it read as no such call).
    REN-300 (b), F2 (POSIX): the scratch's archive_run and merge_fingerprints on a made-up run folder whose
    result-zz.json, notes.md and lists/linked-co.txt are links to a made-up file outside it, whose result-hh.json is a
    second name (a hard link) of that file, and on one whose lists/ is a link to a folder outside: the archive holds
    the plain files alone, state/titles/ the plain list alone, the notes summary is not stored from the linked notes.md
    (and is from a plain one), the outside text is in none of them, the fingerprints are merged all the same, and
    server.log names each refused name and nothing of where it pointed (until REN-300 all were copied, text and all).
    REN-303 (b), the review: a run folder whose run-meta.json and run-meta.json.tmp are links to files outside it: the
    server's write leaves both outside files as they were and run-meta.json is a plain file with its phase (the first
    form of REN-303 wrote its text through the .tmp link).
    REN-459 (a), F (POSIX): a stub sweep whose last source phase leaves a link at candidates-zz.jsonl and a second name of an outside
    file at candidates-yy.jsonl, and whose filter phase a link at reposts.jsonl, a link to a folder in place of lists/ and
    of digest-section.md, and a link at each name the server writes after it (_LINKED_AFTER_FILTER), each to a made-up entry
    outside the run folder: the sweep ends done, every outside file is as it was, no plain file of the run folder, of its
    archive, of the digests or of the entries' dumps holds the outside text, and server.log names each name the server
    refused or removed (_LINKS_NAMED) and nothing of the outside folder; until REN-459 the outside lines stood in
    candidates-open.jsonl, in the archive and on an entry, and the server's writes went into the outside files."""
    problems = []
    s.ensure({})
    _server_commit_settled(s)
    head0 = s.git("rev-parse", "HEAD")
    rid = s.start_run({"kind": "sweep"})["id"]
    row = s.wait_run(rid)
    s.wait_archived(rid)
    if row["state"] != "done":
        problems.append("the sweep ended %s: %s" % (row["state"], row.get("summary")))
    arch = os.path.join(s.repo, "runs", "archive", str(rid))
    names = sorted(os.listdir(arch)) if os.path.isdir(arch) else []
    problems += _archive_run_data(s, rid, head0)         # REN-303 (a), (b), (c)
    never = [n for n in names if n in ("settled.json", "dedup.jsonl", "dedup.json", "fingerprints.json", "joblist.db",
                                        "joblist.jsonl", "entry.json") or n.startswith("titles-") or n.startswith("ads.jsonl.")]
    if never:                           # the review: no copy of the job list, the settled roles or the fingerprints
        problems.append("the archive holds %s" % never)
    for p in _source_phases(s)[:-1]:
        if not _archive_jsonl(s, rid, "candidates-%s.jsonl" % p):
            problems.append("no candidates-%s.jsonl with lines in the archive" % p)
    opened = _archive_jsonl(s, rid, "candidates-open.jsonl")
    copy = s.stub_text("candidates-open-%d.jsonl" % rid)
    if opened is None or [json.loads(l) for l in (copy or "").split("\n") if l.strip()] != opened:
        problems.append("candidates-open.jsonl in the archive is not the filter's: %s" % (opened and len(opened)))
    ads = _archive_jsonl(s, rid, "ads.jsonl")
    scored = (s.archive_file(rid, "scored.json") or {}).get("records") or []
    want = [r.get("url") for r in scored if r.get("scoredFrom") == "posting"]
    if ads is None or [a.get("url") for a in ads] != want or not all(
            "The stub's ad text for" in (a.get("text") or "") and a.get("at") for a in ads) or not want:
        problems.append("ads.jsonl: %s, expected the urls %s" % ([(a.get("url"), (a.get("text") or "")[:40]) for a in ads or []], want))
    if any("briefing" in (a.get("text") or "") or "local file" in (a.get("text") or "") for a in ads or []):
        problems.append("ads.jsonl holds the playbook's Read or the file:// page")
    log = s.server_log()
    if "run %d score ads.jsonl: %d page text(s) read, %d tied to a url, 0 to none, 1 off the web and 0 of a tab the " \
            "phase agent did not open left out" % (rid, len(want) + 1, len(want)) not in log:
        problems.append("server.log has no counts line for run %d's ads" % rid)
    for mode in ("untied", "gone") if os.name != "nt" else ("untied",):
        s.ensure({"JOBSCOUT_STUB_ADS": mode})
        r2 = s.start_run({"kind": "sweep"})["id"]
        row2 = s.wait_run(r2)
        s.wait_archived(r2)
        if row2["state"] != "done":
            problems.append("the %s sweep ended %s: %s" % (mode, row2["state"], row2.get("summary")))
        ads2 = _archive_jsonl(s, r2, "ads.jsonl")
        log = s.server_log()
        if mode == "untied" and ("A page text with no navigation" in log or not ads2 or ads2[-1].get("url") is not None
                                 or "tied to no url (kept with url null): read %d" % len(ads2) not in log
                                 or "1 of a tab the phase agent did not open left out" not in log
                                 or any("never opened" in (a.get("text") or "") for a in ads2)):
            problems.append("the untied text: %s" % [(a.get("url"), (a.get("text") or "")[:30]) for a in ads2 or []][-2:])
        if mode == "gone" and (ads2 is not None or "run %d score ads.jsonl: none, the phase agent's log could not be read" % r2 not in log):
            problems.append("with the log gone: ads.jsonl %s, server.log %s" % (
                ads2 is not None, "run %d score ads.jsonl: none" % r2 in log))
        if mode == "gone" and "reach check not checked: run-%d-score.jsonl could not be read" % r2 not in log:
            problems.append("with the log gone server.log does not say that the reach check was not made (REN-300 (d))")
    s.ensure({})
    if os.name == "nt":
        print("archive-inputs: the removed log is a POSIX part (an open file cannot be removed on Windows), skipped there")
    problems += _archive_links(s)                       # REN-300 (b)
    problems += _run_folder_links(s)                    # REN-459 (a)
    check(not problems, "; ".join(problems))
