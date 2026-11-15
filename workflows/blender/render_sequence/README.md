# Resumable image rendering

Render saved Blender scenes to numbered PNGs, with a small supervisor that can
restart Blender after a crash. It uses Python's standard library and Blender's
bundled Python; no Python installation or add-on is required for the supervisor.
The worker targets Blender 5.2 and was checked with Blender 5.2.3, OptiX and
Windows. Required scene add-ons remain separate installed dependencies.

Each frame is first written as `frame_000001.part.png`. After Blender finishes
writing it, the worker checks its PNG header, dimensions, bit depth and final
IEND chunk, then renames it atomically to `frame_000001.png`. Resume skips only
finished images matching this job. This check recognizes complete Blender
writes; it is not a general-purpose corrupted-image repair tool.

The supervisor checks the child process and progress every two seconds. It
restarts after an exit or 30 minutes without progress, stops after three
consecutive failures without a completed frame, and starts a fresh Blender
process after every 200 frames to bound accumulated memory. Windows idle sleep
is prevented while the supervisor is running; the display may still turn off.

## Running

Keep `supervisor.py` and `worker.py` together. Create a job JSON alongside a
`render_source.blend` snapshot, under `<output>/_render/`:

```json
{
  "main": "D:/project/scene.blend",
  "source": "D:/project/out/frames/_render/render_source.blend",
  "output": "D:/project/out/frames",
  "blender": "C:/Blender/blender.exe",
  "start": 1,
  "end": 240,
  "step": 1,
  "width": 2560,
  "height": 1080,
  "depth": 16,
  "compression": 50,
  "backend": "OPTIX",
  "batch_size": 200,
  "stall_seconds": 1800,
  "max_failures": 3,
  "addons": [],
  "window_manager": {}
}
```

Run Blender's bundled Python with `supervisor.py <job.json>`. At the start of a
new sequence the first worker loads the latest saved `main`, applies the job's
Cycles/GPU/output settings and writes the fixed render snapshot. Subsequent
workers use that snapshot. Save artist changes before starting; later edits to
the main file do not change a render already in progress.

`--depth 8` selects smaller 8-bit PNGs before any frames exist. Bit depth cannot
be changed in place once the sequence contains frames. Run the same command to
resume. Ctrl+C stops the worker and retains completed frames; `--stop` also
requests a stop from another console. Keep the render console open.

Required installed scene add-ons can be listed as `module`, absolute package
`path`, and optional `preferences` dictionaries. They are registered inside a
private Blender resource directory before loading the file. This does not
install extensions, change their code or write user preferences. Animated
camera markers are selected explicitly for every frame. Scene samples, color
management, compositing, motion blur, lights and simulation caches are retained.

`status.json`, `progress.json`, `supervisor.log` and `blender.log` stay in
`_render`. Import the finished PNG sequence into the editor, then add audio and
encode the final delivery video there.

## Verification

`python -m unittest dev.tests.test_render_sequence` checks real child-process
crash/resume, preservation of completed frames, truncated output, repeated
failure and a hung worker. Use Blender's worker `--measure` option for a real
frame at both PNG bit depths before a long production run.

## Render speed

Blender 5.3's DLSS Ray Reconstruction is a Cycles **viewport** denoiser. It is
not available for final-render denoising, so it does not accelerate this PNG
sequence through DLSS. The final render still uses the scene's OpenImageDenoise
or OptiX settings. See the [Blender GPU rendering manual](https://docs.blender.org/manual/en/5.3/render/cycles/gpu_rendering.html).

Compare versions using the same saved scene, required add-ons, camera, GPU,
resolution and sampling settings. Measure warm frames separately from the first
render, which includes setup costs. Check more than one shot and inspect fine
smoke, rain and glass before accepting a higher adaptive noise threshold.
