"""Blender worker: write completed frames atomically; never save the source file."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
import types

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from supervisor import frame_path, png_complete, write_json


def load_addons(specs):
    # Load just the scene's required installed add-ons in the private render
    # process. No user preference writes, extension installs or wheel syncing.
    sys.dont_write_bytecode = True
    for addon in specs:
        name = addon['module']; path = Path(addon['path'])
        pieces = name.split('.')
        for count in range(1, len(pieces)):
            parent = '.'.join(pieces[:count])
            if parent not in sys.modules:
                package = types.ModuleType(parent); package.__path__ = []
                sys.modules[parent] = package
        spec = importlib.util.spec_from_file_location(name, path / '__init__.py', submodule_search_locations=[str(path)])
        module = importlib.util.module_from_spec(spec); sys.modules[name] = module
        spec.loader.exec_module(module); module.register()
        entry = bpy.context.preferences.addons.new(); entry.module = name
        if hasattr(entry, 'preferences'):
            for key, value in addon.get('preferences', {}).items():
                setattr(entry.preferences, key, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job', type=Path, required=True)
    parser.add_argument('--frames', type=int, nargs='+', required=True)
    parser.add_argument('--measure', action='store_true')
    parser.add_argument('--prepare-source', action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    job = json.loads(args.job.read_text(encoding='utf-8'))
    runtime = args.job.parent
    load_addons(job.get('addons', []))
    bpy.ops.wm.open_mainfile(filepath=job['main'] if args.prepare_source else job['source'], use_scripts=True)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'; scene.cycles.device = 'GPU'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = job.get('backend', 'OPTIX'); prefs.get_devices()
    for device in prefs.devices:
        device.use = device.type == job.get('backend', 'OPTIX')
    if not any(device.use for device in prefs.devices):
        raise RuntimeError('The requested GPU backend has no available device')
    for key, value in job.get('window_manager', {}).items():
        setattr(bpy.context.window_manager, key, value)
    scene.render.resolution_x = job['width']; scene.render.resolution_y = job['height']
    scene.render.resolution_percentage = 100
    scene.render.image_settings.media_type = 'IMAGE'
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = str(job['depth'])
    scene.render.image_settings.compression = job.get('compression', 50)
    scene.render.use_file_extension = True; scene.render.use_overwrite = True
    scene.render.use_placeholder = False
    if args.prepare_source:
        scene.render.filepath=str(Path(job['output'])/'frame_######')
        bpy.context.preferences.filepaths.save_version=0
        bpy.ops.wm.save_as_mainfile(filepath=job['source'],copy=True,relative_remap=True)
    completed = []; current = args.frames[0]; last_heartbeat = 0.

    def progress(*unused, force=False):
        nonlocal last_heartbeat
        if force or time.monotonic() - last_heartbeat >= 10.:
            write_json(runtime / 'progress.json', {'pid': os.getpid(), 'frame': current,
                       'completed': completed, 'updated': time.time()})
            last_heartbeat = time.monotonic()

    bpy.app.handlers.render_stats.append(progress)
    measurements = {}
    for current in args.frames:
        if not args.measure and png_complete(frame_path(job, current), job['width'], job['height'], job['depth']):
            completed.append(current); progress(force=True); continue
        scene.frame_set(current)
        markers=[marker for marker in scene.timeline_markers if marker.camera and marker.frame<=current]
        if markers:
            scene.camera=max(markers,key=lambda marker:marker.frame).camera
        bpy.context.view_layer.update()
        progress(force=True)
        final = frame_path(job, current)
        temporary = final.with_name(final.stem + '.part.png')
        if args.measure:
            temporary = runtime / 'preflight_16.png'
            scene.render.image_settings.color_depth = '16'
        scene.render.filepath = str(temporary)
        started = time.monotonic(); bpy.ops.render.render(write_still=True)
        duration = time.monotonic() - started
        if args.measure:
            measurements['render_seconds'] = duration
            for depth in (16, 8):
                scene.render.image_settings.color_depth = str(depth)
                path = runtime / f'preflight_{depth}.png'
                bpy.data.images['Render Result'].save_render(str(path), scene=scene)
                measurements[str(depth)] = {'bytes': path.stat().st_size, 'path': str(path)}
            write_json(runtime / 'measurements.json', measurements)
            break
        if not png_complete(temporary, job['width'], job['height'], job['depth']):
            raise RuntimeError(f'Incomplete rendered PNG: {temporary}')
        os.replace(temporary, final)
        completed.append(current); progress(force=True)
        print(f'FRAME COMPLETE {current} CAMERA {scene.camera.name} ({duration:.2f} seconds)', flush=True)
    bpy.app.handlers.render_stats.remove(progress)


if __name__ == '__main__':
    main()
