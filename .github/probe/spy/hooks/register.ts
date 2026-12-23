import type { Register } from 'claude-code'

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const out: unknown[] = []
    const plan = JSON.parse(String(await $.fs.read(`${$.plugin.root}/plan.json`))) as Record<string, unknown>[]
    out.push({ info: await $.session.info(), root: await $.session.root(), plugin: $.plugin.root, py: await $.env.get('DEID_GUARD_PYTHON') })
    for (const step of plan) {
      try {
        if (step.run) {
          const r = await $.process.run(step.run as string[], (step.init ?? {}) as never)
          out.push({ step, exit: r.exitCode, stdout: r.stdout.slice(0, 1500), stderr: r.stderr.slice(0, 600) })
        } else if (step.stat) {
          out.push({ step, stat: await $.fs.stat(String(step.stat), { resolve: true }), exists: await $.fs.exists(String(step.stat)) })
        }
      } catch (err) {
        out.push({ step, threw: String((err as Error)?.message ?? err).slice(0, 600) })
      }
    }
    await $.fs.write(`${$.plugin.root}/out.json`, JSON.stringify(out, null, 1))
    return next(e)
  })
}
