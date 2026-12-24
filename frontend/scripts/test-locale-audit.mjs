import assert from 'node:assert/strict'
import test from 'node:test'

import { auditLocaleTables } from './localeAudit.mjs'

const prefix = 'plugins.bettergi_adapter.panel.editor.'
const locales = ['de-DE', 'en-US', 'ja-JP', 'sv-SE', 'zh-CN', 'zh-TW']

test('各语种键集完全一致但共同缺少引用词条时仍失败', () => {
  const tables = new Map(
    locales.map(locale => [locale, { [`${prefix}bettergiExisting`]: 'Existing' }])
  )
  const referencedKeys = new Set(['bettergiExisting', 'bettergiMissing'])

  const audit = auditLocaleTables(tables, referencedKeys)

  assert.equal(audit.ok, false)
  assert.equal(audit.messages.length, locales.length)
  for (const message of audit.messages) {
    assert.match(message, /缺少面板引用的 1 条词条：bettergiMissing/)
  }
})

test('各语种键集一致且引用词条均有定义时通过', () => {
  const tables = new Map(
    locales.map(locale => [locale, { [`${prefix}bettergiExisting`]: 'Existing' }])
  )

  const audit = auditLocaleTables(tables, new Set(['bettergiExisting']))

  assert.deepEqual(audit, {
    ok: true,
    messages: [],
    referenceKeyCount: 1,
    referencedKeyCount: 1,
  })
})

test('单个语种缺键或多键仍会被诊断', () => {
  const tables = new Map(locales.map(locale => [locale, { [`${prefix}bettergiExisting`]: 'Existing' }]))
  tables.get('de-DE')[`${prefix}bettergiExtra`] = 'Extra'
  delete tables.get('en-US')[`${prefix}bettergiExisting`]

  const audit = auditLocaleTables(tables, new Set(['bettergiExisting']))

  assert.equal(audit.ok, false)
  assert.ok(audit.messages.some(message => message.startsWith('✖ de-DE 多出 1 条')))
  assert.ok(audit.messages.some(message => message.startsWith('✖ en-US 缺少 1 条')))
})
