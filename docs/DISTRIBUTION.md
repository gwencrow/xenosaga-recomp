# Distribution and Game Ownership Policy

## Purpose

Xenosaga Recompiled is an unofficial fan-developed project dedicated
to game preservation, graphical and performance improvements,
modern hardware compatibility, and additional modifications.

The project does not own the rights to Xenosaga. All rights to the
original game and its associated intellectual property remain with
their respective rights holders.

This project is not affiliated with or endorsed by Bandai Namco
or Monolith Soft.

## User-provided game

Users must provide their own legally obtained copy of Xenosaga
Episode I in a supported ISO format.

Launcher integrations, including RecompLauncher, must require
the user's disc image for initial game preparation.

Game-specific extraction, recompilation, compilation and asset
processing must occur locally on the user's computer.

The launcher must not download proprietary game content or upload
the user's disc image or generated game files to external services.

Identification hashes and disc validation establish compatibility,
not proof of legal ownership.

## Permitted distribution

Subject to applicable licensing and provenance review, public
packages may contain:

- Project-authored launcher and integration code.
- Independently developed runtime code and tools.
- Recompilation and analysis tools.
- Reviewed source patches and configuration files.
- RecompLauncher manifests and integration metadata.
- Redistributable third-party dependencies.
- Independently authored modifications and presentation assets.
- Required licenses, notices and documentation.

Every distributed component must have an established source,
applicable license and authorization for redistribution.

## Prohibited distribution

Do not distribute, publish, commit or upload:

- Original game disc images or extracted game files.
- Original executable files, overlays or firmware modules.
- Recompiled or decompiled proprietary game source code.
- Game-derived object files, libraries or native executables.
- Original game textures, models, music, dialogue or cinematics.
- Game-derived VU1 recordings and generated native routines.
- Raw memory dumps, graphics captures and private gameplay evidence.
- User saves or other personal data without explicit authorization.

These restrictions apply to Git repositories, releases, launcher
packages, download servers, CI artifacts, shared build caches,
support attachments and automated agent outputs.

Existing documentation imagery is separate from installation
packages and remains subject to its own rights and attribution
requirements.

## Local installation boundaries

Locally generated game files and playable executables must remain
separate from publicly distributable components.

Never construct a public release by archiving an entire development,
build, installation or production directory.

Do not include private game-derived build caches in launcher
updates, cloud synchronization or diagnostic submissions.

The original disc image must be treated as a read-only input.

## Release packaging requirements

Public releases must:

1. Be constructed in a dedicated, clean packaging directory.
2. Use an explicit allowlist of reviewed files.
3. Record component provenance, versions and checksums.
4. Preserve applicable third-party licenses and notices.
5. Reject unexpected files, unreviewed binaries and unsafe paths.
6. Inspect the complete contents of the resulting archive.
7. Verify that installation cannot produce a playable game without
   a supported user-provided ISO.
8. Obtain explicit maintainer approval before publication.

Filename exclusions alone are insufficient. Git ignore rules are
a supplementary safeguard, not a release-content security boundary.

Automated packaging and validation must enforce these requirements
before public RecompLauncher integration is approved.

## Launcher research and release history

RL02A integrated the portable Windows build backend. RL02B through RL02D
explored verified dependency provisioning, local preparation from a
user-supplied ISO, and separate storage for builds, caches and player data.
The [launcher guide](LAUNCHER.md) describes the tested workflows and the
source overlay.

The remaining release milestones were RL03 (allowlisted packaging and
release-content checks), RL04 (clean installation and validation of the
distribution boundary), and RL05 (RecompLauncher catalog information on
ownership and ISO requirements). These remained unfinished. Any downstream
distribution must still meet the requirements above.

## Licensing

The project's software license does not grant rights to Xenosaga
or proprietary material derived from it.

Preservation and noncommercial intent do not independently
establish permission to redistribute copyrighted material.

Where redistribution rights are uncertain, exclude the component
until the applicable rights and licensing requirements are resolved.
