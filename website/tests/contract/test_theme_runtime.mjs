import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const template = name => readFileSync(
  new URL(`../../templates/${name}.html.j2`, import.meta.url), 'utf8');

test('every page shell renders light before any JavaScript runs', () => {
  for (const name of ['base', 'benchmarks']) {
    assert.match(template(name), /<html\b[^>]*\bdata-theme="light"/);
    assert.doesNotMatch(template(name), /data-theme-bootstrap|js\/theme\.js/);
  }
  assert.doesNotMatch(template('site-header'), /data-theme-toggle/);
});
