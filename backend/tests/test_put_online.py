"""deploy/azure.py against a stand-in for Microsoft's az command. The stand-in cannot show that Azure itself agrees."""

import importlib.util
import io
import json
import os
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "deploy" / "azure.py"
TOKEN = "123456789:" + "a" * 35
CODE = "https://news2alert.centralindia.cloudapp.azure.com/#owner=abc123"
STAND_IN = r"""
import json, os, pathlib, shutil, sys
GONE = "(ResourceGroupNotFound) could not be found"
home = pathlib.Path(os.environ["FAKE_AZURE"]); state = json.loads((home / "state.json").read_text())
words = sys.argv[1:]; said = " ".join(words)
state["calls"].append(words)
def end(answer=None, problem=None):
    (home / "state.json").write_text(json.dumps(state))
    if problem: sys.exit("ERROR: " + problem)
    if answer is not None: print(json.dumps(answer))
    sys.exit(0)
def value(name): return words[words.index(name) + 1]
if said.startswith("account get-access-token"): end("later") if state["signed_in"] else end(problem="Please run az login")
if words[0] == "login": state["signed_in"] = True; end()
if said.startswith("account list"): end(state["subscriptions"] if state["signed_in"] else [])
if said.startswith("vm show"): end(state["server"]) if state["server"] else end(problem=GONE)
if said.startswith("policy"): end(state["policy"])
if said.startswith("group exists"): end(state["group"])
if said.startswith("group create"): state["group"] = True; end({})
if said.startswith("group delete"): state["group"] = state["half"] = False; end()
if said.startswith("resource list"): end([{}] if state["half"] else [])
if words[0] == "rest": end({"available": state["name_free"]})
if said.startswith("vm create"):
    place, size = value("--location"), value("--size")
    for rule, problem in state["refuse"].items():
        if rule in f"{place}/{size}": state["half"] = "Allocation" in problem; end(problem=problem)
    label = value("--public-ip-address-dns-name")
    state["server"] = {"fqdns": f"{label}.{place}.cloudapp.azure.com", "publicIps": "1.2.3.4", "location": place,
        "powerState": "VM running", "hardwareProfile": {"vmSize": size}}
    end({})
if said.startswith("storage account list"): end([])
if said.startswith("storage account keys"): end([{"value": "key"}])
if said.startswith("storage blob upload"): shutil.copy(value("--file"), home / "sent.tgz"); end({})
if said.startswith("storage blob generate-sas"): end("https://store.example/new/project.tgz?se=1&sig=a%2Fb")
if said.startswith("vm run-command"):
    script = pathlib.Path(value("--scripts")[1:]).read_text(); state["scripts"].append(script)
    kind = "install" if "systemd-run" in script else "progress" if "is-active" in script else "log"
    answers = state[kind]; answer = answers.pop(0) if len(answers) > 1 else answers[0]
    end({"value": [{"message": f"Enable succeeded: \n[stdout]\n{answer}\n\n[stderr]\n"}]})
end({})
"""


@pytest.fixture
def online(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("azure_step", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    project = tmp_path / "project"
    for name in (
        "backend/src/a.py",
        "backend/tests/t.py",
        "frontend/node_modules/x.js",
        "frontend/a.ts",
        "deploy/server.sh",
    ):
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text("x\n")
    (project / "backend/.env").write_text("SECRET=1\n")
    (project / "docker-compose.yml").write_text("name: news2alert\n")
    (tmp_path / "az").write_text(f"#!{sys.executable}\n{STAND_IN}")
    (tmp_path / "az").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_AZURE", str(tmp_path))
    monkeypatch.setattr(module, "PROJECT", project)
    monkeypatch.setattr(module, "LOGS", project / "logs")
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    monkeypatch.setattr(module, "monthly_cost", lambda *_: 25.0)
    module.home, module.project = tmp_path, project
    module.state = dict(
        calls=[], scripts=[], signed_in=False, subscriptions=[{"id": "1", "name": "Azure for Students", "state": "Enabled"}],
        server=None, policy=[], group=False, half=False, name_free=True, refuse={}, install=["started"],
        progress=["== 1 of 4: Docker\n--\nactive", "== 1 of 4: Docker\n\n== Done\n--\ninactive"],
        log=[f"It works. Now a look\nTelegram: ok\n\n== Done\nYour site: x\nMake your own account first: {CODE}"],
    )  # fmt: skip
    return module


def run(online, monkeypatch, *answers: str) -> tuple[int, dict]:
    left = list(answers)
    monkeypatch.setattr("builtins.input", lambda *_: left.pop(0))
    (online.home / "state.json").write_text(json.dumps(online.state))
    result = online.main()
    assert not left, "a question was not asked"
    return result, json.loads((online.home / "state.json").read_text())


def tried(state: dict) -> list[str]:
    made = [c for c in state["calls"] if c[:2] == ["vm", "create"]]
    return [f"{c[c.index('--location') + 1]}/{c[c.index('--size') + 1]}" for c in made]


def sent(online) -> dict[str, str]:
    with tarfile.open(fileobj=io.BytesIO((online.home / "sent.tgz").read_bytes())) as tar:
        return {e.name: tar.extractfile(e).read().decode() for e in tar if e.isfile()}


async def test_the_first_time_it_makes_a_server_and_opens_the_owners_link(online, monkeypatch):
    allowed = {
        "name": "sys.regionrestriction",
        "parameters": {"listOfAllowedLocations": {"value": ["eastasia", "centralindia"]}},
    }
    online.state |= {"policy": [allowed], "refuse": {"B2als_v2": "(SkuNotAvailable) not here"}}
    result, state = run(online, monkeypatch, "yes", "not a token", TOKEN)
    assert result == 0
    assert tried(state) == ["centralindia/Standard_B2als_v2", "centralindia/Standard_B2ls_v2"]
    files = sent(online)
    assert set(files) == {"backend/src/a.py", "frontend/a.ts", "deploy/server.sh", "docker-compose.yml", "new.env"}
    assert f"TELEGRAM_BOT_TOKEN={TOKEN}" in files["new.env"]
    assert "SITE_DOMAIN=news2alert.centralindia.cloudapp.azure.com" in files["new.env"]
    assert (online.project / "logs/open.txt").read_text().strip() == CODE
    assert TOKEN not in json.dumps(state["calls"]) + (online.project / "logs/online-log.txt").read_text()
    assert ["storage", "blob", "delete"] in [c[:3] for c in state["calls"]]


async def test_a_closed_region_is_left_at_once_and_half_a_server_is_cleared(online, monkeypatch):
    online.state["refuse"] = {
        "centralindia": "(RequestDisallowedByAzure)",
        "southindia/Standard_B2als": "(AllocationFailed)",
    }
    online.state["name_free"] = False
    result, state = run(online, monkeypatch, "y", "")
    assert result == 0
    assert tried(state) == [
        "centralindia/Standard_B2als_v2",
        "southindia/Standard_B2als_v2",
        "southindia/Standard_B2ls_v2",
    ]
    assert ["group", "delete"] in [c[:2] for c in state["calls"]]
    assert state["server"]["fqdns"].startswith("news2alert-")


async def test_nothing_is_made_without_a_yes(online, monkeypatch):
    result, state = run(online, monkeypatch, "no")
    assert result == 1 and not tried(state)


async def test_without_a_subscription_it_says_where_to_get_one(online, monkeypatch):
    online.state["subscriptions"] = []
    with pytest.raises(online.Stop, match="free/students"):
        run(online, monkeypatch)


async def test_with_no_region_open_it_says_so(online, monkeypatch):
    online.state["policy"] = [{"name": "r", "parameters": {"listOfAllowedLocations": {"value": []}}}]
    with pytest.raises(online.Stop, match="any region"):
        run(online, monkeypatch, "yes", "")


async def test_a_second_run_updates_the_server_and_keeps_its_bot(online, monkeypatch):
    online.state |= {
        "signed_in": True,
        "group": True,
        "install": ["busy", "started"],
        "log": ["It works.\nok\n\n== Done\n"],
    }
    online.state["server"] = {"fqdns": "t.example", "publicIps": "1.2.3.4", "location": "x", "powerState": "VM deallocated",
                              "hardwareProfile": {"vmSize": "s"}}  # fmt: skip
    (online.project / ".env").write_text(
        "MAIL_USER=me@example.com\nDATABASE_NAME=old\nCOMPOSE_PROFILES=share\nTELEGRAM_BOT_TOKEN=\n"
    )
    result, state = run(online, monkeypatch, "")
    assert result == 0 and not tried(state)
    assert sent(online)["new.env"].splitlines() == ["MAIL_USER=me@example.com", "SITE_DOMAIN=t.example"]
    assert ["vm", "start"] in [c[:2] for c in state["calls"]]
    assert (online.project / "logs/open.txt").read_text().strip() == "https://t.example"


async def test_a_failed_installation_is_reported(online, monkeypatch):
    online.state |= {"progress": ["== Failed: Docker could not be installed\n--\ninactive"], "log": ["the reason"]}
    with pytest.raises(online.Stop, match="Docker could not be installed"):
        run(online, monkeypatch, "yes", "")
    assert not (online.project / "logs/open.txt").exists()
