"""Half-duplex Live session. Only explicit, bounded activity reaches the provider."""

import asyncio
import json
import logging
import re
import unicodedata
import secrets
from contextlib import AsyncExitStack, asynccontextmanager
from time import perf_counter
from urllib.parse import urlsplit

from accelerated_timing import measure
from accelerated_brain import context, converse, decide_live, incomplete_utterance, provider_context
from accelerated_live_turn import MAX_INPUT, MAX_OUTPUT
from accelerated_visual_recipe import perceive, silhouette, UnusableSilhouette, spoken_object_label
from fastapi import WebSocket, WebSocketDisconnect

_LOG = logging.getLogger("uvicorn.error")


def connect_gemini(key, model):
    @asynccontextmanager
    async def connect(memory):
        from google import genai
        from google.genai import types

        options = types.HttpOptions(
            api_version="v1beta",
            base_url="https://generativelanguage.googleapis.com",
            retry_options=types.HttpRetryOptions(attempts=1),
        )
        config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            max_output_tokens=350,
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=True
                )
            ),
            tools=[{"function_declarations": [{
                "name": "reponse_de_chappie",
                "behavior": "BLOCKING",
                "description": "Obtenir du cerveau la réponse à prononcer, une fois à chaque tour.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"vision": {"type": "BOOLEAN", "description": (
                        "La question porte sur l'image actuellement montrée ou sur la capacité de voir. "
                        "Ne propose aucun nom d'objet." )},
                    "reformulation": {"type": "STRING", "description": (
                        "Reformulation fidèle de la demande entendue, sans réponse, sans fait ajouté, "
                        "sans nom déduit de la caméra. Conserve les mots enseignés exactement.")}},
                    "required": ["vision"],
                },
            }]}],
            system_instruction=(
                "Tu incarnes uniquement la voix de Chappie. Pour absolument chaque tour, "
                "même un bonjour, appelle reponse_de_chappie avant de parler. Ne donne pas ta "
                "propre réponse, ne nomme rien dans l'image, et n'ajoute pas d'explications. "
                "Prononce mot pour mot le champ texte de la réponse du cerveau. "
                "Si le texte est vide, ne parle pas."
            ),
        )
        async with (
            genai.Client(
                api_key=key, vertexai=False, http_options=options
            ).aio as client,
            client.live.connect(model=model, config=config) as session,
        ):
            yield session

    # This adapter only receives the final grounded script through the tool.
    connect.requires_context = False
    connect.brain_directed = True
    return connect


async def capture(ws, session, image, control=None):
    from google.genai import types

    await session.send_realtime_input(activity_start=types.ActivityStart())
    if image:
        await session.send_realtime_input(
            video=types.Blob(data=image, mime_type="image/jpeg")
        )
    count = 0
    while True:
        event = await ws.receive()
        if event["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        if control and await control(event.get("text")):
            continue
        if event.get("text") == "input-limit" and count == MAX_INPUT:
            return False
        if event.get("text") == "end" and count >= 3200:
            await session.send_realtime_input(activity_end=types.ActivityEnd())
            return True
        data = event.get("bytes")
        if (
            not data
            or len(data) % 2
            or len(data) > 16384
            or count + len(data) > MAX_INPUT
        ):
            raise ValueError("Invalid input")
        count += len(data)
        await session.send_realtime_input(
            audio=types.Blob(data=data, mime_type="audio/pcm;rate=16000")
        )


async def answer(ws, session, metrics):
    ended = perf_counter()
    total = 0
    heard = said = ""
    async for msg in session.receive():
        content = msg.server_content
        if not content:
            continue
        if content.interrupted:
            raise ValueError("Interrupted")
        heard += getattr(content.input_transcription, "text", "") or ""
        said += getattr(content.output_transcription, "text", "") or ""
        if max(len(heard), len(said)) > 4000:
            raise ValueError("Transcript too long")
        pcm = msg.data
        if pcm:
            if not total:
                metrics["first_pcm_ms"] = round((perf_counter() - ended) * 1000, 1)
            total += len(pcm)
            if total > MAX_OUTPUT or len(pcm) % 2:
                raise ValueError("Audio too long")
            await ws.send_bytes(pcm)
        if content.turn_complete and total:
            return heard.strip(), said.strip()
    raise ValueError("Incomplete turn")


def _speech_tokens(text):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold())


def _fragment(current, incoming):
    # Some transcripts repeat a cumulative prefix on the final event.
    # Do not strip arbitrary suffixes: repeated words can be meaningful.
    if len(current.strip()) >= 8 and incoming.startswith(current):
        return incoming
    return current + incoming


async def brain_directed_answer(ws, session, metrics, decide, recovery=None):
    """Only play audio that renders the brain's exact approved answer."""
    from google.genai import types

    ended = perf_counter()
    audio = bytearray()
    heard = said = ""
    receipt = None
    called = False
    approved = None
    script_at = None
    early_audio = False
    input_pending = False
    output_pending = False
    output_sealed = False
    sealed = False
    async for msg in session.receive():
        content = msg.server_content
        if content:
            if content.interrupted:
                raise ValueError("Interrupted")
            # The SDK may omit finished entirely. Once it explicitly reports
            # an unfinished segment, turn_complete alone cannot seal that lesson.
            finished = getattr(content.input_transcription, "finished", None)
            if finished is not None:
                sealed = finished is True
                input_pending = not sealed
            elif sealed and getattr(content.input_transcription, "text", ""):
                # A previous final marker cannot authorize the next fragment.
                sealed = False
                input_pending = True
            rendered = getattr(content.output_transcription, "finished", None)
            if rendered is not None:
                output_sealed = rendered is True
                output_pending = not output_sealed
            elif output_sealed and getattr(content.output_transcription, "text", ""):
                # A trailing segment needs its own seal, even if the concatenated
                # words happen to match what the brain requested.
                output_sealed = False
                output_pending = True
            if getattr(content.input_transcription, "text", "") or finished is True:
                metrics["transcription_ms"] = round((perf_counter() - ended) * 1000, 1)
            heard = _fragment(heard, getattr(content.input_transcription, "text", "") or "")
            said += getattr(content.output_transcription, "text", "") or ""
            if max(len(heard), len(said)) > 4000:
                raise ValueError("Transcript too long")
        if msg.data:
            if script_at is not None and not audio:
                metrics["provider_pcm_ms"] = round((perf_counter() - script_at) * 1000, 1)
            early_audio |= approved is None
            if len(audio) + len(msg.data) > MAX_OUTPUT or len(msg.data) % 2:
                raise ValueError("Invalid synthesized audio")
            audio.extend(msg.data)
        tool = getattr(msg, "tool_call", None)
        if tool:
            calls = tool.function_calls or []
            if called or len(calls) != 1:
                raise ValueError("Unexpected brain call")
            call = calls[0]
            args = call.args or {}
            if (not call.id or call.name != "reponse_de_chappie"
                    or not {"vision"} <= set(args) <= {"vision", "reformulation"}
                    or type(args["vision"]) is not bool
                    or ("reformulation" in args and (not isinstance(args["reformulation"], str)
                        or len(args["reformulation"]) > 4000))):
                raise ValueError("Unexpected brain arguments")
            called = True
            if heard.strip():
                approved = await decide(heard.strip(), args["vision"], args.get("reformulation"), preview=True)
            script_at = perf_counter()
            await session.send_tool_response(function_responses=types.FunctionResponse(
                id=call.id, name=call.name,
                response={"texte": approved["reply"] if approved else ""},
            ))
        if content and content.turn_complete:
            # Input transcripts and tool calls are delivered independently.
            # Only commit the transcript assembled for this response; the
            # earlier tool reply is provisional and never writes a lesson.
            input_pending = input_pending or incomplete_utterance(heard)
            if heard.strip() and not input_pending:
                if called:
                    receipt = await decide(heard.strip(), args["vision"], args.get("reformulation"))
                elif sealed:
                    # No script was requested. Only an explicitly sealed utterance can
                    # be recovered locally. Never release the provider's unsolicited PCM.
                    receipt = await decide(heard.strip(), False)
                    receipt = {**receipt, "local_recovery": True}
            same_reply = bool(approved and receipt and approved["reply"] == receipt["reply"])
            # A complete output transcript can accompany a zero-filled PCM
            # buffer. Such a turn still needs the written/local fallback.
            silent = bool(audio) and not audio.strip(b"\0")
            spoken = bool(
                same_reply and audio and not silent and not early_audio and not output_pending and
                _speech_tokens(said) == _speech_tokens(receipt["reply"])
            )
            if not spoken:
                reason = (
                    "incomplete_input" if input_pending else
                    "no_brain_reply" if receipt is None else
                    "missing_tool_recovered" if not called else
                    "provider_spoke_before_script" if early_audio else
                    "late_input_or_changed_answer" if not same_reply else
                    "provider_no_audio" if not audio else
                    "provider_partial_output" if output_pending else
                    "provider_no_output_transcript" if not said.strip() else
                    "provider_silent_audio" if silent else
                    "provider_words_differ"
                )
                if receipt:
                    receipt = {**receipt, "audio_reason": reason}
                elif recovery is not None:
                    # Only the initiating client can elect to edit its transcript.
                    # Never log, replay or feed this draft to the next decision.
                    reason = ("missing_input" if not heard.strip() else
                              "incomplete_input" if input_pending else "unconfirmed_input")
                    recovery["reason"] = reason
                    if 0 < len(heard.strip()) <= 1000:
                        recovery["draft"] = heard.strip()
                _LOG.info("Chappie recipe voice not played: %s tool_called=%s input_chars=%d output_chars=%d audio_bytes=%d", reason, called, len(heard.strip()), len(said.strip()), len(audio))
            if spoken:
                metrics["first_pcm_ms"] = round((perf_counter() - ended) * 1000, 1)
                for pos in range(0, len(audio), 4800):
                    await ws.send_bytes(bytes(audio[pos:pos + 4800]))
            return receipt, spoken
    if recovery is not None:
        # An orderly provider EOF is not a turn seal. Discard its audio and
        # provisional decision. Only the originating client may edit the draft.
        recovery["reason"] = "provider_ended"
        if 0 < len(heard.strip()) <= 1000:
            recovery["draft"] = heard.strip()
        return None, False
    raise ValueError("Incomplete turn")


async def interruptible_answer(ws, session, metrics, control=None, *, decide=None):
    recovery = {}
    task = (brain_directed_answer(ws, session, metrics, decide, recovery)
            if decide else answer(ws, session, metrics))
    response = asyncio.create_task(task)
    async def wait_for_stop():
        while True:
            event = await ws.receive()
            if event["type"] == "websocket.disconnect" or not control:
                return
            if not await control(event.get("text")):
                return

    cancelled = asyncio.create_task(wait_for_stop())
    try:
        done, _ = await asyncio.wait(
            (response, cancelled), return_when=asyncio.FIRST_COMPLETED
        )
        if cancelled in done:
            raise WebSocketDisconnect()
        result = response.result()
        if decide and result[0] is None and recovery:
            return {"uncommitted": recovery}, False
        return result
    finally:
        for task in (response, cancelled):
            task.cancel()
        await asyncio.gather(response, cancelled, return_exceptions=True)


def _available(remaining):
    count = remaining()
    return count is None or count > 0


async def bridge(ws, workspace, connect, remaining, spend, *, continuous_eyes=False, immediate=False, receipts=False):
    from google.genai import types

    session = previous = None
    eyes_on = False
    last_frame_at = 0.0
    latest_anchor = None
    local_frames = []
    recording = multiview = False
    camera_active_at_turn = False
    brain_directed = getattr(connect, "brain_directed", False) is True
    async with AsyncExitStack() as stack:
        async def opening_context(metrics):
            if getattr(connect, "requires_context", True) is False:
                return {}
            return provider_context(await asyncio.to_thread(measure, metrics, "context_", context, workspace))

        async def open_session(memory):
            nonlocal session, previous
            await stack.aclose()
            session = await stack.enter_async_context(connect(memory))
            previous = memory

        async def control(signal):
            nonlocal eyes_on, latest_anchor, previous, last_frame_at, camera_active_at_turn
            if not continuous_eyes:
                return False
            if signal == "eyes-off":
                eyes_on = camera_active_at_turn = False
                latest_anchor = previous = None
                local_frames.clear()
                last_frame_at = 0.0
                return True
            if signal == "local-missing" and recording and brain_directed:
                # The preview froze. Never substitute an older periodic JPEG.
                latest_anchor = None
                local_frames.clear()
                eyes_on = True
                return True
            if signal == "local-view" and recording and brain_directed:
                raw = await asyncio.wait_for(ws.receive_bytes(), 3)
                if (len(raw) < 2 or not (8 <= raw[0] <= 192 and 8 <= raw[1] <= 192)
                        or len(raw) != 2 + raw[0]*raw[1]*4):
                    raise ValueError("Invalid local view")
                if len(local_frames) >= (3 if multiview else 1):
                    raise ValueError("Excessive local views")
                local_frames.append((perf_counter(), raw))
                return True
            if signal != "eyes":
                return False
            # The live camera and its small local descriptor are from the same
            # frame. Neither raw payload is retained in the workspace.
            photo = await asyncio.wait_for(ws.receive_bytes(), 3)
            anchor = await asyncio.wait_for(ws.receive_bytes(), 3)
            if (not photo.startswith(b"\xff\xd8") or not photo.endswith(b"\xff\xd9")
                    or len(photo) > 150000 or not 2 <= len(anchor) <= 2 + 192 * 192 * 4):
                raise ValueError("Invalid live frame")
            now = perf_counter()
            if now - last_frame_at < 1.0:
                return True
            last_frame_at = now
            eyes_on = True
            latest_anchor = anchor
            if session is None:
                async with asyncio.timeout(12):
                    await open_session(await opening_context({}))
            await session.send_realtime_input(video=types.Blob(data=photo, mime_type="image/jpeg"))
            return True

        while _available(remaining):
            turn_id = secrets.token_hex(16)
            await ws.send_json({"type":"ready", "remaining":remaining(),
                                **({"turn_id":turn_id} if receipts else {})})
            while True:
                start = await asyncio.wait_for(ws.receive_text(), 300 if remaining() is None else 30)
                if not await control(start):
                    break
            local_frames.clear()
            multiview = continuous_eyes and brain_directed and start == "start-views"
            if multiview:
                start = "start"
            if start not in ("start", "start-with-photo", "teach", "teach-with-photo"):
                raise ValueError("Expected speech")
            teaching = start in ("teach", "teach-with-photo")
            camera_active_at_turn = eyes_on
            async with asyncio.timeout(18):
                image = None
                outline = None
                frame = None
                if start in ("start-with-photo", "teach-with-photo"):
                    image = await ws.receive_bytes()
                    if not (
                        image.startswith(b"\xff\xd8")
                        and image.endswith(b"\xff\xd9")
                        and len(image) <= 150000
                    ):
                        raise ValueError("Invalid photo")
                    if teaching:
                        frame = await ws.receive_bytes()
                        if not 2 <= len(frame) <= 2 + 192 * 192 * 4:
                            raise ValueError("Invalid teaching frame")
                        try:
                            outline = silhouette(frame[2:], frame[0], frame[1])
                        except UnusableSilhouette:
                            pass
                started = perf_counter()
                # Keep the timing schema stable for consumers when the opening
                # prompt is skipped. No SQLite operation ran in that phase.
                metrics = {f"context_{stage}_ms": 0.0 for stage in
                           ("read", "write", "transaction", "non_sql")}
                # A retained voice socket consumes no new opening prompt. Both
                # cognitive decisions still read the current database for each turn.
                reuse = session is not None and (eyes_on or (brain_directed and previous is not None))
                if reuse:
                    memory = previous
                else:
                    memory = await opening_context(metrics)
                metrics.update({
                    "context_ms": round((perf_counter() - started) * 1000, 1),
                    "connect_ms": 0,
                })
                spend()
                # With live eyes on, retain the provider socket carrying the
                # current image stream. Closing the camera clears this context
                # before the next audio-only turn.
                if session is None or (not eyes_on and (previous is None or not brain_directed and previous != memory)):
                    started = perf_counter()
                    await open_session(memory)
                    metrics["connect_ms"] = round((perf_counter() - started) * 1000, 1)
                started = perf_counter()
                recording = True
                try:
                    complete = await capture(ws, session, image, control)
                finally:
                    recording = False
                if not complete:
                    local_frames.clear()
                    # Never synthesize or teach a partial utterance. Do not retry
                    # paid input. Retire this provider session and its context.
                    await stack.aclose()
                    session = previous = latest_anchor = None
                    last_frame_at = 0.0
                    await ws.send_json({"type": "input-limit", "remaining": remaining()})
                    continue
                metrics["capture_bridge_ms"] = round((perf_counter() - started) * 1000, 1)
            # Camera frames may arrive during speech. Pin the freshest accepted
            # one now, never from a later provider/tool callback.
            camera_active_at_turn = eyes_on or bool(local_frames)
            at_end = perf_counter()
            captured_at, latest = local_frames[-1] if local_frames else (last_frame_at, latest_anchor)
            anchor_at_end = latest if camera_active_at_turn and at_end - captured_at <= 3 else None
            frozen = tuple(raw for stamp, raw in local_frames[:-1] if at_end - stamp <= 6)
            local_frames.clear()
            if brain_directed:
                usable_frame = (frame or anchor_at_end) if (image or camera_active_at_turn) else None
                # Only this frozen frame may be reused across provisional and
                # final decisions. Cognitive reads always run again.
                captured_with_camera = bool(image) or camera_active_at_turn
                cache = {}

                def analyze(index, raw):
                    if index not in cache:
                        started = perf_counter()
                        try:
                            cache[index] = perceive(raw[2:], raw[0], raw[1])
                        except UnusableSilhouette as exc:
                            cache[index] = exc.reason
                        metrics["perception_ms"] = round(metrics.get("perception_ms", 0) +
                                                         (perf_counter()-started)*1000, 1)
                    if isinstance(cache[index], str):
                        raise UnusableSilhouette(cache[index])
                    return cache[index]

                def perception():
                    return analyze(-1, usable_frame)

                def perspectives():
                    return [analyze(i, raw) for i, raw in enumerate(frozen)]

                async def decide(heard, visual_question, reformulation=None, *, preview=False):
                    started = perf_counter()
                    result = await asyncio.to_thread(
                        measure, metrics, "preview_" if preview else "decision_",
                        decide_live, workspace, turn_id, heard, visual_question,
                        usable_frame, captured_with_camera, teaching, perspectives=perspectives if frozen else None,
                        previous_frame=frozen[0] if frozen else None,
                        reformulation=reformulation, live_preview=preview, perception=perception, immediate=immediate,
                    )
                    metrics["preview_ms" if preview else "storage_ms"] = round((perf_counter() - started) * 1000, 1)
                    return result

                recovery = {}
                async with asyncio.timeout(18):
                    receipt, spoken = await interruptible_answer(
                        ws, session, metrics, control, decide=decide)
                if receipt and "uncommitted" in receipt:
                    recovery = receipt["uncommitted"]
                    receipt = None
                if recovery.get("reason") == "provider_ended":
                    session = previous = None
                saved = receipt is not None and receipt.get("saved", True)
                metrics["completion_ms"] = round((perf_counter()-at_end)*1000,1)
                vision = receipt.get("vision") if receipt else None
                if vision is not None:
                    vision["frame_age_ms"] = round((at_end-captured_at)*1000) if latest else None
                reason = receipt.get("audio_reason") if receipt else recovery.get("reason", "no_brain_reply")
                if receipt and not saved:
                    reason = "brain_declined"
                _LOG.info("Recipe turn=%s audio=%s vision=%s learned=%s", turn_id,
                          reason or "verified", vision, bool(receipt and receipt["personal_learning"]))
                await ws.send_json({
                    "vision": vision, "audio_reason": reason, "review_draft": recovery.get("draft"),
                    "local_reply": receipt["reply"] if receipt and (not spoken or not saved) else None,
                    "type": "complete", "turn_id": turn_id, "saved": saved, "spoken": spoken,
                    "learned": bool(receipt and receipt["personal_learning"]),
                    "visual_learned": bool(receipt and receipt["visual_learned"]),
                    "remaining": remaining(), "metrics": metrics,
                })
                continue
            async with asyncio.timeout(18):
                user, reply = await interruptible_answer(ws, session, metrics, control)
            saved = bool(user and reply)
            visual_lesson = None
            if saved:
                label = spoken_object_label(user) if (outline or camera_active_at_turn) else None
                if label and not outline and camera_active_at_turn and anchor_at_end:
                    try:
                        outline = silhouette(anchor_at_end[2:], anchor_at_end[0], anchor_at_end[1])
                    except UnusableSilhouette:
                        pass
                if label and outline:
                    visual_lesson = (label, outline)
                # With the camera on, an explicit naming statement itself is
                # the user's teaching act. Ordinary chat is not an acquisition.
                teaching = teaching or bool(label) or user.casefold().startswith(("retiens que ", "garde en mémoire que "))
                started = perf_counter()
                await asyncio.to_thread(
                    converse, workspace, turn_id, user, live_reply=reply,
                    teach_message=teaching, visual_lesson=visual_lesson
                )
                metrics["storage_ms"] = round((perf_counter() - started) * 1000, 1)
                memory["recent"] = (
                    memory["recent"]
                    + [
                        {"role": "user", "content": user[:500]},
                        {"role": "assistant", "content": reply[:500]},
                    ]
                )[-8:]
            previous = memory if saved and (eyes_on or anchor_at_end is None) else None
            await ws.send_json(
                {
                    "type": "complete", "turn_id": turn_id,
                    "saved": saved,
                    "learned": saved and teaching,
                    "visual_learned": visual_lesson is not None,
                    "remaining": remaining(),
                    "metrics": metrics,
                }
            )


def register_stream(app, workspace, token, connect, lock, remaining, spend):
    @app.websocket("/recipe/live/session")
    async def live(ws: WebSocket):
        try:
            origin = urlsplit(ws.headers.get("origin", ""))
            if (
                not connect
                or not origin.netloc
                or origin.netloc != ws.headers.get("host")
                or origin.scheme not in ("http", "https")
                or (
                    origin.scheme == "http"
                    and origin.hostname not in ("127.0.0.1", "localhost")
                )
            ):
                await ws.close(code=1008)
                return
            await ws.accept()
            raw = await asyncio.wait_for(ws.receive_text(), 5)
            if len(raw) > 4096:
                raise ValueError("Invalid authorization")
            auth = json.loads(raw)
            if (
                not isinstance(auth, dict)
                or auth.get("consent") is not True
                or not isinstance(auth.get("token"), str)
                or not secrets.compare_digest(auth["token"].encode(), token.encode())
                or not _available(remaining)
            ):
                await ws.close(code=1008)
                return
            # A browser can reconnect before the previous provider socket has
            # finished closing. Wait briefly without spending a turn or
            # opening a second session. Busy is distinct from invalid consent.
            try:
                async with asyncio.timeout(0.6):
                    await lock.acquire()
            except TimeoutError:
                await ws.close(code=1013)
                return
            try:
                if not _available(remaining):
                    await ws.close(code=1008)
                    return
                async with asyncio.timeout(None if remaining() is None else 150):
                    await bridge(
                        ws, workspace, connect, remaining, spend,
                        continuous_eyes=auth.get("continuous_eyes") is True,
                        immediate=auth.get("immediate") is True,
                        receipts=auth.get("receipts") is True,
                    )
            finally:
                lock.release()
            await ws.close()
        except WebSocketDisconnect:
            return
        except Exception:  # noqa: BLE001 - shield provider and credential details
            # Provider failures, credentials and transcripts never enter diagnostics.
            try:
                await ws.close(code=1011)
            except (RuntimeError, WebSocketDisconnect):
                pass
