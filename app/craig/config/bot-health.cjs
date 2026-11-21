// app/craig/config/bot-health.cjs — the bot container's health check (compose.yaml, craig-bot),
// run by the image's own node: is the bot connected to Discord? (Daniel, 2026-11-21: "keep it in
// docker, so b)" — [[craig-bot-row]].)
//
// It asks the bot itself. Upstream's bot runs a control API when BOT_CONTROL_PORT is set, on
// 127.0.0.1 unless told otherwise (apps/bot/src/sharding/modules/control.ts at a5a6de69), and
// `GET /shards` answers for every shard: the manager's `ready` (false from a disconnect, a
// reconnect, a resume or an error until the next ready) and the shard's own Discord `status`
// ("ready" once its session runs; an `error` when the shard could not be asked at all). Healthy
// means every shard Discord asked for is spawned, ready and reports "ready". Anything else —
// the API not answering, not JSON, no shards, one shard down — is a failure, and the one line
// this prints says which: docker keeps it in `docker inspect craig-bot` (.State.Health.Log).
//
// Docker marks the container unhealthy after `retries` failures in a row, and msa2's container
// check turns hosts_msa2 red naming `craig-bot-unhealthy` (hosts/msa2/container-health-check.nix).
// What it cannot see: a bot container that is stopped (docker runs no check then), and a shard
// that says "ready" while Discord sends it nothing.
//
// checks.craig-bot-health (app/craig/bot-health-check.nix) fires every verdict against a
// stand-in for the control API. Node 18 or later (fetch, AbortSignal.timeout); the image runs 24.
'use strict';

const port = process.env.BOT_CONTROL_PORT;
const timeoutMs = Number(process.env.BOT_HEALTH_TIMEOUT_MS || 5000);

function done(healthy, line) {
  process.stdout.write(`${line}\n`);
  process.exit(healthy ? 0 : 1);
}

function describe(shard) {
  if (!shard || typeof shard !== 'object') return 'unreadable';
  return String(shard.error || shard.status || shard.managerStatus || 'unknown');
}

if (!port) done(false, 'BOT_CONTROL_PORT is not set: the control API is off, nothing to ask');

fetch(`http://127.0.0.1:${port}/shards`, { signal: AbortSignal.timeout(timeoutMs) })
  .then(async (res) => {
    if (res.status !== 200) return done(false, `control API answered HTTP ${res.status}`);
    let body;
    try {
      body = await res.json();
    } catch {
      return done(false, 'control API answered something that is not JSON');
    }
    const shards = body && Array.isArray(body.shards) ? body.shards : null;
    if (!shards) return done(false, 'control API answered without a shard list');
    const total = Number.isInteger(body.total) ? body.total : shards.length;
    if (total < 1 || shards.length === 0) return done(false, 'no shards');
    if (shards.length < total) return done(false, `${shards.length} of ${total} shards spawned`);
    const down = shards.filter((s) => !(s && s.ready === true && s.status === 'ready'));
    if (down.length) return done(false, down.map((s) => `shard ${s && s.id}: ${describe(s)}`).join('; '));
    return done(true, `${shards.length} shard(s) connected to Discord`);
  })
  .catch((e) => done(false, `control API unread: ${(e && e.cause && e.cause.code) || (e && e.name) || e}`));
