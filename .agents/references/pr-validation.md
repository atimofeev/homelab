# PR validation

`.github/workflows/validate.yaml` runs on every PR, pushes to main, and manual dispatch.
No path filters: every PR receives the same three checks, including Renovate PRs.
Jobs have read-only repository access, no infrastructure secrets, and no persisted
checkout credentials.

## Tool containers

Never install validation tools at pipeline runtime. Use prebuilt images, pinned by
version and digest. GitHub's hosted Ubuntu runner only supplies Docker and runs
checkout; all validation commands execute in containers:

- `quay.io/helmpack/chart-testing:v3.15.0`: preinstalled yamllint, Helm, Python and
  PyYAML. Shared by YAML linting and chart/resource preparation.
- `ghcr.io/yannh/kubeconform:v0.8.0`: official kubeconform image.
- `ghcr.io/opentofu/opentofu:1.13.10`: official OpenTofu image for both init and validate.

No setup actions, pip/apk/apt installs, or executable downloads in the workflow.
Public chart/schema data and OpenTofu provider schemas still require network access.

## Checks

- `yamllint`: relaxed YAML linting, unlimited line length, GitHub's `on` key
  supported. Helm templates are excluded because they are not plain YAML.
- `kubeconform`: strict schema validation of application manifests, including
  self-managed ArgoCD and its policies, and all declared Helm charts rendered with their
  configured release names, namespaces, values and tracked Kubernetes version.
  Helm values schema validation stays enabled. Unsupported Helm options fail
  explicitly rather than silently omitting values.
- `tofu (infra)`: `tofu init -backend=false -input=false`, then
  `tofu validate`, inside the same pinned official image. Fresh containers
  need init to download provider schemas; there is no backend/state access, plan,
  apply, data-source read, or provider configuration against live services.

## AI review

`.github/workflows/pr-agent.yml` runs PR-Agent on every PR using the
`pragent/pr-agent:0.51.0-github_action` image pinned by digest and
`deepseek/deepseek-v4-flash`. Pin the runtime image, not just the upstream action
SHA: that action wraps the rolling `pragent/pr-agent:github_action` image. Verify
replacement image digests with `gh attestation verify oci://index.docker.io/pragent/pr-agent@sha256:<digest> --repo The-PR-Agent/pr-agent`.
It posts a persistent review comment with repository context and
infrastructure-upgrade instructions. The job receives only `GITHUB_TOKEN` and
`DEEPSEEK_API_KEY`; it has no infrastructure credentials and does not execute
the PR's test or build commands.

PR-Agent's native finding history includes resolved review threads and their
latest replies. The workflow increases its context budget to 20,000 characters
and instructs the reviewer not to repeat dismissed concerns without new evidence
in the diff. This reduces repetition but does not guarantee semantic deduplication.

The `pr-review` workflow exposes two separate checks:

- `pr-agent-execution`: the GitHub Actions job that runs the reviewer.
- `PR Agent - Review`: the reviewer's SHA-scoped merge recommendation, using
  PR-Agent's native check name.

The verdict conclusions are:

- `no_concerns_found` is a successful check.
- `needs_review` is a GitHub check run with a `neutral` conclusion, not a
  pending commit status. It satisfies a required check without blocking a merge.
- `changes_required` is a failed check.

The workflow job can remain green while this separate check fails. Start with
`PR Agent - Review` non-required and assess its findings on real Renovate PRs
before giving it veto power over manual merges. Non-required does not mean
ignored by Renovate: its default green-check policy can still stop automerge on
a failed AI check or workflow job. Fork and Dependabot PRs cannot run this
review successfully with the current `pull_request` trigger because they
receive no Actions secrets.

PR-Agent's computed verdict includes a `Human authors` check. Renovate PRs fail
that check, so they normally start at `needs_review` even when the model finds no
problems. The model can still raise the result to `changes_required` for a
concrete blocking issue or high risk. This verdict is advisory evidence, not
proof that an upgrade is safe. PR titles, descriptions, and diffs are
author-controlled input, so neither a clean nor a neutral AI result is security
evidence. Keep `yamllint`, `kubeconform`, and `tofu (infra)` required
independently of the AI verdict.

Before optionally making `PR Agent - Review` required, confirm that all PRs use
same-repository branches, configure the secret, and verify check publication.
When retiring a required reviewer, remove the required check from the ruleset
before deleting the workflow or secret: a required check that never reports
blocks every new commit. Restore the secret and rerun the review, or temporarily
remove the requirement, to recover.

`deepseek/deepseek-v4-pro` is the fallback when the primary model fails. If both
models fail, the workflow fails without publishing a new verdict; an existing
verdict on the same SHA is not invalidated. Publishing the SHA-scoped verdict
also disables upstream unchanged-diff skipping, so reruns still invoke the model.
The reviewer receives diffs and repository context, not upstream release notes
or old/new chart renders; it does not replace dependency-upgrade compatibility
review.

While using `pull_request`, the workflow version comes from the PR and can be
changed by anyone who can push a same-repository branch, exposing the secret
and write token. Restrict branch-push access to trusted users. Once the
workflow is on the default branch, prefer PR-Agent's documented
`pull_request_target` setup for untrusted contributions; never check out and
execute PR code in that privileged job.

The rendering helper prepares `.validation/manifests` and `.validation/schemas` for
kubeconform's separate container. It derives custom-resource schemas from served
CRDs in pinned Helm output, checking served versions before public catalog fallback.
An old catalog schema cannot resurrect an API removed by those charts. CRD objects
use the matching Kubernetes release's official OpenAPI schema.

Defaulted required fields are optional for offline checks, matching API-server
ordering; explicit values still undergo type/constraint validation. Duplicate YAML
keys and missing schemas fail. No blanket `ignore-missing-schemas` or kind skips.

## Automerge and limits

The `apps/**` patch rule uses Renovate-managed PR merging
(`platformAutomerge: false`), retaining the default requirement for green checks.
ArgoCD is excluded by a later rule: `apps/argocd/**` and `infra/argocd.tf` share
the `argocd dependencies` group and always require manual review, including patches.
Other application minor/major and infrastructure updates also remain manual.
Renovate's green-check gate has no dependency on GitHub native automerge or
unconfigured branch protection; failed checks can stop it even when they are
not required by a ruleset. Require the three deterministic validation checks in
GitHub branch protection to protect manual merges. Leave `PR Agent - Review`
non-required during the initial rollout. Remove the retired `tofu (.)`
requirement if configured; the workflows do not alter repository settings.

Remote Git sources (currently the Gateway API CRD bundle) are logged but not
rendered. Kustomize inputs are schema-checked, but builds/generated assets are not
rendered. The self-managed ArgoCD chart is rendered like other Applications,
including its CRDs. Kubeconform does not execute CEL,
admission webhooks, Helm hooks, or live rollout/storage/migration checks.

Local verification should use the workflow's exact images and commands in a clean
disposable repository copy. Never initialize over an existing local backend cache
or mount live state/credentials into validation containers.
