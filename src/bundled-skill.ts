import { readFileSync } from 'node:fs'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { SkillRegistration } from '@deepseek-ai/dsh-skill'

/** Load the packaged skill and its relative-resource base for this plugin activation. */
export function bundledSkill(): SkillRegistration {
  const path = fileURLToPath(new URL('../skills/ai-ready-db/SKILL.md', import.meta.url))
  const raw = readFileSync(path, 'utf8')
  const parsed = /^---\r?\nname: ai-ready-db\r?\ndescription: ([^\r\n]+)\r?\n---\r?\n/.exec(raw)
  if (!parsed) throw new Error('Invalid frontmatter in the bundled ai-ready-db skill')
  return {
    name: 'ai-ready-db',
    description: parsed[1],
    source: 'runtime',
    provider: 'aidb',
    path,
    content: raw.slice(parsed[0].length).trimStart(),
    resourceBase: { kind: 'directory', path: dirname(path) },
  }
}
