// Jalankan: pm2 startOrReload ecosystem.config.js --update-env && pm2 save
// Semua nilai env di sini opsional; tanpa env pun server memakai bawaan yang sama.
module.exports = {
  apps: [
    {
      name: 'platdetection',
      script: './plat-detection',
      cwd: __dirname,
      interpreter: 'none',
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: '500M',
      kill_timeout: 8000,
      env: {
        ADDR: ':8080',
        PYTHON_BIN: `${__dirname}/../backend-python/.venv/bin/python`,
        ENGINE_SCRIPT: `${__dirname}/../backend-python/worker.py`,
        ENGINE_THREADS: '2',
        ENGINE_QUEUE: '8',
        YOLO_TIMEOUT_SECONDS: '45',
        MAX_UPLOAD_MB: '15'
      }
    }
  ]
};
