# Security Policy

## Supported versions

Security fixes apply to the current version, 1.0.0, and the main branch.

## Reporting a vulnerability

To report a security issue, open an issue in [BenFrohman/directive-watchdog](https://github.com/BenFrohman/directive-watchdog/issues) asking the maintainer for a private way to share details. Do not put exploit details, credentials or real task data in a public issue. Once you have a private channel, include the affected commit and steps to reproduce the issue using synthetic data.

## Scope

Directive Watchdog reads JSON task files and prints alerts. It does not send messages or make network requests. Delivery channels set up by the user are responsible for protecting their own credentials and keeping task data private.
