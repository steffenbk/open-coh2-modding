"""GoH T-26 (1939) onto the CoH2 T-70M model (bone names measured 2026-10-03 from both files)."""
GOH_T26 = {
    "mdl": r"E:\3D modeller backups\Gates of hell\-vehicle\ussr\tank_light\t26_39\t26_39.mdl",
    "hull_part": "GEO_T70MLightTank_Hull",
    "tread_parts": ("GEO_T70MLightTank_tread_L", "GEO_T70MLightTank_tread_R"),
    "turret": ("turret", "bone_turret"),
    "gun_pivot": ("gun_rot", "bone_mantlet"),
    "rules": [("gun", "bone_barrel"), ("mantlet", "bone_mantlet"), ("tophatch", "bone_turret_hatch"),
              ("turret", "bone_turret"), ("hutch1", "bone_driver_hatch")],
    "track_bones": ("trackl", "trackr"),
    "wheel_bones": {**{f"bone_{s}_wheel_0{i}": "wheel" for s in "lr" for i in range(2, 7)},
                    **{f"bone_{s}_wheel_01": "front" for s in "lr"},
                    **{f"bone_{s}_wheel_07": "rear" for s in "lr"},
                    **{f"bone_{s}_roller_0{i}": "roller" for s in "lr" for i in range(1, 4)}},
    "wheel_roles": {**{f"wheel{s}{i}": "wheel" for s in "lr" for i in range(2, 10)},
                    **{f"wheel{s}1": "front" for s in "lr"},
                    **{f"wheel{s}14": "rear" for s in "lr"},
                    **{f"wheel{s}{i}": "roller" for s in "lr" for i in range(10, 14)}},
}
