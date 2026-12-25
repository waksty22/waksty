"""Held-out synthetic vessel. Projective mapping of a plane, not a 3D scan."""

import cv2
import numpy as np
from tests.test_accelerated_shared_perception import initialize_workspace
from accelerated_visual_recipe import (
    UnusableSilhouette, perceive, recall_visual, teach_visual_views,
)


def vessel(slant=0, gain=1, variant="reference", patterned=False):
    y, x = np.indices((128,128))
    background = 207 + (8*np.cos(.21*x)+6*np.sin(.22*y) if patterned else 0*x)
    field = np.zeros((128,128,3), dtype=np.uint8)
    body = (34, 102, 157) if variant != "other" else (196, 44, 77)
    cv2.ellipse(field,(87,54),(19,18),0,0,360,body,7)
    contour = np.int32([(20,29),(87,29),(86,68),(77,92),(68,101),
                        (42,101),(33,90),(24,63)])
    cv2.fillPoly(field,[contour],body)
    cv2.line(field,(26,41),(80,41),(18,43,59),6)
    if variant != "empty":
        cv2.ellipse(field,(49,66),(11,17),30,0,360,(202,130,34),-1)
    if variant == "masked":
        field[89:99,29:42] = 0
    source = np.float32([[0,0],[127,0],[127,127],[0,127]])
    target = np.float32([[0,slant],[127,0],[127,127],[0,127-slant]])
    moved=cv2.warpPerspective(field,cv2.getPerspectiveTransform(source,target),
                              (128,128),flags=cv2.INTER_NEAREST)
    result=np.where(moved.any(axis=2)[:,:,None], moved, background[:,:,None])
    return cv2.cvtColor(np.clip(result*gain,0,255).astype(np.uint8),cv2.COLOR_RGB2RGBA).tobytes()


def proposals(workspace):
    initialize_workspace(workspace)
    def identify(frame):
        try:
            return recall_visual(workspace,*perceive(frame,128,128))["candidate"]
        except UnusableSilhouette:
            return None
    assert identify(vessel()) is None
    teach_visual_views(workspace,"norali",[vessel(i) for i in (-8,0,11)],128,128,confirmed=True)
    return {
        version:[identify(vessel(slant,light,version,pattern)) for slant,light,pattern in (
            (0,1,False), (-5,.8,False),(8,1,True),(14,.86,True),(-12,1,True),(18,.74,False))]
        for version in ("reference","masked","other","empty")
    }


def test_projective_recognition_and_unseen_variants(tmp_path):
    result = proposals(tmp_path / "vessel")
    assert result["reference"] == ["norali"] * 6
    assert result["masked"] == ["norali"] * 6
    assert result["other"] == result["empty"] == [None] * 6
