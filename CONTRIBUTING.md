# Contributing to GeoSynapse

Use a short branch from the agreed base. Describe the research question, the observation unit, the failure case and the checks you ran. Include a synthetic regression test for changes to scoring, eligibility, provenance, sampling or geometry. Document protocol changes so earlier cohorts remain interpretable.

## Run the checks

Use a clean Python 3.12 environment from the repository root.

```sh
python -m pip install -r requirements-dev.txt -r requirements-segmentation.txt
python -m pip check
python -m unittest discover -s tests -v
python -m playwright install --only-shell chromium
python tests/browser_smoke.py
python -m app.services.network_service docs/examples/network.json --output artifacts/walk-demo
```

The ONNX requirements are optional for the dashboard. Omitting them skips the tiny ONNX integration test. Set `CHROMIUM_PATH` to use an existing Chromium executable. Use a new directory for each network run. The example shows a disconnected path and a deliberate lack of ratings. Checks use generated fixtures and pinned, attributed OpenStreetMap extracts and require no external imagery account, local model weights or GPU.

## Keep research records separate

- Use `data/runtime/` or `artifacts/` for working files. Review staged changes and keep participant identifiers, signed documents, private photos, credentials, exported studies, raw training sets and external model binaries out of public contributions. The [reviewed Tehran release](docs/TEHRAN_P0_P2.md) includes individually licensed public WebP previews and the two fitted parameter sets. Preserve the asset manifests, provenance, notices and tests when updating them.
- Describe data access and attribution in the analysis. Confirm each provider allows the proposed storage, processing and redistribution before sharing any data. Retain attribution for [OpenStreetMap](https://www.openstreetmap.org/copyright) extracts.
- The browser form hides review answers from the survey view. Run it in a controlled study setting. The dashboard, uploads and API share a server and do not provide separate access roles.
- Flag a change to a prompt, model digest, sample list or evaluation rule in the pull request. Keep old outputs separate from new runs.

See the [offline network example](docs/open-data/README.md) and [stop snapshots](docs/open-data/stops/README.md) for data attribution and limits. Never commit completed fieldwork sheets, participant codes or raw inference responses.

## Licensing

The [MIT license for the research tools](LICENSES/research-tools-MIT.txt) covers new files in this contribution explicitly marked with `SPDX-License-Identifier: MIT`. Those files use the existing GeoSynapse application interfaces. Other files retain their own licensing status.

The upstream snapshot at `bb812c8` did not include a project-wide license. The [GitHub licensing guide](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) describes the distinction between a public repository and a reusable open-source release. The project owner should confirm a license for the existing code and check third-party notices before a distribution. This contribution does not relicense upstream code, vendored libraries, data, images, model weights or participant records.
