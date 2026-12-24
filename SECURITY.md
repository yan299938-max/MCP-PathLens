# Security Policy

## Supported versions

MCP PathLens is in beta. Security fixes are applied to the latest release.

| Version | Supported |
| ------- | --------- |
| 0.9.x   | Yes       |
| < 0.9   | No        |

## Reporting a vulnerability

Please report suspected vulnerabilities privately. Do not open a public issue
for security problems.

- Use GitHub's private vulnerability reporting on the repository's **Security**
  tab if it is enabled.
- Otherwise, contact the maintainer through the GitHub profile linked from the
  repository.

Include the affected version, a description of the issue and reproduction steps.
Avoid attaching raw configuration files, API keys, tokens or personal usage
logs.

## Data handling

MCP PathLens runs locally. It reads client logs and configuration files in
read-only mode and stores its own state under the local PathLens data directory.
The app does not upload usage data.

The API benchmark feature sends requests to an endpoint you enter, using a key
you provide. That key is kept in memory for the session and is not written to
disk. Live benchmark requests may be billed by your provider.
