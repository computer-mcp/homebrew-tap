<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/logo/logo-dark.png">
    <img src=".github/assets/logo/logo-light.png" width="128" height="128" alt="">
  </picture>
</p>

<h1 align="center">Homebrew Tap</h1>

<p align="center">Homebrew tap for Computer MCP.</p>

<p align="center">
  <a href="https://github.com/computer-mcp/homebrew-tap/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/computer-mcp/homebrew-tap/tests.yml?branch=master&label=tests&style=flat"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue?style=flat"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#how-packages-are-updated">Updates</a> ·
  <a href="#add-a-product">Add a product</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

## Overview

This tap distributes the original Computer MCP app from verified product releases. The product
repository owns release versions, artifacts and compatibility. Plugins and Swift SDKs use their
own distribution channels.

## Quick look

| Package | Kind | Source | Minimum macOS |
| --- | --- | --- | --- |
| `computer-mcp` | Cask | [computer-mcp/computer-mcp](https://github.com/computer-mcp/computer-mcp) | 14 |

## Install

The Computer MCP cask appears after the first eligible stable release is published and
accepted by the release update workflow. Once it appears, install it with Homebrew.

```sh
brew install --cask computer-mcp/tap/computer-mcp
```

On Homebrew versions that require trust for third-party casks, first run
`brew trust --cask computer-mcp/tap/computer-mcp`.

## How packages are updated

The release update workflow runs on a repository dispatch or when started manually. It verifies
the published stable release's source tag, artifact checksums and acceptance records. It creates
the first cask from the reviewed template and updates an existing cask with
`brew bump-cask-pr --write-only`. `Metadata/` records the accepted distribution inputs.

When no eligible release exists, discovery succeeds and ends the update. CI always runs Python
tests and validates the tap layout. Once the cask exists, CI also runs Homebrew checks and verifies
the installed app's version, signature and notarization. The updater GitHub App submits a signed
pull request after candidate verification and enables squash auto-merge so required checks gate
the merge.
Dependabot opens weekly GitHub Actions update pull requests; review them and their CI results
before merging.

## Add a product

Review the product's release acceptance contract, add its source to `release-sources.json`, and
implement its validation and cask template in `scripts/`. Run the Python tests and layout check
from the tap checkout.

```sh
python3 -B -m unittest discover -s tests
python3 -B scripts/release_updates.py validate-layout
```

When a cask is present, also run `brew test-bot --only-tap-syntax --tap=computer-mcp/tap`.

## Contributing

See the [contributor guide](CONTRIBUTING.md).

## License

[Apache License 2.0](LICENSE).
