"""Generate all numeric tables from aligned raw traces, using only the standard library."""
from pathlib import Path
from statistics import mean, median
import sys

from . import (boundaries, certificates, ceilings, check_proofs, clusters, continuous,
               locomo, locomo_dense, metrics, qa_report, sensitivity, stress, windows)
from .artifacts import sources, check_manifest
from .protocol import all_at

BASE = ("Summary", "BM25", "TurnBM25", "StemBM25", "MiniLM", "Witness")
ABLATE = ("v0", "NoStem", "NoDistinct", "Uniform", "NoRetention",
          "SessionPool", "TurnSum", "TurnMax", "Witness")


def table(columns, values):
    def line(items):
        if len(items) != len(columns):
            raise ValueError("table width")
        return "| " + " | ".join(map(str, items)) + " |"
    return "\n".join([line(columns), line(["---"]*len(columns)), *map(line, values)])


def dev_check(root, rows):
    dev = [r for r in rows if r["split"] == "dev"]
    a, b = [metrics.load(path) for path in list(sources(root))[-2:]]
    for r, v, g in zip(dev, a, b, strict=True):
        if any(x[k] != r[k] for x in (v, g) for k in ("id", "group", "split", "gold", "tagged")):
            raise ValueError("dev alignment")
        if (v["ranks"]["v0"] != r["results"]["v0"]["rank"] or
                g["ranks"]["True/1.0/0.5"] != r["results"]["Witness"]["rank"]):
            raise ValueError("dev rank drift")
    def score(m):
        return [sum(all_at(r["ranks"][m], r["gold"], k) for r in b) for k in (5,10,1)]
    methods = [m for m in b[0]["ranks"] if m != "StemBM25"]
    winner = max(methods, key=score)
    if len(dev) != 91 or len(methods) != 18 or winner != "True/1.0/0.5":
        raise ValueError("grid selection")
    return table(["Stem / exponent / retention", "All@5", "All@10", "All@1"],
                 [[m, *score(m)] for m in b[0]["ranks"]])


def sections(root):
    check_manifest(root)
    rows = metrics.read(root)
    held = [r for r in rows if r["split"] == "held"]
    dev = dev_check(root, rows)
    tags = [r for r in held if r["tagged"]]
    other = locomo.verify(root/"locomo.jsonl")
    dialogue = clusters.report(other)
    l = locomo.report(other)["all"]
    l["MiniLM"] = locomo_dense.summary(locomo_dense.verify(root))
    stats = {m: metrics.stats(held,m) for m in rows[0]["results"]}
    long = {m: metrics.stats(rows,m) for m in stats}
    certs = certificates.verify(root)
    bounds = boundaries.verify(root, certs)
    checks = ceilings.verify(root, certs)
    proof = check_proofs.verify(root)
    grid = sensitivity.verify(root, certs)
    cont = continuous.verify(root, certs, grid)
    perturbed = stress.summarize(stress.verify(root))
    scans = windows.summarize(windows.verify(root))
    results = {}
    for methods, title in [(BASE, "Retrieval"), (ABLATE, "Ablation")]:
        results[title] = table(
            ["Method", "Held All@3", "Held All@5", "Held All@10", "All@5 /470",
             "LoCoMo @3", "LoCoMo @5", "LoCoMo @10"],
            [[m, stats[m]["all3"], stats[m]["all5"], stats[m]["all10"], long[m]["all5"],
              l[m]["all3"], l[m]["all5"], l[m]["all10"]] for m in methods])
    results["Paired"] = table(
        ["Reference", "Witness wins", "Ties", "Losses", "Exact p", "Any@5", f"Tag@5 /{len(tags)}"],
        [[m, p["wins"], p["ties"], p["losses"], f"{p['p']:.6g}", stats[m]["any5"], stats[m]["tag5"]]
         for m in BASE for p in [metrics.test_pair(held,m)]])
    groups = {g: [r for r in held if r["group"] == g] for g in sorted({r["group"] for r in held})}
    results["Groups"] = table(["Held group", "n", *BASE],
                              [[g,len(rs),*[metrics.stats(rs,m)["all5"] for m in BASE]]
                               for g,rs in groups.items()])
    tokens = mean(sum(r["sizes"]) for r in held)
    serialize = median(r["full_serial_ns"] for r in held)/1e6
    results["Cost"] = table(
        ["Method", "Mean tokens", "8,192", "16,384", "Build p50 ms", "Build p95 ms",
         "Query p50 ms", "Query p95 ms", "Print p50 ms"],
        [["Full", f"{tokens:.1f}", "—", "—", "—", "—", "—", "—", f"{serialize:.4f}"]] +
        [[m, f"{s['tokens']:.1f}", s["b8192"], s["b16384"],
          *[f"{s[k]:.4f}" for k in ("build","build95","query","query95")], "—"]
         for m in BASE for s in [stats[m]]])
    results["Diagnosis"] = table(
        ["Dataset", "Hits", "Capacity", "Dominated", "Joint", "Recoverable", "Unknown", "Oracle bound"],
        [[source, *[s[k] for k in ("success","capacity","dominated","joint","recoverable","unknown")],
          s["success"]+s["recoverable"]+s["unknown"]] for source,s in proof.items()])
    summary = certificates.summarize(certs)
    results["Stability"] = table(
        ["Source", "Stable / n", "Stable hits", "Active stable / n", "Active stable hits",
         "Float set diffs", "H + test p50 ms", "Boundary p50 ms"],
        [[source, f"{s['stable']}/{s['n']}", s["stable_hit"], f"{s['active_stable']}/{s['active']}",
          s["active_stable_hits"], s["disagreements"],
          *[f"{median(r['ns'] for r in seq if r['source']==source)/1e6:.4f}" for seq in (certs,bounds)]]
         for source,s in summary.items()])
    shifts = boundaries.summarize(bounds)
    results["Boundary"] = table(
        ["Source", "1%", "10%", "25%", "50%", "100%", "Attained", "Median infimum"],
        [[source,*[s["by_"+str(n)+"pct"] for n in (1,10,25,50,100)],s["attained"],f"{s['median']:.6f}"]
         for source,s in shifts.items()])
    results["Families"] = table(
        ["Source", "Ends", "11 p", "101 p", "Concave", "Proven p-invariant gap", "Gain", "Loss"],
        [[source,s["endpoints"],s["grid11"],s["grid101"],s["full"],
          sum(r["source"]==source and "unresolved" not in r["depth_counts"] for r in cont),
          s["gain"],s["loss"]] for source,s in sensitivity.summary(grid).items()])
    results["Stress"] = table(
        ["Method", "Base All@5", "Exact change", "Exact All@5", "Punctuation change", "Punctuation All@5"],
        [[m,v["base"]["all5"],v["duplicate"]["change"],v["duplicate"]["all5"],
          v["punctuation"]["change"],v["punctuation"]["all5"]] for m,v in perturbed.items()])
    for name in qa_report.names():
        cases = qa_report.validate(root, name, rows)
        eligible = [case for case,r in zip(cases,rows,strict=True) if r["split"] == "held"]
        agg = qa_report.summarize(cases)
        results["Reader "+name] = table(
            ["Ordering", "Held F1", "Held EM", "All F1", "All EM"],
            [[m,f"{s['f1']:.5f}",s["exact"],f"{agg[m]['f1']:.5f}",agg[m]["exact"]]
             for m,s in qa_report.summarize(eligible).items()])
    results["Windows"] = table(
        ["Context", "F1", "EM /96", "Windows", "WordPiece positions"],
        [[m,f"{s['f1']:.5f}",s["exact"],s["windows"],s["tokens"]] for m,s in scans.items()])
    results["Dialogue"] = table(
        ["Index", "n", "Witness", "StemBM25", "Wins", "Losses", "Net", "Omit group micro Δ pp"],
        [[v["sample"],v["n"],v["witness"],v["stem"],v["wins"],v["losses"],v["delta"],f"{v['loo_micro_pp']:.4f}"]
         for v in dialogue["by_dialogue"]])
    results["Cluster test"] = table(
        ["Weight", "Δ pp", "Min leave-one-out", "Max leave-one-out", "Flip p"],
        [[m,f"{dialogue[m+'_pp']:.4f}",*[f"{v:.4f}" for v in dialogue["loo_"+m+"_pp"]],
          dialogue[m+"_flip"]["p_two_sided"]] for m in ("micro","macro")])
    labels = {c["id"]:c for c in checks if c["source"] == "LongMemEval"}
    discord = []
    for r in held:
        a,b = [r["results"][m]["rank"][:5] for m in ("Witness","StemBM25")]
        if all_at(a,r["gold"],5) == all_at(b,r["gold"],5):
            continue
        reason = labels.get(r["id"], {"cause": "hit"})
        discord.append([r["id"],r["group"],r["gold"],a,b,reason["cause"],reason.get("cap","—")])
    results["Cases"] = table(["ID", "Type", "Gold", "Witness", "StemBM25", "Witness status", "Cap"],discord)
    results["Labels"] = table(
        ["Scope", "n", "Same labels", "Nonempty different", "Empty tags", "Full hits"],
        [[key, len(sub), sum(r["gold"]==r["tagged"] for r in sub),
          sum(bool(r["tagged"]) and r["tagged"]!=r["gold"] for r in sub),
          sum(not r["tagged"] for r in sub), sum(set(r["gold"]) <= set(range(len(r["sizes"]))) for r in sub)]
         for key,sub in (("held",held),("all",rows))])
    results["Development"] = dev
    return results


def render(root):
    header = """# Session evidence and reader diagnostics

Generated by memeval.report. Entries are question counts unless labeled otherwise.
LongMemEval-S has 379 held questions and 470 eligible overall. LoCoMo has 1,527
eligible questions in ten dialogues. All@k requires every labeled session.
Full retains all sessions by construction. Any@5 and Tag@5 in Paired belong to the
reference row. Only the held StemBM25 comparison was the primary test.

Cost uses held data, separate cl100k_base blocks, whole-session admission and
wall-clock timings. Print means string serialization only. MiniLM reuses turn vectors.
Active requires more than five positive candidates and at least one support above one.
Boundary counts use the smallest feasible mixture, including the tie convention.
Families counts changed sets. Gain and Loss compare the first switching cap with the
frozen method. Oracle bounds permit a different label-informed curve per question.
Stress uses 470 questions. EM counts exact forced spans. Reader F1 is a fraction.
Windows uses one shared extractive reader and exhaustive scans on a stratified panel.
Cases list all primary discordances by zero-based session position.
"""
    return header + "".join(f"\n## {name}\n\n{data}\n" for name,data in sections(root).items())


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    output = render(dest)
    with (dest/"TABLES.md").open("x", encoding="utf-8", newline="\n") as f:
        f.write(output)
    print(dest/"TABLES.md")
