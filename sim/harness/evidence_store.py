"""Write simulation evidence through the fleet artifact store (issue #370).

Provenance: ported from 2AMLogic/sg13g2-comparator,
``sim/harness/evidence_store.py`` at b46d54afe3d87d619f20a94b44ceece3a29ada1b
(its PR #319). Changes for this repo: the manifest ``uri`` scheme is the
logical ``artifact:<key>`` (the current ``klt artifact`` format, no bucket or
endpoint in the manifest), and the minimum ``klt`` is the commit named below.

Evidence bytes (per-corner logs, patched netlists, netlist snapshots) no
longer land in git. They go to the artifact store through
``klt artifact put`` (klayout-tools, ``docs/cli/artifact.md``), and git keeps:

* a manifest, ``manifests/artifacts/<bench>-<run-id>.manifest.json``, one
  entry per stored file (``sha256``, ``size``, ``kind=evidence``,
  ``producer``, ``uri`` plus the logical ``name`` the file would have had
  under ``sim/``);
* the run's Markdown summary under ``sim/<bench>/records/``.

**Fail closed.** Every failure here raises :class:`StoreError`: no broker
configured, no ``klt`` with the ``artifact`` verb, a broker that cannot be
reached or refuses, a put that fails part-way, a manifest that fails the CI
schema check or does not match the bytes it claims. Nothing is then installed
under ``manifests/`` or ``sim/``; the staged bytes stay in the git-ignored
scratch tree (``sim/build/``) so the run is not lost, and the caller reports
the failure. There is no fallback that commits the bytes instead.

Configuration comes from the environment only (``KLT_ARTIFACT_BROKER``,
optionally ``KLT_ARTIFACT_REPO``), read by ``klt`` itself. This module never
puts the broker URL in argv, a record or a message, and holds no credential:
the broker identifies callers by network identity.

The ``klt`` binary is the one the caller names (``klt=``), else
``SKY130_PLL_KLT``, else ``klt`` from ``PATH`` -- the selection every harness
``klt`` caller shares (:func:`klt_submit.klt_command`). The preflight and the
puts that follow it run that same binary, so a manifest's ``producer`` is the
``klt`` the flow declared.

Stdlib only. The schema a manifest must pass before it is installed is the
CI checker's (:func:`scripts.check_artifact_manifests.manifest_problems`), so
a manifest this writer installs can never be one CI rejects; the git-tree and
tracked-byte halves of that check stay in the offline checker.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from .klt_submit import klt_command

# scripts/check_artifact_manifests.py lives at the repo root (shared with CI),
# not under sim/, so it is reached the same way report.py imports
# scripts.git_status.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.check_artifact_manifests import manifest_problems  # noqa: E402

ENV_BROKER = "KLT_ARTIFACT_BROKER"
ENV_REPO = "KLT_ARTIFACT_REPO"
MANIFEST_DIR = Path("manifests") / "artifacts"
#: klayout-tools commit that carries the ``artifact:`` manifest URI scheme.
#: The writer needs a ``klt`` at or after it; the CI ``klt`` pin is a separate
#: build and is not moved by this (the checker is stdlib and never calls klt).
KLT_ARTIFACT_MIN_COMMIT = "7e3561f"
PROBE_TIMEOUT_S = 30
PUT_TIMEOUT_S = 900

_RID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_REMOTE_RE = re.compile(r"[:/]([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$")
_EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


class StoreError(RuntimeError):
    """Evidence could not be stored; nothing was committed (fail closed)."""


def manifest_path(repo_root: Path, bench: str, rid: str) -> Path:
    for part in (bench, rid):
        if not _RID_RE.match(part):
            raise ValueError(f"invalid bench or run id {part!r}")
    return repo_root / MANIFEST_DIR / f"{bench}-{rid}.manifest.json"


def sha256_file_with_size(path: Path) -> tuple[str, int]:
    """``(hex digest, byte count)``, streamed so a large artifact is not read
    whole into memory. The name states the second return value: the digest-only
    file hasher is `report.sha256_file`, and this module is stdlib-only by
    design, so it keeps its own implementation rather than importing that one
    (issue #441).
    """

    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


# --------------------------------------------------------------------------
# Preflight: refuse to start an evidence-writing run that could not be stored
# --------------------------------------------------------------------------


def _repo_name(repo_root: Path, env, run) -> str:
    repo = env.get(ENV_REPO)
    if not repo:
        try:
            p = run(["git", "-C", str(repo_root), "remote", "get-url", "origin"],
                    capture_output=True, text=True, timeout=30, check=False)
            remote = p.stdout.strip() if p.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            remote = ""
        m = _REMOTE_RE.search(remote)
        if m is None:
            raise StoreError(f"cannot tell which repo to store under: set ${ENV_REPO}")
        repo = f"{m.group(1)}/{m.group(2)}"
    return repo


def probe_broker(base: str, repo: str, timeout: float = PROBE_TIMEOUT_S) -> None:
    """One ``stat`` of the empty digest: proves the broker is reachable and
    admits this caller for ``repo`` before any simulation time is spent. A
    ``200`` (present or not) or ``404`` passes; anything else raises."""
    parts = urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.hostname \
            or parts.username is not None or parts.password is not None \
            or parts.query or parts.fragment:
        raise StoreError(f"${ENV_BROKER} is not a plain http(s) base URL")
    cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = cls(parts.netloc, timeout=timeout)
    body = {"kind": "evidence", "repo": repo, "sha256": _EMPTY_SHA256}
    try:
        conn.request("POST", parts.path.rstrip("/") + "/v1/stat",
                     body=json.dumps(body).encode(),
                     headers={"Content-Type": "application/json",
                              "Accept": "application/json"})
        resp = conn.getresponse()
        status, raw = resp.status, resp.read(64 << 10)
    except (OSError, http.client.HTTPException) as exc:
        raise StoreError(f"artifact broker unreachable ({type(exc).__name__})") from None
    finally:
        conn.close()
    if status in (200, 404):
        return
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = {}
    err = payload.get("error") if isinstance(payload, dict) else None
    raise StoreError(f"artifact broker refused this caller (HTTP {status}"
                     f"{': ' + err if isinstance(err, str) else ''})")


def preflight(repo_root: Path, *, klt: str | None = None, env=None,
              which=shutil.which, run=subprocess.run, probe=probe_broker) -> None:
    """Raise :class:`StoreError` unless an evidence run could be stored.
    ``klt`` names the binary (None: ``SKY130_PLL_KLT``, then ``klt`` from
    ``PATH``); the puts that follow must run the same one."""
    env = os.environ if env is None else env
    base = env.get(ENV_BROKER)
    if not base:
        raise StoreError(f"no artifact broker configured (${ENV_BROKER} is unset)")
    klt = klt_command(klt, environ=env)
    exe = which(klt)
    if exe is None:
        raise StoreError(f"`{klt}` is not on PATH")
    try:
        p = run([exe, "artifact", "put", "--help"], capture_output=True, text=True,
                timeout=60, check=False)
        ok = p.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    if not ok:
        raise StoreError(f"`{klt}` has no `artifact put` verb; install klayout-tools "
                         f"at or after {KLT_ARTIFACT_MIN_COMMIT}")
    probe(base, _repo_name(repo_root, env, run))


# --------------------------------------------------------------------------
# Put
# --------------------------------------------------------------------------


def _klt_error(stderr: str) -> str:
    """``code: message`` from klt's JSON error envelope (never a URL: klt
    keeps presigned URLs out of every message), else the last stderr line."""
    try:
        err = json.loads(stderr)["error"]
        return f"{err.get('code', 'error')}: {err.get('message', '')}".strip()
    except (ValueError, KeyError, TypeError):
        lines = [ln for ln in stderr.strip().splitlines() if ln.strip()]
        return lines[-1][:300] if lines else "no diagnostic"

def put_files(files: list[tuple[Path, str]], repo_root: Path, *,
              klt: str | None = None, run=subprocess.run) -> tuple[dict, list[str]]:
    """Store every ``(path, name)`` and return ``(manifest, empty_names)``.

    One ``klt artifact put --name NAME`` per file, merged into a manifest in a
    private temporary directory (never in the repo). Zero-byte files cannot be
    stored (the store's minimum object is one byte); their names are returned
    so the summary can list them -- their content is fully known. After the
    puts, the manifest must pass the CI checker's schema
    (:func:`scripts.check_artifact_manifests.manifest_problems`) and every
    fresh upload is cross-checked against a local re-hash of its file. Any
    failure raises :class:`StoreError`; the manifest is then discarded.
    ``klt`` is the binary (None: ``SKY130_PLL_KLT``, then ``klt`` from ``PATH``).
    """
    klt = klt_command(klt)
    names = [n for _, n in files]
    if len(set(names)) != len(names):
        raise StoreError("two staged files map to the same evidence name")
    expected: dict[str, tuple[str, int]] = {}
    empty: list[str] = []
    with tempfile.TemporaryDirectory(prefix="evidence-manifest-") as tmp:
        tmp_manifest = os.path.join(tmp, "manifest.json")
        for path, name in files:
            sha, size = sha256_file_with_size(path)
            if size == 0:
                empty.append(name)
                continue
            expected[name] = (sha, size)
            cmd = [klt, "artifact", "put", str(path), "--name", name,
                   "--manifest", tmp_manifest, "--format", "json"]
            try:
                p = run(cmd, cwd=str(repo_root), capture_output=True, text=True,
                        timeout=PUT_TIMEOUT_S, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise StoreError(f"klt artifact put {name}: {type(exc).__name__}") from None
            if p.returncode != 0:
                raise StoreError(f"klt artifact put {name} failed "
                                 f"(exit {p.returncode}): {_klt_error(p.stderr)}")
        if not expected:
            raise StoreError("nothing to store: every staged file is empty")
        try:
            with open(tmp_manifest, encoding="utf-8") as fh:
                manifest = json.load(fh)
        except (OSError, ValueError) as exc:
            raise StoreError(f"klt wrote no readable manifest: {exc}") from None
    problems = manifest_problems(manifest)
    if problems:
        raise StoreError("klt manifest invalid: " + "; ".join(problems))
    by_name = {e["name"]: e for e in manifest["entries"]}
    if set(by_name) != set(expected):
        raise StoreError("klt manifest entries do not match the staged files")
    for name, (sha, size) in expected.items():
        entry = by_name[name]
        if "uri" not in entry:
            raise StoreError(f"klt manifest entry for {name} has no store uri "
                             "(only a resumed file may be supplied_by)")
        if (entry["sha256"], entry["size"]) != (sha, size):
            raise StoreError(f"klt manifest entry for {name} does not match the file's "
                             "local sha256/size")
    manifest["entries"] = sorted(manifest["entries"], key=lambda e: e["name"])
    return manifest, sorted(empty)


def install_manifest(manifest: dict, path: Path) -> None:
    """Refuse a manifest the CI checker would reject (including one a resumed
    run extended with ``supplied_by`` entries), then create ``path``
    exclusively: an existing manifest is never replaced."""
    problems = manifest_problems(manifest)
    if problems:
        raise StoreError("manifest invalid: " + "; ".join(problems))
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2)
            fh.write("\n")
    except FileExistsError as exc:
        raise StoreError(f"{path.name} already exists; refusing to overwrite") from exc


# Boilerplate ngspice init file the harness drops into every run directory. It
# is not evidence, and its bytes equal 72 older committed copies, which the
# manifest checker refuses to see again as stored bytes (DR-014).
BOILERPLATE_NAMES = frozenset({".spiceinit"})

#: Boilerplate dropped only when BOTH basename and sha256 match (DR-015). The
#: layout flow's templated ``lvs.request.json`` is evidence when its bytes vary
#: (other top cell or deck), so only the exact pinned bytes are omitted.
PINNED_BOILERPLATE = frozenset({
    ("lvs.request.json",
     "2a9e80c7cc57a8ffe78770839ebd37f9ca630947758b8ff8d04eb8143d54f7ad"),
})


def _is_pinned_boilerplate(path: Path) -> bool:
    if not any(path.name == n for n, _ in PINNED_BOILERPLATE):
        return False
    return (path.name, sha256_file_with_size(path)[0]) in PINNED_BOILERPLATE


def stage_files(stage_dir: Path, name_prefix: str, *, exclude=(),
                skip=lambda path: False) -> list[tuple[Path, str]]:
    """Every regular file under ``stage_dir`` as ``(path, name_prefix/rel)``,
    sorted; symlinks are refused (their bytes are not what is stored).
    ``skip(path)`` drops a file that is not evidence (a waveform dump, the
    resume checkpoint). Files named in ``BOILERPLATE_NAMES`` are always
    dropped (DR-014); files whose (basename, sha256) is in
    ``PINNED_BOILERPLATE`` are dropped too (DR-015)."""
    out = []
    excluded = {Path(p).resolve() for p in exclude}
    for path in sorted(stage_dir.rglob("*")):
        if path.is_symlink():
            raise StoreError(f"staged evidence contains a symlink: {path.name}")
        if not path.is_file() or path.resolve() in excluded \
                or path.name in BOILERPLATE_NAMES or _is_pinned_boilerplate(path) \
                or skip(path):
            continue
        rel = path.relative_to(stage_dir).as_posix()
        out.append((path, f"{name_prefix}/{rel}"))
    return out


def lineage_index(repo_root: Path, lineage) -> dict[tuple[str, int], str]:
    """``{(sha256, size): repo-relative path}`` of every committed regular file
    under the ``lineage`` directories (the record(s) a resumed run declares it
    resumed from, DR-016). A missing directory contributes nothing."""
    root = Path(repo_root).resolve()
    out: dict[tuple[str, int], str] = {}
    for d in lineage:
        d = Path(d)
        d = d if d.is_absolute() else root / d
        if not d.is_dir():
            continue
        for path in sorted(d.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            sha, size = sha256_file_with_size(path)
            if size:
                out.setdefault((sha, size), path.resolve().relative_to(root).as_posix())
    return out


def split_resumed(files: list[tuple[Path, str]], index: dict) -> tuple[list, list]:
    """Partition staged ``(path, name)`` into ``(to_store, supplied)``. A file
    whose (sha256, size) is in ``index`` is already committed under the declared
    lineage and is not stored again: ``supplied`` lists ``(name, sha, size,
    committed_path)`` for it (DR-016). Only a resume passes a non-empty index."""
    kept, supplied = [], []
    for path, name in files:
        sha, size = sha256_file_with_size(path)
        hit = index.get((sha, size)) if size else None
        if hit:
            supplied.append((name, sha, size, hit))
        else:
            kept.append((path, name))
    return kept, supplied


def add_supplied(manifest: dict, supplied: list) -> dict:
    """Add ``supplied_by`` entries for ``supplied`` (from :func:`split_resumed`)
    to a manifest returned by :func:`put_files`; entries stay sorted by name."""
    if not supplied:
        return manifest
    entries = manifest["entries"]
    if not entries:
        raise StoreError("cannot derive a producer: no stored entry in the manifest")
    producer = entries[0]["producer"]
    for name, sha, size, hit in supplied:
        entries.append({"sha256": sha, "size": size, "kind": "evidence",
                        "producer": dict(producer), "name": name, "supplied_by": hit})
    manifest["entries"] = sorted(entries, key=lambda e: e["name"])
    return manifest


def summary_section(manifest_rel: str, manifest: dict, empty: list[str]) -> str:
    """Markdown appended to a run's committed summary: where its bytes are."""
    total = sum(e["size"] for e in manifest["entries"])
    lines = [
        "",
        "## Stored evidence",
        "",
        f"The raw bytes of this run are in the fleet artifact store, not in git "
        f"(DR-012). Manifest: `{manifest_rel}` "
        f"({len(manifest['entries'])} objects, {total} B). Paths cited above "
        "are the manifest `name`s. Pinned harness boilerplate (`.spiceinit`, "
        "the exact `lvs.request.json` bytes in `PINNED_BOILERPLATE`) is omitted "
        "by rule (DR-014, DR-015). Check them against the store, or fetch one "
        "hash-verified, with:",
        "",
        "```",
        f"klt artifact verify {manifest_rel}",
        f"klt artifact get {manifest_rel}#<name> -o <out>",
        "```",
        "",
        "| name | size (B) | sha256 |",
        "|---|---:|---|",
    ]
    for e in manifest["entries"]:
        lines.append(f"| `{e['name']}` | {e['size']} | `{e['sha256']}` |")
    for name in empty:
        lines.append(f"| `{name}` | 0 | `{_EMPTY_SHA256}` (empty, not stored) |")
    return "\n".join(lines) + "\n"


def store_files(files: list[tuple[Path, str]], *, repo_root: Path, bench: str,
                rid: str, summary_text: str, summary_path: Path,
                put=None, klt: str | None = None) -> Path:
    """Store ``files``; commit only their manifest and the run's summary.

    Order matters for fail-closed: (1) refuse if the manifest or summary
    already exists; (2) put every file; (3) install the manifest exclusively,
    after the CI schema check in :func:`install_manifest`; (4) write the
    summary exclusively, with a "Stored evidence" section that
    lists every object. A failure in (1)-(3) leaves nothing in the repo.
    Returns the manifest path. ``klt`` names the binary for the real
    :func:`put_files` (None: ``SKY130_PLL_KLT``, then ``PATH``), the one
    :func:`preflight` checked; an injected ``put`` brings its own.
    """
    mpath = manifest_path(repo_root, bench, rid)
    for p in (mpath, summary_path):
        if os.path.lexists(p):
            raise StoreError(f"{p.relative_to(repo_root)} already exists; refusing "
                             "to overwrite evidence")
    if not files:
        raise StoreError("nothing staged to store")
    if put is not None:
        manifest, empty = put(files, repo_root)
    else:
        manifest, empty = put_files(files, repo_root, klt=klt)
    mrel = mpath.relative_to(repo_root).as_posix()
    install_manifest(manifest, mpath)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(summary_path, "x", encoding="utf-8") as fh:
            fh.write(summary_text.rstrip("\n") + "\n" + summary_section(mrel, manifest, empty))
    except FileExistsError as exc:
        raise StoreError(f"{summary_path.name} appeared concurrently") from exc
    return mpath
