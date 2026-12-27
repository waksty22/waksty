"""Single-transaction multi-intent turns, grounded ellipses and unknowns."""

from .test_accelerated_december import ws, say, article, decide_live, converse


def test_compound_introduction_and_visual_journal(ws):
    message = (
        "Je m’appelle Solan, et toi ? Tu te souviens de ce que je t’ai montré hier ?"
    )
    result = converse(ws, "once", message, immediate=True)
    assert result["personal_learning"] and all(
        w in result["reply"] for w in ("Solan", "Chappie", "hier")
    )
    assert converse(ws, "once", message, immediate=True)["reply"] == result["reply"]
    assert "Solan" in say(ws, "Tu pourrais me rappeler comment je m apelle ?")["reply"]
    assert decide_live(
        ws, "item", "Ça s’appelle un fanal.", True, article(), True, immediate=True
    )["visual_learned"]
    assert (
        "fanal"
        in say(ws, "Te souviens-tu de ce que je t'ai montré aujourd'hui ?")["reply"]
    )
    assert (
        "fanal"
        not in say(ws, "Te souviens-tu de ce que je t'ai montré hier ?")["reply"]
    )


def test_ambiguous_or_unparsed_turn_does_not_commit(ws):
    for message in (
        "Je m’appelle Anor. Je m’appelle Tinol. Qui suis-je ?",
        "Je m’appelle Anor. Xqv.",
        "N’apprends pas. Je m’appelle Anor.",
        "Je m’appelle Anor. Oui.",
    ):
        assert not say(ws, message)["personal_learning"]
        assert "Anor" not in say(ws, "Comment je m’appelle ?")["reply"]


def test_ellipses_across_modalities(ws):
    result = say(
        ws,
        "Les caps : sil, zuno, vala. Quel est le deuxième élément des caps ? Et après ?",
    )
    assert (
        result["personal_learning"]
        and "position 2" in result["reply"]
        and "position 3" in result["reply"]
    )
    assert "UTC" in say(ws, "C'était quand ?")["reply"]
    assert (
        "vala" in decide_live(ws, "voice", "Tu es sûr ?", False, None, False)["reply"]
    )
    assert "Plusieurs" in say(ws, "Et l'autre ?")["reply"]
    assert say(ws, "Est-ce que sil vient après vala ?")["reply"].startswith("Non")
    assert "sil" in say(ws, "Comment tu le sais ?")["reply"]
    assert say(ws, "Corrige les caps : dina, sil.")["personal_learning"]
    assert "dina" in say(ws, "Quel est le premier cap ?")["reply"]
    assert "dina" in say(ws, "Elle fait partie des caps ?")["reply"]
    assert "sil" in say(ws, "Et l'autre ?")["reply"]
    say(ws, "Tu es Chappie.")
    assert "sil" not in say(ws, "Et l'autre ?")["reply"]


def test_teaching_is_not_observation(ws):
    assert say(ws, "Quand la manette pivote, le fanal clignote.")["personal_learning"]
    assert say(ws, "Quand le fanal clignote, la porte s’ouvre.")["personal_learning"]
    r = say(ws, "Que se passe-t-il ensuite quand la manette pivote ?")
    assert (
        not r["personal_learning"] and "déduis" in r["reply"] and "porte" in r["reply"]
    )


def test_complete_naming_act_takes_priority_over_fragmentation(ws):
    offer = converse(ws, "offer", "Je te le dis. Tu t'appelles Nolva.")
    assert "je confirme" in offer["reply"] and not offer["personal_learning"]
    assert converse(ws, "confirm", "Je confirme.")["personal_learning"]
    assert "Nolva" in say(ws, "Quel est ton surnom ?")["reply"]


def test_identity_and_causal_provenance_after_topic_change(ws):
    assert say(ws, "Je m’appelle Veïna.")["personal_learning"]
    for q in [
        "Tu te rappelles comment on me nomme ?",
        "Et tu es sûre ?",
        "Comment tu le sais ?",
        "C’était quand ?",
        "Au fait, tu pourrais me rappeler comment je m apelle ?",
        "C'est quoi mon blaze ?",
    ]:
        assert "Veïna" in say(ws, q)["reply"], q
    assert "quelle personne" in say(ws, "Elle s'appelle comment ?")["reply"]
    assert "Veïna" not in say(ws, "Pourquoi ?")["reply"]
    say(ws, "Quand la pale bouge, le volet tremble.")
    assert "volet" in say(ws, "Que se passe-t-il quand la pale bouge ?")["reply"]
    assert "règles" in say(ws, "Comment tu le sais ?")["reply"]
    assert "date de l’événement" in say(ws, "C’était quand ?")["reply"]


def test_pronoun_needs_confirmed_visual_reference(ws):
    assert "quel objet" in say(ws, "Elle sert à quoi ?")["reply"]
    assert decide_live(
        ws, "visual", "Ça s’appelle une clofine.", True, article(), True, immediate=True
    )["visual_learned"]
    assert say(ws, "Cet objet sert à tracer.")["personal_learning"]
    assert "tracer" in say(ws, "Elle sert à quoi ?")["reply"]
    say(ws, "Comment tu t’appelles ?")
    assert "tracer" not in say(ws, "Ça sert à quoi ?")["reply"]


def test_mixed_confirmation_commit_and_reopen(ws, tmp_path):
    from .test_accelerated_archive import client_at, EXPORT, restore_fresh, PASSWORD

    assert say(
        ws, "Je m'appelle Léna. Tu t'appelles Rivine. Quel est ton surnom ? Et moi ?"
    )["personal_learning"]
    assert not say(ws, "Je m'appelle Dorin. Tu t'appelles Mivor.")["personal_learning"]
    assert not say(ws, "Je confirme")["personal_learning"]
    assert "Léna" in say(ws, "Comment je m'appelle ?")["reply"]
    response = say(ws, "Je m'appelle Dorin. Quel est ton nom ?")
    assert not response["personal_learning"] and "Rivine" in response["reply"]
    assert say(ws, "Je confirme")["personal_learning"]
    assert not say(ws, "Zinar signifie un arbre. Zinar signifie un disque.")[
        "personal_learning"
    ]
    assert (
        say(
            ws,
            "Zinar signifie un lierre imaginaire. Quel est mon prénom ? Que veut dire zinar ?",
        )["reply"].count("lierre")
        == 2
    )
    assert say(ws, "Les caps : tira, luven. Quel est le premier cap ?")[
        "personal_learning"
    ]
    assert (
        "position 1 — « luven »"
        in say(
            ws, "Corrige les caps : luven, tira. Quel est le premier élément des caps ?"
        )["reply"]
    )
    with client_at(ws) as client:
        blob = client.post(
            EXPORT, headers={"x-recipe-export": "encrypted"}, content=PASSWORD
        )
        blob.raise_for_status()
    path = tmp_path / "backup"
    path.write_bytes(blob.content)
    target = tmp_path / "restored"
    restore_fresh(path, PASSWORD, target)
    assert "Dorin" in say(target, "Comment je m’appelle ?")["reply"]
    assert "lierre" in say(target, "Que signifie zinar ?")["reply"]
    assert "luven" in say(target, "Quel est le premier cap ?")["reply"]


def test_same_message_subject_precedes_previous_focus(ws):
    assert "Chappie" in say(ws, "Je m’appelle Oline. Et toi ?")["reply"]
    assert "Chappie" not in say(ws, "Quelle heure est-il ? Et toi ?")["reply"]
    say(ws, "Les étages : rok, luf.")
    assert "luf" in say(ws, "Le dernier ?")["reply"]
    r = say(ws, "Les phares : Orin, Tove et Vara. Le premier ? Et après ?")
    assert (
        "position 1 — « orin »" in r["reply"] and "position 2 — « tove »" in r["reply"]
    )
    assert "rok" not in r["reply"]
    r = say(ws, "Les phares : altor, dira. Le premier ?")
    assert not r["personal_learning"] and "position 1" not in r["reply"]


def test_inverted_identity_questions_preserve_declarations():
    from learning.dialogue_plan import question_form
    assert question_form("Comment m'appelle-je ?") == "comment je m'appelle?"
    assert question_form("Comment t'appelles-tu ?") == "comment tu t'appelles?"
    assert question_form("Je m'appelle Novika.") == "Je m'appelle Novika."
    assert question_form("Comment t'appelles-tu") == "Comment t'appelles-tu"


def test_inverted_identity_questions_use_learned_memory(ws):
    assert say(ws, "Je m'appelle Novika.")["personal_learning"]
    assert "Novika" in say(ws, "Comment m'appelle-je ?")["reply"]
    assert "Chappie" in say(ws, "Comment t'appelles-tu ?")["reply"]
    assert "Novika" in say(ws, "Tu sais comment m'appelle-t-on ?")["reply"]
    assert "Chappie" in say(ws, "Comment t appelles tu ?")["reply"]
    assert "Novika" in say(ws, "Comment je m'appelle ?")["reply"]


def test_immediate_contextual_predecessor_across_modalities(ws):
    assert say(ws, "Les nivoles : zira, polen, tavik.")["personal_learning"]
    assert "tavik" in say(ws, "Quel est le dernier nivole ?")["reply"]
    assert "polen" in decide_live(ws, "prev-nivole", "Et juste avant ?", False, None, False)["reply"]
    assert "zira" in say(ws, "Et juste avant ?")["reply"]
    assert "polen" in say(ws, "Et juste après ?")["reply"]


def test_explicit_immediate_neighbor_grammar():
    from learning.conversation_intents import parse
    before = parse("Quel nivole vient juste avant tavik ?")
    after = parse("Quel nivole vient juste après zira ?")
    assert (before.kind, before.subject, before.values, before.index) == ("neighbor", "nivole", ("tavik",), -1)
    assert (after.kind, after.subject, after.values, after.index) == ("neighbor", "nivole", ("zira",), 1)


def test_numeric_position_question_uses_learned_sequence(ws):
    assert say(ws, "Les nivoles : zira, polen, tavik.")["personal_learning"]
    assert say(ws, "Les ravoles : nera, fola, sivak.")["personal_learning"]
    result = decide_live(ws, "numeric-rank", "Quel nivole est en position 3 ?", False, None, False)
    assert "tavik" in result["reply"]
    assert "sivak" not in result["reply"]
    assert not result["personal_learning"]
    assert "fola" in say(ws, "Quel ravole se trouve à la position 2 ?")["reply"]
    assert "tavik" not in say(ws, "Quel nivole est en position 4 ?")["reply"]


def test_nested_directional_questions_use_learned_order(ws):
    assert say(ws, "Les nivoles : zira, polen, tavik, nera, fola.")["personal_learning"]
    result = decide_live(ws, "nested-before", "Avant le nivole avant fola, comment c'est ?", False, None, False)
    assert "tavik" in result["reply"]
    assert not result["personal_learning"]
    assert "tavik" in say(ws, "Après le nivole après zira, comment c'est ?")["reply"]
    assert "fola" not in say(ws, "Avant le nivole avant zira, comment c'est ?")["reply"]


def test_implicit_numeric_rank_follows_active_sequence(ws):
    assert say(ws, "Les nivoles : zira, polen, tavik.")["personal_learning"]
    assert say(ws, "Les ravoles : nera, fola, sivak.")["personal_learning"]
    assert "zira" in say(ws, "Quel est le premier nivole ?")["reply"]
    assert "tavik" in decide_live(ws, "implicit-rank", "Et en position 3 ?", False, None, False)["reply"]
    assert "nera" in say(ws, "Quel est le premier ravole ?")["reply"]
    result = say(ws, "Et à la position 2 ?")
    assert "fola" in result["reply"] and "polen" not in result["reply"]
    assert not result["personal_learning"]
