import os
import shutil
import threading
from datetime import datetime

from flask import (
    Blueprint, render_template, redirect, url_for, flash, request,
    jsonify, current_app, send_file, abort
)
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Project, Deployment, ActivityLog, MLData, SubscriptionRequest
from app.services import port_manager, deployment_engine, monitor, ml_engine

bp = Blueprint("dashboard", __name__)


def _log(deployment_id, action):
    db.session.add(ActivityLog(deployment_id=deployment_id, action=action))


def _owned_project_or_404(project_id):
    project = Project.query.get_or_404(project_id)
    if project.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    return project


def _owned_deployment_or_404(deployment_id):
    dep = Deployment.query.get_or_404(deployment_id)
    if dep.project.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    return dep


@bp.route("/dashboard")
@login_required
def index():
    if current_user.is_admin:
        from flask import redirect, url_for
        return redirect(url_for("admin.index"))

    current_user.enforce_plan_expiry()

    projects = Project.query.filter_by(user_id=current_user.id).order_by(Project.upload_date.desc()).all()

    running = current_user.running_deployment_count()
    total_deployments = sum(len(p.deployments) for p in projects)
    limits = current_user.plan_limits

    pending_request = SubscriptionRequest.query.filter_by(
        user_id=current_user.id, status="pending"
    ).order_by(SubscriptionRequest.created_at.desc()).first()
    last_approved_request = SubscriptionRequest.query.filter_by(
        user_id=current_user.id, status="approved"
    ).order_by(SubscriptionRequest.reviewed_at.desc()).first()

    # Subscription is "active" whenever the user is on a paid plan — that only
    # ever happens once an admin verifies a payment and approves the request.
    subscription_active = current_user.plan != "free"

    return render_template(
        "dashboard.html",
        projects=projects,
        running_count=running,
        total_deployments=total_deployments,
        limits=limits,
        idle_timeout=limits["idle_timeout_minutes"],
        subscription_active=subscription_active,
        pending_request=pending_request,
        last_approved_request=last_approved_request,
        plans=current_app.config["PLANS"],
    )


@bp.route("/project/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        file = request.files.get("project_zip")
        if not file or file.filename == "":
            flash("Choose a ZIP file to upload.", "error")
            return redirect(url_for("dashboard.upload"))

        filename = secure_filename(file.filename)
        if not filename.lower().endswith(".zip"):
            flash("Only .zip archives are accepted.", "error")
            return redirect(url_for("dashboard.upload"))

        project_name = request.form.get("project_name", "").strip() or filename.rsplit(".", 1)[0]
        custom_domain = request.form.get("custom_domain", "").strip().lower() or None

        if custom_domain and not current_user.plan_limits["custom_domain"]:
            flash("Custom domains are a Pro/Legend feature — upgrade your plan to use one. Uploading without it for now.", "info")
            custom_domain = None

        if custom_domain:
            suffix = current_app.config["CUSTOM_DOMAIN_SUFFIX"]
            if not custom_domain.endswith(suffix):
                custom_domain = f"{custom_domain}{suffix}"
            if Project.query.filter_by(custom_domain=custom_domain).first():
                flash(f"Domain {custom_domain} is already taken — uploaded without a custom domain.", "info")
                custom_domain = None

        tmp_dir = os.path.join(current_app.config["UPLOAD_FOLDER"], "_incoming")
        os.makedirs(tmp_dir, exist_ok=True)
        tmp_zip_path = os.path.join(tmp_dir, f"{current_user.id}_{int(datetime.utcnow().timestamp())}_{filename}")
        file.save(tmp_zip_path)

        try:
            report = deployment_engine.validate_zip_structure(tmp_zip_path)
        except deployment_engine.ValidationError as e:
            os.remove(tmp_zip_path)
            flash(str(e), "error")
            return redirect(url_for("dashboard.upload"))

        user_dir = os.path.join(current_app.config["UPLOAD_FOLDER"], f"user_{current_user.id}")
        timestamp = int(datetime.utcnow().timestamp())
        project_dir = os.path.join(user_dir, secure_filename(f"{project_name}_{timestamp}"))
        deployment_engine.extract_project(tmp_zip_path, project_dir)
        os.remove(tmp_zip_path)

        dependency_count = deployment_engine.count_dependencies(project_dir)

        project = Project(
            user_id=current_user.id,
            project_name=project_name,
            project_path=project_dir,
            file_count=report["file_count"],
            size_kb=report["size_kb"],
            dependency_count=dependency_count,
            custom_domain=custom_domain,
        )
        db.session.add(project)
        db.session.commit()

        if report.get("missing_recommended"):
            flash(
                f"Uploaded — note: no {', '.join(report['missing_recommended'])} folder found. "
                "That's fine if your app doesn't need it.",
                "info",
            )
        else:
            flash("Project uploaded and validated.", "success")

        return redirect(url_for("dashboard.project_detail", project_id=project.id))

    return render_template("upload.html")


@bp.route("/project/<int:project_id>")
@login_required
def project_detail(project_id):
    project = _owned_project_or_404(project_id)

    prediction = ml_engine.predict(
        project_size_kb=project.size_kb,
        file_count=project.file_count,
        dependency_count=project.dependency_count,
        app=current_app._get_current_object(),
    )

    deployments = sorted(project.deployments, key=lambda d: d.id, reverse=True)
    limits = current_user.plan_limits
    return render_template(
        "project_detail.html",
        project=project,
        deployments=deployments,
        prediction=prediction,
        limits=limits,
        running_count=current_user.running_deployment_count(),
        domain_suffix=current_app.config["CUSTOM_DOMAIN_SUFFIX"],
    )


@bp.route("/project/<int:project_id>/domain", methods=["POST"])
@login_required
def set_domain(project_id):
    project = _owned_project_or_404(project_id)

    if not current_user.plan_limits["custom_domain"]:
        flash("Custom domains are available on Pro and Legend plans.", "error")
        return redirect(url_for("dashboard.project_detail", project_id=project.id))

    raw = request.form.get("custom_domain", "").strip().lower()
    if not raw:
        project.custom_domain = None
        db.session.commit()
        flash("Custom domain removed.", "info")
        return redirect(url_for("dashboard.project_detail", project_id=project.id))

    suffix = current_app.config["CUSTOM_DOMAIN_SUFFIX"]
    domain = raw if raw.endswith(suffix) else f"{raw}{suffix}"

    existing = Project.query.filter_by(custom_domain=domain).first()
    if existing and existing.id != project.id:
        flash(f"{domain} is already taken.", "error")
        return redirect(url_for("dashboard.project_detail", project_id=project.id))

    project.custom_domain = domain
    db.session.commit()
    flash(f"Custom domain set to {domain}.", "success")
    return redirect(url_for("dashboard.project_detail", project_id=project.id))


def _run_deployment_job(app, deployment_id, project_path):
    """
    Runs in a background thread so the HTTP request returns immediately and
    the UI can show a live 'deploying...' timer while this works.
    """
    with app.app_context():
        deployment = Deployment.query.get(deployment_id)
        if not deployment:
            return
        try:
            preferred_port = app.config["PORT_RANGE_START"]
            port, was_busy = port_manager.find_free_port(
                preferred_port, app.config["PORT_RANGE_START"], app.config["PORT_RANGE_END"],
            )
            _log(deployment.id, f"Port {preferred_port} busy — allocated {port}." if was_busy else f"Allocated port {port}.")
            db.session.commit()

            log_path = os.path.join(app.config["LOG_FOLDER"], f"deployment_{deployment.id}.log")
            os.makedirs(app.config["LOG_FOLDER"], exist_ok=True)

            _log(deployment.id, "Building virtual environment and installing dependencies…")
            db.session.commit()

            venv_python = deployment_engine.build_virtualenv(
                project_path, timeout=app.config["PIP_INSTALL_TIMEOUT"], log_file=log_path,
            )
            process = deployment_engine.launch_flask_app(project_path, venv_python, port, log_path)

            deployment.assigned_port = port
            deployment.pid = process.pid
            deployment.status = "running"
            deployment.started_at = datetime.utcnow()
            deployment.touch()
            _log(deployment.id, f"Started (PID {process.pid}) on port {port}.")
            db.session.commit()

        except deployment_engine.ValidationError as e:
            deployment.status = "failed"
            deployment.failure_reason = str(e)
            _log(deployment.id, f"Failed: {e}")
            db.session.commit()
        except Exception as e:
            deployment.status = "failed"
            deployment.failure_reason = str(e)[:490]
            _log(deployment.id, f"Failed: {e}")
            db.session.commit()


@bp.route("/project/<int:project_id>/deploy", methods=["POST"])
@login_required
def deploy(project_id):
    project = _owned_project_or_404(project_id)

    limits = current_user.plan_limits
    if current_user.running_deployment_count() >= limits["max_deployments"]:
        flash(
            f"Your {limits['label']} plan allows {limits['max_deployments']} apps running at once. "
            "Stop one first, or upgrade your plan.",
            "error",
        )
        return redirect(url_for("dashboard.project_detail", project_id=project.id))

    deployment = Deployment(project_id=project.id, status="starting", started_at=datetime.utcnow())
    db.session.add(deployment)
    db.session.commit()
    _log(deployment.id, "Deployment requested.")
    db.session.commit()

    app_obj = current_app._get_current_object()
    thread = threading.Thread(
        target=_run_deployment_job,
        args=(app_obj, deployment.id, project.project_path),
        daemon=True,
    )
    thread.start()

    flash("Deployment started — building environment now.", "info")
    return redirect(url_for("dashboard.project_detail", project_id=project.id))


@bp.route("/deployment/<int:deployment_id>/stop", methods=["POST"])
@login_required
def stop(deployment_id):
    dep = _owned_deployment_or_404(deployment_id)
    monitor.kill_process(dep.pid)
    if dep.assigned_port:
        port_manager.release_port(dep.assigned_port)

    dep.assigned_port = None
    dep.pid = None
    dep.status = "stopped"
    dep.stopped_at = datetime.utcnow()
    dep.ended_by = "user"
    _log(dep.id, "Stopped manually. Port released.")
    db.session.commit()
    flash("Deployment stopped.", "info")
    return redirect(url_for("dashboard.project_detail", project_id=dep.project_id))


@bp.route("/deployment/<int:deployment_id>/restart", methods=["POST"])
@login_required
def restart(deployment_id):
    dep = _owned_deployment_or_404(deployment_id)
    project = dep.project

    if dep.status == "running":
        monitor.kill_process(dep.pid)
        if dep.assigned_port:
            port_manager.release_port(dep.assigned_port)
        _log(dep.id, "Stopped for restart.")
    else:
        limits = current_user.plan_limits
        if current_user.running_deployment_count() >= limits["max_deployments"]:
            flash(
                f"Your {limits['label']} plan allows {limits['max_deployments']} apps running at once. "
                "Stop one first, or upgrade your plan.",
                "error",
            )
            return redirect(url_for("dashboard.project_detail", project_id=project.id))

    dep.status = "starting"
    dep.assigned_port = None
    dep.pid = None
    dep.started_at = datetime.utcnow()
    dep.stopped_at = None
    db.session.commit()

    app_obj = current_app._get_current_object()
    thread = threading.Thread(
        target=_run_deployment_job,
        args=(app_obj, dep.id, project.project_path),
        daemon=True,
    )
    thread.start()

    flash("Restarting — building environment now.", "info")
    return redirect(url_for("dashboard.project_detail", project_id=dep.project_id))


@bp.route("/deployment/<int:deployment_id>/delete", methods=["POST"])
@login_required
def delete_deployment(deployment_id):
    dep = _owned_deployment_or_404(deployment_id)
    project_id = dep.project_id
    if dep.pid:
        monitor.kill_process(dep.pid)

    if dep.assigned_port:
        port_manager.release_port(dep.assigned_port)
    db.session.delete(dep)
    db.session.commit()
    flash("Deployment removed.", "info")
    return redirect(url_for("dashboard.project_detail", project_id=project_id))


@bp.route("/project/<int:project_id>/delete", methods=["POST"])
@login_required
def delete_project(project_id):
    project = _owned_project_or_404(project_id)
    for dep in project.deployments:
        if dep.pid:
            monitor.kill_process(dep.pid)

        if dep.assigned_port:
            port_manager.release_port(dep.assigned_port)
    shutil.rmtree(project.project_path, ignore_errors=True)
    db.session.delete(project)
    db.session.commit()
    flash("Project deleted.", "info")
    return redirect(url_for("dashboard.index"))


@bp.route("/deployment/<int:deployment_id>/status")
@login_required
def status(deployment_id):
    """Polled by the dashboard UI every few seconds for live stats + deploy timer."""
    dep = _owned_deployment_or_404(deployment_id)

    if dep.status == "starting":
        elapsed = (datetime.utcnow() - dep.started_at).total_seconds() if dep.started_at else 0
        latest_log = ActivityLog.query.filter_by(deployment_id=dep.id).order_by(ActivityLog.timestamp.desc()).first()
        return jsonify({
            "status": "starting",
            "elapsed_seconds": round(elapsed, 1),
            "step": latest_log.action if latest_log else "Starting…",
        })

    if dep.status != "running":
        return jsonify({"status": dep.status, "failure_reason": dep.failure_reason})

    dep.touch()  # viewing live stats counts as activity
    db.session.commit()

    stats = monitor.get_stats(dep.pid)
    if not stats or not stats.get("alive"):
        return jsonify({"status": "failed"})

    return jsonify({"status": "running", **stats, "port": dep.assigned_port})


@bp.route("/deployment/<int:deployment_id>/logs")
@login_required
def logs(deployment_id):
    dep = _owned_deployment_or_404(deployment_id)
    dep.touch()
    db.session.commit()

    log_path = os.path.join(current_app.config["LOG_FOLDER"], f"deployment_{dep.id}.log")
    content = ""
    if os.path.exists(log_path):
        with open(log_path, "r", errors="ignore") as f:
            content = f.read()[-20000:]  # last ~20kb

    activity = sorted(dep.logs, key=lambda l: l.timestamp, reverse=True)
    return render_template("logs.html", deployment=dep, content=content, activity=activity)


@bp.route("/deployment/<int:deployment_id>/logs/download")
@login_required
def download_logs(deployment_id):
    dep = _owned_deployment_or_404(deployment_id)
    log_path = os.path.join(current_app.config["LOG_FOLDER"], f"deployment_{dep.id}.log")
    if not os.path.exists(log_path):
        abort(404)
    return send_file(log_path, as_attachment=True, download_name=f"deployment_{dep.id}.log")
