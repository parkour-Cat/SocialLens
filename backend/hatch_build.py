"""Bundle the agent skills and, for releases, the matching extension."""

import json
import os
import runpy
import zipfile
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class SkillFiles(BuildHookInterface):
    def initialize(self, version, build_data):
        root = Path(self.root)
        if (root / "sociallens" / "_skills").is_dir():
            return  # Already bundled when building a wheel from the source distribution.
        if archive := os.environ.get("SOCIALLENS_EXTENSION_ZIP"):
            expected = self.metadata.version
            with zipfile.ZipFile(archive) as z:
                manifest = json.loads(z.read("manifest.json"))
                if manifest["version"] != expected:
                    raise ValueError(f"Extension version {manifest['version']} does not match backend {expected}")
                for entry in ("background.js", "content.js", "page.js", "popup.js", "popup.html", "popup.css", "work.html"):
                    z.getinfo(entry)
            build_data["force_include"][archive] = f"sociallens/ui/sociallens-extension-v{expected}.zip"
        skills = root.parent / "skills"
        if not skills.is_dir():
            return  # Standalone backend (e.g. Docker's backend-only build context).
        # The isolated build environment only has Hatch and the standard library.
        bundle_files = runpy.run_path(str(root / "sociallens" / "skill_catalog.py"))["bundle_files"]
        for dest, path in bundle_files(skills).items():
            build_data["force_include"][str(path)] = f"sociallens/_skills/{dest}"
