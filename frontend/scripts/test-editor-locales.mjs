import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { test } from 'node:test'
import { AUTOFIGHT_GROUP_FIELDS, AUTOFIGHT_BUILTIN_SECTIONS } from '../src/shared/autofightSchema.ts'
import { AUTOFIGHT_OPTION_GROUPS } from '../src/shared/autofightGroups.ts'
import { ADVANCED_STRATEGY_TABS, ADVANCED_SCOPE_SHORT_LABELS, advancedStrategyLabel } from '../src/shared/advancedStrategies.ts'
import { BUILTIN_GROUP_SETTING_SECTIONS } from '../src/shared/groupSettingsSchema.ts'
import { WALKING_GENERAL_FIELDS, WALKING_TEAM_FIELDS, WALKING_AVATAR_FIELDS, WALKING_TRAVEL_FIELDS } from '../src/shared/walkingSchema.ts'

const dir = new URL('../../src/bettergi_adapter/i18n/', import.meta.url)
const prefix = 'plugins.bettergi_adapter.'
// Match panel.t() on the dev6 script/user surface, without locale fallback.
function panelT(table, scope, key) {
  if (key.startsWith('panel.')) return table[prefix + key] ?? key
  return table[prefix + scope + '.config.' + key] ?? table[prefix + 'config.' + key] ?? key
}
function editorT(table, key) {
  for (const full of ['panel.editor.' + key, 'panel.editor.setting.' + key]) {
    const text = panelT(table, 'user', full)
    if (text !== full) return text
  }
}
function displayKeys(node, keys = new Set()) {
  if (!node || typeof node !== 'object') return keys
  for (const [k, v] of Object.entries(node)) {
    if (['label', 'help', 'title', 'description'].includes(k) && typeof v === 'string') {
      if (v && !/^\d+$/.test(v)) keys.add(v)
    } else displayKeys(v, keys)
  }
  return keys
}
const schemaKeys = displayKeys([
  AUTOFIGHT_GROUP_FIELDS, AUTOFIGHT_BUILTIN_SECTIONS, AUTOFIGHT_OPTION_GROUPS,
  ADVANCED_STRATEGY_TABS, BUILTIN_GROUP_SETTING_SECTIONS,
  WALKING_GENERAL_FIELDS, WALKING_TEAM_FIELDS, WALKING_AVATAR_FIELDS, WALKING_TRAVEL_FIELDS,
])
for (const key of Object.values(ADVANCED_SCOPE_SHORT_LABELS)) schemaKeys.add(key)
for (const filename of readdirSync(dir).filter(name => name.endsWith('.json'))) {
  test(filename + ': actual editor schema and OBS switch resolve without fallback', () => {
    const table = JSON.parse(readFileSync(new URL(filename, dir), 'utf8'))
    for (const key of schemaKeys) {
      const text = editorT(table, key)
      assert.ok(text?.trim(), key)
      if (filename === 'en-US.json' && /\p{Script=Han}/u.test(key)) assert.notEqual(text, key, key)
    }
    const script = readFileSync(new URL('../src/features/script/ScriptPanel.vue', import.meta.url), 'utf8')
    const replayKeys = [...script.matchAll(/panel\.t\('([^']*failure_replay_enabled\.(?:tip|label))'\)/g)].map(m => m[1])
    assert.equal(replayKeys.length, 2)
    for (const key of replayKeys) assert.notEqual(panelT(table, 'script', key), key)
    const t = key => editorT(table, key)
    assert.equal(advancedStrategyLabel('Custom 玩家', t), 'Custom 玩家')
    assert.equal(advancedStrategyLabel('默认高级策略', t), table[prefix + 'panel.editor.bettergiTeamDefaultAdvancedStrategy'])
  })
}
