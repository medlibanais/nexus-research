# Security policy

## Supported versions

Nexus Research has no versioned releases yet. Only the latest commit on `main` receives security
fixes.

## Reporting a vulnerability

Please report vulnerabilities privately. Do not open a public issue, pull request or discussion.

- Use GitHub's private vulnerability reporting: **Security → Report a vulnerability** on this
  repository.
- If that option is not available to you, open an issue that asks for a private contact channel,
  without any vulnerability details.

Include:
- the affected component (API, worker, web app, Docker images, CI);
- the steps to reproduce, and a proof of concept if you have one;
- the impact you expect, for example credential exposure, SSRF, cross-user data access or prompt
  injection that leads to a tool action.

**Never include real API keys, passwords or personal data in a report.** If a key was exposed, revoke
it with its provider first.

You can expect an acknowledgement within 7 days. We will tell you the outcome, and credit you in the
fix if you want.

## Scope

In scope: everything in this repository, including the default Docker Compose and deployment
configuration.

Out of scope:
- vulnerabilities in third-party model or search providers;
- findings that need a compromised host or a leaked `NEXUS_ENCRYPTION_KEYS`;
- prompt injection that only changes report wording, with no tool action, data access or citation
  of a source that was never retrieved. The threat model accepts this residual risk.
- denial of service through volume alone against a self-hosted instance.

## How the application is secured

The threat model is in [docs/security.md](docs/security.md). It lists the assets, the trust
boundaries, and each threat with its mitigation and the test that proves it.
