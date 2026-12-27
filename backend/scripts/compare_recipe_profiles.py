"""Depuis le dépôt, lancer avec Python 3.11 et les dépendances de recette.
Compare uniquement les mécanismes ciblés. Aucune connexion au réseau.
"""

from pathlib import Path
import json
import math
import os
import sqlite3
import struct
import subprocess
import sys
import tempfile
import zipfile

NORMAL = "be08f43aafbb70f06e5d81649d5fcace8e3e4c18"


def exercise(profile, sha):
    sys.path[:0] = [
        str(Path("backend").resolve()),
        str(Path("backend/scripts").resolve()),
    ]
    from learning.language import init_language_tables, record_confirmed_turn_learning
    from learning.sensory import init_sensory_tables
    from learning.tones import teach_tone, recognize_tone
    from cognition.shared_brain import get_shared_brain_snapshot

    text = "limoro désigne un étui tissé"
    tone = lambda hz: struct.pack(
        "<4000h",
        *(int(8000 * math.sin(math.tau * hz * i / 16000)) for i in range(4000)),
    )
    ws = Path.cwd() / "lesson"
    path = ws / "recipe.sqlite3"
    if profile == "recette":
        from accelerated_recipe_workspace import initialize_workspace
        from accelerated_recipe_environment import build_environment
        from accelerated_recipe_api import create_recipe_app
        from fastapi.testclient import TestClient

        initialize_workspace(ws)
        env = build_environment(ws, {})
        env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
        with TestClient(create_recipe_app(env, None)) as client:
            client.headers["authorization"] = "Bearer " + env["CHAPPIE_API_TOKEN"]
            response = client.post(
                "/recipe/chat",
                json={
                    "message": text,
                    "request_id": "a8342726-eba6-4f20-8bea-7b202d789f88",
                    "immediate": True,
                },
            )
            assert response.json()["personal_learning"]
            headers = {
                "Content-Type": "application/octet-stream",
                "X-Recipe-Consent": "yes",
                "X-Recipe-Tone": "tilaro",
            }
            assert client.post(
                "/recipe/tones/teach", headers=headers, content=tone(523)
            ).json()["learned"]
    else:
        ws.mkdir()
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        init_language_tables(db)
        init_sensory_tables(db)
        with db:
            record_confirmed_turn_learning(
                db, "creator", text, evidence="Déclaration synthétique"
            )
            teach_tone(
                db, "creator", tone(523), 16000, "tilaro", "Essai isolé", approved=True
            )
        db.close()
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        word = dict(
            db.execute(
                "SELECT word, meaning, state FROM personal_vocabulary WHERE user_id='creator' AND word='limoro'"
            ).fetchone()
        )
        matches = [
            recognize_tone(db, owner, tone(hz), 16000)["candidate"]
            for owner, hz in (("creator", 525), ("creator", 680), ("other", 523))
        ]
        snapshot = get_shared_brain_snapshot(db, "creator")
        assert "tilaro" in json.dumps(snapshot)
        assert "tilaro" not in json.dumps(get_shared_brain_snapshot(db, "other"))
    assert matches == ["tilaro", None, None]
    # Separate clean stores and explicit prerequisite states for the mechanism comparison.
    from learning.language import record_heard_word, advance_word
    from learning.sensory import record_observation, associate_word_with_observation
    from learning.shape_memory import teach_shape, recognize_shape
    from learning.object_learning import (
        init_object_learning_tables,
        teach_object_property,
        compare_known_objects,
    )
    from world.world_model import (
        init_world_tables,
        upsert_world_entity,
        add_world_relation,
        get_entity_relations,
    )
    from memory.episodic_memory import (
        init_memory_tables,
        save_episodic_memory,
        search_episodic_memories,
    )
    from learning.causal_learning import (
        init_causal_learning_tables,
        record_observation as evidence,
        list_causal_learning, propose_hypothesis, plan_experiment, evaluate_experiment,
    )
    from cognition.development import (
        init_development_tables,
        record_affective_snapshot,
        suggested_initiative,
    )

    db = sqlite3.connect("comparison.db")
    db.row_factory = sqlite3.Row
    for init in [
        init_language_tables,
        init_sensory_tables,
        init_world_tables,
        init_object_learning_tables,
        init_memory_tables,
        init_causal_learning_tables,
        init_development_tables,
    ]:
        init(db)
    owner = "creator"
    face = ["11000000"] * 4 + ["11111111"] * 2 + ["11000011"] * 2
    for word_name, colour in [("veloro", "sable"), ("mopire", "corail")]:
        record_heard_word(db, owner, word_name)
        advance_word(db, owner, word_name, "imitated")
        obs = record_observation(db, owner, "vision", word_name, "supervised_object")
        associate_word_with_observation(
            db, owner, word_name, obs["observation_id"], "Exemple supervisé"
        )
        upsert_world_entity(
            db,
            owner,
            "object:" + word_name,
            "object",
            {"label": word_name},
            "confirmed",
        )
        teach_object_property(
            db, owner, word_name, "couleur", colour, evidence="Contrôle isolé"
        )
    teach_shape(db, owner, "veloro", face, "Contour synthétique", approved=True)
    add_world_relation(
        db,
        owner,
        "object:veloro",
        "object:mopire",
        relation_type="devant",
        source_type="taught",
    )
    save_episodic_memory(
        db,
        owner,
        "La balise tarovile est verte",
        category="lesson",
        source_type="taught",
    )
    evidence(db, owner, "Rotation fictive", "Trait déplacé", source_type="taught")
    for n in range(3):
        record_affective_snapshot(db, owner, {"curiosity": 60 + n, "fear": 10})
    sequences = Path("backend/learning/ordered_concepts.py").exists()
    if sequences:
        from learning import ordered_concepts, conversation_intents
        ordered_concepts.init(db)
        lesson=conversation_intents.parse("Les balises : vala, terme, jivo")
        for index in range(2):
            stage=ordered_concepts.learn(db,owner,lesson.subject,lesson.values,str(index),
                                         approved=True,accelerated=profile=="recette")
            if index==0:
                assert stage==("usable" if profile=="recette" else "heard")
    extended = Path("backend/learning/spatial_order.py").exists()
    if extended:
        from learning.sound_events import sound_event
        from learning.spatial_order import relative_position, INVERSE
        from learning.volunteer_features import descriptor, resemblance
        from tests.test_sound_events import transient
        import numpy as np

        sound_event(db,owner,transient(),16000,label="murovi",evidence="synthetic",approved=True)
        label = "deliro"
        record_heard_word(db,owner,label)
        advance_word(db,owner,label,"imitated")
        sample=record_observation(db,owner,"vision",label,"supervised_object")
        associate_word_with_observation(db,owner,label,sample["observation_id"],"Validation synthétique")
        upsert_world_entity(db,owner,"object:"+label,"object",{"label":label},"confirmed")
        add_world_relation(db,owner,"object:deliro","object:mopire",relation_type="derrière",source_type="taught")
        if "près de" in INVERSE:
            for a,b in (("veloro","mopire"),("mopire","deliro")):
                for predicate in ("au-dessus de","près de"):
                    add_world_relation(db,owner,"object:"+a,"object:"+b,relation_type=predicate,source_type="taught")
    db.commit()
    db.close()
    with sqlite3.connect("file:comparison.db?mode=rw", uri=True) as db:
        db.row_factory = sqlite3.Row
        outline = recognize_shape(db, owner, face)["candidate"]
        assert (
            outline == "veloro"
            and recognize_shape(db, "other", face)["candidate"] is None
        )
        inverted = recognize_shape(db, owner, [s[::-1] for s in face[::-1]])[
            "candidate"
        ]
        prop = compare_known_objects(db, owner, "veloro", "mopire")
        assert "sable" in str(prop) and "corail" in str(prop)
        assert any(
            r["predicate"] == "devant"
            for r in get_entity_relations(db, owner, "object:mopire")
        )
        assert not get_entity_relations(db, "other", "object:mopire")
        recall = search_episodic_memories(db, owner, "tarovile")[0]
        assert recall["source_type"] == "taught" and not search_episodic_memories(
            db, "other", "tarovile"
        )
        proposal = suggested_initiative(db, owner)
        assert (
            proposal["question"]["topic"] == "Rotation fictive"
            and proposal["read_only"]
        )
        assert not suggested_initiative(db, "other")["question"]
        extra = None
        if extended:
            event=sound_event(db,owner,transient(.72,160,seed=95),16000,approved=True)
            assert event["candidate"]=="murovi" and not event["learned"]
            assert not sound_event(db,"other",transient(),16000,approved=True)["candidate"]
            order=relative_position(db,owner,"veloro","deliro","devant")
            assert order == {"relation":"devant","steps":2,"uncertain":False}
            # Exercise feature extraction only, without enrolling a person.
            def sound(frequency,gain):
                t=np.arange(32000)/16000
                signal=sum(np.sin(math.tau*frequency*k*t) for k in (1,3,4,10,13,18))
                return descriptor("voice",(gain*signal).astype("<i2").tobytes())
            score=resemblance("voice",[sound(125,1800)],sound(125,1100))
            assert score=="similar"
            extra={"event_after_restart":event["candidate"],"taught_order":order,
                   "synthetic_audio_features":score}
            if sequences:
                seq=ordered_concepts.recall(db,owner,"balise")
                assert seq.state=="usable" and seq.neighbor("terme",1)=="jivo"
                assert not ordered_concepts.recall(db,"other","balise")
                extra["sequence_after_restart"]=list(seq.members)
            if "près de" in INVERSE:
                height=relative_position(db,owner,"deliro","veloro","au-dessus de")
                assert height == {"relation":"au-dessous de","steps":2,"uncertain":False}
                assert relative_position(db,owner,"mopire","veloro","loin de")["relation"]=="près de"
                assert not relative_position(db,owner,"veloro","deliro","près de")["relation"]
                extra.update(vertical=height, distance="direct_pair_only")
    # Work in the same reopened comparison database and under both owner IDs.
    # Do this after observing the spontaneous question so the new experiment
    # cannot serve as a prompt for the earlier initiative.
    with sqlite3.connect("file:comparison.db?mode=rw", uri=True) as db:
        db.row_factory = sqlite3.Row
        before = list_causal_learning(db, owner)
        assert not before["hypotheses"] and not before["experiments"]
        obs, = before["observations"]
        assert obs["source_type"] == "taught" and obs["outcome"] == "Trait déplacé"
        hypothesis = propose_hypothesis(
            db, owner, obs["id"], "La rotation déplace le trait", obs["outcome"]
        )
        def plan(user, approved):
            return plan_experiment(
                db, user, hypothesis["id"], "simulation",
                "Simuler une rotation", obs["outcome"], supervisor_approved=approved,
            )

        for user, approved in ((owner, False), ("other", True)):
            try:
                plan(user, approved)
            except ValueError:
                continue
            raise AssertionError("Une permission ou un propriétaire a été ignoré")
        for evaluation, result in (("supported", "Trait déplacé"), ("contradicted", "Trait fixe")):
            trial = plan(owner, True)
            evaluate_experiment(db, owner, trial["id"], result, evaluation)
    with sqlite3.connect("file:comparison.db?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        assert not any(list_causal_learning(db, "other").values())
        after = list_causal_learning(db, owner)
        assert after["observations"] == before["observations"]
        assert len(after["experiments"]) == 2
        updated, = after["hypotheses"]
        assert updated["status"] == "uncertain" and updated["evidence_count"] == 2
        causal = {"source": obs["source_type"], "mixed_results": updated["status"],
                  "trials": len(after["experiments"]), "private": True}
    if Path("backend/learning/grounded_conditions.py").exists():
        from learning import dialogue_plan, grounded_conditions
        # The condition uses the already consolidated order and two taught spatial links.
        with sqlite3.connect("file:comparison.db?mode=rw", uri=True) as db:
            db.row_factory = sqlite3.Row
            for line in ("Quand le signal sonne, si vala vient avant jivo, le loquet tourne.",
                         "Quand le loquet tourne, si veloro est devant deliro, la grille coulisse."):
                assert grounded_conditions.lesson(db, owner, line, approved=True)[1]
        with sqlite3.connect("file:comparison.db?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            query = "Que se passe-t-il ensuite quand le signal sonne ?"
            result = dialogue_plan.infer(db, owner, query)
            assert result["path"] == ["le signal sonne","le loquet tourne","la grille coulisse"]
            assert len(result["premises"]) == 2
            assert dialogue_plan.infer(db, "other", query)["status"] == "unknown"
            extra["conditional_inference"] = result
            if Path("backend/learning/sequence_questions.py").exists():
                question = "Quelle balise vient juste avant celle qui précède jivo ?"
                route = dialogue_plan.infer(db, owner, question)
                assert route["positions"] == [2,1,0] and route["member"] == "vala"
                assert dialogue_plan.infer(db,"other",question)["status"] == "unknown"
                extra["reverse_navigation"] = route
    print(
        json.dumps(
            {
                "profile": profile,
                "causality": causal,
                "extended": extra,
                "sha": sha,
                "word": word,
                "tone": matches,
                "snapshot_isolated": True,
                "outline": outline,
                "rotated_half_turn": inverted,
                "properties_and_direction": True,
                "recalled_after_reopen": recall["content"],
                "tendency": proposal["disposition"]["tendency"],
                "proposal": proposal["question"]["source_kind"],
                "supervised": proposal["requires_supervisor_approval"],
            },
            ensure_ascii=False,
        )
    )


def compare(normal=NORMAL, *, bundle=None, candidate=None):
    results = []
    if bundle is None:
        candidate = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    for profile, sha in [("normal", normal), ("recette", candidate)]:
        with tempfile.TemporaryDirectory() as root:
            if bundle is not None:
                import re
                if not re.fullmatch("[0-9a-f]{40}", sha):
                    raise ValueError("Invalid bundle revision")
                archive = bundle / (sha + ".zip")
            else:
                archive = Path(root) / "code.zip"
                subprocess.run(
                    ["git", "archive", "--format=zip", "-o", str(archive), sha, "backend"],
                    check=True,
                )
            with zipfile.ZipFile(archive) as source:
                source.extractall(root)
            environment = {
                k: v
                for k, v in os.environ.items()
                if k in {"PATH", "SystemRoot", "WINDIR", "LANG"}
            }
            environment.update(
                PYTHON_DOTENV_DISABLED="1",
                CHAPPIE_STORAGE_BACKEND="sqlite",
                CHAPPIE_DATA_DIR=root,
            )
            result = subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    "-X",
                    "utf8",
                    str(Path(__file__).resolve()),
                    profile,
                    sha,
                ],
                cwd=root,
                env=environment,
                encoding="utf-8",
            )
            results.append(json.loads(result))
    first, second = results
    assert first["word"]["meaning"] == second["word"]["meaning"] == "un étui tissé"
    assert first["word"]["state"] != "usable" and second["word"]["state"] == "usable"
    for key in [
        "causality",
        "outline",
        "tone",
        "properties_and_direction",
        "recalled_after_reopen",
        "tendency",
        "proposal",
        "supervised",
    ]:
        assert first[key] == second[key]
    if normal != NORMAL:
        assert first["extended"] is not None and first["extended"] == second["extended"]
        assert first["rotated_half_turn"] == second["rotated_half_turn"] == "veloro"
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        compare()
    elif len(sys.argv)==3 and sys.argv[1]=="--normal":
        import re
        if not re.fullmatch("[0-9a-f]{40}",sys.argv[2]):
            raise SystemExit("SHA Git complet requis.")
        compare(sys.argv[2])
    else:
        if (
            len(sys.argv) != 3
            or sys.argv[1] not in {"normal", "recette"}
            or (Path.cwd() / "lesson").exists()
        ):
            raise SystemExit("Exécution interne réservée à un dossier vierge")
        exercise(sys.argv[1], sys.argv[2])
