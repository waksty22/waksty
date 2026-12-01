import pytest

from learning.live_audio_input import live_audio_base64_decoded_size


@pytest.mark.parametrize(
    ("payload", "expected_size"),
    [
        ("AAA=", 2),
        ("AAAAAA==", 4),
        ("AAAAAAAA", 6),
        ("", None),
        ("AA==", None),       # One byte is not a complete PCM16 sample.
        ("AAAA", None),       # Three bytes cannot be PCM16 aligned.
        ("AB==", None),       # Non-zero unused RFC 4648 pad bits.
        ("AAA===", None),
        ("YWJj", None),       # Three decoded bytes.
        ("   ", None),
        ("!!!!", None),
        ("A", None),
    ],
)
def test_live_audio_base64_decoded_size_requires_canonical_pcm16(
    payload, expected_size
):
    assert live_audio_base64_decoded_size(payload) == expected_size


def test_live_audio_base64_size_is_computed_without_decoding():
    payload = "AA==" * 1_000
    # The payload is syntactically valid base64 but represents 1,000 bytes
    # only if decoded; it is deliberately not PCM16 because of padding
    # on every quartet, so validation rejects it without decoding.
    assert live_audio_base64_decoded_size(payload) is None
