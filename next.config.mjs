const apiOrigin = process.env.TWIGGY_API_URL || 'http://127.0.0.1:8000'
if (/^(true|yes|1|on)$/i.test(process.env.PRODUCTION?.trim() || '') || process.env.VERCEL_ENV === 'production') {
  const target = new URL(apiOrigin)
  if (target.protocol !== 'https:' || target.origin !== apiOrigin || ['localhost','127.0.0.1','[::1]'].includes(target.hostname))
    throw Error('TWIGGY_API_URL must be the public HTTPS API origin')
  const authURL = process.env.NEON_AUTH_BASE_URL
  const auth = authURL && URL.canParse(authURL) ? new URL(authURL) : null
  const secret = process.env.NEON_AUTH_COOKIE_SECRET?.trim()
  if (auth?.protocol !== 'https:' || auth.username || auth.password || auth.search || auth.hash ||
      !secret || secret.length < 32 || secret === 'generate-a-random-secret-of-at-least-32-characters')
    throw Error('Set NEON_AUTH_BASE_URL and a 32+ character NEON_AUTH_COOKIE_SECRET')
}

export default {
  devIndicators: false,
  poweredByHeader: false,
  async headers() {
    return [{source:'/:path*',headers:[
      {key:'X-Content-Type-Options',value:'nosniff'},
      {key:'Referrer-Policy',value:'no-referrer'},
      {key:'Permissions-Policy',value:'microphone=(self), camera=(), geolocation=()'},
      {key:'Content-Security-Policy',value:"base-uri 'self'; frame-ancestors 'none'; object-src 'none'; form-action 'self'"},
    ]}]
  },
  async rewrites() {
    return [{source:'/commerce/:path*', destination:apiOrigin+'/api/:path*'}]
  }
}
