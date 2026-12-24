import {defineConfig} from '@playwright/test'

const python = process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python'
const api = 'http://127.0.0.1:8107'
const web = 'http://127.0.0.1:3107'
export default defineConfig({
  testDir: './tests/browser',
  workers: 1,
  timeout: 60000,
  expect: {timeout:15000},
  use: {baseURL:web, browserName:'chromium',channel:process.env.PLAYWRIGHT_CHANNEL},
  webServer: [
    {command:python+' -X utf8 tests/browser_server.py',url:api+'/ready',timeout:90000},
    {command:'node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 3107',
      url:web,timeout:120000,env:{
        TWIGGY_API_URL:api,PRODUCTION:'false',NEXT_PUBLIC_TWIGGY_DEMO:'true',
        NEON_AUTH_BASE_URL:'https://fixture.invalid/auth',
        NEON_AUTH_COOKIE_SECRET:'isolated-browser-test-secret-for-local-fixture',
        NEXT_TELEMETRY_DISABLED:'1'
      }}
  ]
})
