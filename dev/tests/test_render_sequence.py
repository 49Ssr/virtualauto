"""Real child-process crash recovery, without requiring Blender or a GPU."""
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('render_supervisor',ROOT/'workflows/blender/render_sequence/supervisor.py')
supervisor=importlib.util.module_from_spec(spec);spec.loader.exec_module(supervisor)

FAKE_WORKER=r'''
import json,os,struct,sys,zlib,time
from pathlib import Path
job_path=Path(sys.argv[1]);job=json.loads(job_path.read_text());root=job_path.parent
if job.get('hang'):time.sleep(30)
if job.get('fail'):os._exit(9)
def chunk(name,data):return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data))
def png():return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b'\0'+b'\x11'*6+b'\0'+b'\x22'*6))+chunk(b'IEND',b'')
for frame in map(int,sys.argv[2:]):
 p=Path(job['output'])/f'frame_{frame:06d}.png';p.write_bytes(png())
 if frame==1 and not(root/'crashed').exists():
  (root/'first_mtime').write_text(str(p.stat().st_mtime_ns));(root/'crashed').touch()
  p.with_name('frame_000002.part.png').write_bytes(b'incomplete');os._exit(7)
'''

class RenderSequenceTests(unittest.TestCase):
    def make_job(self,root,**changes):
        output=root/'frames';output.mkdir()
        job=dict(output=str(output),start=1,end=3,width=2,height=2,depth=8,batch_size=3,stall_seconds=1,max_failures=2)
        job.update(changes);path=root/'job.json';path.write_text(json.dumps(job))
        fake=root/'fake.py';fake.write_text(FAKE_WORKER)
        factory=lambda plan,frames:[sys.executable,str(fake),str(plan),*map(str,frames)]
        return path,job,factory

    def test_crash_resumes_without_overwriting_completed_frame(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,job,factory=self.make_job(root)
            self.assertEqual(supervisor.run(path,factory,.02,0),0)
            self.assertEqual(supervisor.valid_frames(job),{1,2,3})
            self.assertEqual((root/'frames/frame_000001.png').stat().st_mtime_ns,int((root/'first_mtime').read_text()))
            self.assertEqual(json.loads((root/'status.json').read_text())['attempt'],2)

    def test_repeated_failure_stops(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,job,factory=self.make_job(root,fail=True)
            self.assertEqual(supervisor.run(path,factory,.02,0),1)
            self.assertEqual(json.loads((root/'status.json').read_text())['state'],'failed')

    def test_bit_depth_choice_before_start_and_no_mixing_afterwards(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,job,factory=self.make_job(root,depth=16)
            self.assertEqual(supervisor.run(path,factory,.02,0,depth=8),0)
            self.assertEqual(json.loads(path.read_text())['depth'],8)
            with self.assertRaises(ValueError):
                supervisor.run(path,factory,.02,0,depth=16)

    def test_hung_worker_is_terminated(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,job,factory=self.make_job(root,hang=True,stall_seconds=.1,max_failures=1)
            self.assertEqual(supervisor.run(path,factory,.02,0),1)

    def test_incomplete_or_wrong_size_png_is_not_skipped(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'frame.png';p.write_bytes(b'\x89PNG\r\n\x1a\n')
            self.assertFalse(supervisor.png_complete(p,2,2,8))
            header=b'\x89PNG\r\n\x1a\n'+struct.pack('>I',13)+b'IHDR'+struct.pack('>IIBBBBB',3,2,8,2,0,0,0)
            p.write_bytes(header+b'\0\0\0\0IEND\xaeB`\x82')
            self.assertFalse(supervisor.png_complete(p,2,2,8))

if __name__=='__main__':unittest.main()
