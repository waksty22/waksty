"""One bounded read for the recent context shared by Chat and Live."""


def recent_world_rows(db, user_id, available, *, ranked):
    # This fixed projection is independent of database metadata and user text.
    # Limit each source before the union, even if another source has no rows.
    sources = (
        ("world_entities", "id entity_type properties_json source_type confidence last_observed_at",
         "last_observed_at", 200 if ranked else 20),
        ("world_relations", "id subject_id predicate object_id source_type confidence updated_at",
         "updated_at", 200 if ranked else 30),
        ("object_properties", "id object_id property_key property_value source_type confidence evidence updated_at",
         "updated_at", 300 if ranked else 40),
        ("object_experiences", "id object_id action outcome evidence source_type confidence created_at autobiographical_event_id",
         "created_at", 200 if ranked else 20),
        ("perception_fusion_candidates", "id audio_observation_id vision_observation_id time_delta_seconds status evidence_json created_at",
         "created_at", 100 if ranked else 12),
    )
    fields = [names.split() for _, names, _, _ in sources]
    width = max(map(len, fields))
    groups = [[] for _ in sources]
    has_world = {"world_entities", "world_relations"} <= available
    queries, args = [], []
    for kind, (table, _, timestamp, limit) in enumerate(sources):
        if table not in available or (not has_world and table != "perception_fusion_candidates"):
            continue
        join = ""
        if table in ("object_properties", "object_experiences"):
            join = "JOIN world_entities e ON e.id=r.object_id AND e.user_id=r.user_id"
        direction = "ASC" if table == "world_entities" else "DESC"
        columns = ", ".join(f"r.{field}" for field in fields[kind])
        padding = ", NULL" * (width - len(fields[kind]))
        # Keep native SQL types. JSON encoding would change the handling of
        # malformed records. The outer ordering is explicit even on timestamp ties.
        queries.append(f"""
            SELECT {kind} AS kind,
                   ROW_NUMBER() OVER (ORDER BY {timestamp} DESC, id {direction}) AS position,
                   recent.*{padding}
            FROM (SELECT {columns} FROM {table} r {join}
                  WHERE r.user_id=? ORDER BY r.{timestamp} DESC, r.id {direction} LIMIT ?) recent
        """)
        args.extend((user_id, limit))
    if queries:
        sql = " UNION ALL ".join(queries) + " ORDER BY kind, position"
        for row in db.execute(sql, tuple(args)).fetchall():
            kind, _, *values = row
            groups[kind].append(dict(zip(fields[kind], values)))
    return groups
