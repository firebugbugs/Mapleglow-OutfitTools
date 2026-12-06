"""Example config for an ordinary Blender rig: 「大肥鱼」鲸鱼女仆 (model by 不想待在银河系, CC0) -> workshop suit.
Open dafeiyu_character_lowpoly.blend (the low-poly attachment on the source page) in Blender, then run this file
from the Scripting workspace (or an MCP-driven Blender):
    exec(compile(open(r'<this file>', encoding='utf-8').read(), 'bigfish_blender.py', 'exec'))
Source: https://www.aplaybox.com/details/model/cKiE6e1xO4MX (low-poly attachment). The model faces +X with +Y on her
left, T-pose, ~3 heads tall: scaled so the neck sits at the player's 77, the hips land at ~43 as the player's do.
For your own model: copy this file, change KROUTFIT and CONFIG (see README), drop the PHYSICS_HAIR block at the end.
"""
import numpy as np
# Change this to the tools\KrOutfit folder of your clone:
KROUTFIT = r'C:\tools\Mapleglow-OutfitTools\tools\KrOutfit'
exec(compile(open(KROUTFIT + r'\retarget_blender.py', encoding='utf-8').read(), 'retarget_blender.py', 'exec'))


def side_map(s, S):
    return {
        f'shoulder.{s}': (f'Bip01 {S} Clavicle', f'Bip01 {S} UpperArm'),
        f'arm_fk.{s}': (f'Bip01 {S} UpperArm', f'Bip01 {S} Forearm'),
        f'forearm_fk.{s}': (f'Bip01 {S} Forearm', f'Bip01 {S} Hand'),
        f'hand.{s}': (f'Bip01 {S} Hand', f'Bip01 {S} Finger2'),
        f'thumb1.{s}': (f'Bip01 {S} Finger0', f'Bip01 {S} Finger01'),
        f'index1.{s}': (f'Bip01 {S} Finger1', f'Bip01 {S} Finger11'),
        f'middle1.{s}': (f'Bip01 {S} Finger2', f'Bip01 {S} Finger21'),
        f'ring1.{s}': (f'Bip01 {S} Finger3', f'Bip01 {S} Finger31'),
        f'pinky1.{s}': (f'Bip01 {S} Finger4', f'Bip01 {S} Finger41'),
        f'thigh_fk.{s}': (f'Bip01 {S} Thigh', f'Bip01 {S} Calf'),
        f'leg_fk.{s}': (f'Bip01 {S} Calf', f'Bip01 {S} Foot'),
        f'foot.{s}': (f'Bip01 {S} Foot', f'Bip01 {S} Toe0'),
    }


MAP = {'root.x': ('Bip01 Pelvis', None), 'spine_01.x': ('Bip01 Spine', None), 'spine_02.x': ('Bip01 Spine1', None),
       'spine_03.x': ('Bip01 Spine2', None), 'neck.x': ('Bip01 Neck', None), 'head.x': ('Bip01 Head', None)}
MAP.update(side_map('l', 'L')); MAP.update(side_map('r', 'R'))


def hair_weights(P, W, names, sel, tpos):
    """Long hair: rigid on the head above the neck, easing onto the neck bone towards the tips."""
    neck = tpos['Bip01 Neck'][2]
    t = sm((neck - P[:, 2]) / 30.0)
    # Neck rather than Spine2: in deep stances head and upper back turn far apart and the blend fanned the hair out
    h, sp = names.index('Bip01 Head'), names.index('Bip01 Neck')
    W[sel] = 0
    W[sel, h] = 1 - t[sel]; W[sel, sp] = t[sel]


CONFIG = dict(
    work=r'D:\suit\work' + '\\',     # the step 1 work folder (skel_m.json is read from here, results written here)
    stem='bigfish', rig='Younuo_Adapted_Fullbody_Rig', rest_rigs=['Younuo_Adapted_Fullbody_Rig', 'Hair_Rig'],
    meshes={'Character_Body_Multiview_Rigged': 12000, 'Hair_API_Generated': 9000, 'Whale_Maid_Clothing_Highres_Hollow': 17000,
            'Whale_Maid_Hair_Decoration': 3500, 'Tail': 3000, 'Shoe_L': 2800, 'Shoe_R': 2800},
    ground_bones=['Bip01 L Foot', 'Bip01 R Foot'],
    drop_materials=['Interior'],      # the solidified linings ("Interior_Navy_Fabric", "Interior soft ivory fabric")
    rigid={'Whale_Maid_Hair_Decoration': 'head.x'},
    extra_rigs={'Hair_Rig': 'head.x'},
    map=MAP, fallback='root.x',
    to_ms2=[[0, 1, 0], [-1, 0, 0], [0, 0, 1]],          # Blender +X forward -> game -Y; +Y (her left) -> game +X
    match=('neck.x', 'Bip01 Neck'),
    # v2: snapping each torso bone onto its Bip01 joint lowered the head 3.5 into the collar (her neck->head span is
    # longer and spine->neck shorter than the player's): the chin vanished in game. Only the limbs snap now.
    torso_snap=False,
    # the face material picks the mouth from object properties; drivers in the file reset them to 0 (a pout).
    # 0.31 is the stored value: the soft smile line of her preview images.
    object_props={'Character_Body_Multiview_Rigged': {'mouth_smile': 0.31}},
    # v3 (in game: faceted dark patches on the face, mouth gone): the head of the body mesh is decimated on its own
    # and keeps 8k vertices, the covered body 4k; face islands get 3x the atlas area; face normals are one smooth
    # front direction easing into a sphere at the sides (as chibi Gwen's face ended up).
    face=dict(part='Character_Body_Multiview_Rigged', bone='head.x', budget=8000, rest_budget=4000,
              uv_boost=3.0, front_normal=(0, -1, -0.15)),
    texture=2048,
    weight_override={'Hair_API_Generated': hair_weights},
)
# PHYSICS_HAIR = True before exec: the hair (Hair_API_Generated, rigged to Hair_Rig) leaves the suit and is exported
# with its Hair_Rig weights for hair_physics.build_from_npz (swinging hair attachment); output in work_physics\.
if globals().get('PHYSICS_HAIR'):
    CONFIG['work'] = CONFIG['work'].replace('work\\', 'work_physics\\')
    CONFIG['physics'] = dict(part='Hair_API_Generated', rig='Hair_Rig', root='Hair_Root')
    CONFIG['weight_override'] = {}
run(CONFIG)
