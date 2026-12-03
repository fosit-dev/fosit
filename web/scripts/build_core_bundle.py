"""Pack core/fosit into public/fosit-core.zip for the browser, reproducibly.

Fixed timestamps and sorted entries mean the same source always gives the same
bytes, so the SHA-256 written to public/fosit-core.json (and into every locked
plan as tool.core_sha256) identifies exactly which statistical code ran.
"""

import hashlib
import json
import os
import shutil
import subprocess
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.normpath(os.path.join(HERE, "..", "..", "core"))
OUT = os.path.normpath(os.path.join(HERE, "..", "public"))
FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def files():
    for root, dirs, names in os.walk(os.path.join(CORE, "fosit")):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            if name.endswith((".py", ".csv", ".json", ".md", ".html")):
                path = os.path.join(root, name)
                yield path, os.path.relpath(path, CORE).replace(os.sep, "/")


def git_commit():
    """The repository commit this bundle was built from, so a deployed site can say which version it runs.
    'dirty' is true when the core or the web app had uncommitted changes at build time. None outside a git checkout."""
    root = os.path.normpath(os.path.join(HERE, "..", ".."))
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "core", "web/src"], cwd=root, capture_output=True,
                               text=True, check=True).stdout.strip() != ""
        return {"commit": sha, "dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "dirty": None}


def write_bundle(zip_path):
    """Write the bundle and return its SHA-256 and the files in it. The skill computes the same fingerprint from an
    installed engine (skill/fosit/scripts/fosit_cli.py, core_sha256); tests/test_fingerprint.py holds the two together."""
    listed = []
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path, arc in sorted(files(), key=lambda pa: pa[1]):
            info = zipfile.ZipInfo(arc, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 3      # Python writes 0 here on Windows; the zip's bytes are the fingerprint, so fix it
            with open(path, "rb") as f:
                z.writestr(info, f.read())
            listed.append(arc)
    with open(zip_path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest(), listed


def main():
    os.makedirs(OUT, exist_ok=True)
    digest, listed = write_bundle(os.path.join(OUT, "fosit-core.zip"))
    namespace = {}
    with open(os.path.join(CORE, "fosit", "__init__.py")) as f:
        exec(f.read(), namespace)
    with open(os.path.join(CORE, "fosit", "geo_data", "SOURCES.json")) as f:
        geo = json.load(f)["outputs"]
    manifest = {"version": namespace["__version__"], "sha256": digest, "files": listed,
                "geo_mapping_sha256": geo["zcta_to_geo.csv"]["sha256"], **git_commit()}
    with open(os.path.join(OUT, "fosit-core.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"fosit-core.zip {digest} ({len(listed)} files), commit {manifest['commit'] or 'unknown'}{' + uncommitted changes' if manifest['dirty'] else ''}")

    # The Read module's "Try it with the example" buttons load these from the app's own origin.
    for example in ("two_vendor", "national_holdout", "vendor_split", "crossover_small"):
        src = os.path.normpath(os.path.join(HERE, "..", "..", "examples", example))
        dst = os.path.join(OUT, "examples", example)
        os.makedirs(dst, exist_ok=True)
        for name in ("plan.fosit-plan.json", "kpi_history.csv", "spend_delivery.csv"):
            shutil.copyfile(os.path.join(src, name), os.path.join(dst, name))
        print(f"copied examples/{example} into public/examples")


if __name__ == "__main__":
    main()
