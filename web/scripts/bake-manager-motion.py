"""Bake approved front art and locally generated side/back colors onto the 3D surface."""

import json
from pathlib import Path

import numpy as np
import trimesh
import xatlas
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

base = Path.cwd() / "tmp/cow-local-3d"
data = np.load(base / "trellis-motion-v7-web.npz")
v = data["vertices"]
f = data["faces"]
n = data["normals"]
centers = v[f].mean(axis=1)
face_patch = (
    ((np.abs(centers[:, 0]) - 0.045) / 0.035) ** 2 + ((centers[:, 1] - 0.361) / 0.033) ** 2 < 1.5
) & (centers[:, 2] > 0.015)
v, f = trimesh.remesh.subdivide(v, f, face_index=np.flatnonzero(face_patch))
n = trimesh.Trimesh(v, f, process=False).vertex_normals
assert len(f) < 27500, "Face subdivision exceeds the delivery budget"
source = np.load(base / "trellis-face-v6-normalized.npz")
mapping, indices, uvs = xatlas.parametrize(v, f)
assert np.allclose(v[mapping][indices], v[f]), "UV topology changed face order"
uv = uvs[indices].reshape(-1, 2)
size = 1024
positions = np.zeros((size, size, 3), dtype=np.float32)
normals = np.zeros_like(positions)
covered = np.zeros((size, size), bool)
for face, chart in zip(f, uv.reshape(-1, 3, 2), strict=True):
    coords = chart * np.array([size - 1, -(size - 1)]) + np.array([0, size - 1])
    lo = np.maximum(0, np.floor(coords.min(axis=0)).astype(int))
    hi = np.minimum(size - 1, np.ceil(coords.max(axis=0)).astype(int))
    x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
    points = np.stack([x + 0.5, y + 0.5], axis=-1) - coords[0]
    a = coords[1] - coords[0]
    b = coords[2] - coords[0]
    det = a[0] * b[1] - a[1] * b[0]
    if abs(det) < 1e-8:
        continue
    w1 = (points[..., 0] * b[1] - points[..., 1] * b[0]) / det
    w2 = (a[0] * points[..., 1] - a[1] * points[..., 0]) / det
    weights = np.stack([1 - w1 - w2, w1, w2], axis=-1)
    inside = (weights >= -1e-5).all(axis=-1)
    yy = y[inside]
    xx = x[inside]
    positions[yy, xx] = weights[inside] @ v[face]
    normals[yy, xx] = weights[inside] @ n[face]
    covered[yy, xx] = True
points = positions[covered]
normal = normals[covered]
normal /= np.maximum(1e-8, np.linalg.norm(normal, axis=1, keepdims=True))
distance, near = cKDTree(source["vertices"]).query(points, k=3, workers=4)
weight = 1 / np.maximum(distance, 0.0001) ** 2
weight /= weight.sum(axis=1, keepdims=True)
color = (source["colors"][near] * weight[:, :, None]).sum(axis=1)
image = (
    np.asarray(
        Image.open(
            base.parents[1]
            / "docs/design/assets/manager-cow-20261024/cow-material-front-no-glasses.png"
        ).convert("RGB")
    ).astype(np.float32)
    / 255
)
origin = np.array([0, 0.05, 1.9])
forward = -origin / np.linalg.norm(origin)
right = np.cross(forward, [0, 1, 0])
right /= np.linalg.norm(right)
down = np.cross(forward, right)
camera = (points - origin) @ np.array([right, down, forward]).T
coord = camera[:, :2] / camera[:, 2:] * (0.5 / np.tan(np.deg2rad(35) / 2)) + 0.5
y = (
    np.interp(
        coord[:, 1],
        [0.06, 0.19, 0.235, 0.30, 0.38, 0.60, 0.95],
        [0.077, 0.174, 0.234, 0.30, 0.36, 0.60, 0.945],
    )
    * image.shape[0]
)
x = coord[:, 0] * image.shape[1]
reference = np.stack(
    [ndimage.map_coordinates(image[:, :, c], [y, x], order=1, mode="nearest") for c in range(3)],
    axis=1,
)
blend = np.clip((normal[:, 2] - 0.20) / 0.55, 0, 1)
blend = blend * blend * (3 - 2 * blend)
blend[points[:, 1] > 0.21] = 1
blend *= np.clip((points[:, 2] + 0.01) / 0.07, 0, 1)
background = (
    (reference.min(axis=1) > 0.91) & (np.ptp(reference, axis=1) < 0.045) & (points[:, 1] < 0.21)
)
blend[background] = 0
color = color * (1 - blend[:, None]) + reference * blend[:, None]
image = (
    np.asarray(
        Image.open(
            base.parents[1] / "docs/design/assets/manager-cow-20261024/cow-material-back.png"
        ).convert("RGB")
    ).astype(np.float32)
    / 255
)
origin = np.array([0, 0.05, -1.9])
forward = -origin / np.linalg.norm(origin)
right = np.cross(forward, [0, 1, 0])
right /= np.linalg.norm(right)
down = np.cross(forward, right)
camera = (points - origin) @ np.array([right, down, forward]).T
coord = camera[:, :2] / camera[:, 2:] * (0.5 / np.tan(np.deg2rad(35) / 2)) + 0.5
y = (
    np.interp(
        coord[:, 1],
        [0.04, 0.15, 0.275, 0.54, 0.65, 0.79, 0.93],
        [0.088, 0.17, 0.28, 0.54, 0.66, 0.80, 0.925],
    )
    * image.shape[0]
)
x = coord[:, 0] * image.shape[1]
reference = np.stack(
    [ndimage.map_coordinates(image[:, :, c], [y, x], order=1, mode="nearest") for c in range(3)],
    axis=1,
)
blend = np.clip((-normal[:, 2] - 0.1) / 0.5, 0, 1) * np.clip((-points[:, 2] + 0.01) / 0.07, 0, 1)
background = (reference.min(axis=1) > 0.91) & (np.ptp(reference, axis=1) < 0.045)
blend[background] = 0
color = color * (1 - blend[:, None]) + reference * blend[:, None]
pixels = np.zeros_like(positions, dtype=np.uint8)
pixels[covered] = np.clip(color * 255, 0, 255).astype(np.uint8)
_, nearest = ndimage.distance_transform_edt(~covered, return_indices=True)
pixels = pixels[nearest[0], nearest[1]]
texture = Image.fromarray(pixels)
texture.save(base / "cow-motion-v7-atlas.jpg", quality=94)
texture = Image.open(base / "cow-motion-v7-atlas.jpg")
mesh = trimesh.Trimesh(v[mapping], indices, vertex_normals=n[mapping], process=False)
mesh.visual = trimesh.visual.TextureVisuals(
    uv=uvs,
    material=trimesh.visual.material.PBRMaterial(
        baseColorTexture=texture, metallicFactor=0, roughnessFactor=0.72
    ),
)
mesh.export(base / "cow-motion-v7-textured.glb")
np.savez_compressed(
    base / "cow-motion-v7-surface.npz",
    vertices=v[mapping],
    faces=indices,
    normals=n[mapping],
    uv=uvs,
)
print(
    json.dumps(
        {
            "vertices": len(mesh.vertices),
            "triangles": len(mesh.faces),
            "bytes": (base / "cow-motion-v7-textured.glb").stat().st_size,
        }
    )
)
