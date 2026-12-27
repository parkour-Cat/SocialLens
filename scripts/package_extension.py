"""Build the single-download preview and a separate, optional Web Store draft.

Use the already built wheel and its companion extension, e.g.
uv run --project backend --frozen python scripts/package_extension.py --dist backend/dist
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import zipfile
import zlib
from pathlib import Path

from sociallens import __version__, skill_catalog, updates

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "INSTALL_AGENT.md"
WELCOME = """SocialLens {version}

1. 保留解压后的整个文件夹。打开 Chrome 的 chrome://extensions 或 Edge 的 edge://extensions。
2. 打开开发者模式，点击“加载已解压的扩展程序”，选此处的 extension 文件夹。
3. 点击 SocialLens 图标，点“复制安装提示词”，粘贴到能在这台电脑执行命令的 Agent。
4. 保持浏览器打开。如果 Agent 找不到文件，告诉它当前文件夹位置。首次安装需要联网下载依赖。
5. 连接后选一个任务，切换到“虚构演示”，复制提示词给 Agent 试用。需要分析自己的资料时选“我的任务”。
6. 若 Agent 工具尚未刷新，重新连接或新开会话。也可在插件里打开工作台。

请使用可信来源的试用包。不要把密码、Cookie 或令牌发给 Agent。无需手动双击其他文件。

Keep this folder. In chrome://extensions or edge://extensions turn on Developer mode, choose
Load unpacked and select the extension folder. Click SocialLens and copy the setup prompt into
a local Agent with command access. Keep your browser open. If asked, provide this folder's path.
First install needs internet access for dependencies. Reconnect the Agent if its tools need a refresh.
Pick a task and choose Demo to try synthetic data. Choose My task to work with your own material.
Use a trusted download. Never send passwords, cookies or tokens to your Agent.
"""


def _sums(files: dict[str, bytes]) -> bytes:
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode()


def _archive(target: Path, files: dict[str, bytes]):
    with zipfile.ZipFile(target, "w") as z:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)


def _icon(size: int) -> bytes:
    """Draw the popup's lens mark as RGBA. Leave 16px transparent padding at 128px."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    def pixel(i, j):
        cover = ring = 0
        width = size * .75 if size == 128 else size
        for sy in range(4):
            for sx in range(4):
                x = abs((i + (sx + .5) / 4 - size / 2) / width)
                y = abs((j + (sy + .5) / 4 - size / 2) / width)
                if max(x - .24, 0) ** 2 + max(y - .24, 0) ** 2 <= .26 ** 2:
                    cover += 1
                    ring += .145 ** 2 <= x*x + y*y <= .24 ** 2
        color = [int(v + (255 - v) * ring / max(cover, 1)) for v in (14, 124, 134)]
        return bytes([*color, round(255 * cover / 16)])

    rows = b"".join(b"\0" + b"".join(pixel(x, y) for x in range(size)) for y in range(size))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def _store(directory: Path, extension: dict[str, bytes]):
    manifest = json.loads(extension["manifest.json"])
    if (set(manifest["permissions"]) != {"storage", "tabs", "cookies", "alarms", "scripting"}
            or manifest.get("externally_connectable") or manifest.get("optional_permissions")
            or any(url in ("<all_urls>", "*://*/*", "https://*/*") for url in manifest["host_permissions"])):
        raise ValueError("Review the permission changes before preparing a store draft")
    manifest.pop("key", None)  # The store assigns its own ID. Verify it before publication.
    icons = {str(n): f"icons/{n}.png" for n in (16, 32, 48, 128)}
    manifest["icons"] = icons
    manifest["action"]["default_icon"] = icons
    manifest["description"] = "Connect your local AI tools to supported social sites in your browser. Check sign-in, analyze comments and review saved work."
    files = {**extension, **{name: _icon(int(size)) for size, name in icons.items()}}
    files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
    directory.mkdir(parents=True, exist_ok=True)
    _archive(directory / f"sociallens-store-draft-v{__version__}.zip", files)
    (directory / "icon-128.png").write_bytes(files[icons["128"]])


def prepare(dist: Path, extension: Path, store: Path | None):
    version = __version__
    wheel = dist / f"sociallens-{version}-py3-none-any.whl"
    if extension.name != f"sociallens-extension-v{version}.zip":
        raise ValueError("Select the matching extension archive")
    raw = extension.read_bytes()
    wheel_body = wheel.read_bytes()
    meta = {"name": extension.name, "size": len(raw), "digest": "sha256:" + hashlib.sha256(raw).hexdigest()}
    files = updates._extension(wheel_body, meta, version)
    with zipfile.ZipFile(wheel) as archive:
        for name in ("agent.py", "agent_service.py", "agent_clients.py", "skill_catalog.py"):
            archive.getinfo("sociallens/" + name)
        prefix = "sociallens/_skills/"
        resources = skill_catalog.bundle_files(ROOT / "skills")
        bundled = [p[len(prefix):] for p in archive.namelist() if p.startswith(prefix) and not p.endswith("/")]
        if sorted(bundled) != sorted(resources):
            raise ValueError("Wheel skill resources do not match the catalog")
        for name, path in resources.items():
            if archive.read(prefix + name) != path.read_bytes():
                raise ValueError(f"Wheel skill resource differs from source: {name}")
    guide = GUIDE.read_bytes()
    if wheel.name.encode() not in guide:
        raise ValueError("Update INSTALL_AGENT.md for this release")
    checks = f"SHA256SUMS-{version}.txt"
    starter = dist / f"sociallens-local-v{version}.zip"
    local = {wheel.name: wheel_body, GUIDE.name: guide,
             "START-HERE.txt": WELCOME.format(version=version).encode("utf-8-sig"),
             **{"extension/" + name: data for name, data in files.items()}}
    _archive(starter, {**local, checks: _sums(local)})
    (dist / GUIDE.name).write_bytes(guide)
    published = {wheel.name: wheel_body, GUIDE.name: guide, starter.name: starter.read_bytes(), extension.name: raw}
    source = dist / f"sociallens-{version}.tar.gz"
    if source.is_file():
        published[source.name] = source.read_bytes()
    (dist / checks).write_bytes(_sums(published))
    if store:
        _store(store, files)
    print(f"Prepared {starter.name} and {checks}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, default=ROOT / "backend/dist")
    parser.add_argument("--extension", type=Path, help="Companion extension zip (defaults to the same directory)")
    parser.add_argument("--store-dir", type=Path, help="Separate directory for an unpublished Web Store draft")
    args = parser.parse_args()
    prepare(args.dist, args.extension or args.dist / f"sociallens-extension-v{__version__}.zip", args.store_dir)
