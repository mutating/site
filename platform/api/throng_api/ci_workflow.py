"""The workflow requests a label before any runner starts, and GitHub reports it in workflow_job."""

import hashlib
import json
import re
from uuid import UUID

import yaml

from throng_api.ci_profiles import effective_profile

WEBHOOK_LABEL = re.compile(
    r"mc-(?P<route>[a-f0-9]{32})-(?P<workflow>[a-f0-9]{16})-[a-f0-9]{12}"
    r"-(?P<run>[1-9][0-9]{0,18})-(?P<attempt>[1-9][0-9]{0,9})-[0-9]{1,3}"
)


def workflow_digest(path):
    return hashlib.sha256(path.encode()).hexdigest()[:16]


def render(route, *, workflow_path=None, job_key=None):
    path, job = workflow_path or route.workflow_path, job_key or route.job_key
    job_digest = hashlib.sha256(job.encode()).hexdigest()[:12]
    prefix = f"mc-{UUID(route.id).hex}-{workflow_digest(path)}-{job_digest}"
    profile = effective_profile(route, path, ("timeout_seconds",))
    branch = route.ref.removeprefix("refs/heads/")
    # GitHub reads template markers in a push filter. The job condition still scopes the run.
    pattern = "**" if "${{" in branch else literal_branch(branch)
    branch_filter = yaml.safe_dump(pattern, default_style='"').strip()
    # Keep the ref literal in both YAML and GitHub's expression parser.
    ref_json = json.dumps(route.ref).replace("$", r"\u0024").replace("'", "''")
    condition = (
        f"github.ref == fromJSON('{ref_json}') && "
        "(github.event_name == 'push' || github.event_name == 'workflow_dispatch')"
    )
    return f"""# Apply runs-on and timeout-minutes to {path}, keeping the existing job steps.
# Combine if with any existing job condition.
# Mutating Compute provisions a one-job runner when GitHub queues this job.
name: Mutating Compute CI
on:
  push:
    branches: [{branch_filter}]
  workflow_dispatch:
permissions:
  contents: read
jobs:
  {json.dumps(job)}:
    if: {json.dumps(condition)}
    runs-on: ${{{{ github.ref_type == 'branch' && format('{prefix}-{{0}}-{{1}}-{{2}}', github.run_id, github.run_attempt, strategy.job-index || 0) || 'mc-unsupported-ref' }}}}
    timeout-minutes: {(profile["timeout_seconds"] + 59) // 60}
    steps:
      - run: uname -a
"""


def literal_branch(branch):
    """A selected Git ref is a literal name rather than a GitHub branch filter pattern."""
    return "".join("\\" + char if char in "*?[]+!" else char for char in branch)
