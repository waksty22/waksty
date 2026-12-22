"""Single bounded Gemini Live turn, with the same brain gate as continuous speech, read-only."""
import io
import asyncio
import wave

INPUT_RATE = 16000
OUTPUT_RATE = 24000
MAX_INPUT = INPUT_RATE * 2 * 6
MAX_OUTPUT = OUTPUT_RATE * 2 * 12


def wav_bytes(pcm: bytes) -> bytes:
    if not pcm or len(pcm) % 2 or len(pcm) > MAX_OUTPUT:
        raise ValueError("Invalid Live audio response")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(OUTPUT_RATE)
        file.writeframes(pcm)
    return stream.getvalue()


async def collect_live_pcm(session, types, pcm: bytes) -> bytes:
    await session.send_realtime_input(audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))
    await session.send_realtime_input(audio_stream_end=True)
    data = bytearray()
    completed = False
    async for message in session.receive():
        content = message.server_content
        if content and content.interrupted:
            raise ValueError("Interrupted Live turn")
        chunk = message.data
        if chunk:
            if len(data) + len(chunk) > MAX_OUTPUT:
                raise ValueError("Live response exceeded local cap")
            data.extend(chunk)
        if content and content.turn_complete:
            completed = True
            break
    if not completed:
        raise ValueError("Live session closed before its response completed")
    return bytes(data)


def make_gemini_live_turn(api_key: str, model: str):
    """Lazy client creation: no provider contact until a confirmed turn."""
    if not api_key or not model.strip():
        raise ValueError("A separate Live key and model are required")

    async def turn(pcm: bytes, workspace) -> bytes:
        from google.genai import types
        from accelerated_stream import brain_directed_answer, connect_gemini
        from accelerated_brain import read_only_reply

        class Output:
            def __init__(self):
                self.data = bytearray()

            async def send_bytes(self, chunk):
                self.data.extend(chunk)

        async def decide(heard, visual, reformulation=None, *, preview=False):
            # Re-evaluate the final transcription. No lesson or history write
            # is allowed in the legacy six-second diagnostic.
            return await asyncio.to_thread(read_only_reply, workspace, heard, visual, reformulation)

        sink = Output()
        async with connect_gemini(api_key, model)({}) as session:
            await session.send_realtime_input(activity_start=types.ActivityStart())
            for offset in range(0, len(pcm), 16384):
                await session.send_realtime_input(
                    audio=types.Blob(data=pcm[offset:offset+16384], mime_type="audio/pcm;rate=16000")
                )
            await session.send_realtime_input(activity_end=types.ActivityEnd())
            _, spoken = await brain_directed_answer(sink, session, {}, decide)
            if not spoken:
                raise ValueError("Unverified audio")
        return bytes(sink.data)

    turn.brain_directed = True
    return turn
