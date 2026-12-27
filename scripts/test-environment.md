# Disposable test environment

Run from WSL at the repository root. The image references and scratch ceilings live in [test-images.env](test-images.env). All test processes run in disposable containers. Never install test packages in the WSL distribution or the checkout.

Run `bash scripts/check-readiness.sh` for Debug and Release native checks, ABI verification, compiler packaging, conformance, Python tests and optimized LiveKit checks. This covers local harnesses only. A live platform requires a separate isolated host test. For a focused command use `bash scripts/test-container.sh docs python --version` or replace the profile and arguments with the desired command. The working directory is /tmp.

| Base image | Cached size | Toolchain | Use |
|---|---:|---|---|
| node:22-bookworm, linux/amd64 | 1,623,949,612 bytes | G++ 12.2, Make 4.3, Python 3.11.2 | Native checks, compiler and combined suites |
| python:3.11-slim, linux/amd64 | 187,078,650 bytes | Python 3.11.18, pip 24 | Lightweight checks and isolated dependency bootstrap |

Neither image includes CMake. The Python base lacks pytest. The build and suite profiles bootstrap CMake 3.31.6 and pytest 8.4.2 through a separate disposable container with package-index access and no source mount. The suite profile adds the direct dependencies in [test-requirements.txt](test-requirements.txt). Transfer only installed tools over a pipe into bounded tmpfs. Tests see a read-only checkout at /src and no network. This avoids retaining wheel caches, Docker build layers or a second working copy. The pinned references require locally available images. Direct Python dependency pins do not yet lock transitive versions.

## Resource limits

Inventory at first run measured 43,063,529,472 bytes free on the Windows checkout drive and approximately 835 GB free on the WSL filesystem. Docker already held 165 images and 96.95 GB of build cache. Leave those resources untouched. The workspace drive is the limiting measurement. Preserve 10 GiB plus the requested scratch budget on that drive before launch. Use at most 128 MiB for documentation, 512 MiB for Python and 2 GiB per native job. Serialize heavy runs. Temporary storage is bounded independently of that free-space check.

The coordinator records the run label, image references, command, exit code and cleanup result. Inspect the label after interrupted runs. Never remove another project's resources. File changes made concurrently outside the container may affect the reported free-space delta.
