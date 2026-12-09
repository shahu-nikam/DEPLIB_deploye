"""
Module 7 - Auto Shutdown Manager

Runs as a daemon thread inside the Flask process. On each sweep it:
  1. Confirms every "running" deployment's PID is actually still alive
     (marks it failed/stopped if the process died on its own).
  2. Compares each deployment's last_activity timestamp against
     IDLE_TIMEOUT_MINUTES and stops anything that's been idle too long,
     releasing its port and logging the shutdown.

`last_activity` is refreshed whenever a user views that deployment's
detail page, polls its live stats, or downloads its logs - i.e. any
sign someone is actually using it right now.
"""
import time
import threading
from datetime import datetime, timedelta

_thread = None
_stop_flag = threading.Event()


def _sweep_once(app):
    from app.extensions import db
    from app.models import Deployment, ActivityLog
    from app.services import monitor, port_manager

    with app.app_context():
        default_cutoff = timedelta(minutes=app.config["IDLE_TIMEOUT_MINUTES"])
        running = Deployment.query.filter_by(status="running").all()

        for dep in running:
            if not monitor.is_process_alive(dep.pid):
                dep.status = "failed"
                dep.failure_reason = "Process exited unexpectedly."
                dep.stopped_at = datetime.utcnow()

                if dep.assigned_port:
                    port_manager.release_port(dep.assigned_port)

                dep.assigned_port = None
                dep.pid = None
                dep.ended_by = "crash"

                db.session.add(
                    ActivityLog(
                        deployment_id=dep.id,
                        action="Process died unexpectedly — marked failed."
                    )
                )
                continue

            # Idle window is plan-dependent (Free/Pro/Legend each get a different allowance)
            try:
                owner = dep.project.owner
                plan_minutes = owner.plan_limits["idle_timeout_minutes"]
                idle_cutoff = timedelta(minutes=plan_minutes)
            except Exception:
                idle_cutoff = default_cutoff

            reference = dep.last_activity or dep.started_at or datetime.utcnow()
            if datetime.utcnow() - reference > idle_cutoff:
                monitor.kill_process(dep.pid)

                dep.status = "stopped"
                dep.stopped_at = datetime.utcnow()

                if dep.assigned_port:
                    port_manager.release_port(dep.assigned_port)

                dep.assigned_port = None
                dep.pid = None
                # dep.ended_by = "auto_shutdown"

                db.session.add(
                    ActivityLog(
                        deployment_id=dep.id,
                        action=f"Auto-stopped after {int(idle_cutoff.total_seconds()//60)} minutes idle. Memory released."
                    )
                )

        db.session.commit()


def _loop(app):
    interval = app.config["MONITOR_INTERVAL_SECONDS"]
    while not _stop_flag.is_set():
        try:
            _sweep_once(app)
        except Exception as exc:  # never let the watchdog die silently
            app.logger.error(f"[auto_shutdown] sweep failed: {exc}")
        _stop_flag.wait(interval)


def start_background_monitor(app):
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop_flag.clear()
    _thread = threading.Thread(target=_loop, args=(app,), daemon=True, name="auto-shutdown-monitor")
    _thread.start()


def stop_background_monitor():
    _stop_flag.set()
