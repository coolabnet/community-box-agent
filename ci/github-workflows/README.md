# Staged GitHub Actions workflows

The Claude GitHub App that opened these PRs has no `workflows` permission, so
it can't write under `.github/workflows/`. New workflows are staged here.
To turn one on, move it and push from an account that can:

```bash
git mv ci/github-workflows/<name>.yml .github/workflows/<name>.yml
git commit -m "ci: enable <name>"
git push
```

| File | Plan item | Runner | Trigger |
| --- | --- | --- | --- |
| `hermes-go-no-go.yml` | C1 Hermes go/no-go | ubuntu-latest | push to main, PRs touching the gateway, weekly, manual |
| `powercut-prescreen.yml` | C2 power-cut pre-screen | ubuntu-24.04 + KVM | PRs touching core/ or the pre-screen, weekly, manual |
| `router-fixture.yml` | C3 virtual router fixture | ubuntu-24.04 + KVM | PRs touching the fixture or playbooks, weekly, manual |
| `phone-bootstrap.yml` | C4 phone bootstrap probes | ubuntu-24.04 + KVM, API 30 and 34 | PRs touching the probes, weekly, manual |
