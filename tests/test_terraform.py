from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.conftest import BLUEPRINTS

INFRA_DIRS = [
    BLUEPRINTS / "airwallex-treasury-agentcore" / "infra",
    BLUEPRINTS / "connect-voice-agentcore" / "infra",
    BLUEPRINTS / "apra-cfo-governance-agentcore" / "infra",
]


def _terraform() -> str:
    path = shutil.which("terraform")
    if path is None:
        pytest.skip("terraform is not installed")
    return path


@pytest.mark.parametrize("infra", INFRA_DIRS, ids=lambda p: p.parent.name)
def test_required_terraform_files_exist(infra: Path) -> None:
    for name in ("main.tf", "variables.tf", "outputs.tf"):
        assert (infra / name).is_file()
    text = (infra / "main.tf").read_text(encoding="utf-8")
    assert "ap-southeast-2" in (infra / "variables.tf").read_text(encoding="utf-8")
    assert "aws_kms_key" in text
    vars_text = (infra / "variables.tf").read_text(encoding="utf-8")
    assert 'default     = "ap-southeast-2"' in vars_text


@pytest.mark.parametrize("infra", INFRA_DIRS, ids=lambda p: p.parent.name)
def test_terraform_fmt_and_validate(infra: Path) -> None:
    terraform = _terraform()
    fmt = subprocess.run(
        [terraform, "fmt", "-check", "-recursive"],
        cwd=infra,
        check=False,
        capture_output=True,
        text=True,
    )
    assert fmt.returncode == 0, fmt.stdout + fmt.stderr
    init = subprocess.run(
        [terraform, "init", "-backend=false", "-input=false"],
        cwd=infra,
        check=False,
        capture_output=True,
        text=True,
    )
    assert init.returncode == 0, init.stdout + init.stderr
    validate = subprocess.run(
        [terraform, "validate"],
        cwd=infra,
        check=False,
        capture_output=True,
        text=True,
    )
    assert validate.returncode == 0, validate.stdout + validate.stderr
