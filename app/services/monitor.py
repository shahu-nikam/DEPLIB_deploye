"""
Module 6 - Server Monitor

Reads live process stats (CPU%, RAM, uptime, status) for a running
deployment's PID using psutil. Used both by the dashboard's polling
endpoint and by the Auto Shutdown Manager to judge idleness.
"""
import psutil
from datetime import datetime


def is_process_alive(pid):
    if not pid:
        return False
    try:
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def get_stats(pid):
    """
    Returns a dict of live stats for a PID, or None if the process is gone.
    cpu_percent uses a 0.1s sample so the dashboard shows real, moving numbers.
    """
    if not pid:
        return None
    try:
        p = psutil.Process(pid)
        with p.oneshot():
            cpu = p.cpu_percent(interval=0.1)
            mem = p.memory_info().rss / (1024 * 1024)  # MB
            create_time = datetime.fromtimestamp(p.create_time())
            uptime_seconds = (datetime.now() - create_time).total_seconds()
            status = p.status()
        return {
            "cpu_percent": round(cpu, 1),
            "memory_mb": round(mem, 1),
            "uptime_seconds": int(uptime_seconds),
            "status": status,
            "alive": True,
        }
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return {"alive": False}


def kill_process(pid, timeout=5):
    """Gracefully terminate, escalating to kill if it doesn't stop in time."""
    if not pid:
        return
    try:
        p = psutil.Process(pid)
        p.terminate()
        try:
            p.wait(timeout=timeout)
        except psutil.TimeoutExpired:
            p.kill()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        pass
