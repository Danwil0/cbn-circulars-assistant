"""Start the website on Hugging Face Spaces.

Free Spaces run `python app.py` and expect a web server on port 7860. This file
prepares the Django site (database tables, document list, CSS and JavaScript)
and then hands over to gunicorn, which serves it.
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

env = os.environ
env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), str(ROOT / "web"), env.get("PYTHONPATH", "")])
env.setdefault("CBN_RAG_OCR", "false")
env.setdefault("DAILY_QUESTION_LIMIT", "20")
# The database is wiped whenever the Space restarts, so a new key each start is fine.
env.setdefault("DJANGO_SECRET_KEY", secrets.token_urlsafe(50))

manage = [sys.executable, str(ROOT / "web" / "manage.py")]
for command in (["migrate", "--noinput"], ["sync_circulars"], ["collectstatic", "--noinput"]):
    subprocess.run(manage + command, check=True, env=env)

os.execvpe(
    sys.executable,
    [sys.executable, "-m", "gunicorn", "--chdir", str(ROOT / "web"), "config.wsgi",
     "--bind", "0.0.0.0:7860", "--workers", "1", "--threads", "4", "--timeout", "120"],
    env,
)
