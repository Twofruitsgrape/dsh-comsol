import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath, pathToFileURL } from 'node:url'

import * as plugin from '../index.js'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

function captureProvider () {
  let factory
  plugin.apply({
    skills: { registerProvider (create) { factory = create } },
    logger: { warn () {} },
  })
  return factory()
}

test('provider exposes a valid bundled skill candidate', async () => {
  const provider = captureProvider()
  const rows = await provider.list()
  assert.equal(rows.length, 1)
  assert.equal(provider.name, 'dsh-comsol')
  assert.deepEqual(plugin.inject, ['skills'])
  const [row] = rows
  assert.equal(row.name, 'comsol-dsh')
  assert.equal(row.provider, 'dsh-comsol')
  assert.equal(row.source, 'bundled')
  assert.equal(row.rank, 600)
  assert.equal(Number.isFinite(row.rank), true)
  assert.equal(row.resourceBase.kind, 'directory')
  assert.equal(row.resourceBase.path, path.join(ROOT, 'assets', 'comsol-dsh') + path.sep)
})

test('provider loads the complete SKILL.md body', async () => {
  const provider = captureProvider()
  const [candidate] = await provider.list()
  const definition = await provider.get(candidate)
  assert.equal(definition.name, 'comsol-dsh')
  assert.equal(definition.provider, 'dsh-comsol')
  assert.ok(definition.content.startsWith('---\nname: comsol-dsh\n'))
  assert.ok(definition.content.length > 5000)
})

const dshInstall = process.env.DSH_INSTALL_DIR
const skillModule = dshInstall
  ? path.join(path.dirname(dshInstall), 'dsh-skill', 'lib', 'index.js')
  : ''
const cordisModule = dshInstall
  ? path.join(path.dirname(dshInstall), 'cordis', 'lib', 'index.js')
  : ''
const canUseInstalledRegistry = Boolean(
  process.versions.electron && skillModule && existsSync(skillModule) && existsSync(cordisModule),
)

test('installed DSH registry accepts and loads the provider', { skip: !canUseInstalledRegistry }, async () => {
  const { Context } = await import(pathToFileURL(cordisModule).href)
  const { SkillRegistry } = await import(pathToFileURL(skillModule).href)
  const ctx = new Context()
  await ctx.plugin(SkillRegistry)
  plugin.apply(ctx)
  try {
    const rows = await ctx.skills.list({})
    const row = rows.find(item => item.name === 'comsol-dsh')
    assert.ok(row, 'comsol-dsh must survive DSH candidate validation')
    assert.equal(row.provider, 'dsh-comsol')
    const loaded = await ctx.skills.get('comsol-dsh', {})
    assert.equal(loaded?.name, 'comsol-dsh')
    assert.ok(loaded.content.includes('## Hard rules'))
  } finally {
    ctx.stop?.()
  }
})
