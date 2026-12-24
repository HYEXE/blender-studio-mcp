"""Use in a fresh scene with execute(action="sdk"). Only newly created meshes are moved."""

from studio import materials, modeling, repair

block = modeling.box("Jade", (1.05, 0.92, 1.22), (-0.36, 0, 0.61))
modeling.bevel(block, 0.085, 6)
materials.pbr(block, "#11776D", roughness=0.32)
ball = modeling.sphere("Clay", 0.46, (0.33, -0.15, 0.81), segments=48)
materials.pbr(ball, "#E76132", roughness=0.33)
result = repair.place(ball, [block], max_move=0.75, apply=True, compare=True)
