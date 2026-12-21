"""Check disposable workflow copies and the release list filter without running the workflow shell."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CHECKER = "scripts/check-release-workflow.rb"
RUBY = shutil.which("ruby")


@unittest.skipUnless(RUBY, "Ruby is required on the Linux CI worker")
class WorkflowChecks(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.files = self.root / ".github" / "workflows"
        self.files.mkdir(parents=True)
        (self.root / "scripts").mkdir()
        shutil.copyfile(ROOT / CHECKER, self.root / CHECKER)
        for name in ("release", "publish-release", "verify"):
            f = self.files / f"{name}.yml"
            shutil.copyfile(ROOT / ".github" / "workflows" / f.name, f)

    def check(self):
        return subprocess.run([RUBY, "--disable-gems", CHECKER], cwd=self.root,
                              capture_output=True, text=True, timeout=15)

    def test_checked_in_workflows_pass(self):
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("jq"), "jq is required on the Linux CI worker")
    def test_draft_lookup_pages(self):
        # Feed the actual filter a stream of API pages. No network or GitHub CLI.
        source = (self.files / "publish-release.yml").read_text()
        query = source.split("""/usr/bin/jq -es --arg tag "$tag" '""", 1)[1].split("' >/dev/null", 1)[0]
        tag = "v0.1.8"
        other = [{"tag_name": tag + "-rc.1", "draft": True}]
        draft = {"tag_name": tag, "draft": True, "assets": []}
        cases = [
            ("empty list", [[]], True),
            ("other tags", [other, [{"tag_name": "v0.1.80"}]], True),
            ("existing draft", [[draft], other], False),
            ("partial draft on page two", [other, [dict(draft, assets=[{"id": 1}])]], False),
            ("published", [[dict(draft, draft=False)]], False),
            ("missing response", [], False),
            ("error response", [other, {"message": "unavailable"}], False),
            ("missing tag", [[{"draft": True}]], False),
        ]
        for label, pages, allowed in cases:
            with self.subTest(label=label):
                result = subprocess.run(
                    ["jq", "-es", "--arg", "tag", tag, query], text=True, capture_output=True,
                    input="\n".join(map(json.dumps, pages)), timeout=5,
                )
                self.assertEqual(result.returncode == 0, allowed, result.stderr)

    def test_missing_or_optional_checks_fail(self):
        image = "platform/signer-image/check-reproducible.sh"
        boot = "python3 -I -B platform/signer-image/run.py"
        compile_cmd = "signing-core/scripts/reproducible-cross-check.sh"
        archives = "python3 -I -B -S scripts/verify_cli_archives.py dist"
        parity = "node signing-core/scripts/check-review-hosts.mjs desktop-dist/taldoko.html"
        step = (
            "      - name: Compare the staged reviewer with the native engine\n"
            "        id: parity\n"
            "        if: runner.os == 'Linux'\n"
            "        shell: bash\n"
            "        run: |\n"
            "          set -euo pipefail\n"
            f"          {parity}\n"
        )
        built_parity = "node signing-core/scripts/check-review-hosts.mjs app/dist/taldoko.html"
        window = (
            "      - name: Compare complete native and browser reviews across the Safe corpus\n"
            "        run: |\n"
            "          node --test signing-core/scripts/embedded-reviewer.test.mjs\n"
            f"          {built_parity}\n"
        )
        # Each edit is valid YAML and changes just one requirement.
        cases = [
            ("release", "python3 -ISB scripts/audit_dependencies.py", "true"),
            ("verify", "python3 -ISB scripts/audit_dependencies.py", "true"),
            ("verify", "  desktop-dependency-audit:\n", "  desktop-dependency-audit:\n    if: false\n"),
            ("release", "[validate, artifacts, signer-image]", "[validate, artifacts]"),
            ("release", "[validate, build, reproducible, desktop]", "[build, desktop]"),
            ("release", "  validate:\n", "  validate:\n    if: false\n"),
            ("release", "  desktop:\n", "  desktop:\n    continue-on-error: true\n"),
            ("release", "workflow-policy ", "release-policy "),
            ("release", "vars.CLEARSIGN_RELEASE_MODE", "vars.OTHER_MODE"),
            ("release", "id: release_policy", "id: release_policy\n        if: false"),
            ("release", image, image + " --record"),
            ("release", image, image + " || true"),
            ("release", compile_cmd, compile_cmd + " --record"),
            ("release", "    tags: ['v*']", "    tags: ['v0*']"),
            ("release", "  workflow_dispatch:\n", ""),
            ("release", "os: [macos-26, windows-latest, ubuntu-22.04]", "os: [macos-26, windows-latest]"),
            ("release", step, ""),
            ("release", step, step.replace("runner.os == 'Linux'", "github.ref_type == 'tag'")),
            ("release", step, step.replace("id: parity", "id: parity\n        continue-on-error: true")),
            ("release", step, step.replace("shell: bash", "shell: sh")),
            ("release", parity, parity.split(" desktop-dist/")[0]),
            ("release", parity, parity + " || true"),
            ("release", "cp app/dist/taldoko.html desktop-dist/", "echo skipped"),
            ("release", archives, "echo skipped"),
            ("release", archives + "\n          cat dist/SHA256SUMS", "cat dist/SHA256SUMS"),
            ("release", archives, archives + " || true"),
            ("release", boot, "echo skipped"),
            ("release", "timeout-minutes: 12\n        run:",
             "timeout-minutes: 12\n        if: false\n        run:"),
            ("release", "timeout-minutes: 12\n        run:",
             "timeout-minutes: 12\n        continue-on-error: true\n        run:"),
            ("release", " || github.event_name == 'workflow_dispatch'", ""),
            ("verify", "    branches: [main]", "    branches: [other]"),
            ("verify", "    tags: ['v*']\n", ""),
            ("verify", "  pull_request:\n", ""),
            ("verify", "  workflow_dispatch:\n", ""),
            ("verify", "  window:\n", "  window:\n    if: false\n"),
            ("verify", "  window:\n", "  window:\n    continue-on-error: true\n"),
            ("verify", "run: app/build.sh", "if: false\n        run: app/build.sh"),
            ("verify", "        run: app/build.sh\n" + window,
             "        run: echo pending\n" + window + "      - run: app/build.sh\n"),
            ("verify", window, ""),
            ("verify", window, window.replace("run: |", "if: false\n        run: |")),
            ("verify", window, window.replace("run: |", "continue-on-error: true\n        run: |")),
            ("verify", "node --test signing-core/scripts/embedded-reviewer.test.mjs", "echo skipped"),
            ("verify", built_parity, built_parity.replace("app/dist/", "desktop-dist/")),
            ("verify", built_parity, built_parity + " || true"),
            ("verify", 'if [ "$GITHUB_REF_TYPE" = tag ]; then',
             'if [ "$GITHUB_REF_TYPE" = branch ]; then'),
            ("verify", compile_cmd + "\n            exit 0", compile_cmd + " --record\n            exit 0"),
            ("publish-release", "conclusion == 'success'", "conclusion == 'failure'"),
            ("publish-release", "event == 'push'", "event == 'workflow_dispatch'"),
            ("publish-release", "environment: release", "environment: other"),
            ("publish-release", "workflows: [release]", "workflows: [verify]"),
            ("publish-release", "types: [completed]", "types: [requested]"),
            ("publish-release", "stage-release-${{ github.event.workflow_run.head_branch }}", "stage-${{ github.run_id }}"),
            ("publish-release", "cancel-in-progress: false", "cancel-in-progress: true"),
            ("publish-release", "contents: write", "contents: read"),
            ("publish-release", "name: publication-candidate", "name: other"),
            ("publish-release", "run-id: ${{ github.event.workflow_run.id }}", "run-id: 1"),
            ("publish-release", "GH_TOKEN: ${{ github.token }}", "GH_TOKEN: ''"),
            ("publish-release", "EXPECTED_COMMIT: ${{ github.event.workflow_run.head_sha }}", "EXPECTED_COMMIT: other"),
            ("publish-release", "EXPECTED_TAG: ${{ github.event.workflow_run.head_branch }}", "EXPECTED_TAG: other"),
            ("publish-release", "GH_REPO: ${{ github.repository }}", "GH_REPO: other/repository"),
            ("publish-release", "set -euo pipefail", "set -eu"),
            ("publish-release", '[ "$commit" = "$EXPECTED_COMMIT" ]', ""),
            ("publish-release", '[ "$reference_type" = tag ]', ""),
            ("publish-release", '[ "$release_mode" = unsigned-evaluation ]', ""),
            ("publish-release", '[ "$tag" = "$EXPECTED_TAG" ]', ""),
            ("publish-release", '[ "$object_sha" = "$commit" ]', ""),
            ("publish-release", "sha256sum --strict --check SHA256SUMS", "true"),
            ("publish-release", '[ "${#release_flags[@]}" -eq 2 ]', ""),
            ("publish-release", " --paginate", ""),
            ("publish-release", "jq -es --arg tag", "jq -e --arg tag"),
            ("publish-release", ".tag_name == $tag", ".name == $tag"),
            ("publish-release", "end' >/dev/null", "end' >/dev/null || true"),
            ("publish-release", "gh release create", "gh release edit"),
            ("publish-release", " --verify-tag", ""),
            ("publish-release", " = --draft ]", " = --draft=false ]"),
            ("publish-release", ' --verify-tag', ' --verify-tag --draft=false'),
        ]
        for workflow in ("release", "verify"):
            for project in ("mobile", "desktop"):
                command = (f"npm --prefix {project} audit --package-lock-only "
                           "--include=dev --audit-level=info --ignore-scripts")
                cases.extend([
                    (workflow, command, "true"),
                    (workflow, command, command + " || true"),
                    (workflow, command, command.replace("--include=dev", "--omit=dev")),
                ])
            label = "name: Audit the desktop and mobile npm lockfiles"
            cases.append((workflow, label, label + "\n        continue-on-error: true"))
            cases.append((workflow, label, label + "\n        if: false"))
            cases.append((workflow, label, label + "\n        working-directory: desktop"))
            cases.append((workflow, label, label + "\n        env: {NODE_ENV: production}"))
        for workflow, original, change in cases:
            with self.subTest(workflow=workflow, edit=change):
                path = self.files / f"{workflow}.yml"
                source = path.read_text()
                self.assertIn(original, source)
                try:
                    path.write_text(source.replace(original, change, 1))
                    result = self.check()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Release gate changed:", result.stderr)
                finally:
                    path.write_text(source)


if __name__ == "__main__":
    unittest.main()
