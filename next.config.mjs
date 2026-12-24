const apiOrigin = process.env.TWIGGY_API_URL || 'http://127.0.0.1:8000'
if (process.env.PRODUCTION === 'true' || process.env.VERCEL_ENV === 'production') {
  const target = new URL(apiOrigin)
  if (target.protocol !== 'https:' || target.origin !== apiOrigin || ['localhost','127.0.0.1','[::1]'].includes(target.hostname))
    throw Error('TWIGGY_API_URL must be the public HTTPS API origin')
  if (!process.env.NEON_AUTH_BASE_URL?.startsWith('https://') || (process.env.NEON_AUTH_COOKIE_SECRET?.trim().length || 0)<32)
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
