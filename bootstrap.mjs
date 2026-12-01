import { spawn, spawnSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import {
  appendFileSync,
  createWriteStream,
  existsSync,
  mkdirSync,
  readFileSync,
  renameSync,
  writeFileSync,
} from 'node:fs';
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
  anpr: path.join(root, 'anpr'),
  logs: path.join(root, '.bootstrap'),
};
const isWindows = process.platform === 'win32';
const API_PORT = Number(process.env.BRAMA_API_PORT ?? 8010);
const ANPR_PORT = Number(process.env.BRAMA_ANPR_PORT ?? 8020);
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

function run(command, args, { cwd = root, quiet = true, shell = false, env, timeout } = {}) {
  return spawnSync(command, args, {
    cwd,
    shell,
    env: env ? { ...process.env, ...env } : process.env,
    stdio: quiet ? 'pipe' : 'inherit',
    encoding: 'utf8',
    timeout,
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
      .replace(/^﻿/, '')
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
  return run('docker', ['version', '--format', '{{.Server.Version}}'], { timeout: 20000 });
}

const DOCKER_PROCESSES = ['Docker Desktop.exe', 'com.docker.*', 'docker-agent.exe'];

function dockerProcessesRunning() {
  return DOCKER_PROCESSES.some((image) => {
    const result = run('tasklist', ['/FI', `IMAGENAME eq ${image}`, '/NH']);
    return /\.exe/i.test(result.stdout ?? '');
  });
}

async function waitForDocker(seconds) {
  let result = dockerServerVersion();
  for (let waited = 0; waited < seconds && result.status !== 0; waited += 2) {
    await sleep(2000);
    result = dockerServerVersion();
  }
  return result;
}

async function stopDockerDesktop() {
  for (const image of DOCKER_PROCESSES) {
    run('taskkill', ['/F', '/T', '/IM', image]);
  }
  for (let attempt = 0; attempt < 20 && dockerProcessesRunning(); attempt += 1) {
    await sleep(1000);
  }
}

function moveStaleDockerSockets() {
  const local = process.env.LOCALAPPDATA;
  if (!local) {
    return [];
  }
  const archive = path.join(local, 'Docker', 'old_sockets');
  const stamp = new Date().toISOString().replace(/\D/g, '').slice(0, 14);
  const moved = [];
  for (const directory of [path.join(local, 'Docker', 'run'), path.join(local, 'docker-secrets-engine')]) {
    if (!existsSync(directory)) {
      continue;
    }
    try {
      mkdirSync(archive, { recursive: true });
      renameSync(directory, path.join(archive, `${path.basename(directory)}_${stamp}`));
      moved.push(path.basename(directory));
    } catch {
      warn(`не вдалося прибрати ${directory}, якщо Docker не стартує, перезавантажте ноутбук`);
    }
  }
  return moved;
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
  if (result.error?.code === 'ENOENT') {
    fail('Docker не знайдено. Встановіть Docker Desktop: https://www.docker.com/products/docker-desktop');
  }
  if (result.status !== 0 && isWindows && dockerProcessesRunning()) {
    console.log(dim('  Docker Desktop ще стартує, чекаю до хвилини'));
    result = await waitForDocker(60);
  }
  if (result.status !== 0) {
    if (isWindows) {
      await stopDockerDesktop();
      const moved = moveStaleDockerSockets();
      if (moved.length > 0) {
        console.log(dim(`  прибрав старі сокети Docker (${moved.join(', ')}), через них він падав після вимкнення ноутбука`));
      }
    }
    if (!launchDockerDesktop()) {
      fail('Docker не запущений. Відкрийте Docker Desktop, дочекайтесь старту і запустіть ще раз');
    }
    console.log(dim('  запускаю Docker Desktop, це до трьох хвилин'));
    result = await waitForDocker(180);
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

function secretFor(key) {
  if (key.endsWith('_KEY')) {
    return secret(32);
  }
  return secret(key.startsWith('SEED_') ? 16 : 24);
}

function mergeEnv(file, defaults, label) {
  const existed = existsSync(file);
  const values = existed ? readEnv(file) : {};
  const added = Object.keys(defaults).filter((key) => values[key] === undefined);
  for (const key of added) {
    values[key] = defaults[key];
  }
  if (!existed) {
    writeEnv(file, values);
  } else if (added.length > 0) {
    const current = readFileSync(file, 'utf8');
    const separator = current.length === 0 || current.endsWith('\n') ? '' : '\n';
    appendFileSync(file, `${separator}${added.map((key) => `${key}=${defaults[key]}`).join('\n')}\n`, 'utf8');
  }
  if (!existed) {
    done(`створено ${label}`);
  } else if (added.length > 0) {
    done(`${label} доповнено: ${added.join(', ')}`);
  } else {
    done(`${label} уже є`);
  }
  return values;
}

function ensureDatabaseEnv() {
  const example = readEnv(path.join(dirs.database, '.env.example'));
  const defaults = Object.fromEntries(
    Object.entries(example).map(([key, value]) => [key, value === 'change_me' ? secretFor(key) : value]),
  );
  return mergeEnv(path.join(dirs.database, '.env'), defaults, 'database/.env');
}

function ensureBackendEnv(db) {
  const port = db.DB_PORT ?? '5434';
  const superuser = db.POSTGRES_USER ?? 'postgres';
  const url = (user, password, name) =>
    `postgresql+asyncpg://${user}:${encodeURIComponent(password)}@127.0.0.1:${port}/${name}`;
  mergeEnv(
    path.join(dirs.backend, '.env'),
    {
      ENVIRONMENT: 'development',
      CLIENTS_DATABASE_URL: url('clients_api', db.CLIENTS_API_PASSWORD, 'parking_clients'),
      ADMIN_CLIENTS_DATABASE_URL: url('admin_api', db.ADMIN_API_PASSWORD, 'parking_clients'),
      ADMINS_DATABASE_URL: url('admin_api', db.ADMIN_API_PASSWORD, 'parking_admins'),
      DEVICES_DATABASE_URL: url('devices_api', db.DEVICES_API_PASSWORD, 'parking_clients'),
      CLIENT_JWT_SECRET: secret(48),
      ADMIN_JWT_SECRET: secret(48),
      CORS_ORIGINS: `["http://localhost:${METRO_PORT}"]`,
      TEST_CLIENTS_DATABASE_URL: url(superuser, db.POSTGRES_PASSWORD, 'parking_clients'),
      TEST_ADMINS_DATABASE_URL: url(superuser, db.POSTGRES_PASSWORD, 'parking_admins'),
    },
    'backend/.env',
  );
}

function ensureAnprEnv(db) {
  mergeEnv(
    path.join(dirs.anpr, '.env'),
    {
      API_URL: `http://127.0.0.1:${API_PORT}`,
      ENTRY_CAMERA_KEY: db.SEED_ENTRY_CAMERA_KEY,
      EXIT_CAMERA_KEY: db.SEED_EXIT_CAMERA_KEY,
    },
    'anpr/.env',
  );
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

function ensureVenv(directory, label, python) {
  const venvPython = isWindows
    ? path.join(directory, '.venv', 'Scripts', 'python.exe')
    : path.join(directory, '.venv', 'bin', 'python');
  if (!existsSync(venvPython)) {
    must(
      run(python.command, [...python.prefix, '-m', 'venv', '.venv'], { cwd: directory }),
      'Не вдалося створити віртуальне середовище Python',
    );
  }
  const marker = path.join(directory, '.venv', '.requirements.sha256');
  const hash = fileHash(path.join(directory, 'requirements.txt'));
  if (!upToDate(marker, hash)) {
    console.log(dim(`  ставлю пакети ${label}, перший раз це кілька хвилин`));
    must(
      run(venvPython, ['-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', 'requirements.txt'], {
        cwd: directory,
      }),
      `Не вдалося встановити пакети ${label}`,
    );
    writeFileSync(marker, hash);
  }
  done(`пакети ${label} на місці`);
  return venvPython;
}

async function startPythonService({ venvPython, cwd, host, port, logName, healthPath, label }) {
  if (!(await portFree(port))) {
    return { ok: false, message: `порт ${port} уже зайнятий, мабуть, ${label} запущений в іншому вікні` };
  }
  mkdirSync(dirs.logs, { recursive: true });
  const logFile = path.join(dirs.logs, logName);
  const log = createWriteStream(logFile, { flags: 'w' });
  const child = spawn(venvPython, ['-m', 'uvicorn', 'app.main:app', '--host', host, '--port', String(port)], {
    cwd,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  children.push(child);
  child.stdout.pipe(log);
  child.stderr.pipe(log);
  child.once('exit', (code) => {
    if (!shuttingDown) {
      console.error(red(`\n[${label}] зупинився (код ${code}). Подробиці: .bootstrap/${logName}`));
    }
  });
  for (let attempt = 0; attempt < 60; attempt += 1) {
    if (child.exitCode !== null) {
      return {
        ok: false,
        message: `${label} не запустився${tail({ stdout: existsSync(logFile) ? readFileSync(logFile, 'utf8') : '' })}`,
      };
    }
    try {
      const response = await fetch(`http://127.0.0.1:${port}${healthPath}`);
      if (response.ok) {
        return { ok: true, message: `${label} працює на порту ${port}, лог у .bootstrap/${logName}` };
      }
    } catch {
      await sleep(500);
      continue;
    }
    await sleep(500);
  }
  return { ok: false, message: `${label} не відповів за 30 секунд. Подробиці: .bootstrap/${logName}` };
}

async function startApi(venvPython) {
  const result = await startPythonService({
    venvPython,
    cwd: dirs.backend,
    host: '0.0.0.0',
    port: API_PORT,
    logName: 'api.log',
    healthPath: '/health',
    label: 'API',
  });
  if (!result.ok) {
    fail(result.message);
  }
  done(result.message);
  await reportGate();
}

async function gateStatus() {
  let gate = 'auto:simulated';
  for (let attempt = 0; attempt < 12; attempt += 1) {
    const response = await fetch(`http://127.0.0.1:${API_PORT}/health`);
    gate = (await response.json()).gate_controller ?? 'auto:simulated';
    if (!gate.endsWith(':checking')) {
      break;
    }
    await sleep(500);
  }
  return gate;
}

async function reportGate() {
  let gate;
  try {
    gate = await gateStatus();
  } catch {
    warn('не вдалося дізнатися, чи підключено моторчик воріт');
    return;
  }
  const port = gate.split(':')[1];
  if (gate === 'simulated') {
    done('ворота: імітація, моторчик вимкнено в backend/.env (GATE_CONTROLLER=simulated)');
  } else if (gate === 'auto:simulated') {
    done('ворота: імітація, моторчик не підключено. Підключіть Arduino по USB, і API підхопить його сам');
  } else if (gate === 'serial:not-found') {
    warn('ворота: увімкнено режим моторчика, але плату Arduino не знайдено, відкриття не спрацює');
  } else if (gate.endsWith(':no-answer')) {
    warn(`ворота: на ${port} є пристрій, але він не відповідає. Перевірте, що плату прошито hardware/brama_gate і закрито монітор порту`);
  } else if (gate.endsWith(':checking')) {
    warn(`ворота: плата на ${port} ще не відповіла, перше відкриття може бути повільнішим`);
  } else {
    done(`ворота: моторчик на ${port}`);
  }
}

async function startAnpr(venvPython) {
  const result = await startPythonService({
    venvPython,
    cwd: dirs.anpr,
    host: '127.0.0.1',
    port: ANPR_PORT,
    logName: 'anpr.log',
    healthPath: '/api/state',
    label: 'сервіс камери',
  });
  if (result.ok) {
    done(result.message);
  } else {
    warn(`${result.message}. Додаток працюватиме, але без камери`);
  }
  return result.ok;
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
  ensureAnprEnv(db);
  const lan = lanAddress();
  writeMobileEnv(lan.address);
  done(`IP компа в мережі: ${lan.address} (${lan.name})`);
  warnPublicNetwork();

  step('Запускаю базу даних');
  startDatabase();

  if (process.argv[2] === 'prepare') {
    console.log(`\n${green('✓')} ${bold('Налаштування й база готові')}`);
    return;
  }

  step('Запускаю бекенд');
  const venvPython = ensureVenv(dirs.backend, 'бекенду', python);
  await startApi(venvPython);

  step('Запускаю камеру номерів');
  const anprPython = ensureVenv(dirs.anpr, 'камери', python);
  const cameraUrl = `http://localhost:${ANPR_PORT}`;
  if (await startAnpr(anprPython)) {
    openUrl(cameraUrl);
    done(`табло камери відкрито в браузері: ${cameraUrl}`);
  }

  step('Готую мобільний додаток');
  ensureMobile();
  await ensureExpoLogin();

  console.log(`
${amber('●')} ${bold('Майже все. Як відкрити на iPhone:')}
  1. Встановіть Expo Go з App Store, увійдіть у той самий акаунт Expo, телефон у тій самій Wi-Fi
  2. Наведіть камеру iPhone на QR-код нижче і відкрийте в Expo Go
  3. Демо-вхід: ${bold(DEMO_PHONE)}, пароль: значення SEED_CLIENT_PASSWORD у database/.env

  Табло камери: ${cameraUrl}   номери для друку: ${cameraUrl}/print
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
