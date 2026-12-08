"""Generated runner labels fit GitHub and the persisted runner identity."""

import json
import re
from types import SimpleNamespace

import pytest
import yaml

from throng_api.ci_workflow import WEBHOOK_LABEL, render


@pytest.mark.parametrize(
    "branch", ["release/it's", "release/foo\u0080bar\u0085👋", "feature/${{lookalike}}"]
)
def test_self_hosted_workflow_targets_an_exact_matrix_job_without_support_jobs(branch):
    """Render a distinct self-hosted label for each attempt and matrix element."""
    route = SimpleNamespace(
        id="01234567-89ab-cdef-0123-456789abcdef",
        ref=f"refs/heads/{branch}",
        workflow_path=".github/workflows/ci.yml",
        job_key="test",
        timeout_seconds=121,
    )
    document = yaml.load(render(route), Loader=yaml.BaseLoader)
    assert document["on"]["push"]["branches"] == ["**" if "${{" in branch else branch]
    assert set(document["jobs"]) == {"test"}
    task = document["jobs"]["test"]
    assert set(task) == {"if", "runs-on", "timeout-minutes", "steps"}
    condition = re.fullmatch(
        r"github\.ref == fromJSON\('(.*)'\) && "
        r"\(github\.event_name == 'push' \|\| github\.event_name == 'workflow_dispatch'\)",
        task["if"],
    )
    assert condition and "${{" not in task["if"]
    assert json.loads(condition[1].replace("''", "'")) == route.ref
    template = re.search(r"format\('([^']+)'", task["runs-on"])[1]
    example = template.format(2**63 - 1, 2**31 - 1, 255)
    assert len(example) == 100 and WEBHOOK_LABEL.fullmatch(example)
    assert task["timeout-minutes"] == "3"
    assert document["permissions"] == {"contents": "read"}
