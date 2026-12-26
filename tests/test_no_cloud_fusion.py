"""hooks/no_cloud_fusion.sh refuses to start or drive Fusion in the cloud (CAD-RULES 35).

Only made-up calls: never call the real tools here, a broken hook would start the session this prevents."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SH = shutil.which("sh")


def _group():
    groups = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    return next(g for g in groups if "start_fusion" in g["matcher"])


@pytest.mark.parametrize("tool", ["mcp__Fusion_Compute__start_fusion", "mcp__Fusion_Compute__invoke_fusion",
                                  "mcp__claude_ai_Fusion_Compute__start_fusion", "mcp__0b1c-22__invoke_fusion"])
def test_starting_or_driving_cloud_fusion_is_caught(tool):
    assert re.search(_group()["matcher"], tool)


@pytest.mark.parametrize("tool", ["mcp__Fusion_Compute__stop_fusion", "mcp__Fusion_Compute__fusion_sessions",
                                  "mcp__Fusion_Compute__fusion_status", "mcp__Autodesk_Product_Help__search_help_content", "Bash"])
def test_other_tools_are_left_alone(tool):
    assert not re.search(_group()["matcher"], tool)


def _run(root, tool):
    cmd = _group()["hooks"][0]["command"].replace("${CLAUDE_PLUGIN_ROOT}", root)
    return subprocess.run([SH, "-c", cmd], input=json.dumps(dict(tool_name=tool, tool_input={})), capture_output=True, text=True, timeout=20)


@pytest.mark.skipif(not SH, reason="needs sh")
def test_the_registered_command_refuses_and_says_what_to_use():
    r = _run(ROOT.as_posix(), "mcp__Fusion_Compute__start_fusion")
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert r.returncode == 0 and out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "deny"
    assert "work PC" in out["permissionDecisionReason"] and "build123d" in out["permissionDecisionReason"]


@pytest.mark.skipif(not SH, reason="needs sh")
def test_a_missing_script_still_blocks(tmp_path):
    assert _run(tmp_path.as_posix(), "mcp__Fusion_Compute__start_fusion").returncode == 2     # exit 2 blocks the call
