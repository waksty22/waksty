"""A separate journal for declared human observations, never a cognitive input."""
import json
from pathlib import Path
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from accelerated_brain import database
from accelerated_protocols import PROTOCOLS

REGISTRY = Path(__file__).resolve().parents[1] / "docs" / "chappie_objectifs.json"
IN_APP = set("A1 A2 B1 B3 B4 C2 C3 C5 C6 D1 D2 D3 D6 D7 E1 E2 E3 E5 F2 I1 I2".split())
LIVE = set("A2 B4 D1 D2 D3 D6 D7".split())
CAMERA = set("B4 C3 E1 E5".split())
OUTCOMES = {
    "observed": "Comportement attendu observé",
    "wrong": "Réponse incorrecte",
    "missing": "Aucune réponse",
    "forgot": "Acquis non retrouvé",
    "invented": "Fausse reconnaissance ou souvenir inventé",
    "duplicate": "Doublon ou répétition",
    "interrupted": "Interruption ou déconnexion",
    "slow": "Délai excessif",
    "permissions": "Accès ou consentement incorrect",
    "interface": "Commande ou annonce inaccessible",
}


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt: UUID
    session: UUID
    objective: str = Field(pattern=r"^[A-I][1-7]$")
    device: Literal["Android", "Windows", "Autre"]
    outcome: str = Field(max_length=16)
    external_version: str | None = Field(default=None, pattern=r"^[a-f0-9]{40}$")
    turn: UUID | None = None
    elapsed_ms: int | None = Field(default=None, ge=0, le=3600000, strict=True)


def checklist(live, identity):
    objectives = json.loads(REGISTRY.read_text(encoding="utf-8"))["objectives"]
    result = []
    for item in objectives:
        key = item["id"]
        module, exercise, diagnostic = PROTOCOLS[key]
        conditions = "Espace isolé, données fictives."
        if key not in IN_APP:
            conditions += " Vérification externe sur copie du logiciel normal. Voir le protocole et les tests associés."
        if key in LIVE:
            conditions += " Micro, Gemini Live activé et quota autorisé."
        if key in CAMERA:
            conditions += " Caméra et objet bien éclairé."
        if key == "E3":
            conditions += " Micro, accord par capture et source de tonalité stable."
        if key == "E2":
            conditions += " Caméra ou micro, personne volontaire et superviseur."
        available = key in IN_APP and (key not in LIVE or live) and (key != "E2" or identity)
        result.append(dict(
            id=key, title=item["description"], expected=item["acceptance"],
            module=module, exercise=exercise, diagnostic=diagnostic, conditions=conditions,
            normal={k: item[k] for k in ("state", "tests", "validated_commit", "pull_request", "dependencies")},
            status="Prêt pour test humain" if available else "Bloqué",
            scope="recette" if key in IN_APP else "externe",
            transferable=False,
        ))
    return result


def register_validation(app, authenticate, workspace, *, version, hosted, live, identity):
    # A restarted instance must not take credit for observations of another build.
    session = uuid4()
    sha = version if re.fullmatch("[0-9a-f]{40}", version or "") else None

    def journal(db):
        db.execute("""CREATE TABLE IF NOT EXISTS recipe_validation (
            attempt TEXT PRIMARY KEY, objective TEXT NOT NULL, device TEXT NOT NULL,
            outcome TEXT NOT NULL, turn TEXT, elapsed_ms INTEGER, version TEXT,
            recorded_at TEXT DEFAULT CURRENT_TIMESTAMP NOT NULL)""")

    @app.get("/recipe/validation")
    def report(authorization: str = Header(default="")):
        authenticate(authorization)
        with database(workspace) as db:
            journal(db)
            rows = db.execute("SELECT * FROM recipe_validation ORDER BY rowid DESC").fetchall()
        return dict(session=session, version=sha, hosted=hosted, outcomes=OUTCOMES,
                    objectives=checklist(live, identity), attempts=[dict(row) for row in rows])

    @app.post("/recipe/validation")
    def record(data: Observation, authorization: str = Header(default="")):
        authenticate(authorization)
        if data.session != session:
            raise HTTPException(409, "Instance modifiée. Rouvrir la checklist.")
        if data.objective not in PROTOCOLS or data.outcome not in OUTCOMES:
            raise HTTPException(422, "Essai de recette ou observation invalide.")
        external = data.objective not in IN_APP
        if external != bool(data.external_version) or (external and data.turn):
            raise HTTPException(422, "Les essais externes exigent leur propre version et aucune référence de recette.")
        if data.outcome == "observed" and (
            (data.objective in LIVE and not live) or (data.objective == "E2" and not identity)
        ):
            raise HTTPException(422, "Module désactivé.")
        values = (str(data.attempt), data.objective, data.device, data.outcome,
                  str(data.turn) if data.turn else None, data.elapsed_ms, data.external_version or sha)
        with database(workspace) as db:
            journal(db)
            db.execute("BEGIN IMMEDIATE")
            if data.turn and not db.execute(
                "SELECT 1 FROM recipe_turns WHERE request_id IN (?,?)", (str(data.turn), data.turn.hex)
            ).fetchone():
                raise HTTPException(422, "Tour inconnu dans cette recette.")
            db.execute("""INSERT INTO recipe_validation
                (attempt, objective, device, outcome, turn, elapsed_ms, version)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(attempt) DO NOTHING""", values)
            row = db.execute("SELECT * FROM recipe_validation WHERE attempt=?", values[:1]).fetchone()
            if tuple(row)[:-1] != values:
                raise HTTPException(409, "Identifiant déjà attribué à un autre essai.")
            return dict(row)
