// Starts the real API on a new, temporary database with the demo organization, for the browser tests only.
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, rmSync } from 'node:fs'
import path from 'node:path'

const cwd = path.resolve(import.meta.dirname, '../../buildsure-api')
const python = [process.env.BUILDSURE_PYTHON, path.join(cwd, '.venv/Scripts/python.exe'), path.join(cwd, '.venv/bin/python')].find((p) => p && existsSync(p))
if (!python) throw new Error('Set up buildsure-api first, or set BUILDSURE_PYTHON to its Python.')
// Cleared at the start, because the test runner may stop this process before it can clean up.
const dir = path.resolve(import.meta.dirname, '../test-data')
rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
mkdirSync(dir)
const [port, ui] = process.argv.slice(2)
const env = {
  ...process.env, PYTHONUNBUFFERED: '1', BUILDSURE_ENV: 'test', BUILDSURE_DATABASE_URL: `sqlite:///${path.join(dir, 'e2e.db').replaceAll('\\', '/')}`, BUILDSURE_STORAGE_DIR: path.join(dir, 'files'),
  BUILDSURE_ALLOWED_ORIGINS: JSON.stringify([ui]), BUILDSURE_PUBLIC_UI_URL: ui, BUILDSURE_JOB_POLL_SECONDS: '0.2', BUILDSURE_OLLAMA_URL: '', BUILDSURE_SMTP_HOST: '', BUILDSURE_RUN_WORKER_IN_API: 'true', BUILDSURE_MCP_ENABLED: 'true',
}
for (const command of ['migrate', 'seed-demo']) {
  const done = spawnSync(python, ['-m', 'app.cli', command], { cwd, env, stdio: 'inherit' })
  if (done.status !== 0) process.exit(done.status ?? 1)
}
const server = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--port', port, '--log-level', 'warning'], { cwd, env, stdio: 'inherit' })
const stop = () => server.kill()
process.on('SIGTERM', stop)
process.on('SIGINT', stop)
server.on('exit', (code) => process.exit(code ?? 0))
