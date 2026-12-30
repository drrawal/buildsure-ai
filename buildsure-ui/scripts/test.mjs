// Windows terminals may report this folder as "c:\..." while Node reports "C:\...". Vitest then loads twice and
// finds no tests, so it is started from the one real spelling of the path.
import { spawnSync } from 'node:child_process'
import { realpathSync } from 'node:fs'
import path from 'node:path'

const cwd = realpathSync.native(path.join(import.meta.dirname, '..'))
const { status } = spawnSync(process.execPath, [path.join(cwd, 'node_modules/vitest/vitest.mjs'), ...process.argv.slice(2)], { cwd, stdio: 'inherit' })
process.exit(status ?? 1)
