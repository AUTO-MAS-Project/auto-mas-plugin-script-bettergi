import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import {
  WALKING_AVATAR_FIELDS,
  WALKING_FIELD_KEYS,
  WALKING_GENERAL_FIELDS,
  WALKING_TEAM_FIELDS,
  WALKING_TRAVEL_FIELDS,
  visibleTravelFields,
} from '../src/shared/walkingSchema.ts'

const here = dirname(fileURLToPath(import.meta.url))

test('行走字段白名单只包含 0.68.0 已核对的 22 个持久键', () => {
  assert.equal(WALKING_GENERAL_FIELDS.length, 6)
  assert.equal(WALKING_TEAM_FIELDS.length, 1)
  assert.equal(WALKING_AVATAR_FIELDS.length, 4)
  assert.equal(WALKING_TRAVEL_FIELDS.length, 11)
  assert.equal(WALKING_FIELD_KEYS.length, 22)
  assert.equal(new Set(WALKING_FIELD_KEYS).size, 22)
  for (const excluded of [
    'autoFightEnabled',
    'autoFightConfig',
    'autoEatEnabled',
    'autoEatConfig',
    'taskCycleConfig',
    'taskCompletionSkipRuleConfig',
    'preExecutionPriorityConfig',
    'hideOnRepeat',
    'skipDuring',
    'onlyInTeleportRecover',
    'jsScriptUseEnabled',
    'soloTaskUseFightEnabled',
    'partyName',
  ]) {
    assert.ok(!WALKING_FIELD_KEYS.includes(excluded), excluded)
  }
  assert.ok(WALKING_GENERAL_FIELDS.some(field => field.key === 'enabled'))
  assert.ok(WALKING_GENERAL_FIELDS.some(field => field.key === 'recoverTiming'))
  const recover = WALKING_GENERAL_FIELDS.find(field => field.key === 'recoverTiming')
  assert.deepEqual(
    recover?.options?.map(option => option.value),
    ['0', '1', '2']
  )
  const hurry = WALKING_TRAVEL_FIELDS.find(field => field.key === 'hurryOnAvatar')
  assert.deepEqual(
    hurry?.options?.map(option => option.value),
    [
      '',
      '自动',
      '玛薇卡',
      '瓦雷莎',
      '闲云',
      '桑多涅',
      '恰斯卡',
      '流浪者',
      '伊法',
      '希诺宁',
      '法尔伽',
      '夜兰',
    ]
  )
  const frame = WALKING_TRAVEL_FIELDS.find(field => field.key === 'hurryOnFrameInterval')
  assert.deepEqual([frame?.min, frame?.max], [5, 150])
})

test('赶路字段按原生角色联动显示，隐藏字段不修改已存值', () => {
  const names = values => visibleTravelFields(values).map(field => field.key)
  const frozen = Object.freeze({ hurryOnAvatar: '' })
  assert.deepEqual(names(frozen), [
    'travelMode',
    'hurryOnAvatar',
    'hurryOnFrameInterval',
    'distance',
  ])

  // 自动且跳飞开启：原生 VM 的适用组全部可见。
  assert.equal(names({ hurryOnAvatar: '自动', mwkJumpFlyEnabled: true }).length, 11)
  // 跳飞开关关闭：仅隐藏跳飞距离，值对象不变、间隔与其他项仍可见。
  const autoOff = Object.freeze({ hurryOnAvatar: '自动', mwkJumpFlyEnabled: false })
  const autoOffKeys = names(autoOff)
  assert.ok(!autoOffKeys.includes('mwkJumpFlyDistance'))
  assert.ok(autoOffKeys.includes('mwkJumpFlyIntervalSeconds'))
  assert.ok(autoOffKeys.includes('switchToWalkEnabled'))
  assert.equal(autoOff.mwkJumpFlyEnabled, false)
  assert.ok(!('mwkJumpFlyDistance' in autoOff))

  assert.deepEqual(names({ hurryOnAvatar: '闲云' }), [
    'travelMode',
    'hurryOnAvatar',
    'hurryOnFrameInterval',
    'distance',
    'mwkJumpFlyIntervalSeconds',
  ])
  const xilonen = names({ hurryOnAvatar: '希诺宁' })
  assert.ok(xilonen.includes('approachStopDistance'))
  assert.ok(xilonen.includes('switchToWalkEnabled'))
  assert.ok(!xilonen.includes('mwkJumpFlyEnabled'))
  assert.ok(!xilonen.includes('mwkJumpFlyIntervalSeconds'))
  assert.deepEqual(names({ hurryOnAvatar: '夜兰' }).slice(-2), [
    'distance',
    'approachStopDistance',
  ])
  assert.ok(!names({ hurryOnAvatar: '瓦雷莎' }).includes('mwkJumpFlyEnabled'))
})

test('每个界面标签与帮助都有六语种词条', () => {
  const fields = [
    ...WALKING_GENERAL_FIELDS,
    ...WALKING_TEAM_FIELDS,
    ...WALKING_AVATAR_FIELDS,
    ...WALKING_TRAVEL_FIELDS,
  ]
  const referenced = new Set()
  for (const field of fields) {
    for (const key of [field.label, field.help]) {
      if (key?.startsWith('bettergiWalking')) referenced.add(key)
    }
    for (const option of field.options ?? []) {
      if (option.label.startsWith('bettergiWalking')) referenced.add(option.label)
    }
  }
  for (const key of [
    'bettergiWalkingTab',
    'bettergiWalkingNotice',
    'bettergiWalkingDisabledNotice',
    'bettergiWalkingAutoFightHint',
    'bettergiWalkingScopePathing',
    'bettergiWalkingScopeJavascript',
    'bettergiWalkingScopeMixed',
    'bettergiWalkingScopeNone',
    'bettergiWalkingTravelHint',
    'bettergiWalkingInvalidFields',
  ]) {
    referenced.add(key)
  }
  for (const locale of ['zh-CN', 'zh-TW', 'en-US', 'ja-JP', 'de-DE', 'sv-SE']) {
    const table = JSON.parse(
      readFileSync(resolve(here, `../../src/bettergi_adapter/i18n/${locale}.json`), 'utf8')
    )
    for (const key of referenced) {
      const full = `plugins.bettergi_adapter.panel.editor.${key}`
      assert.equal(typeof table[full], 'string', `${locale}: ${key}`)
      assert.ok(table[full].trim().length > 0, `${locale}: ${key}`)
    }
  }
  assert.ok(referenced.size >= 60)
})

test('自定义组页签顺序为项目、战斗策略高级、地图追踪行走', () => {
  const source = readFileSync(
    resolve(here, '../src/features/user/ProjectEditor.vue'),
    'utf8'
  )
  const editor = source.slice(0, source.indexOf('<a-modal'))
  const keys = [...editor.matchAll(/<a-tab-pane[\s\S]*?key="([^"]+)"/g)].map(
    match => match[1]
  )
  assert.deepEqual(keys, ['projects', 'autofight', 'walking'])
})

test('行走页三个分组都是默认折叠的 details，不再使用固定展开的 section', () => {
  const source = readFileSync(
    resolve(here, '../src/features/user/GroupWalkingSettings.vue'),
    'utf8'
  )
  const template = source.slice(source.indexOf('<template>'))
  assert.ok(!template.includes('<section class="bettergi-walking-section"'))
  const details = [
    ...template.matchAll(
      /<details\b([^>]*)>[\s\S]*?<summary\b[^>]*>([\s\S]*?)<\/summary>/g
    ),
  ]
  assert.equal(details.length, 3)
  for (const [whole, attributes, summary] of details) {
    assert.ok(whole.includes('bettergi-walking-section'))
    assert.ok(
      attributes.includes('bettergi-autofight-option-group'),
      '折叠样式沿用原生 CardExpander 风格的公共样式'
    )
    assert.ok(!/\bopen\b/.test(attributes), '三个分组默认折叠')
    assert.ok(summary.includes('bettergi-autofight-option-title'))
  }
  assert.deepEqual(
    details.map(([, , summary]) =>
      summary.match(/t\('(bettergiWalkingSection[A-Za-z]+)'\)/)?.[1]
    ),
    [
      'bettergiWalkingSectionBasics',
      'bettergiWalkingSectionTeam',
      'bettergiWalkingSectionTravel',
    ]
  )
})
