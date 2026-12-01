# Changelog

All notable changes to this Feature, newest first, in the form of
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Each entry says what changed for a user
of the Feature and whether they must act (an option renamed, a task removed, a rebuild needed).
The version in `devcontainer-feature.json` is bumped in the same change that adds its entry
here; `task lint` fails when the entry is missing.

## [0.1.0] - 2026-12-01

### Added

- First release: [opencode](https://opencode.ai) 1.19.6 pinned (SHA-256 in `digests.txt`; other versions are checked against the digest on the release page or the `sha256` option), pointed at an OpenAI-compatible endpoint through the `endpoint`, `model` and `apiKeyEnv` options. The system-wide config is `/usr/local/share/open-model-agent/opencode.json`, found through `OPENCODE_CONFIG`; the API key is read from an environment variable at run time and never written. Updates and session sharing are off. Installs system-wide, so it works when Envbuilder or the devcontainer CLI builds the image and the remote user is created later. Tasks `open-model-agent:version`, `:check`, `:run` and `:models`. Add the Feature, set the endpoint and model, rebuild; nothing else to do.
