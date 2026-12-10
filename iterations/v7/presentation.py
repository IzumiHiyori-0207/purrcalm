"""Render the handheld from either saved assembly and assemble the matched comparison.

Blender -b -P presentation.py -- v6
Blender -b -P presentation.py -- v7
python presentation.py compare
"""

import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
SOURCES = {
    "v6": ROOT.parent / "v6" / "purrcalm_v6.blend",
    "v7": ROOT / "purrcalm_v7.blend",
}

# Vectors, target positions and horizontal fields of view are fixed in world
# space for both generations. The raised assembly sits 22 mm above its datum.
VIEWS = {
    "hero": ((1.0, 0.24, 0.25), (0, 0.020, 0.111), 0.284, (1820, 1350)),
    "rear": ((1.0, -0.84, 0.62), (0, 0.009, 0.111), 0.297, (1760, 1390)),
    "comparison": ((.25, 1, -.02), (0, .128, .157), .105, (1700, 1300)),
    "side": ((1.0, 0, 0), (0, 0.020, 0.108), 0.285, (1820, 1350)),
    "inlet": ((.25, 1, -.02), (0, .128, .157), .105, (1700, 1300)),
    "duct": ((1, -.10, .06), (0, .115, .135), .094, (1700, 1300)),
}


def aim(obj, target):
    from mathutils import Vector
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def make_studio():
    import bpy

    assembly = bpy.data.scenes["00_docked_hero"]
    scene = bpy.data.scenes.new("PurrCalm handheld studio")
    for col in assembly.collection.children:
        if col.name.startswith(("PurrCalm_Exterior", "PurrCalm_Internals")):
            scene.collection.children.link(col)
    bpy.context.window.scene = scene
    setup = bpy.data.collections.new("Handheld presentation setup")
    scene.collection.children.link(setup)
    scene.world = bpy.data.worlds.new("Soft neutral environment")
    scene.world.use_nodes = True
    env = next(node for node in scene.world.node_tree.nodes if node.type == "BACKGROUND")
    env.inputs["Color"].default_value = (0.79, 0.83, 0.85, 1)
    env.inputs["Strength"].default_value = 0.22

    # Use the same seamless as the dock studio and lower it beneath the suspended
    # product. This is a form study, with the entire grip exposed to the camera.
    ground = next(obj for obj in assembly.objects if obj.name.startswith("Studio_Seamless"))
    floor = ground.copy()
    setup.objects.link(floor)
    floor.location.z = -0.047
    floor.data = ground.data.copy()
    backdrop = bpy.data.materials.new("Neutral graphite-gray photographic paper")
    backdrop.use_nodes = True
    shader = next(n for n in backdrop.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (0.148, 0.163, 0.164, 1)
    shader.inputs["Roughness"].default_value = 0.89
    floor.data.materials[0] = backdrop
    floor.hide_render = False

    light_setups = [
        ("Long key", (0.125, -0.106, 0.421), 12, (0.38, 0.075), (1.0, 0.970, 0.934)),
        ("Front fill", (0.235, 0.205, 0.215), 2.8, (0.240, 0.310), (0.94, 0.965, 1.0)),
        ("Rear softbox", (-0.225, -0.210, 0.325), 10, (0.31, 0.18), (1.0, 0.97, 0.93)),
        ("Glass rim", (-0.130, 0.235, 0.280), 5.2, (0.245, 0.075), (0.94, 0.97, 1.0)),
    ]
    for name, position, energy, sizes, color in light_setups:
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.shape = "RECTANGLE"
        lamp.size, lamp.size_y = sizes
        lamp.energy = energy
        lamp.color = color
        obj = bpy.data.objects.new(name, lamp)
        setup.objects.link(obj)
        obj.location = position
        aim(obj, (0, -0.017, 0.130))

    camera = bpy.data.objects.new("Handheld orthographic camera", bpy.data.cameras.new("Form lens"))
    setup.objects.link(camera)
    camera.data.type = "ORTHO"
    camera.data.clip_start = 0.001
    camera.data.clip_end = 6.0
    scene.camera = camera
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 96
    scene.cycles.adaptive_min_samples = 24
    scene.cycles.adaptive_threshold = 0.012
    scene.cycles.max_bounces = 10
    scene.cycles.transmission_bounces = 8
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA", "HIP"):
        try:
            prefs.compute_device_type = backend
            prefs.refresh_devices()
        except (TypeError, RuntimeError):
            continue
        found = [device for device in prefs.devices if device.type == backend]
        if found:
            for device in prefs.devices:
                device.use = device in found
            scene.cycles.device = "GPU"
            break
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -1.25
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    return scene


def render(version, selected_views, preview):
    import bpy
    from mathutils import Vector

    bpy.ops.wm.open_mainfile(filepath=str(SOURCES[version]))
    scene = make_studio()
    public = ROOT / "renders"
    working = ROOT / "preview"
    public.mkdir(exist_ok=True)
    working.mkdir(exist_ok=True)
    if preview:
        scene.cycles.samples = 16
        scene.cycles.adaptive_min_samples = 8
        scene.render.resolution_percentage = 44
    public_names = {"hero": "01_handheld_hero.png", "rear": "02_handheld_rear.png",
                    "side": "04_side_profile.png", "inlet": "05_inlet_detail.png"}
    for name in selected_views:
        if name == 'duct':
            scene = make_studio()
            for col in list(scene.collection.children):
                if col.name.startswith(('PurrCalm_Exterior','PurrCalm_Internals')):
                    scene.collection.children.unlink(col)
            section = bpy.data.collections.new('Inlet cutaway presentation')
            scene.collection.children.link(section)
            source = bpy.data.scenes['01_cutaway_side']
            for obj in source.objects:
                group = obj.get('Assembly group') if obj.type=='EMPTY' else obj.parent.get('Assembly group') if obj.parent else None
                if group in {'brush_shell','brush_duct','brush_adapter','brush_back','brush_plate','brush_pins'}:
                    section.objects.link(obj)
            if preview:
                scene.cycles.samples = 16
                scene.cycles.adaptive_min_samples = 8
                scene.render.resolution_percentage = 44
        direction, target, width, size = VIEWS[name]
        scene.camera.location = Vector(target) + Vector(direction).normalized() * 0.64
        aim(scene.camera, target)
        scene.camera.data.ortho_scale = width
        scene.render.resolution_x, scene.render.resolution_y = size
        if name == 'duct':
            public_names['duct'] = '06_inlet_section.png'
        if not preview and version == "v7" and name in public_names:
            path = public / public_names[name]
        else:
            suffix = "_test" if preview else ""
            path = working / f"{version}_{name}{suffix}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        print(f"FINISHED {path}", flush=True)
        if version == "v7" and not preview:
            saved_scene = scene.copy()
            saved_scene.name = {"hero": "04_handheld_hero", "rear": "05_handheld_rear",
                                "comparison": "06_body_detail", "side": "07_handheld_side",
                                "inlet": "08_inlet_detail", "duct": "09_inlet_section"}[name]
            saved_camera = scene.camera.copy()
            saved_camera.data = scene.camera.data.copy()
            saved_scene.collection.objects.link(saved_camera)
            saved_scene.camera = saved_camera
    if version == "v7" and not preview:
        bpy.context.window.scene = bpy.data.scenes.get("08_inlet_detail", scene)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(SOURCES[version]))


def compose():
    from PIL import Image, ImageDraw, ImageFont

    paths = [ROOT / "preview" / f"{version}_comparison.png" for version in ("v6", "v7")]
    with Image.open(paths[0]) as old, Image.open(paths[1]) as new:
        assert old.size == new.size
        w, h = old.size
        gutter = 8
        sheet = Image.new("RGB", (2 * w + gutter, h + 76), (243, 241, 237))
        sheet.paste(old, (0, 76))
        sheet.paste(new, (w + gutter, 76))
    title_font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 32)
    draw = ImageDraw.Draw(sheet)
    for x, title in ((34, "V6   月牙吸口"), (w + gutter + 34, "V7   圆角长槽吸口")):
        draw.text((x, 37), title, font=title_font, fill=(57, 60, 59), anchor="lm")
    dest = ROOT / "renders" / "03_inlet_comparison.png"
    sheet.save(dest)
    print(dest)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["v6", "v7", "compare"])
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--views", choices=VIEWS, nargs="+")
    opts = parser.parse_args(args)
    if opts.action == "compare":
        compose()
    else:
        render(opts.action, opts.views or (["comparison"] if opts.action == "v6" else ["hero","inlet","rear","duct"]),
               opts.preview)
