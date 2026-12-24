"""Optional device-wide samples, independent of Ollama and training libraries."""

import subprocess
from threading import Event, Thread


def used_mib():
    try:
        value = subprocess.check_output(
            ["nvidia-smi", "--id=0", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            timeout=3, stderr=subprocess.DEVNULL)
        return int(value)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


class GpuMonitor:
    def __init__(self):
        self.stop = Event()
        self.samples = []
        self.worker = Thread(target=self.poll, daemon=True)

    def measure(self):
        value = used_mib()
        if value is not None:
            self.samples.append(value)

    def poll(self):
        while not self.stop.wait(1):
            self.measure()

    def __enter__(self):
        self.measure()
        self.worker.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.worker.join()
        self.measure()

    def stats(self):
        return dict(device=0, samples=len(self.samples), first_used_mib=self.samples[0] if self.samples else None,
                    sampled_peak_used_mib=max(self.samples, default=None))
