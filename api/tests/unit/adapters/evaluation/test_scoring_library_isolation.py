"""The API process never loads Ragas or LangChain (spec P7-01). Checked in a fresh interpreter."""

import subprocess
import sys
from pathlib import Path

from tests.conftest import TEST_SECRET_KEY

API_ROOT = Path(__file__).resolve().parents[4]
PROBE = """
import sys
from app import create_app
from configs import DawkeepSettings
create_app(DawkeepSettings(DAWKEEP_SECRET_KEY=sys.argv[1], _env_file=None))
import adapters.evaluation.ragas.scorer
heavy = ("ragas", "langchain", "langchain_core", "langchain_community", "langchain_openai", "instructor")
print("LOADED:" + ",".join(sorted({name.split(".")[0] for name in sys.modules} & set(heavy))))
"""


def test_building_the_api_loads_no_scoring_library() -> None:
    done = subprocess.run(
        [sys.executable, "-c", PROBE, TEST_SECRET_KEY],
        cwd=API_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )

    assert done.stdout.strip().splitlines()[-1] == "LOADED:"
