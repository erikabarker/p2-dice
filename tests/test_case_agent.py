import io
import json
import os
import sys
from pathlib import Path

import pytest

from p2_dice.case_agent import _executable, ask, build_context, main


@pytest.fixture
def case(tmp_path: Path) -> Path:
    settings = tmp_path / "PrivateOwner-case.json"
    settings.write_text(json.dumps({"owner": "PRIVATE_CANARY", "archive": "/private/case/raw"}))

    def snapshot(code: bool) -> dict:
        return {
            "data": {
                "status": "complete",
                "stored": {
                    "responses": [
                        {
                            "source_address": "0x12",
                            "status": "replied",
                            "dtcs": ["P0456"] if code else [],
                            "raw_frame": "PRIVATE_CANARY",
                        }
                    ]
                },
                "pending": {"responses": []},
                "readiness": {
                    "responses": [
                        {
                            "source_address": "0x12",
                            "status": "replied",
                            "mil_on": code,
                            "monitors": {"evap": "incomplete", "PRIVATE_CANARY": "complete"},
                        }
                    ]
                },
            },
            "name": "PRIVATE_CANARY",
            "source_uri": str(settings),
        }

    (tmp_path / "dashboard-data.json").write_text(
        json.dumps(
            {
                "owner": "PRIVATE_CANARY",
                "sessions": [snapshot(True), snapshot(False)],
                "captures": [{"module": "CEM", "identification": "PRIVATE_CANARY"}],
                "trips": [
                    {
                        "name": "PRIVATE_CANARY",
                        "summary": {"us_mpg": None, "distance_km": 3, "raw": "PRIVATE_CANARY"},
                    }
                ],
                "fills": [{"us_mpg": 24, "end_mi": 123456}],
            }
        )
    )
    return settings


def dummy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    client: str,
    auth: object,
    *,
    fail: bool = False,
) -> Path:
    binary_dir = tmp_path / "bin"
    binary_dir.mkdir(exist_ok=True)
    log = tmp_path / f"{client}-calls.jsonl"
    script = f"""#!{sys.executable}
import json,os,sys
from pathlib import Path
args=sys.argv[1:]
is_status='status' in args
prompt='' if is_status else sys.stdin.read()
with Path({str(log)!r}).open('a') as stream:
 stream.write(json.dumps({{'argv':args,'prompt':prompt,'env_keys':list(os.environ),'cwd':os.getcwd()}})+chr(10))
if is_status:
 print({auth!r} if isinstance({auth!r}, str) else json.dumps({auth!r}))
elif {fail!r}:
 print('PRIVATE_CANARY credentials and case paths',file=sys.stderr)
 raise SystemExit(7)
elif 'exec' in args:
 Path(args[args.index('--output-last-message')+1]).write_text('Answer from local dummy')
else:
 print('Answer from local dummy')
"""
    binary = binary_dir / client
    binary.write_text(script)
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(binary_dir))
    return log


def test_context_keeps_ordered_fault_history_and_drops_private_fields(case: Path) -> None:
    context = build_context(case, "overview")
    assert "owner_repair_brief" not in context
    first, second = context["anonymous_obd_history"]
    assert first["responders"][0]["stored"]["codes"] == ["P0456"]
    assert second["responders"][0]["stored"]["codes"] == []
    assert first["responders"][0]["mil_on"] is True
    assert second["responders"][0]["mil_on"] is False
    assert first["responders"][0]["scope"] == second["responders"][0]["scope"]
    encoded = json.dumps(context)
    assert all(value not in encoded for value in ("PRIVATE_CANARY", str(case), "0x12", "123456"))
    assert context["trip_metrics"][0]["us_mpg"] is None


def test_selected_body_module_does_not_receive_engine_or_other_module_evidence(case: Path) -> None:
    context = build_context(case, "CCM")
    assert context["module_reference"]["code"] == "CCM"
    assert context["matching_imported_reads"] == 0
    assert "anonymous_obd_history" not in context
    assert "trip_metrics" not in context


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_only_one_explicit_question_uses_native_client_without_key_fallback(
    case: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: str
) -> None:
    auth = (
        "Logged in using ChatGPT"
        if client == "codex"
        else {
            "loggedIn": True,
            "authMethod": "claude.ai",
            "apiProvider": "firstParty",
            "subscriptionType": "max",
            "apiKeySource": None,
        }
    )
    log = dummy(tmp_path, monkeypatch, client, auth)
    for key in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "AWS_SECRET_ACCESS_KEY",
    ):
        monkeypatch.setenv(key, "synthetic-only")
    assert (
        ask(case, client, "ECM", "Why is P0456 stored with miles / gallons? $(printf data)")
        == "Answer from local dummy"
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 2
    auth_call, question = calls
    assert auth_call["prompt"] == ""
    assert "Why is P0456" not in json.dumps(question["argv"])
    assert "PRIVATE_CANARY" not in question["prompt"]
    assert str(case.parent) not in question["cwd"]
    assert not {
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "AWS_SECRET_ACCESS_KEY",
    }.intersection(question["env_keys"])
    if client == "codex":
        assert "--ignore-user-config" in question["argv"]
        assert "read-only" in question["argv"]
        assert "features.shell_tool=false" in question["argv"]
        assert 'forced_login_method="chatgpt"' in question["argv"]
    else:
        argv = question["argv"]
        assert argv[argv.index("--tools") + 1] == ""
        assert "--strict-mcp-config" in argv
        assert "--bare" not in argv
        assert "--no-session-persistence" in argv
        if "USER" in os.environ:
            assert "USER" in question["env_keys"]


@pytest.mark.parametrize(
    ("client", "auth"),
    [
        ("codex", "Logged in using API key"),
        (
            "claude",
            {
                "loggedIn": True,
                "authMethod": "api_key",
                "apiProvider": "firstParty",
                "subscriptionType": "max",
            },
        ),
        (
            "claude",
            {
                "loggedIn": True,
                "authMethod": "claude.ai",
                "apiProvider": "firstParty",
                "subscriptionType": "max",
                "apiKeySource": "environment",
            },
        ),
        ("claude", {"loggedIn": False}),
    ],
)
def test_unverified_or_api_auth_sends_no_question(
    case: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: str, auth: object
) -> None:
    log = dummy(tmp_path, monkeypatch, client, auth)
    with pytest.raises(ValueError, match="no question was sent"):
        ask(case, client, "overview", "What is known?")
    assert len(log.read_text().splitlines()) == 1


def test_native_failure_does_not_leak_stderr_or_retry(
    case: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = dummy(tmp_path, monkeypatch, "codex", "Logged in using ChatGPT", fail=True)
    monkeypatch.setattr(sys, "stdin", io.StringIO("What is known?"))
    assert main([str(case), "codex", "overview"]) == 2
    result = capsys.readouterr()
    assert result.out == ""
    assert "PRIVATE_CANARY" not in result.err
    assert "exit 7" in result.err
    assert len(log.read_text().splitlines()) == 2


def test_finder_can_resolve_verified_fixed_client_without_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(Path, "is_file", lambda self: str(self) == "/opt/homebrew/bin/codex")
    monkeypatch.setattr(os, "access", lambda path, mode: str(path) == "/opt/homebrew/bin/codex")
    assert _executable("codex") == "/opt/homebrew/bin/codex"


@pytest.mark.parametrize(
    "question", ["", "x" * 4097, "VIN 1ZZZZZZZ2Y1234567", "read /private/car/log", "48 6b 12 41 00"]
)
def test_private_or_empty_question_never_starts_a_client(
    case: Path, monkeypatch: pytest.MonkeyPatch, question: str
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Client must not start")

    monkeypatch.setattr("subprocess.run", forbidden)
    with pytest.raises(ValueError, match="short question"):
        ask(case, "codex", "overview", question)


@pytest.mark.parametrize(("module", "count"), [("CEM", 1), ("ECM", 16), ("overview", 17)])
def test_matching_import_count_includes_older_selected_module(
    case: Path, module: str, count: int
) -> None:
    cache = case.parent / "dashboard-data.json"
    data = json.loads(cache.read_text())
    data["captures"] = [{"module": "CEM"}, *[{"module": "ECM"} for _ in range(16)]]
    cache.write_text(json.dumps(data))
    assert build_context(case, module)["matching_imported_reads"] == count


def test_component_uses_indexed_designation_public_terms_and_private_count_only(case: Path) -> None:
    from p2_dice.wiring import DIGEST

    cache = case.parent / "dashboard-data.json"
    data = json.loads(cache.read_text())
    data["wiring"] = {
        "source": {"sha256": DIGEST, "local_url": "PRIVATE_CANARY"},
        "components": [
            {
                "designation": "4/16",
                "description": "Brake control module (BCM) PRIVATE_CANARY",
                "schematic_pages": [43, 44],
                "location_pages": [204],
            }
        ],
    }
    data["component_cases"] = {
        "4/16": {"observations": ["PRIVATE_CANARY person and VIN", "PRIVATE_CANARY raw log"]}
    }
    cache.write_text(json.dumps(data))
    context = build_context(case, "COMPONENT:4/16")
    component = context["component_reference"]
    assert component["designation"] == "4/16"
    assert component["descriptor_terms"] == ["brake", "control", "module"]
    assert component["saved_observation_count"] == 2
    assert component["component_operation_support"] == "unknown"
    assert component["documented_module_reference"]["code"] == "BCM"
    assert "PRIVATE_CANARY" not in json.dumps(context)
    assert "anonymous_obd_history" not in context
    with pytest.raises(ValueError, match="absent"):
        build_context(case, "COMPONENT:4/17")
    with pytest.raises(ValueError, match="short indexed"):
        build_context(case, "COMPONENT:../../private")


def test_component_without_verified_index_does_not_forward_description(case: Path) -> None:
    cache = case.parent / "dashboard-data.json"
    data = json.loads(cache.read_text())
    data["wiring"] = {
        "components": [{"designation": "7/42", "description": "Pressure sensor PRIVATE_CANARY"}]
    }
    cache.write_text(json.dumps(data))
    component = build_context(case, "COMPONENT:7/42")["component_reference"]
    assert component["descriptor_terms"] == []
    assert component["index_provenance"] == "unverified"
    assert component["saved_observation_count"] == 0


@pytest.mark.parametrize("stored_reply_present", [True, False])
def test_mismatched_stored_count_preserves_declared_count_and_unknown_absence(
    case: Path, stored_reply_present: bool
) -> None:
    cache = case.parent / "dashboard-data.json"
    data = json.loads(cache.read_text())
    snapshot = data["sessions"][1]["data"]
    if not stored_reply_present:
        snapshot["stored"]["responses"] = []
    snapshot["stored_count_mismatches"] = {"0x12": {"reported": 1, "observed": 0}}
    snapshot["readiness"]["responses"][0]["dtc_count"] = 1
    cache.write_text(json.dumps(data))
    source = build_context(case, "overview")["anonymous_obd_history"][1]["responders"][0]
    assert source["declared_dtc_count"] == 1
    assert source["stored"]["codes"] == []
    assert source["stored"]["count_mismatch"] is True
    assert source["stored"]["complete"] is False


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ("pending_positive", "replied"),
        ("negative_positive", "mixed"),
        ("pending_only", "response_pending"),
    ],
)
def test_interim_pending_is_superseded_only_for_its_responder(
    case: Path, statuses: str, expected: str
) -> None:
    cache = case.parent / "dashboard-data.json"
    data = json.loads(cache.read_text())
    snapshot = data["sessions"][0]["data"]
    final = snapshot["stored"]["responses"][0]
    interim = {
        "source_address": "0x12",
        "status": "negative_response" if statuses == "negative_positive" else "response_pending",
    }
    snapshot["stored"]["responses"] = (
        [interim]
        + ([final] if statuses != "pending_only" else [])
        + [{"source_address": "0x13", "status": "response_pending"}]
    )
    cache.write_text(json.dumps(data))
    sources = build_context(case, "overview")["anonymous_obd_history"][0]["responders"]
    assert sources[0]["stored"]["status"] == expected
    assert sources[1]["stored"]["status"] == "response_pending"


def enable_brief(case: Path, text: str, name: str = "Repair decision brief.md") -> Path:
    settings = json.loads(case.read_text())
    settings["agent_brief"] = name
    case.write_text(json.dumps(settings))
    path = case.parent / name
    path.write_text(text)
    return path


@pytest.mark.parametrize("selection", ["overview", "ECM", "CCM"])
def test_owner_brief_reaches_selected_context_without_other_private_settings(
    case: Path, selection: str
) -> None:
    text = "Prioritize S1 observed oil leak. DIY: inspection. Shop: verify P1 before replacement."
    path = enable_brief(case, text)
    context = build_context(case, selection)
    assert context["owner_repair_brief"] == {"text": text, "truncated": False}
    assert str(path) not in json.dumps(context)
    assert "PRIVATE_CANARY" not in json.dumps(context)


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_submitted_question_sends_owner_brief_once_through_each_client(
    case: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: str
) -> None:
    auth = (
        "Logged in using ChatGPT"
        if client == "codex"
        else {
            "loggedIn": True,
            "authMethod": "claude.ai",
            "apiProvider": "firstParty",
            "subscriptionType": "max",
            "apiKeySource": None,
        }
    )
    log = dummy(tmp_path, monkeypatch, client, auth)
    text = "S1 saved shop observation; prefer DIY inspection and obtain a quote before shop work."
    enable_brief(case, text)
    assert (
        ask(case, client, "overview", "What should I inspect first?") == "Answer from local dummy"
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 2
    payload = json.loads(calls[1]["prompt"].split("\n", 1)[1])
    assert payload["context"]["owner_repair_brief"]["text"] == text
    assert calls[0]["prompt"] == ""


def test_unicode_brief_is_bounded_and_clipping_is_disclosed_in_answer(
    case: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = dummy(tmp_path, monkeypatch, "codex", "Logged in using ChatGPT")
    enable_brief(case, "Inspect S1. " + "é" * 3000)
    context = build_context(case, "overview")["owner_repair_brief"]
    assert context["truncated"] is True
    assert len(context["text"].encode("utf-8")) <= 4096
    answer = ask(case, "codex", "overview", "What should I inspect?")
    assert answer.startswith("Owner repair brief limited to 4 KiB;")
    assert answer.endswith("Answer from local dummy")
    assert len(log.read_text().splitlines()) == 2


@pytest.mark.parametrize("value", ["../outside.md", "/private/outside.md", "notes.txt", 4, ""])
def test_invalid_brief_path_is_refused_before_starting_client(
    case: Path, monkeypatch: pytest.MonkeyPatch, value: object
) -> None:
    settings = json.loads(case.read_text())
    settings["agent_brief"] = value
    case.write_text(json.dumps(settings))
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: pytest.fail("Client started"))
    with pytest.raises(ValueError, match="agent_brief"):
        ask(case, "codex", "overview", "What should I inspect?")


def test_symlink_cannot_include_a_brief_from_outside_case(case: Path, tmp_path: Path) -> None:
    nested = tmp_path / "case"
    nested.mkdir()
    settings = nested / "case.json"
    settings.write_text(json.dumps({"agent_brief": "brief.md"}))
    (nested / "dashboard-data.json").write_text((case.parent / "dashboard-data.json").read_text())
    outside = tmp_path / "outside.md"
    outside.write_text("Outside private record")
    (nested / "brief.md").symlink_to(outside)
    with pytest.raises(ValueError, match="inside the case"):
        build_context(settings, "overview")


@pytest.mark.parametrize(
    "text",
    ["VIN 1ZZZZZZZ2Y1234567", "read /private/owner/data", "a@example.org", "48 6b 12 41 00", ""],
)
def test_private_or_empty_brief_is_refused_without_starting_client(
    case: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    enable_brief(case, text)
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: pytest.fail("Client started"))
    with pytest.raises(ValueError, match="repair brief"):
        ask(case, "codex", "overview", "What should I inspect?")


def test_missing_brief_error_does_not_expose_local_path(case: Path) -> None:
    path = enable_brief(case, "Observation")
    path.unlink()
    with pytest.raises(ValueError, match="could not be read") as error:
        build_context(case, "overview")
    assert "could not be read" in str(error.value)
    assert str(path) not in str(error.value)


def test_owner_brief_is_also_present_for_an_indexed_component(case: Path) -> None:
    cache = case.parent / "dashboard-data.json"
    data = json.loads(cache.read_text())
    data["wiring"] = {"components": [{"designation": "7/42", "description": "Pressure sensor"}]}
    cache.write_text(json.dumps(data))
    text = "Inspect P1 before deciding DIY versus a shop repair."
    enable_brief(case, text)
    context = build_context(case, "COMPONENT:7/42")
    assert context["owner_repair_brief"]["text"] == text
    assert context["component_reference"]["designation"] == "7/42"
    assert "anonymous_obd_history" not in context
