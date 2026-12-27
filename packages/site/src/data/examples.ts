export interface ExamplePackage {
  readonly name: string;
  readonly packageType: string;
  readonly note?: string;
}

export interface ExampleRepo {
  readonly id: string;
  readonly short: string;
  readonly description: string;
  readonly packages: readonly ExamplePackage[];
  readonly listedExtensions: readonly string[];
  readonly highlights: readonly string[];
  readonly liveUrl: string | null;
  readonly liveLabel: string | null;
  readonly gitlabLiveUrl?: string | null;
  readonly workshopToml: string;
}

export interface PackageTypeInfo {
  readonly id: string;
  readonly desc: string;
  readonly doc: string;
}

export const GITHUB_ORG = "livery-examples";

export const EXT_REQUIRES: Record<string, readonly string[]> = {
  clippy: ["rust"],
  conan: ["cpp"],
  issues: ["workflow"],
  maturin: ["python", "rust"],
  mkdocstrings: ["docs"],
  nanobind: ["python", "cpp", "cmake", "conan"],
  nextest: ["rust"],
  rust: ["cpp"],
  rustfmt: ["rust"],
  "scikit-build-core": ["python", "cpp", "cmake"],
};

export const ALL_EXTENSIONS: readonly string[] = [
  "agents",
  "astro",
  "basedpyright",
  "changelog",
  "clang-format",
  "clang-tidy",
  "clippy",
  "cloudflare",
  "cmake",
  "conan",
  "coverage",
  "cpp",
  "docs",
  "issues",
  "launchers",
  "lfs",
  "maturin",
  "mkdocstrings",
  "mypy",
  "nanobind",
  "nextest",
  "pages",
  "pyrefly",
  "pytest",
  "python",
  "queue",
  "ruff",
  "rumdl",
  "rust",
  "rustfmt",
  "scikit-build-core",
  "ssh",
  "ty",
  "typos",
  "workflow",
];

export const REPOS: readonly ExampleRepo[] = [
  {
    id: "example-python",
    short: "python",
    description:
      "Pure-Python monorepo exercising all 4 Python type checkers, 100% coverage, docs, agents, launchers, and batched merge queue.",
    packages: [
      { name: "core", packageType: "python-library" },
      { name: "cli", packageType: "python-library", note: "+ CLI entry point" },
    ],
    listedExtensions: [
      "agents",
      "basedpyright",
      "changelog",
      "coverage",
      "issues",
      "launchers",
      "mkdocstrings",
      "mypy",
      "pages",
      "pyrefly",
      "pytest",
      "python",
      "queue",
      "ruff",
      "rumdl",
      "ssh",
      "ty",
      "typos",
    ],
    highlights: [
      "100% branch coverage",
      "typecomplete",
      "batched queue",
      "examples.pytest",
      "CODEOWNERS",
      "auto-balance",
    ],
    liveUrl: "https://livery-examples.github.io/example-python/",
    liveLabel: "GitHub docs",
    gitlabLiveUrl: "https://livery-examples.gitlab.io/example-python/",
    workshopToml: `[workspace]
name = "example-python"
description = "Pure-Python monorepo example exercising Python, docs, quality, workflow, issues, queue, agents, and launcher extensions."
namespace = "example"
authors = [{ name = "Willem Kokke", email = "mail@willem.net" }]
copyright-year = "2026"
extensions = [
    "agents",
    "basedpyright",
    "changelog",
    "coverage",
    "launchers",
    "mkdocstrings",
    "mypy",
    "pages",
    "pyrefly",
    "pytest",
    "python",
    "queue",
    "ruff",
    "rumdl",
    "ssh",
    "ty",
    "typos",
    "issues",
]

[forge]
kind = "github"

[owners]
users = ["willemkokke"]

[dependencies]
exclude-newer = "30d"
exclude-newer-allow = ["livery-*"]

[toolroom]
index = "https://tools.livery.sh/"

[phases.typecomplete.basedpyright]
enabled = true

[coverage]
floor = 100

[tests]
selection = "on"

[queue]
mode = "batched"

[[registries.python]]
store = "releases"

[ci]
runners = ["linux", "macos", "windows"]
auto-balance = true
required-context = "gate"
main-check = "if-unproved"

[[ci.tasks]]
trigger = "maintenance"
task = "workflow.canary"
args = ["--armed", "--release", "--keep-releases=5"]
access = "write"`,
  },
  {
    id: "example-native",
    short: "native",
    description:
      "Cross-platform C++ and Python monorepo covering Conan, CMake, clang-format/tidy, nanobind, scikit-build-core, LFS, and speculative queue.",
    packages: [
      { name: "mathlib", packageType: "cpp-package" },
      { name: "geomlib", packageType: "cmake-package" },
      { name: "cmakelib", packageType: "python-cmake-library" },
      { name: "pymath-nb", packageType: "nanobind-module" },
      { name: "pymath-skbuild", packageType: "scikit-build-module" },
    ],
    listedExtensions: [
      "changelog",
      "clang-format",
      "clang-tidy",
      "coverage",
      "docs",
      "lfs",
      "nanobind",
      "pytest",
      "queue",
      "ruff",
      "scikit-build-core",
      "workflow",
    ],
    highlights: [
      "3-OS wheel matrix",
      "Conan + Conan-free routes",
      "native CMake coverage union",
      "speculative queue",
      "Git LFS",
    ],
    liveUrl: null,
    liveLabel: null,
    workshopToml: `[workspace]
name = "example-native"
description = "Cross-platform C++/Python monorepo exercising cpp, cmake, conan, clang-format, clang-tidy, nanobind, scikit-build-core, lfs, and speculative queue."
namespace = "example"
authors = [{ name = "Willem Kokke", email = "mail@willem.net" }]
copyright-year = "2026"
extensions = [
    "changelog",
    "clang-format",
    "clang-tidy",
    "coverage",
    "docs",
    "lfs",
    "pytest",
    "nanobind",
    "queue",
    "ruff",
    "scikit-build-core",
    "workflow",
]

[forge]
kind = "github"

[owners]
users = ["willemkokke"]

[dependencies]
exclude-newer = "30d"
exclude-newer-allow = ["livery-*"]

[toolroom]
index = "https://tools.livery.sh/"

[queue]
mode = "speculative"

[[registries.python]]
store = "releases"

[ci]
runners = ["linux", "macos", "windows"]
required-context = "gate"
main-check = "if-unproved"

[[ci.tasks]]
trigger = "maintenance"
task = "workflow.canary"
args = ["--armed", "--release", "--keep-releases=5"]
access = "write"`,
  },
  {
    id: "example-rust",
    short: "rust",
    description:
      "Polyglot Rust, C++, and Python monorepo covering rust, rustfmt, clippy, nextest, maturin mixed-ABI wheels, bidirectional Conan FFI, and 100% v3 coverage.",
    packages: [
      { name: "cpp-codec", packageType: "cpp-package" },
      { name: "core-rs", packageType: "rust-library" },
      { name: "cli-rs", packageType: "rust-binary" },
      { name: "ffi-rs", packageType: "rust-c-library" },
      { name: "cpp-consumer", packageType: "cpp-package" },
      { name: "py-rs", packageType: "maturin-module" },
    ],
    listedExtensions: [
      "basedpyright",
      "changelog",
      "clang-format",
      "clang-tidy",
      "clippy",
      "cmake",
      "conan",
      "coverage",
      "maturin",
      "mkdocstrings",
      "mypy",
      "nextest",
      "pages",
      "pyrefly",
      "pytest",
      "queue",
      "ruff",
      "rumdl",
      "rustfmt",
      "ssh",
      "ty",
      "typos",
      "workflow",
    ],
    highlights: [
      "Rust <-> C++ Conan FFI",
      "maturin mixed-ABI wheels",
      "100% Python+Rust+C++ coverage",
      "Cargo + Conan + PyPI release",
      "themed rustdoc",
    ],
    liveUrl: null,
    liveLabel: null,
    workshopToml: `[workspace]
name = "example-rust"
description = "Polyglot Rust, C++, and Python monorepo exercising rust, rustfmt, clippy, nextest, maturin, conan, cmake, coverage, and docs."
namespace = "example"
authors = [{ name = "Willem Kokke", email = "mail@willem.net" }]
copyright-year = "2026"
extensions = [
    "basedpyright",
    "changelog",
    "clang-format",
    "clang-tidy",
    "cmake",
    "coverage",
    "conan",
    "mkdocstrings",
    "mypy",
    "pages",
    "pyrefly",
    "pytest",
    "queue",
    "ruff",
    "rumdl",
    "clippy",
    "maturin",
    "nextest",
    "rustfmt",
    "ssh",
    "ty",
    "typos",
    "workflow",
]

[forge]
kind = "github"

[owners]
users = ["willemkokke"]

[dependencies]
exclude-newer = "30d"
exclude-newer-allow = ["livery-*"]

[toolroom]
index = "https://tools.livery.sh/"

[coverage]
floor = 100

[queue]
mode = "speculative"

[[registries.python]]
store = "releases"

[[registries.cargo]]
store = "releases"

[[destinations.site]]
name = "docs"
path = "site"
provider = "ssh"

[ci]
runners = ["linux", "macos", "windows"]
required-context = "gate"
main-check = "if-unproved"

[[ci.tasks]]
trigger = "maintenance"
task = "workflow.canary"
args = ["--armed", "--release", "--keep-releases=5"]
access = "write"`,
  },
  {
    id: "example-web",
    short: "web",
    description:
      "Astro static site built on reproducible Node with HTML link checking, Cloudflare deployment to examples.livery.sh, and SSH parity on Gitea.",
    packages: [{ name: "site", packageType: "astro-site" }],
    listedExtensions: ["astro", "cloudflare", "queue", "rumdl", "ssh", "typos", "workflow"],
    highlights: [
      "deploys this site",
      "platform-neutral PR checks",
      "HTML link verification",
      "serial queue",
      "Cloudflare + SSH",
    ],
    liveUrl: "https://examples.livery.sh/",
    liveLabel: "This site",
    workshopToml: `[workspace]
name = "example-web"
description = "Astro static site example exercising astro, cloudflare, ssh, rumdl, typos, workflow, and queue extensions."
namespace = "example"
authors = [{ name = "Willem Kokke", email = "mail@willem.net" }]
copyright-year = "2026"
extensions = ["astro", "cloudflare", "queue", "rumdl", "ssh", "typos", "workflow"]

[forge]
kind = "github"

[owners]
users = ["willemkokke"]

[dependencies]
exclude-newer = "30d"
exclude-newer-allow = ["livery-*"]

[toolroom]
index = "https://tools.livery.sh/"

[queue]
mode = "serial"

[ci]
runners = ["linux"]
required-context = "gate"
main-check = "if-unproved"

[[destinations.bucket]]
name = "examples-site"
path = "packages/site/dist"
provider = "cloudflare-r2"
hosts = ["github-actions"]
immutable = ["_astro/*"]
last = ["index.html"]
delete-stale = false
options = { bucket = "examples-livery-sh" }

[[destinations.bucket]]
name = "examples-status"
path = "dist/status"
provider = "cloudflare-r2"
trigger = "scheduled"
build-task = "status.collect"
prefix = "status"
last = ["history.jsonl", "latest.json"]
cache-mutable = "public, max-age=60"
delete-stale = false
options = { bucket = "examples-livery-sh" }

[[destinations.site]]
name = "site"
path = "packages/site/dist"
provider = "ssh"

[[ci.tasks]]
trigger = "maintenance"
task = "workflow.canary"
args = ["--armed", "--release", "--keep-releases=5"]
access = "write"`,
  },
  {
    id: "example-extension",
    short: "extension",
    description:
      "Self-hosted custom workshop extension (acme.spdx.headers) with its own schema, proved --fix check step, and branded CLI app.",
    packages: [{ name: "spdx-headers", packageType: "workshop-extension", note: "+ branded CLI" }],
    listedExtensions: [
      "acme.spdx.headers",
      "basedpyright",
      "changelog",
      "mkdocstrings",
      "pages",
      "pytest",
      "python",
      "ruff",
      "ssh",
      "workflow",
    ],
    highlights: ["self-hosted extension", "custom [headers] schema", "proved --fix step", "fm headers.check"],
    liveUrl: "https://livery-examples.github.io/example-extension/",
    liveLabel: "GitHub docs",
    gitlabLiveUrl: "https://livery-examples.gitlab.io/example-extension/",
    workshopToml: `[workspace]
name = "example-extension"
description = "Self-hosted custom workshop extension (spdx-headers) and branded CLI example."
namespace = "acme"
authors = [{ name = "Willem Kokke", email = "mail@willem.net" }]
copyright-year = "2026"
extensions = [
    "acme.spdx.headers",
    "basedpyright",
    "changelog",
    "mkdocstrings",
    "pages",
    "pytest",
    "python",
    "ruff",
    "ssh",
    "workflow",
]

[forge]
kind = "github"

[owners]
users = ["willemkokke"]

[headers]
spdx = "MIT"

[dependencies]
exclude-newer = "30d"
exclude-newer-allow = ["livery-*"]

[toolroom]
index = "https://tools.livery.sh/"

[[registries.python]]
store = "releases"

[ci]
runners = ["linux", "macos", "windows"]
required-context = "gate"
main-check = "if-unproved"

[[ci.tasks]]
trigger = "maintenance"
task = "workflow.canary"
args = ["--armed", "--release", "--keep-releases=5"]
access = "write"`,
  },
];

export const PACKAGE_TYPES_LIST: readonly PackageTypeInfo[] = [
  {
    id: "python-library",
    desc: "Pure Python library (and optional CLI entry point)",
    doc: "https://docs.livery.sh/packages/extensions/python/",
  },
  {
    id: "cpp-package",
    desc: "C++ package built with CMake and packaged with Conan",
    doc: "https://docs.livery.sh/packages/extensions/conan/",
  },
  {
    id: "cmake-package",
    desc: "Conan-free C++ library built and tested with CMake + ctest",
    doc: "https://docs.livery.sh/packages/extensions/cmake/",
  },
  {
    id: "python-cmake-library",
    desc: "C++-first CMake library bundled into a header + Config.cmake wheel",
    doc: "https://docs.livery.sh/packages/extensions/scikit-build-core/",
  },
  {
    id: "nanobind-module",
    desc: "C++ Python bindings via nanobind + Conan + cibuildwheel",
    doc: "https://docs.livery.sh/packages/extensions/nanobind/",
  },
  {
    id: "scikit-build-module",
    desc: "Conan-free native Python wheel via scikit-build-core + CMake",
    doc: "https://docs.livery.sh/packages/extensions/scikit-build-core/",
  },
  {
    id: "rust-library",
    desc: "Pure Rust Cargo library crate (and optional Conan consumer)",
    doc: "https://docs.livery.sh/packages/extensions/rust/",
  },
  {
    id: "rust-binary",
    desc: "Rust CLI executable crate built and tested with Cargo + nextest",
    doc: "https://docs.livery.sh/packages/extensions/rust/",
  },
  {
    id: "rust-c-library",
    desc: "C-ABI Rust crate (cbindgen + staticlib/cdylib) packaged with Conan",
    doc: "https://docs.livery.sh/packages/extensions/rust/",
  },
  {
    id: "maturin-module",
    desc: "Rust Python bindings via PyO3 + maturin mixed-ABI wheels + stubtest",
    doc: "https://docs.livery.sh/packages/extensions/maturin/",
  },
  {
    id: "astro-site",
    desc: "Astro static site built and link-checked on reproducible Node",
    doc: "https://docs.livery.sh/packages/extensions/astro/",
  },
  {
    id: "workshop-extension",
    desc: "Custom workshop extension with schema, tasks, and optional branded CLI",
    doc: "https://docs.livery.sh/packages/workshop/",
  },
];

export const ORG_CONFIGS: Record<"github" | "gitlab" | "gitea" | "lodge", string> = {
  github: `# livery-examples/workshop-config/config.toml (GitHub)
[enforced.forge]
kind = "github"
owner = "livery-examples"

[enforced.ci]
host = "github-actions"

[enforced.ci.platform-runners]
linux = "ubuntu-latest"
macos = "macos-latest"
windows = "windows-latest"

[defaults.ci]
audit-every = "off"
maintenance-every = "1d"

[defaults.dependencies]
exclude-newer = "30d"
exclude-newer-allow = ["livery-*"]

[defaults.registries]
oidc = false

[[defaults.registries.python]]
store = "releases"`,
  gitlab: `# livery-examples/workshop-config/config.toml (GitLab)
[enforced.forge]
kind = "gitlab"
owner = "livery-examples"

[enforced.ci]
host = "gitlab-ci"
runners = ["linux"]
audit-every = "off"
maintenance-every = "1w"

[enforced.registries]
source = "forge"
oidc = false

[defaults.dependencies]
exclude-newer = "30d"
exclude-newer-allow = ["livery-*"]`,
  gitea: `# <owner>/workshop-config/config.toml (Self-hosted Gitea, hostname redacted)
[enforced.forge]
kind = "gitea"
owner = "livery-examples"
url = "https://gitea.example.internal"

[enforced.ci]
host = "gitea-actions"

[enforced.ci.platform-runners]
linux = "ubuntu-latest"
macos = "macos-latest"
windows = "windows-latest"

[defaults.ci]
audit-every = "off"
maintenance-every = "1d"

[enforced.registries]
source = "forge"
oidc = false

[defaults.dependencies]
exclude-newer = "30d"
exclude-newer-allow = ["livery-*"]`,
  lodge: `# Generated automatically by:
# fm lodge.create https://github.com/livery-examples/example-web \\
#   --name=try-web --into=/tmp/try-web --runners='host*2'
# Open the deployed site locally with: fm lodge.open try-web --preview

[enforced.forge]
kind = "gitea"
owner = "try-web"
url = "http://127.0.0.1:3410"

[enforced.ci]
host = "gitea-actions"

[enforced.ci.platform-runners]
linux = "host"
macos = "host"
windows = "host"

[enforced.deploy]
mode = "local"
local-root = "<lodge>/deploys"
local-url = "http://localhost:<preview_port>"

[enforced.registries]
source = "forge"
oidc = false`,
};
