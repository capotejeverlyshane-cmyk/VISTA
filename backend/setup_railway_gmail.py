"""Interactive, local-only setup for the VISTA production Gmail sender."""
import json
import os
import shutil
import subprocess
import tkinter as tk
from email.utils import parseaddr
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

from dotenv import dotenv_values
from google_auth_oauthlib.flow import InstalledAppFlow

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "d9cad73c-2e47-47df-94ee-0467433cab63"
SERVICE = "3fc467e0-43cc-475d-ab17-938d2ada991e"
SCOPE = "https://www.googleapis.com/auth/gmail.send"


def authorize(filename, sender):
    desktop = json.loads(Path(filename).read_text(encoding="utf-8-sig"))["installed"]
    if not desktop["client_id"].endswith(".apps.googleusercontent.com"):
        raise ValueError("Select the Google Cloud desktop client.")
    # Always use Google's endpoints. The downloaded file supplies only the client identifiers.
    client = {
        "client_id": desktop["client_id"],
        "client_secret": desktop["client_secret"],
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": ["http://localhost"],
    }
    flow = InstalledAppFlow.from_client_config({"installed": client}, scopes=[SCOPE])
    grant = flow.run_local_server(
        host="127.0.0.1", port=0, timeout_seconds=300,
        login_hint=sender, prompt="consent", access_type="offline",
        authorization_prompt_message=None,
        success_message="Return to VISTA Mail Setup on this computer to finish connecting Railway.",
    )
    if not grant.refresh_token or not grant.has_scopes([SCOPE]):
        raise ValueError("Gmail authorization incomplete.")
    return json.dumps({
        "sender": f"VISTA <{sender}>",
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "refresh_token": grant.refresh_token,
    }, separators=(",", ":"))


def publish(config):
    # Never print OAuth values or put them in shell arguments or project files.
    cli = shutil.which("railway") or shutil.which("npx.cmd" if os.name == "nt" else "npx")
    if not cli:
        raise FileNotFoundError("Railway CLI unavailable")
    cmd = [cli]
    if Path(cli).stem.lower() == "npx":
        cmd += ["--offline", "--yes", "@railway/cli"]
    subprocess.run(
        cmd + ["variable", "set", "VISTA_GMAIL_JSON", "--stdin", "--project", PROJECT,
               "--service", SERVICE, "--environment", "production"],
        cwd=ROOT / "outputs" / "vista-hosted", input=config.encode("utf-8"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120,
    )


def main():
    window = tk.Tk()
    window.withdraw()
    title = "VISTA Mail Setup"
    local = dotenv_values(ROOT / ".env")
    default = parseaddr(local.get("SMTP_FROM") or local.get("SMTP_USERNAME") or "")[1]
    sender = simpledialog.askstring(title, "Confirm the Gmail address that sends VISTA email.\n"
                                    "Sign in to this same account when Google opens.", initialvalue=default)
    if not sender:
        return
    sender = sender.strip()
    if sender.count("@") != 1 or not sender.isascii() or parseaddr(sender)[1] != sender or any(c.isspace() for c in sender):
        messagebox.showerror(title, "Enter a valid Gmail address.")
        return
    filename = filedialog.askopenfilename(
        title="Choose the Desktop app JSON downloaded from Google Cloud",
        initialdir=Path.home() / "Downloads", filetypes=[("Google OAuth client", "*.json")],
    )
    if not filename:
        return
    try:
        config = authorize(filename, sender)
    except Exception as error:
        messagebox.showerror(title, f"Google authorization did not finish ({type(error).__name__}). "
                             "Check the Desktop app JSON, Gmail API, and test user. No Railway change was made.")
        return
    if not messagebox.askyesno(title, "Save send-only Gmail authorization to VISTA / production / vista "
                               "as VISTA_GMAIL_JSON and redeploy the service? This uses Railway resources."):
        return
    try:
        publish(config)
    except (OSError, subprocess.SubprocessError):
        messagebox.showerror(title, "Railway could not confirm the update. Check the VISTA variable names "
                             "and Railway CLI sign-in before retrying.")
        return
    messagebox.showinfo(title, "Railway accepted the Gmail setting. Wait for the service to be Active, "
                        "then request a new verification link from the hosted citizen portal.")


if __name__ == "__main__":
    main()
