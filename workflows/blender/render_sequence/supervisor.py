"""Resume numbered PNG renders and restart a failed Blender worker."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import struct
import subprocess
import time


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2), encoding='utf-8')
    # A status viewer or antivirus can briefly hold a Windows file open.
    for delay in (.02, .05, .1, .2, .5):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            time.sleep(delay)
    print(f'Status update delayed by a file lock: {path}', flush=True)


def png_complete(path, width, height, depth):
    """Recognize a finished Blender PNG, including its final IEND chunk."""
    try:
        with Path(path).open('rb') as stream:
            header = stream.read(29)
            stream.seek(-12, os.SEEK_END)
            tail = stream.read(12)
        return (len(header) == 29 and header[:8] == b'\x89PNG\r\n\x1a\n'
                and header[12:16] == b'IHDR'
                and struct.unpack('>II', header[16:24]) == (width, height)
                and header[24] == depth and header[25] == 2
                and tail == b'\0\0\0\0IEND\xaeB`\x82')
    except (OSError, ValueError):
        return False


def frame_path(job, frame):
    return Path(job['output']) / f'frame_{frame:06d}.png'


def valid_frames(job):
    return {frame for frame in range(job['start'], job['end'] + 1, job.get('step', 1))
            if png_complete(frame_path(job, frame), job['width'], job['height'], job['depth'])}


@contextlib.contextmanager
def job_lock(path):
    with Path(path).open('a+b') as stream:
        stream.seek(0)
        if not stream.read(1):
            stream.write(b'0'); stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def system_awake():
    if os.name == 'nt':
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        yield
    finally:
        if os.name == 'nt':
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


def run(job_path, command_factory=None, poll_seconds=2., retry_seconds=5., depth=None):
    job_path = Path(job_path).resolve()
    job = json.loads(job_path.read_text(encoding='utf-8'))
    output = Path(job['output']); output.mkdir(parents=True, exist_ok=True)
    runtime = job_path.parent
    wanted = list(range(job['start'], job['end'] + 1, job.get('step', 1)))
    stop_file = runtime / 'stop.request'
    progress_path = runtime / 'progress.json'
    completed = valid_frames(job)
    attempts = failures = 0

    def log(message):
        text = time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + message
        print(text, flush=True)
        with (runtime / 'supervisor.log').open('a', encoding='utf-8') as stream:
            stream.write(text + '\n')

    def status(state, **extra):
        write_json(runtime / 'status.json', dict(state=state, completed=len(completed),
                   total=len(wanted), attempt=attempts, supervisor_pid=os.getpid(),
                   updated=time.time(), output=str(output), **extra))

    def terminate(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()

    process = None
    with job_lock(runtime / 'render.lock'), system_awake():
        if depth is not None and depth != job['depth']:
            if any(output.glob('frame_*.png')):
                raise ValueError('This sequence has frames already. Use a new output folder to change bit depth.')
            job['depth']=depth;write_json(job_path,job)
            completed=valid_frames(job)
        # A new explicit invocation resumes a previously stopped job.
        stop_file.unlink(missing_ok=True)
        log(f'Resuming: {len(completed)}/{len(wanted)} frames already complete')
        try:
            while len(completed) < len(wanted):
                batch = [f for f in wanted if f not in completed][:job.get('batch_size', 200)]
                before = len(completed); attempts += 1
                command = (command_factory(job_path, batch) if command_factory else
                           [job['blender'], '--background', '--factory-startup', '--enable-autoexec',
                            '--python-exit-code', '1', '--python', str(Path(__file__).with_name('worker.py')),
                            '--', '--job', str(job_path), '--frames', *map(str, batch)])
                if not command_factory and not completed and job.get('main'):
                    command.append('--prepare-source')
                env = os.environ.copy()
                env['BLENDER_USER_RESOURCES'] = str(runtime / 'blender_runtime')
                Path(env['BLENDER_USER_RESOURCES']).mkdir(exist_ok=True)
                with (runtime / 'blender.log').open('a', encoding='utf-8') as stream:
                    stream.write(f'\n--- worker {attempts}: frames {batch[0]} through {batch[-1]} ---\n'); stream.flush()
                    process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT, env=env)
                    last_progress = time.monotonic(); last_heartbeat = None
                    log(f'Worker {process.pid}: {batch[0]} through {batch[-1]}')
                    status('rendering', worker_pid=process.pid, frame=batch[0])
                    while process.poll() is None:
                        if stop_file.exists():
                            terminate(process); status('stopped'); log('Stopped; completed frames retained'); return 0
                        try:
                            progress = json.loads(progress_path.read_text(encoding='utf-8'))
                        except (OSError, ValueError):
                            progress = {}
                        if progress.get('pid') == process.pid:
                            if progress.get('updated') != last_heartbeat:
                                last_progress = time.monotonic(); last_heartbeat = progress.get('updated')
                            for frame in progress.get('completed', []):
                                if frame in batch and frame not in completed and png_complete(
                                        frame_path(job, frame), job['width'], job['height'], job['depth']):
                                    completed.add(frame); log(f'Completed {len(completed)}/{len(wanted)} (frame {frame})')
                            status('rendering', worker_pid=process.pid, frame=progress.get('frame'))
                        if time.monotonic() - last_progress > job.get('stall_seconds', 1800):
                            log('No render progress for the configured timeout; restarting worker')
                            terminate(process)
                            break
                        time.sleep(poll_seconds)
                    return_code = process.wait()
                completed = valid_frames(job)
                if len(completed) == len(wanted):
                    break
                if len(completed) > before:
                    failures = 0
                else:
                    failures += 1
                if failures >= job.get('max_failures', 3):
                    frame = next(f for f in wanted if f not in completed)
                    status('failed', frame=frame, exit_code=return_code)
                    log(f'Stopped after repeated failures at frame {frame}; see blender.log')
                    return 1
                if return_code:
                    log(f'Blender exited with code {return_code}; completed frames retained')
                status('restarting')
                time.sleep(retry_seconds)
            status('complete'); log(f'Complete: {len(wanted)} lossless PNG frames')
            return 0
        except KeyboardInterrupt:
            if process is not None:
                terminate(process)
            status('stopped'); log('Stopped; run the same launcher to resume')
            return 130


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--depth', type=int, choices=(8, 16))
    args = parser.parse_args()
    if args.stop:
        args.job.with_name('stop.request').touch(); return 0
    try:
        return run(args.job,depth=args.depth)
    except (OSError,ValueError) as exc:
        print(f'Cannot start this render job: {exc}', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
