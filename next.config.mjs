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
    return [{source:'/commerce/:path*', destination:(process.env.TWIGGY_API_URL || 'http://127.0.0.1:8000')+'/api/:path*'}]
  }
}
