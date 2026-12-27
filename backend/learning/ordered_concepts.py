"""Owner-scoped ordered collections. The caller owns consent and the transaction."""

from dataclasses import dataclass
import json
import re
import unicodedata


def clean(text):
    return " ".join(
        unicodedata.normalize("NFC", text).casefold().replace("’", "'").split()
    )


def topic_key(label):
    label = re.sub(r"^(?:(?:les|le|la|des|du|un|une) |l')", "", clean(label))
    head, _, tail = label.partition(" ")
    # Only the head varies in number. Never stem a member or a person's name.
    if len(head) > 3 and head.endswith("s"):
        head = head[:-1]
    return (head + " " + tail).strip()


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS concept_sequences (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, topic TEXT NOT NULL,
        title TEXT NOT NULL, members TEXT NOT NULL, source TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('heard','usable')),
        recorded_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(user_id,source))""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS sequence_lookup ON concept_sequences(user_id,topic,id)"
    )


@dataclass(frozen=True)
class Sequence:
    title: str
    members: tuple[str, ...]
    state: str

    def neighbor(self, item, offset):
        index = self.members.index(item) + offset
        return self.members[index] if 0 <= index < len(self.members) else None


def recall(db, owner, topic):
    row = db.execute(
        """SELECT title,members,state FROM concept_sequences
        WHERE user_id=? AND topic=? ORDER BY id DESC LIMIT 1""",
        (owner, topic_key(topic)),
    ).fetchone()
    return Sequence(row[0], tuple(json.loads(row[1])), row[2]) if row else None


def collections(db, owner):
    return [
        Sequence(row[0], tuple(json.loads(row[1])), row[2])
        for row in db.execute(
            """
        SELECT title,members,state FROM concept_sequences WHERE id IN (
          SELECT MAX(id) FROM concept_sequences WHERE user_id=? GROUP BY topic)
        AND state='usable' ORDER BY id DESC LIMIT 100""",
            (owner,),
        )
    ]


def learn(
    db,
    owner,
    title,
    members,
    source,
    *,
    approved=False,
    accelerated=False,
    previous=None,
):
    """Append a revision. A replay is not a second exposure. Corrections compare old values."""
    if approved is not True or not owner or not source or not 2 <= len(members) <= 32:
        raise ValueError("Invalid collection or approval")
    title = clean(title)
    items = tuple(clean(x) for x in members)
    if (
        len(title) > 100
        or not topic_key(title)
        or len(set(items)) != len(items)
        or any(
            not re.fullmatch(r"[^\W\d_]+(?:[ '-][^\W\d_]+)*", x)
            for x in (title, *items)
        )
        or any(len(x) > 60 for x in items)
    ):
        raise ValueError("Invalid collection")
    topic = topic_key(title)
    old = recall(db, owner, title)
    encoded = json.dumps(items, ensure_ascii=False)
    seen = db.execute(
        "SELECT topic,members FROM concept_sequences WHERE user_id=? AND source=?",
        (owner, source),
    ).fetchone()
    if seen:
        if (seen[0], seen[1]) != (topic, encoded):
            raise ValueError("Conflicting source")
        return "unchanged"
    if previous is not None and (not old or tuple(previous) != old.members):
        return "conflict"
    if old and old.members != items and previous is None:
        return "conflict"
    if old and old.members == items and old.state == "usable":
        return "unchanged"
    usable = accelerated or (old and old.members == items)
    state = "usable" if usable else "heard"
    db.execute(
        """INSERT INTO concept_sequences(user_id,topic,title,members,source,state)
        VALUES(?,?,?,?,?,?)""",
        (owner, topic, title, encoded, source, state),
    )
    return state


def membership_path(db, owner, topic, item):
    """Infer membership only over explicitly named subcategories, never list co-occurrence."""
    from collections import deque

    queue = deque([(topic, (topic,))])
    visited = set()
    while queue and len(visited) < 32:
        name, path = queue.popleft()
        key = topic_key(name)
        if key in visited:
            continue
        visited.add(key)
        current = recall(db, owner, name)
        if current and current.state == "usable" and item in current.members:
            return path + (item,)
        if len(path) >= 5:
            continue
        nested = recall(db, owner, "sous-catégories de " + name)
        if nested and nested.state == "usable":
            for child in nested.members:
                queue.append((child, path + (child,)))
    return ()
