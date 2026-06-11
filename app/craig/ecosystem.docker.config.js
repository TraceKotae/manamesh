// app/craig — single pm2-runtime process file for the four upstream apps.
// Values mirror each app's own ecosystem.config.js at the pinned ref (which
// upstream's install.sh pm2-starts one by one); deltas, both deliberate:
//   - NODE_ENV=production everywhere (upstream's files default to development
//     unless pm2 is invoked with --env production, which install.sh never does)
//   - download instances 8 -> 2 (upstream runs craig.horse at public scale;
//     this estate serves ~8 users — the GitLab puma=1 sizing precedent)
module.exports = {
  apps: [
    {
      name: 'bot',
      cwd: '/app/apps/bot',
      script: 'dist/sharding/index.js',
      wait_ready: true,
      kill_timeout: 3000,
      env: { NODE_ENV: 'production' }
    },
    {
      name: 'dashboard',
      cwd: '/app/apps/dashboard',
      script: 'npm',
      args: 'start',
      env: { NODE_ENV: 'production' }
    },
    {
      name: 'download',
      cwd: '/app/apps/download',
      script: 'dist/index.js',
      instances: 2,
      exec_mode: 'cluster',
      wait_ready: true,
      listen_timeout: 10000,
      kill_timeout: 3000,
      env: { NODE_ENV: 'production' }
    },
    {
      name: 'tasks',
      cwd: '/app/apps/tasks',
      script: 'dist/index.js',
      wait_ready: true,
      kill_timeout: 3000,
      env: { NODE_ENV: 'production' }
    }
  ]
};
