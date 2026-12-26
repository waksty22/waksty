"""Loss of an acknowledgement must not trigger a replay of the lesson."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest

from .test_accelerated_conversation import env, client, PATH, ORIGIN
from .test_accelerated_timing import connect, metrics
from .test_accelerated_december import ws, decide_live, say
from accelerated_brain import database, Conflict, converse


def test_recover_lost_ack_and_exclude_chat(env):
    metrics.clear()
    url = "/recipe/voice-receipt/"
    with client(env, stream=connect, live_turn_limit=None) as api:
        with api.websocket_connect(PATH, headers=ORIGIN) as wire:
            wire.send_json(
                dict(
                    token=env["CHAPPIE_API_TOKEN"],
                    consent=True,
                    immediate=True,
                    receipts=True,
                )
            )
            turn = wire.receive_json()["turn_id"]
            assert api.get(url + turn).status_code == 404
            wire.send_text("start")
            wire.send_bytes(bytes(6400))
            wire.send_text("end")
            assert len(wire.receive_bytes()) == 2400
            # Deliberately discard the completion packet after the DB commit.
            assert (
                api.get(
                    url + turn, headers={"Authorization": "Bearer wrong"}
                ).status_code
                == 401
            )
        with ThreadPoolExecutor(4) as pool:
            receipts = list(pool.map(lambda _: api.get(url + turn), range(6)))
        for response in receipts:
            assert response.headers["cache-control"] == "no-store"
            body = response.json()
            assert (
                body["turn_id"] == turn
                and "Salène" in body["reply"]
                and body["learned"]
            )
        assert len(api.get("/recipe/history").json()["messages"]) == 2
        with api.websocket_connect(PATH, headers=ORIGIN) as wire:
            wire.send_json(
                dict(token=env["CHAPPIE_API_TOKEN"], consent=True, receipts=True)
            )
            incomplete = wire.receive_json()["turn_id"]
            assert incomplete != turn
            wire.send_text("start")
        assert api.get(url + incomplete).status_code == 404
        assert api.get(url + turn).json() == body


def test_replay_survives_memory_change(ws):
    key = uuid4().hex

    def ask(text):
        return decide_live(ws, key, text, False, None, False, immediate=True)

    prior = ask("Que signifie lorâne ?")
    say(ws, "Lorâne désigne un petit sablier.")
    assert ask("Que signifie lorâne ?")["reply"] == prior["reply"]
    with pytest.raises(Conflict):
        ask("Que signifie trino ?")
    with database(ws) as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM recipe_turns WHERE channel='voice'"
            ).fetchone()[0]
            == 1
        )
    from .test_accelerated_archive import client_at

    chat = uuid4().hex
    converse(ws, chat, "Bonjour.")
    with client_at(ws) as api:
        assert api.get("/recipe/voice-receipt/" + chat).status_code == 404
