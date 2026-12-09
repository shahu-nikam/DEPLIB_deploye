import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    # set true in poduction ve rsion to ensue  
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_SECURE = False

    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "sqlite:///" + os.path.join(BASE_DIR, "instance", "deplib.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    LOG_FOLDER = os.path.join(BASE_DIR, "deploy_logs")
    MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # 50 MB max upload

    ALLOWED_EXTENSIONS = {"zip"}

    # Dynamic Port Manager
    PORT_RANGE_START = 5100
    PORT_RANGE_END = 5999

    # Auto Shutdown Manager
    IDLE_TIMEOUT_MINUTES = 15          # stop a deployment after this much inactivity
    MONITOR_INTERVAL_SECONDS = 20      # how often the background monitor sweeps deployments

    # Deployment Engine
    PIP_INSTALL_TIMEOUT = 180          # seconds allowed for `pip install -r requirements.txt`
    STARTUP_GRACE_SECONDS = 6          # time given to a new process before we check it's alive

    # First account ever registered is auto-promoted to admin (single-operator setup).
    # Disabled now that there's a fixed seeded admin account below — no regular
    # signup should ever land admin rights.
    AUTO_PROMOTE_FIRST_USER_TO_ADMIN = False

    # Platform is locked to a single admin (the owner). Nobody else can ever be
    # promoted to admin from the admin panel — see app/blueprints/admin.py.
    SINGLE_ADMIN_MODE = True


    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@deplib.local")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin@123")

    # Reverse proxy (custom subdomain-style URLs: /s/<slug>/...)
    PROXY_TIMEOUT = 15

    # Subscription plans (INR is the real currency — UPI payments settle in INR;
    # price_usd is kept only for display fallback where INR isn't shown yet)
    PLANS = {
        "free":   {"label": "Free",   "price_usd": 0,  "price_inr": 0,    "max_deployments": 2,  "custom_domain": False,
                    "idle_timeout_minutes": 15, "duration_months": None,
                    "tagline": "Get a feel for DEPLIB.",
                    "features": ["2 apps running at once", "Standard auto-shutdown (15 min idle)",
                                 "Dynamic port allocation", "Live CPU/RAM monitoring"]},
        "pro":    {"label": "Pro",    "price_usd": 10, "price_inr": 799,  "max_deployments": 6,  "custom_domain": True,
                    "idle_timeout_minutes": 60, "duration_months": 6,
                    "tagline": "For active builders shipping more than one thing.",
                    "features": ["6 apps running at once", "Custom domain per project",
                                 "Longer idle window (60 min)", "Priority ML predictions"]},
        "legend": {"label": "Legend", "price_usd": 25, "price_inr": 1999, "max_deployments": 20, "custom_domain": True,
                    "idle_timeout_minutes": 180, "duration_months": 12,
                    "tagline": "For teams and power users running everything at once.",
                    "features": ["20 apps running at once", "Custom domain per project",
                                 "Extended idle window (3 hrs)", "Priority ML predictions",
                                 "Priority support"]},
    }

    # Payment (manual QR verification -> admin approval, per the platform's current flow)
    PAYMENT_UPI_ID = os.environ.get("PAYMENT_UPI_ID", "9834390783-ad53@ibl")
    PAYMENT_PAYEE_NAME = os.environ.get("PAYMENT_PAYEE_NAME", "apex_devp.pvt")

    # Reverse proxy for custom domains
    CUSTOM_DOMAIN_SUFFIX = os.environ.get("CUSTOM_DOMAIN_SUFFIX", ".deplib.local")
