# Check the release dependency chain with Ruby's standard YAML reader.
# This is a regression check, not a sandbox or a general workflow linter.
require "yaml"

def workflow(file)
  path = File.expand_path("../.github/workflows/#{file}.yml", __dir__)
  YAML.safe_load(File.read(path))
end

def require_gate(ok, description)
  abort "Release gate changed: #{description}" unless ok
end

def required_step(job, command)
  steps = job.fetch("steps")
  matches = steps.each_index.select do |i|
    steps[i].fetch("run", "").lines.map(&:strip).include?(command)
  end
  require_gate(matches.size == 1, command)
  step = steps.fetch(matches.first)
  require_gate(!step.key?("if") && !step.key?("continue-on-error"), command)
  body = step.fetch("run")
  require_gate(body.lines.first.strip == "set -euo pipefail", command)
  before = body.lines.take_while { |line| line.strip != command }
  require_gate((before.map(&:strip) & ["set +e", "exit 0", "return 0"]).empty?, command)
  matches.first
end

root = workflow("release")
triggers = root["on"] || root[true] # YAML 1.1 parses the unquoted 'on' as a boolean
require_gate(triggers.is_a?(Hash) && triggers.dig("push", "tags") == ["v*"] &&
             triggers.key?("workflow_dispatch"), "release on tags and manual runs")
release = root.fetch("jobs")
tag = "startsWith(github.ref, 'refs/tags/v')"
{
  "validate" => [],
  "build" => ["validate"],
  "desktop" => ["validate"],
  "reproducible" => ["validate"],
  "artifacts" => %w[validate build reproducible desktop],
  "signer-image" => ["validate"],
  "prepare-publication" => %w[validate artifacts signer-image]
}.each do |name, dependencies|
  job = release.fetch(name)
  require_gate(Array(job["needs"]).sort == dependencies.sort, "#{name} dependencies")
  require_gate(!job.key?("continue-on-error"), "#{name} must succeed")
  unless %w[signer-image prepare-publication].include?(name)
    require_gate(!job.key?("if"), "#{name} must run")
  end
  job.fetch("steps").each do |step|
    require_gate(!step.fetch("run", "").include?("--record"), "release must preserve pins")
  end
end

policy = release.fetch("validate").fetch("steps").select { |s| s["id"] == "release_policy" }
require_gate(policy.size == 1 && !policy.first.key?("if") && !policy.first.key?("continue-on-error"),
             "policy is mandatory")
expected_policy = <<~'SH'
  set -euo pipefail
  python3 -I -B scripts/release_manifest.py workflow-policy \
    "${GITHUB_REF_TYPE}" "$CLEARSIGN_RELEASE_MODE" \
    "$APPLE_TEAM_ID" "$WINDOWS_CERTIFICATE_THUMBPRINT" >> "$GITHUB_OUTPUT"
SH
require_gate(policy.first.fetch("run").strip == expected_policy.strip, "check policy before exporting it")
policy_env = policy.first.fetch("env")
%w[CLEARSIGN_RELEASE_MODE APPLE_TEAM_ID WINDOWS_CERTIFICATE_THUMBPRINT].each do |name|
  require_gate(policy_env[name] == "${{ vars.#{name} }}", "policy input #{name}")
end

verification = workflow("verify")
triggers = verification["on"] || verification[true]
require_gate(triggers.is_a?(Hash) && triggers["push"] == { "branches" => ["main"], "tags" => ["v*"] } &&
             triggers.key?("pull_request") && [nil, {}].include?(triggers["pull_request"]) &&
             triggers.key?("workflow_dispatch"), "verify main, version tags, pull requests and manual runs")

audit = "python3 -ISB scripts/audit_dependencies.py"
advisories = verification.fetch("jobs").fetch("desktop-dependency-audit")
require_gate(!advisories.key?("if") && !advisories.key?("continue-on-error"), "dependency audit must run")
required_step(advisories, audit)
required_step(release.fetch("validate"), audit)

# Check both lockfiles on every PR and branch rehearsal. The mobile workflow
# has path filters and can miss an advisory published between source changes.
npm_audit = <<~'SH'
  set -euo pipefail
  npm --prefix desktop audit --package-lock-only --include=dev --audit-level=info --ignore-scripts
  npm --prefix mobile audit --package-lock-only --include=dev --audit-level=info --ignore-scripts
SH
[advisories, release.fetch("validate")].each do |job|
  steps = job.fetch("steps")
  i = required_step(job, npm_audit.lines[1].strip)
  step = steps.fetch(i)
  require_gate(step.fetch("run").strip == npm_audit.strip && step["shell"] == "bash" &&
               !step.key?("working-directory") && !step.key?("env"), "audit both npm lockfiles")
end

window = verification.dig("jobs", "window")
require_gate(window && !window.key?("if") && !window.key?("continue-on-error"), "verify window must run")
expected_parity = <<~'SH'
  node --test signing-core/scripts/embedded-reviewer.test.mjs
  node signing-core/scripts/check-review-hosts.mjs app/dist/taldoko.html
SH
steps = window.fetch("steps", [])
page, comparison = ["app/build.sh", expected_parity.strip].map do |body|
  matches = steps.each_index.select { |i| steps[i].fetch("run", "").strip == body }
  require_gate(matches.size == 1, body)
  step = steps.fetch(matches.first)
  require_gate(!step.key?("if") && !step.key?("continue-on-error") && step.fetch("shell", "bash") == "bash", body)
  matches.first
end
require_gate(page < comparison, "build the page before comparing reviewers")

# The branch check deliberately allows a notice for a stale record. A tag
# must finish the verification path before any branch-only --record command.
verify = verification.fetch("jobs").fetch("reproducible")
require_gate(!verify.key?("if") && !verify.key?("continue-on-error"), "verify must run")
compiler = "signing-core/scripts/reproducible-cross-check.sh"
i = required_step(verify, compiler)
script = verify.fetch("steps").fetch(i).fetch("run")
require_gate(script.start_with?(<<~'SH'), "tag verification must preserve pins")
  set -euo pipefail
  export SKIP_HOST_BUILD=1
  if [ "$GITHUB_REF_TYPE" = tag ]; then
    signing-core/scripts/reproducible-cross-check.sh
    exit 0
  fi
SH
require_gate(script.lines.map(&:strip).count("#{compiler} --record") == 1, "branch comparison")

image = release.fetch("signer-image")
require_gate(image["if"] == "#{tag} || github.event_name == 'workflow_dispatch'", "image on tags and manual runs")
build = required_step(image, "platform/signer-image/check-reproducible.sh")
boot = required_step(image, "python3 -I -B platform/signer-image/run.py")
require_gate(build < boot, "rebuild before boot")
required_step(release.fetch("reproducible"),
              "SKIP_HOST_BUILD=1 ARTIFACTS=/tmp/repro signing-core/scripts/reproducible-cross-check.sh")

desktop = release.fetch("desktop")
matrix = desktop.dig("strategy", "matrix")
require_gate(desktop["runs-on"] == "${{ matrix.os }}" && matrix.is_a?(Hash) &&
             matrix.keys == ["os"] && Array(matrix["os"]).sort == %w[macos-26 ubuntu-22.04 windows-latest],
             "all desktop targets including Linux")
steps = desktop.fetch("steps")
index = steps.each_index.select { |n| steps[n]["id"] == "parity" }
require_gate(index.size == 1, "one packaged reviewer comparison")
check = steps[index.first]
parity = "node signing-core/scripts/check-review-hosts.mjs desktop-dist/taldoko.html"
require_gate(check["if"] == "runner.os == 'Linux'" && check["shell"] == "bash" &&
             !check.key?("continue-on-error") &&
             check.fetch("run", "").strip == "set -euo pipefail\n#{parity}",
             "compare the packaged reviewer on Linux")
page = steps.index { |s| s.fetch("run", "").lines.map(&:strip).include?("cp app/dist/taldoko.html desktop-dist/") }
upload = steps.index { |s| s.fetch("uses", "").start_with?("actions/upload-artifact@") }
require_gate(page && upload && page < index.first && index.first < upload,
             "compare the staged standalone page before upload")

archive_check = "python3 -I -B -S scripts/verify_cli_archives.py dist"
%w[artifacts prepare-publication].each do |name|
  job = release.fetch(name)
  check = required_step(job, archive_check)
  steps = job.fetch("steps")
  download = steps.index { |step| step.fetch("uses", "").start_with?("actions/download-artifact@") }
  output = steps.index do |step|
    step.fetch("uses", "").match?(%r{^actions/(attest-build-provenance|upload-artifact)@})
  end
  require_gate(download && output && download < check && check < output,
               "check downloaded CLI archives before attestation or upload in #{name}")
end

uploads = release.select do |_, job|
  job.fetch("steps").any? { |s| s.dig("with", "name") == "publication-candidate" }
end
require_gate(uploads.keys == ["prepare-publication"] && uploads.values.first["if"] == tag,
             "only a checked tag can stage publication")
publisher = workflow("publish-release")
triggers = publisher["on"] || publisher[true]
require_gate(triggers == { "workflow_run" => { "workflows" => ["release"], "types" => ["completed"] } },
             "only a completed release workflow triggers staging")
publish = publisher.fetch("jobs").fetch("publish")
require_gate(publish["environment"] == "release" && !publish.key?("continue-on-error"), "release environment")
require_gate(publish["permissions"] == { "actions" => "read", "contents" => "write" },
             "draft visibility and upload permissions")
require_gate(publish["concurrency"] == {
  "group" => "stage-release-${{ github.event.workflow_run.head_branch }}", "cancel-in-progress" => false
}, "serialize draft staging by tag without cancelling uploads")
require_gate(publish.fetch("if").strip == "github.event.workflow_run.conclusion == 'success' && " \
             "github.event.workflow_run.event == 'push'", "publisher requires a successful push")
steps = publish.fetch("steps")
download, last = steps
require_gate(steps.size == 2 && steps.none? { |s| s.key?("if") || s.key?("continue-on-error") } &&
             download.fetch("uses", "").match?(%r{\Aactions/download-artifact@[0-9a-f]{40}\z}) &&
             download["with"] == {
               "name" => "publication-candidate", "path" => "publication",
               "run-id" => "${{ github.event.workflow_run.id }}", "github-token" => "${{ github.token }}"
             }, "download the triggering run's candidate")
require_gate(last["env"] == {
  "GH_REPO" => "${{ github.repository }}", "GH_TOKEN" => "${{ github.token }}",
  "EXPECTED_COMMIT" => "${{ github.event.workflow_run.head_sha }}",
  "EXPECTED_TAG" => "${{ github.event.workflow_run.head_branch }}"
}, "trusted draft repository, token, commit and tag")

body = last.fetch("run")
lines = body.lines.map(&:strip)
checks = [
  ': "${GH_TOKEN:?Missing release token}"',
  '[ "$commit" = "$EXPECTED_COMMIT" ]',
  '[ "$reference_type" = tag ]',
  '[ "$release_mode" = unsigned-evaluation ]',
  '[ "$tag" = "$EXPECTED_TAG" ]',
  '[ "$object_sha" = "$commit" ]',
  '(cd publication/dist && /usr/bin/sha256sum --strict --check SHA256SUMS)',
  '[ "${#release_flags[@]}" -eq 2 ]',
  '[ "${release_flags[0]}" = --draft ]',
  '[ "${release_flags[1]}" = --prerelease ]',
  '/usr/bin/gh api --method GET --paginate "repos/${GITHUB_REPOSITORY}/releases?per_page=100" |',
  %q{/usr/bin/jq -es --arg tag "$tag" '},
  %q{else true end' >/dev/null}
].map { |line| lines.index(line) }
require_gate(lines.first == "set -euo pipefail" && checks.all? && checks == checks.sort &&
             body.include?('any(.[][]; .tag_name == $tag)'), "validate input and check every release page")
create = <<~'SH'
  /usr/bin/gh release create "$tag" --verify-tag \
    "${release_flags[@]}" \
    --title "Taldoko $tag (unsigned evaluation)" \
    --notes-file publication/notes.md \
    "${assets[@]}"
SH
require_gate(body.scan(/gh release /).size == 1 && body.end_with?(create) &&
             !body.include?("--draft=false"), "unsigned evaluation must remain a draft")
puts "Release policy, rebuild, boot and draft dependencies verified"
