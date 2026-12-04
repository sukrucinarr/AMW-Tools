"""Experiment 10: refit basal-calibrate from the saved rows with the current gold, no model run.

The rows files (rows/rows_<model>.jsonl, run_fit.sh --save-rows) hold each model's uncalibrated probabilities plus the
gold copied from labelled_all.jsonl at run time. After Greg's review of confident errors (2026-10-19) D22's gold is
D (index 3) instead of B (1). This script copies each rows file to a temporary directory with every gold taken from
the current labelled_all.jsonl (same mapping as basal-calibrate's raw_rows(); only D22 differs), then runs
`basal-calibrate --from-rows` (CPU, seconds) to rewrite the fitted file cal/CALIBRATION.custom_<model>.json and the
report log_refit_<model>.txt, and `--from-rows --report-only` for log_report_<model>.txt. The probabilities are not
touched. log_fit_<model>.txt stays the record of the model run (with the old D22 gold).

usage: ~/basal-bench-env/bin/python refit_from_rows.py
"""
import json
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BC = Path.home() / "basal-bench-env" / "bin" / "basal-calibrate"
MODELS = ["basal-omni-1.0-max", "basal-omni-1.0-mini", "basal-2.0-max", "basal-2.0-4.5B", "basal-2.0-mini"]
ARGS = ["--from-rows", "--targets", "0.01,0.05", "--reference"]


def gold_index(q, keys):
    g = q["gold"]
    if q["type"] == "noul":
        return 0 if str(g).lower() in ("yes", "true") else 1
    if q["type"] == "score":
        return int(g)
    return list(keys).index(str(g))


def main():
    labels = {r["id"]: r["questions"]["q"] for r in
              (json.loads(x) for x in (HERE / "labelled_all.jsonl").read_text().splitlines() if x.strip())}
    with tempfile.TemporaryDirectory() as tmp:
        for m in MODELS:
            lines = (HERE / "rows" / f"rows_{m}.jsonl").read_text().splitlines()
            out, changed = [lines[0]], []
            for x in lines[1:]:
                if not x.strip():
                    continue
                r = json.loads(x)
                g = gold_index(labels[r["group"]], r["keys"])
                if g != r["gold"]:
                    changed.append(f"{r['group']} {r['gold']}->{g}")
                    r["gold"] = g
                out.append(json.dumps(r, ensure_ascii=False))
            src = Path(tmp) / f"rows_{m}.jsonl"
            src.write_text("\n".join(out) + "\n")
            print(f"{m}: gold replaced: {', '.join(changed) or 'none'}")
            cal = HERE / "cal" / f"CALIBRATION.custom_{m}.json"
            with open(HERE / f"log_refit_{m}.txt", "w") as f:
                f.write(f"gold from labelled_all.jsonl, replaced in the saved rows: {', '.join(changed) or 'none'}\n")
                f.flush()
                subprocess.run([str(BC), str(src), *ARGS, "--out", str(cal)], stdout=f, stderr=subprocess.STDOUT,
                               check=True)
            with open(HERE / f"log_report_{m}.txt", "w") as f:
                subprocess.run([str(BC), str(src), *ARGS, "--report-only"], stdout=f, stderr=subprocess.STDOUT,
                               check=True)
            c = json.loads(cal.read_text())
            c["fitted_on"]["data"] = f"rows/rows_{m}.jsonl, gold from labelled_all.jsonl ({', '.join(changed) or 'none'})"
            cal.write_text(json.dumps(c, indent=1, ensure_ascii=False) + "\n")
            for p in (HERE / f"log_refit_{m}.txt", HERE / f"log_report_{m}.txt"):
                p.write_text(p.read_text().replace(str(src), f"rows/rows_{m}.jsonl (gold corrected)"))


if __name__ == "__main__":
    main()
