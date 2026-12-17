"""Read one version's server log on stdin. Emit only allowlisted timing aggregates."""
from collections import defaultdict
import json
import math
import re
import sys


FIELDS = ("input_to_end_ms", "end_to_first_pcm_ms", "end_to_provider_complete_ms",
          "decision_after_complete_ms", "first_ws_send_ms", "end_to_first_ws_send_ms")
TURN = re.compile(r"\[LIVE AUDIO PHASES\] " + " ".join(
    field + r"=(unavailable|-?[0-9]{1,10}\.[0-9])" for field in FIELDS
) + r" gate=(True|False)\s*$")
PHASE = re.compile(
    r"\[GEMINI LIVE (?:TIMING|TURN PHASE)\] (?:phase=)?"
    r"(preparation_identite|vocabulaire_et_cerveau|connexion_gemini|preparation_setup|"
    r"attente_setup_complete|turn_complete_to_ready|transcript_et_sensory_persistence|"
    r"apprentissage_confirme|controle_vocabulaire|sauvegarde_conversation|doute_memoire_apres_audio)"
    r"_seconds=([0-9]{1,8}\.[0-9]{2})(?: total_initialisation_seconds=([0-9]{1,8}\.[0-9]{2}))?\s*$"
)


def summarize(lines):
    # Separate aggregates avoid pairing two interleaved users by line order.
    phases, released = defaultdict(list), defaultdict(list)
    blocked = without_audio = invalid = 0
    for line in lines:
        if "[LIVE AUDIO PHASES]" in line:
            turn = TURN.search(line)
            if not turn:
                invalid += 1
                continue
            values = [None if x == "unavailable" else float(x) for x in turn.groups()[:-1]]
            _, pcm, complete, decision, send, total = values
            if (any(v is not None and v < 0 for i, v in enumerate(values) if i != 1)
                    or complete is None or decision is None
                    or (pcm is not None and pcm > complete)
                    or (send is None) != (total is None)
                    or (total is not None and (turn.groups()[-1] == "False" or pcm is None
                                               or abs(total - complete - decision - send) > 0.21))):
                invalid += 1
            elif turn.groups()[-1] == "False":
                blocked += 1
            elif total is None:
                without_audio += 1
            else:
                for key, value in zip(FIELDS, values):
                    if value is not None:
                        released[key].append(value)
        elif match := PHASE.search(line):
            phases[match[1] + "_ms"].append(round(float(match[2]) * 1000, 1))
            if match[3]:
                phases["total_initialisation_ms"].append(round(float(match[3]) * 1000, 1))

    def stats(series):
        ordered = sorted(series)
        n = len(ordered)
        return {"n": n, "p50": ordered[math.ceil(0.5 * n) - 1], "p95": ordered[math.ceil(0.95 * n) - 1]}

    return {"released": {key: stats(series) for key, series in released.items()},
            "all_phases": {key: stats(series) for key, series in phases.items()},
            "blocked": blocked, "without_audio": without_audio, "invalid": invalid}


if __name__ == "__main__":
    print(json.dumps(summarize(sys.stdin), sort_keys=True))
