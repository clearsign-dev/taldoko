import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

test('the Expo Xcode reader can load an XML model version and round-trip its name', (t) => {
  // Follow the actual CommonJS imports. A direct import of plist could still
  // pass if Xcode saw a different copy or an incompatible module namespace.
  const fromMobile = createRequire(import.meta.url);
  const fromPlugin = createRequire(fromMobile.resolve('@expo/config-plugins'));
  const fromXcode = createRequire(fromPlugin.resolve('xcode'));
  assert.equal(typeof fromPlugin('xcode').project, 'function');
  const reader = fromXcode('simple-plist');
  const folder = mkdtempSync(join(tmpdir(), 'taldoko-xcode-'));
  t.after(() => rmSync(folder, { recursive: true, force: true }));
  const file = join(folder, '.xccurrentversion');
  writeFileSync(file, `<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
  <key>_XCCurrentVersionName</key><string>Épargne &amp; Crédit.xcdatamodel</string>
</dict></plist>`);
  const expected = { _XCCurrentVersionName: 'Épargne & Crédit.xcdatamodel' };
  assert.deepEqual(reader.readFileSync(file), expected);
  assert.deepEqual(reader.parse(reader.stringify(expected)), expected);
});
