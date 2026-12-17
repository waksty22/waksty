from scripts.summarize_live_timing import summarize


def test_logs_keep_signed_provider_offset_and_exclude_missing_or_blocked_audio():
    prefix = ("synthetic-private [LIVE AUDIO PHASES] input_to_end_ms=890.1 "
              "end_to_first_pcm_ms=-50.0 end_to_provider_complete_ms=56.0 "
              "decision_after_complete_ms=100.0 ")
    no_audio = prefix + "first_ws_send_ms=unavailable end_to_first_ws_send_ms=unavailable gate="
    lines = [prefix + f"first_ws_send_ms={i}.0 end_to_first_ws_send_ms={156+i}.0 gate=True"
             for i in range(1, 21)]
    report = summarize(lines + [
        no_audio + "False", no_audio + "True", lines[0].replace("157.0", "800.0"),
        "[LIVE AUDIO PHASES] malformed private transcript",
        "[GEMINI LIVE TURN PHASE] phase=sauvegarde_conversation_seconds=1.20",
        "[GEMINI LIVE TIMING] attente_setup_complete_seconds=0.20 total_initialisation_seconds=1.05",
    ])
    assert report["released"]["end_to_first_ws_send_ms"] == {"n": 20, "p50": 166, "p95": 175}
    assert report["released"]["end_to_first_pcm_ms"]["p50"] == -50
    assert report["all_phases"]["sauvegarde_conversation_ms"]["p50"] == 1200
    assert report["all_phases"]["total_initialisation_ms"]["p95"] == 1050
    assert (report["blocked"], report["without_audio"], report["invalid"]) == (1, 1, 2)
    assert "private" not in str(report)
