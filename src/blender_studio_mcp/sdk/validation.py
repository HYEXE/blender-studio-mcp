# SPDX-License-Identifier: GPL-3.0-or-later

import bmesh
import bpy

from ._common import objects


def mesh(targets, *, evaluated=True):
    """Count triangles, loose geometry, boundary and non-manifold edges, flipped winding, zero-area faces and dimensions. 메시 검사 삼각형
    Example: result = validation.mesh(['Top','Leg'])"""
    items = objects(targets)
    graph = bpy.context.evaluated_depsgraph_get()
    report = []
    for o in items:
        if o.type != "MESH":
            raise ValueError(f"{o.name} is not a mesh")
        source = o.evaluated_get(graph) if evaluated else o
        bm = bmesh.new()
        try:
            bm.from_mesh(source.data)
            bm.transform(source.matrix_world)
            report.append(
                {
                    "name": o.name,
                    "vertices": len(bm.verts),
                    "faces": len(bm.faces),
                    "triangles": sum(len(f.verts) - 2 for f in bm.faces),
                    "loose_vertices": sum(not v.link_edges for v in bm.verts),
                    "loose_edges": sum(e.is_wire for e in bm.edges),
                    "boundary_edges": sum(e.is_boundary for e in bm.edges),
                    "non_manifold_edges": sum(not e.is_manifold for e in bm.edges),
                    "inconsistent_winding": sum(
                        e.is_manifold and not e.is_contiguous for e in bm.edges
                    ),
                    "degenerate_faces": sum(f.calc_area() <= 1e-12 for f in bm.faces),
                    "dimensions": list(source.dimensions),
                }
            )
        finally:
            bm.free()
    return {
        "meshes": report,
        "triangles": sum(r["triangles"] for r in report),
        "evaluated": evaluated,
    }
