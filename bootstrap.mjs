import { spawn, spawnSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import { createWriteStream, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const dirs = {
  database: path.join(root, 'database'),
  backend: path.join(root, 'backend'),
  mobile: path.join(root, 'mobile'),
  logs: path.join(root, '.bootstrap'),
};
const isWindows = process.platform === 'win32';
const API_PORT = Number(process.env.BRAMA_API_PORT ?? 8010);
const METRO_PORT = Number(process.env.BRAMA_METRO_PORT ?? 8081);
const DEMO_PHONE = '+380501112233';
const children = [];
let shuttingDown = false;

const paint = (code) => (text) => (process.stdout.isTTY ? `\x1b[${code}m${text}\x1b[0m` : text);
const amber = paint('33');
const green = paint('32');
const red = paint('31');
const dim = paint('2');
const bold = paint('1');

function step(title) {
  console.log(`\n${amber('●')} ${bold(title)}`);
}

function done(text) {
  console.log(`  ${green('✓')} ${text}`);
}

function warn(text) {
  console.log(`  ${amber('!')} ${text}`);
}

function stopChildren() {
  shuttingDown = true;
  for (const child of children) {
    if (child.exitCode === null) {
      child.kill();
    }
  }
}

function fail(text) {
  console.error(`\n${red('✗')} ${text}`);
  stopChildren();
  process.exit(1);
}

function run(command, args, { cwd = root, quiet = true, shell = false, env } = {}) {
  return spawnSync(command, args, {
    cwd,
    shell,
    env: env ? { ...process.env, ...env } : process.env,
    stdio: quiet ? 'pipe' : 'inherit',
    encoding: 'utf8',
  });
}

function tail(result) {
  const text = `${result.stderr ?? ''}${result.stdout ?? ''}`.trim();
  return text ? `\n${dim(text.split(/\r?\n/).slice(-12).join('\n'))}` : '';
}

function must(result, message) {
  if (result.error || result.status !== 0) {
    fail(`${message}${tail(result)}`);
  }
  return result;
}

function secret(length) {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
  return Array.from(randomBytes(length), (byte) => alphabet[byte % alphabet.length]).join('');
}

function readEnv(file) {
  return Object.fromEntries(
    readFileSync(file, 'utf8')
      .split(/\r?\n/)
      .filter((line) => /^[A-Z_][A-Z0-9_]*=/.test(line))
      .map((line) => {
        const index = line.indexOf('=');
        return [line.slice(0, index), line.slice(index + 1)];
      }),
  );
}

function writeEnv(file, values) {
  const body = Object.entries(values)
    .map(([key, value]) => `${key}=${value}`)
    .join('\n');
  writeFileSync(file, `${body}\n`, 'utf8');
}

function fileHash(...files) {
  const hash = createHash('sha256');
  for (const file of files) {
    hash.update(readFileSync(file));
  }
  return hash.digest('hex');
}

function upToDate(marker, hash) {
  return existsSync(marker) && readFileSync(marker, 'utf8') === hash;
}

function portFree(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once('error', () => resolve(false));
    server.once('listening', () => server.close(() => resolve(true)));
    server.listen(port, '0.0.0.0');
  });
}

function checkNode() {
  const major = Number(process.versions.node.split('.')[0]);
  if (major < 20) {
    fail(`Потрібен Node.js 20 або новіший, зараз ${process.versions.node}: https://nodejs.org`);
  }
  done(`Node.js ${process.versions.node}`);
}

function dockerServerVersion() {
  return run('docker', ['version', '--format', '{{.Server.Version}}']);
}

function dockerDesktopPath() {
  const located = run('where', ['docker']);
  const cli = (located.stdout ?? '').split(/\r?\n/)[0]?.trim();
  const candidates = [
    cli ? path.join(path.dirname(cli), '..', '..', 'Docker Desktop.exe') : null,
    path.join(process.env.ProgramFiles ?? 'C:\\Program Files', 'Docker', 'Docker', 'Docker Desktop.exe'),
    path.join(process.env.LOCALAPPDATA ?? '', 'Programs', 'DockerDesktop', 'Docker Desktop.exe'),
  ].filter(Boolean);
  return candidates.find((candidate) => existsSync(candidate)) ?? null;
}

function launchDockerDesktop() {
  if (process.platform === 'darwin') {
    return run('open', ['-a', 'Docker']).status === 0;
  }
  if (!isWindows) {
    return false;
  }
  const executable = dockerDesktopPath();
  if (!executable) {
    return false;
  }
  spawn(executable, [], { detached: true, stdio: 'ignore' }).unref();
  return true;
}

async function checkDocker() {
  let result = dockerServerVersion();
  if (result.error) {
    fail('Docker не знайдено. Встановіть Docker Desktop: https://www.docker.com/products/docker-desktop');
  }
  if (result.status !== 0) {
    if (!launchDockerDesktop()) {
      fail('Docker не запущений. Відкрийте Docker Desktop, дочекайтесь старту і запустіть ще раз');
    }
    console.log(dim('  Docker Desktop був вимкнений, запускаю його, це до двох хвилин'));
    for (let attempt = 0; attempt < 90 && result.status !== 0; attempt += 1) {
      await sleep(2000);
      result = dockerServerVersion();
    }
    if (result.status !== 0) {
      fail('Docker Desktop не запустився за 3 хвилини. Відкрийте його вручну і запустіть ще раз');
    }
  }
  done(`Docker ${result.stdout.trim()}`);
}

function findPython() {
  const candidates = isWindows
    ? [['py', ['-3']], ['python', []]]
    : [['python3', []], ['python', []]];
  for (const [command, prefix] of candidates) {
    const probe = run(command, [...prefix, '-c', 'import sys; print("%d.%d" % sys.version_info[:2])']);
    if (probe.status !== 0) {
      continue;
    }
    const version = probe.stdout.trim();
    const [major, minor] = version.split('.').map(Number);
    if (major === 3 && minor >= 12) {
      done(`Python ${version}`);
      return { command, prefix };
    }
  }
  fail('Потрібен Python 3.12 або новіший: https://www.python.org/downloads/');
}

function ensureDatabaseEnv() {
  const file = path.join(dirs.database, '.env');
  if (existsSync(file)) {
    done('database/.env уже є');
    return readEnv(file);
  }
  const values = readEnv(path.join(dirs.database, '.env.example'));
  for (const key of Object.keys(values)) {
    if (values[key] === 'change_me') {
      values[key] = secret(key.startsWith('SEED_') ? 16 : 24);
    }
  }
  writeEnv(file, values);
  done('створено database/.env з випадковими паролями');
  return values;
}

function ensureBackendEnv(db) {
  const file = path.join(dirs.backend, '.env');
  if (existsSync(file)) {
    done('backend/.env уже є');
    return;
  }
  const port = db.DB_PORT ?? '5434';
  const superuser = db.POSTGRES_USER ?? 'postgres';
  const url = (user, password, name) =>
    `postgresql+asyncpg://${user}:${encodeURIComponent(password)}@127.0.0.1:${port}/${name}`;
  writeEnv(file, {
    ENVIRONMENT: 'development',
    CLIENTS_DATABASE_URL: url('clients_api', db.CLIENTS_API_PASSWORD, 'parking_clients'),
    ADMIN_CLIENTS_DATABASE_URL: url('admin_api', db.ADMIN_API_PASSWORD, 'parking_clients'),
    ADMINS_DATABASE_URL: url('admin_api', db.ADMIN_API_PASSWORD, 'parking_admins'),
    CLIENT_JWT_SECRET: secret(48),
    ADMIN_JWT_SECRET: secret(48),
    CORS_ORIGINS: `["http://localhost:${METRO_PORT}"]`,
    TEST_CLIENTS_DATABASE_URL: url(superuser, db.POSTGRES_PASSWORD, 'parking_clients'),
    TEST_ADMINS_DATABASE_URL: url(superuser, db.POSTGRES_PASSWORD, 'parking_admins'),
  });
  done('створено backend/.env');
}

function lanAddress() {
  if (process.env.BRAMA_HOST) {
    return { name: 'BRAMA_HOST', address: process.env.BRAMA_HOST };
  }
  const virtual = /vEthernet|WSL|Hyper-V|Docker|VirtualBox|VMware|Loopback|Bluetooth|utun|awdl|llw|bridge|br-|veth|tailscale|zerotier/i;
  const physical = /wi-?fi|wlan|wireless|беспроводн|бездротов|^en\d|^eth\d|ethernet/i;
  const candidates = Object.entries(os.networkInterfaces())
    .flatMap(([name, entries]) =>
      (entries ?? [])
        .filter((entry) => entry.family === 'IPv4' && !entry.internal && !entry.address.startsWith('169.254.'))
        .map((entry) => ({ name, address: entry.address })),
    )
    .filter((candidate) => !virtual.test(candidate.name));
  const pick = candidates.find((candidate) => physical.test(candidate.name)) ?? candidates[0];
  if (!pick) {
    fail('Не знайдено підключення до мережі. Підключіть комп до тієї ж Wi-Fi, що й телефон');
  }
  return pick;
}

function writeMobileEnv(address) {
  writeFileSync(path.join(dirs.mobile, '.env'), `EXPO_PUBLIC_API_URL=http://${address}:${API_PORT}\n`, 'utf8');
}

function warnPublicNetwork() {
  if (!isWindows) {
    return;
  }
  const result = run('powershell', [
    '-NoProfile',
    '-NonInteractive',
    '-Command',
    "Get-NetConnectionProfile | Where-Object NetworkCategory -eq 'Public' | Select-Object -ExpandProperty InterfaceAlias",
  ]);
  const names = (result.stdout ?? '').trim().split(/\r?\n/).filter(Boolean);
  if (names.length > 0) {
    warn(
      `Мережа «${names.join(', ')}» у Windows позначена як публічна, і брандмауер може не пустити телефон. ` +
        'Перемкніть її: Параметри → Мережа та Інтернет → Wi-Fi → Приватна мережа',
    );
  }
}

function startDatabase() {
  must(run('docker', ['compose', 'up', '-d'], { cwd: dirs.database }), 'Не вдалося запустити базу в Docker');
  const waited = run('docker', ['compose', 'wait', 'migrate'], { cwd: dirs.database });
  const logs = run('docker', ['compose', 'logs', 'migrate', '--no-log-prefix'], { cwd: dirs.database });
  const runs = (logs.stdout ?? '').split('database setup complete');
  if (waited.status !== 0 || runs.length < 2) {
    fail(`Не вдалося підготувати базу${tail(logs)}`);
  }
  const lastRun = runs[runs.length - 2] ?? '';
  const applied = lastRun.split(/\r?\n/).filter((line) => /applying|seeding/.test(line));
  done(applied.length > 0 ? `база запущена, нове: ${applied.length}` : 'база запущена, міграції актуальні');
}

function ensureBackend(python) {
  const venvPython = isWindows
    ? path.join(dirs.backend, '.venv', 'Scripts', 'python.exe')
    : path.join(dirs.backend, '.venv', 'bin', 'python');
  if (!existsSync(venvPython)) {
    must(
      run(python.command, [...python.prefix, '-m', 'venv', '.venv'], { cwd: dirs.backend }),
      'Не вдалося створити віртуальне середовище Python',
    );
  }
  const marker = path.join(dirs.backend, '.venv', '.requirements.sha256');
  const hash = fileHash(path.join(dirs.backend, 'requirements.txt'));
  if (!upToDate(marker, hash)) {
    console.log(dim('  ставлю пакети Python, перший раз це кілька хвилин'));
    must(
      run(venvPython, ['-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', 'requirements.txt'], {
        cwd: dirs.backend,
      }),
      'Не вдалося встановити пакети Python',
    );
    writeFileSync(marker, hash);
  }
  done('пакети бекенду на місці');
  return venvPython;
}

async function startApi(venvPython) {
  if (!(await portFree(API_PORT))) {
    fail(`Порт ${API_PORT} уже зайнятий. Мабуть, бекенд запущений в іншому вікні: закрийте його і спробуйте ще раз`);
  }
  mkdirSync(dirs.logs, { recursive: true });
  const logFile = path.join(dirs.logs, 'api.log');
  const log = createWriteStream(logFile, { flags: 'w' });
  const child = spawn(
    venvPython,
    ['-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', String(API_PORT)],
    { cwd: dirs.backend, stdio: ['ignore', 'pipe', 'pipe'] },
  );
  children.push(child);
  child.stdout.pipe(log);
  child.stderr.pipe(log);
  child.once('exit', (code) => {
    if (!shuttingDown) {
      console.error(red(`\n[api] бекенд зупинився (код ${code}). Подробиці: .bootstrap/api.log`));
    }
  });
  for (let attempt = 0; attempt < 60; attempt += 1) {
    if (child.exitCode !== null) {
      fail(`Бекенд не запустився${tail({ stdout: existsSync(logFile) ? readFileSync(logFile, 'utf8') : '' })}`);
    }
    try {
      const response = await fetch(`http://127.0.0.1:${API_PORT}/health`);
      if (response.ok) {
        done(`API працює на порту ${API_PORT}, лог у .bootstrap/api.log`);
        return;
      }
    } catch {
      await sleep(500);
      continue;
    }
    await sleep(500);
  }
  fail('Бекенд не відповів за 30 секунд. Подробиці: .bootstrap/api.log');
}

function ensureMobile() {
  const marker = path.join(dirs.mobile, 'node_modules', '.package-lock.sha256');
  const hash = fileHash(path.join(dirs.mobile, 'package-lock.json'));
  if (!upToDate(marker, hash)) {
    console.log(dim('  ставлю пакети додатку, перший раз це кілька хвилин'));
    must(run('npm install --no-audit --no-fund', [], { cwd: dirs.mobile, shell: true }), 'Не вдалося встановити пакети додатку');
    writeFileSync(marker, hash);
  }
  done('пакети додатку на місці');
}

function expoCli() {
  return path.join(dirs.mobile, 'node_modules', 'expo', 'bin', 'cli');
}

function expoAccount() {
  const result = run(process.execPath, [expoCli(), 'whoami'], { cwd: dirs.mobile });
  const name = (result.stdout ?? '').trim().split(/\r?\n/).pop() ?? '';
  return result.status === 0 && name && !/not logged in/i.test(name) ? name : null;
}

function openUrl(url) {
  const [command, args] = isWindows
    ? ['rundll32', ['url.dll,FileProtocolHandler', url]]
    : process.platform === 'darwin'
      ? ['open', [url]]
      : ['xdg-open', [url]];
  spawn(command, args, { detached: true, stdio: 'ignore' }).unref();
}

function browserLogin() {
  return new Promise((resolve) => {
    const child = spawn(process.execPath, [expoCli(), 'login', '--browser'], {
      cwd: dirs.mobile,
      env: { ...process.env, BROWSER: 'none' },
      stdio: ['inherit', 'pipe', 'pipe'],
    });
    let output = '';
    let opened = false;
    const relay = (target) => (chunk) => {
      const text = chunk.toString();
      target.write(dim(text));
      output += text;
      const match = /https:\/\/expo\.dev\/login\S+/.exec(output);
      if (!opened && match) {
        opened = true;
        openUrl(match[0]);
      }
    };
    child.stdout.on('data', relay(process.stdout));
    child.stderr.on('data', relay(process.stderr));
    child.once('exit', () => resolve(expoAccount()));
  });
}

async function ensureExpoLogin() {
  let account = expoAccount();
  if (!account) {
    warn('Expo Go на iPhone відкриває проєкт, тільки коли і там, і тут вхід в один акаунт Expo');
    console.log(dim('  зараз відкриється браузер: увійдіть тим самим акаунтом, що в Expo Go на телефоні'));
    account = await browserLogin();
    if (!account) {
      fail('Вхід в Expo не відбувся. Запустіть ще раз або виконайте в папці mobile: npx expo login --no-browser');
    }
  }
  done(`акаунт Expo: ${account}, в Expo Go на iPhone має бути той самий`);
}

function startExpo(address) {
  const child = spawn(process.execPath, [expoCli(), 'start', '--lan', '--port', String(METRO_PORT)], {
    cwd: dirs.mobile,
    stdio: 'inherit',
    env: { ...process.env, REACT_NATIVE_PACKAGER_HOSTNAME: address },
  });
  children.push(child);
  child.once('exit', (code) => {
    stopChildren();
    process.exit(code ?? 0);
  });
}

function stopAll() {
  step('Зупиняю базу даних');
  must(run('docker', ['compose', 'stop'], { cwd: dirs.database }), 'Не вдалося зупинити базу');
  done('база зупинена, дані збережені');
}

async function main() {
  if (process.argv[2] === 'stop') {
    stopAll();
    return;
  }

  console.log(`\n${amber(bold('Брама'))} ${dim('· збираю і запускаю проєкт')}`);

  step('Перевіряю інструменти');
  checkNode();
  await checkDocker();
  const python = findPython();

  step('Готую налаштування');
  const db = ensureDatabaseEnv();
  ensureBackendEnv(db);
  const lan = lanAddress();
  writeMobileEnv(lan.address);
  done(`IP компа в мережі: ${lan.address} (${lan.name})`);
  warnPublicNetwork();

  step('Запускаю базу даних');
  startDatabase();

  step('Запускаю бекенд');
  const venvPython = ensureBackend(python);
  await startApi(venvPython);

  step('Готую мобільний додаток');
  ensureMobile();
  await ensureExpoLogin();

  console.log(`
${amber('●')} ${bold('Майже все. Як відкрити на iPhone:')}
  1. Встановіть Expo Go з App Store, увійдіть у той самий акаунт Expo, телефон у тій самій Wi-Fi
  2. Наведіть камеру iPhone на QR-код нижче і відкрийте в Expo Go
  3. Демо-вхід: ${bold(DEMO_PHONE)}, пароль: значення SEED_CLIENT_PASSWORD у database/.env

  API і документація: http://${lan.address}:${API_PORT}/docs
  Зупинити: Ctrl+C. Базу потім можна вимкнути командою: node bootstrap.mjs stop
`);
  startExpo(lan.address);
}

process.on('SIGINT', () => {
  stopChildren();
  process.exit(0);
});
process.on('SIGTERM', () => {
  stopChildren();
  process.exit(0);
});

main().catch((error) => fail(error instanceof Error ? error.message : String(error)));
