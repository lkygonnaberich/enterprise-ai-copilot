import { existsSync } from 'node:fs'
import { defineConfig } from '@playwright/test'

// 优先使用已安装的 Chromium 系浏览器。测试阶段不下载浏览器或其他资源。
const installed = [
  process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
  '/usr/bin/chromium', '/usr/bin/google-chrome',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ...[process.env.PROGRAMFILES, process.env['PROGRAMFILES(X86)'], process.env.LOCALAPPDATA]
    .flatMap(dir => dir ? [dir + '/Google/Chrome/Application/chrome.exe', dir + '/Microsoft/Edge/Application/msedge.exe'] : []),
].find(path => path && existsSync(path))

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 8_000 },
  retries: 0,
  workers: 2,
  reporter: 'list',
  preserveOutput: 'failures-only',
  use: {
    headless: true,
    actionTimeout: 10_000,
    launchOptions: { executablePath: installed },
    serviceWorkers: 'block',
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    reducedMotion: 'reduce',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  ],
})
