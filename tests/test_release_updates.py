import base64
import copy
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import call, patch


SPEC = importlib.util.spec_from_file_location("release_updates", Path(__file__).resolve().parents[1] / "scripts/release_updates.py")
updates = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(updates)


def release(version, *, draft=False):
    return {"tag_name": "v" + version, "draft": draft, "published_at": None if draft else "2026-01-01T00:00:00Z", "prerelease": "-" in version}


class EmptyDistributionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source, = json.loads((updates.ROOT / "release-sources.json").read_text())
        self.templates = updates.ROOT / "scripts/templates"
        (self.root / "release-sources.json").write_text(json.dumps([self.source]))
        root = patch.object(updates, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)

    def test_no_published_releases_report_no_changes(self):
        directory = self.root / ".candidate"
        github_output = self.root / "github-output"
        for pages in ([], [[]], [[release("0.1.0", draft=True)]]):
            with self.subTest(pages=pages):
                github_output.write_text("")
                directory.mkdir(exist_ok=True)
                (directory / "updates.json").write_text('[{"name": "stale-candidate"}]')
                output = io.StringIO()
                with patch.object(updates.subprocess, "check_output", return_value=json.dumps(pages)) as request, \
                     patch.object(updates.subprocess, "run") as download, \
                     patch.object(updates, "api") as api, \
                     patch.dict(os.environ, {"GITHUB_OUTPUT": str(github_output)}), redirect_stdout(output):
                    updates.prepare(directory)
                request.assert_called_once_with(
                    ["gh", "api", "--paginate", "--slurp", "repos/computer-mcp/computer-mcp/releases?per_page=100"],
                    text=True, timeout=120,
                )
                download.assert_not_called()
                api.assert_not_called()
                self.assertEqual(json.loads((directory / "updates.json").read_text()), [])
                self.assertEqual(github_output.read_text(), "changed=false\n")
                self.assertIn("No eligible published release for computer-mcp/computer-mcp", output.getvalue())
                self.assertIn("Validated 0 distribution updates", output.getvalue())

    def test_discovery_failure_is_not_reported_as_no_changes(self):
        directory = self.root / ".candidate"
        github_output = self.root / "github-output"
        with patch.object(updates.subprocess, "check_output", side_effect=subprocess.CalledProcessError(1, "gh")), \
             patch.dict(os.environ, {"GITHUB_OUTPUT": str(github_output)}), \
             self.assertRaises(subprocess.CalledProcessError):
            updates.prepare(directory)
        self.assertFalse(directory.exists())
        self.assertFalse(github_output.exists())

    def test_empty_candidate_does_not_invoke_homebrew_or_create_packages(self):
        directory = self.root / ".candidate"
        directory.mkdir()
        (directory / "updates.json").write_text("[]\n")
        with patch.object(updates.subprocess, "check_output") as query, patch.object(updates.subprocess, "run") as command:
            updates.stage(directory)
        query.assert_not_called()
        command.assert_not_called()
        for name in ("Formula", "Casks", "Metadata"):
            self.assertFalse((self.root / name).exists())

    def test_no_distribution_metadata_requires_no_identity_requests(self):
        with patch.object(updates, "api") as request, redirect_stdout(io.StringIO()):
            updates.check()
        request.assert_not_called()

    def test_empty_tap_layout_is_valid(self):
        updates.validate_layout()

    def test_layout_requires_a_reviewed_cask_and_matching_metadata(self):
        cask = self.root / "Casks/computer-mcp.rb"
        cask.parent.mkdir()
        cask.touch()
        with self.assertRaisesRegex(ValueError, "matching metadata"):
            updates.validate_layout()

        metadata = self.root / "Metadata/computer-mcp.json"
        metadata.parent.mkdir()
        metadata.touch()
        updates.validate_layout()

        cask.unlink()
        with self.assertRaisesRegex(ValueError, "matching metadata"):
            updates.validate_layout()

    def test_layout_rejects_unreviewed_packages(self):
        for relative in ("Casks/other.rb", "Formula/other.rb"):
            package = self.root / relative
            package.parent.mkdir(exist_ok=True)
            package.touch()
            with self.subTest(path=relative), self.assertRaisesRegex(ValueError, "Unreviewed"):
                updates.validate_layout()
            package.unlink()

    def test_first_release_creates_cask_and_metadata(self):
        templates = self.root / "scripts/templates"
        templates.mkdir(parents=True)
        template = "computer-mcp.rb.in"
        (templates / template).write_text((self.templates / template).read_text())
        directory, candidate, record = self.write_candidate("1.0.0")

        with patch.object(updates.subprocess, "check_output", return_value=self.source["minimum_macos"]), \
             patch.object(updates.subprocess, "run") as command:
            updates.stage(directory)

        command.assert_not_called()
        package = (self.root / "Casks/computer-mcp.rb").read_text()
        self.assertNotIn("@", package)
        self.assertIn('version "1.0.0"', package)
        self.assertIn(f'sha256 "{record["sha256"]}"', package)
        self.assertEqual(json.loads((self.root / "Metadata/computer-mcp.json").read_text()), candidate)
        updates.validate_layout()

    def test_existing_cask_bump_uses_the_version_expected_by_homebrew(self):
        version = "1.1.0"
        directory, candidate, record = self.write_candidate(version)
        package_file = self.root / "Casks/computer-mcp.rb"
        package_file.parent.mkdir()
        package_file.touch()

        with patch.object(updates.subprocess, "check_output", return_value=self.source["minimum_macos"]), \
             patch.object(updates.subprocess, "run") as command:
            updates.stage(directory)

        package = "computer-mcp/tap/computer-mcp"
        self.assertEqual(command.call_args_list, [
            call(["brew", "trust", "--cask", package], check=True, timeout=30),
            call([
                "brew", "bump-cask-pr", "--write-only", "--no-audit", f"--version={version}",
                f"--url={record['url']}", f"--sha256={record['sha256']}", package,
            ], check=True, timeout=600),
        ])
        self.assertEqual(json.loads((self.root / "Metadata/computer-mcp.json").read_text()), candidate)

    def write_candidate(self, version):
        directory = self.root / ".candidate"
        directory.mkdir()
        asset = f"Computer-MCP-{version}-universal.dmg"
        record = {"url": f"https://github.com/computer-mcp/computer-mcp/releases/download/v{version}/{asset}",
                  "sha256": "a" * 64}
        candidate = {**self.source, "version": version, "assets": {asset: record}}
        (directory / "updates.json").write_text(json.dumps([candidate]))
        return directory, candidate, record


class ReleaseSelectionTests(unittest.TestCase):
    def test_draft_cannot_replace_published_version(self):
        self.assertEqual(updates.select_release([release("2.0.0", draft=True), release("1.0.0")], True)["tag_name"], "v1.0.0")

    def test_stable_takes_precedence_over_preview(self):
        self.assertEqual(updates.select_release([release("1.0.0-beta.2"), release("0.9.0")], True)["tag_name"], "v0.9.0")

    def test_preview_sequence_compares_numerically(self):
        self.assertEqual(updates.select_release([release("1.0.0-alpha.9"), release("1.0.0-alpha.10")], True)["tag_name"], "v1.0.0-alpha.10")

    def test_stable_channel_does_not_install_preview(self):
        self.assertIsNone(updates.select_release([release("1.0.0-rc.1")], False))

    def test_preview_status_must_match_tag(self):
        record = release("1.0.0-alpha.1")
        record["prerelease"] = False
        with self.assertRaises(ValueError):
            updates.select_release([record], True)

    def test_invalid_versions_do_not_enter_distribution(self):
        for version in ("01.0.0", "1.0.0-alpha.0", "1.0.0-alpha.01", "1.0.0+build", "1.0.0\n", "１.0.0"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                updates.version_key(version)


class ReleaseIdentityTests(unittest.TestCase):
    def setUp(self):
        self.current = {"repository": "computer-mcp/computer-mcp", "version": "1.0.0", "release_id": 1, "tag": "v1.0.0", "source_commit": "a" * 40,
                        "assets": {"archive": {"sha256": "b" * 64}}}

    def test_matching_version_is_idempotent(self):
        self.assertFalse(updates.verify_identity(self.current, copy.deepcopy(self.current)))

    def test_same_version_cannot_change_release_or_bytes(self):
        for key, value in (("release_id", 2), ("source_commit", "c" * 40), ("tag", "v2.0.0"), ("assets", {})):
            candidate = copy.deepcopy(self.current)
            candidate[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                updates.verify_identity(self.current, candidate)

    def test_versions_cannot_regress(self):
        with self.assertRaises(ValueError):
            updates.verify_identity(self.current, {**self.current, "version": "0.9.0"})

    def test_new_version_requires_distribution_validation(self):
        self.assertTrue(updates.verify_identity(self.current, {**self.current, "version": "1.0.1"}))


class AssetBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.asset = {"name": "Computer-MCP-1.0.0-universal.dmg", "digest": "sha256:" + "a" * 64, "size": 128,
                      "browser_download_url": "https://github.com/computer-mcp/computer-mcp/releases/download/v1.0.0/Computer-MCP-1.0.0-universal.dmg"}
        self.release = {**release("1.0.0"), "assets": [self.asset]}

    def test_only_exact_published_asset_url_is_accepted(self):
        self.assertEqual(updates.asset_record("computer-mcp/computer-mcp", self.release, self.asset["name"])["sha256"], "a" * 64)
        self.asset["browser_download_url"] = "https://example.com/Computer-MCP-1.0.0-universal.dmg"
        with self.assertRaises(ValueError):
            updates.asset_record("computer-mcp/computer-mcp", self.release, self.asset["name"])

    def test_missing_and_duplicate_assets_are_rejected(self):
        for assets in ([], [self.asset, self.asset]):
            self.release["assets"] = assets
            with self.subTest(assets=len(assets)), self.assertRaises(ValueError):
                updates.asset_record("computer-mcp/computer-mcp", self.release, self.asset["name"])

    def test_unverified_or_unbounded_assets_are_rejected(self):
        for key, value in (("digest", None), ("digest", "sha256:bad"), ("size", 0), ("size", 513 * 1024 * 1024)):
            self.release["assets"] = [{**self.asset, key: value}]
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                updates.asset_record("computer-mcp/computer-mcp", self.release, self.asset["name"])


class ProposalTests(unittest.TestCase):
    BRANCH = "automation/distribution-updates"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.root, self.remote = base / "tap", base / "remote.git"
        self.git(base, "init", "--quiet", "--bare", str(self.remote))
        self.git(base, "init", "--quiet", "-b", "master", str(self.root))
        self.git(self.root, "remote", "add", "origin", str(self.remote))
        self.write_metadata("1.0.0")
        (self.root / "Casks").mkdir()
        (self.root / "Casks/computer-mcp.rb").write_text("1.0.0\n")
        (self.root / "Casks/retired.rb").write_text("retired\n")
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "--quiet", "-m", "Fixture")
        self.git(self.root, "push", "--quiet", "origin", "master")
        self.head = self.git(self.root, "rev-parse", "HEAD")
        self.output = base / "github-output"
        self.signed, self.verified, self.calls = set(), True, []
        for patcher in (patch.object(updates, "api", self.read), patch.object(updates, "write", self.write),
                        patch.dict(os.environ, {"GITHUB_REPOSITORY": "computer-mcp/homebrew-tap", "GITHUB_OUTPUT": str(self.output)})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def git(self, root, *arguments, data=None, environment=None):
        command = ["git", "-C", str(root), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                   "-c", "commit.gpgsign=false", *arguments]
        return subprocess.run(command, input=data, check=True, capture_output=True, timeout=10, env=environment).stdout.decode().strip()

    def write_metadata(self, version):
        (self.root / "Metadata").mkdir(exist_ok=True)
        (self.root / "Metadata/computer-mcp.json").write_text(json.dumps({"name": "computer-mcp", "version": version}) + "\n")

    def stage_update(self):
        self.write_metadata("1.1.0")
        (self.root / "Casks/computer-mcp.rb").write_text("1.1.0\n")
        (self.root / "Casks/retired.rb").unlink()
        self.git(self.root, "add", "-A")

    def proposal(self):
        return self.git(self.remote, "for-each-ref", "--format=%(objectname)", f"refs/heads/{self.BRANCH}")

    def commit(self, sha):
        tree, *parents = self.git(self.remote, "show", "-s", "--format=%T %P", sha).split()
        return {"sha": sha, "tree": {"sha": tree}, "parents": [{"sha": parent} for parent in parents],
                "verification": {"verified": sha in self.signed}}

    def read(self, endpoint):
        self.assertTrue(endpoint.startswith("repos/computer-mcp/homebrew-tap/git/commits/"))
        return self.commit(endpoint.rsplit("/", 1)[1])

    def write(self, method, endpoint, body):
        operation = (method, endpoint.removeprefix("repos/computer-mcp/homebrew-tap/"))
        self.calls.append(operation)
        if operation == ("POST", "git/blobs"):
            return {"sha": self.git(self.remote, "hash-object", "-w", "--stdin", data=base64.b64decode(body["content"]))}
        if operation == ("POST", "git/trees"):
            with tempfile.TemporaryDirectory() as directory:
                environment = {**os.environ, "GIT_INDEX_FILE": str(Path(directory) / "index")}
                self.git(self.remote, "read-tree", body["base_tree"], environment=environment)
                lines = [f"0 {'0' * 40}\t{entry['path']}" if entry["sha"] is None else f"{entry['mode']} {entry['sha']}\t{entry['path']}"
                         for entry in body["tree"]]
                self.git(self.remote, "update-index", "--index-info", data="".join(line + "\n" for line in lines).encode(), environment=environment)
                return {"sha": self.git(self.remote, "write-tree", environment=environment)}
        if operation == ("POST", "git/commits"):
            parents = [argument for parent in body["parents"] for argument in ("-p", parent)]
            sha = self.git(self.remote, "commit-tree", body["tree"], *parents, "-m", body["message"])
            if self.verified:
                self.signed.add(sha)
            return self.commit(sha)
        if operation == ("POST", "git/refs"):
            self.git(self.remote, "update-ref", body["ref"], body["sha"], "0" * 40)
            return {}
        if operation == ("PATCH", f"git/refs/heads/{self.BRANCH}") and body["force"] is True:
            self.git(self.remote, "update-ref", f"refs/heads/{self.BRANCH}", body["sha"])
            return {}
        raise AssertionError(f"Unexpected API request {operation}")

    def test_staged_distribution_becomes_a_signed_proposal(self):
        self.stage_update()
        tree = self.git(self.root, "write-tree")
        commit = updates.propose(self.BRANCH, self.root)
        self.assertEqual(self.proposal(), commit)
        self.assertIn(commit, self.signed)
        self.assertEqual(self.git(self.remote, "show", "-s", "--format=%T %P%n%s", commit), f"{tree} {self.head}\nchore: update computer-mcp to 1.1.0")
        self.assertEqual(self.git(self.root, "rev-parse", "HEAD"), self.head)

    def test_unsigned_proposal_is_not_published(self):
        self.stage_update()
        self.verified = False
        with self.assertRaisesRegex(ValueError, "sign"):
            updates.propose(self.BRANCH, self.root)
        self.assertEqual(self.proposal(), "")

    def test_identical_signed_proposal_is_not_recreated(self):
        self.stage_update()
        commit = updates.propose(self.BRANCH, self.root)
        self.output.unlink()
        self.calls.clear()
        self.assertEqual(updates.propose(self.BRANCH, self.root), commit)
        self.assertEqual((self.proposal(), self.calls), (commit, []))
        self.assertEqual(self.output.read_text(), "title=chore: update computer-mcp to 1.1.0\n")

    def test_unsigned_proposal_with_the_same_files_is_replaced(self):
        self.stage_update()
        unsigned = self.git(self.root, "commit-tree", self.git(self.root, "write-tree"), "-p", self.head, "-m", "Unsigned")
        self.git(self.root, "push", "--quiet", "origin", f"{unsigned}:refs/heads/{self.BRANCH}")
        commit = updates.propose(self.BRANCH, self.root)
        self.assertNotEqual(commit, unsigned)
        self.assertEqual(self.proposal(), commit)
        self.assertIn(("PATCH", f"git/refs/heads/{self.BRANCH}"), self.calls)

    def test_only_distribution_files_are_proposed(self):
        self.stage_update()
        (self.root / "README.md").write_text("Unreviewed\n")
        self.git(self.root, "add", "README.md")
        with self.assertRaisesRegex(ValueError, "distribution files"):
            updates.propose(self.BRANCH, self.root)
        self.assertEqual((self.proposal(), self.calls), ("", []))

    def test_unchanged_distribution_makes_no_request(self):
        self.assertIsNone(updates.propose(self.BRANCH, self.root))
        self.assertEqual(self.calls, [])
        self.assertFalse(self.output.exists())
