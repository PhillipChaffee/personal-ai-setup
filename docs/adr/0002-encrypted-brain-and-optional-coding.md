# 0002 · Encrypted brain and optional coding

Accepted December 12, 2026. Supersedes the wizard and agent catalog portions of [ADR 0001](0001-pivot-to-herdr-and-wizard-front-door.md).

The base is one private Goose hub for the Mac's Goose Desktop client. One setup script installs the hub. A second script explicitly adds herdr, OpenCode and Pi. Access is through Tailscale. Coding uses direct remote attach. Scheduled jobs remain out of scope.

Use Ubuntu's guided LUKS installation on a fresh Hetzner machine. The old cloud image left the system disk outside the encrypted data volume. A single encrypted root protects system and application state and requires one console unlock per reboot. Boot code remains readable. FileVault is optional on the Mac.

Use one Together provider by default. Keep repository write access on the Mac. Each publication requires reviewing the commit and destination before the push and PR. The project has no management CLI or interactive setup wizard.
