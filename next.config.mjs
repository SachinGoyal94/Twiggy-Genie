export default {
  devIndicators: false,
  async rewrites() {
    return [{source:'/commerce/:path*', destination:(process.env.TWIGGY_API_URL || 'http://127.0.0.1:8000')+'/api/:path*'}]
  }
}
