"""Compare two synthetic Live benchmark reports without network access."""
import argparse
import json
import math
from pathlib import Path


def compare(local, remote):
    n = local["samples"]
    if type(n) is not int or not 1 <= n <= 100:
        raise ValueError("Invalid sample count")
    for report in (local, remote):
        if any(type(report[k]) is not int for k in ("samples", "cycles", "messages")):
            raise ValueError("Invalid workload counters")
        if (report["samples"], report["cycles"], report["messages"]) != (n, 2*n, 4*n):
            raise ValueError("Workload or durability mismatch")
    for key in ("workload", "checks"):
        if local.get(key) != remote.get(key):
            raise ValueError("Scenario or cognitive results differ")
    result = {}
    metrics = ["startup_ms", "pcm_to_first_audio_ms"]
    extra = "chat_live_completion_ms"
    if (extra in local) != (extra in remote):
        raise ValueError("Completion metric missing from one report")
    if extra in local:
        metrics.append(extra)
    for metric in metrics:
        result[metric] = {}
        for quantile in ("p50", "p95"):
            a, b = local[metric][quantile], remote[metric][quantile]
            if any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in (a, b)):
                raise ValueError("Invalid latency")
            result[metric][quantile] = {
                "local_ms": a, "remote_ms": b,
                "remote_over_local": round(b/a, 3),
                "remote_minus_local_ms": round(b-a, 2),
            }
        for report in (local, remote):
            if report[metric]["p95"] < report[metric]["p50"]:
                raise ValueError("Invalid quantile order")
    return {"samples": n, "comparison": result,
            "equivalent_environment_verified": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("local", type=Path)
    parser.add_argument("remote", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(json.loads(args.local.read_text()),
                             json.loads(args.remote.read_text())), indent=2))
