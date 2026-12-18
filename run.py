"""Start the prototype:  python run.py   then open http://127.0.0.1:5000"""
import os

from parking.app_context import build_context, seed
from parking.web_app import create_app

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

ctx = build_context(DATA_DIR)
seed(ctx)
app = create_app(ctx, secret_key=os.environ.get("SECRET_KEY", "dev-only-change-me"))

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
