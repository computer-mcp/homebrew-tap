# Contributing

Product repositories own published releases and acceptance records. This tap
owns the installation template in `scripts/templates/` and accepted distribution
inputs in `Metadata/`. The generated cask belongs in `Casks/`.

Run the updater tests, layout check and workflow lint before opening a pull request.

```sh
python3 -B -m unittest discover -s tests
python3 -B scripts/release_updates.py validate-layout
actionlint
```

When the cask is present, also run `brew test-bot --only-tap-syntax --tap=computer-mcp/tap`.
CI runs the Homebrew checks and verifies cask installation on macOS when the
cask is present. Its `validate` aggregate requires every `test-bot` matrix result to pass.
Release candidate verification preserves active runs and does not use caches.
Source policy checks run separately, including after pull request title edits.

Use Conventional Commit subjects and signed commits. Contributions are provided
under this repository's Apache-2.0 license.
