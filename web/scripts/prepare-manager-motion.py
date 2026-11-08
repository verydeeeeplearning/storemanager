"""Offline mesh preparation in the isolated Blender authoring environment."""

from pathlib import Path

import bmesh
import bpy
import numpy as np

base = Path.cwd() / "tmp/cow-local-3d"
source = np.load(base / "trellis-face-v6-web.npz")
bpy.ops.wm.read_factory_settings(use_empty=True)
mesh = bpy.data.meshes.new("CowMotionSurface")
mesh.from_pydata(source["vertices"].tolist(), [], source["faces"].tolist())
mesh.update()
body = bpy.data.objects.new("CowMotionSurface", mesh)
bpy.context.collection.objects.link(body)
bpy.context.view_layer.objects.active = body
body.select_set(True)
# Decimate the body only; retain the selected face's silhouette and eye surface.
bpy.ops.object.mode_set(mode="EDIT")
bpy.context.tool_settings.mesh_select_mode = (False, False, True)
bpy.ops.mesh.select_all(action="DESELECT")
editable = bmesh.from_edit_mesh(mesh)
for face in editable.faces:
    if all(vertex.co.y < 0.21 for vertex in face.verts):
        face.select_set(True)
bmesh.update_edit_mesh(mesh)
bpy.ops.mesh.decimate(ratio=0.72)
bpy.ops.object.mode_set(mode="OBJECT")
body.select_set(False)

# Close the generated tunnel in the back of the skull before rebaking its fur.
bpy.ops.mesh.primitive_uv_sphere_add(
    segments=24, ring_count=12, radius=1, location=(0, 0.423, -0.054)
)
patch = bpy.context.object
patch.scale = (0.020, 0.017, 0.012)
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
patch.select_set(False)
body.select_set(True)
bpy.context.view_layer.objects.active = body
fill = body.modifiers.new("Close skull tunnel", "BOOLEAN")
fill.operation = "UNION"
fill.solver = "EXACT"
fill.object = patch
bpy.ops.object.modifier_apply(modifier=fill.name)
bpy.data.objects.remove(patch, do_unlink=True)
triangles = body.modifiers.new("Triangles", "TRIANGULATE")
bpy.ops.object.modifier_apply(modifier=triangles.name)
mesh = body.data
for polygon in mesh.polygons:
    polygon.use_smooth = True
vertices = np.array([v.co for v in mesh.vertices], dtype=np.float32)
faces = np.array([p.vertices[:] for p in mesh.polygons], dtype=np.uint32)
assert len(faces) < 24000, "Body has no room for animation props"
assert np.isfinite(vertices).all()
retained = {tuple(row) for row in np.round(vertices, 6)}
front = source["vertices"]
front = front[(front[:, 1] > 0.24) & (front[:, 2] > 0)]
assert all(tuple(row) in retained for row in np.round(front, 6)), "Face changed"
np.savez_compressed(
    base / "trellis-motion-v7-web.npz",
    vertices=vertices,
    faces=faces,
    normals=np.array([v.normal for v in mesh.vertices], dtype=np.float32),
)
print({"vertices": len(vertices), "triangles": len(faces)})
