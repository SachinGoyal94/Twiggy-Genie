import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {test} from 'node:test'

function check(changes = {}) {
  return spawnSync(process.execPath, ['--input-type=module','-e',`
    import config from './next.config.mjs'
    console.log((await config.rewrites())[0].destination)
  `], {encoding:'utf8',env:{
    PRODUCTION:'true',
    TWIGGY_API_URL:'https://api.example.org',
    NEON_AUTH_BASE_URL:'https://auth.example.org/branch/auth',
    NEON_AUTH_COOKIE_SECRET:'placeholder-for-local-ci-build-only',
    ...changes,
  }})
}

test('production routes traffic to the configured API',()=>{
  const result=check()
  assert.equal(result.status,0)
  assert.equal(result.stdout.trim(),'https://api.example.org/api/:path*')
})

test('production rejects unsafe or incomplete service settings',()=>{
  for(const values of [
    {TWIGGY_API_URL:''},
    {TWIGGY_API_URL:'http://api.example.org',PRODUCTION:'True'},
    {TWIGGY_API_URL:'https://localhost'},
    {TWIGGY_API_URL:'https://api.example.org/path'},
    {TWIGGY_API_URL:'',VERCEL_ENV:'production',PRODUCTION:'false'},
    {NEON_AUTH_BASE_URL:'https://'},
    {NEON_AUTH_COOKIE_SECRET:'short'},
    {NEON_AUTH_COOKIE_SECRET:'generate-a-random-secret-of-at-least-32-characters'}
  ]){
    const result=check(values)
    assert.equal(result.status,1)
    assert.match(result.stderr,/TWIGGY_API_URL|NEON_AUTH_BASE_URL/)
  }
})
