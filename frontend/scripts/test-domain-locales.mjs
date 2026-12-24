import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { test } from 'node:test'
import { domainNameLabel, domainRewardLabel } from '../src/shared/domainLabels.ts'

const fixture = JSON.parse(readFileSync(new URL('./fixtures/domain-catalog.json', import.meta.url)))
const localeDir = new URL('../../src/bettergi_adapter/i18n/', import.meta.url)
const prefix = 'plugins.bettergi_adapter.panel.editor.'
const names = new Set(fixture.domains.map(item => item.name))
const rewards = new Set(fixture.domains.flatMap(item => item.rewards))

test('known BetterGI entrance names and rewards have exact localized labels for all languages', () => {
  assert.equal(names.size, 39)
  assert.equal(rewards.size, 94)
  for (const file of readdirSync(localeDir).filter(name => name.endsWith('.json'))) {
    const catalog = JSON.parse(readFileSync(new URL(file, localeDir)))
    const t = key => catalog[prefix + key] ?? key
    for (const [kind, values, label] of [
      ['name', names, domainNameLabel],
      ['reward', rewards, domainRewardLabel],
    ]) {
      for (const value of values) {
        const key = prefix + 'domain.' + kind + '.' + value
        assert.ok(catalog[key], file + ': ' + key)
        assert.equal(label(t, value), catalog[key])
        if (file === 'en-US.json' || file === 'sv-SE.json') {
          assert.ok(!/\p{Script=Han}/u.test(catalog[key]), file + ': ' + key)
        }
      }
    }
  }
})

test('unknown official asset names and empty values remain unchanged, without exposing locale keys', () => {
  const t = key => key
  for (const label of [domainNameLabel, domainRewardLabel]) {
    assert.equal(label(t, '新版未知名称'), '新版未知名称')
    assert.equal(label(t, ''), '')
  }
})
