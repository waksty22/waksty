"""Cross-profile mechanism checks, all data and camera views are synthetic."""
from pathlib import Path
import sqlite3
import sys
import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import converse, database, decide_live, history
from accelerated_recipe_workspace import initialize_workspace
from accelerated_visual_recipe import perceive
from learning.language import init_language_tables, record_confirmed_turn_learning, get_usable_words
from learning.shape_memory import recognize_shape, teach_shape
from learning.sensory import record_observation, associate_word_with_observation
from learning.language import record_heard_word, advance_word
from world.world_model import upsert_world_entity


@pytest.mark.parametrize("by_voice", [True, False])
def test_one_introduction_without_repetition_with_prior_permission(tmp_path, by_voice):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    def chat(key, text):
        return converse(ws, key, text, immediate=True)

    def voice(key, text, preview=False):
        return decide_live(ws, key, text, False, None, False, immediate=True, live_preview=preview)

    assert not voice("provisional", "Je m’appelle Taline.", True)["personal_learning"]
    assert not history(ws)
    teach, ask = (voice, chat) if by_voice else (chat, voice)
    assert teach("self", "Je m’appelle Naëlle.")["personal_learning"]
    assert teach("nick", "Je vais t’appeler Lomir.")["personal_learning"]
    assert "Naëlle" in ask("q", "Peux-tu me rappeler mon prénom ?")["reply"]
    assert "Lomir" in ask("nickq", "Tu te souviens de ton surnom ?")["reply"]
    for i, msg in enumerate(["Je m’appelle Lison ?", "Je ne m’appelle pas Lison.", "Je m’appelle Lison."]):
        assert not teach(f"change{i}", msg)["personal_learning"]
    assert "Naëlle" in ask("unchanged", "Qui suis-je ?")["reply"]
    assert not ask("cancel", "Non")["personal_learning"]
    assert "Naëlle" in ask("after", "Quel est mon nom ?")["reply"]


def test_same_lexical_mechanism_differs_only_by_explicit_advancement(tmp_path):
    ws = tmp_path / "accelerated"
    initialize_workspace(ws)
    text = "norvile désigne un étui de voyage"
    normal = sqlite3.connect(":memory:")
    normal.row_factory = sqlite3.Row
    init_language_tables(normal)
    with normal:
        start = record_confirmed_turn_learning(normal, "creator", text)["taught"][0]
    assert start["state"] != "usable"
    assert converse(ws, "w", text, immediate=True)["personal_learning"]
    with database(ws) as db:
        row = db.execute("SELECT meaning,state FROM personal_vocabulary WHERE word='norvile'").fetchone()
        assert row["meaning"] == start["meaning"] and row["state"] == "usable"
    assert "norvile" not in get_usable_words(normal, "creator")
    assert not converse(ws, "r", "norvile signifie une brosse", immediate=True)["personal_learning"]
    assert "étui" in decide_live(ws, "v", "Que signifie norvile ?", False, None, False)["reply"]
    normal.close()


def shoe(colour, background=245, rotation=0, size=96, pattern=False):
    """Side profile with heel, tongue, sloping vamp, toe and sole. No photographs."""
    img = np.full((96,96,4), (*([background]*3),255), dtype=np.uint8)
    poly = np.array([(12,26),(24,34),(33,33),(40,22),(49,31),(49,36),
                     (60,45),(79,49),(85,56),(84,65),(65,70),(11,70),(9,60)])
    cv2.fillPoly(img, [poly], (*colour,255))
    cv2.line(img, (12,64), (82,61), (42,42,42,255), 3)
    if pattern:
        for x in range(10,85,2):
            col = img[:,x,:3]
            col[col[:,0] != background] = [25,8,7]
    img = cv2.resize(img,(size,size),interpolation=cv2.INTER_NEAREST)
    return bytes([size,size]) + np.rot90(img,rotation).tobytes()


def test_shared_recognition_colour_conflict_rotation_and_no_cross_memory(tmp_path):
    recipe, normal = tmp_path/"fast", tmp_path/"normal"
    for folder in (recipe, normal):
        initialize_workspace(folder)
    base = shoe((200,38,25))
    sample = shoe((153,30,17), background=215, rotation=1, size=72)
    other = shoe((22,40,190))
    mask, surface = perceive(base[2:],*base[:2])
    query, features = perceive(sample[2:],*sample[:2])
    # Normal learning prerequisites are fulfilled explicitly, never by the fast adapter.
    with database(normal) as db:
        record_heard_word(db,"creator","mérilo")
        advance_word(db,"creator","mérilo","imitated")
        obs = record_observation(db,"creator","vision","mérilo","supervised_object",
                                 metadata={"surface_v1":surface})
        associate_word_with_observation(db,"creator","mérilo",obs["observation_id"],"Validation synthétique")
        upsert_world_entity(db,"creator","object:mérilo","object",{"label":"mérilo"},"confirmed")
        teach_shape(db,"creator","mérilo",mask,"Vue latérale simulée",approved=True)

    def see(key, frame, text="Que vois-tu ?", written=False):
        return decide_live(recipe,key,text,True,frame,True,written_visual=written)
    assert "mérilo" not in see("unknown",sample)["reply"]
    assert see("teach",base,"Ça, c’est un mérilo.", True)["visual_learned"]
    assert "mérilo" in see("moved",sample)["reply"]
    assert "mérilo" not in see("other",other)["reply"]
    assert "mérilo" not in see("texture",shoe((200,38,25),pattern=True))["reply"]
    assert see("second",other,"Ceci est un talvo.")["visual_learned"]
    assert "talvo" in see("blue",other,written=True)["reply"]
    for folder in (normal,recipe):
        with database(folder) as db:
            assert recognize_shape(db,"creator",query,surface=features)["candidate"] == "mérilo"
            assert recognize_shape(db,"other",query,surface=features)["candidate"] is None
            assert recognize_shape(db,"creator",query)["conflict"] == (folder == recipe)


def test_grounded_property_correction_comparison_and_inverse(tmp_path):
    ws = tmp_path / "objects"
    initialize_workspace(ws)
    red = shoe((200,38,25))
    blue = shoe((22,40,190))
    assert not converse(ws,"unknown","Le mirvo sert à couper")["personal_learning"]
    for word, view in (("mirvo",red),("porali",blue)):
        decide_live(ws,word,"Ceci est un "+word,True,view,True)
    assert converse(ws,"c","La couleur du mirvo est ambre.")["personal_learning"]
    assert not converse(ws,"q","La couleur du mirvo est rose ?")["personal_learning"]
    assert not converse(ws,"conflict","La couleur du mirvo est rose.")["personal_learning"]
    assert not converse(ws,"bad","La couleur du mirvo est rose au lieu de mauve.")["personal_learning"]
    assert converse(ws,"fix","La couleur du mirvo est rose au lieu de ambre.")["personal_learning"]
    assert decide_live(ws,"p","La couleur du porali est azur.",False,None,False)["personal_learning"]
    comparison = converse(ws,"r","Compare le mirvo et le porali.")["reply"]
    assert "azur" in comparison and "rose" in comparison and "ambre" not in comparison
    assert converse(ws,"use","Le mirvo sert à couper du papier.")["personal_learning"]
    assert "couper" in decide_live(ws,"recall","À quoi sert le mirvo ?",False,None,False)["reply"]
    assert converse(ws,"rel","Le mirvo est à gauche du porali.")["personal_learning"]
    assert "droite" in decide_live(ws,"inverse","Où se trouve le porali ?",False,None,False)["reply"]
    assert not converse(ws,"conflict2","Le porali est à gauche du mirvo.")["personal_learning"]
    with database(ws) as db:
        assert db.execute("SELECT previous_value FROM object_property_history").fetchone()[0] == "ambre"
        assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 1


def test_perspective_two_objects_and_supervised_category(tmp_path):
    ws = tmp_path / "matte"
    initialize_workspace(ws)
    red, blue = (shoe(colour) for colour in ((200,38,25), (22,40,190)))
    def see(key, frame, text="Que vois-tu ?"):
        return decide_live(ws, key, text, True, frame, True, written_visual=True)
    assert see("teach", red, "Ceci est un movilo.")["visual_learned"]
    image = np.frombuffer(red[2:], np.uint8).reshape((96,96,4))
    warp = cv2.getPerspectiveTransform(np.float32([[0,0],[95,0],[95,95],[0,95]]),
                                       np.float32([[8,6],[85,0],[88,95],[5,91]]))
    angled = cv2.warpPerspective(image,warp,(96,96),borderValue=(245,245,245,255))
    assert "movilo" in see("angled",red[:2]+angled.tobytes())["reply"]
    assert "movilo" not in see("unknown",blue)["reply"]
    assert see("different",blue,"Ça, c’est un kisuro.")["visual_learned"]
    second = np.frombuffer(blue[2:], np.uint8).reshape((96,96,4))
    scene = cv2.resize(np.concatenate([second,image],axis=1),(128,64),interpolation=cv2.INTER_NEAREST)
    pair = bytes([128,64])+scene.tobytes()
    assert not see("ambiguous",pair,"Ceci est un syrol.")["visual_learned"]
    result = see("both",pair)["reply"]
    assert result.index("kisuro") < result.index("movilo")
    assert converse(ws,"category","La catégorie du movilo est patin",immediate=True)["personal_learning"]
    assert "patin" in converse(ws,"recall","Quelle est la catégorie du movilo ?")["reply"]
    assert "patin" not in converse(ws,"different-object","Quelle est la catégorie du kisuro ?")["reply"]
    with database(ws) as db:
        assert not db.execute("SELECT 1 FROM personal_vocabulary WHERE word='syrol'").fetchone()


def test_grounded_groups_and_event_link(tmp_path):
    from tests.test_sound_events import transient
    from learning.sound_events import sound_event

    ws = tmp_path / "groups"
    initialize_workspace(ws)
    assert converse(ws,"nickname","Ton nouveau surnom est Koviel.",immediate=True)["personal_learning"]
    assert "Koviel" in decide_live(ws,"ask","Quel est ton surnom ?",False,None,False)["reply"]
    for word, colour in (("tobila",(201,24,44)),("vilor",(22,43,207))):
        assert decide_live(ws,word,"Ceci est un "+word,True,shoe(colour),True)["visual_learned"]
        assert not converse(ws,word+"-test",f"Le {word} est un doval ?")["personal_learning"]
        assert decide_live(ws,word+"-class",f"Le {word} est un doval.",False,None,False)["personal_learning"]
        assert not converse(ws,word+"-conflict",f"Le {word} est un pinol.")["personal_learning"]
    group=converse(ws,"list","Quels objets font partie de la catégorie doval ?")["reply"]
    assert "tobila" in group and "vilor" in group
    assert "doval" in converse(ws,"classification","Est-ce que le vilor est un pinol ?")["reply"]
    assert not converse(ws,"missing","Le tobila fait le bruit berodi.")["personal_learning"]
    with database(ws) as db:
        sound_event(db,"creator",transient(),16000,label="berodi",evidence="two pulses",approved=True)
    assert converse(ws,"associate","Le tobila fait le bruit berodi.")["personal_learning"]
    assert "berodi" in decide_live(ws,"recall-sound","Quel bruit produit le tobila ?",False,None,False)["reply"]
    assert "berodi" not in converse(ws,"other","Quel son fait le vilor ?")["reply"]
