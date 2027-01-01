import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import { useAutosaveDraft } from '../src/shared/autosaveDraft.ts'
import { createDraftGuardRegistry } from '../src/shared/draftGuards.ts'

const here = dirname(fileURLToPath(import.meta.url))
const source = name => readFileSync(resolve(here, '../src/features/user', name), 'utf8')

function deferred() {
  let resolve
  const promise = new Promise(done => {
    resolve = done
  })
  return { promise, resolve }
}

function makeDraft(overrides = {}) {
  const state = {
    active: true,
    owner: 'account-a',
    servers: {
      'account-a': { distance: 45, enabled: true },
      Default: { distance: 45, enabled: true },
    },
    loads: [],
    saves: [],
    errors: [],
    ...overrides,
  }
  const draft = useAutosaveDraft({
    delay: 5000,
    disabled: () => false,
    active: () => state.active,
    name: () => 'group-a',
    sourceName: () => 'source-a',
    report: cause => state.errors.push(cause),
    load: async (name, sourceName) => {
      state.loads.push({ name, sourceName })
      const values = { ...state.servers[state.owner] }
      return { values, owner: state.owner, raw: null }
    },
    save: async request => {
      if (state.onSave) await state.onSave(request, state)
      if (request.owner !== state.owner) throw new Error('配置来源已切换，请重新加载后再保存')
      state.saves.push(request)
      state.servers[request.owner] = {
        ...state.servers[request.owner],
        ...request.settings,
      }
      const values = { ...state.servers[request.owner] }
      return { values, owner: request.owner, raw: null }
    },
  })
  return { draft, state }
}

test('切页先完成防抖草稿再重读，500ms 内切回也不会被旧快照清掉', async () => {
  const gate = deferred()
  let gated = false
  const { draft, state } = makeDraft({
    onSave: async () => {
      if (gated) return
      gated = true
      await gate.promise
    },
  })
  assert.equal(await draft.activate(), true)
  assert.equal(draft.data.value.distance, 45)
  draft.update('distance', 60)
  // 还在防抖窗口内：尚未发请求。
  assert.equal(state.saves.length, 0)

  state.active = false
  const leaving = draft.deactivate() // 离开页签立即冲刷，不等 500ms
  assert.equal(state.saves.length, 0) // 保存正在等待 gate
  state.active = true
  const entering = draft.activate() // 重读必须先等同一笔旧草稿写完
  await Promise.resolve()
  assert.equal(state.loads.length, 1)
  gate.resolve()
  assert.deepEqual(await Promise.all([leaving, entering]), [true, true])
  assert.equal(state.loads.length, 2)
  assert.equal(state.saves.length, 1)
  assert.deepEqual(state.saves[0], {
    name: 'group-a',
    sourceName: 'source-a',
    settings: { distance: 60 },
    owner: 'account-a',
  })
  assert.equal(draft.data.value.distance, 60)
  assert.equal(state.errors.length, 0)
})

test('在途保存期间新增的编辑会继续串行冲刷，不被响应覆盖或遗留成未保存', async () => {
  let firstStarted = deferred()
  const firstGate = deferred()
  let saves = 0
  const { draft, state } = makeDraft({
    onSave: async () => {
      saves++
      if (saves === 1) {
        firstStarted.resolve()
        await firstGate.promise
      }
    },
  })
  await draft.activate()
  draft.update('distance', 60)
  const flushing = draft.flush()
  await firstStarted.promise
  // 第一笔仍在途时继续编辑；最后必须再发第二笔，且最终回显不能倒退。
  draft.update('enabled', false)
  firstGate.resolve()
  assert.equal(await flushing, true)
  assert.equal(state.saves.length, 2)
  assert.deepEqual(state.saves[0].settings, { distance: 60 })
  assert.deepEqual(state.saves[1].settings, { enabled: false })
  assert.equal(draft.data.value.distance, 60)
  assert.equal(draft.data.value.enabled, false)
  assert.deepEqual(state.servers['account-a'], { distance: 60, enabled: false })
  assert.equal(await draft.flush(), true)
  assert.equal(state.saves.length, 2)
})

test('保存始终携带读取时的 owner；来源已切换时拒绝写入而不是错投共享配置', async () => {
  const { draft, state } = makeDraft()
  await draft.activate()
  draft.update('distance', 60)
  // 模拟前端尚未收到切换结果：读取属于 account-a，但服务端当前来源已是共享 Default。
  state.owner = 'Default'
  assert.equal(await draft.flush(), false)
  assert.equal(state.errors.length, 1)
  assert.match(String(state.errors[0]), /配置来源已切换/)
  assert.equal(state.saves.length, 0)
  assert.equal(state.servers['account-a'].distance, 45)
  assert.equal(state.servers.Default.distance, 45)
  // 失败保留草稿，不会把界面回滚成加载时的旧值；按原归属重试仍可保存。
  assert.equal(draft.data.value.distance, 60)
  assert.equal(draft.loaded.value, true)
  state.owner = 'account-a'
  assert.equal(await draft.flush(), true)
  assert.equal(state.saves.length, 1)
  assert.equal(state.saves[0].owner, 'account-a')
  assert.equal(state.servers['account-a'].distance, 60)
  assert.equal(state.servers.Default.distance, 45)
})

test('显式放弃会清掉待写草稿，卸载补交不会再发请求', async () => {
  const { draft, state } = makeDraft()
  await draft.activate()
  draft.update('distance', 70)
  draft.discard()
  assert.equal(await draft.flush(), true)
  assert.equal(state.saves.length, 0)
  assert.equal(state.servers['account-a'].distance, 45)
})

test('页面守卫注册表等待所有草稿；任一失败即阻止切换，并支持注销和明确放弃', async () => {
  const registry = createDraftGuardRegistry()
  const first = deferred()
  let firstDone = false
  let discarded = 0
  const unregisterFirst = registry.register({
    flush: () => first.promise.then(value => ((firstDone = true), value)),
    discard: () => discarded++,
  })
  const unregisterSecond = registry.register({
    flush: async () => true,
    discard: () => discarded++,
  })
  assert.equal(registry.size, 2)
  let flushed = false
  const waiting = registry.flush().then(value => ((flushed = true), value))
  await Promise.resolve()
  assert.equal(flushed, false)
  assert.equal(firstDone, false)
  first.resolve(true)
  assert.equal(await waiting, true)
  assert.equal(firstDone, true)

  unregisterFirst()
  unregisterFirst() // 幂等
  assert.equal(registry.size, 1)
  unregisterSecond()
  assert.equal(registry.size, 0)
  assert.equal(await registry.flush(), true)

  registry.register({ flush: async () => false, discard: () => discarded++ })
  assert.equal(await registry.flush(), false)
  registry.discard()
  assert.equal(discarded, 1)
})

test('自定义组草稿接入来源切换、切行、离页守卫，并按来源重建编辑器', () => {
  for (const name of ['GroupWalkingSettings.vue', 'GroupAutoFightAdvanced.vue']) {
    const component = source(name)
    assert.match(component, /useAutosaveDraft</, `${name} 使用统一草稿队列`)
    assert.match(component, /registerDraftGuard\?\.\(/, `${name} 注册页面守卫`)
    assert.match(component, /owner:\s*request\.owner/, `${name} 保存绑定读取时 owner`)
    assert.match(component, /unregisterDraftGuard\?\.\(\)/, `${name} 卸载注销守卫`)
    assert.ok(!component.includes('saveNow('), `${name} 不再使用会丢草稿的旧保存入口`)
  }
  const walking = source('GroupWalkingSettings.vue')
  assert.match(walking, /revision:\s*view\.value\?\.revision/)
  assert.match(walking, /request\.settings/)
  assert.match(walking, /sourceName:\s*request\.sourceName/)

  const panel = source('UserPanel.vue')
  assert.match(panel, /registerDraftGuard:\s*guard\s*=>\s*draftGuards\.register\(guard\)/)
  assert.ok(
    [...panel.matchAll(/draftGuards\.flush\(\)/g)].length >= 3,
    '来源切换、切行、离页三条入口都冲刷自定义组草稿'
  )
  assert.match(panel, /settings\.discardPending\(\)\s*\n\s*draftGuards\.discard\(\)/)
  // 旧队列预览已移除；两段自由流程复用同一个卡片组件与 ProjectEditor，
  // 仍须按行/账号/实例重建编辑器，否则切换流程/账号会残留上一份草稿。
  const flows = source('FlowSettings.vue')
  assert.equal([...flows.matchAll(/<FreeFlowCard/g)].length, 2)
  const freeCard = source('FreeFlowCard.vue')
  assert.match(freeCard, /<GroupProjects/)
  assert.match(freeCard, /:key="`free:\$\{selectedFreeRow\.uid\}:\$\{freeInstance\(selectedFree\)\}:\$\{accountKey\}`"/)
})
