"""Offline regression for one supervised lesson; synthetic scenes, not human evidence."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_visual_recipe import perceive, recall_visual, teach_visual, teach_visual_views, UnusableSilhouette
from learning.visual_perception import _gradient_background
from learning.shape_memory import recognize_shape


def sample(angle=0, size=96, light=1., smooth=False, other=False, speck=False):
    """Generate an asymmetric object with repeatable local surface details."""
    y,x = np.mgrid[0:size,0:size]
    theta = np.deg2rad(angle)
    u = (x-size/2)*96/size*np.cos(theta) + (y-size/2)*96/size*np.sin(theta)+48
    v = -(x-size/2)*96/size*np.sin(theta) + (y-size/2)*96/size*np.cos(theta)+48
    shape = ((u>=16)&(u<80)&(v>=46)&(v<68)) | ((u>=16)&(u<37)&(v>=24)&(v<46))
    if other:
        shape = (u-48)**2+(v-48)**2<24**2
    patterned = ((u.astype(int)//4 + v.astype(int)//5)%3 == 0)
    rgba = np.full((size,size,4),int(245*light),np.uint8)
    rgba[:,:,3] = 255
    rgb = rgba[:,:,:3]
    rgb[shape] = int(120*light)
    if not smooth:
        rgb[shape & patterned] = int(45*light)
    if speck:
        rgb[3,3] = 5
    return rgba.tobytes()


class MultiViewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ws = Path(self.temp.name)/"recipe"
        initialize_workspace(self.ws)

    def test_batch_is_atomic_and_recalled_by_shared_core(self):
        a,b = sample(), sample(angle=90)
        mask,surface = perceive(a,96,96)
        self.assertIsNone(recall_visual(self.ws,mask,surface)["candidate"])
        blank = bytes([245,245,245,255])*10
        with self.assertRaises(UnusableSilhouette):
            teach_visual_views(self.ws,"norvile",[a,blank],96,96,confirmed=True)
        self.assertIsNone(recall_visual(self.ws,mask,surface)["candidate"])
        with self.assertRaises(UnusableSilhouette):
            teach_visual_views(self.ws,"norvile",[a,a],96,96,confirmed=True)
        receipt = teach_visual_views(self.ws,"norvile",[a,b],96,96,confirmed=True)
        self.assertEqual(receipt["views_learned"],2)
        for frame in (a,b,sample(angle=90,size=72,light=.85)):
            n = int((len(frame)//4)**.5)
            m,f = perceive(frame,n,n)
            self.assertEqual(recall_visual(self.ws,m,f)["candidate"],"norvile")
            with sqlite3.connect(self.ws/"recipe.sqlite3") as db:
                db.row_factory = sqlite3.Row
                self.assertEqual(recognize_shape(db,"creator",m,surface=f)["candidate"],"norvile")
                self.assertIsNone(recognize_shape(db,"other",m,surface=f)["candidate"])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM sensory_observations WHERE source='supervised_silhouette_v1'").fetchone()[0],2)

    def test_unknown_texture_conflict_and_no_writes_on_recall(self):
        a = sample()
        mask,surface = perceive(a,96,96)
        teach_visual(self.ws,"norvile",mask,surface=surface,confirmed=True)
        for frame in (sample(other=True),sample(smooth=True)):
            m,f = perceive(frame,96,96)
            self.assertIsNone(recall_visual(self.ws,m,f)["candidate"])
        teach_visual(self.ws,"talvo",mask,surface=surface,confirmed=True)
        result = recall_visual(self.ws,mask,surface)
        self.assertTrue(result["conflict"])
        self.assertIsNone(result["candidate"])
        with sqlite3.connect(self.ws/"recipe.sqlite3") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0],4)

    def test_gradient_background_model(self):
        y,x = np.mgrid[0:96,0:96]
        values = 130 + x*.6 + y*.35
        scene = np.repeat(values[:,:,None],3,axis=2).astype(np.uint8)
        scene[30:62,25:70] = 45
        foreground = _gradient_background(scene,96,96)
        self.assertIsNotNone(foreground)
        self.assertTrue(foreground[40,50])
        self.assertFalse(foreground[1,50])
        self.assertEqual(int(foreground.sum()),32*45)

    def test_light_scale_rotation_and_sensor_speck(self):
        mask,surface = perceive(sample(),96,96)
        teach_visual(self.ws,"norvile",mask,surface=surface,confirmed=True)
        for frame,n in ((sample(angle=90,size=72,light=.82),72),
                        (sample(angle=27),96),(sample(speck=True),96)):
            m,f = perceive(frame,n,n)
            self.assertEqual(recall_visual(self.ws,m,f)["candidate"],"norvile")


if __name__ == "__main__":
    unittest.main()


def test_http_batch(tmp_path):
    """Run against the authenticated recipe route in full repository CI."""
    from fastapi.testclient import TestClient
    from accelerated_recipe_api import create_recipe_app
    from accelerated_recipe_environment import build_environment
    ws = tmp_path/"recipe"
    initialize_workspace(ws)
    env = build_environment(ws,{})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    app = create_recipe_app(env,lambda message,context: "unused")
    token = env["CHAPPIE_API_TOKEN"]
    headers = {"Authorization":"Bearer "+token,
               "Content-Type":"application/octet-stream","X-Recipe-Object":"norvile"}
    a,b = sample(),sample(angle=90)
    url = "/recipe/camera/teach?width=96&height=96&views=2"
    with TestClient(app) as client:
        assert client.post(url,headers=headers,content=a+b).status_code == 422
        assert client.post(url+"&confirmed=true",headers=headers,content=a).status_code == 422
        assert client.post(url+"&confirmed=true",headers=headers,content=a+b+b).status_code == 413
        assert client.post(url+"&confirmed=true",headers=headers,content=a+a).status_code == 422
        assert client.post(url+"&confirmed=true",headers=headers,content=a+b).json()["views_learned"] == 2
        response = client.post("/recipe/camera/recall?width=96&height=96",
                               headers=headers,content=b)
        assert response.json()["candidate"] == "norvile"


def test_segmentation_gradient_scene():
    y,x = np.mgrid[0:96,0:96]
    values = 130 + x*.6 + y*.35
    scene = np.full((96,96,4),255,np.uint8)
    scene[:,:,:3] = values[:,:,None].astype(np.uint8)
    scene[30:62,25:70,:3] = 45
    mask,_ = perceive(scene.tobytes(),96,96)
    assert sum(row.count("1") for row in mask) == 32*45


def test_clipped_gradient_does_not_fall_back_to_grabcut(monkeypatch):
    import cv2
    from learning import visual_perception as vision
    y, x = np.mgrid[0:96, 0:96]
    scene = np.full((96, 96, 4), 255, np.uint8)
    scene[:, :, :3] = (130 + x*.6 + y*.35)[:, :, None].astype(np.uint8)
    foreground = np.zeros((96, 96), dtype=bool)
    foreground[30:62, :45] = True
    monkeypatch.setattr(vision, "_gradient_background", lambda *args: foreground)
    def unexpected_fallback(*args):
        raise AssertionError("clipped foreground must not reach GrabCut")
    monkeypatch.setattr(cv2, "grabCut", unexpected_fallback)
    import pytest
    with pytest.raises(UnusableSilhouette, match="object_clipped"):
        vision.silhouette(scene.tobytes(), 96, 96)


def test_five_detached_objects_never_become_single_lesson(monkeypatch):
    import cv2
    import pytest
    from learning import visual_perception as vision
    scene = np.full((96, 96, 4), 245, np.uint8)
    scene[:, :, 3] = 255
    for x in (8, 24, 40, 56, 72):
        scene[35:55, x:x+10, :3] = 20
    def unexpected_fallback(*args):
        raise AssertionError("multiple objects must not reach GrabCut")
    monkeypatch.setattr(cv2, "grabCut", unexpected_fallback)
    with pytest.raises(UnusableSilhouette, match="multiple_shapes"):
        vision.silhouette(scene.tobytes(), 96, 96)


def test_legacy_surface_comparison_rejects_malformed_descriptors():
    from learning.shape_memory import _compatible_surface
    valid = [85, 85, 85, 0]
    for invalid in ([85, 85], [85, 85, 85, 256], "invalid", [True, 85, 85, 0]):
        assert not _compatible_surface(invalid, None)
        assert not _compatible_surface(None, invalid)
        assert not _compatible_surface(valid, invalid)
    assert _compatible_surface(valid, None)
    assert _compatible_surface(None, valid)
    assert _compatible_surface(None, None)


def test_invalid_surface_cannot_create_visual_knowledge(tmp_path):
    import pytest
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    mask, surface = perceive(sample(), 96, 96)
    with pytest.raises(ValueError, match="Invalid visual surface descriptor"):
        teach_visual(ws, "norvile", mask, surface=[85, 85], confirmed=True)
    assert recall_visual(ws, mask, surface)["candidate"] is None
    with sqlite3.connect(ws / "recipe.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM personal_vocabulary WHERE word=?", ("norvile",)).fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0] == 0
    teach_visual(ws, "norvile", mask, surface=surface, confirmed=True)
    assert recall_visual(ws, mask, surface)["candidate"] == "norvile"


def test_distinct_views_requires_complete_valid_surface():
    import pytest
    from accelerated_visual_recipe import distinct_views
    a = perceive(sample(), 96, 96)
    b = perceive(sample(angle=90), 96, 96)
    for invalid in (None, [85, 85, 85, 0], [256] * 26):
        with pytest.raises(UnusableSilhouette, match="invalid_surface"):
            distinct_views([a, (b[0], invalid)])
    assert len(distinct_views([a, b])) == 2


def test_multiview_memory_survives_process_restart_and_isolation(tmp_path):
    import subprocess
    ws = tmp_path / "recipe"
    other = tmp_path / "other"
    initialize_workspace(ws)
    initialize_workspace(other)
    teach_visual_views(ws, "norvile", [sample(), sample(angle=90)], 96, 96, confirmed=True)
    script = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from accelerated_visual_recipe import perceive, recall_visual
mask, surface = perceive(sys.stdin.buffer.read(), 96, 96)
assert recall_visual(Path(sys.argv[2]), mask, surface)['candidate'] == 'norvile'
assert recall_visual(Path(sys.argv[3]), mask, surface)['candidate'] is None
"""
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    subprocess.run([sys.executable, "-c", script, str(scripts), str(ws), str(other)],
                   input=sample(angle=90), cwd=scripts.parent, check=True, timeout=30)


def test_visual_recipe_refuses_shared_database(tmp_path):
    import os
    import pytest
    from accelerated_recipe_environment import build_environment
    first, second = tmp_path / "first", tmp_path / "second"
    initialize_workspace(first)
    initialize_workspace(second)
    target = second / "recipe.sqlite3"
    target.unlink()
    os.link(first / "recipe.sqlite3", target)
    for workspace in (first, second):
        with pytest.raises(ValueError, match="independent regular file"):
            build_environment(workspace, {})


def test_recipe_refuses_shared_manifest(tmp_path):
    import os
    import pytest
    from accelerated_recipe_environment import build_environment
    first, second = tmp_path / "first", tmp_path / "second"
    initialize_workspace(first)
    initialize_workspace(second)
    target = second / "recipe.json"
    target.unlink()
    os.link(first / "recipe.json", target)
    for workspace in (first, second):
        with pytest.raises(ValueError, match="manifest must be an independent regular file"):
            build_environment(workspace, {})
