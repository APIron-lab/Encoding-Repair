#!/usr/bin/env python3
"""Run the 86-case synthetic corpus against v1 and v2 cores.

v1 takes a mojibake *string*: the corpus raw bytes are decoded as
latin1 (the classic mojibake path). Two v1 configurations are scored:
oracle (target = the case's true encoding) and default (utf-8).
v2 takes the base64 bytes directly in auto mode.
Writes a JSON report and prints a per-path summary.
"""
import base64
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.encoding_repair import EncodingRepairRequest, repair_encoding
from core.encoding_repair_v2 import EncodingRepairRequestV2, repair_encoding_v2

TRUE_ENCODING = {
    "A-cp932": "cp932",
    "A-eucjp": "euc_jp",
    "A-iso2022jp": "iso2022_jp",
    "B-utf8": "utf-8",
    "C-ascii": "utf-8",
    "D-latin1": "latin1",
}


def main(corpus_path, out_path):
    cases = [json.loads(l) for l in Path(corpus_path).read_text().splitlines() if l.strip()]
    stats = defaultdict(lambda: defaultdict(lambda: [0, 0]))  # path -> impl -> [ok, total]
    failures = []
    for case in cases:
        raw = base64.b64decode(case["raw_bytes_base64"])
        original = case["original"]
        path = case["path"]
        mojibake = raw.decode("latin1")

        results = {}
        r = repair_encoding(EncodingRepairRequest(
            text=mojibake, assume_current_encoding="latin1",
            target_encoding=TRUE_ENCODING[path]))
        results["v1_oracle"] = r["result"]["fixed_text"]
        r = repair_encoding(EncodingRepairRequest(text=mojibake))
        results["v1_default"] = r["result"]["fixed_text"]
        resp = repair_encoding_v2(EncodingRepairRequestV2(
            mode="auto", raw_bytes_base64=case["raw_bytes_base64"]))
        results["v2_auto"] = resp.result.fixed_text

        for impl, text in results.items():
            ok = text == original
            stats[path][impl][0] += int(ok)
            stats[path][impl][1] += 1
            if not ok and impl == "v2_auto":
                failures.append({"case_id": case["case_id"], "path": path,
                                 "expected": original, "got": text})
    report = {"total_cases": len(cases),
              "per_path": {p: {i: {"ok": v[0], "total": v[1]}
                               for i, v in impls.items()}
                           for p, impls in sorted(stats.items())},
              "v2_failures": failures}
    Path(out_path).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    for path, impls in sorted(stats.items()):
        line = " | ".join("%s %d/%d" % (i, v[0], v[1]) for i, v in sorted(impls.items()))
        print("%-14s %s" % (path, line))
    totals = defaultdict(lambda: [0, 0])
    for impls in stats.values():
        for i, v in impls.items():
            totals[i][0] += v[0]
            totals[i][1] += v[1]
    print("TOTAL          " + " | ".join(
        "%s %d/%d" % (i, v[0], v[1]) for i, v in sorted(totals.items())))
    print("v2 failures:", len(failures))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
