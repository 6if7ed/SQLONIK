import os, json, subprocess
from pathlib import Path

root = Path(__file__).resolve().parent
os.chdir(root)
local = json.loads((root / ".local.json").read_text()) if (root / ".local.json").exists() else {}
if local.get("pg_bin"):
	ctl = str(Path(local["pg_bin"]) / "pg_ctl.exe")
	flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
	if subprocess.run(
		[ctl, "-D", local["pg_data"], "status"], capture_output=True, creationflags=flags
	).returncode:
		subprocess.run(
			[ctl, "-D", local["pg_data"], "-l", str(root / "postgres.log"), "-w", "start"],
			check=True,
			creationflags=flags,
		)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
from config.wsgi import application
from waitress import serve

(root / ".server.pid").write_text(str(os.getpid()))
print("SQLonik: http://127.0.0.1:8001", flush=True)
serve(application, host="127.0.0.1", port=8001, threads=8)
