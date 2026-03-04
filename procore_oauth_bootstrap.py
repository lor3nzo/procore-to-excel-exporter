import os
import json
import webbrowser
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

# Read from environment variables (set by procore_env.bat)
CLIENT_ID = os.getenv("PROCORE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("PROCORE_CLIENT_SECRET", "").strip()
COMPANY_ID = os.getenv("PROCORE_COMPANY_ID", "").strip()

REDIRECT_URI = os.getenv("PROCORE_REDIRECT_URI", "http://localhost/oauth/callback").strip()

AUTH_URL = "https://login.procore.com/oauth/authorize"
TOKEN_URL = "https://login.procore.com/oauth/token"
OUTFILE = "procore_tokens.json"

if not CLIENT_ID or not CLIENT_SECRET:
    raise SystemExit("Missing PROCORE_CLIENT_ID or PROCORE_CLIENT_SECRET environment variables.")
if not COMPANY_ID:
    raise SystemExit("Missing PROCORE_COMPANY_ID environment variable.")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        code = qs.get("code", [None])[0]

        if not code:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"No code in callback.")
            return

        data = {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "redirect_uri": REDIRECT_URI,
        }

        r = requests.post(TOKEN_URL, data=data, timeout=60)
        r.raise_for_status()
        payload = r.json()

        with open(OUTFILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK. Token saved to procore_tokens.json. You can close this tab.\n")

        print("\nSaved procore_tokens.json")
        input("Press Enter to exit...")
        raise SystemExit


def main():
    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "scope": "procore_all",
        "company_id": COMPANY_ID,
    }

    url = AUTH_URL + "?" + urllib.parse.urlencode(params)
    print("Opening browser:\n", url)
    webbrowser.open(url)

    print(f"\nWaiting for callback on {REDIRECT_URI} ...")
    server = HTTPServer(("localhost", 80), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()