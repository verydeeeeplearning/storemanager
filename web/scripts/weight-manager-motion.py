"""Author volume-based arm weights in Blender; preserve the calibrated face rig."""

import json
from pathlib import Path

import bpy
import numpy as np
from mathutils.kdtree import KDTree

base = Path.cwd()
data = np.load(base / "tmp/cow-local-3d/cow-motion-v7-surface.npz")
bpy.ops.wm.read_factory_settings(use_empty=True)
mesh = bpy.data.meshes.new("CowSurface")
mesh.from_pydata(data["vertices"].tolist(), [], data["faces"].tolist())
mesh.update()
body = bpy.data.objects.new("CowSurface", mesh)
bpy.context.collection.objects.link(body)
bpy.context.view_layer.objects.active = body
body.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.remove_doubles(threshold=0.00001)
bpy.ops.object.mode_set(mode="OBJECT")
body.data.remesh_voxel_size = 0.004
bpy.ops.object.voxel_remesh()
body.select_set(False)
armature = bpy.data.armatures.new("MotionRig")
rig = bpy.data.objects.new("MotionRig", armature)
bpy.context.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")


def bone(name, head, tail, parent=None):
    joint = armature.edit_bones.new(name)
    joint.head, joint.tail = head, tail
    if parent:
        joint.parent = armature.edit_bones[parent]


bone("Pelvis", (0, -0.15, 0), (0, -0.025, 0))
bone("Spine", (0, -0.025, 0), (0, 0.11, 0), "Pelvis")
bone("Chest", (0, 0.11, 0), (0, 0.18, 0), "Spine")
bone("Neck", (0, 0.18, 0), (0, 0.22, 0), "Chest")
bone("Head", (0, 0.22, 0), (0, 0.43, 0), "Neck")
for sign, side in [(-1, "Left"), (1, "Right")]:
    bone(side + "Arm", (sign * 0.145, 0.135, -0.01), (sign * 0.205, 0.015, 0), "Chest")
    bone(side + "Elbow", (sign * 0.205, 0.015, 0), (sign * 0.242, -0.105, 0.066), side + "Arm")
    bone(side + "Wrist", (sign * 0.242, -0.105, 0.066), (sign * 0.255, -0.17, 0.07), side + "Elbow")
    bone(side + "UpperLeg", (sign * 0.08, -0.15, 0), (sign * 0.085, -0.34, 0.01), "Pelvis")
    bone(
        side + "LowerLeg",
        (sign * 0.085, -0.34, 0.01),
        (sign * 0.085, -0.455, 0.03),
        side + "UpperLeg",
    )
    bone(
        side + "Foot", (sign * 0.085, -0.455, 0.03), (sign * 0.085, -0.49, 0.08), side + "LowerLeg"
    )
bpy.ops.object.mode_set(mode="OBJECT")
body.select_set(True)
bpy.ops.object.parent_set(type="ARMATURE_AUTO")
tree = KDTree(len(body.data.vertices))
for vertex in body.data.vertices:
    tree.insert(vertex.co, vertex.index)
tree.balance()
groups = {group.index: group.name for group in body.vertex_groups}
weights = []
for point in data["vertices"]:
    _, index, distance = tree.find(point)
    assert distance < 0.025
    row = sorted(
        [
            (groups[g.group], round(g.weight, 6))
            for g in body.data.vertices[index].groups
            if g.weight > 0.0001
        ],
        key=lambda item: -item[1],
    )[:4]
    assert row, "Automatic weights missing"
    weights.append(row)
destination = base / "docs/design/assets/manager-cow-20261024/cow-arm-weights-v7.json"
destination.write_text(
    json.dumps({"positions": data["vertices"].tolist(), "weights": weights}, separators=(",", ":")),
    encoding="utf-8",
)
print(json.dumps({"vertices": len(weights), "groups": list(groups.values())}))
