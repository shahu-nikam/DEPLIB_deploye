import os
from app import create_admin_app

app = create_admin_app()

if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "False").lower() == "true"

    app.run(
        host="0.0.0.0",
        port=5001,
        debug=debug,
        use_reloader=False
    )