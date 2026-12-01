#!/usr/bin/env python3
"""Check the archive and mirrors of SONiC registry modules against their upstream origins."""

import argparse
from fnmatch import fnmatchcase
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit


POLICY = Path(__file__).with_name("source_origins.json")


def check_archive(module: str, source: dict, origins: dict) -> None:
    """Accept SONiC repositories and the named module's upstream locations."""
    if not isinstance(source, dict) or source.get("type", "archive") != "archive":
        raise ValueError(f"{module}: expected an archive source manifest")
    mirrors = source.get("mirror_urls", [])
    if not isinstance(mirrors, list):
        raise ValueError(f"{module}: mirror_urls must be a list")

    for field, url in [("url", source.get("url")), *(("mirror_urls", u) for u in mirrors)]:
        if not isinstance(url, str) or not url.isascii() or any(c.isspace() or ord(c) < 32 for c in url):
            raise ValueError(f"{module}: invalid {field} URL")
        parsed = urlsplit(url)
        path = unquote(parsed.path)
        parts = path.split("/")[1:]
        if (parsed.scheme != "https" or not parsed.hostname or parsed.netloc.lower() != parsed.hostname
                or parsed.query or parsed.fragment or parsed.path.count("/") != path.count("/")
                or any(p in ("", ".", "..") for p in parts) or any(c in path for c in "\\%?#")
                or any(ord(c) < 32 or ord(c) == 127 for c in path)):
            raise ValueError(f"{module}: invalid {field} HTTPS origin or path")

        host = parsed.hostname
        if host in ("github.com", "codeload.github.com", "raw.githubusercontent.com", "api.github.com"):
            # Same project, different GitHub endpoints for release assets and archives.
            if host == "api.github.com":
                if parts[:1] != ["repos"]:
                    raise ValueError(f"{module}: {field} must identify a GitHub repository")
                parts = parts[1:]
            resource = parts[2:]
            if host == "github.com":
                archive = (len(resource) >= 2 and resource[0] == "archive"
                           or len(resource) >= 4 and resource[:2] == ["releases", "download"])
            elif host == "codeload.github.com":
                archive = len(resource) >= 2 and resource[0] in ("tar.gz", "zip", "legacy.tar.gz", "legacy.zip")
            elif host == "api.github.com":
                archive = len(resource) == 2 and resource[0] in ("tarball", "zipball")
            else:  # raw.githubusercontent.com/<owner>/<repository>/<ref>/<file>
                archive = len(resource) >= 2
            if not archive:
                raise ValueError(f"{module}: {field} must identify a GitHub archive or project file")
            owner, repo = (part.lower() for part in parts[:2])
            origin = f"github.com/{owner}/{repo}"
            if owner == "sonic-net" or origin in origins.get(module, []):
                continue
        else:
            origin = host + path
            if any(fnmatchcase(origin, pattern) for pattern in origins.get(module, [])):
                continue
        raise ValueError(f"{module}: unapproved {field} source origin {origin}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--module", help="module name for an individual source.json")
    mode.add_argument("--batch", metavar="FILE", help="JSON array of objects with module and source fields")
    parser.add_argument("source_json", nargs="?", help="source.json file for --module")
    args = parser.parse_args()
    if bool(args.module) != bool(args.source_json):
        parser.error("supply a source.json path with --module, or use --batch by itself")

    def read(path):
        return json.load(sys.stdin) if path == "-" else json.loads(Path(path).read_bytes())

    try:
        inputs = read(args.batch) if args.batch else [{"module": args.module, "source": read(args.source_json)}]
        if not isinstance(inputs, list):
            raise ValueError("expected a list of source manifests")
        origins = read(POLICY)
        for entry in inputs:
            check_archive(entry["module"], entry["source"], origins)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Checked {len(inputs)} module source manifests.")


if __name__ == "__main__":
    main()
