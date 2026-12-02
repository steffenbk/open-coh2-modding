"""Inside background Blender: import argv glTF, export it again the way the add-on does."""
import sys

import bpy

src, dst = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLTF_SEPARATE", export_extras=True,
                          export_attributes=True, export_image_format="NONE")
print("COH2-DONE")
