"""The queue, the database, and the real engine together."""

import subprocess
import time

from zdm.engine import Download
from zdm.models import Job, State
from zdm.queue import Queue
from zdm.store import Store


def test_pause_quit_reopen_resume_gives_a_playable_file(server, tools, root, tmp_path):
    def open_queue():
        return Queue(Store(tmp_path / "db"), lambda job, **k: Download(job, job.output_root, "/", tools, **k),
                     max_parallel=2, output_root=str(root), dispatch=calls.append_call)

    class Calls(list):
        def append_call(self, function, *args):
            self.append((function, args))

        def run_until(self, condition):
            deadline = time.time() + 40
            while not condition():
                assert time.time() < deadline
                while self:
                    function, args = self.pop(0)
                    function(*args)
                time.sleep(0.02)

    calls = Calls()
    server.delay = 0.2
    queue = open_queue()
    job = queue.add(Job(source_url=f"{server.url}/movie.mp4", site="local", title="Film", media_id="1"))
    calls.run_until(lambda: (job.progress or 0) > 0.1)
    queue.pause(job.id)
    calls.run_until(lambda: not queue.busy)
    calls.clear()
    server.delay = 0
    queue = open_queue()
    job = queue.get(job.id)
    assert job.state == State.PAUSED
    queue.resume(job.id)
    calls.run_until(lambda: job.state in (State.DONE, State.FAILED))
    assert job.state == State.DONE, job.error_detail
    subprocess.run([tools.ffmpeg, "-v", "error", "-xerror", "-i", job.output_path, "-f", "null", "-"], check=True)
