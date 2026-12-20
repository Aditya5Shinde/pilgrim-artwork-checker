"""Create host-only values once. Keep them in the ignored local directory."""
import json
from pathlib import Path
import secrets

from workflow import USERS


def main():
    folder = Path(__file__).parent / "local"
    folder.mkdir(exist_ok=True)
    env = folder / "hosting.env"
    logins = folder / "hosted-reviewers.json"
    if env.exists() or logins.exists():
        raise SystemExit("Existing hosting secrets preserved. Reuse the same values across deployments.")
    users = {name: secrets.token_urlsafe(20) for name in USERS}
    with env.open("x", encoding="utf8") as dest:
        dest.write("APP_SECRET=" + secrets.token_hex(32) + "\n")
        dest.write("REVIEW_USERS=" + json.dumps(users, separators=(",", ":")) + "\n")
    with logins.open("x", encoding="utf8") as dest:
        json.dump(users, dest, indent=2)
    for item in (env, logins):
        item.chmod(0o600)
    print("Created local/hosting.env and local/hosted-reviewers.json. Keep both private.")


if __name__ == "__main__":
    main()
