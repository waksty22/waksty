"""Conservative inference over explicitly taught relations, never a new observation."""

from collections import defaultdict

from .object_learning import _require_known_object

# Proximity is symmetric and never transitive. Only an explicit pair
# supports distance, even if both endpoints are close to a third object.
DISTANCES = {"près de", "loin de"}
INVERSE = {
    "au-dessus de": "au-dessous de",
    "au-dessous de": "au-dessus de",
    **{relation: relation for relation in DISTANCES},
    "à gauche de": "à droite de",
    "à droite de": "à gauche de",
    "devant": "derrière",
    "derrière": "devant",
}


def relative_position(db, owner, first, second, direction):
    """Return a path length only for a consistent, grounded, single-axis order."""
    if direction not in INVERSE:
        raise ValueError("Unknown axis")
    _, left = _require_known_object(db, owner, first)
    _, right = _require_known_object(db, owner, second)
    if direction in DISTANCES:
        predicates = {row[0] for row in db.execute(
            """SELECT DISTINCT predicate FROM world_relations
               WHERE user_id=? AND source_type IN ('taught','confirmed')
               AND predicate IN ('près de','loin de')
               AND ((subject_id=? AND object_id=?) OR (subject_id=? AND object_id=?))""",
            (owner, left, right, right, left),
        )}
        if len(predicates) != 1 or left == right:
            return {"relation": None, "steps": None,
                    "uncertain": left == right or len(predicates) > 1}
        return {"relation": predicates.pop(), "steps": 1, "uncertain": False}
    rows = db.execute(
        """
        SELECT subject_id, predicate, object_id FROM world_relations
        WHERE user_id=? AND source_type IN ('taught','confirmed')
        AND predicate IN (?,?) AND subject_id LIKE 'object:%' AND object_id LIKE 'object:%'
        LIMIT 513""",
        (owner, direction, INVERSE[direction]),
    ).fetchall()
    if len(rows) > 512 or left == right:
        return {"relation": None, "steps": None, "uncertain": True}
    edges = defaultdict(set)
    for a, p, b in rows:
        if p != direction:
            a, b = b, a
        edges[a].add(b)

    # Restrict to the connected evidence relevant to either endpoint.
    def reach(start):
        dist = {start: 0}
        queue = [start]
        for node in queue:
            for child in edges[node]:
                if child not in dist:
                    queue.append(child)
                    dist[child] = dist[node] + 1
        return dist

    forward, reverse = reach(left), reach(right)
    if right not in forward and left not in reverse:
        return {"relation": None, "steps": None, "uncertain": False}
    start, end, dist, predicate = (
        (left, right, forward, direction)
        if right in forward
        else (right, left, reverse, INVERSE[direction])
    )
    # Kahn's algorithm rejects contradictory chains including indirect cycles.
    incoming = defaultdict(int)
    for node in dist:
        for child in edges[node]:
            incoming[child] += 1
    queue = [node for node in dist if incoming[node] == 0]
    for node in queue:
        for child in edges[node]:
            incoming[child] -= 1
            if not incoming[child]:
                queue.append(child)
    if len(queue) != len(dist):
        return {"relation": None, "steps": None, "uncertain": True}
    # Verify a current visual association for every intermediary in one query.
    path = []
    node = end
    while node != start:
        node = min(k for k in dist if node in edges[k] and dist[k] + 1 == dist[node])
        if node != start:
            path.append(node)
    if path:
        marks = ",".join("?" for _ in path)
        grounded = db.execute(
            f"""
            SELECT COUNT(DISTINCT e.id) FROM world_entities e
            JOIN personal_vocabulary v ON v.user_id=e.user_id AND e.id='object:'||v.word
            JOIN word_visual_associations a ON a.user_id=v.user_id AND a.word=v.word
            JOIN sensory_observations s ON s.user_id=a.user_id AND s.observation_id=a.observation_id
            WHERE e.user_id=? AND e.entity_type='object' AND s.modality='vision'
            AND v.state IN ('recognized','understood','usable') AND e.id IN ({marks})""",
            (owner, *path),
        ).fetchone()[0]
        if grounded != len(path):
            return {"relation": None, "steps": None, "uncertain": True}
    return {"relation": predicate, "steps": dist[end], "uncertain": False}
