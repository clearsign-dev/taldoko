// Offline consistency checks only. No Maestro, device discovery or native build.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { loadAll } from 'js-yaml';

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8');
const guide = read('README.md');
const app = JSON.parse(read('../app.json')).expo;
const fixture = read('../assets/fixtures/bybit-safe-tx.json');
const { safeTxHash } = JSON.parse(fixture);
const documents = loadAll(read('bybit.yaml'));
const [header, steps] = documents;

test('Expo uses Taldoko on launchers and keeps the native project identity', () => {
  const cli = createRequire(import.meta.url).resolve('expo/bin/cli');
  const config = JSON.parse(execFileSync(process.execPath, [cli, 'config', '--type', 'introspect', '--json'], {
    cwd: new URL('../', import.meta.url),
    env: { ...process.env, EXPO_OFFLINE: '1', EXPO_NO_DOTENV: '1', EXPO_NO_TELEMETRY: '1' },
    encoding: 'utf8',
    timeout: 30000,
  }));
  assert.equal(config.name, 'ClearSign');
  assert.equal(config.scheme, 'clearsign');
  assert.equal(config.ios.bundleIdentifier, 'dev.clearsign.mobile');
  assert.equal(config.android.package, 'dev.clearsign.mobile');
  const { ios, android } = config._internal.modResults;
  assert.equal(ios.infoPlist.CFBundleDisplayName, 'Taldoko');
  assert.equal(ios.infoPlist.CFBundleName, 'Taldoko');
  assert.equal(ios.infoPlist.UILaunchStoryboardName, 'SplashScreen');
  const splash = app.plugins.find(plugin => Array.isArray(plugin) && plugin[0] === 'expo-splash-screen');
  assert.equal(splash?.[1].image, './assets/splash-icon.png');
  assert.equal(splash[1].backgroundColor, '#06080B');
  assert.deepEqual(readFileSync(new URL('../assets/splash-icon.png', import.meta.url)),
    readFileSync(new URL('../assets/icon.png', import.meta.url)));
  assert.equal(android.manifest.manifest.application[0].$['android:label'], '@string/app_name');
  const labels = android.strings.resources.string.filter(item => item.$.name === 'app_name');
  assert.deepEqual(labels.map(item => item._), ['Taldoko']);
  assert.equal(config.web.name, 'Taldoko');
  assert.ok(read('../src/components/BrandHeader.tsx').includes('>Taldoko</Text>'));
});

test('the BLIND title matches the physical guide and both UI drivers', () => {
  const title = 'Taldoko cannot fully interpret this';
  assert.ok(guide.includes(title));
  for (const file of ['../src/components/ReviewResult.tsx', 'android-emulator/review_ui.py',
    'ios-simulator/release-ui/ReportChecks.swift']) {
    assert.ok(read(file).includes(title), file);
  }
});

test('flow and instructions match the configured app IDs and Scope version', () => {
  assert.equal(documents.length, 2);
  assert.equal(header.appId, app.android.package);
  assert.equal(header.appId, app.ios.bundleIdentifier);
  assert.ok(guide.includes(header.appId));
  const footer = `Mobile evaluation build ${app.version} · Review API v1`;
  assert.ok(read('../src/app/scope.tsx').includes(footer), footer);
  assert.ok(guide.includes(footer), footer);
});

test('Scope and the store and device checklists point to one public policy', () => {
  const policy = 'https://clearsign-dev.github.io/clearsign.dev/privacy/';
  for (const file of ['../src/app/scope.tsx', '../README.md', '../store/README.md', '../store/review-notes.md', 'README.md']) {
    assert.ok(read(file).includes(policy), file);
  }
  assert.ok(read('evidence.md').includes('Privacy policy'));
});

test('bundled example matches the public fixture and both full hashes are documented', () => {
  assert.equal(fixture, read('../../signing-core/crates/clearsign-cli/tests/fixtures/bybit-safe-tx.json'));
  const ens = JSON.parse(read('../../signing-core/crates/clearsign-api/examples/safe-250.json'));
  for (const hash of [safeTxHash, ens.safeTxHash]) {
    assert.match(hash, /^0x[0-9a-f]{64}$/);
    assert.ok(guide.includes(hash), hash);
  }
});

test('flow checks the review, refusal, recovery and clearing in order', () => {
  const screen = read('../src/app/index.tsx');
  const result = read('../src/components/ReviewResult.tsx');
  const controls = ['Load attack example', 'Review transaction', 'v1.3+', 'Auto'];
  const [example, review, forced, auto] = controls;
  assert.ok(screen.includes("['Legacy', 1]"));
  assert.ok(screen.includes("Legacy covers Safe v1.1.x and v1.2.0."));
  const banner = 'Rust engine loaded. Reviews stay on this device.';
  const empty = 'The exact review appears here';
  const verdict = 'Do not approve this transaction';
  const confirmed = ['CRITICAL', 'SIGNING HASH', 'Matches record', safeTxHash];
  for (const label of [...controls, banner, empty]) assert.ok(screen.includes(label), label);
  for (const label of [verdict, 'SIGNING HASH', 'Matches record', 'Review refused']) {
    assert.ok(result.includes(label), label);
  }

  // A label seen before a tap cannot satisfy a check after that tap.
  const expected = [
    { show: ['Taldoko', banner] },
    { tap: example },
    { tap: review, show: [
      ...confirmed, verdict, 'Safe v1.1.x or v1.2.0', 'Domain is not chain-bound',
      '#1 SAFE_DELEGATECALL', '#2 SIGNATURE_NOT_CHAIN_BOUND', '#3 COMPARE_SAFE_TX_HASH',
      '1 — NOT part of this signature', '71', 'DELEGATECALL', '0xa9059cbb',
    ] },
    { tap: forced, show: [empty], hide: ['CRITICAL', 'SIGNING HASH', safeTxHash] },
    { tap: review, show: ['REFUSED', 'Review refused'], hide: ['SIGNING HASH'] },
    { tap: auto, show: [empty], hide: ['REFUSED'] },
    { tap: review, show: confirmed },
    { tap: example, show: [empty], hide: ['CRITICAL', 'SIGNING HASH'] },
  ];
  const stages = [{ show: [], hide: [] }];
  const captures = new Set();
  for (const step of steps) {
    if (step === 'waitForAnimationToEnd') continue;
    assert.equal(Object.keys(step).length, 1);
    if (step.takeScreenshot) {
      assert.match(step.takeScreenshot, /^[a-z0-9-]+$/);
      assert.ok(!captures.has(step.takeScreenshot), step.takeScreenshot);
      captures.add(step.takeScreenshot);
    } else if (step.tapOn) {
      const matches = controls.filter(label => new RegExp(step.tapOn).test(label));
      assert.equal(matches.length, 1, step.tapOn);
      stages.push({ tap: matches[0], show: [], hide: [] });
    } else {
      const pattern = step.scrollUntilVisible?.element ?? step.assertVisible ?? step.assertNotVisible;
      assert.equal(typeof pattern, 'string', JSON.stringify(step));
      const kind = step.assertNotVisible ? 'hide' : 'show';
      stages.at(-1)[kind].push(pattern);
    }
  }
  assert.deepEqual(stages.map(s => s.tap), expected.map(s => s.tap));
  for (const [index, stage] of expected.entries()) {
    for (const kind of ['show', 'hide']) {
      for (const label of stage[kind] ?? []) {
        const found = stages[index][kind].some(pattern => label === safeTxHash
          ? pattern === `^${safeTxHash}$` : new RegExp(pattern).test(label));
        assert.ok(found, `After ${stage.tap ?? 'launch'}, expected a check to ${kind} "${label}"`);
      }
    }
  }
});
