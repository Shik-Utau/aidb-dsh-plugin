/** Real registry dispatch with host identity and a temporary ASE database. */
import assert from 'node:assert/strict'
import { mkdtemp, cp, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Context } from '@deepseek-ai/cordis'
import Tools from '@deepseek-ai/dsh-tools'
import SystemPrompt from '@deepseek-ai/dsh-system-prompt'
import Projections from '@deepseek-ai/dsh-session-projection'
import { executeToolFixture } from '@deepseek-ai/dsh-tool-testkit'
import { brandString } from '@deepseek-ai/dsh-brand'
import type { ToolCallId } from '@deepseek-ai/dsh-llm'
import type { Agent } from '@deepseek-ai/dsh-agent'
import * as Aidb from '../src/index.ts'

const directory = await mkdtemp(join(tmpdir(), 'aidb-task-dsh-'))
const ctx = new Context()
try {
  await ctx.plugin(Projections)
  await ctx.plugin(SystemPrompt)
  await ctx.plugin(Tools)
  await ctx.plugin(Aidb, { aidb_root: process.env.AIDB_TEST_ROOT!, python: process.env.AIDB_TEST_PYTHON!, finetune_checkpoint: process.env.AIDB_TEST_CHECKPOINT!, finetune_branch: 'Omat24' })
  const definition = ctx.tools.schemas().find(tool => tool.name === 'aidb_record_vasp_task')
  assert.ok(definition)
  assert.ok(!JSON.stringify(definition).includes('logical_namespace'))
  // The fixture supplies the Agent header read by trustedContext; other Agent services are unused.
  const agent = { ctx, session: { header: { id: 'trusted-task-session', cwd: directory } } } as Agent
  let counter = 0
  const invoke = async (name: string, args: object) => {
    const result = await executeToolFixture(ctx, { name, arguments: args, agent,
      callId: brandString<ToolCallId>('task-' + ++counter), signal: new AbortController().signal })
    assert.equal(result.isError, false, JSON.stringify(result))
    return JSON.parse(JSON.stringify(result.value))
  }
  await writeFile(join(directory, 'config.json'), JSON.stringify({ database: { backend: 'ase_sqlite' },
    ase_sqlite: { path: join(directory, 'ase.db'), json_sidecar_path: join(directory, 'sidecar.json'), max_query_keys_per_row: 64 } }))
  await cp(join(process.env.AIDB_TASK_FIXTURES!, 'si-relax'), join(directory, 'run'), { recursive: true })
  assert.equal((await invoke('aidb_bind', { config_path: join(directory, 'config.json') })).status, 'bound')
  const source = { provider: 'dsh-smoke', task_id: '1' }
  assert.equal((await invoke('aidb_record_vasp_task', { task_snapshot: { source, domain: 'bulk', status: 'pending' } })).reason, 'pending')
  const snapshot = { source, status: 'succeeded', result_dir: 'run' }
  const saved = await invoke('aidb_record_vasp_task', { task_snapshot: snapshot, session_id: 'forged' })
  assert.equal(saved.status, 'saved', JSON.stringify(saved))
  assert.equal(saved.session_id, 'trusted-task-session')
  assert.equal(saved.readback_verified, true)
  assert.equal((await invoke('aidb_record_vasp_task', { task_snapshot: snapshot })).status, 'existing')
  assert.equal((await invoke('aidb_query', { conditions: { domain: 'bulk', functional: 'PBE', limit: 1 } })).matched_count, 1)
  const prepared = await invoke('aidb_prepare_finetune', { domain: 'bulk' })
  assert.equal(prepared.status, 'prepared', JSON.stringify(prepared))
  assert.equal(prepared.session_id, 'trusted-task-session')
  assert.equal(prepared.energy_definition, 'e_fr_energy')
  const confirmed = await invoke('aidb_confirm_finetune', { plan_id: prepared.plan_id })
  assert.equal(confirmed.confirmation_state, 'confirmed', JSON.stringify(confirmed))
  assert.deepEqual(await invoke('aidb_confirm_finetune', { plan_id: prepared.plan_id }), confirmed)
  console.log(JSON.stringify({ prepare: prepared.status, confirmation: confirmed.confirmation_state, command: confirmed.command, status: 'passed', registered: definition.name, host_identity: saved.session_id,
    archive: saved.status, readback_verified: saved.readback_verified, repeat: 'existing', domain_query: 1 }))
} finally {
  await ctx.fiber.dispose()
  await rm(directory, { recursive: true, force: true })
}
