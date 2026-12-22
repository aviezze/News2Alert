#!/usr/bin/env python3
"""Puts News2Alert on its own small server at Azure, so that it runs without this computer.

put-online.bat runs this inside Microsoft's own Azure tool. It also works in Azure Cloud Shell: python3 deploy/azure.py
Everything goes over https, because many campus networks block SSH. Running it again is safe: a server that is already
there gets this version of the project and keeps its accounts.
"""

import io
import json
import os
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

NAME = "news2alert"  # the resource group, and the server in it
PROJECT = Path(__file__).resolve().parent.parent
LOGS = Path("/logs") if Path("/logs").is_dir() else PROJECT / "logs"

# Nearest and cheapest first. A student account may use only a few places; Azure says which.
NEAR = (
    "centralindia southindia southeastasia malaysiawest indonesiacentral uaenorth eastasia koreacentral japaneast "
    "australiaeast westeurope northeurope swedencentral polandcentral eastus eastus2 centralus westus3"
).split()
INTEL, ARM = "Canonical:ubuntu-24_04-lts:server:latest", "Canonical:ubuntu-24_04-lts:server-arm64:latest"
SIZES = (  # 2 processors with 4 or 8 GB of memory, cheapest first
    ("Standard_B2als_v2", INTEL), ("Standard_B2ls_v2", INTEL), ("Standard_B2pls_v2", ARM), ("Standard_B2s", INTEL),
    ("Standard_B2as_v2", INTEL), ("Standard_B2s_v2", INTEL),
)  # fmt: skip
OTHER_COSTS = 6.5  # dollars a month: 32 GB of disk and the fixed address

PACK = ("docker-compose.yml", "backend", "frontend", "deploy")
LEAVE_OUT = {"node_modules", ".next", ".venv", "__pycache__", "tests", "e2e", "data", "test-results"}
# Lines in .env that belong to this computer alone.
ONLY_HERE = re.compile(
    r"(COMPOSE_|DATABASE_|DEMO_|TUNNEL_|SITE_|(POSTGRES_PASSWORD|OWNER_CODE|SIGN_IN|DATA_MODE|SERVER_SITE)$)"
)
HICCUP = re.compile(
    r"connection (aborted|reset|refused|error)|timed? ?out|max retries|name resolution|EOF occurred", re.I
)


class Refused(Exception):
    """Azure said no. The text is Azure's own."""


class Stop(Exception):
    """Something the reader has to do first."""


def say(text: str = "") -> None:
    print(text, flush=True)
    note(text)


def note(text: str) -> None:
    LOGS.mkdir(exist_ok=True)
    with (LOGS / "online-log.txt").open("a", encoding="utf-8") as file:
        file.write(f"{datetime.now(UTC):%H:%M:%S} {text}\n")


def az(*words: str, extra: dict | None = None):
    """Runs one Azure command and gives back its answer."""
    for tries_left in (2, 1, 0):
        done = subprocess.run(
            ["az", *words, "--only-show-errors", "--output", "json"],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, env=os.environ | (extra or {}),
        )  # fmt: skip
        note(f"az {' '.join(words[:4])}: {'ok' if done.returncode == 0 else done.stderr.strip()[-1500:]}")
        if done.returncode == 0:
            return json.loads(done.stdout) if done.stdout.strip() else None
        if not (tries_left and HICCUP.search(done.stderr)):
            break
        time.sleep(10)
    raise Refused(done.stderr.strip())


def sign_in() -> None:
    try:
        az("account", "get-access-token", "--query", "expiresOn")
    except Refused:
        say("First, sign in to Azure. The next lines show a page to open and a code to type there.")
        subprocess.run(["az", "config", "set", "core.login_experience_v2=off", "--only-show-errors"], check=False)
        subprocess.run(["az", "login", "--use-device-code", "--output", "none"], check=False)
    accounts = [a for a in signed_in_accounts() if a.get("state") == "Enabled"]
    if not accounts:
        raise Stop(
            "This sign-in has no Azure subscription. Open https://azure.microsoft.com/free/students and sign up with "
            "your college email. It needs no card. Then run put-online again and sign in with the same account."
        )
    chosen = next((a for a in accounts if "student" in a["name"].lower()), None)
    chosen = chosen or next((a for a in accounts if a.get("isDefault")), accounts[0])
    az("account", "set", "--subscription", chosen["id"])
    say(f"Signed in. Using the subscription “{chosen['name']}”.")


def signed_in_accounts() -> list[dict]:
    try:
        return az("account", "list") or []
    except Refused:
        return []


def find_server() -> dict | None:
    try:
        return az("vm", "show", "--resource-group", NAME, "--name", NAME, "--show-details")
    except Refused as problem:
        if "NotFound" in str(problem) or "not found" in str(problem):
            return None
        raise


def places() -> list[str]:
    """The regions this subscription may use, nearest first."""
    allowed: list[str] | None = None
    try:
        rules = az("policy", "assignment", "list", "--disable-scope-strict-match") or []
    except Refused:
        rules = []
    for rule in rules:
        listed = ((rule.get("parameters") or {}).get("listOfAllowedLocations") or {}).get("value")
        if listed is not None:
            here = [place.lower().replace(" ", "") for place in listed]
            allowed = here if allowed is None else [place for place in allowed if place in here]
    if allowed is None:
        return list(NEAR)
    if not allowed:
        raise Stop(
            "Azure has not opened any region for your subscription. Its support has to do that: https://aka.ms/azsupt"
        )
    return sorted(allowed, key=lambda place: NEAR.index(place) if place in NEAR else len(NEAR))


def free_name(place: str) -> str:
    """The first part of the site's address. news2alert itself, if nobody in that region has it."""
    ask = f"/subscriptions/{{subscriptionId}}/providers/Microsoft.Network/locations/{place}/CheckDnsNameAvailability"
    try:
        if az("rest", "--method", "get", "--url", f"{ask}?domainNameLabel={NAME}&api-version=2024-05-01")["available"]:
            return NAME
    except (Refused, KeyError, TypeError):
        pass
    return f"{NAME}-{secrets.token_hex(2)}"


def make_server() -> dict:
    say("Getting your subscription ready. A new one takes a few minutes.")
    for part in ("Microsoft.Compute", "Microsoft.Network", "Microsoft.Storage"):
        az("provider", "register", "--namespace", part, "--wait")
    options = places()
    if not az("group", "exists", "--name", NAME):
        az("group", "create", "--name", NAME, "--location", options[0])
    last = ""
    for place in options:
        name = free_name(place)
        for size, image in SIZES:
            say(f"  Asking for a server in {place}, size {size}")
            try:
                az(
                    "vm", "create", "--resource-group", NAME, "--name", NAME, "--location", place, "--size", size,
                    "--image", image, "--admin-username", NAME, "--generate-ssh-keys", "--nsg-rule", "NONE",
                    "--public-ip-sku", "Standard", "--public-ip-address-allocation", "static",
                    "--public-ip-address-dns-name", name, "--storage-sku", "StandardSSD_LRS", "--os-disk-size-gb", "32",
                )  # fmt: skip
                return find_server()
            except Refused as problem:
                last = str(problem)
                if re.search(r"ReadOnlyDisabled|SubscriptionNotFound|AuthorizationFailed|not active", last):
                    raise Stop(f"Azure does not let this subscription make a server:\n{last[-600:]}") from None
                if az("resource", "list", "--resource-group", NAME):  # half a server; start the next try clean
                    az("group", "delete", "--name", NAME, "--yes")
                    az("group", "create", "--name", NAME, "--location", place)
                if "LocationNotAvailable" in last or ("RequestDisallowedByAzure" in last and options == list(NEAR)):
                    break  # another size will not help here
    raise Stop(f"Azure has no small server for this subscription right now. Its last answer:\n{last[-600:]}")


def settings_from_here() -> dict[str, str]:
    """What is filled in in .env on this computer and also makes sense on a server, such as the MAIL_ lines."""
    file, found = PROJECT / ".env", {}
    for line in file.read_text(encoding="utf-8-sig").splitlines() if file.exists() else ():
        name, is_setting, value = line.strip().partition("=")
        if is_setting and re.fullmatch(r"[A-Z][A-Z0-9_]*", name) and value.strip():
            found[name] = value.strip()
    return {k: v for k, v in found.items() if k == "SITE_DOMAIN" or not ONLY_HERE.match(k)}


def pack(settings: dict[str, str]) -> bytes:
    def tidy(entry: tarfile.TarInfo) -> tarfile.TarInfo | None:
        name = Path(entry.name).name
        if name in LEAVE_OUT or name.startswith(".env") or not (entry.isdir() or entry.isfile()):
            return None
        entry.uid = entry.gid = 0
        entry.uname = entry.gname = "root"
        entry.mode = 0o755 if entry.isdir() or name.endswith(".sh") else 0o644
        return entry

    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        for part in PACK:
            tar.add(PROJECT / part, arcname=part, filter=tidy)
        lines = "".join(f"{name}={value}\n" for name, value in settings.items()).encode()
        entry = tarfile.TarInfo("new.env")
        entry.size, entry.mode = len(lines), 0o600
        tar.addfile(entry, io.BytesIO(lines))
    return packed.getvalue()


def upload(packed: bytes, place: str) -> tuple[str, dict]:
    """Puts the project where only the server can fetch it, for two hours."""
    kept = az("storage", "account", "list", "--resource-group", NAME)
    account = kept[0]["name"] if kept else f"n2a{secrets.token_hex(8)}"
    if not kept:
        az(
            "storage", "account", "create", "--resource-group", NAME, "--name", account, "--location", place,
            "--sku", "Standard_LRS", "--https-only", "true", "--min-tls-version", "TLS1_2", "--allow-blob-public-access", "false",
        )  # fmt: skip
    key = az("storage", "account", "keys", "list", "--resource-group", NAME, "--account-name", account)[0]["value"]
    access = {"AZURE_STORAGE_ACCOUNT": account, "AZURE_STORAGE_KEY": key}
    with tempfile.NamedTemporaryFile(suffix=".tgz") as file:
        file.write(packed)
        file.flush()
        for tries_left in range(8, -1, -1):  # a new store answers after some seconds
            try:
                az("storage", "container", "create", "--name", "new", extra=access)
                az(
                    "storage", "blob", "upload", "--container-name", "new", "--name", "project.tgz", "--file", file.name,
                    "--overwrite", "--no-progress", extra=access,
                )  # fmt: skip
                break
            except Refused:
                if not tries_left:
                    raise
                time.sleep(10)
    until = f"{datetime.now(UTC) + timedelta(hours=2):%Y-%m-%dT%H:%MZ}"
    link = az(
        "storage", "blob", "generate-sas", "--container-name", "new", "--name", "project.tgz", "--permissions", "r",
        "--expiry", until, "--https-only", "--full-uri", extra=access,
    )  # fmt: skip
    return link, access


def on_server(script: str) -> str:
    """Runs a script there as root, through Azure, and gives back what it printed (the last 4,000 letters)."""
    with tempfile.NamedTemporaryFile("w", suffix=".sh") as file:
        file.write(script)
        file.flush()
        answer = az(
            "vm", "run-command", "invoke", "--resource-group", NAME, "--name", NAME, "--command-id", "RunShellScript",
            "--scripts", f"@{file.name}",
        )  # fmt: skip
    message = answer["value"][0]["message"]
    if "[stderr]" in message and (trouble := message.rpartition("[stderr]")[2].strip()):
        note(f"The server said: {trouble[-1000:]}")
    return message.partition("[stdout]\n")[2].rpartition("\n[stderr]")[0].strip()


INSTALL = """
set -e
if systemctl is-active --quiet news2alert-install; then echo busy; exit 0; fi
curl -fsSL --retry 5 --retry-all-errors -o /root/news2alert.tgz '{link}'
mkdir -p /opt/news2alert
cd /opt/news2alert
rm -rf backend frontend deploy
tar -xzf /root/news2alert.tgz
rm /root/news2alert.tgz
systemd-run --collect --unit=news2alert-install -p StandardOutput=truncate:/var/log/news2alert.log bash deploy/server.sh
echo started
"""
PROGRESS = """
grep '^== ' /var/log/news2alert.log
echo --
systemctl is-active news2alert-install
"""


def follow(patience: float = 3600, pause: float = 15) -> str:
    """Shows each step of the server's own installation until it ends. Gives back the last step."""
    shown, silent, until = [], 0, time.monotonic() + patience
    while time.monotonic() < until and silent < 20:
        time.sleep(pause)
        try:
            steps, _, state = on_server(PROGRESS).rpartition("--")
        except Refused:
            silent += 1  # the line here had a hiccup, or the server is busy
            continue
        silent = 0
        steps = [step.removeprefix("== ") for step in steps.splitlines() if step.startswith("== ")]
        for step in steps[len(shown) :]:
            say(f"  {step}")
        shown = steps
        if state.strip() not in ("active", "activating"):
            return steps[-1] if steps else "Failed: nothing happened"
    return "Failed: the server did not finish"


def monthly_cost(size: str, place: str) -> float | None:
    """Dollars, from Azure's public price list."""
    ask = f"armRegionName eq '{place}' and armSkuName eq '{size}' and priceType eq 'Consumption'"
    try:
        url = "https://prices.azure.com/api/retail/prices?" + urllib.parse.urlencode({"$filter": ask})
        with urllib.request.urlopen(url, timeout=20) as answer:
            prices = json.load(answer)["Items"]
        plain = [
            p["retailPrice"]
            for p in prices
            if not re.search("Windows|Spot|Low Priority", p["productName"] + p["skuName"])
        ]
        return min(plain) * 730 + OTHER_COSTS if plain else None
    except (OSError, ValueError, KeyError):
        return None


def ask_token(there: bool) -> str:
    say()
    say("Your Telegram bot's token, so that the bot works from the server:")
    say("  In Telegram, open @BotFather, send /mybots, choose your bot, then API Token. For a new bot, send /newbot.")
    leave = "to keep the one the server has" if there else "to do without Telegram for now"
    while True:
        token = input(f"Paste it here and press Enter, or press Enter alone {leave}: ").strip()
        if not token or re.fullmatch(r"\d{5,}:[\w-]{30,}", token):
            return token
        say("That does not look like a token. It is a number, a colon, and about 35 letters.")


def main() -> int:
    say(f"Putting News2Alert online, {datetime.now(UTC):%d %B %Y}.")
    sign_in()
    server = find_server()
    if server is None:
        say()
        say(
            "Next, this makes one small server in your Azure account. It uses your credit: about $25 a month in Central"
        )
        say("India, and $30 to $60 elsewhere. $100 lasts about two to four months. Deleting the server stops the cost.")
        if input("Type yes to go on: ").strip().lower() not in ("yes", "y"):
            say("Nothing was made.")
            return 1
    settings = settings_from_here()
    if not settings.get("TELEGRAM_BOT_TOKEN") and (token := ask_token(server is not None)):
        settings["TELEGRAM_BOT_TOKEN"] = token
    say()
    say("That was the last question. The rest takes about 20 minutes and needs nothing from you.")
    server = server or make_server()
    if "running" not in (server.get("powerState") or "running"):
        az("vm", "start", "--resource-group", NAME, "--name", NAME)
    az("vm", "open-port", "--resource-group", NAME, "--name", NAME, "--port", "80,443", "--priority", "900")
    address = settings.setdefault("SITE_DOMAIN", server["fqdns"])
    say(f"The server is there. Its number is {server['publicIps']}. Sending the project to it.")
    link, access = upload(pack(settings), server["location"])
    while (answer := on_server(INSTALL.format(link=link))) == "busy":
        say("The server is still working from the last time. Waiting for it to finish.")
        follow()
    if not answer.endswith("started"):
        raise Stop("The server could not fetch the project. Run put-online again.")
    ended = follow()
    az("storage", "blob", "delete", "--container-name", "new", "--name", "project.tgz", extra=access)
    log = on_server("tail -c 3800 /var/log/news2alert.log")
    note(log)
    if not ended.startswith("Done"):
        say(log)
        raise Stop(f"The server stopped at: {ended}\nRunning put-online again goes on from there.")

    say()
    say(log.partition("It works.")[2].partition("\n== Done")[0].strip() or "The server works.")
    say()
    say(f"News2Alert is online: https://{address}")
    if cost := monthly_cost(server["hardwareProfile"]["vmSize"], server["location"]):
        say(f"It costs about ${cost:.0f} a month, so $100 of credit lasts about {100 / cost:.0f} months.")
    owner = re.search(r"https://\S+#owner=\w+", log)
    if owner:
        say("Now make your own account in the page that opens. The first account owns the site.")
    (LOGS / "site.txt").write_text(f"https://{address}\r\n", encoding="utf-8", newline="")
    (LOGS / "open.txt").write_text(f"{owner[0] if owner else f'https://{address}'}\r\n", encoding="utf-8", newline="")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as reason:
        say(f"\n{reason}")
    except Refused as problem:
        say(f"\nAzure did not accept a step. Its answer:\n{str(problem)[-1200:]}")
    except (KeyboardInterrupt, EOFError):
        say("\nStopped. Running it again goes on from here.")
    sys.exit(1)
