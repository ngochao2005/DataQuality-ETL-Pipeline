import os
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def run_config_check(environment):
    env = os.environ.copy()
    env.pop("PIPELINE_ENV", None)
    env.pop("ALLOW_PRODUCTION", None)

    if environment is not None:
        env["PIPELINE_ENV"] = environment

    if environment == "PRODUCTION":
        env["ALLOW_PRODUCTION"] = "YES"

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from config import PIPELINE_ENV, STAGING_VIEW, DW_SCHEMA; "
                "print(PIPELINE_ENV); "
                "print(STAGING_VIEW); "
                "print(DW_SCHEMA)"
            ),
        ],
        cwd=PROJECT_ROOT / "src",
        env=env,
        capture_output=True,
        text=True,
    )

    return result


def test_production_environment_configuration():
    result = run_config_check("PRODUCTION")

    assert result.returncode == 0
    assert "PRODUCTION" in result.stdout
    assert "staging.vw_ProductionRawRetailTransactions" in result.stdout
    assert "dw" in result.stdout.splitlines()


def test_missing_environment_is_rejected():
    result = run_config_check(None)

    assert result.returncode != 0
    assert "PIPELINE_ENV is required" in result.stderr


def test_production_requires_explicit_opt_in():
    env = os.environ.copy()
    env["PIPELINE_ENV"] = "PRODUCTION"
    env.pop("ALLOW_PRODUCTION", None)

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import config",
        ],
        cwd=PROJECT_ROOT / "src",
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "PRODUCTION execution requires explicit opt-in" in result.stderr


def test_test_environment_configuration():
    result = run_config_check("TEST")

    assert result.returncode == 0
    assert "TEST" in result.stdout
    assert "staging_test.vw_TestRawRetailTransactions" in result.stdout
    assert "dw_test" in result.stdout.splitlines()


def test_invalid_environment_is_rejected():
    result = run_config_check("INVALID")

    assert result.returncode != 0
    assert "ValueError" in result.stderr
