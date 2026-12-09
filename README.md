# DEPLIB

**DEPLIB** is an intelligent Flask application deployment and dynamic server management platform.

Upload a Flask project as a ZIP, click **Deploy**, and DEPLIB validates the project, creates an isolated virtual environment, installs its dependencies, automatically assigns a free port, launches the application, monitors its resource usage, and automatically stops inactive deployments.

---

## Features

* Flask project ZIP upload and validation
* Automatic project extraction
* Isolated virtual environment for every deployed project
* Automatic dependency installation
* Dynamic port allocation
* Live CPU, RAM, uptime and process monitoring
* Automatic idle deployment shutdown
* Deployment logs
* Project and deployment management
* ML-based startup-time prediction
* ML-based deployment success prediction
* User authentication
* Separate admin control panel
* Subscription plans
* Manual UPI payment verification workflow
* Help & support ticket system
* Project slug-based reverse proxy
* Per-user project isolation
* Configurable deployment limits

---

## Requirements

* Python 3.9+
* `pip`
* Internet access for installing Python dependencies
* Operating system capable of creating Python virtual environments
* Sufficient permissions to create processes and listen on ports

For production deployment, a proper application server and reverse proxy are recommended instead of Flask's development server.

---

## Project Setup

### 1. Clone the repository

```bash
git clone <your-private-repository-url>
cd deplib_app
```

### 2. Create a virtual environment

#### Windows

```bash
python -m venv .venv
.venv\Scripts\activate
```

#### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file for local development or configure environment variables through your hosting provider.

Example:

```env
FLASK_DEBUG=False

SECRET_KEY=replace-with-a-long-random-secret

ADMIN_USERNAME=admin
ADMIN_EMAIL=admin@example.com
ADMIN_PASSWORD=replace-with-a-strong-password

PAYMENT_UPI_ID=your-upi-id@bank
PAYMENT_PAYEE_NAME=DEPLIB

DATABASE_URL=sqlite:///instance/deplib.db
```

> Never commit `.env` or real passwords, API keys, payment credentials, or other secrets to GitHub.

---

# Running DEPLIB

DEPLIB uses two Flask processes:

### Main application

The main application runs on port **5000**.

```bash
python run.py
```

Open:

```text
http://127.0.0.1:5000
```

The main application handles:

* User registration and login
* Dashboard
* Project upload
* Deployment
* Deployment monitoring
* Billing
* Help & support
* User-facing project management

### Admin application

The separate admin application runs on port **5001**.

```bash
python run_admin.py
```

Open:

```text
http://127.0.0.1:5001
```

The admin application provides the separate admin control panel.

The admin application uses a separate session cookie so that the user-facing application and admin application can maintain independent browser sessions.

---

# Environment Configuration

The main configuration is located in:

```text
config.py
```

Important production settings include:

| Setting                    | Purpose                         |
| -------------------------- | ------------------------------- |
| `SECRET_KEY`               | Flask session/security key      |
| `DATABASE_URL`             | Database connection             |
| `ADMIN_USERNAME`           | Seeded admin username           |
| `ADMIN_EMAIL`              | Seeded admin email              |
| `ADMIN_PASSWORD`           | Seeded admin password           |
| `PAYMENT_UPI_ID`           | Payment receiving UPI ID        |
| `PAYMENT_PAYEE_NAME`       | UPI payee name                  |
| `PORT_RANGE_START`         | First deployment port           |
| `PORT_RANGE_END`           | Last deployment port            |
| `IDLE_TIMEOUT_MINUTES`     | Default idle timeout            |
| `MONITOR_INTERVAL_SECONDS` | Auto-shutdown monitor interval  |
| `PIP_INSTALL_TIMEOUT`      | Dependency installation timeout |
| `MAX_CONTENT_LENGTH`       | Maximum uploaded ZIP size       |

---

# Database

By default, DEPLIB can use SQLite for local development:

```text
sqlite:///instance/deplib.db
```

The application also supports configuring the database through:

```env
DATABASE_URL=...
```

For a real production deployment with multiple users and concurrent database activity, PostgreSQL is recommended.

The PostgreSQL migration can be configured later without changing the application's overall architecture.

---

# Admin Account

DEPLIB now uses a **fixed seeded admin account** rather than automatically promoting the first registered user.

Configure it through environment variables:

```env
ADMIN_USERNAME=admin
ADMIN_EMAIL=admin@example.com
ADMIN_PASSWORD=your-strong-password
```

The admin account is created automatically when the application starts if it does not already exist.

The platform uses:

```python
SINGLE_ADMIN_MODE = True
```

This keeps the platform restricted to a single primary administrator.

Normal users registering through the application do **not** automatically receive administrator privileges.

---

# Deploying a Flask Application

A deployable ZIP must contain at least:

```text
app.py
requirements.txt
```

Recommended structure:

```text
my-flask-app/
├── app.py
├── requirements.txt
├── templates/
└── static/
```

The application should expose a Flask instance named:

```python
app = Flask(__name__)
```

DEPLIB launches the application through Flask and automatically assigns its deployment port.

---

# Deployment Process

When a user clicks **Deploy**, DEPLIB performs the following steps:

1. Validates the uploaded ZIP.
2. Checks for required files.
3. Extracts the project into the user's workspace.
4. Creates an isolated `.venv`.
5. Installs the project's `requirements.txt`.
6. Ensures Flask is installed.
7. Requests a free port from the Dynamic Port Manager.
8. Starts the Flask application on the assigned port.
9. Records the process ID.
10. Records deployment logs.
11. Monitors CPU, RAM, uptime and process status.
12. Records deployment information for ML predictions.
13. Automatically stops deployments after their configured idle period.

---

# Dynamic Port Manager

Deployment ports are managed separately from DEPLIB's own application ports.

DEPLIB uses:

```text
5000 → Main application
5001 → Admin application
5100–5999 → User deployments
```

The Dynamic Port Manager:

* Checks whether a port is available
* Tries to use the requested/preferred port
* Scans the configured range when necessary
* Prevents simultaneous deployments from receiving the same reserved port
* Releases ports after deployments stop

---

# Deployment Monitoring

DEPLIB uses `psutil` to monitor running deployment processes.

The dashboard can display:

* CPU usage
* Memory usage
* Uptime
* Process status
* Whether the deployment is alive

The monitor also helps the Auto Shutdown Manager determine whether a deployment process has stopped unexpectedly.

---

# Automatic Shutdown

DEPLIB contains a background Auto Shutdown Manager.

It periodically checks running deployments.

If a process:

* Dies unexpectedly → the deployment is marked as failed.
* Remains inactive for the configured idle period → the deployment is stopped automatically.

The idle timeout is plan-dependent.

Current defaults:

| Plan   | Idle Timeout |
| ------ | -----------: |
| Free   |   15 minutes |
| Pro    |   60 minutes |
| Legend |  180 minutes |

When a deployment is automatically stopped, its assigned port is released.

---

# Machine Learning Engine

DEPLIB includes an ML engine that predicts:

* Expected application startup time
* Probability of successful deployment

The engine uses:

### Startup-time model

```text
RandomForestRegressor
```

### Success prediction model

```text
LogisticRegression
```

The models initially train on a generated dataset and can later incorporate real deployment history stored in the `ml_data` database table.

Saved models are stored in the `instance/` directory.

The ML engine also handles incompatible or corrupted saved model files by falling back to retraining.

---

# Subscription Plans

DEPLIB currently provides three plans:

| Plan   |  Price | Concurrent Deployments | Custom Domain/Slug | Idle Timeout |
| ------ | -----: | ---------------------: | ------------------ | -----------: |
| Free   |     ₹0 |                      2 | No                 |       15 min |
| Pro    |   ₹799 |                      6 | Yes                |       60 min |
| Legend | ₹1,999 |                     20 | Yes                |      180 min |

### Free

* 2 apps running at once
* 15-minute idle timeout
* Dynamic port allocation
* Live CPU/RAM monitoring

### Pro

* 6 apps running at once
* Custom project slug
* 60-minute idle timeout
* Priority ML predictions
* 6-month plan duration

### Legend

* 20 apps running at once
* Custom project slug
* 180-minute idle timeout
* Priority ML predictions
* Priority support
* 12-month plan duration

---

# Billing and UPI Payment

DEPLIB currently uses a **manual payment verification workflow** rather than an automated payment gateway.

The flow is:

1. User opens `/billing/pricing`.
2. User selects Pro or Legend.
3. DEPLIB generates a UPI QR code.
4. User completes the payment using their UPI application.
5. User submits the transaction/reference information.
6. A `SubscriptionRequest` is created with `pending` status.
7. An administrator reviews the request.
8. The administrator approves or rejects it.
9. After approval, the user's plan is updated.

Configure the payment information through environment variables:

```env
PAYMENT_UPI_ID=your-upi-id@bank
PAYMENT_PAYEE_NAME=DEPLIB
```

Do not hard-code real payment credentials into source code.

---

# Admin Control Panel

The admin panel runs as a separate Flask process.

```text
http://127.0.0.1:5001
```

The admin application shares the same database with the main application.

This allows administrators to work with live platform data while keeping the admin interface separated from the normal user dashboard.

The admin application does not start the deployment monitor or ML engine again, preventing duplicate background workers.

---

# Help & Support

Users can create support tickets from the Help section.

Tickets can contain:

* Subject
* Message
* Category
* Status
* Follow-up messages

Supported ticket categories include:

```text
general
billing
deployment
account
```

Users can also submit cancellation and refund requests through the support system.

---

# Project Slug / Reverse Proxy

Pro and Legend projects can use a project slug such as:

```text
/s/my-app/
```

DEPLIB maps the slug to the currently running deployment.

For example:

```text
/s/my-app/
        ↓
Project
        ↓
Running Deployment
        ↓
Dynamic Port
        ↓
Flask Application
```

If a deployment restarts and receives another port, the slug can continue pointing to the currently running deployment.

### Important limitation

This is **not a real internet custom domain**.

A real domain such as:

```text
myapp.com
```

requires:

* A registered domain
* DNS configuration
* A public server
* HTTPS/TLS
* A reverse proxy such as Nginx or Caddy
* Host-based routing

The current `/s/<slug>/` system is a project-slug reverse proxy implemented inside DEPLIB.

---

# Security

Before deploying DEPLIB publicly:

* Set `FLASK_DEBUG=False`
* Use a strong random `SECRET_KEY`
* Use a strong admin password
* Keep `.env` out of Git
* Keep the GitHub repository private if it contains project-specific information
* Never commit payment credentials or database passwords
* Use HTTPS in production
* Use PostgreSQL for production-scale database usage
* Put Nginx/Caddy or another production reverse proxy in front
* Use a production WSGI server instead of Flask's development server
* Restrict unnecessary public ports

For production, the cookie security settings should be enabled appropriately for HTTPS:

```python
SESSION_COOKIE_SECURE = True
REMEMBER_COOKIE_SECURE = True
```

---

# Project Structure

```text
deplib_app/
│
├── app/
│   ├── __init__.py
│   ├── models.py
│   ├── extensions.py
│   │
│   ├── blueprints/
│   │   ├── auth.py
│   │   ├── dashboard.py
│   │   ├── billing.py
│   │   ├── admin.py
│   │   ├── proxy.py
│   │   └── help.py
│   │
│   ├── services/
│   │   ├── port_manager.py
│   │   ├── deployment_engine.py
│   │   ├── monitor.py
│   │   ├── auto_shutdown.py
│   │   ├── ml_engine.py
│   │   └── qr_service.py
│   │
│   ├── templates/
│   └── static/
│
├── data/
│   └── deployment_training_data.csv
│
├── instance/
│   ├── deplib.db
│   ├── startup_time_model.joblib
│   ├── success_model.joblib
│   └── model_meta.joblib
│
├── uploads/
├── deploy_logs/
│
├── config.py
├── requirements.txt
├── run.py
├── run_admin.py
├── README.md
└── .gitignore
```

Generated runtime data such as uploaded projects, deployment logs, database files and trained model files should generally not be committed to Git unless there is a specific reason to version them.

---

# Production Deployment

For a real public deployment, the recommended architecture is:

```text
Internet
   │
   ▼
HTTPS / Domain
   │
   ▼
Nginx / Caddy
   │
   ├──────────────► DEPLIB Main App
   │                   Port 5000
   │
   └──────────────► Admin App
                       Port 5001

DEPLIB
   │
   ├── PostgreSQL
   ├── Deployment Manager
   ├── Auto Shutdown Manager
   ├── ML Engine
   └── User Applications
          │
          ├── 5100
          ├── 5101
          ├── 5102
          └── ...
```

Flask's built-in development server is suitable for local development and testing. For public production traffic, use a production WSGI server and reverse proxy.

---

# Current Limitations

DEPLIB is currently designed as a lightweight deployment platform and has some infrastructure limitations:

* User applications currently run as local processes.
* Deployment ports are allocated from a configured local port range.
* Manual UPI verification is not an automated payment gateway.
* Project slugs are not real DNS domains.
* PostgreSQL production setup is configurable but should be completed before scaling.
* Production HTTPS and reverse-proxy infrastructure must be configured at the hosting level.

---

# Development

Start the main application:

```bash
python run.py
```

Start the admin application in another terminal:

```bash
python run_admin.py
```

For development:

```env
FLASK_DEBUG=True
```

For production:

```env
FLASK_DEBUG=False
```

---

# License

This project is currently intended for educational, personal, and development use.

Add your preferred open-source or proprietary license here before publishing the repository publicly.
