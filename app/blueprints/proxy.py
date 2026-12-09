"""
Custom "domain" reverse proxy.

Real DNS-backed custom domains (yourapp.com -> your server) need a domain
you own, a DNS record, and a reverse proxy like nginx in front of this
whole platform — that's an infrastructure/hosting-provider setup, not
something a local app can grant on its own. What DEPLiB *can* actually
do, and does here for real: give each project a stable, memorable slug
(project.custom_domain, e.g. "my-app.DEPLiB.local") and transparently
forward any request under /s/<slug>/ to whichever port that project's
currently-running deployment is listening on — so the slug keeps working
even after a restart moves the app to a different port.

In production you'd point real DNS + nginx `server_name` blocks at this
same slug-lookup logic instead of the /s/ path prefix.
"""
import requests
from flask import Blueprint, request, Response, current_app, abort

from app.models import Project, Deployment

bp = Blueprint("proxy", __name__, url_prefix="/s")

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "content-encoding", "content-length",
}


def _find_running_port(slug):
    suffix = current_app.config["CUSTOM_DOMAIN_SUFFIX"]
    domain = slug if slug.endswith(suffix) else f"{slug}{suffix}"
    project = Project.query.filter_by(custom_domain=domain).first()
    if not project:
        return None
    dep = (
        Deployment.query.filter_by(project_id=project.id, status="running")
        .order_by(Deployment.id.desc())
        .first()
    )
    return dep.assigned_port if dep else None

@bp.route("/<slug>/", defaults={"subpath": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
@bp.route("/<slug>/<path:subpath>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def serve(slug, subpath):
    port = _find_running_port(slug)
    if not port:
        abort(404, description=f"No running deployment behind /s/{slug}/ right now.")

    target = f"http://127.0.0.1:{port}/{subpath}"

    try:
        upstream = requests.request(
            method=request.method,
            url=target,
            headers={k: v for k, v in request.headers if k.lower() != "host"},
            params=request.args,
            data=request.get_data(),
            cookies=request.cookies,
            allow_redirects=False,
            timeout=current_app.config["PROXY_TIMEOUT"],
        )
    except requests.RequestException:
        current_app.logger.exception("Proxy request to deployment failed")
        abort(502, description="The deployed application is currently unavailable.")

    headers = [(k, v) for k, v in upstream.raw.headers.items() if k.lower() not in HOP_BY_HOP]
    return Response(upstream.content, status=upstream.status_code, headers=headers)
