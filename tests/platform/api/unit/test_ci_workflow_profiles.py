"""Generated YAML retains its identity and effective profile without mutating policies."""

import hashlib
from types import SimpleNamespace

import pytest
import yaml

from throng_api.ci_workflow import render


@pytest.mark.parametrize("mode", ["absent", "legacy", "all", "narrow"])
@pytest.mark.parametrize("explicit_path", [False, True])
@pytest.mark.parametrize("job", [None, "build_112857", "build_" + "x" * 506])
def test_yaml_uses_selected_profile_and_identity_without_changing_the_route(
    mode, explicit_path, job
):
    """Legacy/default and explicit instances must keep separate identities and exact profile timeouts, including long jobs and literal branch filters."""
    default, deploy = ".github/workflows/ci.yml", ".github/workflows/deploy.yml"
    route = SimpleNamespace(
        id="01234567-89ab-cdef-0123-456789abcdef",
        ref="refs/heads/release/!v+1-🧪",
        workflow_path=default,
        job_key="test",
        preparation_seconds=90,
        timeout_seconds=3600,
        workflow_profiles={deploy: {"preparation_seconds": 300, "timeout_seconds": 61}},
    )
    if mode != "absent":
        route.workflow_paths = {"legacy": None, "all": [], "narrow": [deploy]}[mode]
    before = vars(route).copy()
    path, target = (deploy if explicit_path else default), job or "test"
    text = render(route, workflow_path=deploy if explicit_path else None, job_key=job)
    workflow = yaml.load(text, Loader=yaml.BaseLoader)
    assert text.startswith(f"# Apply runs-on and timeout-minutes to {path},")
    assert workflow["on"]["push"]["branches"] == [r"release/\!v\+1-🧪"]
    assert set(workflow["jobs"]) == {target}
    task = workflow["jobs"][target]
    workflow_hash = hashlib.sha256(path.encode()).hexdigest()[:16]
    job_hash = hashlib.sha256(target.encode()).hexdigest()[:12]
    assert f"mc-{route.id.replace('-', '')}-{workflow_hash}-{job_hash}-" in task["runs-on"]
    assert "github.run_id, github.run_attempt, strategy.job-index || 0" in task["runs-on"]
    assert task["timeout-minutes"] == ("2" if explicit_path else "60")
    assert vars(route) == before
