"""Start the standalone shopping stack. Requires Python 3 and Docker Compose v2+."""
import argparse
import os
from pathlib import Path
import secrets
import subprocess

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env.release")
    parser.add_argument("--project", default="shopping-agent-release")
    args = parser.parse_args()
    env_file = args.env_file.resolve()
    if not env_file.exists():
        keys = ("POSTGRES_PASSWORD", "POSTGRES_APP_PASSWORD", "REDIS_PASSWORD", "JWT_SECRET_KEY",
                "SEED_DEMO_A_PASSWORD", "SEED_DEMO_B_PASSWORD")
        lines = [f"{key}={secrets.token_urlsafe(36)}" for key in keys]
        lines += ["DEEPSEEK_API_KEY=", "DEEPSEEK_MODEL=deepseek-flash", "WEB_PORT=8080"]
        with os.fdopen(os.open(env_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w",
                       encoding="utf-8", newline="\n") as out:
            out.write("\n".join(lines) + "\n")
    cmd = ["docker", "compose", "--project-name", args.project, "--env-file", str(env_file),
           "-f", "compose.release.yaml", "up", "-d", "--build", "--wait", "--wait-timeout", "1200"]
    subprocess.run(cmd, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
